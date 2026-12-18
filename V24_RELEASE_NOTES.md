# Mirror AI V24 - alignment and list options removed

Built on V23. Removed from the editor toolbar, with the code that served them:

* **Left, Centre, Right, Justify** alignment buttons
* **List** (bullet list) button and its code in `toggleStyle`

Code: `frontend/dutch-editor.js` only. No backend change.

## What stays
Bold, Italic, Underline, text colour, Add block, Delete / Restore block, Deleted blocks, Move, Resize, Reset document,
Edit layout, PDF preview, Find & replace, Undo / Redo, Save My Progress, Apply changes, and the right-click menu.
Each block keeps the alignment it already has (taken from the original page), and saved files are unchanged: only the
buttons to change alignment are gone.

## Tests (real Chrome)
* `tests/test_v21_context_menu.py`: no `[data-align]` or list button in the page; Bold / Italic / Underline / colour stay. Passes.
* `tests/test_editor_browser.py` (typing, bold/italic, delete/restore, resize, find & replace, undo, drafts): passes (2 tests).
* Screenshot of the toolbar checked by eye.

## Honest limits
* Text alignment and bullet lists can no longer be changed in the editor. To bring them back, restore the V23 version of
  `frontend/dutch-editor.js` (git tag `v23`).
* A bullet list that already exists in a block's text is kept as it is.
