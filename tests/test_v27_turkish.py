"""V27: Turkish <-> English (languages/tr.py) and the lock on every other language.

The fingerprints below are the SHA-256 (first 16 hex digits) of the exact translation system prompt of each locked
language pair as it was when Turkish was added (V26 baseline). Adding Turkish must not change a single byte of them.
If a deliberate GENERAL prompt change is ever made for all languages, update this table in the same commit."""
import hashlib
import json
import pathlib
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

import pymupdf

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'backend'))
from app.engine import translate as T
from app.engine.pipeline import run
from app.languages import tr
from app.languages.common_rules import ENGLISH_FIGURES_RULES, MANDATORY_RULES
from app.languages.features import advanced

LOCKED_PROMPTS = {
    "fr>en": "e21882eda2cfd61f", "en>fr": "43c2c1c9df1a7ee6",
    "sv>en": "540e9d171d893295", "en>sv": "f5918af549ea5b58",
    "pl>en": "8e56635d12aaccd8", "en>pl": "48e1fb88c2fef465",
    "nl>en": "cd179c51fb5bdbd4", "en>nl": "fdeb62204753a0c6",
    "it>en": "9cdbb60a452c34a1", "en>it": "877657e7a9d06ddc",
    "de>en": "1f93b96149ac6f4f", "en>de": "7936d040370360e7",
    "es>en": "cfb1a105b4dcc439", "en>es": "656c9057d56eb3dd",
}


class Capture(T.EchoProvider):
    """Remembers the system prompt and returns every segment unchanged."""
    last = {}

    def call(self, system, payload):
        Capture.last["system"] = system
        return json.dumps({"translations": [{"id": s["id"], "text": s["text"]} for s in payload["segments"]],
                           "newly_established_terms": []}), {}


def system_prompt(src, tgt):
    s = T.Settings("gemini", "fake", source_lang=src, target_lang=tgt, glossary={})
    with patch("app.engine.translate.make_provider", return_value=Capture(s)):
        T.translate_segments([{"id": "s0", "text": "Hello world"}], s)
    return Capture.last["system"]


class Lock(unittest.TestCase):
    def test_prompts_of_every_locked_pair_are_unchanged(self):
        for pair, want in LOCKED_PROMPTS.items():
            src, tgt = pair.split(">")
            prompt = system_prompt(src, tgt)
            if tgt == "en":                                                # V42: added after the rulebook
                self.assertTrue(prompt.endswith(ENGLISH_FIGURES_RULES), pair)
                prompt = prompt.removesuffix(ENGLISH_FIGURES_RULES)
            self.assertTrue(prompt.endswith(MANDATORY_RULES), pair)      # V37: the general rulebook, every language
            got = hashlib.sha256(prompt.removesuffix(MANDATORY_RULES).encode()).hexdigest()[:16]
            self.assertEqual(got, want, f"the translation prompt of {pair} changed")

    def test_no_turkish_text_leaks_into_other_languages(self):
        for pair in LOCKED_PROMPTS:
            src, tgt = pair.split(">")
            self.assertNotIn("Turkish", system_prompt(src, tgt).replace("Turkish lira", ""), pair)

    def test_advanced_toolset_only_for_english_turkish_pairs(self):
        self.assertTrue(advanced("en", "tr") and advanced("tr", "en"))
        self.assertFalse(advanced("tr", "fr") or advanced("fr", "tr") or advanced("tr", "de"))
        self.assertTrue(advanced("en", "fr") and advanced("sv", "en") and advanced("pl", "en") and advanced("nl", "en"))
        self.assertFalse(advanced("it", "en"))                    # Italian stays outside, as before


class Prompts(unittest.TestCase):
    def test_english_to_turkish_uses_the_client_prompt_verbatim(self):
        p = system_prompt("en", "tr")
        self.assertIn(tr.TO_TURKISH, p)
        for must in ("You are a certified legal translator. Translate English contract documents into Turkish",
                     "İŞYERİ KİRA SÖZLEŞMESİ", "[Çevirmen notu: ...]", "KİRALAYAN ve KİRACI birlikte \"Taraflar\" olarak anılır.",
                     "Türk Borçlar Kanunu m.344", "Turkish runs 10-25% longer than English."):
            self.assertIn(must, p)
        self.assertNotIn("Translate Turkish (tr-TR) contract documents into English", p)

    def test_turkish_to_english_uses_the_turned_around_prompt(self):
        p = system_prompt("tr", "en")
        self.assertIn(tr.PROMPT_RULES, p)
        self.assertIn("Translate Turkish (tr-TR) contract documents into English", p)
        self.assertIn("BUSINESS PREMISES LEASE AGREEMENT", p)
        self.assertIn("[Translator's note: ...]", p)
        self.assertNotIn(tr.TO_TURKISH, p)


