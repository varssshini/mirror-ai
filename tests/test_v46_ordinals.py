"""V46: ordinal endings are right in every translation (1st, 2nd, 3rd ... never 1th, 2th)."""
import pathlib, re, sys, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.engine.ordinals import dutch, english, fix


class English(unittest.TestCase):
    def test_every_number(self):
        want = {1: "st", 2: "nd", 3: "rd", 4: "th", 10: "th", 11: "th", 12: "th", 13: "th", 20: "th", 21: "st", 22: "nd",
                23: "rd", 30: "th", 101: "st", 111: "th", 112: "th", 113: "th", 121: "st", 2754: "th"}
        for n, end in want.items():
            self.assertEqual(english(n), end, n)
            for wrong in ("st", "nd", "rd", "th"):
                self.assertEqual(fix(f"the {n}{wrong} floor", "en"), f"the {n}{end} floor")

    def test_sentences_from_real_leases(self):
        for text, want in (
                ("The 1th lease year ends on 05.05.2025", "The 1st lease year ends on 05.05.2025"),
                ("rent for the 2th lease year.", "rent for the 2nd lease year."),
                ("on the 1th Floor, Block D", "on the 1st Floor, Block D"),
                ("valid for the 13nd month", "valid for the 13th month"),
                ("valid for the 13. month", "valid for the 13th month"),
                ("the 1. lease year", "the 1st lease year"),
                ("1<sup>th</sup> and 22<sup>th</sup> floor", "1<sup>st</sup> and 22<sup>nd</sup> floor"),
                ("<b>3</b>th floor, 2 nd floor", "<b>3</b>rd floor, 2nd floor"),
                ("THE 2TH FLOOR", "THE 2ND FLOOR"), ("the 1,001th copy", "the 1,001st copy")):
            self.assertEqual(fix(text, "en"), want)
            self.assertEqual(fix(want, "en"), want)

    def test_other_text_stays(self):
        for text in ("1. Month and year of the lease", "Section 2.1 the tenant", "London SW1A 5ND", "1012TH Amsterdam", "12 st", "5 things",
                     "1st, 2nd, 3rd, 4th, 11th", "Clause 1.2th", "ends on 01.05.2025", "the area is 3. The floor is wood"):
            self.assertEqual(fix(text, "en"), text)


class OtherTargets(unittest.TestCase):
    def test_wrong_english_ending_is_fixed_for_every_target(self):
        for tgt in ("de", "sv", "pl", "tr", "it", "es", "nl", "fr"):
            self.assertEqual(fix("125 1th Avenue", tgt), "125 1st Avenue")

    def test_french_and_dutch(self):
        self.assertEqual(fix("au 1ème étage, la 1ème année, le 2e étage", "fr"), "au 1er étage, la 1re année, le 2e étage")
        self.assertEqual(fix("1<sup>e</sup> étage", "fr"), "1<sup>er</sup> étage")
        self.assertEqual(fix("de 1de, 2ste, 8de, 12ste en 20de; 3e", "nl"), "de 1ste, 2de, 8ste, 12de en 20ste; 3e")
        self.assertEqual([dutch(n) for n in (1, 2, 8, 11, 18, 19, 21, 100, 102)],
                         ["ste", "de", "ste", "de", "de", "de", "ste", "ste", "de"])


class Pipeline(unittest.TestCase):
    def test_every_source_language_goes_through_it(self):
        import json, tempfile
        from unittest import mock
        import pymupdf
        from app.engine import pipeline, translate

        class Blind(translate.EchoProvider):              # an AI that always writes "th"
            def call(self, system, payload):
                return json.dumps({"translations": [{"id": s["id"], "text": re.sub(r"(⟦\d+⟧|\d+)\.?", r"\1th", s["text"])} for s in payload["segments"]],
                                   "newly_established_terms": [], "review_notes": []}), {}

        doc = pymupdf.open(); page = doc.new_page()
        page.insert_text((60, 100), "Contrat texte 1. bail kira 2. hyra umowa 13. huur", fontsize=12)
        data = doc.tobytes()
        for src in ("fr", "tr", "sv", "pl", "nl", "it", "de"):
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, \
                    mock.patch.object(translate, "make_provider", lambda s: Blind(s)):
                d = pathlib.Path(d); (d / "input.pdf").write_bytes(data)
                settings = translate.Settings(provider="anthropic", api_key="x", model="x", source_lang=src, target_lang="en")
                pipeline.run(d, settings, ["pdf"], False, "t", lambda *a: None)
                text = " ".join(p.target for p in pipeline.load_model(d / "model.json").paragraphs())
            for want in ("1st bail", "2nd hyra", "13th huur"):
                self.assertIn(want, text, src)


if __name__ == "__main__":
    unittest.main()
