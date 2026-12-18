# Mirror AI V14

Built on V13 (your V11 Corrected translation path + Polish rules, watermark removal, super/subscripts).

## What is new

**1. Dutch toolset is now a per-language feature (`backend/app/languages/features.py`).**
Handwriting removal, letterhead protection, layout lock and planner, the rich editor with Delete / Restore Block,
Save My Progress drafts, history reopen, export with layout warnings and the scan repair were tied to Dutch.
Every gate (`jobs.py`, `main.py`, `pipeline.py`, `typeset.py`, `clean.py`, `editor_draft.py`) now asks
`features.advanced(src, tgt)`. A new language is switched on by adding its code to `ADVANCED` (currently `{"nl", "pl"}`).
Language-specific translation rules (numbers, dates, prompts) stay in each language's own file.
Italian is not in the list and keeps its locked behaviour.

**2. Dutch and Italian are locked by behaviour.**
`tools/golden_fixtures.py` builds Dutch (digital, scanned with a blue-pen signature, EN→NL) and Italian (digital, scanned)
fixtures. Their results (block text, positions, fit, flags, warnings, rendered pixels) were recorded on the code BEFORE
the change (`tests/golden/`). `tests/test_lock_nl_it.py` re-runs them and fails on any difference. It passes.
`nl.py`, `it.py`, the Dutch layout/scan/handwriting modules and the prompts remain byte-identical (hash test).

**3. Polish uses the Dutch toolset.**
Verified: a Polish scan with a blue-pen signature loses the signature and is translated; editor data is written;
the real-server HTTP workflow (upload, edit, delete, restore, saved draft, restart, history reopen, export) passes for Polish.

## Tests
70 tests pass (`V14_TEST_RESULTS.txt`): the 38 V11 tests, the 24 V13 tests (two adjusted for the new Polish path),
6 Dutch/Italian lock tests, 1 Polish HTTP workflow, 1 Polish handwriting test.

## Honest limits
* No live AI translation was run (no API access here); Dutch and Italian fixtures are synthetic, not your lease PDFs.
  The lock is only as strong as those fixtures; send real Dutch / Italian pages and I will add them.
* The Dutch planner never shrinks silently and flags "overflow" for review. Polish now behaves the same.
* The Polish letterhead rule is the Dutch one: a plain coloured title band is not recognised as a letterhead.
* Handwriting detection was tested on Polish only with a synthetic blue-pen signature.
* Polish is NOT locked yet. It becomes locked when you say it works well.
* Credit usage: V11 already shares a cache across jobs, de-duplicates segments and protects numbers as placeholders.
  Watermark text is removed before analysis, so it is never sent. Nothing else was cut without touching the locked
  prompt / batching / retry rules; see the reply for options that need your approval.

## Gemini credit reduction (added after the first V14 build)
Gemini bills its internal "thinking" tokens as output tokens (output costs several times the input price in `pricing.json`).
For translation that thinking is mostly wasted spend. V14 sends `reasoning_effort="low"` to Gemini for languages that are
not locked (Polish and future languages). Dutch and Italian send nothing extra, so their behaviour and cost stay as they were.
* `GEMINI_REASONING_EFFORT=minimal|low|medium|high` sets it for every language (use `minimal` for the biggest saving);
  `GEMINI_REASONING_EFFORT=off` removes the cap everywhere.
* If the chosen Gemini model rejects the setting, the request is repeated once without it and the app remembers, so a
  rejected model costs one extra request, not a failed job.
* Prompts, segment/batch limits, context and the retry rules are untouched.
* NOT verified live: no Gemini access here. The tests use a stand-in client and prove what is sent and the fallback; they
  do not measure the real saving or the effect on translation quality. Compare one Polish document with `low` and `off`
  before relying on it. The cheaper `gemini-3.8-flash` entry in `pricing.json` is a separate choice you can make in the model list.
