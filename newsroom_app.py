"""Local Streamlit screen for drafting a Polish radio story from several sources."""

import math
from pathlib import Path

import streamlit as st

from newsroom.sources import AUDIO_EXTENSIONS, locator
from newsroom.story import build_story, draft_story, markdown_text


ROOT = Path(__file__).resolve().parent


def intake_form():
    with st.form("story"):
        title = st.text_input("Tytuł roboczy", placeholder="Zmiana rozkładu tramwajów", max_chars=120)
        files_column, links_column = st.columns(2, gap="medium")
        with files_column:
            uploads = st.file_uploader(
                "Nagrania i dokumenty", type=["mp3", "wav", "m4a", "pdf"], accept_multiple_files=True
            )
        with links_column:
            urls = st.text_area("Adresy stron", placeholder="Jeden adres URL w każdym wierszu", height=110)
        with st.expander("Wklej tekst ze źródła"):
            pasted = st.text_area("Treść źródła", placeholder="Na przykład fragment komunikatu lub artykułu")
            pasted_url = st.text_input("Adres wklejonego tekstu (opcjonalnie)")
        angle = st.text_input("Kąt redakcyjny (opcjonalnie)", placeholder="Co zmiana oznacza dla pasażerów?", max_chars=200)
        submitted = st.form_submit_button("Przygotuj szkic", type="primary")
    return submitted, title, angle, uploads, [line.strip() for line in urls.splitlines() if line.strip()], pasted, pasted_url.strip()


def evidence_panel(folder, story, citations):
    passages = {item["id"]: item for item in story["passages"]}
    sources = {item["id"]: item for item in story["sources"]}

    def label(key):
        passage = passages[key]
        return f"{sources[passage['source_id']]['title']} · {locator(passage)} · #{key}"

    key = st.selectbox("Źródło do sprawdzenia", list(dict.fromkeys(citations)), format_func=label)
    passage = passages[key]
    source = sources[passage["source_id"]]
    original = folder / source["file"]
    st.markdown(markdown_text(passage["text"]))
    if source["kind"] == "audio":
        st.audio(
            original, format=AUDIO_EXTENSIONS[original.suffix],
            start_time=math.floor(passage["start"]), end_time=math.ceil(passage["end"]),
        )
    elif source["kind"] == "pdf":
        st.download_button("Pobierz PDF", data=original.read_bytes, file_name=source["title"], mime="application/pdf")
    else:
        if source.get("url"):
            st.link_button("Otwórz stronę", source["url"])
        st.download_button("Pobierz zapisany tekst", data=original.read_bytes, file_name=original.name, mime="text/plain")


def render_result(folder, story, result):
    st.subheader(story["title"])
    if story["errors"]:
        for item in story["errors"]:
            st.error(f"{item['title']} — {item['message']}")
        st.info("Popraw lub usuń wskazane źródła i ponów próbę. Szkic nie został wygenerowany.")
    if story["sources"]:
        with st.expander(f"Zapisane źródła ({len(story['sources'])})"):
            for source in story["sources"]:
                st.text(source["title"])
                if source.get("unreadable_pages"):
                    pages = ", ".join(map(str, source["unreadable_pages"]))
                    st.caption(f"Strony bez odczytanego tekstu · {pages}")
            st.download_button("Pobierz tekst i indeks źródeł (JSON)", data=(folder / "story.json").read_bytes, file_name="story.json", mime="application/json")
    if result:
        st.markdown("#### Szkic do weryfikacji")
        script = " ".join(item["text"] for item in result["sentences"])
        if script:
            st.markdown(markdown_text(script))
        else:
            st.warning("Szkic wstrzymany do czasu weryfikacji źródeł.")
        if result["conflicts"]:
            st.markdown("#### Możliwe rozbieżności")
            for item in result["conflicts"]:
                st.warning(f"{markdown_text(item['text'])} · fragmenty {', '.join(map(str, item['sources']))}")
        with st.expander("Zdania i ich źródła", expanded=True):
            for item in result["sentences"]:
                st.markdown(f"- {markdown_text(item['text'])} · fragmenty {', '.join(map(str, item['sources']))}")
            citations = [key for item in [*result["sentences"], *result["conflicts"]] for key in item["sources"]]
            evidence_panel(folder, story, citations)
        st.download_button(
            "Pobierz szkic z odnośnikami (Markdown)", data=(folder / "draft-qwen3-4b.md").read_bytes,
            file_name="draft-qwen3-4b.md", mime="text/markdown",
        )
    st.caption("Folder na tym komputerze")
    st.code(str(folder), language=None)


st.set_page_config(page_title="Astma AI", layout="wide")
st.title("Astma AI")
st.caption("Automatyczny System Transkrypcji i Montażu Audio")
st.write("Zbierz źródła jednego tematu i przygotuj szkic do weryfikacji.")
submitted, title, angle, uploads, urls, pasted, pasted_url = intake_form()

if submitted:
    st.session_state.pop("last_story", None)
    if not (uploads or urls or pasted.strip()):
        st.error("Dodaj co najmniej jedno źródło.")
    else:
        with st.status("Przygotowywanie materiału") as status:
            result = None
            try:
                folder, story = build_story(
                    title, angle, uploads, urls, pasted, pasted_url,
                    ROOT / "runs" / "stories", ROOT / ".models" / "whisper-small",
                    lambda message: status.update(label=message),
                )
                st.session_state["last_story"] = folder, story, None
                if story["errors"]:
                    status.update(label="Sprawdź źródła", state="error")
                else:
                    result = draft_story(folder, story, lambda message: status.update(label=message))
                    st.session_state["last_story"] = folder, story, result
                    status.update(label="Materiał gotowy do weryfikacji", state="complete")
            except (OSError, RuntimeError, ValueError, KeyError) as error:
                status.update(label="Wystąpił błąd", state="error", expanded=True)
                st.error(str(error))

if "last_story" in st.session_state:
    render_result(*st.session_state["last_story"])
