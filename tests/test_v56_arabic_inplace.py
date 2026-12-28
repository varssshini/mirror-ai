"""V56: digital Arabic -> English in place. tests/golden/ar_form.pdf is a made-up form (Edge): tables, bars, logo, coloured text."""
import json, pathlib, re, shutil, sys, tempfile, time, unittest, zipfile
from unittest import mock

import numpy as np
import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.engine import ar_inplace as A, calibri_pdf, pipeline, translate  # noqa: E402
from app.languages import ar  # noqa: E402

FORM = (ROOT / "tests/golden/ar_form.pdf").read_bytes()
ARABIC = re.compile("[\u0600-\u06ff\ufb50-\ufefc]")


def english(text, times=1.0):
    """A stand-in translation: the same figures and Latin words, other words for the Arabic, `times` as long."""
    out = re.sub("[\u0600-\u06ff]+", lambda m: "word" if len(m[0]) < 5 else "tenants", text)
    extra = int(len(text) * (times - 1) / 5)
    return out + " more" * extra


def translate_file(data, answer=english):
    """-> (folder, result, model, source, translated)"""
    class Ai(translate.EchoProvider):
        def call(self, prompt, payload):
            return json.dumps({"translations": [{"id": s["id"], "text": answer(s["text"])} for s in payload["segments"]]}), {}
    folder = pathlib.Path(tempfile.mkdtemp())
    (folder / "input.pdf").write_bytes(data)
    st = translate.Settings(provider="gemini", model="x", source_lang="ar", target_lang="en")
    with mock.patch.object(translate, "make_provider", lambda s: Ai(s)):
        res = pipeline.run(folder, st, ["pdf", "docx", "review"], True, "t", lambda *a: None)
    return folder, res, pipeline.load_model(folder / "model.json")


def verified(folder, model):
    return A.verify(folder, folder, model)


def damaged(data):
    """Wrong letter tables (blanks before letters, joined forms) and text marks, as some programs write them."""
    d = pymupdf.open("pdf", data)
    for f in {f[0] for f in d[0].get_fonts(full=True)}:
        stream = int(d.xref_get_key(f, "ToUnicode")[1].split()[0])
        table = calibri_pdf._mapping(d.xref_stream(stream).decode("latin-1"))
        table = {c: "\u00a0" + v if v == "\u0645" else "\ufedf" if v == "\u0644" else v for c, v in table.items()}
        d.update_stream(stream, calibri_pdf._cmap(table))
    x = d[0].get_contents()[0]
    d.update_stream(x, b"/Span <</ActualText (wrong \\) (text))>> BDC\n/ReversedChars BMC\n" + d.xref_stream(x) + b"\nEMC EMC\n")
    return d.tobytes()


