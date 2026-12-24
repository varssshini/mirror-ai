"""V53: the same result in less time. Scanned pages are cleaned side by side, once per file, and in the right order."""
import json, pathlib, sys, tempfile, threading, time, unittest
from unittest import mock

import numpy as np
import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.engine import clean, pipeline, translate  # noqa: E402
from app.engine.model import DocModel, Page, Paragraph  # noqa: E402


def scan(path, pages):
    """Every page: a grey tone of its own, a black word at the top, and the word as hidden text."""
    d = pymupdf.open()
    for n in range(pages):
        t = pymupdf.open(); q = t.new_page(width=300, height=400)
        q.draw_rect(q.rect, color=None, fill=[1 - 0.03 * n] * 3); q.insert_text((40, 60), f"Hyra {n}", fontsize=14)
        p = d.new_page(width=300, height=400)
        p.insert_image(p.rect, stream=q.get_pixmap(dpi=100).tobytes("png")); p.insert_text((40, 60), f"Hyra {n}", fontsize=14, render_mode=3)
    d.save(path)


def model(pages):
    def para(n):
        box = (38, 45, 100, 64)
        return Paragraph(id=f"p{n}-0", page=n, bbox=box, avail=box, source=f"Hyra {n}", target=f"Rent {n}",
                         lines=[{"bbox": list(box), "baseline": 60}], size=14, family="sans", pitch=17, align="left")
    return DocModel([Page(n, 300, 400, "scanned", [para(n)]) for n in range(pages)], "sv", "en")


class Cleaning(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(self.tmp.cleanup)
        self.dir = pathlib.Path(self.tmp.name); scan(self.dir / "in.pdf", 7)

    def pixels(self, name):
        with pymupdf.open(self.dir / name) as d:
            return [p.get_pixmap(dpi=72).samples for p in d]

    def test_same_pages_in_the_same_order_whatever_the_number_of_workers(self):
        real = clean._clean_scan

        def uneven(img, *a):                             # the first page is the slowest
            time.sleep(0.2 if img[-1, -1, 0] > 250 else 0)
            return real(img, *a)
        for workers, name in ((1, "one.pdf"), (3, "three.pdf")):
            with mock.patch.object(clean, "WORKERS", workers), mock.patch.object(clean, "_clean_scan", uneven):
                clean.make_clean(str(self.dir / "in.pdf"), model(7), str(self.dir / name))
        self.assertEqual(self.pixels("one.pdf"), self.pixels("three.pdf"))
        tones = [np.frombuffer(s, np.uint8)[-1] for s in self.pixels("three.pdf")]
        self.assertEqual(tones, sorted(tones, reverse=True))
        self.assertEqual(len(set(tones)), 7)

    def test_pages_are_drawn_on_one_thread_and_few_are_held(self):
        drawn, busy, most = [], [0], [0]
        lock, real_image, real_clean = threading.Lock(), clean.page_image, clean._clean_scan

        def image(*a):
            drawn.append(threading.get_ident())
            with lock:
                busy[0] += 1; most[0] = max(most[0], busy[0])
            return real_image(*a)

        def work(*a):
            try:
                return real_clean(*a)
            finally:
                with lock:
                    busy[0] -= 1
        with mock.patch.object(clean, "page_image", image), mock.patch.object(clean, "_clean_scan", work):
            clean.make_clean(str(self.dir / "in.pdf"), model(7), str(self.dir / "out.pdf"))
        self.assertEqual(set(drawn), {threading.get_ident()}); self.assertEqual(len(drawn), 7)
        self.assertLessEqual(most[0], clean.WORKERS)

    def test_a_failed_page_stops_the_job(self):
        with mock.patch.object(clean, "_clean_scan", side_effect=ValueError("broken page")):
            with self.assertRaisesRegex(ValueError, "broken page"):
                clean.make_clean(str(self.dir / "in.pdf"), model(7), str(self.dir / "out.pdf"))

    def test_a_scan_is_cleaned_twice_not_three_times(self):
        job = self.dir / "job"; job.mkdir(); (self.dir / "in.pdf").replace(job / "input.pdf")
        with mock.patch.object(translate, "make_provider", lambda s: translate.EchoProvider(s)), \
                mock.patch.object(pipeline, "make_clean", wraps=pipeline.make_clean) as cleaned:
            pipeline.run(job, translate.Settings(provider="anthropic", model="x", source_lang="sv", target_lang="en", glossary={}),
                         ["pdf"], True, "t", lambda *a: None)
        self.assertEqual([pathlib.Path(c.args[2]).name for c in cleaned.call_args_list], ["clean.pdf", "editor.pdf"])


class JobList(unittest.TestCase):
    def test_the_list_leaves_out_warnings_and_one_job_keeps_them(self):
        from app import main
        from app.jobs import Job
        job = Job(id="abc", filename="x.pdf", created=1.0, source_lang="fr", target_lang="en", provider="none", model="m",
                  outputs=["pdf"], warnings=[{"type": "ocr", "message": "look"}], budget={"waiting": True})
        store = mock.Mock(); store.list.return_value = [job]; store.get.return_value = job
        with mock.patch.object(main, "get_store", lambda: store):
            row = json.loads(json.dumps(main.list_jobs()))[0]
            self.assertNotIn("warnings", row)
            self.assertEqual({k: row[k] for k in ("id", "status", "budget")}, {"id": "abc", "status": "queued", "budget": {"waiting": True}})
            self.assertEqual(main.get_job("abc")["warnings"], job.warnings)


if __name__ == "__main__":
    unittest.main()
