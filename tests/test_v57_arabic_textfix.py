"""V57: repair of the text layer of digital Arabic PDFs. Every PDF is made here, with the defects built in; no sample file."""
import json, os, pathlib, re, shutil, sys, tempfile, unicodedata, unittest
from collections import Counter
from unittest import mock

import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.engine import ar_text, ar_textfix as F, pipeline, translate  # noqa: E402
from app.engine.analyze import classify_page  # noqa: E402

FONTS = "C:/Windows/Fonts"
CSS = "@font-face{font-family:X;src:url(arial.ttf)} body{font-family:X;font-size:12pt} td{border:1px solid black;padding:4px} p{margin:8px 0}"
ROWS = ["عقد الإيجار الموحد", "لا يجوز للمستأجر الأول التنازل عن العقد إلا بموافقة المؤجر", "الأرض خالية لأن الإخلاء تم قبل 12 يوما"]
HTML = "".join(f'<p dir="rtl">{r}</p>' for r in ROWS) + '<table dir="rtl"><tr><td>المالك</td><td>Contract No. 77</td></tr></table>'
LAM_ALEF = {"ﻻ", "ﻼ", "ﻷ", "ﻸ", "ﻹ", "ﻺ", "ﻵ", "ﻶ"}
ALL = {"hex", "paren", "reversed", "ligatures", "spaces"}


def clean(pages=1):
    d = pymupdf.open()
    for _ in range(pages):
        p = d.new_page(width=595, height=842)
        p.insert_htmlbox((60, 100, 535, 500), HTML, css=CSS, archive=pymupdf.Archive(FONTS))
    d.subset_fonts()
    return d.tobytes()


def streams(d):
    return {x for x in range(1, d.xref_length()) if d.xref_is_stream(x) and re.search(rb"\]\s*TJ", d.xref_stream(x) or b"")}


def tables(d):
    return {int(d.xref_get_key(f[0], "ToUnicode")[1].split()[0]) for p in d for f in p.get_fonts(full=True) if d.xref_get_key(f[0], "ToUnicode")[0] == "xref"}


def damage(data, *defects, ranges=False, right_order=False):
    d = pymupdf.open("pdf", data)
    count = 0

    def glyph(m):
        nonlocal count
        codes = re.findall(rb"....", m[1])
        out = b""
        for k, code in enumerate(codes):
            count += 1
            adjust = m[2] if k == len(codes) - 1 else b""
            as_hex = "hex" in defects and ("paren" not in defects or count % 2)
            mark = b"<FEFF" + b"%04X" % (0xFE80 + count % 90) + b">" if as_hex else b"(\\376\\377\\)" + b"x (y))"
            out += (b"/Span <</ActualText " + mark + b">> BDC\n" if {"hex", "paren"} & set(defects) else b"") + b"[<" + code + b">" + adjust + b"]TJ\n" \
                + (b"EMC\n" if {"hex", "paren"} & set(defects) else b"")
        return out
    for x in streams(d):
        s = d.xref_stream(x)
        s = re.sub(rb"\[((?:<\w+>[-\d.\s]*)+)\]\s*TJ", lambda m: re.sub(rb"<(\w+)>([-\d.\s]*)", glyph, m[1]), s)
        if "reversed" in defects:
            s = b"/ReversedChars BMC\n" + s + b"\nEMC\n"
        d.update_stream(x, s)
    for x in tables(d):
        table, width = F.parse(d.xref_stream(x).decode("latin-1"))
        for c, v in table.items():
            if "ligatures" in defects and v in LAM_ALEF:
                pair = unicodedata.normalize("NFKC", v)
                table[c] = pair if right_order else pair[::-1]
            if "spaces" in defects and v and v in "ﻣﻤﻳﻴﻨ":
                table[c] = " " + v
        body = F.write(table, width)
        if ranges:                                       # the same table, written as ranges
            rows = "".join(f"<{c:04x}> <{c:04x}> [<{v.encode('utf-16-be').hex()}>]\n" for c, v in table.items())
            body = re.sub(rb"\d+ beginbfchar.*endbfchar", f"{len(table)} beginbfrange\n{rows}endbfrange".encode(), body, flags=re.S)
        d.update_stream(x, body)
    return d.tobytes()


def scan(data):
    out = pymupdf.open()
    for p in pymupdf.open("pdf", data):
        q = out.new_page(width=595, height=842)
        q.insert_image(q.rect, stream=p.get_pixmap(dpi=80).tobytes("png"))
        q.insert_text((60, 100), "hidden text of the scan", render_mode=3)
    return out.tobytes()


def raw(data):
    with pymupdf.open("pdf", data) as d:
        return " ".join(unicodedata.normalize("NFKC", " ".join(p.get_text() for p in d)).split())


