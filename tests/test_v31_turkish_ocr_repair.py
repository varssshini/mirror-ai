"""V31 (Part A): Turkish OCR re-read (engine/tr_ocr.py), OCR repair (engine/tr_repair.py), prompt rules and glossary."""
import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

import pymupdf

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'backend'))
from app.engine import translate as T
from app.engine import tr_ocr, tr_repair
from app.engine.pipeline import run
from app.languages import tr


class Words(unittest.TestCase):
    def test_is_at_word_start(self):
        for src, want in (("1$ Merkezi", "İş Merkezi"), ("I$ Merkezi", "İş Merkezi"), ("l$yeri", "İşyeri"),
                          ("I; Merkezi", "İş Merkezi"), ("1; MERKEZİ", "İŞ MERKEZİ")):
            self.assertEqual(tr_repair.repair_text(src)[0], want, src)

    def test_letters_inside_words_only_when_the_word_list_agrees(self):
        self.assertEqual(tr_repair.repair_text("Sbzlejme No: FO 040")[0], "Sözleşme No: FO 040")    # b->ö, j->ş
        self.assertEqual(tr_repair.repair_text("S0zleşme")[0], "Sözleşme")                           # 0->ö
        self.assertEqual(tr_repair.repair_text("ödeme $ekli")[0], "ödeme şekli")                       # $->ş
        self.assertEqual(tr_repair.repair_text("G6zlük")[0], "G6zlük")                                 # unknown: left

    def test_doubtful_words_are_reported_not_guessed(self):
        text, fixes, unsure = tr_repair.repair_text("Kira sozle^mesi ve G6zl")
        self.assertEqual(text, "Kira sozle^mesi ve G6zl")
        self.assertEqual(fixes, [])
        self.assertEqual(unsure, ["sozle^mesi", "G6zl"])

    def test_j_only_between_vowels_or_before_a_consonant(self):
        self.assertEqual(tr_repair.repair_text("proje major")[0], "proje major")

    def test_blok_and_bes(self):
        self.assertEqual(tr_repair.repair_text("No: 78 Kat: 1 8 Blok")[0], "No: 78 Kat: 1 B Blok")
        self.assertEqual(tr_repair.repair_text("88 Blok")[0], "88 Blok")                 # only a single 8
        self.assertEqual(tr_repair.repair_text("5 (BE5) yıl")[0], "5 (BEŞ) yıl")

    def test_digits_and_money_are_left_alone(self):
        self.assertEqual(tr_repair.repair_text("Bedel $100 ve 1.234,56 TL")[0], "Bedel $100 ve 1.234,56 TL")

    def test_tags_survive(self):
        self.assertEqual(tr_repair.repair_text("<b>Sbzlejme</b> No")[0], "<b>Sözleşme</b> No")


class AmountsInWords(unittest.TestCase):
    def test_joined_and_garbled_words_are_read(self):
        self.assertEqual(tr_repair.read_words("İKİYÜZDÖRTBİNSEKİZYÜZ")[0], 204800)
        self.assertEqual(tr_repair.read_words("Onbirbinyediyuzyctmi^altiTUrkl.iras")[0], 11776)
        self.assertEqual(tr_repair.read_words("on altı bin Türk lirası"), (16000, 0))
        self.assertIsNone(tr_repair.read_words("qwerty zzzz"))

    def test_damaged_words_are_rewritten_from_the_figure(self):
        text, notes = tr_repair.repair_amounts("11.776,00TL (Onbirbinyediyuzyctmi^altiTUrkl.iras) + KDV")
        self.assertEqual(text, "11.776,00TL (Eleven thousand seven hundred seventy-six Turkish Liras) + KDV")
        self.assertEqual(len(notes), 1)

    def test_the_figure_wins_when_they_disagree(self):
        text, notes = tr_repair.repair_amounts("616.000,00 TL (OnAltıBinTürkLirası)")
        self.assertEqual(text, "616.000,00 TL (Six hundred sixteen thousand Turkish Liras)")
        self.assertIn("differs from the figure", notes[0])

    def test_clean_matching_words_are_left_to_the_model(self):
        self.assertEqual(tr_repair.repair_amounts("204.800,00 TL (İKİYÜZDÖRTBİNSEKİZYÜZ TÜRK LİRASI)")[1], [])

    def test_unreadable_words_are_only_reported(self):
        text, notes = tr_repair.repair_amounts("650.000 TL (qwerty zzzz)")
        self.assertEqual(text, "650.000 TL (qwerty zzzz)")
        self.assertIn("could not be read", notes[0])

    def test_english_numbers(self):
        self.assertEqual(tr_repair.english_words(204800), "two hundred four thousand eight hundred")
        self.assertEqual(tr_repair.english_words(1250000), "one million two hundred fifty thousand")


