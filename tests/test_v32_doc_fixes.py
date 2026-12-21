"""V32 (Part B): document fixes for Swedish, French and Turkish jobs (engine/doc_fixes.py, engine/stamps.py).
Dutch, Italian and Polish never reach them."""
import pathlib
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'backend'))
from app.engine import doc_fixes as F
from app.engine import stamps
from app.engine.model import DocModel, Page, Paragraph


def para(pid, bbox, text, target=None, size=10.0, page=0, **kw):
    x0, y0, x1, y1 = bbox
    return Paragraph(id=pid, page=page, bbox=bbox, avail=bbox, source=text, target=target,
                     lines=[{"bbox": list(bbox), "baseline": y1 - 2}], size=size, family="sans", align="left",
                     pitch=size * 1.2, **kw)


def model(pages, kind="scanned"):
    return DocModel(pages=[Page(number=i, width=595, height=842, kind=kind, paragraphs=ps) for i, ps in enumerate(pages)],
                    source_lang="tr", target_lang="en")


def make_iban(cc, bban):
    num = "".join(str(int(c, 36)) for c in bban + cc + "00")
    return cc + f"{98 - int(num) % 97:02d}" + bban


class Gate(unittest.TestCase):
    def test_only_swedish_french_turkish(self):
        for src, tgt in (("sv", "en"), ("en", "sv"), ("fr", "en"), ("en", "fr"), ("tr", "en"), ("en", "tr")):
            self.assertTrue(F.enabled(src, tgt), (src, tgt))
        for src, tgt in (("nl", "en"), ("en", "nl"), ("it", "en"), ("en", "it"), ("pl", "en"), ("en", "pl"),
                         ("de", "en"), ("es", "en")):
            self.assertFalse(F.enabled(src, tgt), (src, tgt))


class PrintArtifacts(unittest.TestCase):
    def test_browser_header_and_footer_are_left_untouched(self):
        m = model([[para("h1", (20, 10, 120, 20), "Uluslararası Sözleşme 06.05.2024.pdf"),
                    para("h2", (400, 10, 560, 20), "10.05.2024 08:47"),
                    para("f1", (20, 822, 300, 832), "imap://mail.example.com/INBOX;UID=4"),
                    para("f2", (520, 822, 560, 832), "1/13"),
                    para("b1", (60, 200, 500, 212), "Kiracı kira bedelini öder.")]])
        notes = F.print_artifacts(m)
        kept = {p.id for p in m.pages[0].paragraphs if p.fit.get("kept")}
        self.assertEqual(kept, {"h1", "h2", "f1", "f2"})
        self.assertTrue(all(not p.translate for p in m.pages[0].paragraphs if p.id != "b1"))
        self.assertTrue(m.pages[0].paragraphs[-1].translate)
        self.assertEqual(notes[0]["page"], 1)

    def test_ordinary_header_without_print_marks_is_translated(self):
        m = model([[para("h1", (20, 10, 300, 20), "KİRA SÖZLEŞMESİ")]])
        self.assertEqual(F.print_artifacts(m), [])
        self.assertTrue(m.pages[0].paragraphs[0].translate)


class Repeats(unittest.TestCase):
    def test_ocr_variants_of_a_repeated_line_become_one(self):
        forms = ["Sözleşme No: FH_1895", "Sözleşme No: FH_1895", "Sözleşme No: FH_189S", "Sözleşme No: FH_1895",
                 "Sözleşme No: fH_1895", "Sözleşme No: FH_6189"]
        m = model([[para(f"p{i}", (60, 800, 300, 812), t, page=i)] for i, t in enumerate(forms)])
        notes = F.unify_repeats(m)
        self.assertEqual({pm.paragraphs[0].source for pm in m.pages}, {"Sözleşme No: FH_1895"})
        self.assertEqual(notes[0]["type"], "repeat_unified")

    def test_page_counters_and_unique_text_are_left_alone(self):
        m = model([[para(f"c{i}", (500, 800, 560, 812), f"Sayfa {i + 1}"),
                    para(f"b{i}", (60, 200, 500, 212), f"Madde {i + 1} kendi metnidir ve başkadır {i * 7}")]
                   for i in range(6)])
        F.unify_repeats(m)
        self.assertEqual([pm.paragraphs[0].source for pm in m.pages], [f"Sayfa {i + 1}" for i in range(6)])


