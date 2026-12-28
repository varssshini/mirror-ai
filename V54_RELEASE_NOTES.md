# Mirror AI V54 - Arabic -> English: layout of forms

Only Arabic changes. The instructions sent to the AI are the same as in V53.

- English labels that stand alone at the right margin of an Arabic page now start at the left margin, like the
  translated text around them. Before, they stayed on the right. English in table cells or beside other text stays.
- A clause wrapped twice (long line, short rest, long line ...) is one paragraph and is translated as a whole.
- Letters that some fonts store in their Persian or Urdu form are read as the Arabic letter. A Hijri date written with
  such a letter no longer gets "AH" twice.
- Signs that a right-to-left program moved are put back: ".ID No" = "ID No.", "966...+" = "+966...".

## Tests
- tests/test_v52_arabic.py: 16 tests, one of them new for this layout.
- A real 3-page document was replayed with its saved translations, not with a new paid translation.

## Limits
- Arabic scans are still not read. Tables, colours and logos of a scanned lease can only be kept once they are.
- A form that has each label in both languages shows it twice in English.
- The unfinished French work is in no version.
