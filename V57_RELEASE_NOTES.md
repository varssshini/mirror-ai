# Mirror AI V57 - Arabic: repair of the PDF text layer

Only for documents translated out of Arabic. Prompts, batches, retries and segment limits are the same.

- New step before reading (engine/ar_textfix.py), on a copy (`textfix.pdf` in the job folder). The upload is never written.
- Removes /ActualText (both ways of writing it) and /ReversedChars. A mark that ties text to the document structure
  only loses its /ActualText.
- Letter tables: joined forms become ordinary letters, leading blanks go, ligatures are put in reading order.
  They are turned only when the letters or the drawn shape show that they are the wrong way round.
  Only Arabic entries change, so signs such as the small 2 in m2 stay.
- The copy is used only if: pypdf finds the same letters, every page has the same pixels, the page type is unchanged, and
  the order of the ligatures is certain. Otherwise the original is used and the user gets a warning.
- The simpler repair inside ar_inplace.py (V56) is gone; this step replaces it.

## Limits
- Tested with PDFs made by the tests, with the defects built in. Not tested with a real Ejar / REGA contract.
- It helps only PDFs with these defects. Some stray blanks before vowel marks may remain.
- Scans, and documents with a scanned page, skip this step and go to the scan reader (OCR).
