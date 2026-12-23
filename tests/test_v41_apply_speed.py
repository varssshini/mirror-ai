"""V41: Apply changes cleans only the pages where the text to erase changed."""
import pathlib, sys, tempfile, unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import pymupdf
from app.engine import clean
from app.engine.model import DocModel, Page, Paragraph


def scanned_model():
    pages = []
    for n in range(3):
        ps = [Paragraph(id=f"p{n}-{k}", page=n, bbox=(60, 90 + 40 * k, 300, 104 + 40 * k), avail=(60, 90 + 40 * k, 500, 104 + 40 * k),
                        source=text, size=11, lines=[{"bbox": [60, 90 + 40 * k, 300, 104 + 40 * k], "baseline": 101 + 40 * k}])
              for k, text in enumerate(["De huurder betaalt.", "12.500"])]
        ps[0].target, ps[1].target, ps[1].translate = "The tenant pays.", None, False
        pages.append(Page(number=n, width=595, height=842, kind="scanned", paragraphs=ps))
    return DocModel(pages=pages, source_lang="nl", target_lang="en")


def scan_pdf(path):
    text = pymupdf.open(); out = pymupdf.open()
    for _ in range(3):
        p = text.new_page(width=595, height=842)
        p.insert_text((60, 101), "De huurder betaalt.", fontsize=11); p.insert_text((60, 141), "12.500", fontsize=11)
        out.new_page(width=595, height=842).insert_image(pymupdf.Rect(0, 0, 595, 842), pixmap=p.get_pixmap(dpi=150))
    out.save(path)


class Reuse(unittest.TestCase):
    def test_new_wording_keeps_every_cleaned_page(self):
        a, b = scanned_model(), scanned_model()
        p = b.pages[1].paragraphs[0]
        p.target, p.edited = "The tenant shall pay.", True
        self.assertEqual(clean.unchanged_pages(a, b), {0, 1, 2})

    def test_a_block_newly_erased_recleans_only_its_page(self):
        a, b = scanned_model(), scanned_model()
        b.pages[1].paragraphs[1].edited = True                 # the number was the scan's own pixels until now
        self.assertEqual(clean.unchanged_pages(a, b), {0, 2})

    def test_same_result_as_cleaning_everything(self):
        tmp = pathlib.Path(tempfile.mkdtemp()); src = tmp / "scan.pdf"; scan_pdf(src)
        a, b = scanned_model(), scanned_model()
        b.pages[1].paragraphs[1].edited = True
        clean.make_clean(str(src), a, str(tmp / "clean.pdf"))
        clean.make_clean(str(src), b, str(tmp / "full.pdf"))
        with patch.object(clean, "_clean_scan", wraps=clean._clean_scan) as cleaned:
            clean.make_clean(str(src), b, str(tmp / "clean.pdf"), previous=str(tmp / "clean.pdf"),
                             reuse=clean.unchanged_pages(a, b))
        self.assertEqual(cleaned.call_count, 1)
        pix = lambda f: [p.get_pixmap(dpi=72).samples for p in pymupdf.open(f)]
        self.assertEqual(pix(tmp / "clean.pdf"), pix(tmp / "full.pdf"))


if __name__ == "__main__":
    unittest.main()
