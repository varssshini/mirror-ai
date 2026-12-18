# Mirror AI V8 — Dutch layout fidelity

Based on V7. Start with start.bat; use a fresh upload for the new initial layout. Existing jobs retain saved geometry until translated again. The Dutch editor is available only for nl→en and en→nl. Italian language module, translation prompts, glossary and legacy typesetting route remain unchanged. No new runtime dependencies.

## Changes
- Dutch-only layout planner: original baseline, line pitch, paragraph anchors and original width first; use bounded nearby whitespace before reducing size. Retain centre/right anchor and limit automatic scaling to 85% of source size. If text cannot fit physically within a page at this size, fail with an identified layout error rather than silently clipping. This is an intentional readability tradeoff; unusually long translations may need editing or a larger source area.
- Store fitted geometry and spacing; editor starts with actual fitted values rather than fixed 1.15 spacing or arbitrarily enlarged source bounds. Preserve indentation for block edits. Scanned font matching remains approximate.
- Right pane defaults to exact rendered PDF layout for completed jobs. Click a block or Edit layout to edit directly; Apply changes returns to exact PDF view. Editing uses browser text rendering, which may still differ in wrapping from MuPDF's output. The original wording strip and formatting tools remain.
- Accept warnings: when applying edits, users can accept recoverable overflow. The renderer can extend the drawn text down within the physical page without changing the stored block rectangle or font size; this may overlap following content and is explicitly warned about. If all text cannot fit on the physical page, acceptance cannot override the error. The PDF download link in the editor confirms unresolved warnings; it applies unsaved edits first. Existing job history direct downloads are unchanged.
- Initial overflow warnings no longer refer to legacy 60% scaling for Dutch. The warning count is refreshed after edits. The browser detects possible overlaps on the active editing page; no guarantee of global overlap-free output.

## Files
New: backend/app/engine/dutch_layout.py, tests/test_v8_layout.py, V8_RELEASE_NOTES.md, V8_TEST_RESULTS.txt.
Changed: backend/app/engine/typeset.py, rich_editor.py, pipeline.py, backend/app/main.py, backend/app/jobs.py, frontend/dutch-editor.js, frontend/styles.css.

## Validation
18 automated tests passed (including Chromium fixture, bidirectional offline pipeline, original baseline/spacing, neighbouring-block limits, centred anchor, accepted overflow text retention and rejection of physical page clipping). Italian it.py is byte-identical to V4 and V7; test verifies Italian uses legacy planner. Dutch translation prompts, batching, OCR and scan cleaner unchanged from V7. No live AI provider call was made. The actual sample was freshly OCR-repaired and rendered using the manually reviewed V7 English text. All reviewed paragraphs were present and page dimensions matched; 0 blocks flagged for overflow, 1 block at 96% font size, all other rendered blocks at 100%. Exact browser-to-server interaction and a broad set of real-world PDFs remain unverified. Faint scan residues and approximate font identification remain possible.
