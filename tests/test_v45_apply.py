"""V45: "Apply changes" finishes the PDF first, Word and side-by-side after it, and never hands out a file without the edits."""
import pathlib, sys, tempfile, threading, time, unittest, zipfile
from unittest import mock

ROOT = pathlib.Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import pymupdf
from fastapi import HTTPException
from app import config, jobs, main
from app.engine import editor_draft, pipeline, typeset


def pdf_bytes():
    d = pymupdf.open()
    page = d.new_page(width=595, height=842)
    for i, t in enumerate(["LEASE AGREEMENT", "The tenant pays the rent every month.", "The landlord keeps the roof in repair."]):
        page.insert_text((60, 100 + 50 * i), t, fontsize=12, fontname="helv")
    return d.tobytes()


def wait(test, seconds=40):
    end = time.time() + seconds
    while not test():
        if time.time() > end:
            raise AssertionError("timed out")
        time.sleep(0.03)


class Apply(unittest.TestCase):
    pair = ("it", "en")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        folder = pathlib.Path(self.temp.name)
        for name, value in (("JOBS_DIR", folder / "jobs"), ("LOGS_DIR", folder / "LOG")):
            (folder / "jobs").mkdir(exist_ok=True)
            p = mock.patch.object(config, name, value); p.start(); self.addCleanup(p.stop)
        self.store = jobs.JobStore()
        p = mock.patch.object(jobs, "store", self.store); p.start(); self.addCleanup(p.stop)
        self.job = self.store.create(pdf_bytes(), "t.pdf", source_lang=self.pair[0], target_lang=self.pair[1], provider="none",
                                     model="", outputs=["pdf", "docx", "review"])
        wait(lambda: self.job.status in ("done", "error"))
        self.assertEqual(self.job.status, "done", self.job.error)

    def tearDown(self):
        for pool in (self.store.pool, self.store.edit_pool, self.store.extra_pool):
            pool.shutdown(wait=True)

    def edit(self, text, which=1):
        p = list(pipeline.load_model(self.job.dir / "model.json").paragraphs())[which]
        self.store.rerender(self.job, [{"id": p.id, "target": text}])

    def finished(self):
        wait(lambda: self.job.status == "done" and not self.job.building)

    def pdf_text(self, name="translated.pdf"):
        with pymupdf.open(self.job.dir / "out" / name) as d:
            return " ".join(p.get_text() for p in d)

    def word_text(self):
        return zipfile.ZipFile(self.job.dir / "out/translated.docx").read("word/document.xml").decode()

    def test_pdf_is_ready_before_word_and_all_files_get_the_edit(self):
        go, real = threading.Event(), pipeline.render_extra
        self.addCleanup(go.set)
        with mock.patch.object(pipeline, "render_extra", lambda *a: (go.wait(30), real(*a))[1]):
            self.edit("Quarterly payment")
            wait(lambda: self.job.status == "done")
            self.assertIn("Quarterly payment", self.pdf_text())
            self.assertEqual(self.job.building, ["docx", "review"])
            self.assertTrue(main.download(self.job.id, "pdf"))
            with self.assertRaises(HTTPException) as e:
                main.download(self.job.id, "docx")                # the old Word file is not given out
            self.assertEqual(e.exception.status_code, 409)
            go.set()
            self.finished()
        self.assertIn("Quarterly", self.word_text())
        self.assertIn("Quarterly payment", self.pdf_text("review.pdf"))

    def test_second_apply_replaces_the_unfinished_word_file_of_the_first(self):
        go, real = threading.Event(), pipeline.render_extra
        self.addCleanup(go.set)
        with mock.patch.object(pipeline, "render_extra", lambda *a: (go.wait(30), real(*a))[1]):
            self.edit("Firstword"); wait(lambda: self.job.status == "done")
            self.edit("Secondword"); wait(lambda: self.job.status == "done")
            go.set()
            self.finished()
        self.assertIn("Secondword", self.word_text())
        self.assertNotIn("Firstword", self.word_text())

    def test_failed_apply_keeps_the_last_pdf(self):
        self.edit("Goodword"); self.finished()
        with mock.patch.object(pipeline, "render_outputs", side_effect=RuntimeError("no space")):
            self.edit("Lostword"); wait(lambda: self.job.status != "running")
        self.assertEqual((self.job.status, self.job.error), ("done", "no space"))
        self.assertIn("Goodword", self.pdf_text())
        self.edit("Nextword"); self.finished()
        self.assertEqual(self.job.error, "")
        self.assertIn("Nextword", self.pdf_text())

    def test_failed_word_file_is_withdrawn_with_a_warning(self):
        real = pipeline.render_extra
        def broken(kind, *a):
            if kind == "docx":
                raise RuntimeError("x")
            return real(kind, *a)
        with mock.patch.object(pipeline, "render_extra", broken):
            self.edit("Changed"); self.finished()
        self.assertNotIn("docx", self.job.files)
        self.assertTrue(any(w["type"] == "export" for w in self.job.warnings))
        self.edit("Changed again"); self.finished()
        self.assertIn("docx", self.job.files)
        self.assertFalse(any(w["type"] == "export" for w in self.job.warnings))

    def test_reused_page_pictures_give_the_same_word_file(self):
        self.edit("Alpha"); self.finished()
        read = lambda: {n: (z := zipfile.ZipFile(self.job.dir / "out/translated.docx")).read(n) for n in
                        zipfile.ZipFile(self.job.dir / "out/translated.docx").namelist() if "docProps" not in n}
        first = read()
        self.assertTrue(list((self.job.dir / "bg").glob("*.jpg")))
        self.edit("Beta"); self.finished(); self.edit("Alpha"); self.finished()
        self.assertEqual(read(), first)

    def test_restart_finishes_the_word_file(self):
        self.edit("Afterword"); self.finished()
        (self.job.dir / "out/translated.docx").write_bytes(b"old")
        self.job.building = ["docx"]; self.store.save(self.job)
        again = jobs.JobStore(); job = again.jobs[self.job.id]
        wait(lambda: not job.building)
        for pool in (again.pool, again.edit_pool, again.extra_pool):
            pool.shutdown(wait=True)
        self.assertIn("Afterword", self.word_text())


