# Mirror AI V43 - one house font for all translated text, every language

## The rule

- Translated text in the PDF, the review PDF, the Word file and the editor is **Calibri** (bold / italic as in the source).
- Headers 12 pt, all other translated text 11 pt.
- A document whose own body text is below 9 pt keeps that scale: headers 9 pt, text 8 pt.
- It applies to **every language**, including Dutch, Italian and Polish. (The rule sheet excluded those three "until I say
  so"; the user said the instruction is common to all languages.)
- A header is decided by the source block's own style: bold, at most 12 words and no final full stop; or type at least
  15 % above the page's body median; or a short numbered heading, capitals title or table-of-contents entry.
- Text that is not translated (kept as in the scan, logos, signatures) keeps its own look.

## Layout

The type is never shrunk. A block that does not fit grows wider, then taller; the text below moves down into the free
space of the page, and a full page closes up its line spacing. A block that still collides is flagged for checking.
The same happens again when you press Apply in the editor. The older rule that left a too-long block as the original
scan text (Swedish, French, Turkish) no longer applies: every translated block is set.

## Also fixed

Calibri in a PDF could read back wrongly ("notice" as "noƟce", spaces as no-break spaces), which breaks search and
copy-paste. Both PDF paths now read back exactly (`engine/calibri_pdf.py`).

New: `engine/house_style.py`, `engine/calibri_pdf.py`, `tests/test_v43_house_style.py`.
Reference files re-recorded on purpose (fit data only): the six digital ones. rich_editor.py hash re-recorded.

## Measured on copies of two of your Turkish leases

- 16 pages, 10 pt original: 11/12 pt, 1 block flagged, no translated block over another.
- 8 pt original: 8/9 pt, 2 blocks flagged, no translated block over another.
(Before the move-down step and the small-document scale: 22 and 18 colliding blocks.)

## Limits

- Needs Calibri (or Carlito) on the computer running the app; without it the old fonts are used and a warning is shown.
- Text that moved down can sit a little away from its position in the original.
- A block moved down is not checked against stamps or pictures everywhere: look over scanned pages.
- Not tested with a live AI. Jobs translated before V43 are unchanged; upload again. Restart the app.
