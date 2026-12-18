# V10 — Dutch scan completeness and signing-region repair

Build based on V9. Extract to a new folder, use start.bat and create a fresh Dutch-English job. Tesseract with nld and eng data is required for scan repair. No new runtime dependencies.

## Changes
- dutch_scan.py: blue-ink mask limited to detected signing and footer regions; fresh OCR on cleaned scan; targeted short-label OCR and paired initials-label recovery with explicit uncertainty flag; recovery no longer requires four words; separate bracket-numbered rows using original marker baselines, with conservative no-data-loss guard; avoid duplicated numeric markers when original already contains the number.
- layout_regions.py: same signing OCR recovery for complex scans; separate bracket-numbered rows; restrict company suffix protection to recurring header branding rather than arbitrary body phrases; flag unchanged or missing translations for review.
- clean.py: use signing-region ink removal for Dutch scanned exports, in addition to existing footer cleaning.
- pipeline.py: collect Dutch completeness warnings. Existing translation API, prompts, numeric protection, cache, batching and retry code unchanged.
- frontend/dutch-editor.js: display review reasons in comparison strip, counts in exact preview and download confirmation.
- tests/test_v10_completeness.py: three new unit tests.

## Verification
- Existing V9 suite: 22 tests passed (see V10_TEST_RESULTS.txt).
- Three new tests passed: signing mask/neutral line preservation, independent numbered rows, unchanged translation review and body company sentence protection.
- Python compile and JavaScript syntax check passed.
- Byte comparison to V9: it.py, nl.py, translate.py, protect.py and analyze.py unchanged. New branches are Dutch-only or within Dutch-only modules. Live Italian API regression not performed.
- Actual source lease page 7 (isolated page): detected all six annex rows separately, two `op` and one separate `te`, plus `te Den Haag (verhuurder)`; recovered `Paraaf huurder:` from partial OCR with paired-label evidence and review flag. Blue signature strokes largely removed in cleaned raster preview; faint ink residue remains. This is extraction/cleanup validation, not live AI translation or full export validation of the 34-page document.

## Limitations
- Blue-ink removal is heuristic and limited to detected signing regions; black handwriting, marks outside those regions, overlapping printed text, and faint residue need review. Does not guarantee every handwritten mark is removed.
- List splitting currently targets bracket-numbered lists with separate marker column and matching OCR lines. Wrapped or uncertain rows retain existing grouping rather than silently dropping content.
- Low-confidence OCR, unrecognised labels, graphics, text within dense tables, and layout-deferred translations may remain. Unchanged translation warnings can include legitimate unchanged names. Review and edit before export.
- No final OCR pass added. No live provider calls or full 34-page translation performed. Font matching remains approximate; no universal font-size fix in this release.
- The original source PDF is not modified. Italian workflow remains routed through existing branches; full live regression not verified.