class ApplyRichEditor(Apply):
    """The same for the languages with the full editor, where a saved draft is kept as well."""
    pair = ("tr", "en")

    def test_a_draft_saved_during_apply_stays_pending(self):
        model = pipeline.load_model(self.job.dir / "model.json")
        rich = lambda p: {"html": p.target or p.source, "box": list(p.bbox), "size": p.size, "spacing": 1.15, "indent": 0,
                          "family": p.family, "align": p.align, "deleted": False, "color": 0, "bold": False, "italic": False}
        data = {"current": [[p.id, rich(p)] for p in model.paragraphs()], "undo": [], "redo": [], "pending_export": True}
        editor_draft.write(self.job.dir, model, data)
        stamp = editor_draft.saved_at(self.job.dir, model)
        editor_draft.mark_exported(self.job.dir, model, stamp - 1)          # a newer draft was saved meanwhile
        self.assertTrue(editor_draft.read(self.job.dir, model)["pending_export"])
        editor_draft.mark_exported(self.job.dir, model, stamp)
        self.assertFalse(editor_draft.read(self.job.dir, model)["pending_export"])


class Measuring(unittest.TestCase):
    def test_remembered_widths_equal_measured_widths(self):
        for family in ("serif", "sans", "calibri"):
            for word in ("Kiracı", "m²", "11.776,00", "bailleur"):
                for size in (7.3, 11, 12):
                    pieces = typeset._pieces(word, family, False, False)
                    direct = sum(typeset._font(p.font).text_length(p.text, fontsize=size) for p in pieces)
                    self.assertAlmostEqual(typeset._w(pieces, size), direct, places=9)


class Page(unittest.TestCase):
    def test_warnings_stand_below_the_preview(self):
        html = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('id="notices"'), 1)
        self.assertGreater(html.index('id="notices"'), html.index('id="seg-list"'))


if __name__ == "__main__":
    unittest.main()
