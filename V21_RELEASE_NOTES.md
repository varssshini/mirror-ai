# Mirror AI V21 - right-click menu in the editor

Built on V20. Right-click on the translated page in the editor now opens a menu.

## What is new
* **Right-click on a block:** Edit block (puts the cursor in it), Delete block, Move block, Resize block, Copy format,
  Apply format (greyed out until you have copied a format), Add block here, Deleted blocks (n).
* **Right-click on empty page:** Add block here (the new block goes where you clicked), Deleted blocks (n).
* Restore: deleted blocks are invisible, so they come back from the "Deleted blocks" list that the menu opens.
* The menu closes on Esc, on clicking elsewhere, on resize and on scrolling; arrow keys move through it.
  Shift + right-click still opens the browser's own menu (spelling, paste).
* Works for every language pair that has the rich editor (Dutch, Polish, Swedish, French <-> English).
* Code: `frontend/dutch-editor.js` (`openMenu`), `frontend/styles.css`. No backend change.

## Tests
* **Checked in real Chrome** (Playwright) against the running app, on a Swedish Layout-check job: menu contents on a
  block and on the empty page, Apply format disabled until Copy format, Delete block, restore from the Deleted blocks
  list, Add block here lands where clicked (~15 % / ~85 % of the page), Edit block focuses the block, Esc closes, no
  JavaScript errors. All pass.
* `tests/test_v21_context_menu.py` is that check as an optional test: it skips itself unless Playwright, Chrome and the
  app on localhost:8000 are available (it ran and passed here with Playwright in a scratch folder).
* `test_v19_add_block` 7, `test_lock_fr` 5, `test_v17_swedish_rules` 14 pass.

## Honest limits
* Move block / Resize block / Copy format / Apply format only switch on the same modes as the toolbar buttons (you still
  drag or click afterwards); their drag behaviour was not re-tested here.
* Not tested on a touch screen (no right-click there) or in Safari/Firefox.
* On a page where you right-click while a block's text is selected, the custom menu replaces the browser's copy/paste menu;
  use Shift + right-click for that.