class Iban(unittest.TestCase):
    def test_the_client_example_is_repaired(self):
        m = model([[para("p", (60, 200, 500, 212), "IBAN: TR64 0006 2000 1190 0006 296S OS, Şube 1.000 TL")]])
        F.repair_ibans(m)
        self.assertEqual(m.pages[0].paragraphs[0].source, "IBAN: TR64 0006 2000 1190 0006 2965 05, Şube 1.000 TL")

    def test_letters_in_digit_positions_are_repaired_when_mod97_passes(self):
        good = make_iban("TR", "0006200011900006296505")
        self.assertTrue(F.iban_ok(good))
        spaced = " ".join(good[i:i + 4] for i in range(0, len(good), 4))
        damaged = spaced.replace("2965", "296S").replace(" 05", " OS")
        m = model([[para("p", (60, 200, 500, 212), f"IBAN: {damaged} nolu hesap")]])
        notes = F.repair_ibans(m)
        self.assertEqual(m.pages[0].paragraphs[0].source, f"IBAN: {spaced} nolu hesap")
        self.assertEqual(notes[0]["type"], "number_repair")

    def test_a_number_that_fails_the_check_is_flagged_and_kept(self):
        m = model([[para("p", (60, 200, 500, 212), "IBAN: TR64 0006 2000 1190 0006 296S O7")]])
        notes = F.repair_ibans(m)
        self.assertEqual(m.pages[0].paragraphs[0].source, "IBAN: TR64 0006 2000 1190 0006 296S O7")
        self.assertEqual(notes[0]["type"], "number_review")
        self.assertTrue(m.pages[0].paragraphs[0].flags)


class SentenceGroups(unittest.TestCase):
    def test_never_half_original_half_translated(self):
        a = para("a", (60, 300, 500, 312), "Kiracı, kira sözleşmesinin başlangıç tarihinden itibaren 24 ay geçtikten sonra, en az",
                 target="The Tenant, after 24 months from the start date of the lease agreement, at least")
        b = para("b", (60, 313, 500, 325), "üç ay önceden yazılı bildirimde bulunmak kaydıyla sözleşmeyi feshedebilir.",
                 target="three months in advance ...")
        a.fit = {"size": 10, "overflow": False}
        b.fit = {"layout_deferred": True, "overflow": True, "kept": True}
        lone = para("c", (60, 400, 500, 412), "Bağımsız bir cümle.", target="An independent sentence.")
        lone.fit = {"size": 10}
        m = model([[a, b, lone]])
        notes = F.all_or_nothing(m)
        self.assertTrue(a.fit.get("layout_deferred") and b.fit.get("layout_deferred"))
        self.assertFalse(lone.fit.get("layout_deferred"))
        self.assertEqual(a.target, "The Tenant, after 24 months from the start date of the lease agreement, at least")
        self.assertIn("a, b", notes[0]["message"])

    def test_fully_translated_group_is_untouched(self):
        a = para("a", (60, 300, 500, 312), "Kiracı en az", target="The Tenant at least")
        b = para("b", (60, 313, 500, 325), "üç ay önceden bildirir.", target="three months in advance.")
        m = model([[a, b]])
        self.assertEqual(F.all_or_nothing(m), [])
        self.assertFalse(a.fit.get("layout_deferred") or b.fit.get("layout_deferred"))


class EraseMargin(unittest.TestCase):
    def test_wider_copy_for_the_cleaner_only(self):
        m = model([[para("a", (100, 100, 200, 112), "Kira Bedeli")]])
        wide = F.erase_margin(m, px=4, dpi=300)
        self.assertEqual(m.pages[0].paragraphs[0].lines[0]["bbox"], [100, 100, 200, 112])
        x0, y0, x1, y1 = wide.pages[0].paragraphs[0].lines[0]["bbox"]
        self.assertAlmostEqual(x0, 100 - 4 * 72 / 300)
        self.assertAlmostEqual(x1, 200 + 4 * 72 / 300)
        self.assertEqual((y0, y1), (100, 112))

    def test_digital_pages_are_not_changed(self):
        m = model([[para("a", (100, 100, 200, 112), "x")]], kind="digital")
        self.assertEqual(F.erase_margin(m).pages[0].paragraphs[0].lines[0]["bbox"], [100, 100, 200, 112])


