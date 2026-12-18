"""V19: add a new text block (segment) in the rich editor - backend, rendering (PDF + Word) and the API."""
import json, pathlib, shutil, sys, tempfile, unittest, zipfile
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import pymupdf  # noqa: E402
from app.engine import pipeline  # noqa: E402
from app.engine.add_block import make_block, is_added  # noqa: E402
from app.engine.translate import Settings, EchoProvider  # noqa: E402

LINES = ["AVTAL OM HYRA", "Hyresgästen betalar hyra varje månad.", "Hyresvärden ansvarar för underhåll."]


class Echo(EchoProvider):
    def call(self, system, payload):
        return json.dumps({"translations": [{"id": s["id"], "text": s["text"]} for s in payload["segments"]]}), {}


def make_job(src="sv", tgt="en"):
    job = pathlib.Path(tempfile.mkdtemp()) / "job"; job.mkdir()
    d = pymupdf.open(); page = d.new_page(width=595, height=842)
    for i, t in enumerate(LINES):
        page.insert_text((60, 100 + 50 * i), t, fontsize=12, fontname="helv")
    d.save(job / "input.pdf")
    s = Settings("gemini", "fake", source_lang=src, target_lang=tgt, glossary={})
    with patch("app.engine.translate.make_provider", return_value=Echo(s)):
        pipeline.run(job, s, ["pdf", "docx"], True, "t", lambda *a: None)
    return job


class AddBlock(unittest.TestCase):
    def test_block_is_created_with_sensible_defaults(self):
        job = make_job()
        model = pipeline.load_model(job / "model.json")
        before = len(model.pages[0].paragraphs)
        p = make_block(model, 0, 0.2, 0.6, "Added by hand")
        self.assertTrue(is_added(p)); self.assertEqual(len(model.pages[0].paragraphs), before + 1)
        self.assertEqual(p.source, ""); self.assertEqual(p.lines, [])          # nothing under it is erased
        x0, y0, x1, y1 = p.rich["box"]
        self.assertAlmostEqual(x0, 0.2 * 595, 1); self.assertAlmostEqual(y0, 0.6 * 842, 1)
        self.assertTrue(0 <= x0 < x1 <= 595 and 0 <= y0 < y1 <= 842)
        self.assertIn("Added by hand", p.rich["html"])

    def test_block_is_kept_on_the_page_edge(self):
        model = pipeline.load_model(make_job() / "model.json")
        p = make_block(model, 0, 1.0, 1.0)
        x0, y0, x1, y1 = p.rich["box"]
        self.assertLessEqual(x1, 595.01); self.assertLessEqual(y1, 842.01)

    def test_bad_requests_are_refused(self):
        model = pipeline.load_model(make_job() / "model.json")
        with self.assertRaises(ValueError): make_block(model, 5)
        with self.assertRaises(ValueError): make_block(model, 0, text="   ")

    def test_french_can_add_a_block_too(self):          # enabled for French in V20 (its translation rules stay frozen)
        for src, tgt in (("fr", "en"), ("en", "fr")):
            model = pipeline.load_model(make_job(src, tgt) / "model.json")
            self.assertTrue(is_added(make_block(model, 0, 0.1, 0.7, "Ajouté à la main")))

    def test_block_can_be_rendered_in_french_job(self):
        job = make_job("fr", "en")
        model = pipeline.load_model(job / "model.json")
        make_block(model, 0, 0.1, 0.7, "Ajouté à la main")
        pipeline.render_outputs(job, model, ["pdf"], "t", lambda *a: None)
        self.assertIn("Ajouté à la main", pymupdf.open(job / "out" / "translated.pdf")[0].get_text())

    def test_block_appears_in_pdf_and_word_and_old_text_stays(self):
        job = make_job()
        model = pipeline.load_model(job / "model.json")
        make_block(model, 0, 0.1, 0.7, "Hand added sentence")
        pipeline.render_outputs(job, model, ["pdf", "docx"], "t", lambda *a: None)
        pdf_text = pymupdf.open(job / "out" / "translated.pdf")[0].get_text()
        self.assertIn("Hand added sentence", pdf_text)
        self.assertIn("AVTAL OM HYRA", pdf_text)                              # echo translator: original blocks intact
        xml = zipfile.ZipFile(job / "out" / "translated.docx").read("word/document.xml").decode()
        self.assertIn("Hand added sentence", xml); self.assertNotIn("w:framePr", xml)

    def test_deleted_block_leaves_no_trace(self):
        job = make_job()
        model = pipeline.load_model(job / "model.json")
        p = make_block(model, 0, 0.1, 0.7, "Soon removed")
        p.rich["deleted"] = True
        pipeline.render_outputs(job, model, ["pdf", "docx"], "t", lambda *a: None)
        self.assertNotIn("Soon removed", pymupdf.open(job / "out" / "translated.pdf")[0].get_text())
        self.assertNotIn("Soon removed", zipfile.ZipFile(job / "out" / "translated.docx").read("word/document.xml").decode())


if __name__ == "__main__":
    unittest.main()
