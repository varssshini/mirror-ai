"""V55: scanned Arabic documents are read from right to left and keep their layout. All pages here are made up."""
import pathlib, sys, unittest
from types import SimpleNamespace as NS
from unittest import mock

import numpy as np
import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "tests")]
from app.engine import ar_scan  # noqa: E402
from test_v52_arabic import CSS, FONTS, WINDOWS, run  # noqa: E402

READY = WINDOWS and bool(ar_scan.find())


def scan(rows, bands=()):
    """rows: [(x0, y, x1, html, dir, align)] (in rtl text MuPDF counts "left" from the right), bands: [(y0, y1, grey)]. -> a PDF that holds a picture only"""
    d = pymupdf.open(); p = d.new_page(width=595, height=842)
    for y0, y1, grey in bands:
        p.draw_rect((50, y0, 545, y1), color=None, fill=(grey,) * 3)
    for x0, y, x1, text, way, align in rows:
        p.insert_htmlbox(pymupdf.Rect(x0, y, x1, y + 60), f'<p dir="{way}" style="text-align:{align}">{text}</p>',
                         css=CSS.replace("12pt", "9pt"), archive=pymupdf.Archive(FONTS))
    pix = p.get_pixmap(dpi=150)
    out = pymupdf.open(); out.new_page(width=595, height=842).insert_image((0, 0, 595, 842), pixmap=pix)
    return out.tobytes()


@unittest.skipUnless(READY, "needs Windows fonts and the Arabic text recognition (ocr_ar)")
class Scans(unittest.TestCase):
    def test_a_form_row_keeps_its_columns(self):
        data = scan([(400, 104, 540, "نوع العقد", "rtl", "left"), (250, 104, 350, "تجاري", "rtl", "center"),
                     (56, 104, 200, "Contract Type", "ltr", "left"), (400, 134, 540, "مكان العقد", "rtl", "left"),
                     (250, 134, 350, "الرياض", "rtl", "center"), (56, 134, 200, "Place", "ltr", "left")],
                    [(100, 128, 0.92), (128, 156, 1.0)])
        model, _, words, _, _, _ = run(data, "ar", "en", {"نوع": "Contract type", "تجاري": "Commercial", "مكان": "Contract place",
                                                          "الرياض": "Riyadh"})
        at = {w[4]: w for w in words}
        self.assertGreater(at["type"][2], 500)                       # the label stays in the right column
        for value in ("Commercial", "Riyadh"):
            self.assertAlmostEqual((at[value][0] + at[value][2]) / 2, 300, delta=8)
        self.assertLess(abs(at["type"][3] - at["Commercial"][3]), 3)
        self.assertTrue(all(not p.translate for p in model.paragraphs() if "Type" in p.source or p.source == "Place"))

    def test_text_starts_at_the_left_and_figures_are_right(self):
        text = ("يلتزم المستأجر بدفع مبلغ 4,500.00 ريال إلى المؤجر قبل تاريخ 2026-03-15 من كل سنة وذلك دون أي خصم أو تأخير "
                "خلال مدة العقد المتفق عليها بين الطرفين بموجب هذا العقد وملحقاته الموقعة من الطرفين")
        model, _, words, _, seen, _ = run(scan([(70, 200, 525, text, "rtl", "left")]), "ar", "en", {
            "المستأجر": "The tenant shall pay ⟦1⟧ to the landlord before ⟦2⟧ every year without any deduction or delay."})
        source = " ".join(p.source for p in model.paragraphs())
        self.assertIn("4,500.00", source); self.assertIn("15-03-2026", source)     # as printed
        self.assertLess(source.index("يلتزم"), source.index("4,500.00"))                 # right to left
        self.assertLess(source.index("4,500.00"), source.index("15-03-2026"))
        self.assertEqual(len(set(seen)), 1, seen)                    # one paragraph, not one per line
        self.assertLess(min(w[0] for w in words), 80)
        self.assertIn("4,500.00", " ".join(w[4] for w in words))

    def test_nothing_of_the_replaced_text_is_left(self):
        data = scan([(300, 110, 535, "التزامات المستأجر", "rtl", "left")], [(100, 130, 0.85)])
        with pymupdf.open("pdf", data) as d:
            paras, _ = ar_scan.paragraphs(d[0], 0, 595, 842)
            self.assertTrue(paras)
            for p in paras:
                p.target = "Obligations"
            img = np.frombuffer(d[0].get_pixmap(dpi=200).samples, np.uint8).reshape(2339, 1653, 3)
        out = ar_scan.clean(img.copy(), 595, NS(paragraphs=paras, kind="scanned"))
        pix = pymupdf.Pixmap(out)
        after = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, pix.n)[int(103 * 2.78):int(127 * 2.78), 200:1480]
        self.assertLess(int(after.max()) - int(after.min()), 12)

    def test_an_empty_scan_is_reported(self):
        data = scan([(300, 110, 535, "عقد إيجار تجاري", "rtl", "left")])
        with pymupdf.open("pdf", data) as d:
            d.new_page(width=595, height=842).draw_rect((100, 100, 300, 300), fill=(0.5, 0.5, 0.5))
            d2 = pymupdf.open(); d2.insert_pdf(d, from_page=0, to_page=0)
            d2.new_page(width=595, height=842).insert_image((0, 0, 595, 842), pixmap=d[1].get_pixmap(dpi=150))
            data = d2.tobytes()
        _, res, *_ = run(data, "ar", "en", {"عقد": "Commercial lease"})
        self.assertTrue(any(w["type"] == "no_text" and w["pages"] == [2] for w in res["warnings"]), res["warnings"])


class Rules(unittest.TestCase):
    def test_missing_recognition_is_said_clearly(self):
        d = pymupdf.open(); q = d.new_page(); q.draw_rect((50, 50, 200, 200), fill=(0, 0, 0))
        e = pymupdf.open(); e.new_page().insert_image((0, 0, 595, 842), pixmap=q.get_pixmap(dpi=100))
        with mock.patch.object(ar_scan, "find", lambda: None), self.assertRaisesRegex(ValueError, "ara.traineddata"):
            run(e.tobytes(), "ar", "en", {})

    def test_a_clause_number_out_of_order_is_flagged(self):
        numbers = ["5-1-1", "5-1-2", "5-1-9", "5-2", "5-2-1", "6-1", "6-2", "16-3"]
        paras = [NS(source=f"{n} نص", bbox=(0, 20 * i, 9, 20 * i + 9), cell=None, flags=[]) for i, n in enumerate(numbers)]
        ar_scan._in_order(paras)
        self.assertEqual([n for n, p in zip(numbers, paras) if p.flags], ["5-1-9", "16-3"])


if __name__ == "__main__":
    unittest.main()
