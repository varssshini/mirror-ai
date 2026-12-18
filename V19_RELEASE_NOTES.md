# Mirror AI V19 - add a segment (block) in the editor

Built on V18. Deleting a block already existed in the rich editor (Delete block / Restore block / Deleted blocks list);
V19 adds the missing half: adding a block that is not there.

## What is new
* **Add block** button in the editor toolbar. Click it, then click on the page where the new block should go. A block
  appears there with the text "New text" selected; type your text, then Apply edits as usual. Move, Resize, font,
  size, colour, alignment, Copy format and undo/redo all work on it. Esc cancels the "click on the page" step.
* The new block is a normal block: it is drawn into the translated PDF and is flowing text in the Word file (no text
  box). Nothing under it is erased. Its font size and family follow the other blocks on that page.
* Delete block works on added blocks too (it hides them; Restore brings them back). Undo of an add hides the block,
  never loses it; "Reset document" hides added blocks.
* The added block survives Save My Progress, closing the app and reopening the job.
* Backend: `POST /api/jobs/{id}/segments` ({page, x, y} as fractions of the page) creates the block;
  `engine/add_block.py`; `JobStore.add_block`; GET segments now has an `added` flag; the daily log records "ADD" lines.

## Where it is available
Advanced-toolset language pairs (Dutch, Polish, Swedish <-> English). **Not for French**: French is frozen, so the
button is hidden and the server refuses. To switch it on for French, remove `fr` from `FROZEN` in `engine/add_block.py`
and the `'fr'` check in `frontend/dutch-editor.js`.

## Tests
* `tests/test_v19_add_block.py`: 6 tests pass (defaults and position, page edge, bad requests, French refused, block in
  PDF and Word with old text intact, deleted block leaves no trace).
* Real app over HTTP (Layout check, no AI): upload sv -> en, add a block, apply, download: PDF and Word both contain
  the block, 0 `framePr`, original text intact.
* Also pass: V17 Swedish rules (14), French lock (5), Word flow (1), `test_pipeline` (3). `test_lock_nl_it` still has
  its 2 failures that exist on the V14 baseline.

## Honest limits
* The button and the click-to-place step were not clicked through in a real browser here (no browser automation);
  the JavaScript is syntax-checked and the HTTP flow behind it is tested. Please try it and tell me what feels wrong.
* The block is created on the server as soon as you click, so an added block that you never edit stays in the job
  (hidden if you undo or delete it); it only shows in the PDF after you apply your edits.
* A new block cannot be placed inside a protected letterhead area; click lower on the page.
* Not available in the old (non-advanced) viewer used for other languages.
