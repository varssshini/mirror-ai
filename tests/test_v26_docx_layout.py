"""V26: the Word export keeps the PDF's layout in Microsoft Word.

Regression tests for what went wrong in Word (Google Docs was tolerant of all of it):
  * editor (rich) blocks were planned from a box with no baselines -> tiny font and huge line gaps;
  * pages of different sizes shared the first page's size, so right indents were wrong;
  * the paragraph width was widened by a blanket 2 %, so Word re-wrapped lines;
  * Word-only half-point font sizes made text wider/narrower than in the PDF."""
import pathlib
import re
import sys
import tempfile
import unittest
import zipfile

import pymupdf

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'backend'))
from app.engine import docx_export as dx
from app.engine.model import DocModel, Page, Paragraph
from app.engine.typeset import plan_paragraph


def para(pid, bbox, text, size=10.0, **kw):
    x0, y0, x1, y1 = bbox
    base = dict(id=pid, page=0, bbox=bbox, avail=(x0, y0, x1, y1), source=text, lines=[{"bbox": bbox, "baseline": y0 + 0.8 * size}],
                size=size, family="serif", align="left", target=text, pitch=size * 1.2)
    base.update(kw)
    return Paragraph(**base)


def rich(html, box, size=9.0, spacing=1.2, indent=0.0, **kw):
    d = dict(html=html, box=list(box), size=size, spacing=spacing, indent=indent, allow_overflow=True, family="serif",
             align="left", deleted=False, color=0x111111, bold=False, italic=False)
    d.update(kw)
    return d


def export(pages, src="en", tgt="fr"):
    """pages: list of (width, height, [Paragraph]) -> the text of word/document.xml"""
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t)
        clean = pymupdf.open()
        model_pages = []
        for n, (w, h, paras) in enumerate(pages):
            clean.new_page(width=w, height=h)
            model_pages.append(Page(number=n, width=w, height=h, kind="digital", paragraphs=paras))
        clean.save(t / "clean.pdf")
        dx.export_docx(DocModel(pages=model_pages, source_lang=src, target_lang=tgt), str(t / "clean.pdf"), str(t / "o.docx"))
        return zipfile.ZipFile(t / "o.docx").read("word/document.xml").decode()


class RichBlocks(unittest.TestCase):
    TEXT = ("B. WHEREAS a lease amending agreement was entered into on December 7, 2017, between the Original Lessor "
            "and the Tenant (the 1st Amendment) whereby the Tenant leased additional premises located on the 3rd floor "
            "of 6666 Saint-Urbain, suite 319, Montreal, and comprising, as measured, a usable area of one thousand "
            "three hundred forty-seven square feet plus the Tenant's proportion attributable to the common areas.")

    def items(self, **kw):
        box = (115.2, 350.9, 489.9, 448.0)
        p = para("p0-1", box, "x", size=8.88, rich=rich(self.TEXT, box, size=8.88, spacing=1.216, **kw))
        return dx._rich_items(p, 792.0)

    def test_block_keeps_its_own_size_and_line_height(self):
        (it,) = self.items(indent=-17.75)
        self.assertAlmostEqual(it.fs, 8.88, places=2)            # never shrunk (it used to drop to 60 %)
        self.assertGreater(it.nlines, 3)
        self.assertAlmostEqual(it.pitch, 8.88 * 1.216, places=2)  # line height from the editor, not the box height
        self.assertLess(abs(it.top - 350.9), 8.0)                # starts at the top of its box

    def test_hanging_indent_is_kept(self):
        (it,) = self.items(indent=-17.75)
        self.assertAlmostEqual(it.plan.x_rest - it.plan.x_first, 17.75, places=2)

    def test_enter_starts_a_new_paragraph_and_blank_lines_take_space(self):
        box = (100.0, 100.0, 400.0, 300.0)
        p = para("p0-2", box, "x", rich=rich("<div>one</div><div><br></div><div>two</div>", box, size=10, spacing=1.2))
        a, b = dx._rich_items(p, 792.0)
        self.assertAlmostEqual(b.top - a.top, 2 * 12.0, delta=0.6)   # one blank line in between

    def test_bold_and_italic_are_kept(self):
        self.assertEqual(dx._rich_markup('x <b>bold</b> <span style="font-style:italic">it</span>'), "x <b>bold</b> <i>it</i>")
        self.assertEqual(dx._rich_markup("<ul><li>a</li><li>b</li></ul>"), "• a\n• b")
        self.assertEqual(dx._rich_markup("Tom &amp; Jerry"), "Tom & Jerry")


