# Mirror AI V48 - Russian <-> English

Only Russian changes. The six locked languages were compared with their recorded results (25 of 25 the same).

## Prompts
- languages/ru.py holds the client's two prompts word for word: Russian -> English (American spelling) and
  English -> Russian (ru-RU). Each direction gets only its own prompt; no other language gets either.
- Where they differ from the mandatory rulebook (names are transliterated, figures are rewritten), they win, for Russian only.

## Numbers, written by rule and not by the AI
- Russian -> English: "1 234 567,89 руб." = "RUB 1,234,567.89", "01.02.2025" = "February 1, 2025", "18:00" = "6:00 PM",
  "695,14 кв. м" = "695.14 sq. m". English -> Russian: the reverse, amounts in running text with the words in brackets.
- An amount whose figures and words differ is translated as written, with a translator's note, and flagged.

## Scans
- A scan whose hidden text is not usable Russian is read again (engine/ru_ocr.py), with pale watermarks washed out for
  the reading only. It needs Tesseract 5 with Russian in the folder `ocr_ru` (tesseract.exe and its DLLs, tessdata/
  rus.traineddata and eng.traineddata). Only Russian looks there. Without it such a scan stops with a clear message
  before anything is sent to the AI. PDFs with real text do not need it.
- engine/ru_layout.py: lines joined into clauses, address lines kept apart, headings bold, one text size; round stamps
  and floor plans stay as in the original. Text that touches a stamp stays in Russian and is reported.
- Reported, never changed silently: lines that could not be read, clause numbers that break the sequence ("4.3" after "4.").
- The rule check knows Russian (lost "не", "обязан" / "вправе"). Russian has the full editor.

## Limits
- Tested with a stand-in for the AI, not with a paid translation. The AI gets text only, no page image, so what the
  prompts say about reading the image is done by the text recognition.
- A poor scan leaves misread letters and digits; compare figures and flagged clauses with the original.
- Remains of a watermark baked into the scan stay visible. Text inside a floor plan is not translated.
