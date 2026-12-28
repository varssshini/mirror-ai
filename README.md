# Mirror AI — layout-preserving PDF translation

Upload a searchable PDF (born-digital, or a scan already processed by your OCR tool) and get it back
translated **with the same pages, paragraphs, tables, blanks, check boxes and signature blocks in the same place**,
as a PDF, an editable Word document and a side-by-side review PDF.

## Run it

```bat
start.bat
```
The first run creates `.venv` and installs `requirements.txt`; then it opens http://localhost:8000.
The window closes by itself and the app runs in the background; `stop.bat` stops it.

Manual start:
```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --port 8000
```

## Add an AI key
Open **AI keys** in the app and paste a key for Claude (Anthropic), ChatGPT (OpenAI), Gemini (Google),
or any OpenAI-compatible server (Ollama, Mistral, DeepSeek…: give its base URL). Keys are written to `.env`
in the project folder:

```
ANTHROPIC_API_KEY=...
OPENAI_API_KEY=...
GEMINI_API_KEY=...
COMPAT_BASE_URL=http://localhost:11434/v1
```
**Layout check** needs no key: it redraws the original text, so you can confirm a document's layout
comes back right before paying for a translation.

## How it works (`backend/app/engine`)

| Stage | File | What happens |
|---|---|---|
| 1. Read layout | `analyze.py` | Characters → words → lines → paragraphs with exact boxes, first baseline, indent, line pitch, alignment (left/center/right/justify), font size, bold/italic runs, colour. Table cells are found from ruling lines (vector drawings, or OpenCV line detection on scans). Scanned pages: bold and ink colour are measured from the pixels, because an OCR layer carries no style. |
| 2. Protect | `protect.py` | Blanks `____`, dot leaders, ☐, numbers, amounts, dates, references, e-mails and URLs become `⟦n⟧` tokens, so the AI can't change or drop them. |
| 3. Translate | `translate.py` | Segments go out as JSON with ids (structured output), with neighbouring context and a glossary (built-in French→English lease terms + yours). Every answer is checked for ids, tokens and balanced tags; failures are retried one by one. Repeated headers/footers are translated once. |
| 4. Lift text | `clean.py` | Digital pages: text removed with redactions that keep images and vector lines. Scans: text pixels inpainted, with table rules protected. |
| 5. Set type | `typeset.py` | Each translation goes back into its original box: same start point, alignment, indent and pitch. If it's longer, it first grows into free space (right for one-liners, downwards to the next element), then shrinks in 3 % steps, never below 60 %. |
| 6. Word | `docx_export.py` | One Word page per PDF page; the cleaned page sits behind the text, and each paragraph is an editable frame at its exact position. |

The proof screen lets you review both pages side by side, hover to match paragraphs, edit any
translation and apply the changes. Only the typesetting step runs again; there's no new AI call.

## API
| Method | Path | |
|---|---|---|
| GET | `/api/config` | languages, providers (+ whether a key is set) |
| PUT | `/api/providers/{id}` | save key / default model / base URL |
| GET | `/api/providers/{id}/models` | live model list from the provider |
| POST | `/api/jobs` | multipart: `file`, `source_lang`, `target_lang`, `provider`, `model`, `outputs=pdf,docx,review`, `glossary`, `use_default_glossary`, `effort` |
| GET | `/api/jobs`, `/api/jobs/{id}` | status, progress, warnings, stats |
| GET | `/api/jobs/{id}/download/{pdf\|docx\|review\|original}` | files |
| GET | `/api/jobs/{id}/pages/{original\|translated}/{n}.jpg?w=900` | page previews |
| GET/PATCH | `/api/jobs/{id}/segments` | read / edit translations, then re-render |
| DELETE | `/api/jobs/{id}` | delete a job and its files |

## Samples
`samples/` has a 2-page French residential lease, both as a digital PDF and as a scan with an invisible
OCR layer. Regenerate them with `.venv\Scripts\python tools\make_samples.py`.

## Limits worth knowing
- Line breaks *inside* a paragraph differ from the original (the words are different). Paragraph
  positions, tables, pages and blanks stay where they were.
- Scanned pages need an OCR text layer. A page without one is flagged and copied unchanged.
- Right-to-left scripts (Arabic, Hebrew) as a **target** language need a shaping engine; that isn't included yet.
- AI translation of a binding lease should still be checked by a qualified person. The side-by-side PDF is made for that.
- PyMuPDF is AGPL-3.0: fine for internal use; for a public hosted service, check the license (or buy a commercial one).
