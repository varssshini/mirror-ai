# Mirror AI V56 - Arabic -> English in place (digital PDFs), and Arabic scans (V55)

Only Arabic changes. The shared instructions sent to the AI, batches, retries and segment limits are the same.

## New: digital Arabic PDFs are translated in place (engine/ar_inplace.py)
- The page stays as it is. Only the Arabic is erased, and the English is put at the same place in the same colour.
  Tables, logos, lines, coloured bars, figures and English labels are not touched.
- Order of work: scan check, repair of text marks and letter tables (on a copy), Arabic runs, paragraphs and cells,
  translation, fitting, erasing, drawing, checking.
- English that is too long first uses free space beside it, then gets smaller, then wraps. Below 70 % it is flagged.
- The finished pages are compared with the original: pixels, erased text, Arabic left over, overlaps, table lines.
  The result is a QA report with pictures (new button "QA report"). It is renewed after "Apply changes".
- Clause numbers drawn as 1-5, 2-5, 3-5 are read as 5-1, 5-2, 5-3. If the order cannot be told, the number is flagged.
- Figures and dates keep the form they have on the page (01/02/2026). V54 wrote them out as February 1, 2026.
- المؤجر is "Lessor" here. Scans still use "Landlord".
- Off switch: ENABLED = False in ar_inplace.py brings back the way of V54.

## New: Arabic scans are read (V55, engine/ar_scan.py)
- The picture of the page is read (Tesseract with Arabic), and the invisible text layer is not used.
- It needs the folders `ocr_ru` (Tesseract) and `ocr_ar` (Arabic data). They are not in git.

## Differences from the written request
- Words are not taken from get_text("words"): on the real sample it cut Arabic words and reversed figures (1435 as 5341).
  The app's own Arabic reader is used and compared with pypdf, letter by letter.
- Letter tables are repaired after the first reading, because that reading needs the joined letter forms.
- Latin words and figures inside an Arabic sentence move with the sentence. Those beside a label stay where they are.
- Calibri is used. Carlito, which has the same widths, is used where Calibri is missing.

## Limits
- English is smaller than the Arabic in narrow cells.
- A form that has each label in both languages shows it twice in English.
- Scans need text recognition first. A document with even one scanned page does not go the in-place way.
- Tested with one real digital document (3 pages, no tables) and one made-up form with tables. No paid translation was run.
- New package: pypdf (pip install -r requirements.txt).
- The unfinished French work is in no version.
