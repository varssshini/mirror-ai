# Mirror AI V5 — Dutch enhancement (development build)

## Start on Windows
1. Extract the entire ZIP into a new folder. Keep V4 as a backup. Do not overwrite an active V4 installation.
2. Install Python 3.11+ if needed, then double-click `start.bat`.
3. Open http://localhost:8000. Configure your existing Gemini/Claude/OpenAI-compatible API provider in Settings. No API keys are included.
4. Choose **Dutch → English** or **English → Dutch** explicitly. Select the document and optional word list, then translate. Layout-check mode is offline and does not translate.
5. On Dutch jobs, click a translated block to edit it in place. The original is read-only. Select characters or words for inline formatting. Choose the font scope before changing a font or size. Move/Resize are drag modes activated by their toolbar buttons. Apply changes to regenerate the PDF. PDF preview opens the most recently exported PDF; use it to verify exact output. Keep the original and your previous exports.

## Architecture and modifications
V4 uses FastAPI, a background job queue, PyMuPDF text/layout analysis, scan inpainting, language profiles, protected tokens, model adapters and a vanilla-JS viewer. V5 extends this design without changing dependencies or `it.py`.

New files: `backend/app/languages/nl.py`, `backend/app/engine/rich_editor.py`, `frontend/dutch-editor.js`, `tests/test_dutch.py`, `tests/test_pipeline.py`, this release note.
Modified: `backend/app/engine/pipeline.py`, `translate.py`, `model.py`, `typeset.py`, `docx_export.py`, `backend/app/main.py`, `jobs.py`, `frontend/app.js`, `styles.css`. `requirements.txt`, Italian profile, OCR extraction, startup script, provider settings, sample files and V4 documents are retained.

## Implemented
- Direction-specific formal nl-NL and en-GB prompts; protected deterministic formatting of numbers/dates/units/currencies, structured identifiers and exact boundary glossary entries. Failed placeholder validation falls back to source text and flags the block rather than inventing a value.
- Dutch-only visual editor with compact original comparison, selection-level bold/italic/underline/font/size/colour, block alignment and line spacing, scope controls, lists, drag-based block movement and resizing, deletion/restoration, find/replace, block-level format painter, undo/redo, reset, and a PDF preview link. Source page dimensions remain fixed.
- Rich edit data persisted in model JSON. Export uses restricted HTML through PyMuPDF, selectable text and embedded PDF renderer fonts. Save rejects edited blocks that cannot fit without shrinking. Browser highlights possible overflow and overlapping block rectangles. Existing PDF/review/Word exports retained.

## Tests executed
- `python tests/test_dutch.py`: PASS, 7 tests. Both numerical directions, signs, dates, identifiers, glossary boundaries, missing/extra token detection, rich PDF text, bold/colour/font size, Dutch characters, list text, deletion, overflow rejection and HTML sanitisation.
- `python tests/test_pipeline.py`: PASS, 3 tests. Both directions with a mock provider, direction-specific prompt isolation, digital output and original preservation, OCR-layer scanned sample layout-check.
- `python -m compileall -q backend`: PASS.
- Node ES module syntax checks for `app.js` and `dutch-editor.js`: PASS.
- Actual local FastAPI upload, layout-check, rich edit API, PDF export and byte-for-byte original preservation: PASS.
- Italian `it.py`: byte-for-byte identical to V4. An offline Italian test against unmodified V4 produced identical document model (excluding new optional rich field), extracted PDF text and rendered pixels. This is not a live AI translation regression.
- Browser automation: BLOCKED by the environment's Chromium policy (`ERR_BLOCKED_BY_ADMINISTRATOR` when opening the local server). No claim of browser interaction testing is made.

## Limitations / decisions to review
This is an implementation/development build, not a fully verified production release. No live API keys were provided, so actual Dutch language quality, legal accuracy, and live Italian regression remain unverified. The browser's advanced interactions require manual acceptance testing. Browser editing uses a cleaned page image plus editable text overlays, so typography, line breaks, and baseline placement can differ from final PDF; inspect the actual PDF preview. Initial translation uses the existing layout-fit engine; only rich edits use strict no-shrink fit. Fonts are limited to generic serif/sans/mono (Times/Helvetica/Courier classes); exact Arial/Calibri/Times New Roman embedding is not promised. The font family used by the browser may differ from the embedded PDF font. Format painter copies block-level family, size, alignment and spacing only, not full mixed inline styling. Find/replace is case-insensitive and matches within text nodes; phrases spanning separate styled runs may not match. Resize uses a drag mode, not dedicated corner handles. Undo/redo is session-based, and reset defaults to the entire translated document with a confirmation dialog; it clears history. No unconfirmed search options or additional language-variant controls were added. Line spacing uses block scope; text colour uses selection scope. PDF rich formatting is the priority; Word export retains edited plain text and block geometry but does not guarantee all rich inline styles. Original scans must already have OCR text; raw image-only scans still require OCR before upload. Numerical protection is conservative for ambiguous separators and structured identifiers; manually verify unusual identifier formats and any review flags. The editor does not guarantee exact layout fidelity for complex PDFs, tables, rotated text, or overlapping blocks. Existing V4 jobs may need retranslation to generate the editor background and initial snapshot. No automated browser testing, exhaustive visual parity tests, or comprehensive legal linguistic review was completed.

## Run offline checks
From the extracted root after installing dependencies:
```
.venv\Scripts\python tests\test_dutch.py
.venv\Scripts\python tests\test_pipeline.py
```
