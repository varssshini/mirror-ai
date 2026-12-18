# Mirror AI V22 - simpler editor toolbar

Built on V21. On request, these editor options are removed from the screen:

* **Font** (family) selector
* **Font size** box
* **Line spacing** selector
* **Copy format** and **Apply format** buttons, in the toolbar and in the right-click menu

## What stays
Bold, Italic, Underline, text colour, Left / Centre / Right / Justify, List, Add block, Delete block, Restore block,
Deleted blocks, Move, Resize, Reset document, Edit layout, PDF preview, Find & replace, Undo / Redo, Save My Progress,
Apply changes, and the right-click menu (Edit, Delete, Move, Resize, Add block here, Deleted blocks).

## How
The controls are hidden (`hidden` attribute), not deleted from the page, because the editor code reads and writes them.
So every block keeps the font, size and line spacing it already has, and the saved files do not change. Pasting and
Copy/Paste of text are unaffected. Applies to every language pair that uses this editor (Dutch, Polish, Swedish, French).
Code: `frontend/dutch-editor.js` only.

## Tests
`tests/test_v21_context_menu.py` (optional browser test) now also checks that the five controls are hidden, the other
toolbar controls are visible, and the menu has no format entries: passes in real Chrome. Screenshot checked by eye.
`test_v19_add_block` 7, `test_lock_fr` 5, `test_v17_swedish_rules` 14 pass.

## Honest limits
* Fonts, sizes and spacing can no longer be changed in the editor at all (selection formatting by Bold / Italic /
  Underline / colour still works). If you meant to remove only some of these, tell me and I will put the rest back.
* "Format options" was read as Copy format / Apply format. Bold, Italic, Underline, colour, alignment and List were kept.
