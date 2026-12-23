"""V43: translated text is Calibri, headers 12 pt, other text 11 pt (9 / 8 pt for documents printed small),
in every language."""
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.engine import house_style, typeset  # noqa: E402
from app.engine.docx_export import export_docx  # noqa: E402
from app.engine.model import DocModel, Page, Paragraph  # noqa: E402
from app.engine.rich_editor import validate_edit  # noqa: E402

TRICKY = "notice attention office flat often fitting - ı ş İ · (TRY 1,234.56) m² ğ ł ż ø é"


def para(i, y, source, target=None, size=9.5, bold=False, x1=520.0):
    return Paragraph(id=f"p0-{i}", page=0, bbox=(60.0, y, x1, y + 12), avail=(60.0, y, x1, y + 12), source=source,
                     target=target or source, size=size, bold=bold, pitch=1.2 * size,
                     lines=[{"bbox": [60.0, y, x1, y + 12], "baseline": y + 9}])


def page(paragraphs):
    return Page(number=0, width=595, height=842, kind="digital", paragraphs=paragraphs)


BODY = "The tenant shall pay the rent to the landlord on the first day of every month without any deduction."


class Headers(unittest.TestCase):
    def check(self, text, expected, size=10.0, bold=False):
        self.assertEqual(house_style.is_header(para(0, 80, text, size=size, bold=bold), 10.0, 842), expected, text)

    def test_header_rule(self):
        self.check("Security deposit", True, bold=True)
        self.check("<b>Security deposit</b>", True)
        self.check("Large title of the schedule", True, size=11.5)
        self.check("8.0 Rent and charges", True)
        self.check("Article 4", True)
        self.check("ANNEXE A", True)
        self.check("Rent ............ 12", True)

    def test_line_text(self):
        self.check("This short sentence ends with a full stop.", False, bold=True)
        self.check("Paid by bank transfer", False)
        self.check(BODY, False)
        self.check("Page 3 of 2024", False)


@unittest.skipUnless(house_style.available(), "Calibri is not installed")
class Output(unittest.TestCase):
    def render(self, paragraphs, lang="tr"):
        tmp = Path(tempfile.mkdtemp())
        blank = pymupdf.open()
        blank.new_page(width=595, height=842)
        blank.save(tmp / "clean.pdf")
        model = DocModel(source_lang=lang, target_lang="en", pages=[page(paragraphs)])
        house_style.apply(model)
        typeset.render_pdf(model, str(tmp / "clean.pdf"), str(tmp / "out.pdf"))
        return model, tmp, pymupdf.open(tmp / "out.pdf")[0]

    def test_fonts_and_sizes_in_every_language(self):
        for lang in ("tr", "fr", "sv", "nl", "it", "pl", "de"):
            model, tmp, pg = self.render([para(0, 80, "COMMERCIAL LEASE", size=16), para(1, 130, BODY),
                                          para(2, 180, BODY)], lang)
            spans = [s for b in pg.get_text("dict")["blocks"] for l in b["lines"] for s in l["spans"]]
            self.assertTrue(all("Calibri" in s["font"] for s in spans), lang)
            self.assertEqual({round(s["size"], 1) for s in spans}, {11.0, 12.0}, lang)
            export_docx(model, str(tmp / "clean.pdf"), str(tmp / "out.docx"), title="t")
            xml = zipfile.ZipFile(tmp / "out.docx").read("word/document.xml").decode()
            self.assertEqual(set(re.findall(r'w:ascii="([^"]+)"', xml)), {"Calibri"}, lang)

    def test_small_document_stays_small(self):
        model, _, _ = self.render([para(0, 80, "8.0 Rent", size=8), para(1, 130, BODY, size=8)])
        self.assertEqual([p.size for p in model.paragraphs()], [9.0, 8.0])

    def test_longer_text_moves_the_next_block_down_without_shrinking(self):
        long = " ".join([BODY] * 4)
        model, _, pg = self.render([para(0, 80, BODY, long), para(1, 96, BODY)])
        lines = [l for b in pg.get_text("dict")["blocks"] for l in b["lines"]]
        for i, a in enumerate(lines):
            for b in lines[i + 1:]:
                overlap = pymupdf.Rect(a["bbox"]) & pymupdf.Rect(b["bbox"])
                self.assertTrue(overlap.is_empty or overlap.height < 2.5, (a["bbox"], b["bbox"]))
        self.assertEqual({p.size for p in model.paragraphs()}, {11.0})

    def test_text_reads_back_exactly_plain_and_edited(self):
        a, b = para(0, 80, "x", TRICKY), para(1, 200, "x", TRICKY)
        pm = page([a, b])
        b.family, b.size = "calibri", 11.0
        b.rich = validate_edit({"rich": {"html": TRICKY, "box": [60, 200, 560, 240], "size": 11,
                                         "family": "calibri"}}, b, pm)
        _, _, pg = self.render([a, b])
        self.assertEqual(pg.get_text().strip().split("\n"), [TRICKY, TRICKY])


if __name__ == "__main__":
    unittest.main()