@unittest.skipUnless(os.path.exists(FONTS + "/arial.ttf"), "needs Arial")
class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = clean()

    def step(self, data):
        folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / "input.pdf").write_bytes(data)
        note = F.prepare(folder)
        self.assertEqual((folder / "input.pdf").read_bytes(), data)          # the upload is never written
        self.assertEqual(note["used"], (folder / F.NAME).exists())
        return folder, note


class Repair(Base):
    def check(self, *defects, **kw):
        bad = damage(self.good, *defects, **kw)
        folder, note = self.step(bad)
        self.assertTrue(note["used"], note)
        self.assertEqual(note["warning"], "")
        fixed = F.path_of(folder).read_bytes()
        text = raw(fixed)
        for row in ROWS:                                                     # raw PyMuPDF text, not the app's own reader
            self.assertIn(row, text)
        a, b = pymupdf.open("pdf", bad), pymupdf.open("pdf", fixed)
        for p, q in zip(a, b):                                               # looked at again, at another size
            self.assertEqual(p.get_pixmap(dpi=200).samples, q.get_pixmap(dpi=200).samples)
        self.assertTrue(all(classify_page(p) == "digital" for p in b))
        self.assertFalse(any(b"ActualText" in (b.xref_stream(x) or b"") or b"ReversedChars" in (b.xref_stream(x) or b"") for x in streams(b)))
        return bad, note

    def test_all_defects(self):
        bad, note = self.check(*ALL)
        self.assertFalse(all(r in raw(bad) for r in ROWS))                   # the file was really broken
        self.assertGreater(note["markers"], 50)

    def test_hex(self):
        self.check("hex")

    def test_parentheses(self):
        self.check("paren")

    def test_reversed_chars(self):
        self.check("reversed")

    def test_ligatures(self):
        bad, _ = self.check("ligatures")
        self.assertIn("ال يجوز", raw(bad))

    def test_ligatures_already_in_reading_order(self):
        self.check("ligatures", right_order=True)

    def test_leading_spaces(self):
        self.check("spaces")

    def test_ranges(self):
        self.check(*ALL, ranges=True)


class NotUsed(Base):
    def test_nothing_to_repair(self):
        folder, note = self.step(self.good)
        again = damage(F.path_of(folder).read_bytes())
        _, note = self.step(again)
        self.assertEqual((note["used"], note["warning"], note["reason"]), (False, "", "no defects found"))

    def test_scan_and_mixed(self):
        mixed = pymupdf.open("pdf", damage(self.good, *ALL)); mixed.insert_pdf(pymupdf.open("pdf", scan(self.good)))
        for data in (scan(self.good), mixed.tobytes()):
            _, note = self.step(data)
            self.assertEqual((note["used"], note["warning"], note["markers"]), (False, "", 0))

    def test_every_failed_check_falls_back(self):
        bad = damage(self.good, *ALL)
        for name, value, word in (("second_reading", lambda *a: [{"page": 1, "same": False}], "different letters"),
                                  ("second_reading", lambda *a: [], "pypdf"),
                                  ("_same_picture", lambda *a: False, "look exactly"),
                                  ("order_of", lambda v: "?", "not certain"),
                                  ("failed", mock.Mock(side_effect=RuntimeError("x")), "error")):
            extra = mock.patch.object(F, "_drawn_shapes", lambda d: (set(), {})) if name == "order_of" else mock.patch.object(F, "NOTE", F.NOTE)
            log = mock.patch.object(F.logging, "getLogger")
            direct = mock.patch.object(F, "_direct", lambda *a: name != "order_of")
            with mock.patch.object(F, name, value), extra, log, direct:
                folder, note = self.step(bad)
            self.assertFalse(note["used"], name)
            self.assertIn(word, note["warning"])
            self.assertEqual(F.path_of(folder), folder / "input.pdf")

    def test_real_checks_notice_damage(self):
        a = pymupdf.open("pdf", self.good)
        moved = pymupdf.open("pdf", self.good); moved[0].draw_line((10, 10), (20, 10))
        self.assertTrue(any("look exactly" in w for w in F.failed(a, moved, moved.tobytes())))
        self.assertEqual(F.failed(a, a, self.good), [])
        other = pymupdf.open("pdf", self.good); other[0].insert_text((60, 700), "987")
        self.assertTrue(any("different letters" in w for w in F.failed(a, a, other.tobytes())))


