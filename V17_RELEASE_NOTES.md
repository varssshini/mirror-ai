# Mirror AI V17 - Swedish <-> American English rules

Built on V16 (French frozen). Only Swedish <-> English changes; `languages/fr.py` and French results are untouched
(`tests/test_lock_fr.py` passes).

## What is new

**1. Prompts (`backend/app/languages/sv.py`) follow the client's American English rules.**
* Swedish -> English: US dates ("July 1, 2019", never 07/01/2019), time (kl. 14.00 = 2:00 PM), numbers and currency
  (1 234,56 = 1,234.56; kr / kronor = SEK, never dollars; tkr, mkr, miljard = billion, biljon = trillion), metric units
  kept, American spelling, punctuation inside quotes, serial comma, Title Case headings, vocabulary (apartment,
  elevator, vacation, attorney...), floors, moms = VAT, hen = "they", man, particles, false friends, honorifics.
* English -> Swedish: US numeric dates are month/day/year (03/04/2026 = March 4) written as ISO yyyy-mm-dd, 2:00 PM =
  kl. 14.00, `$` = USD, 1,234.56 = 1 234,56, billion = miljard, trillion = biljon, US units kept, quotes, sentence-case
  headings, honorifics dropped, US terms (sales tax, ZIP code, state, attorney, SSN), floors, Inc./LLC/Corp. kept.
* Both: names, URLs, e-mails, codes, IDs and placeholders are not translated; glossary is strict; fragments use the
  neighbouring text. The old "1 July 2019" date rule was replaced.

**2. Dates, times, amounts and numbers are converted by code (`sv.protect`), not left to the AI.**
The "protect" step hides numbers and dates as placeholders and puts them back unchanged, so prompt rules alone could
never convert them. Swedish <-> English now converts them (like Polish does) before translation:
`2019-07-01`, `20190701`, `1 juli 2019` -> `July 1, 2019`; `kl. 14.00` -> `2:00 PM`; `78 518 kr` -> `SEK 78,518`;
`68,50 kvm` -> `68.50 m²`; `03/04/2026` -> `2026-03-04`; `2:00 PM` -> `kl. 14.00`; `$1,234.56` -> `1 234,56 USD`.
Identifiers (org. numbers, phone numbers, lease numbers), article numbers (4.1.2) and US units are left alone.
A block that is only a date or amount is converted without an AI call. Anything ambiguous (impossible date, 25/03/2026
in a US text, odd separators) is kept as written and flagged for review. Wired in `pipeline.py` for sv<->en only.

## Tests
* `tests/test_v17_swedish_rules.py`: 14 tests pass (dates, times, numbers, currency, units, IDs, flags, prompt content,
  and two end-to-end runs sv->en and en->sv).
* `tests/test_lock_fr.py`: 5 pass (French unchanged). `tests/test_pipeline.py`: 3 pass.
* Unchanged failures that also fail on the V14 baseline on this PC: 4 in `test_v13.Watermarks`, and `test_lock_nl_it`
  `test_it_scan`, `test_nl_scan_with_pen_signature`.

## Honest limits
* No live AI translation was run (no API call here); the end-to-end tests use a fake echo translator. Prompt wording
  is only checked by reading, so send a real Swedish page and I will check the output against the rules.
* Spelled-out dates without a year ("1 juli"), amounts in words, and "miljard/biljon" are left to the prompt.
* "SEK" in English -> Swedish becomes "N kronor" everywhere; a table cell that should read "SEK" needs a manual edit.
* A US date written day/month (25/03/2026) is flagged, not converted. A date such as 03/04/2026 is always read as
  March 4 (US), as the rules say; the reviewer must check ambiguous sources.
* A Swedish number with a space and 3 digits that is not an amount (e.g. "12 345" as a reference) is converted to
  12,345; leading-zero numbers (phones) are kept.
