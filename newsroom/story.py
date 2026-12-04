"""Combine local story sources, draft once, and save the review material."""

import json
from pathlib import Path
import re
from tempfile import mkdtemp
from urllib.parse import quote

from pypdf.errors import PyPdfError

from .draft import (
    FORMAT,
    PROMPTS,
    SOURCE_BUDGET,
    check_model,
    checked_sentences,
    ollama,
    request_json,
    select_excerpts,
)
from .sources import locator, uploaded_source, web_source
from .storage import save_json, slug, write_atomic


MODEL = "qwen3:4b"
CONFLICT_FIELDS = {
    "topic": {"type": "string"},
    "left_id": {"type": "integer"},
    "left_value": {"type": "string"},
    "right_id": {"type": "integer"},
    "right_value": {"type": "string"},
}
CONFLICT_FORMAT = {
    "type": "object",
    "required": ["conflicts"],
    "additionalProperties": False,
    "properties": {
        "conflicts": {
            "type": "array", "maxItems": 4,
            "items": {
                "type": "object", "required": list(CONFLICT_FIELDS),
                "additionalProperties": False, "properties": CONFLICT_FIELDS,
            },
        },
    },
}
WEEKDAYS = {
    form: forms.split()[0]
    for forms in (
        "poniedzialek poniedzialku poniedzialkiem poniedzialkowi",
        "wtorek wtorku wtorkiem wtorkowi",
        "sroda srode srody srodzie",
        "czwartek czwartku czwartkiem czwartkowi",
        "piatek piatku piatkiem piatkowi",
        "sobota sobote soboty sobocie",
        "niedziela niedziele niedzieli",
    )
    for form in forms.split()
}


def build_story(title, angle, uploads, urls, pasted, pasted_url, output, model_dir, progress):
    title = title.strip() or "Materiał bez tytułu"
    output.mkdir(parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix=slug(title, "material") + "--", dir=output))
    (folder / "sources").mkdir()
    story = {"title": title, "angle": angle.strip(), "sources": [], "passages": [], "errors": []}
    inputs = [(item.name, uploaded_source, (item, model_dir, output / ".transcripts")) for item in uploads]
    inputs += [(url, web_source, (url,)) for url in dict.fromkeys(urls)]
    if pasted.strip():
        inputs.append(("Wklejony tekst", web_source, (pasted_url, pasted)))
    for source_id, (label, reader, arguments) in enumerate(inputs, 1):
        progress(f"Import źródła {source_id} z {len(inputs)}")
        try:
            source, passages = reader(folder, source_id, *arguments)
        except (OSError, ValueError, RuntimeError, LookupError, PyPdfError) as error:
            story["errors"].append({"title": label, "message": str(error)})
            continue
        story["sources"].append(source)
        for passage in passages:
            story["passages"].append({**passage, "id": len(story["passages"]) + 1, "source_id": source_id})
    save_json(folder / "story.json", story)
    return folder, story


def checked_conflicts(candidate, passages):
    results = candidate.get("conflicts") if isinstance(candidate, dict) else None
    if not isinstance(results, list) or len(results) > 4:
        raise ValueError("Model zwrócił nieprawidłowy opis rozbieżności.")
    conflicts = []
    seen = set()
    for item in results:
        if not isinstance(item, dict):
            continue
        left, right = item.get("left_id"), item.get("right_id")
        if any(type(key) is not int or key not in passages for key in (left, right)):
            continue
        if passages[left]["source_id"] == passages[right]["source_id"]:
            continue
        topic, a, b = (item.get(key) for key in ("topic", "left_value", "right_value"))
        if any(not isinstance(value, str) or not value.strip() for value in (topic, a, b)):
            continue
        values = [source_value(passages[key]["text"], value) for key, value in zip((left, right), (a, b))]
        if not all(values) or len({weekday(value) or value for value in values}) < 2:
            continue
        pair = tuple(sorted((left, right)))
        if pair not in seen:
            conflicts.append({
                "text": f"{topic.strip()} — {' / '.join(values)}",
                "sources": [left, right], "values": values,
            })
            seen.add(pair)
    return conflicts


def normalize_text(text):
    return " ".join(text.casefold().split())


def weekday(value):
    words = value.split()
    if len(words) == 1 or (len(words) == 2 and words[0] in {"w", "we"}):
        return WEEKDAYS.get(slug(words[-1], ""))
    return None