class Warnings(unittest.TestCase):
    def test_every_kept_block_is_listed_with_its_page(self):
        a = para("a", (60, 300, 500, 312), "Uzun madde", target="Long clause")
        a.fit = {"layout_deferred": True, "kept": True}
        b = para("b", (60, 400, 500, 412), "Tutar", target="Amount")
        b.flags = ["Ambiguous amount preserved; verify against the amount in words: 1.2.3"]
        c = para("c", (60, 500, 500, 512), "Normal", target="Normal")
        m = model([[c], [a, b]])
        out = F.review_warnings(m, [])
        msgs = [w["message"] for w in out]
        self.assertTrue(any(s.startswith("Page 2, a:") and "original" in s for s in msgs))
        self.assertTrue(any(s.startswith("Page 2, b:") and "Ambiguous amount" in s for s in msgs))
        self.assertFalse(any(", c:" in s for s in msgs))

    def test_a_block_already_named_is_not_repeated(self):
        a = para("a", (60, 300, 500, 312), "x", target="y")
        a.fit = {"layout_deferred": True}
        m = model([[a]])
        self.assertEqual(F.review_warnings(m, [{"message": "Page 1, a: kept in the original language"}]), [])


class Stamps(unittest.TestCase):
    def page(self):
        img = np.full((1100, 850, 3), 255, np.uint8)
        blue = (30, 60, 200)
        cv2.circle(img, (200, 800), 70, blue, 4)                                   # round blue stamp
        cv2.putText(img, "STAMP", (150, 805), cv2.FONT_HERSHEY_SIMPLEX, 0.8, blue, 2)
        cv2.rectangle(img, (420, 900), (640, 990), (180, 40, 40), 4)                # rectangular red stamp
        cv2.putText(img, "A.S.", (480, 955), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (180, 40, 40), 2)
        sig = np.array([[500, 780], [540, 740], [560, 820], [600, 750], [640, 830], [680, 760]], np.int32)
        cv2.polylines(img, [sig], False, blue, 3)                                  # freehand signature
        cv2.putText(img, "Blue heading line", (100, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.5, blue, 1)
        cv2.rectangle(img, (100, 300), (700, 500), (0, 0, 0), 2)                    # black table
        cv2.line(img, (100, 400), (700, 400), (0, 0, 0), 2)
        for t in range(5):
            cv2.putText(img, "Normal black body text line %d" % t, (100, 560 + t * 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                        (0, 0, 0), 1)
        return img

    def test_coloured_stamps_with_an_outline_are_found(self):
        k = 612 / 850
        found = stamps.find(self.page(), 612)
        centres = [((r.x0 + r.x1) / 2 / k, (r.y0 + r.y1) / 2 / k) for r in found]
        self.assertTrue(any(abs(x - 200) < 15 and abs(y - 800) < 15 for x, y in centres), centres)    # ring
        self.assertTrue(any(abs(x - 530) < 15 and abs(y - 945) < 15 for x, y in centres), centres)    # rectangle

    def test_signature_text_line_and_table_are_not_stamps(self):
        k = 612 / 850
        for r in stamps.find(self.page(), 612):
            cy = (r.y0 + r.y1) / 2 / k
            self.assertFalse(r.y1 / k < 140, "coloured text line taken")
            self.assertFalse(280 < cy < 520, "table taken")
            self.assertFalse(740 < cy < 830 and r.x0 / k > 480, "freehand signature taken (left to the existing logic)")

    def test_text_inside_a_stamp_leaves_the_model_and_touching_text_is_reported(self):
        inside = para("s", (60, 560, 140, 575), "SİNPAŞ YATIRIM")
        touching = para("t", (60, 540, 400, 552), "Balmumcu - Beşiktaş - İstanbul")
        other = para("o", (60, 200, 400, 212), "Kira bedeli")
        m = model([[inside, touching, other]])
        notes = stamps.drop_text(m, {0: [(50, 550, 150, 640)]})
        self.assertEqual([p.id for p in m.pages[0].paragraphs], ["o"])
        self.assertEqual(len(notes), 1)
        self.assertIn("Page 1, t:", notes[0]["message"])


if __name__ == '__main__':
    unittest.main()
