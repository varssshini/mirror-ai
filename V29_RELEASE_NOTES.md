# V29 - Turkish -> English: numbers, currency, dates and time rules

Only Turkish (`languages/tr.py`) and its tests changed. Other languages, prompts and shared code are untouched.

* **Prompt (tr -> en):** the client's "NUMBERS, CURRENCY, DATES AND TIME (Turkish source)" block was added in full next to
  the existing rules (rule 8 was reworded so it no longer contradicts it). The en -> tr prompt is unchanged.
* **Code (`protect`)** now does what the block says, because numbers never reach the AI as text:
  * numeric dates -> month name: `01.07.2026` = July 1, 2026 (was `07/01/2026`); `12/11/2025` = November 12, 2025;
    ranges are converted date by date;
  * times: `14:30`, `saat 14.30` -> `2:30 PM` (`00:15` -> `12:15 AM`, `12:00` -> `12:00 PM`); `HH.MM` is only read as a
    time after the word "saat", so clause numbers like 5.30 are safe; vague times and TSI are left to the model;
  * ordinal periods before Kat, Sokak, Cadde, Daire, Bolum, Yil ... : `6. Kat` -> `6th`, `2754. Sokak` -> `2754th`;
    a list marker such as `1. KIRACI ...` is not touched;
  * a figure that disagrees with the amount in words next to it is flagged for review, which also catches the sign
    TL misread as the digit 6 (`616.000,00 TL (OnAltiBinTurkLirasi)`); joined words are split (`OnAltiBin...`).
* en -> tr conversion (US dates to DD.MM.YYYY, amounts, percent) is unchanged.

Tests: `test_v27_turkish` now 15 (date/time/ordinal expectations updated, new block + amount-in-words tests).
Full suite: same 7 failures as before, none new.
