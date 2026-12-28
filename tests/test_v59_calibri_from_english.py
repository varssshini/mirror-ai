"""V59: everything translated from English is Calibri, in the PDF and in Word, for every language."""
import json
import pathlib
import re
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.engine import house_style, pipeline, translate  # noqa: E402

TARGETS = {
    "fr": "Le locataire paiera le loyer à l'échéance prévue, œuvre", "it": "Il conduttore pagherà il canone perché è dovuto",
    "pl": "Najemca zapłaci czynsz, źdźbło gęślą jaźń", "nl": "De huurder betaalt de huur, coördinatie één",
    "sv": "Hyresgästen ska betala hyran på förfallodagen", "tr": "Kiracı kirayı ödeyecektir, ığüşöç İŞĞ",
    "ru": "Арендатор обязан уплатить арендную плату", "ar": "يلتزم المستأجر بدفع الإيجار إلى Mirror Properties",
}
LINES = [("COMMERCIAL LEASE", "tibo", 16), ("The tenant shall pay the rent to the landlord every month.", "tiro", 10),
         ("The landlord shall keep the building in good repair.", "helv", 10),
         ("Notices must be sent by registered mail.", "cour", 10),
         ("The agreement ends when the tenant leaves the premises.", "tiit", 10),
         ("The deposit is returned to the tenant without delay.", "tibi", 10)]


def translated(lang, text):
    class Ai(translate.EchoProvider):
        def call(self, prompt, payload):
            return json.dumps({"translations": [{"id": s["id"], "text": text} for s in payload["segments"]],
                               "newly_established_terms": []}), {}

    d = pymupdf.open()
    page = d.new_page(width=595, height=842)
    for i, (line, font, size) in enumerate(LINES):
        page.insert_text((60, 90 + 60 * i), line, fontname=font, fontsize=size)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        job = pathlib.Path(t)
        (job / "input.pdf").write_bytes(d.tobytes())
        with mock.patch.object(translate, "make_provider", lambda s: Ai(s)):
            pipeline.run(job, translate.Settings(provider="anthropic", model="x", source_lang="en", target_lang=lang, glossary={}),
                         ["pdf", "docx"], True, "t", lambda *a: None)
        with pymupdf.open(job / "out/translated.pdf") as out:
            spans = [s for b in out[0].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"] if s["text"].strip()]
        xml = zipfile.ZipFile(job / "out/translated.docx").read("word/document.xml").decode()
    return spans, xml


@unittest.skipUnless(house_style.available(), "Calibri is not installed")
class FromEnglish(unittest.TestCase):
    def test_every_language_is_calibri(self):
        for lang, text in TARGETS.items():
            with self.subTest(lang):
                spans, xml = translated(lang, text)
                self.assertTrue(spans)
                self.assertEqual({s["font"] for s in spans if "Calibri" not in s["font"]}, set())
                self.assertEqual(set(re.findall(r'w:(?:ascii|hAnsi|cs|eastAsia)="([^"]+)"', xml)), {"Calibri"})

    def test_arabic_is_upright_and_latin_words_keep_their_italics(self):
        spans, xml = translated("ar", TARGETS["ar"])
        italic = "".join(s["text"] for s in spans if "Italic" in s["font"])
        self.assertIn("Mirror", italic)
        self.assertNotRegex(italic, "[\u0600-\u06ff]")
        for run in re.findall(r"<w:r>.*?</w:r>", xml):
            if re.search("[\u0600-\u06ff]", run):
                self.assertNotIn("<w:iCs/>", run)


if __name__ == "__main__":
    unittest.main()
