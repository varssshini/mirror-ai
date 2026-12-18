"""LOCK: Dutch and Italian results must stay exactly as recorded (tests/golden/*.json, made with tools/golden_fixtures.py
on the V11-equivalent code before the feature table existed). Any drift in text, positions, fit, warnings or rendered
pixels fails here."""
import hashlib, json, pathlib, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend")); sys.path.insert(0, str(ROOT / "tools"))
import golden_fixtures as gf  # noqa: E402


class Lock(unittest.TestCase):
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

    def test_nl_digital(self): self.check("nl_digital", "nl", "en")
    def test_nl_scan_with_pen_signature(self): self.check("nl_scan", "nl", "en")
    def test_en_to_nl(self): self.check("en_digital", "en", "nl")
    def test_it_digital(self): self.check("it_digital", "it", "en")
    def test_it_scan(self): self.check("it_scan", "it", "en")

    def test_italian_is_not_advanced(self):
        from app.languages import features
        self.assertFalse(features.advanced("it", "en")); self.assertFalse(features.advanced("en", "it"))
        self.assertTrue(features.advanced("nl", "en")); self.assertTrue(features.advanced("en", "nl"))
