"""V61: the app runs without a window; start.bat ends once it answers, stop.bat ends the app. Uses a copy, never the user's app."""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import bootstrap  # noqa: E402

CHILD = ("import ctypes,subprocess,sys;k=ctypes.windll.kernel32;k.GetConsoleWindow.restype=ctypes.c_void_p;"
         "w=k.GetConsoleWindow();print(bool(w and ctypes.windll.user32.IsWindowVisible(ctypes.c_void_p(w))),flush=True)")


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class NoWindow(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())
        for name in ("backend", "frontend", "tools", "tessdata"):
            shutil.copytree(ROOT / name, self.dir / name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "requirements.txt", self.dir)
        self.addCleanup(shutil.rmtree, self.dir, True)

    def call(self, *args):
        env = {**os.environ, "MIRROR_NO_BROWSER": "1", "MIRROR_HOST": "127.0.0.1"}
        return subprocess.run([sys.executable, str(self.dir / "tools/bootstrap.py"), *args], capture_output=True, text=True,
                              timeout=150, env=env, cwd=self.dir, stdin=subprocess.DEVNULL)

    def test_start_again_and_stop(self):
        self.assertIn("not running", self.call("--stop").stdout)
        try:
            first = self.call()                                          # returns although the app goes on
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            port = json.loads((self.dir / "storage/server.json").read_text())["port"]
            self.assertTrue(bootstrap.alive(port))
            self.assertIn("already running", self.call().stdout)         # no second app
        finally:
            stopped = self.call("--stop")
        self.assertIn("has stopped", stopped.stdout)
        self.assertFalse(bootstrap.alive(port))

    def test_a_failed_start_is_explained(self):
        (self.dir / "backend/app/main.py").write_text("raise RuntimeError('broken on purpose')")
        got = self.call()
        self.assertEqual(got.returncode, 1)
        self.assertIn("broken on purpose", got.stdout)
        self.assertIn("could not start", got.stdout)

    def test_programs_started_by_the_app_open_no_window(self):
        code = f"import subprocess,sys;subprocess.run([sys.executable,'-c',{CHILD!r}])"
        got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(got.stdout.strip(), "False", got.stderr)


if __name__ == "__main__":
    unittest.main()
