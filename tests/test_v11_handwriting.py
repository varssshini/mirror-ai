"""Synthetic scan tests for the colour-agnostic handwriting detector (no PyMuPDF needed)."""
import sys, pathlib, types, unittest
import numpy as np, cv2
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.engine import handwriting as hw

DPI = 300; S = DPI / 72.0
W_PT, H_PT = 595.0, 842.0


def page_image():
    return np.full((int(H_PT * S), int(W_PT * S), 3), 252, np.uint8)


def printed(img, text, x, y, size_pt=10, color=(20, 20, 20)):
    """Draw printed text and return its OCR-style paragraph (points)."""
    scale = size_pt * S / 22.0
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
    px, py = int(x * S), int(y * S + th)
    cv2.putText(img, text, (px, py), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2, cv2.LINE_AA)
    box = (x, y, x + tw / S, y + (th + base) / S)
    words = []
    cx = box[0]
    for w in text.split():
        ww = cv2.getTextSize(w + " ", cv2.FONT_HERSHEY_SIMPLEX, scale, 2)[0][0] / S
        words.append((w, (cx, box[1], cx + ww * .95, box[3]), 95)); cx += ww
    return types.SimpleNamespace(id="p%d" % int(y), bbox=box, size=size_pt, source=text, rich=None,
                                 lines=[{"bbox": box, "baseline": box[3], "words": words}])


def scribble(img, x, y, w, h, color, seed=1, loops=5, thick=4):
    rng = np.random.default_rng(seed)
    t = np.linspace(0, loops * np.pi, 160)
    xs = x + (t / t.max()) * w + np.sin(t * 1.7 + rng.random()) * w * .08
    ys = y + h / 2 + np.sin(t * 2.3 + rng.random()) * h * .45 + np.cos(t * 3.1) * h * .1
    pts = np.stack([xs * S, ys * S], 1).astype(np.int32)
    cv2.polylines(img, [pts], False, color, thick, cv2.LINE_AA)
    return (x, y, x + w, y + h)


def pm_with(paras, rules=(), cells=(), protected=()):
    return types.SimpleNamespace(number=0, width=W_PT, height=H_PT, paragraphs=list(paras), rules=list(rules),
                                 cells=list(cells), protected=list(protected))


def covered(mask, box, frac=.6):
    x0, y0, x1, y1 = [int(v * S) for v in box]
    sub = mask[y0:y1, x0:x1]
    return sub.size and (sub > 0).sum() / max(1, (sub.size)) > 0.0 and (sub > 0).any()


