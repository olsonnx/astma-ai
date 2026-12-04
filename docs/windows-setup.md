# Windows setup and project notes

Personal AI Newsroom turns recordings, PDFs and webpages into a Polish radio draft with references to the original material. A local Streamlit screen combines sources for one story. The command-line tool remains available for a single recording. Both use Faster Whisper Small in CPU INT8 mode and Qwen3 4B through a loopback-only Ollama service.

## 1. Check the Windows environment

```powershell
python --version
uv --version
ffmpeg -version
nvidia-smi --query-gpu=name,driver_version,memory.total,memory.free --format=csv
```

The Lenovo reported an i5-9300HF, eight logical processors, 15.92 GiB of RAM visible to Windows, and an RTX 2060 with 6 GiB of VRAM. About 4.9 GiB was free during inspection. The NVIDIA driver is 572.83 and advertises CUDA 12.8. Python 3.14.5 and FFmpeg 8.1.1 were already installed.

The pinned CTranslate2 release provides a Windows x64 wheel for Python 3.14. Faster Whisper 1.2.1 fails to decode with PyAV 19.0.2 because it passes a removed argument. The prototype pins PyAV 16.0.1. PyAV handles decoding directly. FFmpeg is useful for selecting excerpts and will handle future setki exports.

## 2. Install the project dependencies and Whisper model

Run these one-time setup commands from the repository root.

```powershell
$env:UV_CACHE_DIR = Join-Path (Get-Location) '.uv-cache'
uv venv --python 3.14 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
$env:HF_HOME = Join-Path (Get-Location) '.models\hf-cache'
$env:HF_HUB_DISABLE_TELEMETRY = '1'
$env:HF_HUB_DISABLE_IMPLICIT_TOKEN = '1'
.\.venv\Scripts\python.exe -c "from faster_whisper.utils import download_model; download_model('small', output_dir='.models/whisper-small')"
```

## 3. Start Ollama and download Qwen3 4B

