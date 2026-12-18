# Mirror AI V20 - Add block enabled for French

Built on V19. On request, the **Add block** editor feature (V19) is now also available for French (fr <-> en).

## What changed
* `backend/app/engine/add_block.py`: `FROZEN` is now empty (French was in it).
* `frontend/dutch-editor.js`: the line that hid the Add block button for French jobs is removed.
* `tests/test_v19_add_block.py`: the "French is refused" test became two "French works" tests (fr -> en, en -> fr, and
  rendering into the PDF of a French job).

## What did NOT change
French stays frozen for everything else: `languages/fr.py` is byte-identical and French translation results are
unchanged (`tests/test_lock_fr.py` passes, 5 tests). Only the optional editor button is new for French.

## Tests
* `test_v19_add_block`: 7 pass. `test_lock_fr`: 5 pass. `test_v17_swedish_rules`: 14 pass.
* Real app over HTTP on `samples/bail_habitation_digital.pdf` (fr -> en, Layout check, no AI): add a block, apply,
  download. The PDF and the Word file both contain the block ("Ajouté à la main"), the original lease text is intact,
  0 `framePr` in the Word file.

## Honest limits
Same as V19: the button and click-to-place were not clicked through in a real browser here; a block you never edit
stays in the job (hidden if undone or deleted) and only shows in the PDF after you apply your edits.