class Form(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder, cls.res, cls.model = translate_file(FORM)
        cls.by = {p.source.strip(" :"): p for p in cls.model.paragraphs()}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    def test_every_check_passes(self):
        found = verified(self.folder, self.model)
        self.assertTrue(found["passed"], found)
        self.assertEqual(found["readers differ"], [])

    def test_pixels_independent_of_the_module(self):
        """Not the module's own check: the logo, the bars, the figures and the English labels are the same pictures."""
        a, b = pymupdf.open(self.folder / "input.pdf")[0], pymupdf.open(self.folder / "out/translated.pdf")[0]
        for box in [(38, 38, 95, 72), (45, 95, 150, 113), (45, 115, 130, 163), (275, 115, 460, 163), (40, 222, 555, 252)]:
            x, y = (np.frombuffer(p.get_pixmap(dpi=150, clip=box, alpha=False).samples, np.uint8).astype(int) for p in (a, b))
            self.assertLessEqual(np.abs(x - y).max(), 8, box)

    def test_text_is_real_and_not_arabic(self):
        page = pymupdf.open(self.folder / "out/translated.pdf")[0]
        text = page.get_text()
        self.assertIsNone(ARABIC.search(text))
        self.assertEqual(pipeline.classify_page(page), "digital")
        for kept in ("20882090004 / 1-0", "info@example.com", "1447-07-02", "7295580.00", "Sealing Location"):
            self.assertIn(kept, text)

    def test_reading(self):
        self.assertIn("الرقم المسلسل", self.by)                              # one header cell of two lines
        self.assertIn("ضريبة القيمة المضافة", self.by)
        self.assertEqual(self.by["21"].target, "21")                         # ٢١
        clauses = [p.source.split()[0] for p in self.model.paragraphs() if re.match(r"\d-\d", p.source)]
        self.assertEqual(clauses, ["5-1", "5-2", "5-3"])
        self.assertTrue(any("7,295,580.00" in p.source and "18%" in p.source for p in self.model.paragraphs()))
        self.assertEqual([p.source for p in self.model.paragraphs() if p.source[:2] in ("1.", "2.", "3.")],
                         ["1. النظافة.", "2. الأمن والحراسة.", "3. الصيانة."])

    def test_places_and_colours(self):
        red = next(p for p in self.model.paragraphs() if "131" in p.source)
        self.assertEqual(red.color, 0xD00000)
        spans = [s for b in pymupdf.open(self.folder / "out/translated.pdf")[0].get_text("dict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"]]
        self.assertTrue(any(s["color"] == 0xD00000 and "131" in s["text"] for s in spans))
        label = self.by["رقم العقد"]
        self.assertEqual(label.align, "right")
        self.assertAlmostEqual(label.fit["box"][2], label.bbox[2], delta=0.1)
        self.assertEqual(self.by["جديد"].align, "center")
        self.assertEqual(next(p for p in self.model.paragraphs() if p.source.startswith("5-1")).align, "left")

    def test_other_files(self):
        self.assertEqual(self.res["files"]["report"], "qa_report.html")
        self.assertIn("No Arabic left", (self.folder / "out/qa_report.html").read_text(encoding="utf-8"))
        xml = zipfile.ZipFile(self.folder / "out/translated.docx").read("word/document.xml").decode()
        self.assertIn("Calibri", xml)
        self.assertNotRegex(xml, ARABIC)
        self.assertEqual((self.folder / "input.pdf").read_bytes(), FORM)

    def test_edit(self):
        """The same steps as jobs.rerender."""
        with tempfile.TemporaryDirectory(dir=self.folder) as t:
            stage = pathlib.Path(t)
            shutil.copy(self.folder / "clean.pdf", stage / "clean.pdf")
            model = pipeline.load_model(self.folder / "model.json")
            p = next(p for p in model.paragraphs() if p.source.startswith("جديد"))
            p.target, p.edited = "Renewed <b>contract</b>", True
            pipeline.render_outputs(stage, model, ["pdf"], "t")
            text = pymupdf.open(stage / "out/translated.pdf")[0].get_text()
            self.assertIn("Renewed", text)
            self.assertNotIn("<b>", text)
            self.assertTrue(A.verify(self.folder, stage, model)["passed"])


class Hard(unittest.TestCase):
    def test_long_english(self):
        folder, res, model = translate_file(FORM, lambda t: english(t, 5))
        found = verified(folder, model)
        self.assertTrue(found["passed"], found)
        small = [p for p in model.paragraphs() if p.fit["scale"] < A.FLOOR_FLAG]
        self.assertTrue(small)
        for p in small:
            self.assertTrue(any(f.startswith("Layout:") for f in p.flags), p.source)
        shutil.rmtree(folder)

    def test_damaged_file(self):
        folder, res, model = translate_file(damaged(FORM))
        self.assertTrue(verified(folder, model)["passed"])
        good = translate_file(FORM)
        self.assertEqual([p.source for p in model.paragraphs()], [p.source for p in good[2].paragraphs()])
        for f in (folder, good[0]):
            shutil.rmtree(f)

    def test_lost_figure_and_latin_are_flagged(self):
        folder, res, model = translate_file(FORM, lambda t: "Nothing like it" if "Manual" in t else english(t))
        p = next(p for p in model.paragraphs() if "Manual" in p.source)
        self.assertTrue(any("Tenant, Manual" in f for f in p.flags), p.flags)
        shutil.rmtree(folder)

    def test_the_check_finds_damage(self):
        folder, res, model = translate_file(FORM)
        d = pymupdf.open(folder / "out/translated.pdf")
        d[0].draw_rect((300, 600, 320, 620), fill=(1, 0, 0))
        d[0].add_redact_annot((40, 222, 100, 236)); d[0].apply_redactions(graphics=0)
        d.save(folder / "x.pdf"); d.close()
        shutil.move(folder / "x.pdf", folder / "out/translated.pdf")
        found = verified(folder, model)
        self.assertFalse(found["passed"])
        self.assertGreater(found["changed pixels"], 1000)
        self.assertTrue(found["text lost"])
        shutil.rmtree(folder)

    def test_scan_is_refused(self):
        page = pymupdf.open("pdf", FORM)[0]
        scan = pymupdf.open(); p = scan.new_page(width=595, height=842)
        p.insert_image(p.rect, stream=page.get_pixmap(dpi=100).tobytes("png"))
        p.insert_text((60, 100), "hidden text", render_mode=3)
        st = translate.Settings(provider="gemini", model="x", source_lang="ar", target_lang="en")
        self.assertFalse(A.applies(scan, st))                                # goes to the scan reader
        folder = pathlib.Path(tempfile.mkdtemp()); scan.save(folder / "input.pdf")
        with self.assertRaisesRegex(ValueError, "OCR"):
            A.run(folder, st, ["pdf"], True, "t", lambda *a: None)
        shutil.rmtree(folder)

    def test_only_arabic_to_english(self):
        with pymupdf.open("pdf", FORM) as d:
            for src, tgt, provider in (("ar", "en", "gemini"), ("en", "ar", "gemini"), ("fr", "en", "gemini"), ("ar", "en", "none")):
                st = translate.Settings(provider=provider, model="x", source_lang=src, target_lang=tgt)
                self.assertEqual(A.applies(d, st), (src, tgt, provider) == ("ar", "en", "gemini"))


class Amounts(unittest.TestCase):
    def test_amounts_by_rule_dates_as_shown(self):
        for text, want in (("28,000 ر.س", ["SAR 28,000"]), ("01/02/2026", ["01/02/2026"]), ("1435/4/3 هـ", ["1435/4/3 AH"]),
                           ("1 فبراير 2026", ["February 1, 2026"])):
            self.assertEqual(ar.protect(text, "ar", as_shown=True)[1], want)
        self.assertEqual(ar.protect("25/01/2026", "ar")[1], ["January 25, 2026"])   # the other ways: as before


class InTheApp(unittest.TestCase):
    def test_translate_edit_download(self):
        from app import config, jobs, main

        class Ai(translate.EchoProvider):
            def call(self, prompt, payload):
                return json.dumps({"translations": [{"id": s["id"], "text": english(s["text"])} for s in payload["segments"]]}), {}

        def wait():
            end = time.time() + 60
            while job.status not in ("done", "error") or job.building:
                self.assertLess(time.time(), end)
                time.sleep(0.03)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t, mock.patch.object(config, "JOBS_DIR", pathlib.Path(t) / "jobs"), \
                mock.patch.object(config, "LOGS_DIR", pathlib.Path(t) / "LOG"), mock.patch.object(translate, "make_provider", lambda s: Ai(s)):
            (pathlib.Path(t) / "jobs").mkdir()
            store = jobs.JobStore()
            with mock.patch.object(jobs, "store", store):
                job = store.create(FORM, "t.pdf", source_lang="ar", target_lang="en", provider="gemini", model="x", outputs=["pdf", "docx", "review"])
                wait()
                self.assertEqual(job.status, "done", job.error)
                p = next(p for p in pipeline.load_model(job.dir / "model.json").paragraphs() if p.source == "جديد")
                store.rerender(job, [{"id": p.id, "target": "Renewed"}])
                wait()
                self.assertEqual(job.status, "done", job.error)
                with pymupdf.open(job.dir / "out/translated.pdf") as d:
                    self.assertIn("Renewed", d[0].get_text())
                self.assertIn("Renewed", zipfile.ZipFile(job.dir / "out/translated.docx").read("word/document.xml").decode())
                self.assertFalse([w for w in job.warnings if w["type"] == "qa"], job.warnings)
                self.assertTrue(main.download(job.id, "report").path.exists())
            for pool in (store.pool, store.edit_pool, store.extra_pool):
                pool.shutdown(wait=True)


class Units(unittest.TestCase):
    def sheet(self, rules=()):
        return A.Sheet(595, 842, [], list(rules), [], [], [], "", 0, False)

    def run_(self, x0, y, x1, text="نص عربي", size=10, cell=None):
        return A.Run(text, (x0, y - 8, x1, y + 2), y, size, False, 0, cell, 20)

    def test_run_on_the_last_line_of_another_unit(self):
        rows = [self.run_(100, 100, 500), self.run_(300, 114, 500), self.run_(110, 114, 200)]
        units = A.units_of(rows, self.sheet(), 0)
        for i, a in enumerate(units):
            for b in units[i + 1:]:
                self.assertFalse(A._overlap(A._core_of(a), A._core_of(b)))
        self.assertEqual(sum(len(u.runs) for u in units), 3)

    def test_never_across_a_line(self):
        rows = [self.run_(100, 100, 500), self.run_(100, 114, 500)]
        self.assertEqual(len(A.units_of(rows, self.sheet(), 0)), 1)
        self.assertEqual(len(A.units_of(rows, self.sheet([(90, 105, 510, 105.5)]), 0)), 2)

    def test_shared_sentence_reads_on(self):
        text = "one two three four five six seven eight nine ten"
        parts = A.share(text, [300, 100, 300])
        self.assertEqual(" ".join(p for p in parts if p), text)
        self.assertGreater(len(parts[0]), len(parts[1]))

    def test_clause_numbers(self):
        def order(*numbers):
            units = [A.Unit(0, [self.run_(100, 100 + 30 * i, 500, f"{n} نص")]) for i, n in enumerate(numbers)]
            A.clause_order(units)
            return [u.text.split()[0] for u in units], sum(bool(u.flags) for u in units)
        self.assertEqual(order("1-5", "2-5", "3-5"), (["5-1", "5-2", "5-3"], 0))
        self.assertEqual(order("5-1", "5-2", "6-1"), (["5-1", "5-2", "6-1"], 0))
        self.assertEqual(order("5-1")[1], 1)                                 # one number alone: a person decides
        self.assertEqual(order("2025-10-06"), (["2025-10-06"], 0))

    def test_glossary(self):
        self.assertEqual(ar.GLOSSARY["المؤجر"], "Landlord")                  # scans: as before
        self.assertEqual(ar.IN_PLACE_GLOSSARY["المؤجر"], "Lessor")


if __name__ == "__main__":
    unittest.main()
