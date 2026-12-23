# Mirror AI V42 - money and areas written the English way (translations into English)

## What is new

For every source language, when the target is English:

- currency: symbol or code before the number, comma for thousands, point for decimals
  (28,00 $ -> $28.00, € 1.250,00 -> €1,250.00, 1 250,00 zł -> PLN 1,250.00, 204.800,00 TL -> TRY 204,800.00,
  78 518 kr -> SEK 78,518);
- areas: English words, abbreviations and number format (pi² -> sq. ft., pieds carrés -> square feet);
- currency names, amounts in words and rates are asked of the AI in English;
- warnings with page numbers for a bare $, kr or zł, and when words and figures disagree (the figures are kept).

Digits never change and nothing is converted. Numbers without a currency or area unit are not touched, except an amount
standing alone in a block or table cell. For other target languages figures stay exactly as in the source (V38).

**This replaces rule 3 of the client sheet for English targets** ("figures exactly as in the source").

New: `engine/english_figures.py`; addendum `ENGLISH_FIGURES_RULES` in `languages/common_rules.py`.
Reference files re-recorded on purpose (only the amount changed): fr_digital, fr_scan, nl_digital, it_digital.
Older tests that expected source-style figures into English were updated.

## Tests

219 unit tests or so: the failures left are the ones already present on V38 (Tesseract / this machine).
End to end with a fake translator, fr, tr, sv, pl, nl and it into English: no source-style forms left in the PDF.

## Honest limits

- Not tested with a live AI: names of currencies and amounts in words depend on the model.
- A table cell holding only a number such as "41 853" (no unit) in a scanned page is retyped from the OCR reading:
  check figures on scans.
- The words-against-figures check reads English number words next to the figure; other layouts rely on the model.
- Jobs translated before V42 are unchanged; upload again.
