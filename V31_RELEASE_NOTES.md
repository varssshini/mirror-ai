# V31 - Turkish: OCR re-read, OCR repair, client prompt rules and heading glossary (Part A)

Turkish only. Other languages, their prompts, batching and every byte-locked file are unchanged.

* `engine/tr_ocr.py` (new): scanned pages whose text layer is damaged are read again with Tesseract `tur+eng`, like
  the Polish reader (pl_ocr.py untouched; its executable search is reused). On by default for Turkish sources,
  `MIRROR_TR_REREAD=0` switches it off. Needs `tessdata/tur.traineddata`, which is NOT shipped and was not downloaded:
  get it from https://github.com/tesseract-ocr/tessdata_best/raw/main/tur.traineddata (or tessdata_fast). Without it
  (or without Tesseract) the job continues with the existing text and the warning list says why.
* `engine/tr_repair.py` + `engine/tr_words.py` (new), applied to scanned Turkish pages before protection:
  `1$ I$ l$ I; 1;` at a word start -> İş; inside words `$ }` (and `j` between vowels / before a consonant) -> ş,
  `6 b` -> ö, `0` -> ö/o, only when exactly one reading is a known word; otherwise the word is left and listed as
  unclear (also words with ^ ? §). A single 8 before Blok/Block -> B; BE5 -> BEŞ. Amounts in words are read (also
  joined and garbled), compared with the figure, and when damaged or different rewritten in English FROM THE FIGURE;
  unreadable ones are only reported. Every repair and doubt is a job warning with its page.
* `languages/tr.py`: the client's rules (İşbu, İş Merkezi, ordinals 1st/2nd never 1th, amounts and "5 (BEŞ)", names
  and street abbreviations kept in one form, strict term list, headings translated once) added to the tr -> en
  prompt; the earlier choices that contradicted the strict list were aligned (Leased Premises, Rent Amount, Eviction).
  GLOSSARY now holds the strict terms and ~40 standard lease headings, in normal and Turkish capitals.
* `pipeline.py`: one call (`tr_repair.repair_model`) for Turkish sources.

Not changed on purpose: dates and amounts keep the V29 conversion in code (they travel as placeholders; the client's
"stays as written" is read as "the model never changes them").

Tests: `test_v31_turkish_ocr_repair` (22). Full suite: same 7 known failures as before, none new.
