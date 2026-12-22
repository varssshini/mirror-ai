# V33 - Turkish editor: "Block p8-28 cannot fit on this page" after reopening a saved draft

**Bug (real job 53e7de9b6ea5, Istanbul renewal lease, tr -> en):** after "Save My Progress" and a reload, "Apply
changes" failed with *Block p8-28 cannot fit on this page without losing text. Resize it or reduce its font size.*

**Cause:** the server's sanitizer stores an apostrophe as `&#x27;`, the browser writes it as `&#39;`. After a reload
the editor compared the saved draft (`&#x27;`) with the block's last applied text (`&#39;`), saw a difference, and
re-sent every block holding an apostrophe as an edit, although nobody had touched it: 49 blocks were sent instead of
the user's 20 real edits. One of them, p8-28, is a stray `'` that OCR read in the bottom margin of page 9 (a box
0.98 pt wide, kept as a print header/footer). Not even one letter fits in that width, so the server refused the save.
The editor's question "Accept layout warnings?" could not help, because that option only lets a block grow downwards.

**Fix (Turkish jobs only, `frontend/dutch-editor.js`):** when the editor compares two versions of a block, `&#x27;`,
`&#39;` and `'` count as the same character. Untouched blocks are no longer re-sent; real edits are sent as before.
Gated on `tr` (source or target), as the language rule requires; the other languages keep the V32 behaviour, which
has the same problem and can be given the same fix if asked. No byte-locked file, prompt or server code was changed.

Checked on the stored job: the real editor in headless Chrome now sends 20 edits (no p8-28) instead of 49, and all 20
pass the server's own fit check (8 of them overflow their box and need the usual "Accept layout warnings").
Tests: new `test_v33_tr_editor_apostrophe` (2; runs the real editor in headless Chrome or Edge, fails on V32, also
asserts that the Dutch editor is unchanged). Lock and Turkish tests: no new failure from this change. They do fail on
the uncommitted French glossary edit in `languages/fr.py` (`test_lock_fr`, and the fr>en prompt in
`test_v27_turkish`), which is not part of V33, and on the 2 known Tesseract tests in `test_lock_nl_it`.
