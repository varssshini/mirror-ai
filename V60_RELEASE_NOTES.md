# Mirror AI V60 - Arabic is locked too

Nothing changes for the user. Arabic, to and from English, is now locked as it is in V59, next to French, Italian, Polish,
Dutch, Swedish, Turkish (V47) and Russian (V51).

- tools/language_lock.py also records Arabic <-> English (instructions to the AI and all results for a digital and a scanned
  sample page) and the fingerprints of languages/ar.py, the six engine/ar_*.py files and ar_form_digits.npz.
- The entries of the other seven languages are unchanged.
- The tool now refuses unknown options; before, a mistyped option recorded everything again.
- tests/test_lock_languages.py now has 33 tests. Recording again is only for a change the user asks for.

Limits
- The Arabic scan is really read, so that test needs the private ocr_ar folder. Without it the test is skipped and only the
  fingerprints protect Arabic scans.
- Known fault, locked as it is: in a digital Arabic PDF that stores its hyphens as "soft hyphens" (U+00AD), a date such as
  2026-02-01 is read as 2026 02 01.
- The unfinished French work in the folder (languages/fr.py and five engine files) is in no version.
