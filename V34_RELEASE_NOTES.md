# V34 - Editor apostrophe fix for every editor language

The user asked to apply the V33 fix to all languages. V33 had it for Turkish only; it is now on for every language
that has the rich editor and "Save My Progress": Dutch, Polish, Swedish, French and Turkish (`features.ADVANCED`).
Italian and the other languages use the simple viewer, which has no saved drafts, so the bug cannot happen there.

**What the fix does (`frontend/dutch-editor.js`):** when the editor compares two versions of a block, `&#x27;`,
`&#39;` and `'` count as the same character (the server's sanitizer writes the first, the browser the second). After
reopening a saved draft, blocks nobody touched are no longer re-sent on "Apply changes"; real edits are sent as before.
Without it, every block holding an apostrophe was re-sent, and a stray mark in a tiny box (block p8-28 of the Istanbul
lease) made the save fail with "cannot fit on this page without losing text".

This is a deliberate change to the locked languages' editor, asked by the user (like the V28 box auto-resize). It
changes only which blocks the editor sends; translation prompts, language files, layout and every byte-locked file are
untouched, and no golden file changes.

Checked with the real editor in headless Chrome on every stored job that has a saved draft (V32 -> V34 blocks sent):
French 1b68ad3e5b62 4 -> 0, 3c09d69bd2ed 2 -> 1, 4694e3cca07d 39 -> 6, ac6eaea5bd0d 1 -> 1, a35f0dd5c59c 0 -> 0;
Turkish 53e7de9b6ea5 49 -> 20, ba466b30e6f4 1 -> 1, 24ffd34582c6 and 39dd66fcc5ec 0 -> 0. Every block still sent is a
real edit or a reset, and all pass the server's own fit check (some need the usual "Accept layout warnings").
Tests: `test_v33_tr_editor_apostrophe` now checks all five languages in both directions (its V33 assertion that Dutch
kept the V32 behaviour was replaced on purpose). Python tests do not read the editor, so they are as in V33.
