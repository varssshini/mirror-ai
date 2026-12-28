"""V58: zoom keeps the spot under the pointer (or the middle). The real app in headless Edge or Chrome, with real wheel, key and
touch input; own server, own made-up documents."""
import json, logging, os, pathlib, shutil, socket, subprocess, sys, tempfile, threading, time, unittest, urllib.request
from unittest import mock

import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import config, jobs, main  # noqa: E402

BROWSER = next((p for p in (os.environ.get("CHROME_PATH", ""), "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                            "C:/Program Files/Google/Chrome/Application/chrome.exe", "/usr/bin/chromium") if p and os.path.exists(p)), None)
try:
    from websockets.sync.client import connect
except ImportError:
    connect = None
PAGES = 6
logging.getLogger("asyncio").setLevel(logging.CRITICAL)   # the browser drops its connections when it changes page
READ = """(() => { const o = {}; for (const b of document.querySelectorAll('.sheet-scroll')) { if (!b.clientWidth) continue;
  const r = b.getBoundingClientRect(), q = b.querySelector('.sheet-frame').getBoundingClientRect();
  o[b.closest('.sheet-view').dataset.kind] = {left: r.left, top: r.top, w: b.clientWidth, h: b.clientHeight, pw: q.width, ph: q.height,
    x: r.left - q.left, y: r.top - q.top, maxX: b.scrollWidth - b.clientWidth, maxY: b.scrollHeight - b.clientHeight}; }
  return {panes: o, label: document.querySelector('#zoom-label').textContent, page: document.querySelector('#page-label').textContent,
    calls: performance.getEntriesByType('resource').filter(e => e.name.includes('/api/jobs/')).length, ratio: devicePixelRatio}; })()"""


def document():
    d = pymupdf.open()
    for n in range(PAGES):
        p = d.new_page(width=595, height=842)
        for k in range(12):
            p.insert_text((60, 80 + 60 * k), f"De huurder betaalt de huur. Pagina {n + 1}, regel {k + 1}", fontsize=11)
    return d.tobytes()


class Tab:
    def __init__(self, port):
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json") as r:
            url = next(t for t in json.load(r) if t["type"] == "page")["webSocketDebuggerUrl"]
        self.ws, self.n = connect(url, max_size=None), 0
        self.errors = []
        self("Runtime.enable")

    def __call__(self, method, **params):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            m = json.loads(self.ws.recv(timeout=30))
            if m.get("method") == "Runtime.exceptionThrown":
                self.errors.append(m["params"]["exceptionDetails"])
            if m.get("id") == self.n:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m["result"]

    def js(self, code):
        got = self("Runtime.evaluate", expression=code, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in got:
            raise RuntimeError(got["exceptionDetails"])
        return got["result"].get("value")

    def settle(self):
        self.js("new Promise(r => setTimeout(() => requestAnimationFrame(() => requestAnimationFrame(r)), 60))")

    def until(self, code):
        end = time.time() + 20
        while not self.js(code):
            if time.time() > end:
                raise AssertionError("timed out: " + code)
            time.sleep(0.05)


@unittest.skipUnless(BROWSER and connect, "needs Edge or Chrome and websockets")
class Zoom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import uvicorn
        cls.temp = pathlib.Path(tempfile.mkdtemp())
        (cls.temp / "jobs").mkdir()
        cls.patches = [mock.patch.object(config, "JOBS_DIR", cls.temp / "jobs"), mock.patch.object(config, "LOGS_DIR", cls.temp / "LOG")]
        for p in cls.patches:
            p.start()
        cls.store = jobs.JobStore()
        cls.patches.append(mock.patch.object(jobs, "store", cls.store)); cls.patches[-1].start()
        cls.jobs = {src: cls.store.create(document(), "t.pdf", source_lang=src, target_lang="en", provider="none", model="", outputs=["pdf"])
                    for src in ("de", "nl")}                                 # nl: the editor with its own text layer
        end = time.time() + 90
        while any(j.status not in ("done", "error") for j in cls.jobs.values()) and time.time() < end:
            time.sleep(0.1)
        assert all(j.status == "done" for j in cls.jobs.values()), [j.error for j in cls.jobs.values()]
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0)); cls.port = s.getsockname()[1]
        cls.server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=cls.port, log_level="error"))
        cls.thread = threading.Thread(target=cls.server.run, daemon=True); cls.thread.start()
        cls.browser = subprocess.Popen([BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", "--remote-debugging-port=0",
                                        f"--user-data-dir={cls.temp / 'profile'}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        note = cls.temp / "profile/DevToolsActivePort"
        while not (note.exists() and note.read_text().strip()):
            assert time.time() < end + 30, "the browser did not start"
            time.sleep(0.1)
        cls.tab = Tab(int(note.read_text().split()[0]))

    @classmethod
    def tearDownClass(cls):
        try:
            cls.tab("Browser.close")
        except Exception:  # noqa: BLE001 - it closes the connection too
            pass
        try:
            cls.browser.wait(10)
        except subprocess.TimeoutExpired:
            cls.browser.kill()
        cls.server.should_exit = True; cls.thread.join(10)
        for pool in (cls.store.pool, cls.store.edit_pool, cls.store.extra_pool):
            pool.shutdown(wait=True)
        for p in cls.patches:
            p.stop()
        shutil.rmtree(cls.temp, ignore_errors=True)

    # ---- helpers
    def open(self, src="de", page=5, width=1400, height=900):
        t = self.tab
        t("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)
        t("Page.navigate", url="about:blank")
        t("Page.navigate", url=f"http://127.0.0.1:{self.port}/#/job/{self.jobs[src].id}")
        t.until("!!document.querySelector('#proof') && !document.querySelector('#proof').hidden && !!document.querySelector('#zoom-label')")
        for _ in range(page - 1):
            t.js("document.querySelector('#next').click()")
        t.until("[...document.querySelectorAll('.sheet-frame img')].every(i => i.complete && i.naturalWidth && !i.classList.contains('loading'))")
        t.settle()
        self.assertEqual(self.read()["page"], f"Page {page} of {PAGES}")

    def read(self):
        self.tab.settle()
        return self.tab.js(READ)

    def click(self, name):
        self.tab.js(f"document.querySelector('#{name}').click()")

    def key(self, key, code):
        for kind in ("rawKeyDown", "keyUp"):
            self.tab("Input.dispatchKeyEvent", type=kind, key=key, windowsVirtualKeyCode=code, modifiers=2)

    def wheel(self, pane, fx, fy, delta):
        p = self.read()["panes"][pane]
        self.tab("Input.dispatchMouseEvent", type="mouseWheel", x=p["left"] + fx * p["w"], y=p["top"] + fy * p["h"], deltaX=0, deltaY=delta, modifiers=2)

    def scroll(self, x, y):
        self.tab.js(f"(() => {{ const b = [...document.querySelectorAll('.sheet-scroll')].find(b => b.clientWidth); b.scrollLeft = (b.scrollWidth - b.clientWidth) * {x}; "
                    f"b.scrollTop = (b.scrollHeight - b.clientHeight) * {y}; }})()")

    @staticmethod
    def spot(p, fx, fy):
        return (p["x"] + fx * p["w"]) / p["pw"], (p["y"] + fy * p["h"]) / p["ph"]

    def same(self, before, after, fx=.5, fy=.5, panes=None, px=1.6, why=""):
        """The spot is where it was, unless the edge of the page stands in the way."""
        for pane in panes or before["panes"]:
            a, b = before["panes"][pane], after["panes"][pane]
            for axis, size, page, at, most, f in ((0, "w", "pw", "x", "maxX", fx), (1, "h", "ph", "y", "maxY", fy)):
                want = self.spot(a, fx, fy)[axis] * b[page] - f * b[size]
                want = min(max(want, 0), b[most])
                self.assertLessEqual(abs(b[at] - want), px, f"{why} {pane} axis {axis}: {b[at]} instead of {want}")
        self.assertEqual(before["page"], after["page"])

    def together(self, state):
        a, b = state["panes"]["original"], state["panes"]["translated"]
        self.assertLessEqual(abs(a["y"] - b["y"]), 1.5)
        self.assertLessEqual(abs(a["x"] - b["x"]), 1.5)

    # ---- tests
    def test_buttons_and_keys(self):
        for page, width in ((5, 1400), (PAGES, 1400), (5, 700)):
            for zoom_in, zoom_out in ((lambda: self.click("zoom-in"), lambda: self.click("zoom-out")),
                                      (lambda: self.key("+", 187), lambda: self.key("-", 189))):
                self.open(page=page, width=width)
                self.click("zoom-in"); self.click("zoom-in"); self.read()
                self.scroll(.6, .7)
                calls = self.read()["calls"]
                for go in (zoom_in, zoom_in, zoom_in, zoom_out, zoom_out, zoom_in):
                    before = self.read(); go(); after = self.read()
                    self.assertNotEqual(before["label"], after["label"])
                    self.same(before, after, why=f"page {page}, {width} px")
                    self.together(after)
                self.assertEqual(after["calls"], calls)                      # nothing is asked of the server
                self.assertEqual(after["ratio"], 1)                          # the browser window itself is not zoomed

    def test_wheel(self):
        for page, width in ((5, 1400), (PAGES, 700)):
            self.open(page=page, width=width)
            for pane in ("original", "translated"):
                self.tab.js(f"document.querySelector('[data-kind={pane}] .sheet-scroll').scrollIntoView({{block: 'center'}})")
                self.click("zoom-fit"); self.click("zoom-in"); self.click("zoom-in"); self.read()
                self.scroll(.5, .8)
                start = self.read()
                for fx, fy, delta in ((.8, .75, -100), (.8, .75, -100), (.2, .6, -100), (.2, .6, 100), (.6, .3, 100)):
                    before = self.read(); self.wheel(pane, fx, fy, delta); after = self.read()
                    self.assertNotEqual(before["label"], after["label"])
                    self.same(before, after, fx, fy, why=f"wheel {pane}")
                    self.together(after)
                self.assertEqual(start["calls"], after["calls"])

    def test_many_steps_do_not_drift(self):
        self.open()
        for _ in range(3):
            self.click("zoom-in")
        self.scroll(.5, .6)
        before = self.read()
        for name in ["zoom-in"] * 3 + ["zoom-out"] * 3 + ["zoom-in", "zoom-out"] * 6:
            self.click(name)
        self.same(before, self.read(), px=6)

    def test_buttons_stay_reachable_in_a_narrow_window(self):
        self.open(width=700)
        inside = "(() => { const v = document.querySelector('.viewer').getBoundingClientRect().right; return [...document.querySelectorAll('.viewer-tools button')].every(b => b.getBoundingClientRect().right <= v + 1); })()"
        self.assertTrue(self.tab.js(inside))

    def test_limits_label_and_fit(self):
        self.open()
        for _ in range(12):
            self.click("zoom-in")
        self.assertEqual(self.read()["label"], "400%")
        for _ in range(20):
            self.click("zoom-out")
        low = self.read()
        self.assertLessEqual(int(low["label"][:-1]), 50)
        self.click("zoom-fit")
        s = self.read(); p = s["panes"]["original"]
        self.assertEqual(s["label"], "100%"); self.assertAlmostEqual(p["pw"], p["w"], delta=1.5)
        for width, height in ((1400, 900), (1400, 600), (700, 500)):
            self.open(width=width, height=height)
            self.click("zoom-page")
            for p in self.read()["panes"].values():
                self.assertLessEqual(p["ph"], p["h"] + .5); self.assertLessEqual(p["pw"], p["w"] + .5)
                self.assertTrue(p["ph"] > p["h"] - 4 or p["pw"] > p["w"] - 2, p)
        self.click("full")                                                   # still the whole page
        for p in self.read()["panes"].values():
            self.assertLessEqual(p["ph"], p["h"] + .5)
        self.click("zoom-in"); before = self.read()
        self.key("0", 48); self.assertEqual(self.read()["label"], "100%")

    def test_size_of_the_panes_changes(self):
        self.open()
        for _ in range(3):
            self.click("zoom-in")
        self.scroll(.5, .6)
        first = self.read()
        for name, do in (("full", lambda: self.click("full")), ("text panel", lambda: self.click("hide-text")),
                         ("window", lambda: self.tab("Emulation.setDeviceMetricsOverride", width=1000, height=700, deviceScaleFactor=1, mobile=False)),
                         ("one page", lambda: self.tab.js("document.querySelector('[data-view=translated]').click()")),
                         ("both", lambda: self.tab.js("document.querySelector('[data-view=both]').click()")),
                         ("leave", lambda: self.click("full"))):
            before = self.read(); do(); after = self.read()
            self.same(before, after, panes=set(before["panes"]) & set(after["panes"]), px=2, why=name)
        self.together(after)
        self.same(first, after, px=8, why="all together")

    def test_single_view(self):
        self.open()
        self.tab.js("document.querySelector('[data-view=translated]').click()")
        self.click("zoom-in"); self.scroll(.5, .7)
        before = self.read(); self.assertEqual(list(before["panes"]), ["translated"])
        self.click("zoom-in"); self.same(before, self.read())
        before = self.read(); self.wheel("translated", .7, .7, -100); self.same(before, self.read(), .7, .7)

    def test_two_fingers(self):
        self.open()
        self.click("zoom-in"); self.click("zoom-in"); self.read(); self.scroll(.5, .5)
        before = self.read(); p = before["panes"]["original"]
        x, y = p["left"] + .5 * p["w"], p["top"] + .4 * p["h"]
        touch = lambda kind, d: self.tab("Input.dispatchTouchEvent", type=kind, touchPoints=[{"x": x - d, "y": y, "id": 0}, {"x": x + d, "y": y, "id": 1}] if d else [])
        touch("touchStart", 40)
        for d in (50, 60, 70, 80):
            touch("touchMove", d)
        touch("touchEnd", 0)
        after = self.read()
        self.assertGreater(after["panes"]["original"]["pw"], 1.6 * p["pw"])
        self.same(before, after, .5, .4, px=2.5)

    def test_editor_with_its_own_text_layer(self):
        self.open("nl")
        self.click("zoom-in"); self.click("zoom-in"); self.read(); self.scroll(.4, .6)
        before = self.read(); self.click("zoom-in"); after = self.read()
        self.same(before, after); self.together(after)
        off = """(() => { const f = document.querySelector('[data-kind=translated] .sheet-frame'), l = f.querySelector('.boxes');
          const a = f.getBoundingClientRect(), b = l.getBoundingClientRect(); return [l.children.length, Math.abs(a.width - b.width), Math.abs(a.height - b.height), Math.abs(a.top - b.top)]; })()"""
        count, *gaps = self.tab.js(off)
        self.assertGreater(count, 0); self.assertLess(max(gaps), 2)          # the text layer lies on the page

    def test_typing_and_dialogs_keep_their_keys(self):
        self.open()
        self.tab.js("document.querySelector('#seg-list textarea').focus()")
        self.key("+", 187); self.assertEqual(self.read()["label"], "100%")
        self.assertEqual(self.tab.errors, [])


if __name__ == "__main__":
    unittest.main()
