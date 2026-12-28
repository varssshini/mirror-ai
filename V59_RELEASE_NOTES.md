# Mirror AI V59 - everything translated from English is Calibri

- Checked from English into French, Italian, Polish, Dutch, Swedish, Turkish, Russian and Arabic, PDF and Word.
  All were already Calibri (since V43) except italic Arabic in the PDF, which came out in Noto Naskh Arabic.
- Cause: Calibri's italic files contain no Arabic letters.
- Now Arabic letters in italic text are drawn in upright Calibri (bold stays bold). Latin words in the same text keep
  their italics. The Word file does the same.
- Only backend/app/engine/ar_layout.py changed. No other language is touched.

## Tests
- tests/test_v59_calibri_from_english.py: a whole document into each of the eight languages, with a stand-in for the AI.
- Full suite on a clean copy: the same 7 tests fail with and without this change (Italian and Dutch scan lock,
  file hashes, four watermark tests).

## Limits
- Arabic has no italics, because Calibri has none for it.
- A character that Calibri does not have (a rare symbol) is still drawn in another font.
- On scans, text that does not change (numbers, names) keeps the look of the scan.
- A font picked by hand in the editor is respected.