class Parts(unittest.TestCase):
    def test_markers(self):
        for old, new in ((b"/Span <</ActualText <FEFF0644>>> BDC (a) Tj EMC", b"/Span BMC (a) Tj EMC"),
                         (b"/Span<</ActualText(\\)(x) )/Lang(ar)>>BDC (a) Tj EMC", b"/Span BMC (a) Tj EMC"),
                         (b"/P <</MCID 3/ActualText (x)>> BDC EMC", b"/P <</MCID 3>> BDC EMC"),
                         (b"/ReversedChars BMC (/ActualText <<) Tj EMC", b"/Span BMC (/ActualText <<) Tj EMC")):
            self.assertEqual(F.strip_markers(old)[0], new)
        same = b"/P <</MCID 0>> BDC (/ActualText) Tj EMC"
        self.assertEqual(F.strip_markers(same), (same, 0))

    def test_order(self):
        for value, want in (("لا", "read"), ("ال", "drawn"), ("ﻻ", ""), ("ﺎﻟ", "drawn"), ("الله", "read"), ("هللا", "drawn"), ("ﷲ", ""), ("لم", "?"), ("fi", "")):
            self.assertEqual(F.order_of(value), want, value)

    def test_entries(self):
        self.assertEqual(F._plain(" ﻣ", False), "م")
        self.assertEqual(F._plain("ال", True), "لا")
        self.assertEqual([F._plain(v, False) for v in ("²", "ﬁ", "\u00a0", "A")], ["²", "ﬁ", "\u00a0", "A"])

    def test_tables(self):
        one = "begincodespacerange <00> <FF> endcodespacerange beginbfrange <01> <03> <FE8E> <05><06>[<0041><FEDF FE8E>] endbfrange"
        table, width = F.parse(one)
        self.assertEqual((table[2], table[6], width), ("ﺏ", "ﻟﺎ", 1))
        self.assertEqual(F.parse(F.write(table, 1).decode()), (table, 1))
        self.assertIsNone(F.parse("/X usecmap begincodespacerange <00> <FF> endcodespacerange"))


class Pipeline(Base):
    def job(self, data, src="ar", tgt="en"):
        seen = []

        class Ai(translate.EchoProvider):
            def call(self, prompt, payload):
                seen.extend(s["text"] for s in payload["segments"])
                return json.dumps({"translations": [{"id": s["id"], "text": re.sub("[\u0600-\u06ff]+", "word", s["text"])} for s in payload["segments"]]}), {}
        folder = pathlib.Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, folder, True)
        (folder / "input.pdf").write_bytes(data)
        st = translate.Settings(provider="gemini", model="x", source_lang=src, target_lang=tgt)
        with mock.patch.object(translate, "make_provider", lambda s: Ai(s)):
            res = pipeline.run(folder, st, ["pdf", "docx", "review"], True, "t", lambda *a: None)
        self.assertEqual((folder / "input.pdf").read_bytes(), data)
        return folder, res, seen

    def test_in_place(self):
        folder, res, seen = self.job(damage(self.good, *ALL))
        self.assertTrue(F.note_of(folder)["used"])
        self.assertEqual(pipeline._source(folder), folder / F.NAME)
        self.assertTrue(any("لا يجوز للمستأجر الأول" in t for t in seen), seen)
        self.assertNotIn("text_repair", [w["type"] for w in res["warnings"]])
        self.assertNotIn("qa", [w["type"] for w in res["warnings"]], res["warnings"])
        self.assertIsNone(re.search("[\u0600-\u06ff]", raw((folder / "out/translated.pdf").read_bytes())))
        self.assertTrue((folder / "out/review.pdf").exists())

    def test_into_another_language(self):
        folder, res, seen = self.job(damage(self.good, *ALL), tgt="de")
        self.assertTrue(F.note_of(folder)["used"])
        self.assertTrue(any("لا يجوز للمستأجر الأول" in t for t in seen), seen)

    def test_warning_reaches_the_user(self):
        with mock.patch.object(F, "_same_picture", lambda *a: False):
            for tgt in ("en", "de"):
                folder, res, _ = self.job(damage(self.good, *ALL), tgt=tgt)
                self.assertEqual([w["type"] for w in res["warnings"]].count("text_repair"), 1)
                self.assertEqual(pipeline._source(folder), folder / "input.pdf")

    def test_other_languages_never_run_it(self):
        d = pymupdf.open(); d.new_page().insert_text((60, 100), "The Tenant shall pay the rent.")
        with mock.patch.object(F, "prepare", side_effect=AssertionError("not for this language")):
            for src, tgt in (("en", "ar"), ("fr", "en"), ("nl", "en"), ("de", "en")):
                folder, _, _ = self.job(d.tobytes(), src, tgt)
                self.assertFalse((folder / F.NOTE).exists())


if __name__ == "__main__":
    unittest.main()
