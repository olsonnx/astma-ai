# Astma AI

**Automatyczny System Transkrypcji i Montażu Audio**

> **WIP · prototyp w aktywnym rozwoju.** Szkice wymagają weryfikacji redakcyjnej przed emisją.

Lokalny asystent dla polskiego dziennikarza radiowego. Łączy nagrania, PDF-y i strony WWW w szkic wiadomości radiowej, z odnośnikami do materiałów źródłowych.

## Co już działa

- Import nagrań MP3, WAV i M4A, PDF-ów z tekstem, stron WWW i wklejonych fragmentów.
- Lokalna transkrypcja po polsku i generowanie szkicu z odnośnikami do czasu nagrania, strony PDF-u lub akapitu WWW.
- Oznaczanie możliwych rozbieżności między źródłami, odsłuch fragmentów i eksport szkicu do Markdown.

**Stack** · Python · Streamlit · Faster Whisper / CTranslate2 · Ollama / Qwen3 4B · pypdf · Beautiful Soup

## Uruchomienie

Polecenie uruchom po zainstalowaniu zależności i włączeniu Ollama.

```powershell
.\.venv\Scripts\python.exe -m streamlit run newsroom_app.py
```

[Pełna instrukcja dla Windows](docs/windows-setup.md) · [Lokalny interfejs](http://127.0.0.1:8501)

## W planie

Automatyczny wybór kąta redakcyjnego, oznaczanie mówców, dobór i wycinanie setek oraz uczenie modelu na przykładach decyzji redakcyjnych.
