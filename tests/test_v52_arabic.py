"""V52: Arabic <-> English. Prompts for Arabic only, reading order, figures by rule, right-to-left PDF and Word output."""
import json, os, pathlib, re, sys, tempfile, unittest, zipfile
from unittest import mock

import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.engine import ar_layout, ar_text, pipeline, rule_check, translate  # noqa: E402
from app.engine.analyze import analyze  # noqa: E402
from app.languages import ar  # noqa: E402

FONTS = "C:/Windows/Fonts"
WINDOWS = os.path.exists(FONTS + "/arial.ttf")
CSS = "@font-face{font-family:X;src:url(arial.ttf)} body{font-family:X;font-size:12pt;margin:0} p{margin:0}"


def pdf(rows, falsify=False):
    """rows: [(y, html, dir)]. falsify: the stored text of the Arabic digits is wrong, as Word 2010 writes it."""
    d = pymupdf.open(); p = d.new_page(width=595, height=842)
    for y, text, way in rows:
        p.insert_htmlbox(pymupdf.Rect(60, y, 535, y + 60), f'<p dir="{way}">{text}</p>', css=CSS, archive=pymupdf.Archive(FONTS))
    if falsify:
        font = pymupdf.Font(fontfile=FONTS + "/arial.ttf")
        for x in {f[0] for f in p.get_fonts(full=True)}:
            stream = int(d.xref_get_key(x, "ToUnicode")[1].split()[0])
            lines = "".join(f"<{font.has_glyph(0x660 + k):04x}> <{0x660 + (k + 2) % 10:04x}>\n" for k in range(10))
            body = d.xref_stream(stream).decode("latin-1").replace("endcmap", f"10 beginbfchar\n{lines}endbfchar\nendcmap")
            d.update_stream(stream, body.encode("latin-1"))
    return d.tobytes()


def read(data):
    with pymupdf.open("pdf", data) as d:
        return analyze(d, arabic=True)


def run(data, src, tgt, answers):
    seen, prompts = [], []

    class Ai(translate.EchoProvider):
        def call(self, prompt, payload):
            prompts.append(prompt)
            out = []
            for s in payload["segments"]:
                seen.append(s["text"])
                out.append({"id": s["id"], "text": next((v for k, v in answers.items() if k in s["text"]), s["text"])})
            return json.dumps({"translations": out, "newly_established_terms": []}), {}

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        job = pathlib.Path(t); (job / "input.pdf").write_bytes(data)
        with mock.patch.object(translate, "make_provider", lambda s: Ai(s)):
            res = pipeline.run(job, translate.Settings(provider="anthropic", model="x", source_lang=src, target_lang=tgt, glossary={}),
                               ["pdf", "docx"], True, "t", lambda *a: None)
        model = pipeline.load_model(job / "model.json")
        with pymupdf.open(job / "out/translated.pdf") as d:
            words = d[0].get_text("words")
        xml = zipfile.ZipFile(job / "out/translated.docx").read("word/document.xml").decode()
    return model, res, words, xml, seen, prompts


class Prompts(unittest.TestCase):
    def test_only_arabic_gets_the_arabic_prompts(self):
        got = {}

        class Ai(translate.EchoProvider):
            def call(self, prompt, payload):
                got["p"] = prompt
                return json.dumps({"translations": [{"id": s["id"], "text": s["text"]} for s in payload["segments"]]}), {}
        with mock.patch.object(translate, "make_provider", lambda s: Ai(s)):
            for src, tgt in (("ar", "en"), ("en", "ar"), ("ru", "en"), ("en", "tr"), ("fr", "en"), ("en", "de")):
                translate.translate_segments([{"id": "s0", "text": "abc def"}],
                                             translate.Settings(provider="anthropic", model="x", source_lang=src, target_lang=tgt))
                self.assertEqual("ARABIC → ENGLISH MODULE\nSource" in got["p"], (src, tgt) == ("ar", "en"))
                self.assertEqual("ENGLISH → ARABIC MODULE\nSource" in got["p"], (src, tgt) == ("en", "ar"))
                self.assertEqual("ARABIC AND ENGLISH: WHICH RULE APPLIES" in got["p"], "ar" in (src, tgt))

    def test_the_modules_are_complete(self):
        self.assertEqual(re.findall(r"^(\d+)\. ", ar.PROMPT_RULES, re.M), [str(n) for n in range(1, 22)])
        self.assertEqual(re.findall(r"^(\d+)\. ", ar.TO_ARABIC, re.M), [str(n) for n in range(1, 20)])


