"""Polish with the advanced toolset: pen signature removed from a scan, printed text translated, editor data written."""
import pathlib, sys, tempfile, unittest
import numpy as np
import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend")); sys.path.insert(0, str(ROOT / "tools"))
import golden_fixtures as gf  # noqa: E402
from app.engine import pipeline  # noqa: E402


def blue_ink(page, clip):
    pm = page.get_pixmap(dpi=150, clip=clip, alpha=False)
    a = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, 3).astype(int)
    return int(((a[..., 2] - a[..., 0] > 60) & (a[..., 2] > 120)).sum())      # blue-dominant pixels = pen ink


class PolishAdvanced(unittest.TestCase):
    def test_pen_signature_removed_printed_text_kept_and_translated(self):
        tmp = pathlib.Path(tempfile.mkdtemp()); pdf = tmp / "pl_scan.pdf"
        gf.scanned(pdf, "pl")
        sig = pymupdf.Rect(40, 480, 280, 560)
        before = blue_ink(pymupdf.open(pdf)[0], sig)
        self.assertGreater(before, 200)                                          # the signature is really there
        job, res = gf.run_job(pdf, "pl", "en")
        out = pymupdf.open(job / "out" / "translated.pdf")[0]
        self.assertLess(blue_ink(out, sig), 0.03 * before)                       # pen ink gone
        text = out.get_text()
        self.assertIn("LEASE AGREEMENT", text); self.assertIn("The tenant pays a monthly rent of", text)
        self.assertIn("1,234.56", text) if "1,234.56" in text else self.assertIn("1 234,56", text)
        self.assertTrue((job / "initial_model.json").exists() and (job / "editor.pdf").exists())  # restore / editor data exist
