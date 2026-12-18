# Mirror AI V23 - font, size, line spacing and format options removed (not hidden)

Built on V22, which only hid these controls. V23 removes them for real, as requested.

## Removed
* **Font** selector, **Font size** box, **Line spacing** selector, **Copy format** and **Apply format** buttons:
  deleted from the toolbar (and from the right-click menu).
* The code that only served them: the "Apply formatting to ..." dialog (selection / block / page / document), the
  format painter, the font/size sync, the spacing and scope handlers, and a leftover keyboard check that pointed at the
  dialog (it would have thrown an error on every keypress; found and fixed).
* Code: `frontend/dutch-editor.js` only. No backend change.

## What stays
Bold, Italic, Underline, text colour, Left / Centre / Right / Justify, List, Add block, Delete / Restore block, Deleted
blocks, Move, Resize, Reset document, Edit layout, PDF preview, Find & replace, Undo / Redo, Save My Progress, Apply
changes, and the right-click menu (Edit, Delete, Move, Resize, Add block here, Deleted blocks).
Blocks keep the font, size and line spacing they already have; saved files are unchanged.

## Tests (real Chrome)
* `tests/test_v21_context_menu.py` now checks the five controls are not in the page at all: passes against the live app.
* `tests/test_editor_browser.py` (the older editor regression test: typing, bold/italic, delete/restore, resize,
  find & replace, undo, drafts) had its font / size / spacing / format-painter steps removed and still passes (2 tests).
  It also passed on V21 before the removal, so the editor still works with the controls gone.

## Honest limits
* Fonts, sizes and spacing can no longer be changed in the editor at all. To bring them back, restore the V21 version of
  `frontend/dutch-editor.js` (git tag `v21`).
* "Format options" was read as Copy format / Apply format; Bold, Italic, Underline, colour, alignment and List were kept.
* Not tested in Firefox / Safari.
