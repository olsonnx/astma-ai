"""Generate and validate a Polish radio draft against numbered source segments."""

import http.client
import json
from pathlib import Path
import sys
from textwrap import wrap


PROMPTS = Path(__file__).with_name("prompts")
SOURCE_BUDGET = 2500
MAX_EXCERPT_BYTES = 500
QUOTE_MARKS = frozenset('"„“”«»‹›‟‘’\u0027')

FORMAT = {
    "type": "object",
    "additionalProperties": False,
    "required": ["sentences"],
    "properties": {
        "sentences": {
            "type": "array",
            "maxItems": 6,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "sources"],
                "properties": {
                    "text": {"type": "string"},
                    "sources": {"type": "array", "minItems": 1, "items": {"type": "integer"}},
                },
            },
        }
    },
}
SELECTION_FORMAT = {
    "type": "object",
    "additionalProperties": False,
    "required": ["selected"],
    "properties": {
        "selected": {"type": "array", "maxItems": 3, "items": {"type": "integer"}},
    },
}


def ollama(path, payload=None):
    # A direct loopback connection ignores proxy-related environment variables.
    connection = http.client.HTTPConnection("127.0.0.1", 11434, timeout=300 if payload else 5)
    try:
        connection.request(
            "POST" if payload is not None else "GET",
            path,
            body=json.dumps(payload).encode() if payload is not None else None,
            headers={"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        body = response.read().decode("utf-8")
    except (OSError, http.client.HTTPException) as error:
        raise RuntimeError(f"Ollama at 127.0.0.1:11434 is unavailable: {error}") from error
    finally:
        connection.close()
    if response.status != 200:
        raise RuntimeError(f"Ollama returned HTTP {response.status}: {body[:500]}")
    return json.loads(body)


def check_model(model):
    installed = ollama("/api/tags").get("models", [])
    if not any(item.get("name") == model for item in installed):
        raise RuntimeError(f"Local model {model} is missing. Run: ollama pull {model}")


def checked_sentences(result, segments, *, allow_empty=False):
    sentences = result.get("sentences") if isinstance(result, dict) else None
    if not isinstance(sentences, list) or len(sentences) > 6 or not (sentences or allow_empty):
        raise ValueError("Ollama returned no usable draft. Review the transcript.")
    for sentence in sentences:
        text = sentence.get("text") if isinstance(sentence, dict) else None
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text.splitlines()) != 1
            or QUOTE_MARKS.intersection(text)
            or text.lstrip().startswith(("-", "–", "—", ">", "#"))
        ):
            raise ValueError("Draft contains an invalid sentence or possible direct quotation.")
        sources = sentence.get("sources")
        if (
            not isinstance(sources, list)
            or not sources
            or any(type(source) is not int or source not in segments for source in sources)
        ):
            raise ValueError("A draft sentence has missing or unknown source IDs.")
    return sentences


def request_json(model, system, prompt, output_format, keep_alive=0):
    response = ollama(
        "/api/generate",
        {
            "model": model,
            "system": system,
            "prompt": prompt,
            "stream": False,
            "think": False,
            "format": output_format,
            "keep_alive": keep_alive,
            "options": {"num_ctx": 4096, "num_predict": 512, "temperature": 0.1},
        },
    )
    if response.get("done") is not True or response.get("done_reason") == "length":
        raise ValueError("Ollama did not complete the response.")
    return json.loads(response["response"])


def source_batches(excerpts):
    batches = []
    batch = {}
    size = 0
    for key, excerpt in excerpts.items():
        line = f"{key} {excerpt}"
        line_size = len(line.encode("utf-8")) + 1
        if size + line_size > SOURCE_BUDGET:
            batches.append(batch)
            batch = {}
            size = 0
        batch[key] = line
        size += line_size
    if batch:
        batches.append(batch)
    return batches


def select_excerpts(segments, model, *, source_labels=False):
    excerpts = {}
    original_ids = {}
    for segment_id, segment in segments.items():
        text = " ".join(segment["text"].split())
        label = f"Ź{segment['source_id']} " if source_labels else ""
        # A long passage can occupy several excerpts with the same source locator.
        pieces = wrap(text, width=120) if len((label + text).encode("utf-8")) > MAX_EXCERPT_BYTES else [text]
        for piece in pieces:
            excerpt_id = len(excerpts) + 1
            excerpts[excerpt_id] = label + piece
            original_ids[excerpt_id] = segment_id

    system = (PROMPTS / "select_pl.txt").read_text(encoding="utf-8")
    batches = source_batches(excerpts)
    while len(batches) > 1:
        print(f"Selecting source excerpts from {len(batches)} sections...", file=sys.stderr, flush=True)
        kept = {}
        for batch in batches:
            result = request_json(
                model, system, "\n".join(batch.values()), SELECTION_FORMAT, keep_alive="30s"
            )
            selected = result.get("selected") if isinstance(result, dict) else None
            if (
                not isinstance(selected, list)
                or len(selected) > 3
                or any(type(key) is not int or key not in batch for key in selected)
            ):
                raise ValueError("Ollama returned invalid source excerpts. Review the saved transcript.")
            kept.update((key, excerpts[key]) for key in batch if key in selected)
        # Each full batch fits at least four excerpts and contributes at most three.
        excerpts = kept
        batches = source_batches(excerpts)
    if not batches:
        raise ValueError("Ollama found no usable source excerpts. Review the saved transcript.")
    batch = batches[0]
    return "\n".join(batch.values()), {key: original_ids[key] for key in batch}


def generate_draft(transcript, model):
    segments = {segment["id"]: segment for segment in transcript}
    source = "\n".join(f'{key} {segment["text"]}' for key, segment in segments.items())
    source_ids = {key: key for key in segments}
    if len(source.encode("utf-8")) > SOURCE_BUDGET:
        source, source_ids = select_excerpts(segments, model)

    response = request_json(
        model,
        (PROMPTS / "radio_pl.txt").read_text(encoding="utf-8"),
        "Segmenty transkrypcji (numer i tekst):\n" + source,
        FORMAT,
    )
    sentences = checked_sentences(response, source_ids)

    lines = ["# Szkic do weryfikacji redakcyjnej", "", "## Tekst lektorski", ""]
    lines.append(" ".join(sentence["text"].strip() for sentence in sentences))
    lines.extend(["", "## Źródła do odsłuchu", ""])
    for index, sentence in enumerate(sentences, start=1):
        lines.extend([f"{index}. {sentence['text'].strip()}", ""])
        for key in dict.fromkeys(source_ids[source] for source in sentence["sources"]):
            segment = segments[key]
            cue = f"[{segment['start']:.2f}–{segment['end']:.2f} s]"
            excerpt = " ".join(segment["text"].split())
            lines.append(f"   - Segment {key} {cue} {excerpt}")
        lines.append("")
    return "\n".join(lines)