class NumbersBlock(unittest.TestCase):
    """The client's NUMBERS, CURRENCY, DATES AND TIME block is in the Turkish -> English prompt, and the code agrees."""

    def test_block_is_in_the_prompt_next_to_the_existing_rules(self):
        p = tr.PROMPT_RULES
        for part in ("NUMBERS, CURRENCY, DATES AND TIME (Turkish source)", "OnAltıBinTürkLirası",
                     "Sixteen Thousand Turkish Lira", "KDV dahil = VAT included", "2:30 PM style", "TSİ = Turkey Time (UTC+3)",
                     "Never group years, phone numbers, ID numbers, IBANs or room codes.",
                     "NAMES AND IDENTIFIERS", "FIXED WORDING FOR REPEATED CLAUSES"):
            self.assertIn(part, p)
        self.assertNotIn("MM/DD/YYYY", p)                     # no rule contradicts the block
        self.assertNotIn("MM/DD/YYYY", tr.__doc__)

    def test_amount_in_words(self):
        self.assertEqual(tr.words_to_int("on altı bin Türk lirası"), 16000)
        self.assertEqual(tr.words_to_int("OnAltıBinTürkLirası"), 16000)
        self.assertEqual(tr.words_to_int("BirMilyonİkiYüzElliBinTürkLirası"), 1250000)
        self.assertEqual(tr.words_to_int("yüz yirmi beş"), 125)
        self.assertIsNone(tr.words_to_int("not a number"))

    def test_a_figure_that_disagrees_with_its_words_is_flagged(self):
        ok = tr.protect("16.000,00 TL (on altı bin Türk lirası)", "tr")[2]
        self.assertEqual(ok, [])
        self.assertEqual(tr.protect("₺16.000,00 (OnAltıBinTürkLirası)", "tr")[2], [])
        bad = tr.protect("616.000,00 TL (OnAltıBinTürkLirası)", "tr")[2]            # ₺ read as 6
        self.assertEqual(len(bad), 1)
        self.assertIn("616.000,00", bad[0])
        self.assertEqual(tr.protect("650.000 TL (yazıyla anlaşılmaz)", "tr")[2], [])   # not understood: no false alarm
        self.assertEqual(tr.protect("16.000,00 TL (on altı bin Türk lirası)", "en")[2], [])


class DoublePercent(unittest.TestCase):
    """A percentage placeholder already holds its % sign; Gemini wrote another one ("10%%") on a real job."""

    def test_tidy(self):
        self.assertEqual(tr.tidy("a rate of 10%% (ten percent), at least 10%% of the rent"), "a rate of 10% (ten percent), at least 10% of the rent")
        self.assertEqual(tr.tidy("10% and 5 % and 100%"), "10% and 5 % and 100%")
        self.assertEqual(tr.tidy("10% %"), "10%")

    def test_prompt_tells_the_model(self):
        self.assertIn("already contains the % sign", tr.PROMPT_RULES)

    def test_a_job_whose_model_repeats_the_percent_sign(self):
        from app.engine import translate
        from app.engine.protect import restore
        p, values, _ = tr.protect("yıllık %10 (on) gecikme faizi", "tr")
        self.assertEqual(values, ["10%"])
        model_reply = p.replace("⟦1⟧", "⟦1⟧%") + " (ten percent)"                      # what Gemini did
        self.assertEqual(tr.tidy(restore(model_reply, values)), "yıllık 10% (on) gecikme faizi (ten percent)")


