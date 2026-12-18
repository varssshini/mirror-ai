# Mirror AI V11 — Original Layout Lock & Saved Progress

## V11 corrected build (2026-12-15)

This ZIP supersedes the first V11 package. The original notes below describe the initial release; the corrected-build changes and test evidence in V11_REPAIR_NOTES.md take precedence.

## Running
Extract into a new directory, retain V10 as a backup, then run `start.bat`. Use your existing provider settings or configure them again. For scanned Dutch PDFs install Tesseract with `nld` and `eng` language packs. Use a fresh translation job for the improved layout and letterhead protection. Existing Dutch jobs can use the saved-progress editor, but will not retroactively have the newly extracted geometry or protected regions.

## Changes
- Dutch-only `layout_lock.py`: contact-bearing letterhead cluster detection with repeated-header fallback, full protected top band, source span-size recovery, geometry-based merging of adjacent prose fragments, source line pitch and alignment, fixed raster list markers and source line erasure bounds. A partial tenant initials label can be recovered from the paired label and is flagged for review.
- `pipeline.py`: invoke the layout lock only on Dutch-English translation jobs before translation; remove detected header blocks from the AI payload and model. Region grouping changes the actual extracted segment count, but does not change the API batch algorithm, limits or retries.
- `model.py`, `clean.py`: persist protected page regions and restore their original pixels after Dutch scan cleanup. Digital header objects are excluded from redaction by removing their text blocks from the translated model. Empty protected metadata is omitted for legacy jobs.
- `dutch_layout.py`: no automatic font shrink; preserve source size and original measured prose width; warn for overflow. Original PDF untouched. Existing preflight may retain the source in an unsafe cell or in an unrenderable block; review and correct manually.
- `rich_editor.py`: reject placement into a protected letterhead.
- `editor_draft.py`, `main.py`: GET/PUT per-job draft API, atomic JSON storage in `storage/jobs/<job-id>/editor_draft.json`, independent of PDF generation; validates geometry/formatting and sanitizes HTML; stores current state and up to 30 Undo and 30 Redo snapshots (30 MB request limit).
- `dutch-editor.js`, `app.js`, `styles.css`: Save My Progress button, saved/unsaved indicators, history restore, navigation confirmation, close/reload warning, accessible Delete/Restore block, preserve undo/redo, apply saved but unrendered edits before downloading. No API translation is needed to resume. Save is independent from Apply changes/Download. Original reset state retained in initial_model.json.
- `jobs.py`: Dutch edited exports are staged before replacing existing output; keep prior PDF on render failure and preserve independently saved draft. Legacy export branch retained.
- `tests/test_v11_lock_draft.py`, `tests/test_editor_browser.py`: new tests of protected header, pixel equality, source font size, draft persistence/deletion and header boundary rejection; browser fixture tests Save My Progress payload.

## Checks
29 automated tests passed (including Chromium fixture, with mocked HTTP for the editor). Python compilation and JS syntax passed. On the user's 34-page lease, header regions were detected on 34/34 pages; this is detection only, not a full translation test. On the supplied page 2, eight body/footer blocks were reconstructed; manual English sample text rendered at source-derived sizes with scale 1.0 and no reported overflow; original header pixels matched at 300 DPI inside the detected band. The sample was visually inspected. The accompanying PDF is a rendering verification, not live provider output.

`it.py`, `nl.py`, `translate.py`, `protect.py`, `analyze.py`, `glossary.py` are byte-for-byte identical to V10. Maximum 40 segments, 5000 characters, prior 3 context segments, context limit 300 characters: unchanged. Italian behavior is not intentionally modified; the new layout, draft and export paths are gated to Dutch-English. Live Italian provider regression is not performed.

## Limitations
- Header detection uses OCR contact and repeated-layout heuristics; unfamiliar, image-only, or unusual single-page headers can be missed. No universal pixel-perfect guarantee. Review uncertain regions. The sample header is verified visually and by pixel comparison.
- Scans may only identify approximate font metrics; actual embedded Book Antiqua is not available in the test environment, so Times-style serif fallback remains. Text line breaks and amount of whitespace can differ because translation lengths differ. Complex tables/diagrams, rotated text, handwriting and faint ink may still need review.
- Saving drafts is independent of successful PDF export; hard page clipping errors still block export. Saved progress is restored from the existing job directory, not transferred automatically between separately extracted installations. Keep that directory to resume jobs. Undo/redo history is capped as above. Concurrent edits to the same job from multiple tabs are not conflict-merged.
- Full live AI translation of the 34-page sample and end-to-end browser-to-real-server navigation testing were not performed. Browser interactions were exercised with mocked HTTP and backend draft storage was tested separately.
