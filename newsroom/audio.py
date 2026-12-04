"""Run and cache the shared Faster Whisper worker."""

import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys

from .draft import ollama
from .storage import save_json, slug


def get_transcript(audio, model_dir, output, *, title=None, device="cpu", drafting=False):
    model_dir = model_dir.resolve()
    model_files = [model_dir / name for name in ("model.bin", "config.json", "tokenizer.json")]
    if not all(path.is_file() for path in model_files):
        raise ValueError(f"Whisper model files are missing in {model_dir}. See README setup.")
    with audio.open("rb") as audio_file:
        audio_hash = hashlib.file_digest(audio_file, "sha256").hexdigest()
    settings = {
        "audio_sha256": audio_hash,
        "device": device,
        "model": str(model_dir),
        "model_files": {
            item.name: [item.stat().st_size, item.stat().st_mtime_ns]
            for item in model_dir.iterdir()
            if item.is_file()
        },
        "versions": {package: version(package) for package in ("faster-whisper", "ctranslate2", "av")},
        "transcriber": hashlib.sha256(Path(__file__).with_name("transcribe.py").read_bytes()).hexdigest(),
    }
    key = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
    output = output.resolve()
    name = slug(title or audio.stem)
    suffix = key[:12]
    folder = output / f"{name}--{suffix}"
    path = folder / "transcript.json"
    source_file = str(audio.resolve())
    # Keep old run links valid and reuse their transcripts in the newly named folders.
    caches = [
        folder, output / key,
        *sorted(output.glob(f"*--{suffix}")),
        *sorted(output.glob(f"*--{key}")),
    ]
    for cached_folder in dict.fromkeys(caches):
        cached_path = cached_folder / "transcript.json"
        if not cached_path.is_file():
            continue
        transcript = json.loads(cached_path.read_text(encoding="utf-8"))
        if all(transcript.get(field) == value for field, value in settings.items()):
            if cached_path != path or transcript.get("source_file") != source_file:
                transcript["source_file"] = source_file
                save_json(path, transcript)
            print("Using cached transcript.", file=sys.stderr, flush=True)
            return folder, transcript["segments"]
        if cached_folder == folder:
            folder = output / f"{name}--{key}"
            path = folder / "transcript.json"

    if device == "cuda" and drafting and ollama("/api/ps").get("models"):
        raise RuntimeError("Unload running Ollama models with ollama stop before CUDA transcription.")
    print(f"Transcribing in Polish ({device})...", file=sys.stderr, flush=True)
    worker = subprocess.run(
        [
            sys.executable, "-m", "newsroom.transcribe", str(audio.resolve()),
            str(model_dir), device,
        ],
        stdout=subprocess.PIPE,
        env={**os.environ, "HF_HUB_OFFLINE": "1"},
    )
    if worker.returncode:
        raise RuntimeError(f"Whisper failed (exit code {worker.returncode}). See the worker error above.")
    segments = json.loads(worker.stdout)
    save_json(
        path,
        {"source_file": source_file, **settings, "language": "pl", "segments": segments},
    )
    return folder, segments
