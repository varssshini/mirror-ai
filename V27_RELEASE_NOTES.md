# Mirror AI V27 - Turkish <-> English

Built on V26. French, Italian, Polish, Dutch and Swedish are locked: nothing in their files changed, and every locked
pair's translation prompt is byte-identical to V26 (checked by SHA-256 on 14 pairs, now a permanent test).

## What is new
* **`backend/app/languages/tr.py`** (new, the only Turkish file):
  * `TO_TURKISH` = the client's English -> Turkish prompt, **verbatim**.
  * `PROMPT_RULES` = Turkish -> English. **Not supplied by the client**: it is their prompt turned around (same term
    list reversed, same fixed clause wordings reversed, same fidelity / no-correction / note rules, American spelling).
    Please review it.
  * `protect()` applies prompt rules 8-12 **in code**, because numbers, dates and amounts are hidden from the AI behind
    placeholders (they come back unchanged). Both directions:
    * numbers `1,234.56` <-> `1.234,56`; amounts `TRY 650,000` <-> `650.000 TL`; percent `50%` <-> `%50`
    * written dates stay written: `July 1, 2026` <-> `01 Temmuz 2026` (capitals and dotless I handled: `1 MAYIS 2026`)
    * numeric dates: English MM/DD/YYYY or ISO -> `DD.MM.YYYY`; Turkish `DD.MM.YYYY` -> English `MM/DD/YYYY`
    * `$` `€` `£` -> `USD` `EUR` `GBP` (as for Swedish); areas `87,35 m²` <-> `87.35 m²`
    * kept digit for digit: T.C./tax numbers, IBAN, phone numbers, clause numbers (`5.2`), times (`14:30`), ordinals
      (`5th` is left to the model: `5'inci`)
    * impossible dates / ambiguous amounts are kept as written and flagged for review
* **Shared code, every change gated on Turkish** (other languages take the same path as before):
  `features.py` (Turkish added to `ADVANCED`: editor, layout lock, handwriting removal, Add block, Word export planner),
  `translate.py` (English -> Turkish prompt hook), `pipeline.py` (Turkish number rules, Turkish checks, and Turkish added
  to the Swedish/French line-merging and shrink-to-fit helpers, since Turkish runs 10-25 % longer).

## Tests
* New `tests/test_v27_turkish.py` (12): prompts of 14 locked pairs unchanged; no Turkish text in other prompts; advanced
  toolset only for en<->tr; client prompt verbatim; conversions both ways; impossible dates; whole jobs in both
  directions with an echo AI (numbers and dates converted in the output PDF).
* Full suite: 126 tests, the same 7 failures as before V27 (none new). `test_lock_fr` passes.
* Turkish letters (ş ğ ı İ ö ü ç) render correctly in the PDF.

## Honest limits
* **No real AI call was made.** Translation quality with Turkish has not been seen yet.
* Prompt rule 15 (suffix by pronunciation: `Madde 5'teki`) cannot be met for numbers: the AI sees `⟦2⟧`, not "5".
* The client prompt mentions page images and handwriting; the app sends text only. Scans without a text layer cannot be
  read for Turkish (only English and Polish OCR data are installed).
* Choices of mine, not from the prompt: Turkish -> English numeric dates use MM/DD/YYYY; times are not converted;
  `$`/`€`/`£` become USD/EUR/GBP.
