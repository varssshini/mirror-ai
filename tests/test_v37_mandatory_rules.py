"""V37: the client's mandatory translation rules reach every language, and rule breaks are retried, then flagged."""
import json, pathlib, sys, tempfile, unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))
from app.engine import translate as T
from app.engine.rule_check import findings as F
from app.languages.common_rules import ENGLISH_FIGURES_RULES, MANDATORY_RULES
from app.languages import ar, ru


def job(answers, text, src="en", tgt="fr", **kw):
    """answers: one (translation, review note, new terms) per AI call. Returns results, problems, payloads."""
    s = T.Settings("gemini", "fake", source_lang=src, target_lang=tgt, glossary=kw.pop("glossary", {}), **kw)
    sent = []

    class Fake(T.EchoProvider):
        def call(self, system, payload):
            sent.append(payload)
            t, note, terms = answers[min(len(sent), len(answers)) - 1]
            return json.dumps({"translations": [{"id": "s0", "text": t}], "newly_established_terms": terms,
                               "review_notes": [{"id": "s0", "issue": note}] if note else []}), {}
    with patch("app.engine.translate.make_provider", return_value=Fake(s)):
        r, p = T.translate_segments([{"id": "s0", "text": text}], s)
    return r, p, sent


class Everywhere(unittest.TestCase):
    def test_rules_end_the_prompt_of_every_language_both_ways(self):
        for code in T.LANGUAGES:
            for src, tgt in ((code, "en"), ("en", code)):
                if tgt == "auto" or src == tgt:
                    continue
                seen = {}

                class Cap(T.EchoProvider):
                    def call(self, system, payload):
                        seen["s"] = system
                        return super().call(system, payload)
                s = T.Settings("gemini", "x", source_lang=src, target_lang=tgt, glossary={})
                with patch("app.engine.translate.make_provider", return_value=Cap(s)):
                    T.translate_segments([{"id": "s0", "text": "Hello"}], s)
                last = MANDATORY_RULES + (ENGLISH_FIGURES_RULES if tgt == "en" else "")      # V42
                if ru.direction(src, tgt):       # V48: the client's own Russian prompts win over the rulebook, for Russian only
                    last += ru.PRECEDENCE + (ru.PRECEDENCE_TO_RUSSIAN if tgt == "ru" else ru.PRECEDENCE_TO_ENGLISH)
                if ar.direction(src, tgt):       # V52: the same for the client's Arabic prompts, for Arabic only
                    last += ar.PRECEDENCE_TO_ARABIC if tgt == "ar" else ar.PRECEDENCE_TO_ENGLISH
                self.assertTrue(seen["s"].endswith(last), (src, tgt))


class Checks(unittest.TestCase):
    def test_lost_negation(self):
        en = "The Tenant shall not sublease the Premises."
        for tgt, bad, ok in (("fr", "Le Preneur doit sous-louer les Locaux.", "Le Preneur ne doit pas sous-louer les Locaux."),
                             ("sv", "Hyresgästen ska hyra ut lokalen.", "Hyresgästen får inte hyra ut lokalen."),
                             ("pl", "Najemca musi podnajmować lokal.", "Najemca nie może podnajmować lokalu."),
                             ("nl", "Huurder moet het gehuurde verhuren.", "Huurder mag het gehuurde niet verhuren."),
                             ("tr", "Kiracı taşınmazı kiraya verir.", "Kiracı taşınmazı kiraya veremez."),
                             ("it", "Il Conduttore deve sublocare.", "Il Conduttore non deve sublocare.")):
            self.assertTrue(any("negation" in x for x in F(en, bad, "en", tgt)), tgt)
            self.assertEqual(F(en, ok, "en", tgt), [], tgt)
        for src, text in (("fr", "Le Preneur ne peut pas céder le bail."), ("sv", "Hyresgästen får inte överlåta avtalet."),
                          ("pl", "Najemca nie może zbyć lokalu."), ("nl", "Huurder mag het gehuurde niet verhuren."),
                          ("tr", "Kiracı sözleşmeyi devredemez."), ("it", "Il Conduttore non può cedere il contratto.")):
            self.assertTrue(F(text, "The Tenant may assign the Lease.", src, "en"), src)
            self.assertEqual(F(text, "The Tenant may not assign the Lease.", src, "en"), [], src)

    def test_fixed_phrases_are_not_a_lost_negation(self):
        self.assertEqual(F("Paid not later than Monday.", "Payé au plus tard lundi.", "en", "fr"), [])

    def test_mandatory_became_optional(self):
        self.assertTrue(F("Le Preneur doit payer le loyer.", "The Lessee may pay the rent.", "fr", "en"))
        self.assertEqual(F("Le Preneur doit payer le loyer.", "The Lessee shall pay the rent.", "fr", "en"), [])
        self.assertTrue(F("The Tenant shall pay the rent.", "Hyresgästen kan betala hyran.", "en", "sv"))
        self.assertEqual(F("The Tenant shall pay the rent.", "Le Preneur paie le loyer.", "en", "fr"), [])

    def test_company_names(self):
        s = "Vermieter ist die Real Estate GmbH."
        self.assertTrue(F(s, "The Landlord is Real Estate GMBH.", "de", "en"))
        self.assertEqual(F(s, "The Landlord is Real Estate GmbH.", "de", "en"), [])

    def test_locked_term_omission_and_repeat(self):
        self.assertTrue(F("Le bailleur signe.", "The owner signs.", "fr", "en", {"bailleur": "Landlord"}))
        self.assertEqual(F("Le bailleur signe.", "The Landlord signs.", "fr", "en", {"bailleur": "Landlord"}), [])
        long = "The Tenant maintains the Premises and all fixtures, fittings and equipment, and insures them against fire and water damage."
        self.assertTrue(F(long, "Le Preneur entretient les Locaux.", "en", "fr"))
        one = "Le Preneur entretient tous les équipements des Locaux loués."
        self.assertTrue(F("The Tenant maintains all equipment.", one + " " + one, "en", "fr"))


