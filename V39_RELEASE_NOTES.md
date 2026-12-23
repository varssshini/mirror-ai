# Mirror AI V39 - superscript in every language, and a superscript button

## What is new

- **Superscript and subscript are mandatory for every language** (rule 10 in `languages/common_rules.py`).
  Italian and Dutch jobs, which were left out since V13, are now read the same way as the others.
- **Check:** a translation that drops a superscript, or writes it as normal text, is asked again once and then flagged
  for review (`engine/rule_check.py`).
- **Superscript button** to fix one that was missed:
  - advanced editor (Dutch, Polish, Swedish, French, Turkish): select characters in a block, click **x²**; click again to undo;
  - plain editor (other languages): select characters in the text box, click **x² Superscript**; it adds `<sup>…</sup>`.
- The advanced editor now keeps superscripts. Before, it showed `<sup>2</sup>` as text, and saving such a block would
  have written the tags into the PDF. Edited blocks keep superscript in the PDF (drawn at 62 %) and in Word.
- A superscript ordinal (1<sup>st</sup>) now passes through the number rules like a plain "1st", so the AI can see the
  number and choose the right ending.

This is a general change: it applies to all languages, including the locked ones. `rich_editor.py` was changed on
purpose and its hash in `tests/test_v13.py` re-recorded. No golden files changed.

## Tests

See `V39_TEST_RESULTS.txt`.

## Honest limits

- **Scanned pages:** the OCR text has no raised characters, so superscripts on scans are not found automatically.
  Use the button.
- Jobs translated before V39 are not read again. Fix them with the button, or upload the PDF again.
- Tested with a fake translator, not with a live AI provider. How well the model keeps the tags on real documents is
  covered by the retry and the review flag.
- There is no subscript button.
