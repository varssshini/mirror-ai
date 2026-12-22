# V36 - The server ignores edits that change nothing (PDF download no longer blocked by p8-28)

**Bug:** even after V34 (editor fix) and V35 (no-cache page files), the user's browser still sent the 49 edits of the
V32 editor for job 53e7de9b6ea5, and "Download PDF" failed with *Block p8-28 cannot fit on this page without losing
text*. A browser can keep serving its cached copy of the page itself in a new tab, so it never saw V35's new script
address. The fix had to work whatever editor version the browser runs.

**Fix (server side, every editor language - nl, pl, sv, fr, tr):** `engine/edit_unchanged.py` (new) compares each
editor edit with the block exactly as the editor first shows it (the same rules as `initial()` / `clampBox()` in
`dutch-editor.js`; text compared after the server's own sanitizer, so `&#39;`, `&#x27;` and `'` are equal; 0.05 pt
rounding allowed). When text, position and formatting are all unchanged and the block was never rich-edited, the
edit is skipped: no rich re-render, no fit check, no rescan of the page. Real changes, deletions, resets, added blocks
and blocks already edited in the editor go through exactly as before. Hook: 4 lines in `jobs.rerender`.
`rich_editor.py` (byte-locked) is only imported, not changed.

Checked on every stored job with saved progress: the edits the server keeps from the V32 editor are exactly the edits
the V34 editor sends (53e7de9b6ea5: 49 -> 20, 4694e3cca07d: 39 -> 6, 1b68ad3e5b62: 4 -> 0, 3c09d69bd2ed 2 -> 1,
ac6eaea5bd0d 1 -> 1, ba466b30e6f4 1 -> 1), and no edit of the V34 editor is ever skipped.
Then the job itself: the 49 edits the user's browser sends were accepted, the export finished ("Saved 20 edit(s)"),
the draft was marked exported, and the 14-page PDF was downloaded to the user's Downloads folder.
Tests: new `test_v36_unchanged_edits` (5). `test_v11_lock_draft`, `test_dutch`, `test_v8_layout`, `test_v19_add_block`,
`test_v21_context_menu`, `test_v13` hash locks and `test_v33_tr_editor_apostrophe` pass.
