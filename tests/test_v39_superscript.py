"""V39: superscript / subscript is mandatory in every language, and the editor can add one that was missed."""
import pathlib, sys, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.engine import exact_figures
from app.engine.docx_export import _rich_markup
from app.engine.protect import protect, restore
from app.engine.rich_editor import sanitize
from app.engine.rule_check import findings as F
from app.languages import nl, pl, sv, tr
from app.languages.common_rules import MANDATORY_RULES


class Rule(unittest.TestCase):
    def test_in_the_rules_of_every_language(self):
        self.assertIn("SUPERSCRIPT AND SUBSCRIPT (mandatory)", MANDATORY_RULES)

    def test_lost_superscript_is_flagged_for_any_pair(self):
        for tgt in ("it", "nl", "de", "es"):
            self.assertTrue(F("See the fee<sup>⟦1⟧</sup> below.", "Vedi la tariffa ⟦1⟧ sotto.", "en", tgt), tgt)
        self.assertTrue(F("m<sup>2</sup>", "m2", "en", "de"))      # same words, only the raising lost
        self.assertTrue(F("Brand<sup>®</sup> goods", "Marke Waren", "en", "de"))
        self.assertEqual(F("Fee<sup>⟦1⟧</sup> due.", "Gebühr<sup>⟦1⟧</sup> fällig.", "en", "de"), [])

    def test_ordinal_endings_follow_the_target_language(self):
        src = "Le ⟦1⟧<sup>er</sup> jour du bail."
        self.assertEqual(F(src, "The ⟦1⟧<sup>st</sup> day of the lease.", "fr", "en"), [])
        self.assertEqual(F(src, "Der ⟦1⟧. Tag des Mietvertrags.", "fr", "de"), [])       # no ending in German
        self.assertTrue(F(src, "The ⟦1⟧st day of the lease.", "fr", "en"))              # flattened


class Ordinals(unittest.TestCase):
    """1<sup>st</sup> goes through the number rules exactly like 1st, so the AI can choose the right ending."""
    TEXT = "Rent is due on the 1<sup>st</sup> day."

    def test_protected_like_a_plain_ordinal(self):
        self.assertEqual(protect(self.TEXT), (self.TEXT, []))
        for module in (pl, sv, tr):
            p, values, _ = exact_figures.protect(module, self.TEXT, "en", {})
            self.assertEqual((p, values), (self.TEXT, []), module.__name__)
        p, values, _ = exact_figures.protect(nl, self.TEXT, "en", {})
        self.assertEqual(restore(p, values), self.TEXT)                 # Dutch hides ordinals: restored raised


class Editor(unittest.TestCase):
    def test_server_keeps_superscript(self):
        self.assertEqual(sanitize("m<sup>2</sup> H<sub>2</sub>O"), "m<sup>2</sup> H<sub>2</sub>O")

    def test_word_export_of_an_edited_block(self):
        self.assertEqual(_rich_markup("the <sup>whole</sup> <strong>m<sup>2</sup></strong>"),
                         "the <sup>whole</sup> <b>m<sup>2</sup></b>")

    def test_both_editors_have_the_button(self):
        self.assertIn('id="rich-sup"', (ROOT / "frontend/dutch-editor.js").read_text(encoding="utf-8"))
        self.assertIn('class="seg-sup"', (ROOT / "frontend/app.js").read_text(encoding="utf-8"))

    def test_both_editors_have_the_subscript_button(self):                  # V40
        self.assertIn('id="rich-sub"', (ROOT / "frontend/dutch-editor.js").read_text(encoding="utf-8"))
        self.assertIn('class="seg-sub"', (ROOT / "frontend/app.js").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
