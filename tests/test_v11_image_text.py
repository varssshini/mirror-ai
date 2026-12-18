"""OCR-of-pictures helpers: real Tesseract (English pack) on a synthetic diagram, no PyMuPDF needed."""
import sys, pathlib, shutil, subprocess, unittest
import numpy as np, cv2
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.engine import image_text as it

HAVE_TESS = bool(shutil.which("tesseract")) and "eng" in subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout


def diagram():
    img = np.full((900, 1500, 3), 250, np.uint8)
    cv2.rectangle(img, (60, 60), (1440, 840), (60, 90, 160), 5)
    cv2.rectangle(img, (120, 140), (700, 300), (200, 220, 245), -1)
    cv2.putText(img, "Living room", (160, 240), cv2.FONT_HERSHEY_SIMPLEX, 2.2, (20, 20, 20), 4, cv2.LINE_AA)
    cv2.putText(img, "Kitchen and dining area", (160, 560), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (20, 20, 20), 4, cv2.LINE_AA)
    return img


@unittest.skipUnless(HAVE_TESS, "Tesseract with English data not installed")
class ImageText(unittest.TestCase):
    def test_ocr_lines_and_grouping(self):
        lines = it.ocr_lines(diagram(), "eng")
        text = " ".join(l["text"].lower() for l in lines)
        self.assertIn("living", text); self.assertIn("kitchen", text)
        blocks = it.group_lines(lines)
        self.assertGreaterEqual(len(blocks), 2)   # two labels far apart stay separate blocks
        p = it._paragraph(0, "p0-img0-0", blocks[0], (100.0, 200.0, 460.0, 400.0))
        self.assertIn("-img", p.id)
        self.assertTrue(p.lines[0]["image"] == [100.0, 200.0, 460.0, 400.0])
        self.assertGreaterEqual(p.bbox[0], 100.0); self.assertGreaterEqual(p.bbox[1], 200.0)
        self.assertGreater(p.size, 5)

    def test_clean_picture_erases_only_words(self):
        img = diagram(); scale = 300 / 72
        lines = it.ocr_lines(img, "eng")
        words = [list(w[1]) for l in lines for w in l["words"]]
        out = it.clean_picture(img, words, scale)
        word_area = np.zeros(img.shape[:2], bool)
        for x0, y0, x1, y1 in words:
            word_area[int(y0 * scale):int(np.ceil(y1 * scale)), int(x0 * scale):int(np.ceil(x1 * scale))] = True
        diff = (np.abs(out.astype(int) - img.astype(int)).sum(axis=2) > 25)
        halo = cv2.dilate(word_area.astype(np.uint8), np.ones((13, 13), np.uint8)) > 0   # erase pads each word by <1 pt
        self.assertGreater(diff[word_area].sum(), 0)                       # text pixels changed
        self.assertEqual(int(diff[~halo].sum()), 0)                        # nothing beyond the word boxes touched
        # border and fill colour are intact; the text is gone (re-OCR finds no label words)
        self.assertTrue(np.array_equal(out[60:66, 60:1440], img[60:66, 60:1440]))
        again = " ".join(l["text"].lower() for l in it.ocr_lines(out, "eng"))
        self.assertNotIn("kitchen", again); self.assertNotIn("living", again)

if __name__ == "__main__":
    unittest.main(verbosity=2)