def source_value(text, proposed):
    text, value = normalize_text(text), normalize_text(proposed)
    if re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text):
        return value
    day = weekday(value)
    if day:
        # A proposed day can be in a different grammatical case from the evidence.
        return next((word for word in re.findall(r"\w+", text) if weekday(word) == day), None)
    return None


def draft_story(folder, story, progress):
    if story["errors"] or not story["passages"]:
        raise ValueError("Przed przygotowaniem szkicu dodaj czytelne źródła i popraw błędy importu.")
    check_model(MODEL)
    # Give the model stable passage numbers and indicate which passages share an original source.
    passages = {item["id"]: item for item in story["passages"]}
    source = "\n".join(
        f"{key} Ź{item['source_id']} " + " ".join(item["text"].split())
        for key, item in passages.items()
    )
    source_ids = {key: key for key in passages}
    if len(source.encode("utf-8")) > SOURCE_BUDGET:
        progress("Wybór fragmentów do szkicu")
        source, source_ids = select_excerpts(passages, MODEL, source_labels=True)

    shown = {key: passages[original_id] for key, original_id in source_ids.items()}
    conflicts = []
    if len({item["source_id"] for item in shown.values()}) > 1:
        progress("Porównywanie źródeł")
        candidate = request_json(
            MODEL, (PROMPTS / "conflicts_pl.txt").read_text(encoding="utf-8"),
            source, CONFLICT_FORMAT, keep_alive="30s",
        )
        conflicts = checked_conflicts(candidate, shown)
    disputed = [
        (shown[key]["source_id"], value)
        for item in conflicts for key, value in zip(item["sources"], item["values"])
    ]
    usable = {
        key for key, passage in shown.items()
        if not any(passage["source_id"] == source_id and source_value(passage["text"], value)
                   for source_id, value in disputed)
    }
    sentences = []
    if usable:
        progress("Pisanie szkicu radiowego")
        materials = "\n".join(line for line in source.splitlines() if int(line.partition(" ")[0]) in usable)
        system = "\n".join((PROMPTS / name).read_text(encoding="utf-8") for name in ("radio_pl.txt", "story_pl.txt"))
        metadata = json.dumps({"Kąt redakcyjny": story["angle"][:200]}, ensure_ascii=False)
        candidate = request_json(MODEL, system, f"{metadata}\n\nFragmenty źródeł:\n{materials}", FORMAT)
        sentences = checked_sentences(candidate, usable, allow_empty=bool(conflicts))
    else:
        ollama("/api/generate", {"model": MODEL, "keep_alive": 0})
    for item in [*sentences, *conflicts]:
        item["sources"] = list(dict.fromkeys(source_ids[key] for key in item["sources"]))
    result = {"sentences": sentences, "conflicts": conflicts, "model": MODEL}
    save_json(folder / "review.json", result)
    write_atomic(folder / "draft-qwen3-4b.md", story_markdown(story, result))
    return result


def markdown_text(text):
    # Source text is displayed as text even if it includes Markdown or HTML.
    return "".join(
        "\\" + character if character in "\\`*_{}[]<>#|&" else character
        for character in " ".join(text.splitlines())
    )


def story_markdown(story, result):
    lines = ["# " + markdown_text(story["title"]), "", "**Szkic do weryfikacji redakcyjnej**", "", "## Tekst lektorski", ""]
    script = " ".join(markdown_text(item["text"]) for item in result["sentences"])
    lines.extend([script or "Szkic wstrzymany do czasu weryfikacji źródeł.", ""])
    sources = {item["id"]: item for item in story["sources"]}
    passages = {item["id"]: item for item in story["passages"]}
    for caption, items in [("Dowody do sprawdzenia", result["sentences"]), ("Możliwe rozbieżności", result["conflicts"])]:
        if not items:
            continue
        lines.extend([f"## {caption}", ""])
        for item in items:
            lines.extend([f"- {markdown_text(item['text'])}", ""])
            for key in item["sources"]:
                passage = passages[key]
                source = sources[passage["source_id"]]
                target = quote(source["file"])
                if "page" in passage:
                    target += f"#page={passage['page']}"
                if "start" in passage:
                    target += f"#t={passage['start']:.2f}"
                url = source.get("url")
                original = f" · [Strona](<{quote(url, safe=':/?#@!$&%*+,;=-._~')}>)" if url else ""
                lines.append(
                    f"  - [{markdown_text(source['title'])} — {locator(passage)}]({target}){original} · "
                    + markdown_text(" ".join(passage["text"].split()))
                )
            lines.append("")
    return "\n".join(lines)