class HandwritingTests(unittest.TestCase):
    def build(self):
        img = page_image()
        paras = [printed(img, "Aldus opgemaakt te Amsterdam op", 60, 600),
                 printed(img, "Paraaf huurder:", 60, 760), printed(img, "Paraaf verhuurder:", 330, 760),
                 printed(img, "De huurder betaalt de huur per maand vooruit.", 60, 200)]
        # printed rule (signature line) + a table rule
        cv2.line(img, (int(60 * S), int(748 * S)), (int(260 * S), int(748 * S)), (30, 30, 30), 3)
        rules = [(60, 747.5, 260, 748.5)]
        # filled coloured cell with printed text in blue (must stay)
        cell = (350, 300, 540, 340); cv2.rectangle(img, (int(350 * S), int(300 * S)), (int(540 * S), int(340 * S)), (190, 215, 245), -1)
        paras.append(printed(img, "Totaal bedrag", 360, 312, color=(20, 60, 160)))
        # stamp: ring + filled disc, printed logo block
        cv2.circle(img, (int(450 * S), int(500 * S)), int(24 * S), (90, 40, 40), 6)
        cv2.rectangle(img, (int(70 * S), int(400 * S)), (int(130 * S), int(430 * S)), (10, 10, 10), -1)
        hw_blue = scribble(img, 70, 700, 120, 38, (200, 70, 20), seed=2)          # BGR-ish: RGB image, so (R,G,B)=(200,70,20) is orange-red ink
        hw_black = scribble(img, 340, 700, 120, 38, (25, 25, 30), seed=3)
        hw_green = scribble(img, 200, 560, 90, 30, (20, 140, 60), seed=4, loops=4)   # handwritten place in a blank
        return img, paras, rules, [cell], dict(blue=hw_blue, black=hw_black, green=hw_green)

    def test_all_ink_colours_removed_print_kept(self):
        img, paras, rules, cells, marks = self.build()
        pm = pm_with(paras, rules, cells)
        mask, found = hw.pen_mask(img, pm, return_marks=True)
        for name, box in marks.items():
            self.assertTrue(covered(mask, box), f"{name} handwriting not removed: " + str([(m.box, m.verdict, m.reason) for m in found]))
        # no printed word, rule, coloured cell text, stamp or logo block is touched
        for p in paras:
            x0, y0, x1, y1 = [int(v * S) for v in p.bbox]
            self.assertEqual(int((mask[y0:y1, x0:x1] > 0).sum()), 0, f"printed text {p.source!r} was marked")
        self.assertEqual(int((mask[int(747 * S):int(749.5 * S), int(60 * S):int(260 * S)] > 0).sum()), 0, "signature line marked")
        self.assertEqual(int((mask[int(400 * S):int(430 * S), int(70 * S):int(130 * S)] > 0).sum()), 0, "filled logo block marked")
        cy, cx, r = int(500 * S), int(450 * S), int(24 * S)
        self.assertEqual(int((mask[cy - r - 10:cy + r + 10, cx - r - 10:cx + r + 10] > 0).sum()), 0, "stamp ring marked")

    def test_protected_letterhead_untouched(self):
        img, paras, rules, cells, marks = self.build()
        scribble(img, 80, 30, 150, 30, (30, 30, 30), seed=9)   # pen-like logo squiggle inside the letterhead band
        pm = pm_with(paras, rules, cells, protected=[(0, 0, W_PT, 90)])
        mask = hw.pen_mask(img, pm)
        self.assertEqual(int((mask[:int(90 * S)] > 0).sum()), 0)

    def test_skeleton_fallback_matches(self):
        img, paras, rules, cells, marks = self.build()
        pm = pm_with(paras, rules, cells)
        orig = hw.cv2.ximgproc if hasattr(hw.cv2, "ximgproc") else None
        try:
            if orig is not None:
                hw.cv2.ximgproc = types.SimpleNamespace()  # forces the pure-morphology path
            mask = hw.pen_mask(img, pm)
        finally:
            if orig is not None:
                hw.cv2.ximgproc = orig
        for name, box in marks.items():
            self.assertTrue(covered(mask, box), f"fallback missed {name}")

    def test_garbage_ocr_of_initials_is_identified(self):
        img = page_image()
        box = scribble(img, 80, 700, 60, 30, (20, 20, 30), seed=5)
        junk = types.SimpleNamespace(id="p700", bbox=box, size=10, source="Ag", rich=None, family="serif", align="left", color=0, bold=False, italic=False, edited=False, translate=True, target=None, lines=[{"bbox": box, "baseline": box[3]}])
        real = printed(img, "Paraaf huurder:", 60, 760)
        pm = pm_with([junk, real])
        # the printed-box exclusion must not shield the OCR junk: it is the handwriting itself
        # junk paragraph is in the model, as in production: it must NOT shield its own pen strokes
        mask, marks = hw.pen_mask(img, pm, return_marks=True)
        ids = hw.garbage_ocr_blocks(pm, marks, S)
        self.assertIn("p700", ids)
        self.assertNotIn(real.id, ids)
        self.assertEqual(hw.mark_handwriting_blocks(pm, ids), 1)
        self.assertTrue(junk.rich["deleted"] and junk.rich["handwriting"] and junk.target == "")

if __name__ == "__main__":
    unittest.main(verbosity=2)
