# Mirror AI V53 - the same result in less time

Nothing changes in the translations, the layout or the instructions sent to the AI.

- Scanned documents: the page cleaning ran three times, and the second result was thrown away at once. It now runs twice.
- Two scanned pages are cleaned at the same time. The PDF library itself still works on one thread only.
- Measured on a 4-page Turkish scan, the cleaning alone, old and new in turns: 34 - 41 s before, 17 s after. (On battery
  power the laptop slows down by itself; a third round was unusable for that reason.) The rest of a job is as fast as before.
- Memory: a 14-page scan needs about 1.6 GB at its peak instead of 1.2 GB.
- The job list no longer carries the warnings of every job: 31 KB instead of 232 KB, every 2.5 seconds while a job runs.
  The page of one job shows them as before.
- Page pictures: the PDF is closed at once, so it cannot block the next export on Windows.

Checked: PDF, editor background, Word and side-by-side file compared before and after on six real jobs (French, Turkish,
Russian with text recognition, Swedish, French digital, French 14 pages): the same. The saved model can name another
font for a few blocks from run to run; V52 does that too, and the finished files do not change.

Not done, because these files are locked: the search for handwriting (dutch_scan.py, handwriting.py) is now the slowest
part of the cleaning and could be made faster.
