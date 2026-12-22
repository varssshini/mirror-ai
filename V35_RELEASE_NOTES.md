# V35 - Browsers always load the current editor

**Bug:** after V34 was installed and the server restarted, the user still got *Block p8-28 cannot fit on this page
without losing text* when downloading the PDF of job 53e7de9b6ea5. The saved draft was unchanged; run through the V34
editor it sends 20 edits without p8-28, run through the V32 editor 49 edits with p8-28. The browser had kept the V32
`dutch-editor.js`: the server sent the page files without any caching instruction, so the browser guessed they stay
valid for hours and reused its old copy, even in a new tab and after a normal reload.

**Fix (all languages; the page files are shared):**
* `backend/app/static_nocache.py` (new) + one line in `main.py`: index.html, app.js, dutch-editor.js, styles.css and the
  other page files are sent with `Cache-Control: no-cache`. The browser asks on every load whether a file changed;
  an unchanged file is answered with a short "304 Not Modified", a changed one is sent again.
* `index.html` loads `/app.js?v=35` and `app.js` imports `./dutch-editor.js?v=35`: a one-time new address, so browsers
  that still hold the V32 copy (stored before the no-cache rule existed) fetch the new one on a normal reload.
  Later versions do not need to change these numbers; the no-cache rule keeps the files current.

No translation, layout, prompt or byte-locked file changed. API answers (previews, downloads) keep their own headers.

Checked on the running server: all page files carry `no-cache`, a repeat request answers 304, the page loads
`app.js?v=35` which imports the V34 editor; job API, previews and downloads answer as before.
Tests: `test_v33_tr_editor_apostrophe`, `test_v19_add_block`, `test_v21_context_menu`, `test_v15_docx_flow` pass;
`test_lock_nl_it` has only its 2 known Tesseract failures. The HTTP workflow tests need Playwright and are skipped.
