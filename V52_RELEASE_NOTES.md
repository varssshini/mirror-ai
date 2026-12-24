# Mirror AI V52 - Arabic <-> English (PDFs with real text)

## Prompts
- languages/ar.py holds the client's two modules word for word. Each direction gets only its own; no other language gets
  either. For Arabic they win over the general rulebook (names are transliterated, Hijri dates are labeled, and so on).
- The modules refer to "the glossary", which was not supplied. A short starter list is used (Landlord, Tenant, Lease,
  Section, Article ...) and the usual month names of both naming systems. The user's own glossary wins.

## Reading Arabic
- engine/ar_text.py puts every line back into reading order from the places of the characters on the page.
- engine/ar_glyphs.py: some programs store wrong letters and digits behind a correct page. A Word 2010 file showed
  25,700.50 and stored 45.022,52. The true letter is found from the drawn shape when the same font is installed here
  (each outline is compared). Letters and signs that such a file
  stores as a blank are found the same way, or the block is marked for review. Stored digits that contradict each other in a font that cannot be checked are flagged.

## Figures, written by rule and not by the AI
- Into English: Arabic digits become 0-9, "15/01/2026" = January 15, 2026 (day first), "1447هـ" = 1447 AH, "م" = CE after a
  year and PM after a time, "ر.س" = SAR in front of the amount.
- Into Arabic: amounts, units, references such as 7.2(b) and numeric dates stay as written; June 12, 2026 = 12 يونيو 2026.

## Output
- engine/ar_layout.py: PDF and Word from right to left, Calibri, 12 / 11 pt. Paragraphs start at the other margin; table
  columns and blocks side by side keep their place. Text that needs more room moves the text below it down.
- The segment list and its text boxes follow the direction of the text. Arabic has the simple text editor.

## Limits
- Tested with a stand-in for the AI, not with a paid translation, and with test files made here, not a client lease.
- Arabic scans are not read yet: such pages are copied unchanged and reported; a file with only scans stops before
  anything is sent to the AI. The AI gets text only, no page image.
- A PDF whose font is not installed here is read as stored. A wrong digit that does not contradict another is not noticed.
- Calibri: a PDF printed from a web browser can lose single letters ("ف" for "في"), and this is not always noticed.
  In Word 2010 files a few joined shapes cannot be identified; such a block is marked for review.
- Vowel marks are not passed on. Copying text out of the finished Arabic PDF can give wrong letters; use the Word file.
- Arabic is not locked. The seven locked languages are unchanged. The unfinished French work is in no version.