class PageSizes(unittest.TestCase):
    def test_same_size_pages_keep_the_single_section(self):
        x = export([(600, 800, [para("a", (50, 50, 300, 70), "Hello")]), (600, 800, [para("b", (50, 50, 300, 70), "World")])])
        self.assertEqual(x.count("<w:sectPr"), 1)
        self.assertIn("w:pageBreakBefore", x)

    def test_mixed_size_pages_get_their_own_section(self):
        x = export([(596.9, 843.3, [para("a", (50, 50, 300, 70), "Hello")]), (601.7, 846.7, [para("b", (50, 50, 300, 70), "World")])])
        sizes = re.findall(r'<w:pgSz w:w="(\d+)" w:h="(\d+)"', x)
        self.assertEqual(sizes, [("11938", "16866"), ("12034", "16934")])
        self.assertNotIn("w:pageBreakBefore", x)                 # the section break starts the page


class LineBreaks(unittest.TestCase):
    TEXT = ("The applicable alternative is marked with a check in the box and filling in required information, "
            "and the tenant shall annually pay compensation for its share of the property tax.")

    def item(self, align="left"):
        p = para("p", (72.0, 100.0, 400.0, 140.0), self.TEXT, size=10.0, align=align)
        return dx._Item(p, self.TEXT)

    def test_window_gives_the_same_breaks_and_the_edge_sits_inside_it(self):
        it = self.item()
        lo, hi = it.wrap_window()
        self.assertGreater(len(it.plan.lines), 1)
        self.assertLessEqual(lo, it.right + 0.01)
        self.assertGreater(hi, it.right - 0.01)
        xml = dx._flow_paragraph(it, 0.0, 0.0, 600.0)
        right_tw = int(re.search(r'w:right="(\d+)"', xml).group(1))
        edge = 600.0 - right_tw / 20.0
        self.assertGreaterEqual(edge, lo - 0.1)
        self.assertLess(edge, hi + 0.1)
        self.assertAlmostEqual(edge, (lo + hi) / 2, delta=0.1)   # the most tolerant spot

    def test_centred_text_keeps_its_edges(self):
        it = self.item("center")
        xml = dx._flow_paragraph(it, 0.0, 0.0, 600.0)
        left_tw = int(re.search(r'w:left="(\d+)"', xml).group(1))
        right_tw = int(re.search(r'w:right="(\d+)"', xml).group(1))
        self.assertAlmostEqual(left_tw / 20.0, it.left - dx.SLACK_PT / 2, delta=0.1)
        self.assertAlmostEqual(600.0 - right_tw / 20.0, it.right + dx.SLACK_PT / 2, delta=0.1)

    def test_half_point_sizes_are_compensated_in_width(self):
        # 8.88 pt is written as 9 pt: glyphs are scaled to 99 % so the text is as wide as in the PDF
        run = dx._run_xml("x", "Times New Roman", 8.88, False, False, 0)
        self.assertIn('<w:w w:val="99"/>', run)
        self.assertIn('<w:sz w:val="18"/>', run)
        self.assertNotIn("<w:w ", dx._run_xml("x", "Arial", 10.0, False, False, 0))

    def test_spaced_punctuation_stays_with_its_word(self):
        it = dx._Item(para("p", (50, 50, 500, 70), "Bonjour : « Lu » !"), "Bonjour : « Lu » !")
        xml = dx._flow_paragraph(it, 0.0, 0.0, 600.0)
        self.assertIn("Bonjour\u00a0:", xml)
        self.assertIn("«\u00a0Lu\u00a0»", xml)


class SamePlanAsPdf(unittest.TestCase):
    def test_advanced_pairs_use_the_pdf_planner(self):
        p = para("p", (72.0, 100.0, 300.0, 112.0), "word " * 12, size=10.0)
        pm = Page(number=0, width=600, height=800, kind="digital", paragraphs=[p])
        from app.engine.dutch_layout import plan as dutch_plan
        want = dutch_plan(p, "word " * 12, pm)
        got = dx._plan_like_pdf(p, "word " * 12, pm, True)
        self.assertEqual([w for _, w in got.lines], [w for _, w in want.lines])
        self.assertEqual(got.fs, want.fs)
        base = dx._plan_like_pdf(p, "word " * 12, pm, False)
        self.assertEqual(base.fs, plan_paragraph(p, "word " * 12).fs)


if __name__ == '__main__':
    unittest.main()
