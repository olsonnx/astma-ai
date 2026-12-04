"""Local file writes and readable output names."""

import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from unicodedata import normalize


def write_atomic(path, text):
    temporary = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary_path = Path(temporary.name)
    try:
        with temporary:
            temporary.write(text)
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def slug(title, fallback="recording"):
    title = title.casefold().replace("ł", "l")
    title = normalize("NFKD", title).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", title).strip("-")[:64].rstrip("-") or fallback
