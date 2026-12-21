# Mirror AI V26 - Word download keeps the layout in Microsoft Word

Built on V25. Problem: the Word download looked right in Google Docs but was messed up in Microsoft Word.
Code: `backend/app/engine/docx_export.py` only (plus a new test). PDF output, translation and the editor are not touched.

## How it was measured
Word 2010 on this PC was driven through COM: every stored job's `.docx` was regenerated from its `model.json`, saved to
PDF by Word, and compared word by word with the job's own PDF (page count, line breaks, vertical and horizontal offset).
Across the 14 stored jobs, lines that start at a different word than in the PDF went from **335 of 793 to 18**.

## What was wrong, and the fix

1. **Editor blocks (rich blocks) came out tiny with huge line gaps.** The export gave the typesetter a box with no
   baselines, so it took the whole box height as the line height and shrank the font to 60 %. A 9-line paragraph
   pushed the page onto a second Word page. Now a block uses what the PDF uses: its own size, line height,
   hanging / first-line indent, colour, bold / italic. Enter / `<br>` line breaks are kept (each starts a paragraph) and
   the editor's bold / italic inside the text is kept (it was dropped before).
2. **Word started from a different plan than the PDF.** Advanced pairs (nl, pl, sv, fr with English) are typeset in the
   PDF by `dutch_layout.plan`; the Word export always used `plan_paragraph`. It now uses the same planner as the PDF.
3. **Pages of different sizes** (common in scans: 596.9, 598.1, 601.7 pt ...) all got the first page's size in Word, so
   right indents were wrong and short items wrapped ("Base / rent", "Exampl / e"). When the sizes differ every page
   now gets its own Word section with its own size. When they are all the same (the usual case) the file structure is
   exactly as before, so Google Docs is unaffected.
4. **Word re-wrapped lines because of a blanket 2 % extra paragraph width.** Now:
   * Word only has half-point font sizes (8.88 pt becomes 9 pt). Glyph width is scaled (`w:w`, whole percent) so the text
     is as wide as in the PDF.
   * Left / justified paragraphs get the right edge in the middle of the range that gives the PDF's line breaks, which
     tolerates the most measuring difference between Word and the PDF engine. Centred / right text keeps its true edges
     (+1 pt). Justified text may move at most 4 pt.
5. **French punctuation no longer splits across lines in Word.** V14 used real no-break spaces before `: ; ! ? % »` and
   after `«`; V15 lost them (they had become plain spaces). Restored, written as `\u00a0` so they cannot be lost again.
   This affects Word output of French documents only (the PDF is unchanged).

## Tests
* New `tests/test_v26_docx_layout.py` (11): rich block size / pitch / hanging indent / Enter / bold-italic, sections for
  mixed vs same page sizes, wrap window, centred edges, half-point width, no-break spaces, same planner as the PDF.
* `test_v15_docx_flow` passes. Full suite: the same 7 tests fail before and after (4 `test_v13.Watermarks`,
  `test_lock_nl_it` x2, `test_v14_polish_advanced` pen signature); none concern the Word file. `test_lock_fr` passes.

## Honest limits
* Checked in Word 2010 here, not in Word 365, and not in Google Docs. Google Docs ignores per-section page sizes (it
  keeps the first page's size, as before).
* Where the PDF itself has text on top of other text (a translation that needs one more line than the original), Word
  cannot overlap flowing paragraphs and pushes the lower one down by the overlap.
* Editor blocks are broken into lines by the PDF's HTML engine; Word uses the typesetter's wrap for them. The line
  counts matched on all 48 stored blocks; a single word may still land on a different line.
* Editor bullet lists become "• " text, underline is not carried into Word.
