"""Read story sources and retain addresses for editorial review."""

from datetime import datetime, timezone
from pathlib import Path
from shutil import copyfileobj
from urllib.parse import urldefrag, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from bs4 import BeautifulSoup
from pypdf import PdfReader

from .audio import get_transcript
from .storage import slug, write_atomic


AUDIO_EXTENSIONS = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4"}
WEB_BYTE_LIMIT = 5 * 1024 * 1024


def web_url(url):
    url, _ = urldefrag(url.strip())
    parsed = urlsplit(url)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username is not None:
        raise ValueError("Podaj pełny adres strony HTTP lub HTTPS, bez danych logowania.")
    return url


class WebRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, web_url(newurl))


def page_text(url):
    url = web_url(url)
    request = Request(url, headers={"User-Agent": "PersonalAI Newsroom/1.0", "Accept": "text/html"})
    with build_opener(WebRedirects()).open(request, timeout=15) as response:
        if response.headers.get_content_type() not in {"text/html", "application/xhtml+xml", "text/plain"}:
            raise ValueError("Adres nie prowadzi do strony tekstowej. Plik PDF dodaj jako załącznik.")
        data = response.read(WEB_BYTE_LIMIT + 1)
        if len(data) > WEB_BYTE_LIMIT:
            raise ValueError("Strona jest za duża. Wklej potrzebny fragment.")
        content_type = response.headers.get_content_type()
        encoding = response.headers.get_content_charset()
        final_url = web_url(response.geturl())
    if content_type == "text/plain":
        return final_url, final_url, text_paragraphs(data.decode(encoding or "utf-8", errors="replace"))
    soup = BeautifulSoup(data, "html.parser", from_encoding=encoding)
    title = soup.title.get_text(" ", strip=True) if soup.title else final_url
    for element in soup.find_all(["script", "style", "nav", "footer", "aside", "form", "noscript", "template"]):
        if element.parent is not None:
            element.decompose()
    body = soup.find("article") or soup.find("main") or soup.body or soup
    paragraphs = [node.get_text(" ", strip=True) for node in body.find_all(["p", "h1", "h2", "h3"])]
    return final_url, title or final_url, [text for text in paragraphs if text] or text_paragraphs(body.get_text("\n"))


def text_paragraphs(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def web_source(folder, source_id, url, pasted=None):
    if pasted is None:
        final_url, title, paragraphs = page_text(url)
        kind = "web"
    else:
        final_url = web_url(url) if url else None
        title = final_url or "Wklejony tekst"
        paragraphs = text_paragraphs(pasted)
        kind = "pasted"
    if not paragraphs:
        raise ValueError("Nie udało się odczytać tekstu. Wklej potrzebny fragment.")
    snapshot = f"sources/{source_id:02d}-tekst.txt"
    write_atomic(folder / snapshot, "\n\n".join(f"{i}. {text}" for i, text in enumerate(paragraphs, 1)) + "\n")
    source = {
        "id": source_id, "kind": kind, "title": title, "url": final_url,
        "requested_url": url or None, "file": snapshot,
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }
    passages = [{"paragraph": i, "text": text} for i, text in enumerate(paragraphs, 1)]
    return source, passages


def uploaded_source(folder, source_id, upload, model_dir, audio_cache):
    name = Path(upload.name).name
    extension = Path(name).suffix.lower()
    if extension != ".pdf" and extension not in AUDIO_EXTENSIONS:
        raise ValueError("Prześlij plik MP3, WAV, M4A lub PDF.")
    relative = f"sources/{source_id:02d}-{slug(Path(name).stem, 'plik')}{extension}"
    path = folder / relative
    upload.seek(0)
    with path.open("wb") as target:
        copyfileobj(upload, target)
    source = {"id": source_id, "title": name, "file": relative}
    if extension == ".pdf":
        source["kind"] = "pdf"
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ValueError("PDF jest zaszyfrowany. Dodaj odblokowaną kopię lub wklej tekst.")
        passages = []
        unreadable = []
        for number, page in enumerate(reader.pages, 1):
            text = " ".join((page.extract_text() or "").split())
            if text:
                # Break longer pages near sentence boundaries while retaining the page number.
                for excerpt in pdf_passages(text):
                    passages.append({"page": number, "text": excerpt})
            else:
                unreadable.append(number)
        if not passages:
            raise ValueError("PDF nie ma czytelnej warstwy tekstowej. Wklej tekst lub dodaj PDF po OCR.")
        if unreadable:
            source["unreadable_pages"] = unreadable
    else:
        source["kind"] = "audio"
        _, segments = get_transcript(path, model_dir, audio_cache, title=Path(name).stem)
        passages = [{"start": item["start"], "end": item["end"], "text": item["text"]} for item in segments]
        if not passages:
            raise ValueError("W nagraniu nie znaleziono wypowiedzi.")
    return source, passages


def pdf_passages(text):
    words = text.split()
    excerpt = []
    length = 0
    for word in words:
        excerpt.append(word)
        length += len(word) + 1
        if length >= 240 and (word.endswith((".", "!", "?")) or length >= 340):
            yield " ".join(excerpt)
            excerpt, length = [], 0
    if excerpt:
        yield " ".join(excerpt)


def locator(passage):
    if "start" in passage:
        return f"{passage['start']:.2f}–{passage['end']:.2f} s"
    if "page" in passage:
        return f"str. {passage['page']}"
    return f"akapit {passage['paragraph']}"