class Figures(unittest.TestCase):
    def values(self, text, src):
        return ar.protect(ar.western(text) if src == "ar" else text, src)[1]

    def test_arabic_to_english(self):
        for text, want in {
            "في 15 يناير 2026م": "January 15, 2026 CE", "٣١ كانون الأول ٢٠٢٨": "December 31, 2028", "01/02/2026": "February 1, 2026",
            "2026/03/15": "March 15, 2026", "26 رجب 1447هـ": "Rajab 26, 1447 AH", "15/07/1447 هـ": "15/07/1447 AH",
            "10:00 ص": "10:00 AM", "5:30 م": "5:30 PM", "٢٥٬٧٠٠٫٥٠ ر.س": "SAR 25,700.50", "12,500.00 د.إ": "AED 12,500.00",
            "٪10": "10%", "87.35 م²": "87.35 m²", "عام 2026 م": "2026 CE"}.items():
            self.assertEqual(self.values(text, "ar"), [want], text)

    def test_what_must_not_change(self):
        self.assertEqual(self.values("رقم 1010123456", "ar"), ["1010123456"])
        self.assertEqual(self.values("مساحة 2000 م", "ar"), ["2000"])          # metres, not a year
        _, values, flags = ar.protect("01/25/2026", "ar")
        self.assertEqual(values, ["01/25/2026"]); self.assertTrue(flags)
        self.assertEqual(self.values("info@example.com", "ar"), ["info@example.com"])

    def test_english_to_arabic(self):
        got = self.values("Pay $12,500.00 by June 12, 2026 under Section 7.2(b), 5,000 SF, 10%, SAR 5,000, 06/12/2026", "en")
        self.assertEqual(got, ["$12,500.00", "12 يونيو 2026", "7.2(b)", "5,000 SF", "10%", "SAR 5,000", "06/12/2026"])

    def test_output_letters(self):
        self.assertEqual(ar.tidy("العـقد مُحَمَّد ﻻ 1447 هـ", "ar"), "العقد محمد لا 1447 هـ")
        self.assertEqual(ar_layout.hold("بمبلغ $12,500.00 وفقا للقسم 7.2(b) (الطرفان)").count(ar_layout.LRM), 4)

    def test_rule_check_knows_arabic(self):
        self.assertTrue(rule_check.findings("لا يجوز للمستأجر التأجير", "The Tenant may sublet", "ar", "en"))
        self.assertEqual(rule_check.findings("لا يجوز للمستأجر التأجير", "The Tenant may not sublet", "ar", "en"), [])
        self.assertTrue(rule_check.findings("The Tenant shall pay", "يجوز للمستأجر الدفع", "en", "ar"))


