"""LOCK: French (fr -> en and en -> fr) is FROZEN. Its results must stay exactly as recorded in tests/golden/fr_*.json
and tests/golden/en_fr_digital.json (made with tools/golden_fixtures.py on the V15 code, 2026-12-18), and
backend/app/languages/fr.py must stay byte-identical (line endings ignored).

French shares code with Swedish (pipeline.py branches on {"sv", "fr"}, features.ADVANCED). Work on Swedish must not
change anything for French; if this test fails after a Swedish change, the change leaked into French - gate it on sv.
To deliberately unfreeze French, say so, then re-record with the FR_CASES loop in tools/golden_fixtures.py.
V28: re-recorded on purpose. The user asked for blocks to grow to fit their text in every language, so the type is no
longer reduced to 85 % where the box can simply be widened (engine/tr_layout.py). Prompts and fr.py are unchanged."""
import hashlib, json, pathlib, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend")); sys.path.insert(0, str(ROOT / "tools"))
import golden_fixtures as gf  # noqa: E402

FR_PY_SHA256 = "37a4fc0ba1536703051f94f682e086d343c5b6e4cc89b48869c994406aa800c6"


class LockFrench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pdfs = gf.make_all(tempfile.mkdtemp())

    def check(self, name, src, tgt):
        job, res = gf.run_job(self.pdfs[name], src, tgt)
        got = json.loads(json.dumps(gf.snapshot(job, res), ensure_ascii=False))
        want = json.loads((ROOT / "tests" / "golden" / f"{name}.json").read_text(encoding="utf-8"))
        self.assertEqual(got["paragraphs"], want["paragraphs"], name + ": blocks changed")
        self.assertEqual(got["warnings"], want["warnings"], name)
        self.assertEqual(got["stats"], want["stats"], name)
        self.assertEqual(got["files"], want["files"], name)
        self.assertEqual(got["render_md5"], want["render_md5"], name + ": rendered page changed")

    def test_fr_digital(self): self.check("fr_digital", "fr", "en")
    def test_fr_scan(self): self.check("fr_scan", "fr", "en")
    def test_en_to_fr(self): self.check("en_fr_digital", "en", "fr")

    def test_french_rules_file_is_unchanged(self):
        data = (ROOT / "backend" / "app" / "languages" / "fr.py").read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(hashlib.sha256(data).hexdigest(), FR_PY_SHA256, "languages/fr.py changed - French is frozen")

    def test_french_stays_advanced(self):
        from app.languages import features
        self.assertTrue(features.advanced("fr", "en")); self.assertTrue(features.advanced("en", "fr"))


if __name__ == "__main__":
    unittest.main()