class Flow(unittest.TestCase):
    SRC = "The Tenant shall not sublease the Premises."
    BAD, OK = "Le Preneur doit sous-louer les Locaux.", "Le Preneur ne doit pas sous-louer les Locaux."

    def test_rule_break_is_corrected_by_one_retry(self):
        r, p, sent = job([(self.BAD, "", []), (self.OK, "", [])], self.SRC)
        self.assertEqual((r["s0"], p, len(sent)), (self.OK, {}, 2))
        self.assertIn("negation", sent[1]["note"])

    def test_rule_break_that_stays_is_flagged_and_text_kept(self):
        r, p, sent = job([(self.BAD, "", [])], self.SRC)
        self.assertEqual((r["s0"], len(sent)), (self.BAD, 2))
        self.assertTrue(p["s0"][0].startswith("Rule check:"))

    def test_good_translation_costs_one_call(self):
        self.assertEqual(len(job([(self.OK, "", [])], self.SRC)[2]), 1)

    def test_unclear_text_and_terms_survive_the_cache(self):
        with tempfile.TemporaryDirectory() as d:
            kw = dict(cache_file=str(pathlib.Path(d) / "c.json"), document="lease.pdf")
            term = [{"source": "Premises", "target": "Locaux"}]
            p1 = job([(self.OK, "date illegible", term)], self.SRC, **kw)[1]
            r, p2, sent = job([(self.OK, "", [])], self.SRC, **kw)
            self.assertEqual(sent, [])
            self.assertEqual(p1, p2); self.assertIn("date illegible", p2["s0"][0])
            sent = job([("Les Locaux.", "", [])], "The Premises.", **kw)[2]
            self.assertEqual(sent[0]["locked_glossary"], {"Premises": "Locaux"})


class ExactFigures(unittest.TestCase):
    """V38: figures are copied exactly in every language with its own number rules; dates keep their meaning."""

    def conv(self, m, text, src):
        from app.engine import exact_figures
        from app.engine.protect import restore
        p, v, f = exact_figures.protect(m, text, src, {})
        return restore(p, v), p

    def test_sheet_examples_from_english(self):
        from app.languages import nl, pl, sv, tr
        for m in (nl, pl, sv, tr):
            for t in ("$12,500.00", "5,000 SF", "$120,000", "3.5%", "Section 7.2(b)", "Dallas, TX 75201", "$1.5 million",
                      "+1 214 555 1234"):
                self.assertEqual(self.conv(m, t, "en")[0], t, m.__name__)

    def test_other_direction(self):
        from app.languages import nl, pl, sv, tr
        for m, src, items in ((nl, "nl", ("€ 1.234,56", "12,5%", "06-12-2026")), (pl, "pl", ("350,00 zł", "87,35 m2", "50,000,00 zł")),
                              (sv, "sv", ("78 518 kr", "1 234,56", "15 %", "556993-2881", "år 2019")),
                              (tr, "tr", ("650.000 TL", "₺16.000,00", "%10", "TR12 0006 2000 1234 0006 2978 45"))):
            for t in items:
                self.assertEqual(self.conv(m, t, src)[0], t)

    def test_june_12_never_becomes_december_6(self):
        from app.languages import nl, pl, sv, tr
        for m, want in ((nl, "06/12/2026"), (pl, "06/12/2026"), (sv, "2026-06-12"), (tr, "12.06.2026")):
            self.assertEqual(self.conv(m, "06/12/2026", "en")[0], want)

    def test_amount_in_words_check_still_works(self):
        from app.engine import exact_figures
        from app.languages import tr
        self.assertTrue(exact_figures.protect(tr, "616.000,00 TL (OnAltıBinTürkLirası)", "tr")[2])


if __name__ == "__main__":
    unittest.main()
