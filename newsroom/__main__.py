"""Turn a Polish recording into a local radio-news draft."""

import argparse
import os
from pathlib import Path
import sys

from .audio import get_transcript
from .draft import check_model, generate_draft
from .storage import write_atomic


def print_output(label, path):
    display = str(path)
    if sys.stdout.isatty() and os.environ.get("WT_SESSION"):
        uri = path.as_uri()
        if path.is_dir():
            uri += "/"
        display = f"\x1b]8;;{uri}\x1b\\{path}\x1b]8;;\x1b\\"
    print(f"{label}: {display}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path, help="MP3, WAV or M4A recording")
    parser.add_argument("--title", help="Story title for the output folder (defaults to the recording name)")
    parser.add_argument("--asr-device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--asr-model-dir", type=Path, default=Path(".models/whisper-small"))
    parser.add_argument("--llm-model", choices=("qwen3:4b", "qwen3:8b"), default="qwen3:4b")
    parser.add_argument("--output-dir", type=Path, default=Path("runs"))
    parser.add_argument("--transcribe-only", action="store_true")
    args = parser.parse_args()

    try:
        if args.audio.suffix.lower() not in {".mp3", ".wav", ".m4a"} or not args.audio.is_file():
            raise ValueError("Supply an existing MP3, WAV or M4A recording.")
        if not args.transcribe_only:
            check_model(args.llm_model)
        folder, segments = get_transcript(
            args.audio, args.asr_model_dir, args.output_dir,
            title=args.title, device=args.asr_device, drafting=not args.transcribe_only,
        )
        print_output("Output folder", folder)
        print_output("Transcript", folder / "transcript.json")
        if not segments:
            raise ValueError("No speech segments found. Listen to the recording before drafting.")
        if not args.transcribe_only:
            print(f"Drafting locally ({args.llm_model})...", file=sys.stderr, flush=True)
            draft = folder / f"draft-{args.llm_model.replace(':', '-')}.md"
            write_atomic(draft, generate_draft(segments, args.llm_model))
            print_output("Draft for editorial review", draft)
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
