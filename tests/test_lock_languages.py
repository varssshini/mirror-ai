"""LOCK (V47, Russian V51, Arabic V60): French, Italian, Polish, Dutch, Swedish, Turkish, Russian and Arabic must stay exactly as they are while
other languages are worked on. If this fails, a change leaked into a locked language: limit it to the new language, do not re-record.
See tools/language_lock.py."""
import json, os, pathlib, sys, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import language_lock as lock  # noqa: E402


@unittest.skipUnless(os.path.exists(lock.ARIAL), "recorded with the Windows fonts")
class LockedLanguages(unittest.TestCase):
    maxDiff = 2000
    want = json.loads(lock.GOLD.read_text(encoding="utf-8"))

    def test_files_of_the_locked_languages(self):
        self.assertEqual(lock.files(), self.want["files"])


def _add(name):
    pair, kind = name.split()

    def test(self):
        if not lock.ready(name):
            self.skipTest("needs the private ocr_ar folder")
        got = json.loads(json.dumps(lock.run(pair, kind == "scan")))
        for key, value in self.want["runs"][name].items():
            self.assertEqual(got[key], value, f"{name}: {key} changed - this language is locked")
    setattr(LockedLanguages, "test_" + name.replace(">", "_to_").replace(" ", "_"), test)


for _pair in lock.PAIRS:
    for _kind in ("digital", "scan"):
        _add(f"{_pair} {_kind}")

if __name__ == "__main__":
    unittest.main()
