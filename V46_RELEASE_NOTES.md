# Mirror AI V46 - correct ordinal numbers (1st, 2nd, 3rd) in every language

## What was wrong

Numbers are hidden from the AI so that it cannot change them. It therefore wrote "th" after a number it could not see:
"1th lease year", "2th lease year", "1th Floor", "13nd month" (all from real translated leases).

## What is new

- engine/ordinals.py corrects the ending after the real number is back: 1st, 2nd, 3rd, 4th, 11th-13th, 21st, 22nd ...
  Only the ending changes, never the digits. A raised ending stays raised.
- An ordinal point left in English is corrected too: "the 13. month" -> "the 13th month". List numbers are not touched.
- It runs for every source language. Wrong English endings are corrected for every target language; into French
  "1ème" becomes "1er" / "1re", into Dutch "1de" / "2ste" become "1ste" / "2de".
- The rule is also in the mandatory rules sent to the AI (common_rules.py, rule 3).
- Postal codes ("SW1A 5ND", "1012TH") and clause numbers stay as they are.

## Tests

- 6 new tests, one of which sends seven source languages (fr, tr, sv, pl, nl, it, de) through the whole program with a
  stand-in AI that always writes "th".
- Tried on the 2,577 texts of the saved translations: only real mistakes were changed (6 endings in 3 documents).
- Full suite: the same 5 failures and 1 error as before (Tesseract / this computer).

## Honest limits

- Translations made before V46 are not changed. Correct them with Find & replace, or translate them again.
- Other wrong forms in Swedish, Polish, Turkish etc. as the TARGET language are covered by the AI rule only.
