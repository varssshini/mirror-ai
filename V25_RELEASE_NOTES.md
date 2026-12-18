# V25 - Table detection with PyMuPDF find_tables

- `backend/app/engine/analyze.py` replaced with the user's updated version.
- New: table cells from PyMuPDF `page.find_tables()` are merged with the existing `detect_cells` cells
  (`MIRROR_TABLES=both`, default). Set `MIRROR_TABLES=own` to get the previous behaviour.
- Checks: French lock tests (5) pass; Swedish, add-block, Word-flow and pipeline tests pass.
  The 2 `test_lock_nl_it` failures (Italian needs Tesseract; nl_scan) were already failing on the V14 baseline.
