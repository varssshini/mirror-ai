# V28 - text boxes resize to fit their text (all languages)

**Problem.** A translation longer than the original ("CİNSİ" -> "DESCRIPTION", a short line -> a whole sentence) was
squeezed into the box of the original text. It wrapped in the middle of a word, overflowed, was kept untranslated
("layout deferred"), or the type was shrunk; in the editor you had to drag the handles to make the box larger.

**Now (default, every language of the advanced layout: nl, pl, sv, fr, tr).**
* New `backend/app/engine/tr_layout.py`: starts from the old plan. If the text fits, nothing changes. If not, the box
  grows only as much as needed - first wider (into the free space beside it), then taller (into the free space below).
  It never crosses a table line, a table cell border, another block, a protected area or the page's text column.
  Centred text grows around its centre, right-aligned text grows to the left.
* Used by the PDF (`typeset.py`), shrink-to-fit (`sv_layout.py`), the pre-flight check (`tr_layout.preflight`, wired in
  `pipeline.py`) and the Word export (`docx_export.py`), so PDF, editor and Word agree.
* Editor (`frontend/dutch-editor.js`, `grow()`): while you type, the box widens/heightens by itself within the same
  free space; you can still resize by hand.
* Because blocks now grow instead of shrinking type, "Type reduced to 85 %" no longer appears where a wider box works.

**Not touched.** Prompts, glossaries, language rule files, `dutch_layout.py`, `layout_regions.py` (byte-locked for it/nl).
Italian, German and Spanish do not use the advanced layout, so they are unchanged.

**Locked languages.** The user asked for this for all languages, so the golden files of the locked languages were
re-recorded (fr_digital, fr_scan, en_fr_digital, nl_digital, en_digital): only fit/box/size/overflow/flags changed.
`nl_scan` / `it_scan` goldens could not be re-recorded here (they need Tesseract OCR, not installed) and were already
failing before V28.

**Checked.** 14 stored jobs re-rendered: 8 identical, 6 differ only where a block used to wrap/overflow (now one line).
Tests: `test_v28_tr_layout` (11). Full suite: same 7 failures as before (Tesseract, watermarks, pen signature), none new.
