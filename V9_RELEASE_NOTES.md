# Mirror AI V9 — layout-aware development build

Based on V8. New layout processing activates only for Dutch–English and English–Dutch jobs with AI enabled. The Italian module is byte-identical to V4 and V8. All language modules, translate.py, protect.py, glossary.py and frontend are byte-identical to V8. Existing batching (40 segments / 5,000 characters), context, prompts and retry logic are not modified. Shared rendering/model changes support Dutch-specific deferred cells; the existing non-Dutch planner is retained.

## Changes
- `layout_regions.py`: region-first fresh OCR on complex scans; coloured rectangular region detection, ruled-cell grouping, whitespace gutter splitting, local text colour sampling, conservative repeated branding and identifier protection, OCR disagreement warnings, and cell preflight.
- `layout_clean.py`: word-local colour-aware inpainting with rule protection rather than white rectangles.
- `pipeline.py`: Dutch-only refinement and warning integration before translation/rendering.
- `clean.py`, `dutch_layout.py`, `model.py`, `typeset.py`, `jobs.py`: constrain cell fitting, preserve original text when fitting is unsafe, retain proposed translation in editor, regenerate background for edits to deferred cells.
- `tests/test_v9_regions.py`: four new offline tests. All 22 automated tests pass, including existing Chromium fixture and non-Dutch planner isolation.

## Sample audit
Three selected pages from the supplied 34-page lease: 4, 19, 34. Fresh OCR detected 38, 25 and 55 blocks respectively (baseline 50, 8, 41). Cell/colour regions: 25, 7, 8 respectively. Counts are not accuracy measurements. Manual label substitutions rendered with no planner exceptions and one overflow, not a complete translation or full pipeline acceptance test. No live API run was performed. Original sample not altered.

## Limitations / review
- Dense or rotated labels, charts, images embedded in digital pages, merged cells, complex diagrams and logos need manual review. OCR and branding heuristics cannot guarantee recognition of every label or company name. Some low-confidence printed text may be missed. Existing blue footer handwriting removal is retained; general handwriting detection is not solved.
- A cell that cannot safely fit is flagged and retains original text in PDF; proposed translation remains available in the editor. Correct it before exporting if complete target-language content is required. Existing recoverable warning acceptance remains available, but page clipping is rejected. Exact layout and full translation of arbitrary PDFs are not guaranteed.
- No full 34-page live translation, comprehensive visual comparison or live Italian provider regression was performed. Existing editor/browser fixture tests pass; full server acceptance remains pending.
- No added runtime dependencies. Tesseract with eng and nld data is required for fresh OCR. Start with start.bat as in V8; configure provider key, upload original PDF as a new job. Keep V8 backup. Do not reuse earlier job layout metadata.
