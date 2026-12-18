# Mirror AI V15

Built on V14. One change: the Word download.

## What is new

**Word export is flowing content, not text boxes (`backend/app/engine/docx_export.py`).**
Before, every paragraph was an absolutely positioned Word frame (`w:framePr`), which Word shows as a text box,
so the document was hard to select, edit or reflow.
Now the text is ordinary Word paragraphs:

* Vertical position = exact line spacing + "space before" computed from the original y.
* Horizontal position = left / right / first-line / hanging indents. Alignment, font size, bold / italic, colour,
  sub/superscripts are kept.
* Blocks that sit side by side on the page (columns, label + value, signature blocks) are cells of a borderless
  layout table, so they stay side by side while remaining editable text.
* The cleaned page (table rules, logos, stamps, scan texture, without text) is still a background picture behind
  the text, so lines and boxes stay where they were.
* Each PDF page still starts a new Word page (`pageBreakBefore`).

## Tests
* New `tests/test_v15_docx_flow.py`: no `w:framePr`, no `txbxContent`, text present, page break present. Passes.
* Checked in real Word (COM) on the French lease sample: 2 pages (same as the PDF), 0 frames, 3 layout tables, the
  signature blocks and the financial table in place.
* `test_pipeline` (3 tests) passes.
* Not caused by this change - they fail identically on the V14 baseline on this PC (Python 3.15, newer packages):
  4 tests in `test_v13.Watermarks`, `test_lock_nl_it` (`test_it_scan`, `test_nl_scan_with_pen_signature`).

## Honest limits
* Word wraps with its own font metrics, so a line may break a word earlier or later than the PDF; the text can
  drift a few points down a page. Content is never lost, but exact position is no longer guaranteed.
* If Word wraps a paragraph onto more lines than the PDF, content below can move down; a page that is almost
  full could then spill onto an extra Word page.
* The background picture does not move with the text, so after heavy editing it can disagree with the text.
* Some paragraphs come out smaller than their neighbours (the typesetter's fit step, unchanged from V14).
* Not tested in Word: scanned pages and the editor's rich-text blocks.
