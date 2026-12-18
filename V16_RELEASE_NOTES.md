# Mirror AI V16 - French frozen

Built on V15. No product code changed; French is now locked, before work starts on Swedish.

## What is new
* `tests/test_lock_fr.py` locks French the way Dutch and Italian are locked:
  * `fr -> en` digital, `fr -> en` scan and `en -> fr` digital are re-run offline and compared with
    `tests/golden/fr_digital.json`, `fr_scan.json`, `en_fr_digital.json` (block text, positions, fit, flags,
    warnings, stats, rendered pixels).
  * `backend/app/languages/fr.py` must keep its SHA-256 (line endings ignored).
  * French stays in `features.ADVANCED`.
* `tools/golden_fixtures.py`: French text, French<->English mappings, `fr_*` fixtures and `FR_CASES`.

## Why
French and Swedish share code (`pipeline.py` branches on `{"sv", "fr"}`; `features.ADVANCED`). A Swedish change that
leaks into French now fails this test.

## Rules for Swedish work
* Edit `languages/sv.py` and `engine/sv_layout.py`. Do not edit `languages/fr.py`.
* If shared code must change, gate it on `sv` only, then run `test_lock_fr`, `test_lock_nl_it`.

## Tests
`test_lock_fr`: 5 tests pass, twice in a row (deterministic).

## Honest limits
* The fixtures are synthetic pages with a fake translator, not your real French leases; the lock is only as strong
  as they are. Send real French pages and I will add them.
* Pixel hashes were recorded on this Windows PC; on another OS the render hash can differ.
* To unfreeze French, say so; the goldens are then re-recorded with the `FR_CASES` loop.
