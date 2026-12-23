# Mirror AI V45 - Apply changes: fast, and the page stays usable

For every language and both editors.

## What is new

1. **Faster.** The same words were measured again for every width and size tried, about 190,000 times per Apply. Widths
   are now remembered. The PDF is finished first; Word and the side-by-side PDF follow on their own, and page pictures
   for Word are reused when the page did not change.
2. **Nothing is blocked while applying.** Typing, undo / redo, page change, move, delete and find keep working. What is
   changed meanwhile is kept; the button then reads "Apply these next" and queues it. A new block is added as soon as
   the running Apply is done.
3. **Downloads can be clicked at any time.** If the file does not have the changes yet, the button says "starts when
   ready..." and the download starts by itself. A file without the latest changes is never handed out.
4. **Warnings stand below the side-by-side preview**, in one list that can be folded away.

Also: a failed Apply keeps the last good PDF in every language; edits no longer wait behind running translations.

## Measured (copies of two real scanned Turkish leases, one edit, with a profiler running)

| lease | before, everything | now, PDF ready | now, everything |
|---|---|---|---|
| 14 pages, first Apply after a start / next ones | about 76 s | about 5 s / 3 s | 10.8 s / 5.2 s |
| 16 pages, first Apply after a start / next ones | about 76 s | about 4 s / 3 s | 10.8 s / 4.9 s |

Word positions in the PDF, the pixels of one page and every part of the Word file were identical to the old method.

## Tests

- 252 unit tests: 5 failures and 1 error, the same ones as before (Tesseract / this computer). 15 are new.
- Real Chrome, both editors, exports slowed on purpose: typing, undo, redo, page change, queued Apply and downloads
  during Apply. Every downloaded file held both the first edit and the one typed during Apply. No page errors.

## Honest limits

- The first translation is only faster in its last step (building the files); the AI part takes as long as before.
- Leaving the document during Apply is allowed; coming straight back shows the progress screen until it is done.
