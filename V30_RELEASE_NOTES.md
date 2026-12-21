# V30 - Turkish: no doubled percent sign ("10%%")

**Bug (real job 39dd66fcc5ec, tr -> en, Gemini):** the source `%10` is replaced by a placeholder whose value is `10%`.
Gemini cannot see inside the placeholder, so it wrote `<placeholder>% (ten percent)`, and the restored text read
`10%% (ten percent)` in three places (8.3 and the minimum rent increase clause).

**Fix (Turkish only; no other language had the problem - all 17 stored jobs were checked):**
* prompt rule 8 now says that a placeholder that replaced a percentage already contains the % sign;
* `tr.tidy()` collapses `%%` to `%` after the placeholders are restored (hooked in `pipeline.py`, gated on Turkish jobs).

Tests: `test_v27_turkish` now 18 (tidy, prompt wording, simulated model reply). Full suite: same 7 known failures.
Existing jobs keep their text; re-translate the document to get the corrected percentages.
