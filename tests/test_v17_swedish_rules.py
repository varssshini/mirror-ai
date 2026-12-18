"""V17: Swedish <-> American English rules (dates, times, numbers, currency) and prompt content."""
import json, pathlib, sys, tempfile, unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import pymupdf  # noqa: E402
from app.languages import sv  # noqa: E402
from app.engine.protect import restore  # noqa: E402


def conv(text, src):
    p, v, f = sv.protect(text, src)
    return restore(p, v), f


class SwedishToAmerican(unittest.TestCase):
    def test_dates_are_us_month_day_year(self):
        out, _ = conv("från 2019-07-01 och 20190701 samt 1 juli 2019 och 1:a juli 2019", "sv")
        self.assertEqual(out.count("July 1, 2019"), 4)
        self.assertNotIn("07/01", out)

    def test_impossible_date_is_kept_and_flagged(self):
        out, flags = conv("2019-02-31", "sv")
        self.assertEqual(out, "2019-02-31"); self.assertTrue(flags)

    def test_time_period_is_not_a_decimal(self):
        self.assertEqual(conv("kl. 14.00", "sv")[0], "2:00 PM")
        self.assertEqual(conv("kl 09.30", "sv")[0], "9:30 AM")

    def test_numbers_and_currency(self):
        self.assertEqual(conv("78 518 kr", "sv")[0], "SEK 78,518")
        self.assertEqual(conv("1 234,56 kronor", "sv")[0], "SEK 1,234.56")
        self.assertEqual(conv("SEK 12 500", "sv")[0], "SEK 12,500")
        self.assertEqual(conv("5 000 tkr", "sv")[0], "SEK 5,000 thousand")
        self.assertEqual(conv("3 mkr", "sv")[0], "SEK 3 million")
        self.assertEqual(conv("1 234 567", "sv")[0], "1,234,567")

    def test_units_stay_metric_and_ids_are_untouched(self):
        self.assertEqual(conv("68,50 kvm", "sv")[0], "68.50 m²")
        for ident in ("556993-2881", "08-123 45 67", "070 123 456 78", "99-2559-1-9122-1"):
            self.assertEqual(conv("nr " + ident, "sv")[0], "nr " + ident)


class AmericanToSwedish(unittest.TestCase):
    def test_numeric_us_dates_are_month_first(self):
        self.assertEqual(conv("03/04/2026", "en")[0], "2026-03-04")           # March 4, NOT 3 April
        self.assertEqual(conv("March 4, 2026", "en")[0], "2026-03-04")
        self.assertEqual(conv("4 March 2026", "en")[0], "2026-03-04")

    def test_day_first_numeric_date_is_flagged_not_guessed(self):
        out, flags = conv("25/03/2026", "en")
        self.assertEqual(out, "25/03/2026"); self.assertTrue(flags)

    def test_time(self):
        self.assertEqual(conv("2:00 PM", "en")[0], "kl. 14.00")
        self.assertEqual(conv("9 AM", "en")[0], "kl. 09.00")

    def test_numbers_and_currency(self):
        self.assertEqual(conv("$1,234.56", "en")[0], "1 234,56 USD")
        self.assertEqual(conv("1,234.56", "en")[0], "1 234,56")
        self.assertEqual(conv("SEK 78,518", "en")[0], "78 518 kronor")
        self.assertEqual(conv("$1.5 million", "en")[0], "USD ⟦1⟧ million".replace("⟦1⟧", "1,5"))

    def test_article_numbers_and_us_units_are_kept(self):
        self.assertEqual(conv("Article 4.1.2", "en")[0], "Article 4.1.2")
        self.assertEqual(conv("12 ft and 5 lb", "en")[0], "12 ft and 5 lb")
        self.assertEqual(conv("+1 (555) 123-4567", "en")[0], "+1 (555) 123-4567")


class PromptRules(unittest.TestCase):
    def test_swedish_to_english_prompt(self):
        r = sv.PROMPT_RULES
        for needle in ("July 1, 2019", "biljon = trillion", "Oxford", "elevator", "first floor (US)", "VAT",
                       "Title Case", "5-15% shorter"):
            self.assertIn(needle, r)
        self.assertNotIn("written \"1 July 2019\"", r)               # the old British-style date rule is gone

    def test_english_to_swedish_prompt(self):
        r = sv.TO_SWEDISH
        for needle in ("month/day/year", "03/04/2026", "2026-03-04", "USD", "biljon", "sales tax", "sentence case"):
            self.assertIn(needle, r)


class Pipeline(unittest.TestCase):
    def run_job(self, lines, src, tgt):
        from app.engine import pipeline, translate
        from app.engine.translate import Settings, EchoProvider

        class Echo(EchoProvider):
            def call(self, system, payload):
                self.seen = payload
                return json.dumps({"translations": [{"id": s["id"], "text": s["text"]} for s in payload["segments"]]}), {}
        tmp = pathlib.Path(tempfile.mkdtemp())
        d = pymupdf.open(); page = d.new_page(width=595, height=842)
        for i, t in enumerate(lines):
            page.insert_text((50, 80 + 40 * i), t, fontsize=11, fontname="helv")
        d.save(tmp / "input.pdf")
        s = Settings("gemini", "fake", source_lang=src, target_lang=tgt, glossary={})
        with patch("app.engine.translate.make_provider", return_value=Echo(s)):
            pipeline.run(tmp, s, ["pdf"], True, "t", lambda *a: None)
        return [p for p in pipeline.load_model(tmp / "model.json").paragraphs()]

    def test_swedish_to_english_end_to_end(self):
        paras = self.run_job(["2019-07-01", "Hyran är 78 518 kr per manad."], "sv", "en")
        self.assertEqual(paras[0].target, "July 1, 2019")                     # a pure date is converted, not sent
        self.assertIn("SEK 78,518", paras[1].target)

    def test_english_to_swedish_end_to_end(self):
        paras = self.run_job(["03/04/2026", "The rent is $1,234.56 per month."], "en", "sv")
        self.assertEqual(paras[0].target, "2026-03-04")
        self.assertIn("1 234,56 USD", paras[1].target)


if __name__ == "__main__":
    unittest.main()
