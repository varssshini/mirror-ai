# Mirror AI V7 — PDF fidelity and editor fixes

## Installation and run
Extract to a new folder, keep V6 as a backup, then double-click `start.bat` (Python 3.10+). Open http://localhost:8000. Configure the existing provider/key. For Dutch scans, install Tesseract OCR with `nld` and `eng` language data. Verify `tesseract --list-langs` in CMD; if Tesseract is not on PATH, set `TESSERACT_CMD` to its executable path before launching. Typical Windows installation path: `C:\Program Files\Tesseract-OCR\tesseract.exe`. Use a fresh upload/translation to benefit from OCR repair: existing saved jobs are not automatically migrated. If OCR verification is unavailable, the job reports a warning and falls back to the existing text layer.

## Changes
- `backend/app/engine/dutch_scan.py` (new): independent Dutch/English printed OCR verification, recovery of omitted footer labels, clause marker recovery, estimated serif/sans/mono and bold runs, signature-zone blue ink masking. Avoids treating logo OCR noise as translated text. Preserves the original PDF.
- `backend/app/engine/pipeline.py`: calls Dutch scan verification for real Dutch-English translation jobs; warns on failures; excludes out-of-page single-character OCR noise; retains other languages' workflow.
- `backend/app/engine/clean.py`: Dutch-only 300 DPI background cleanup, wider ink masks and lossless PNG, removes blue pen marks beneath signature labels while preserving recognized printed text and long borders. Digital and Italian legacy processing remain unchanged.
- `backend/app/engine/rich_editor.py`: finite-coordinate validation, 0.75 pt rounding tolerance, clipping only tiny boundary drift, descriptive errors identifying actual block/page for genuinely invalid geometry.
- `frontend/dutch-editor.js`: normalizes editor geometry to page size, fixes selection font display and direct selection/block/page/document font changes, including reverting without Undo.
- `backend/app/languages/nl.py`: additional legal terminology, clause-number and emphasis preservation instructions.
- `tests/test_dutch.py`, `tests/test_editor_browser.py`: boundary and font-reversion regression tests.

## Validation
- 12 automated tests passed, including a real Chromium browser fixture, Dutch direction/numeric tests, PDF formatting and overflow checks, and tolerance checks. Browser test changes font to a new family and back at document and selected-word scope without Undo.
- On the supplied one-page Dutch scan, original OCR had an erroneous `ș` block with y=-14.8779 pt at the logo. Fresh OCR recovered 8 repaired text blocks, a separate `10.` clause marker, and the missing tenant initials label, and estimated serif body text. Both blue handwritten signatures were removed visibly, with logo, letterhead, right border, and printed page number retained. A manually translated fixture was exported with the same 595.2 × 841.44 pt page dimensions and no reported block overflow. Source PDF bytes remained unchanged. The fixture is not a live AI quality test.
- `it.py` byte-identical to V4 and V6; prompt routing isolation test passed. Live Italian translation and production browser-to-server workflows have not been tested.

## Known limitations
- Scanned text font family and bold are estimates, not actual font metadata; exact fonts and wrapping are not guaranteed. The PDF background can retain faint inpainting traces. Only confident blue handwriting in signature/initials footer areas is automatically removed; black handwriting, handwriting elsewhere, and overlapping marks need review. Do not mistake the translated copy for an executed original; signature removal changes its evidentiary appearance.
- Clause marker `10.` is retained visually in the initial scanned export (as original raster ink); it is separated from the editable body and is not duplicate text. Other unclear OCR identifiers or numerical conflicts may require review.
- Live Gemini/provider translation has not been tested here. Font/formatting regressions use an offline browser fixture, not a full authenticated Windows deployment.
- Existing V6 limitations remain: Times/Helvetica/Courier families, approximate format painter, Word export not guaranteed to match rich PDF.