class Ocr(unittest.TestCase):
    def scan(self, folder, words):
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 400, 560), False)
        pix.clear_with(255)
        page.insert_image(page.rect, pixmap=pix)
        y = 100
        for w in words:
            page.insert_text((72, y), w, fontsize=11, render_mode=3)
            y += 20
        path = folder / "scan.pdf"
        doc.save(path)
        return path

    def test_damaged_layer_is_replaced_and_turkish_letters_survive(self):
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            src = self.scan(t, ["Sdzle$me be^inci i? giiniine", "Kira^ s$zle$me G6zl", "1$ Merkezi Ka^t", "be^ yil o^n"])
            fresh = [[(pymupdf.Rect(72, 90, 170, 102), "Sözleşme"), (pymupdf.Rect(175, 90, 260, 102), "beşinci")],
                     [(pymupdf.Rect(72, 110, 160, 122), "İş"), (pymupdf.Rect(165, 110, 260, 122), "Merkezi"),
                      (pymupdf.Rect(265, 110, 320, 122), "ğüıöç"), (pymupdf.Rect(325, 110, 380, 122), "yıl")]]
            note = tr_ocr.reread(src, t / "out.pdf", reader=lambda page: fresh)
            self.assertIn("Turkish OCR", note)
            text = pymupdf.open(t / "out.pdf")[0].get_text()
            for w in ("Sözleşme", "beşinci", "İş", "Merkezi", "ğüıöç", "yıl"):
                self.assertIn(w, text)

    def test_reliable_layer_is_kept(self):
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            src = self.scan(t, ["Kira sözleşmesi bu tarihte başlar ve bir yıl sürer."])
            self.assertEqual(tr_ocr.reread(src, t / "out.pdf", reader=lambda p: [[(pymupdf.Rect(1, 1, 9, 9), "x")]]), "")

    def test_missing_turkish_data_does_not_stop_the_job(self):
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            src = self.scan(t, ["Sdzle$me be^inci"])
            with patch("app.engine.tr_ocr.find_tesseract", side_effect=tr_ocr.OcrUnavailable(tr_ocr.MISSING)):
                self.assertEqual(tr.prepare(src, t / "out.pdf"), "")
        self.assertIn("tur.traineddata", tr.WARNINGS[0])
        self.assertIn("tessdata", tr.WARNINGS[0])
        self.assertIn("existing text layer of the scan was used", tr.WARNINGS[0])

    def test_switch_off(self):
        with patch.dict("os.environ", {"MIRROR_TR_REREAD": "0"}):
            self.assertEqual(tr.prepare("whatever.pdf", "out.pdf"), "")


class Prompt(unittest.TestCase):
    def test_client_rules_are_in_the_turkish_to_english_prompt(self):
        p = tr.PROMPT_RULES
        for part in ('"İşbu" means "this"', '"İş Merkezi" = "Business Center"', '"1st lease year"', 'Never "1th"',
                     '"5 (BEŞ)" become "5 (FIVE)"', "Kiralanan = Leased Premises", "Muacceliyet = Acceleration",
                     "Uyarlama Yasağı = Prohibition of Adaptation", "İşletme Gideri = Operating Expenses",
                     "identical\n  English title"):
            self.assertIn(part, p)
        self.assertNotIn("Kiralanan = the Premises", p)              # no rule contradicts the strict list

    def test_glossary_has_strict_terms_and_headings_in_both_cases(self):
        g = tr.GLOSSARY
        self.assertEqual(g["Kiralanan"], "Leased Premises")
        self.assertEqual(g["KİRALANAN"], "Leased Premises")
        self.assertEqual(g["Kiralananın Devri, Alt Kira"], "Assignment of the Leased Premises, Subleasing")
        self.assertEqual(g["KİRALANANIN DEVRİ, ALT KİRA"], "ASSIGNMENT OF THE LEASED PREMISES, SUBLEASING")

    def test_heading_in_contents_and_text_gets_the_same_locked_title(self):
        from app.engine import glossary as terms
        for line in ("MADDE 7 - KİRALANANIN DEVRİ, ALT KİRA ........ 5", "MADDE 7 – KİRALANANIN DEVRİ, ALT KİRA"):
            self.assertEqual(terms.find(tr.GLOSSARY, line).get("KİRALANANIN DEVRİ, ALT KİRA"),
                             "ASSIGNMENT OF THE LEASED PREMISES, SUBLEASING", line)


class Capture(T.EchoProvider):
    def call(self, system, payload):
        return json.dumps({"translations": [{"id": s["id"], "text": s["text"]} for s in payload["segments"]],
                           "newly_established_terms": []}), {}


class Job(unittest.TestCase):
    def test_repair_runs_for_turkish_scans_only(self):
        from app.engine import pipeline
        code = pathlib.Path(pipeline.__file__).read_text(encoding="utf-8")
        self.assertIn("repair_model(model)", code)
        self.assertIn('settings.source_lang == "tr"', code)

    def test_turkish_digital_job_still_runs(self):
        with tempfile.TemporaryDirectory() as temp:
            f = pathlib.Path(temp)
            doc = pymupdf.open()
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 100), "Kira bedeli 11.776,00 TL dir.", fontsize=11, fontname="helv")
            doc.save(f / "input.pdf")
            s = T.Settings("gemini", "fake", source_lang="tr", target_lang="en", glossary={})
            with patch("app.engine.translate.make_provider", return_value=Capture(s)), \
                    patch.dict("os.environ", {"MIRROR_TR_REREAD": "0"}):
                run(f, s, ["pdf"], True, "Test", lambda *a: None)
            self.assertIn("TRY 11,776.00", pymupdf.open(f / "out" / "translated.pdf")[0].get_text())


if __name__ == '__main__':
    unittest.main()