class Rules(unittest.TestCase):
    def conv(self, src, text):
        p, values, flags = tr.protect(text, src)
        from app.engine.protect import restore
        return restore(p, values), flags

    def test_english_to_turkish(self):
        cases = {
            "TRY 650,000": "650.000 TL",                 # prompt rule 8
            "1,234.56": "1.234,56",
            "50%": "%50",
            "July 1, 2026": "01 Temmuz 2026",            # rule 9: a written date stays written
            "03/04/2026": "04.03.2026",                  # US numeric MM/DD/YYYY -> DD.MM.YYYY
            "2026-03-04": "04.03.2026",
            "1st August 2026": "01 Ağustos 2026",
            "$1,000": "1.000 USD",
            "87.35 m2": "87,35 m²",
            "clause 5.2": "clause 5.2",                  # a clause number is not a decimal
            "Article 344": "Article 344",
            "TC 12345678901": "TC 12345678901",          # identifiers digit for digit
            "5th (fifth) day": "5th (fifth) day",        # ordinals are left to the model ("5'inci")
        }
        for src_text, want in cases.items():
            self.assertEqual(self.conv("en", src_text)[0], want, src_text)

    def test_turkish_to_english(self):
        cases = {
            "650.000 TL": "TRY 650,000",
            "16.000,00 TL (on altı bin Türk lirası)": "TRY 16,000.00 (on altı bin Türk lirası)",
            "1.234,56": "1,234.56",
            "%50": "50%",
            "01 Temmuz 2026": "July 1, 2026",
            "1 MAYIS 2026": "May 1, 2026",               # capitals: I is dotless
            "15 Ağustos 2026": "August 15, 2026",
            "01.07.2026": "July 1, 2026",                # DD.MM.YYYY -> month name (client rule)
            "1/7/2026": "July 1, 2026",
            "31-12-2025": "December 31, 2025",
            "12/11/2025": "November 12, 2025",           # handwritten day/month
            "01.01.2026 – 31.12.2026": "January 1, 2026 – December 31, 2026",
            "2.500 €": "EUR 2,500",
            "87,35 m²": "87.35 m²",
            "Madde 5.2": "Madde 5.2",
            "saat 14:30": "saat 2:30 PM",
            "Saat 14.30": "Saat 2:30 PM",
            "00:15": "12:15 AM",
            "12:00": "12:00 PM",
            "6. Kat": "6th Kat",                         # an ordinal period: 6th floor
            "2754. Sokak": "2754th Sokak",
            "21. Sokak": "21st Sokak",
            "12. Kat": "12th Kat",
            "1. KİRACI sorumludur": "1. KİRACI sorumludur",   # a list marker is not an ordinal
            "akşamına kadar": "akşamına kadar",          # vague times stay vague
            "Tel 0212 555 12 34": "Tel 0212 555 12 34",
        }
        for src_text, want in cases.items():
            self.assertEqual(self.conv("tr", src_text)[0], want, src_text)

    def test_impossible_dates_are_kept_and_flagged(self):
        out, flags = self.conv("tr", "32.13.2026")
        self.assertEqual(out, "32.13.2026")
        self.assertTrue(flags)
        out, flags = self.conv("en", "13/25/2026")
        self.assertEqual(out, "13/25/2026")
        self.assertTrue(flags)

    def test_a_date_is_not_taken_for_a_phone_number(self):
        self.assertEqual(self.conv("tr", "01-07-2026")[0], "July 1, 2026")

    def test_digits_the_model_invents_are_reported(self):
        p, values, _ = tr.protect("Kira ⟦1⟧", "tr")
        self.assertTrue(any("Unprotected" in m for m in tr.validate("Kira bedeli", "Rent 500")))


class Pipeline(unittest.TestCase):
    """The whole job, with an AI that returns every block unchanged: dates are converted, figures stay as written (V38)."""

    def run_job(self, src, tgt, lines):
        with tempfile.TemporaryDirectory() as temp:
            f = pathlib.Path(temp)
            doc = pymupdf.open()
            page = doc.new_page(width=595, height=842)
            for k, line in enumerate(lines):
                page.insert_text((72, 100 + 30 * k), line, fontsize=11, fontname="helv")
            doc.save(f / "input.pdf")
            s = T.Settings("gemini", "fake", source_lang=src, target_lang=tgt, glossary={})
            with patch("app.engine.translate.make_provider", return_value=Capture(s)):
                run(f, s, ["pdf"], True, "Test", lambda *a: None)
            return pymupdf.open(f / "out" / "translated.pdf")[0].get_text()

    def test_english_to_turkish_job(self):
        text = self.run_job("en", "tr", ["The rent is TRY 650,000 per year.", "Signed on July 1, 2026 with 50% paid in advance."])
        self.assertIn("TRY 650,000", text)
        self.assertIn("01 Temmuz 2026", text)
        self.assertIn("50%", text)

    def test_turkish_to_english_job(self):
        text = self.run_job("tr", "en", ["Kira bedeli yillik 650.000 TL dir.", "01 Temmuz 2026 tarihinde 1.234,56 TL odenir."])
        self.assertIn("TRY 650,000", text)          # V42: English notation into English
        self.assertIn("July 1, 2026", text)
        self.assertIn("TRY 1,234.56", text)


if __name__ == '__main__':
    unittest.main()