@unittest.skipUnless(WINDOWS, "needs the Windows fonts")
class Reading(unittest.TestCase):
    TEXT = "يلتزم المستأجر بدفع ٢٥٬٧٠٠٫٥٠ ريال (الطرفان) ولا يجوز التأجير لشركة ABC Holdings LLC في 15/01/2026"
    WANT = "يلتزم المستأجر بدفع 25,700.50 ريال (الطرفان) ولا يجوز التأجير لشركة ABC Holdings LLC في 15/01/2026"

    def test_layout_of_a_form(self):
        """V54: labels at the Arabic margin move together, a clause wrapped twice is one block, letter variants, moved signs."""
        long = "يحق للمالك زيادة معدل الرسوم الإضافية مرة واحدة خلال مدة العقد وذلك من خلال تزويد"
        rows = [(60, "Tenancy End Date", "rtl"), (100, "ھذا بتاريخ 1435/4/3 ھـ", "rtl"), (140, ".ID No", "rtl"),
                (200, long, "rtl"), (217, "المستأجر بإشعار", "rtl"), (234, long, "rtl"), (251, "قبل ذلك.", "rtl")]
        model = read(pdf(rows))
        model.source_lang, model.target_lang = "ar", "en"
        ar_layout.join_clauses(model)
        got = [p.source for p in model.paragraphs()]
        self.assertEqual(got, ["Tenancy End Date", "هذا بتاريخ 1435/4/3 هـ", "ID No.", f"{long} المستأجر بإشعار {long} قبل ذلك."])
        self.assertEqual(ar.protect(got[1], "ar")[1], ["1435/4/3 AH"])
        ar_layout.swap_sides(model)
        starts = [p.bbox[0] for p in model.paragraphs()]
        self.assertLess(max(starts) - min(starts), 8)
        self.assertEqual({p.align for p in model.paragraphs()} - {"left", "justify"}, set())

    def test_reading_order(self):
        self.assertEqual([p.source for p in read(pdf([(100, self.TEXT, "rtl")])).paragraphs()], [self.WANT])

    def test_false_digits_in_the_text_layer(self):
        data = pdf([(100, self.TEXT, "rtl")], falsify=True)
        with pymupdf.open("pdf", data) as d:
            self.assertNotIn("٢٥", d[0].get_text())                             # the stored text really is wrong
        self.assertEqual([p.source for p in read(data).paragraphs()], [self.WANT])

    def test_wrong_digits_of_an_unknown_font_are_reported(self):
        from app.engine import ar_glyphs
        data = pdf([(100, "المبلغ ٢٥٬٧٠٠ ريال", "rtl")])
        with pymupdf.open("pdf", data) as d:
            font = pymupdf.Font(fontfile=FONTS + "/arial.ttf")
            for x in {f[0] for f in d[0].get_fonts(full=True)}:
                stream = int(d.xref_get_key(x, "ToUnicode")[1].split()[0])
                two = f"2 beginbfchar\n<{font.has_glyph(0x662):04x}> <0664>\n<{font.has_glyph(0x665):04x}> <0664>\nendbfchar\nendcmap"
                d.update_stream(stream, d.xref_stream(stream).decode("latin-1").replace("endcmap", two).encode("latin-1"))
            data = d.tobytes()
        with mock.patch.object(ar_glyphs, "_installed", lambda: {}):
            self.assertEqual([p.flags for p in read(data).paragraphs()], [[ar_text.DOUBT]])

    def test_a_letter_stored_as_a_blank_is_found_or_reported(self):
        from app.engine import ar_glyphs
        data = pdf([(100, "قانون العقد (المؤجر)", "rtl")])
        font = pymupdf.Font(fontfile=FONTS + "/arial.ttf")
        with pymupdf.open("pdf", data) as d:
            for x in {f[0] for f in d[0].get_fonts(full=True)}:
                stream = int(d.xref_get_key(x, "ToUnicode")[1].split()[0])
                blank = "2 beginbfchar\n" + "".join(f"<{font.has_glyph(c):04x}> <0020>\n" for c in (0xFED7, 0x28)) + "endbfchar\nendcmap"
                d.update_stream(stream, d.xref_stream(stream).decode("latin-1").replace("endcmap", blank).encode("latin-1"))
            self.assertNotIn("(", d[0].get_text())
            data = d.tobytes()
        self.assertEqual([(p.source, p.flags) for p in read(data).paragraphs()], [("قانون العقد (المؤجر)", [])])
        with mock.patch.object(ar_glyphs, "_installed", lambda: {}):
            self.assertEqual([p.flags for p in read(data).paragraphs()], [[ar_text.LOST_NOTE]])

    def test_a_scan_is_refused_before_any_ai_call(self):
        with pymupdf.open("pdf", pdf([(100, self.TEXT, "rtl")])) as d:
            pix = d[0].get_pixmap(dpi=100)
        scan = pymupdf.open(); scan.new_page().insert_image(pymupdf.Rect(0, 0, 595, 842), pixmap=pix)
        from app.engine import ar_scan                           # since V55 scans are read, if the recognition is installed
        with mock.patch.object(ar_scan, "find", lambda: None), self.assertRaisesRegex(ValueError, "Arabic PDF is a scan"):
            run(scan.tobytes(), "ar", "en", {})


