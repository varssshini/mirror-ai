# Mirror AI V47 - French, Italian, Polish, Dutch, Swedish and Turkish are locked

Nothing changes for the user. Before the Russian work the results of these six languages were recorded, to and from
English, so that a change for Russian can never slip into them unnoticed.

- tools/language_lock.py records for each of the 12 directions: the complete instructions sent to the AI and, for a
  digital and a scanned sample page with a stand-in AI, all texts, positions, flags, warnings, PDF pixels and the Word text.
- It also records the fingerprints of the languages' own files (6 language files, 13 engine files).
- tests/test_lock_languages.py (25 tests) fails as soon as anything differs. Recording again is only for a change the
  user asks for in one of these languages, or in all languages.

Limits: recorded on this computer (Windows fonts, no Tesseract). An Italian scan cannot be translated here without
Tesseract; that message is what is locked for it. French is locked as committed; the unfinished French work in the
folder (languages/fr.py and five engine files) is in no version.