Download the Windows x64 standalone ZIP and extract it into `.runtime` in the repository. Run the server from the project directory in one PowerShell window and leave it open. If the project server is already running on port 11434, proceed to the second window. [Ollama releases](https://github.com/ollama/ollama/releases)

```powershell
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_MODELS = Join-Path (Get-Location) '.models\ollama'
.\.runtime\ollama.exe serve
```

In the second window, check that the model is listed. Pull it once if needed.

```powershell
.\.runtime\ollama.exe list
.\.runtime\ollama.exe pull qwen3:4b
```

The 4B model is a 2.5 GB download and uses a 4,096-token context in the prototype. The 8B download is 5.2 GB before runtime memory and is likely to require CPU offload on this laptop. Compare it only if the 4B run leaves specific editorial quality gaps. [Ollama model sizes](https://ollama.com/library/qwen3)

## 4. Create a story from several sources

With Ollama running, start the story screen from this workspace:

```powershell
.\.venv\Scripts\python.exe -m streamlit run newsroom_app.py
```

Open [Personal AI Newsroom](http://127.0.0.1:8501). Enter a working title, drop in one or more recordings or PDFs, and paste website URLs one per line. Use **Wklej tekst ze źródła** for an excerpt from a page that cannot be read automatically. The optional editorial angle helps prioritize material. Click **Przygotuj szkic**.

- Audio evidence opens a player at the cited time. PDF evidence shows the page and lets you download the original. Web evidence shows the numbered paragraph saved during import and links back to the original URL.
- The screen shows possible discrepancies alongside the original passages. It checks that both values can be found in different sources before flagging a discrepancy, then leaves passages containing those disputed values out of the drafting prompt. Detection can miss discrepancies, especially in material omitted by excerpt selection.
- Text PDFs work directly. For scanned PDFs without a text layer, add an OCR copy or paste the relevant text. If a source fails entirely, correct it or remove it and retry. Any material imported successfully is saved on disk.
- The named folder under `runs/stories/` contains the original recordings and PDFs, numbered website text snapshots, the source index and, after generation, the Markdown draft. Keep the Markdown file with its `sources/` folder for the relative links to work. A webpage request goes to the provided address. Transcription and drafting are performed locally.

## 5. Run the single-recording CLI

Use your own Polish recording with a clear news angle. The same command works for short excerpts and longer recordings.

```powershell
.\.venv\Scripts\python.exe -m newsroom "C:\Recordings\interview.m4a" --title "Otwarcie nowej czytelni"
```

- The output folder uses `--title` or the recording filename, plus a short suffix for the audio and transcription settings. Ctrl+click the printed folder, transcript, or draft path in Windows Terminal. Redirected output contains plain paths.
- `transcript.json` holds the recording path, file hash, transcription settings, and numbered Polish segments with start and end times in seconds. Rerunning the same audio and settings reuses these segments, including transcripts made before the folder names changed. Add `--transcribe-only` to stop after saving the transcript.
- `draft-qwen3-4b.md` holds the read-aloud script and the cited transcript excerpts by sentence. Listen to the matching sections of the original recording and verify every name, number, date, and attribution before approving a draft. Keep editorial revisions in a separate file because a successful rerun refreshes the generated draft.
- The program checks that each sentence points to existing source segments and rejects common direct-quotation formats. The citation check verifies identifiers. Editorial review must establish whether the audio actually supports each sentence and whether the recording itself makes a reliable claim.
- When a transcript exceeds the single-request budget, the program reads it in chronological sections and selects verbatim excerpts for the draft. It keeps the 4,096-token context and maps references back to the full transcript and original recording. Excerpt selection can omit relevant context, so check important claims against the surrounding audio.

Run one newsroom job at a time. Whisper exits in a separate process before Ollama receives the transcript. Ollama keeps the same model loaded between excerpt-selection requests and unloads it after the final draft. `.\.runtime\ollama.exe ps` shows resident models.

On the inspected laptop, a 12.6-second synthetic Polish recording took about 11 seconds end to end in each of the three formats. A repeat run used the transcript cache. Ollama reported that all 37 model layers ran on the RTX 2060, and the running-model list was empty after generation. In the MP3 and M4A drafts, Qwen added `godzin` to an opening-hours range, making it read like a duration despite citing the correct segment. Include this type of error in the editorial baseline.

A 10-minute synthetic WAV took about 6 minutes 36 seconds on the same laptop with CPU transcription. The draft cited an update at 9 minutes 39 seconds and repeated the superseded opening date. Check for late corrections before approving a draft. Runtime depends on how much speech the recording contains.

## Project structure

| Path | Role |
|---|---|
| `newsroom_app.py` | Local story intake and evidence review |
| `newsroom/__main__.py` | Single-recording CLI and output links |
| `newsroom/audio.py` | Shared transcription worker orchestration and cache |
| `newsroom/transcribe.py` | Faster Whisper worker and segment timestamps |
| `newsroom/draft.py` | Ollama client, structured output validation and draft formatting |
| `newsroom/sources.py` | Audio, PDF, webpage and pasted-text readers |
| `newsroom/story.py` | Source IDs, discrepancy checks and story export |
| `newsroom/prompts/radio_pl.txt` | Polish editorial instructions |
| `newsroom/prompts/select_pl.txt` | Source excerpt selection for longer recordings |
| `newsroom/prompts/conflicts_pl.txt`, `newsroom/prompts/story_pl.txt` | Multi-source comparison and drafting instructions |
| `requirements.txt` | Tested top-level Python package pins |
| `.models/`, `.runtime/`, `runs/` | Local models, runtime and editorial data, ignored by Git |

## Implementation plan

1. **Benchmark transcription and baseline drafting.** Use Whisper Small CPU INT8 and Qwen3 4B as the baseline. Enable CUDA for a separate Large-v3 Turbo trial after installing CUDA 12 cuBLAS and cuDNN 9 libraries. The driver version shown by `nvidia-smi` does not verify those DLLs. Download the second model with `download_model('large-v3-turbo', output_dir='.models/whisper-turbo')`, then run with `--asr-device cuda --asr-model-dir .models/whisper-turbo`. Compare transcription speed, names, Polish inflection, numbers, VRAM and stability. [Faster Whisper GPU requirements](https://github.com/SYSTRAN/faster-whisper#gpu)
2. **Ingest the archive.** Preserve original records and metadata in SQLite. Compare a keyword retrieval baseline with CPU BGE-M3 on the same judged examples. Add ChromaDB if its semantic retrieval measurably improves the relevance of the retrieved style examples. Keep archive examples in a distinct prompt section reserved for style. Build source references entirely from the current story.
3. **Add structured editorial planning.** Build a reviewable claim list with source spans from longer recordings. Add manual speaker labels first and measure WhisperX diarization on interviews with overlapping voices. Map a speaker label to a name only after the editor confirms it.
4. **Suggest and cut setki.** Rank stretches of original audio, present three playable options with context and editable boundaries, then extract the approved ranges with FFmpeg. Use the recording as the authority for quotations and retain start and end times with each clip.
5. **Extend the editorial workspace.** Add editing, regeneration from saved sources and revision history to the Streamlit screen. Store audio references, transcript versions, model settings, draft revisions and approval events in SQLite. Gate broadcast-ready export on explicit editor approval and preserve what evidence was reviewed for the approved version.
6. **Collect corrections and decide on training.** Save human edits paired with model and prompt versions, and label factual versus stylistic corrections. Hold back complete stories for evaluation. Consider Unsloth or QLoRA only after measuring the prompt and retrieval baseline. Plan training separately from the 6 GiB inference budget.

## Baseline evaluation

Start with about 20 representative Polish newsroom recordings across interviews and press conferences. Include clean and noisy audio, overlapping voices, names, dates, and numbers. Use matched manual and assisted assignments and rotate the workflow order where possible to reduce practice effects.

| Target | What to record |
|---|---|
| At least 40% less editorial processing time | Total active minutes through editorially approved output, including source checks and corrections. Compare assisted with manual totals and record wall-clock waiting separately. |
| More than 60% of drafts need only minor corrections | Share with wording or rhythm fixes only. Count changes to factual content, attribution, angle, or structure as substantive. |
| Useful setka among the first three in at least 80% of cases | Share of eligible stories with an editor-accepted clip in the top three. Measure after implementing clip ranking. |
| Zero fabricated quotations and zero unsupported claims in approved output | Audit each quote against the recording and each claim against its cited evidence. Log issues in drafts separately to measure the editorial burden. |

The synthetic smoke test checks integration. Use the real-material baseline to decide whether to change models, build retrieval, or invest in training.
