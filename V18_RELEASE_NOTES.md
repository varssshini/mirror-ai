# Mirror AI V18 - daily log with time

Built on V17. One change: a daily log, starting from the day it was installed (2026-12-18); earlier jobs are not back-filled.

## What is new
* A new file every day: `LOG/daily/YYYY-MM-DD.log` (e.g. `LOG/daily/2026-12-18.log`).
* One line per event, each with the date and time of day:
  `[2026-12-18 14:15:04] JOB abc123 | lease_sv.pdf | sv -> en | gemini flash`
  Events logged: job start (file, languages, provider, model), DONE (stats), WARNING, FAILED, STOPPED at spending
  limit, BUDGET changes, and EDIT (a translation edited in the review screen).
* Progress lines ("STAGE ...") stay only in the per-job log `LOG/<job>/00_job.txt`, which is unchanged.
* The per-job folders and `LOG/credit_usage_all.csv` are unchanged.
* Code: `daily_log()` in `backend/app/jobs.py`, called from `job_log()`.

## Tests
`test_v17_swedish_rules` (14), `test_lock_fr` (5), `test_pipeline` (3), `test_v15_docx_flow` (1) pass. The daily log was
checked on a temporary folder: file named by date, progress lines excluded, JOB line compact.

## Honest limits
* Local time of this PC; a job that runs past midnight writes its later lines to the next day's file.
* `LOG/` is in `.gitignore` (it holds document names), so daily logs are not pushed to GitHub.
* No automatic deletion of old logs.
