"""V36: the server skips editor edits that change nothing, so an old cached editor cannot block the PDF download."""
import pathlib, sys, unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))
from app.engine.edit_unchanged import shown, unchanged
from app.engine.model import Page, Paragraph


def stray_mark():
    """Block p8-28 of the Istanbul lease: an apostrophe read in the bottom margin, 0.98 pt wide, never edited."""
    p = Paragraph("p8-28", 8, (59.05, 818.7756, 60.0274, 828.427), (59.05, 818.7756, 144, 828.427), "'", [], 6.52,
                  color=1118481, family="serif", pitch=7.01, translate=False,
                  fit={"layout_deferred": True, "kept": True, "reason": "print header/footer"})
    return p, Page(8, 600.7, 845.3, "scanned", [p])


def as_sent(p, pm, **change):
    """The edit an editor sends for this block: its state as shown, plus any change."""
    rich = {**shown(p, pm), "deleted": False, **change}
    return {"id": p.id, "target": "", "rich": rich, "accept_warnings": True}


class Unchanged(unittest.TestCase):
    def test_untouched_block_is_skipped_whatever_the_apostrophe_encoding(self):
        p, pm = stray_mark()
        for text in ("&#x27;", "&#39;", "'"):
            self.assertTrue(unchanged(as_sent(p, pm, html=text), p, pm), text)

    def test_rounding_between_browser_and_server_is_ignored(self):
        p, pm = stray_mark()
        box = [v + 0.01 for v in shown(p, pm)["box"]]
        self.assertTrue(unchanged(as_sent(p, pm, box=box, spacing=7.01 / 6.52 + 0.001), p, pm))

    def test_real_changes_go_through(self):
        p, pm = stray_mark()
        box = shown(p, pm)["box"]
        for change in ({"html": "&#x27; x"}, {"box": [box[0], box[1], box[2] + 40, box[3]]}, {"size": 9},
                       {"bold": True}, {"italic": True}, {"color": 0xFF0000}, {"family": "sans"}, {"align": "center"},
                       {"spacing": 1.5}, {"indent": 3}, {"deleted": True}):
            self.assertFalse(unchanged(as_sent(p, pm, **change), p, pm), change)

    def test_resets_and_blocks_edited_before_go_through(self):
        p, pm = stray_mark()
        self.assertFalse(unchanged({**as_sent(p, pm), "reset": True}, p, pm))
        self.assertFalse(unchanged({"id": p.id, "target": "x"}, p, pm))                 # plain edit, no rich state
        p.rich = {"html": "&#x27;"}
        self.assertFalse(unchanged(as_sent(p, pm), p, pm))

    def test_translated_block_uses_its_translation_and_tags(self):
        p = Paragraph("p0-1", 0, (60, 100, 540, 130), (60, 100, 540, 160), "Kiracı'nın <b>depozitosu</b>", [], 10,
                      pitch=12, target="The Tenant's <b>deposit</b>")
        pm = Page(0, 600, 845, "digital", [p])
        self.assertEqual(shown(p, pm)["html"], "The Tenant&#x27;s <strong>deposit</strong>")
        self.assertTrue(unchanged(as_sent(p, pm, html="The Tenant&#39;s <strong>deposit</strong>"), p, pm))
        self.assertFalse(unchanged(as_sent(p, pm, html="The Tenant&#39;s deposit"), p, pm))


if __name__ == "__main__":
    unittest.main(verbosity=2)
