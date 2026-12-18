# Mirror AI V6 — Advanced Dutch-English editor

## Start
Extract the complete ZIP into a new folder. Keep V4/V5 as backups. Double-click `start.bat` on Windows; open http://localhost:8000. Configure your existing provider API key in Settings. Select Dutch → English or English → Dutch explicitly. Layout-check mode is available without an AI key. Existing Italian jobs continue to use the legacy editor and translation module, unchanged by V6.

## Changes relative to V5
- `frontend/dutch-editor.js`: redesigned Dutch-only editor, direct editing, read-only original highlight and compact plain-text strip, font scope confirmation dialog (selection, block, page, whole document), visible move grip and four resize handles, one-step history for document-level operations, reset with confirmation, find/replace across adjacent formatted runs, format painter, live warnings, PDF preview applies pending edits first.
- `frontend/styles.css`: Dutch-only two-column document comparison with bottom strip and top controls; full-screen layout; scope dialog and drag handles.
- `frontend/app.js`: Dutch-specific comparison visibility labels and keyboard routing.
- `backend/app/main.py`: initial segment metadata for reset; only Dutch-English jobs receive this metadata.
- `backend/app/engine/rich_editor.py`: persist edited block-level colour, bold and italic in PDF rendering.
- `tests/test_editor_browser.py`: optional Chromium/Playwright fixture-based editor interaction test.
- `V6_RELEASE_NOTES.md`: this guide. V5 release notes are retained for architectural context.

## How to edit
Click any translated block to show its source wording in the bottom strip. Type in the block itself. Select characters or words before using inline formatting. With no selection, bold/italic/underline and colour act on the block. Change family or size and choose the required scope in the dialog. Select alignment or line spacing to apply to the block. Copy format, select a destination and Apply format; formatting is copied, not text or geometry. A mixed-style source is represented by the style at the start of the selection (or block style if nothing is selected). The four corners resize the box; drag the top blue grip to move it. The deleted-block placeholder restores the same block via Restore block. Find & replace searches translated text only, case-insensitively. Apply changes to regenerate exported files. PDF preview also applies pending changes. Undo/redo is session-based and reset restores the entire document with confirmation. Reset and Replace All are single undoable actions.

## Verification
- Ten original V5 offline unit/integration tests passed, covering numbers, dates, identifiers, glossary, both directions with a mock provider, rich PDF text and styling, scan workflow and overflow rejection.
- New Chromium fixture test passed: selection highlighting, original strip position, word bold/italic, selected-text size, document font scope with undo/redo, line spacing, format painter, delete/restore, corner resizing, find/replace all and undo, reset and undo. The test loads the actual frontend module, styles and viewer HTML into a controlled browser fixture, not a live server session.
- Python compile and Node module syntax checks passed.
- Italian `it.py` verified byte-for-byte identical to V4. V6 Dutch prompts are unchanged from V5. No live AI calls or legal-quality evaluation performed.

## Limitations
This is a development build, not a fully validated production release. The advanced editor remains restricted to Dutch-English jobs; Italian retains its original editor. Actual live-provider translation, full browser-to-server end-to-end interactions, exact PDF visual parity and all toolbar combinations need acceptance testing. Only Times/Helvetica/Courier font classes are offered; browser and PDF font metrics may differ. Format painter samples a representative style rather than reproducing arbitrary mixed formatting patterns. Search supports adjacent text runs but does not normalise paragraph breaks. The original scan support is inherited (image-only scans need OCR). Word export does not guarantee all rich formatting. Undo/redo history is not persisted across browser reloads. PDF export rejects overflowing edited blocks rather than silently shrinking; inspect the PDF preview for layout differences and manually resolve overlaps. No additional runtime dependencies or API credentials are included. Playwright is only an optional test dependency.

## Run tests
From project root after installing requirements: `python -m unittest discover -s tests -v`. Optional browser test needs Playwright and Chromium (set CHROME_PATH to browser executable; otherwise defaults to /usr/bin/chromium). The test skips when these are unavailable.
