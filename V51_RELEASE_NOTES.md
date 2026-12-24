# Mirror AI V51 - Russian is locked too

Nothing changes for the user. Russian, to and from English, is now locked as it is in V50, next to French, Italian,
Polish, Dutch, Swedish and Turkish (V47).

- tools/language_lock.py also records Russian <-> English (instructions to the AI and all results for a digital and a
  scanned sample page) and the fingerprints of languages/ru.py, engine/ru_ocr.py and engine/ru_layout.py.
- New option `--add`: records only a newly added language. The entries of the other six languages are unchanged.
- tests/test_lock_languages.py now has 29 tests. Recording again is only for a change the user asks for.

Limits
- Recorded on this computer (Windows fonts, no Tesseract). The Russian sample scan has a good text layer; re-reading a poor
  scan is covered by the fingerprint of ru_ocr.py and by tests/test_v48_russian.py, not by a recorded page.
- Known fault, locked as it is: English -> Russian takes a percentage in brackets after an amount, "$28,000.00 (10%)", for
  the amount in words and adds a wrong translator's note that figures and words differ.
- The unfinished French work in the folder (languages/fr.py and five engine files) is in no version.
