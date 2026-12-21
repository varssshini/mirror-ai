"""V28: blocks grow to fit their text by default (engine/tr_layout.py).

Before, a translation longer than the original text ("CİNSİ" -> "DESCRIPTION") wrapped in the middle of a word or was
deferred, and the reviewer dragged the box handles by hand. Applies to every language of the advanced layout (nl, pl, sv, fr, tr); dutch_layout.py itself stays untouched."""
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'backend'))
from app.engine import dutch_layout, tr_layout
from app.engine.model import DocModel, Page, Paragraph
from app.engine.typeset import _font, BASE14


def para(pid, bbox, text, size=10.0, avail=None, cell=None, align="left", **kw):
    x0, y0, x1, y1 = bbox
    base = dict(id=pid, page=0, bbox=bbox, avail=avail or (x0, y0, x1, y1), source=text, target=text,
                lines=[{"bbox": bbox, "baseline": y0 + 0.8 * size}], size=size, family="sans", align=align,
                cell=cell, pitch=size * 1.2)
    base.update(kw)
    return Paragraph(**base)


def page(paras, rules=(), width=600.0, height=800.0):
    return Page(number=0, width=width, height=height, kind="digital", paragraphs=list(paras), rules=list(rules))


def text_width(text, size=10.0):
    return _font(BASE14[("sans", False, False)]).text_length(text, fontsize=size)


class Switch(unittest.TestCase):
    def test_every_advanced_language_gets_the_growing_planner(self):
        for src, tgt in (("fr", "en"), ("en", "fr"), ("sv", "en"), ("en", "sv"), ("pl", "en"), ("en", "pl"),
                         ("nl", "en"), ("en", "nl"), ("tr", "en"), ("en", "tr")):
            self.assertIs(tr_layout.planner_for(DocModel(pages=[], source_lang=src, target_lang=tgt)),
                          tr_layout.plan, f"{src}>{tgt}")


class Growth(unittest.TestCase):
    def test_a_block_that_fits_is_left_exactly_as_the_other_languages_leave_it(self):
        p = para("a", (50, 100, 200, 112), "Short text")
        pm = page([p])
        got, want = tr_layout.plan(p, p.target, pm), dutch_layout.plan(p, p.target, pm)
        self.assertEqual((got.right, got.x_first, got.fs, len(got.lines)), (want.right, want.x_first, want.fs, len(want.lines)))

    def test_a_word_longer_than_its_box_widens_inside_its_cell(self):
        # "CİNSİ" (20 pt) in a 400 pt wide table cell becomes "DESCRIPTION"
        p = para("a", (90, 176, 110, 187), "DESCRIPTION", cell=(82, 166, 490, 196), avail=(90, 176, 484, 192))
        pm = page([p])
        self.assertTrue(dutch_layout.plan(p, p.target, pm).overflow)           # the old behaviour
        got = tr_layout.plan(p, p.target, pm)
        self.assertFalse(got.overflow)
        self.assertEqual(len(got.lines), 1)
        self.assertGreaterEqual(got.right - got.x_first, text_width("DESCRIPTION") - .1)
        self.assertLess(got.right - got.x_first, text_width("DESCRIPTION") + 2 * tr_layout.STEP + .1)   # as wide as needed, no more
        self.assertLessEqual(got.right, 490 - 1.5 + .01)                         # never across the cell border

    def test_a_longer_sentence_takes_the_free_space_beside_it(self):
        p = para("a", (56, 147, 190, 159), "they shall be returned in the same condition upon vacating the premises:", size=9.0)
        edge = para("e", (56, 132, 495, 144), "The following fixtures and fittings are present on the Premises")   # sets the text column
        pm = page([p, edge])
        got = tr_layout.plan(p, p.target, pm)
        self.assertFalse(got.overflow)
        self.assertEqual(len(got.lines), 1)
        self.assertGreater(got.right, 190)
        self.assertLessEqual(got.right, 495.01)                                  # not beyond the text column

    def test_a_neighbour_on_the_same_line_is_never_overrun(self):
        p = para("a", (50, 100, 70, 112), "A fairly long label text")
        q = para("b", (150, 100, 300, 112), "neighbour")
        got = tr_layout.plan(p, p.target, page([p, q]))
        self.assertLessEqual(got.right, 149.01)

    def test_a_table_line_is_never_crossed(self):
        p = para("a", (50, 100, 70, 112), "A fairly long label text")
        q = para("b", (400, 300, 500, 312), "far away")
        rule = (120.0, 90.0, 120.5, 130.0)                                       # a vertical table line at x = 120
        got = tr_layout.plan(p, p.target, page([p, q], rules=[rule]))
        self.assertLessEqual(got.right, 118.51)

    def test_centred_text_grows_around_its_centre_inside_the_cell(self):
        p = para("a", (503, 178, 523, 188), "QUANTITY", size=7.0, align="center", cell=(492, 166, 534, 196),
                 avail=(498, 178, 528, 192))
        got = tr_layout.plan(p, p.target, page([p]))
        self.assertFalse(got.overflow)
        self.assertAlmostEqual((got.x_first + got.right) / 2, 513.0, places=1)
        self.assertGreaterEqual(got.x_first, 492 + 1.5 - .01)
        self.assertLessEqual(got.right, 534 - 1.5 + .01)

    def test_right_aligned_text_grows_to_the_left(self):
        p = para("a", (500, 100, 540, 112), "An unexpectedly long right aligned value", align="right")
        got = tr_layout.plan(p, p.target, page([p]))
        self.assertFalse(got.overflow)
        self.assertEqual(got.right, 540)                                         # the right edge stays where it was
        self.assertLess(got.x_first, 500)

    def test_a_heading_that_needs_a_second_line_grows_downwards_when_there_is_room(self):
        p = para("a", (66, 102, 130, 119), "ARTICLE 9 FIXTURES AND FITTINGS INVENTORY LIST", size=8.8,
                 avail=(66, 102, 130, 160))
        q = para("b", (66, 200, 130, 212), "below")
        got = tr_layout.plan(p, p.target, page([p, q]))
        self.assertFalse(got.overflow)

    def test_when_nothing_fits_it_behaves_exactly_like_the_other_languages(self):
        p = para("a", (50, 100, 60, 112), "word " * 400, avail=(50, 100, 60, 112))
        pm = page([p, para("b", (50, 113, 500, 125), "blocked below")])
        for planner in (dutch_layout.plan, tr_layout.plan):
            try:
                self.assertTrue(planner(p, p.target, pm).overflow)               # flagged for review ...
            except ValueError:
                pass                                                              # ... or refused, as before


class WordExport(unittest.TestCase):
    def test_word_export_uses_the_same_planner_for_turkish(self):
        from app.engine import docx_export as dx
        p = para("a", (90, 176, 110, 187), "DESCRIPTION", cell=(82, 166, 490, 196), avail=(90, 176, 484, 192))
        pm = page([p])
        got = dx._plan_like_pdf(p, p.target, pm, True, tr_layout.plan)
        self.assertEqual(got.right, tr_layout.plan(p, p.target, pm).right)
        self.assertGreater(got.right, 110)
        old = dx._plan_like_pdf(p, p.target, pm, True)                          # no planner given: the plain one
        self.assertEqual(old.right, dutch_layout.plan(p, p.target, pm).right)


if __name__ == '__main__':
    unittest.main()