@unittest.skipUnless(WINDOWS, "needs the Windows fonts")
class WholeDocument(unittest.TestCase):
    @mock.patch("app.engine.ar_inplace.ENABLED", False)     # V56 has its own tests; this way stays for documents with scans
    def test_arabic_to_english(self):
        model, res, words, _, seen, _ = run(pdf([(100, "عقد إيجار", "rtl"), (160, "يدفع المستأجر 28,000.00 ر.س في 01/02/2026", "rtl"),
                                                 (220, "٢٨٬٠٠٠ ر.س", "rtl")]), "ar", "en",
                                            {"عقد": "Lease", "يدفع": "The Tenant shall pay ⟦1⟧ on ⟦2⟧"})
        self.assertEqual([p.target for p in model.paragraphs()],
                         ["Lease", "The Tenant shall pay SAR 28,000.00 on February 1, 2026", "SAR 28,000"])
        self.assertLess(min(w[0] for w in words), 95)                            # English starts at the left margin
        self.assertNotIn("28", " ".join(seen))                                   # the AI never sees a figure

    def test_english_to_arabic(self):
        long = "The Tenant shall pay the rent of $12,500.00 to the Landlord every month in advance and without any deduction."
        model, res, words, xml, _, _ = run(pdf([(100, "Lease", "ltr"), (150, long, "ltr"), (220, "Rent", "ltr")]), "en", "ar", {
            "Lease": "عقد الإيجار", "Tenant": "يلتزم المستأجر بدفع الإيجار ⟦1⟧ إلى المؤجر. " + "ويدفعه مقدمًا كل شهر. " * 12, "Rent": "الإيجار"})
        first, middle, last = model.paragraphs()
        self.assertGreater(max(w[2] for w in words), 500)                        # starts at the right margin
        self.assertEqual({p.align for p in (first, last)}, {"right"})
        self.assertGreaterEqual(last.fit["box"][1], middle.fit["box"][3] - 2)    # a longer block moves the next one down
        self.assertEqual(sum(p.fit["overflow"] for p in model.paragraphs()), 0)
        self.assertGreaterEqual(min(p.fit["box"][0] for p in model.paragraphs()), 40)
        self.assertIn("$12,500.00", " ".join(w[4] for w in words))
        self.assertIn("<w:bidi/>", xml); self.assertIn("<w:rtl/>", xml); self.assertNotIn("\u200e", xml)
        self.assertNotRegex(middle.target, "[\u064b-\u0652]")

    def test_a_hanging_clause_is_one_segment(self):
        d = pymupdf.open(); p = d.new_page(width=595, height=842)
        for x, y, t in ((60, 100, "1.1  The Tenant shall pay the monthly rent to the Landlord in advance and without any"),
                        (84, 114, "deduction on the first day of each month.")):
            p.insert_text((x, y), t, fontsize=11)
        *_, seen, _ = run(d.tobytes(), "en", "ar", {"Tenant": "⟦1⟧ يلتزم المستأجر بدفع الإيجار."})
        self.assertEqual(len(set(seen)), 1, seen)


if __name__ == "__main__":
    unittest.main()
