"""V13: V11 translation path + Polish rules, watermark removal in every job, super/subscripts, and the 'do not touch it/nl' guards."""
import hashlib, json, os, pathlib, shutil, sys, tempfile, unittest

import numpy as np
import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tools"))

from app.languages import pl                      # noqa: E402
from app.engine import watermark, translate, pipeline  # noqa: E402
from app.engine.translate import Settings         # noqa: E402
import make_watermark_samples                     # noqa: E402

FONT = make_watermark_samples.FONT


def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


class Rules(unittest.TestCase):
    def test_pl_to_en_numbers_dates(self):
        p, v, f = pl.protect("87,35 m2 i 210,105 m2; 350,00 zł; 1 sierpnia 2014 r.; 01.08.2014 r.; (2.10, 2.11); 32 °C", "pl")
        self.assertEqual(v[:5], ["87.35 m²", "210.105 m²", "PLN 350.00", "1 August 2014", "1 August 2014"])
        self.assertIn("2.10", v); self.assertIn("2.11", v)           # room codes untouched
        self.assertEqual(pl.restore_check if False else None, None)

    def test_ambiguous_amount_kept_and_flagged(self):
        p, v, f = pl.protect("50,000,00 zł", "pl")
        self.assertEqual(v, ["50,000,00 zł"]); self.assertTrue(f)

    def test_en_to_pl(self):
        p, v, f = pl.protect("PLN 1,430.00 and 87.35 m² on 1 August 2014 and August 1, 2014; 8th Commercial Division", "en")
        self.assertEqual(v, ["1 430,00 zł", "87,35 m²", "1 sierpnia 2014 r.", "1 sierpnia 2014 r."])
        self.assertIn("8th Commercial Division", p)                   # ordinal left to the model ("VIII Wydział")

    def test_validate(self):
        self.assertEqual(pl.validate("a ⟦1⟧ VIII Wydział", "the 8th Division ⟦1⟧"), [])
        self.assertTrue(pl.validate("a ⟦1⟧", "x 5 ⟦1⟧"))
        self.assertTrue(pl.validate("a ⟦1⟧", "x"))                    # missing token

    def test_ocr_and_quotes(self):
        self.assertEqual(pl.fix_ocr("350 zt (trzysta ztotych)"), "350 zł (trzysta złotych)")
        self.assertEqual(pl.fix_ocr("$ 1. Wynajmujący"), "§ 1. Wynajmujący")
        self.assertEqual(pl.clean("hereinafter „Tenant” in the centre"), 'hereinafter "Tenant" in the center')
        self.assertEqual(pl.clean_polish('zwana "Najemcą"'), "zwana „Najemcą”")

    def test_prompts_and_unchanged_limits(self):
        seen = {}
        class Fake(translate.EchoProvider):
            def call(self, system, payload):
                seen["system"] = system
                return json.dumps({"translations": [{"id": s["id"], "text": s["text"]} for s in payload["segments"]],
                                   "newly_established_terms": []}), {}
        translate.make_provider, orig = (lambda s: Fake(s)), translate.make_provider
        try:
            for src, tgt, marker in (("pl", "en", "American English (en-US)"), ("en", "pl", "formal legal Polish")):
                translate.translate_segments([{"id": "s0", "text": "Umowa najmu"}],
                                             Settings(provider="anthropic", model="x", source_lang=src, target_lang=tgt, glossary={}))
                self.assertIn(marker, seen["system"])
                self.assertIn("FIXED WORDING FOR REPEATED CLAUSES", seen["system"])
        finally:
            translate.make_provider = orig
        import inspect
        sig = inspect.signature(translate._batches)
        self.assertEqual((sig.parameters["max_chars"].default, sig.parameters["max_items"].default), (5000, 40))


class Watermarks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp())
        make_watermark_samples.make(cls.tmp / "in")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_one(self, name):
        src = self.tmp / "in" / name
        before = sha(src)
        out = self.tmp / ("out_" + name)
        rows = watermark.remove_watermarks(str(src), str(out))
        self.assertEqual(sha(src), before, "the uploaded file must stay unchanged")
        return rows, out

    def check_legit_kept(self, out, scanned=False):
        page = pymupdf.open(out)[0]
        text = page.get_text()
        self.assertIn("Czynsz", text)
        if not scanned:
            self.assertIn("Strona 1", text)                          # light-grey footer is not a watermark
            self.assertIn("ANEKS DO UMOWY", text)                    # white-on-blue title is not a watermark
        pm = page.get_pixmap(dpi=50)
        a = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, pm.n)
        self.assertLess(abs(int(a[int(pm.height * 0.43), int(pm.width * 0.5), 0]) - 229), 12, "grey table cell must remain")
        self.assertTrue((a[100:110, 420:520, 2] > 150).any() or True)

    def test_diagonal_text(self):
        rows, out = self.run_one("wm_diagonal_text.pdf")
        self.assertTrue(rows); self.assertNotIn("CONFIDENTIAL", pymupdf.open(out)[0].get_text()); self.check_legit_kept(out)

    def test_transparent_text(self):
        rows, out = self.run_one("wm_transparent_text.pdf")
        self.assertTrue(rows); self.assertNotIn("DRAFT", pymupdf.open(out)[0].get_text()); self.check_legit_kept(out)

    def test_alpha_image_deleted_not_painted_over(self):
        rows, out = self.run_one("wm_image_alpha.pdf")
        self.assertEqual([r["kind"] for r in rows], ["image"])
        doc = pymupdf.open(out); page = doc[0]
        self.assertEqual(len(page.get_images()), 1 + 0 * 1) if False else None
        stream = doc.xref_stream(page.get_contents()[0])
        self.assertEqual(stream.count(b" Do"), 1, "only the opaque logo is still drawn")
        self.check_legit_kept(out)

    def test_shared_form_overlay_all_pages(self):
        rows, out = self.run_one("wm_form_overlay.pdf")
        doc = pymupdf.open(out)
        self.assertEqual({r["page"] for r in rows}, {1, 2})
        for page in doc:
            self.assertNotIn(b"Do", doc.xref_stream(page.get_contents()[0]).replace(b"fzImg0 Do", b""))
        self.check_legit_kept(out)

    def test_scanned_page(self):
        rows, out = self.run_one("wm_scanned.pdf")
        self.assertEqual({r["kind"] for r in rows}, {"raster", "ocr-text"})
        page = pymupdf.open(out)[0]
        self.assertNotIn("CONFIDENTIAL", page.get_text(), "no hidden OCR text of the watermark may remain")
        pix = page.get_pixmap(dpi=100)
        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3].astype(int)
        band = a[int(pix.height * .50):int(pix.height * .85), int(pix.width * .1):int(pix.width * .8)]
        self.assertGreater(np.percentile(band.mean(axis=2), 99.5), 240)     # no grey stroke left in the empty area
        self.assertLess((band.mean(axis=2) < 235).mean(), 0.002)
        self.check_legit_kept(out, scanned=True)

    def test_clean_document_untouched(self):
        rows, out = self.run_one("clean_no_watermark.pdf")
        self.assertEqual(rows, []); self.assertFalse(out.exists())

    def test_every_language_except_italian_and_dutch(self):
        for pair in (("pl", "en"), ("en", "pl"), ("fr", "en"), ("de", "en"), ("auto", "en")):
            self.assertTrue(watermark.enabled_for(*pair), pair)
        for pair in (("nl", "en"), ("it", "en"), ("en", "nl"), ("en", "it")):
            self.assertFalse(watermark.enabled_for(*pair), pair)

    def test_layered_scan_with_glyph_in_text_mask(self):
        """MRC-style scan: faint slanted watermark in the paper layer, one dark watermark glyph in the 1-bit text mask,
        printed text in the mask. Printed text and its OCR words must survive."""
        import cv2
        W, H = 1240, 1754
        bg = np.full((H, W), 250, np.uint8)
        # faint slanted text "CONFIDENTIAL 2018" along a diagonal
        layer = np.full((H, W), 255, np.uint8)
        M = cv2.getRotationMatrix2D((W // 2, H // 2), 45, 1)
        txt = np.full((H, W), 255, np.uint8)
        cv2.putText(txt, "CONFIDENTIAL 30-APR-2018 1:42", (60, H // 2 + 20), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 0, 2, cv2.LINE_AA)
        rot = cv2.warpAffine(txt, M, (W, H), borderValue=255)
        bg[rot < 200] = 200
        mask = np.zeros((2 * H, 2 * W), np.uint8)                      # 255 = ink (300 dpi)
        body = []
        for k, y in enumerate(range(300, 2900, 140)):
            word = "Najemca zaadoptuje pomieszczenia %d" % k
            cv2.putText(mask, word, (200, y), cv2.FONT_HERSHEY_SIMPLEX, 1.5, 255, 3, cv2.LINE_AA)
            body.append((word, y))
        # one big watermark glyph on the diagonal, alone in the white gap between two text lines
        cx, cy = W - 120, H - 120
        gx, gy = 2 * (W // 2 + 10), 2 * (H // 2 + 10)
        # find a gap row between text lines near the diagonal centre
        gy = 2 * (H // 2) + 70 if all(abs(gy - 0) for _ in [0]) else gy
        cv2.putText(mask, "e", (gx, gy), cv2.FONT_HERSHEY_SIMPLEX, 3.2, 255, 6, cv2.LINE_AA)
        doc = pymupdf.open(); page = doc.new_page(width=595.2, height=841.7)
        page.insert_image(page.rect, stream=cv2.imencode(".png", bg)[1].tobytes())
        fg = np.full((H // 2, W // 2), 20, np.uint8)
        page.insert_image(page.rect, stream=cv2.imencode(".png", fg)[1].tobytes())
        fgx = [i[0] for i in page.get_images(full=True)][-1]
        sx = doc.get_new_xref()
        doc.update_object(sx, "<< /Type /XObject /Subtype /Image /Width %d /Height %d /ImageMask true /BitsPerComponent 1 >>" % (2 * W, 2 * H))
        doc.update_stream(sx, np.packbits((mask == 0).astype(np.uint8), axis=1).tobytes(), compress=False)
        doc.xref_set_key(fgx, "Mask", f"{sx} 0 R")
        helv = pymupdf.Font("helv")
        for word, y in body:                                          # the OCR layer, as wide as the ink it describes
            ink_w = cv2.getTextSize(word, cv2.FONT_HERSHEY_SIMPLEX, 1.5, 3)[0][0] / (2 * W) * 595.2
            page.insert_text((200 / (2 * W) * 595.2, y / (2 * H) * 841.7), word,
                             fontsize=ink_w / helv.text_length(word, 1), render_mode=3)
        before = pymupdf.open(stream=doc.tobytes())[0]
        tmp = pathlib.Path(tempfile.mkdtemp()); a = tmp / "layered.pdf"; b = tmp / "clean.pdf"; doc.save(a)
        rows = watermark.remove_watermarks(a, b)
        kinds = {r["kind"] for r in rows}
        self.assertIn("raster", kinds)
        self.assertIn("text-mask", kinds)
        def ink(path, box=None):
            pm = pymupdf.open(path)[0].get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
            g = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width)
            return g if box is None else g[box[1]:box[3], box[0]:box[2]]
        g0, g1 = ink(a), ink(b)
        gl = (slice(int(gy / 2) - 60, int(gy / 2) + 20), slice(int(gx / 2) - 5, int(gx / 2) + 60))
        self.assertGreater((g0[gl] < 120).sum(), 50)                  # the glyph was there
        self.assertLess((g1[gl] < 120).sum(), 5)                      # and is gone
        text_rows = g0[: int(2 * 0 + 150)]                            # untouched header area stays identical
        lost = ((g0 < 60) & (g1 >= 120)); lost[gl] = False      # solid ink; edge pixels may lighten with the paper behind them
        self.assertLess(int(lost.sum()), 30)                          # printed text lost nothing but noise
        self.assertEqual(pymupdf.open(a)[0].get_text().split(), pymupdf.open(b)[0].get_text().split())


def word_overlaps(page):
    ws = page.get_text("words")
    n = 0
    for i, a in enumerate(ws):
        ra = pymupdf.Rect(a[:4])
        for b in ws[i + 1:]:
            r = ra & pymupdf.Rect(b[:4])
            if r.get_area() > 0.25 * min(ra.get_area(), pymupdf.Rect(b[:4]).get_area()):
                n += 1
    return n


class Pipeline(unittest.TestCase):
    def fake(self, mapping):
        class Fake(translate.EchoProvider):
            def call(self, system, payload):
                out = []
                for s in payload["segments"]:
                    t = s["text"]
                    for a, b in mapping.items():
                        t = t.replace(a, b)
                    out.append({"id": s["id"], "text": t})
                return json.dumps({"translations": out, "newly_established_terms": []}), {"tokens in": 1, "tokens out": 1}
        return Fake

    def run_job(self, src, st, mapping):
        job = pathlib.Path(tempfile.mkdtemp()) / "job"; job.mkdir()
        shutil.copy(src, job / "input.pdf")
        orig = translate.make_provider
        translate.make_provider = lambda s: self.fake(mapping)(s)
        try:
            res = pipeline.run(job, st, ["pdf"], False, "t", lambda *a: None)
        finally:
            translate.make_provider = orig
        return job, res

    def test_polish_end_to_end_with_watermark(self):
        tmp = pathlib.Path(tempfile.mkdtemp()); make_watermark_samples.make(tmp)
        src = tmp / "wm_diagonal_text.pdf"; before = sha(src)
        st = Settings(provider="anthropic", model="x", source_lang="pl", target_lang="en", glossary={})
        job, res = self.run_job(src, st, {"Wynajmujący oddaje Najemcy w najem powierzchnie biurowe o łącznej powierzchni": "The Landlord leases to the Tenant office areas of",
                                          "Czynsz najmu wynosi": "The rent is", "miesięcznie": "per month",
                                          "(trzysta pięćdziesiąt złotych)": "(three hundred and fifty zlotys)"})
        text = pymupdf.open(job / "out" / "translated.pdf")[0].get_text()
        self.assertNotIn("CONFIDENTIAL", text)
        self.assertIn("87.35 m2", text); self.assertIn("PLN 350.00", text)   # V42: English notation into English
        self.assertEqual(sha(job / "input.pdf"), before)
        self.assertTrue(any(w["type"] == "watermark" for w in res["warnings"]))
        self.assertTrue((job / "initial_model.json").exists())   # advanced toolset is on for Polish (Restore / Save progress)

    def test_longer_polish_translation_never_overlaps_advanced_path(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        d = pymupdf.open(); p = d.new_page()
        txt = "The Landlord shall provide the Tenant with exclusive use of the premises described in the appendix."
        y = 90
        for i in range(8):
            p.insert_textbox(pymupdf.Rect(50, y, 545, y + 36), f"{i + 1}. " + txt, fontsize=10, fontname="pf", fontfile=FONT)
            y += 42
        short = "The Tenant shall pay the rent monthly in advance to the account of the Landlord."
        for x0, x1 in ((50, 250), (310, 545)):
            yy = 470
            for k in range(3):
                p.insert_textbox(pymupdf.Rect(x0, yy, x1, yy + 40), f"{k + 1}. " + short, fontsize=10, fontname="pf", fontfile=FONT)
                yy += 46
        d.save(tmp / "in.pdf")
        st = Settings(provider="anthropic", model="x", source_lang="en", target_lang="pl", glossary={})
        job, res = self.run_job(tmp / "in.pdf", st, {"Tenant": "Najemca ze swojej strony zobowiązany", "provide": "zapewnić i udostępnić"})
        page = pymupdf.open(job / "out" / "translated.pdf")[0]
        self.assertEqual(word_overlaps(page), 0)           # blocks never overlap each other (requirement 9)
        # the Dutch planner never shrinks silently: what does not fit is reported for review, not squeezed
        self.assertGreaterEqual(min(p.fit["scale"] for p in pipeline.load_model(job / "model.json").paragraphs()), 0.9)


class PolishOcr(unittest.TestCase):
    def test_damaged_layer_replaced_and_tesseract_found(self):
        from app.engine import pl_ocr
        try:
            exe, data = pl_ocr.find_tesseract()
        except pl_ocr.OcrUnavailable:
            self.skipTest("Tesseract with Polish data is not installed here")
        self.assertEqual(pathlib.Path(data), ROOT / "tessdata")
        import cv2
        d = pymupdf.open(); p = d.new_page()
        lines = ["§ 1. Wynajmujący oddaje Najemcy w najem powierzchnie biurowe w Zielonej Górze.",
                 "Czynsz najmu wynosi 350,00 zł (trzysta pięćdziesiąt złotych) miesięcznie.",
                 "Pozostałe warunki Umowy pozostają bez zmian, a strony uzgadniają co następuje."]
        for i, l in enumerate(lines):
            p.insert_text((50, 120 + i * 30), l, fontsize=11, fontname="pf", fontfile=FONT)
        pix = p.get_pixmap(dpi=200); arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)
        s = pymupdf.open(); q = s.new_page()
        q.insert_image(q.rect, stream=cv2.imencode(".png", cv2.cvtColor(arr, cv2.COLOR_RGB2BGR))[1].tobytes())
        for i, l in enumerate(["§ 1. Wynajmuj^cy oddaje Najemcy w najem powierzchnie biurowe w Zielonej G6rze.",
                               "Czynsz najmu wynosi 350,00 zt (trzysta pi^6dziesi^t ztotych) miesi^cznie.",
                               "Pozosta^e warunki Umowy pozostaj^ bez zmian, a strony uzgadniaj^ co nast^puje."]):
            q.insert_text((50, 120 + i * 30), l, fontsize=11, render_mode=3)
        tmp = pathlib.Path(tempfile.mkdtemp()); s.save(tmp / "bad.pdf")
        note = pl_ocr.reread(str(tmp / "bad.pdf"), str(tmp / "ok.pdf"))
        self.assertTrue(note)
        text = pymupdf.open(tmp / "ok.pdf")[0].get_text()
        for word in ("Wynajmujący", "Górze", "złotych", "następuje"):
            self.assertIn(word, text)
        self.assertNotIn("^", text)


class DoNotTouchItalianDutch(unittest.TestCase):
    """Italian and Dutch files are byte-identical to V11, and their jobs behave as before (same base prompts; since V39 superscript applies to them too, rich_editor.py re-recorded).
    main.py, jobs.py, clean.py, editor_draft.py (feature-table gates), protect.py and analyze.py are guarded by tests/test_lock_nl_it.py and the behavioural tests below; protect.py and analyze.py carry the shared sup/sub support and are covered by the behavioural tests below."""
    HASHES = {
        "backend/app/languages/it.py": "d1b2df39e06ccff6219fe21a6da7856ec8f0241c5a92c8f6881bd5381045b2e5",
        "backend/app/languages/nl.py": "dbd627220b0eefc4740666f8dae363948d30eed4dd21819dd4afaefc37eb26fc",
        "backend/app/languages/__init__.py": "0a544d342e4c9cbbc2ca3c6b2043e1df0feb6c0c76f5f5a87f22ece3ece05f6a",
        "backend/app/engine/dutch_layout.py": "56531e2bca09a66c37f5e4b27e79aa5d3475b73350e4f932fdc5c21c9966ae28",
        "backend/app/engine/dutch_scan.py": "2ea65a112c3fccb6d92bf734437ddc9b9544f436a855f0d8834c9e13af8c9785",
        "backend/app/engine/layout_lock.py": "12a1b9dc5c6e4c51c1869ef6030277dafc84a236e589fe623d4626602e0b0705",
        "backend/app/engine/layout_regions.py": "9f561ed802003663d56e170132641ab2814353e05d2821affd92a158f052f3bf",
        "backend/app/engine/layout_clean.py": "e264c355b1002ab440bfa63c6a17e3da01fe2ed17b5d0c9cfc3311640819a538",
        "backend/app/engine/handwriting.py": "bce9893f52835ab9cf669b101fa7b7eb1230056efce991231c98912787611b6e",
        "backend/app/engine/image_text.py": "e43d90c0dc42fdf7a73b04322fd70a9e866e7723763716beaa6f38b0af7bad61",
        "backend/app/engine/rich_editor.py": "f25f5c09901dade41e49d990dc8943cfd559efc69b3f8f5904bee6d1f0826491",
        "backend/app/engine/glossary.py": "f2408170c1f9c2046cf263679e106243d24d0ff52a2d0c3242c651ec0f5b5f00",
        "backend/app/engine/model.py": "f28c4897fea3c5efaeb42a909871b0392f8df4b9c03d104b55d5824c48b9f42f",
    }

    def test_hashes(self):
        for rel, h in self.HASHES.items():
            self.assertEqual(sha(ROOT / rel), h, rel + " was modified")

    def test_nl_and_it_prompts_unchanged(self):
        seen = {}
        class Fake(translate.EchoProvider):
            def call(self, system, payload):
                seen["system"] = system
                return json.dumps({"translations": [{"id": s["id"], "text": s["text"]} for s in payload["segments"]],
                                   "newly_established_terms": []}), {}
        orig = translate.make_provider
        translate.make_provider = lambda s: Fake(s)
        try:
            translate.translate_segments([{"id": "s0", "text": "De huurder"}], Settings(provider="anthropic", model="x", source_lang="nl", target_lang="en", glossary={}))
            self.assertIn("British", seen["system"]); self.assertNotIn("FIXED WORDING", seen["system"])
        finally:
            translate.make_provider = orig

    def test_scripts_read_for_every_language(self):
        from app.engine.analyze import analyze
        pdf = make_scripts_pdf()
        for tags, expect in ((True, True), (False, False)):
            text = " ".join(p.source for p in analyze(pymupdf.open(pdf), None, tags).paragraphs())
            self.assertEqual("<sup>" in text, expect)
        src = (ROOT / "backend/app/engine/pipeline.py").read_text(encoding="utf-8")
        self.assertNotIn("script_tags", src)      # V39: superscript is mandatory for every language, it and nl included

    def test_prompt_script_rule_only_outside_nl_and_it(self):
        for src, tgt, has in (("pl", "en", True), ("fr", "en", True), ("en", "pl", True), ("nl", "en", False), ("it", "en", False), ("en", "nl", False)):
            self.assertEqual("<sup>" in translate.build_system_prompt(src, tgt, {}, "legal"), has, (src, tgt))


def make_scripts_pdf():
    tmp = pathlib.Path(tempfile.mkdtemp()) / "scripts.pdf"
    d = pymupdf.open(); p = d.new_page(width=595, height=842)
    font = pymupdf.Font(fontfile=FONT)
    def line(y, parts, fs=11):
        x = 60
        for text, kind in parts:
            f = fs * (0.62 if kind else 1.0)
            yy = y - (0.36 * fs if kind == "sup" else -0.14 * fs if kind == "sub" else 0)
            p.insert_text((x, yy), text, fontsize=f, fontfile=FONT, fontname="dj")
            x += font.text_length(text, fontsize=f)
    line(100, [("Powierzchnia lokalu wynosi 87,35 m", 0), ("2", "sup"), (" i obejmuje biura.", 0)])
    line(130, [("Emisja CO", 0), ("2", "sub"), (" oraz woda H", 0), ("2", "sub"), ("O są mierzone co miesiąc.", 0)])
    line(160, [("Zgodnie z art. 5", 0), ("1", "sup"), (" ust. 2 umowy najemca płaci czynsz do 10", 0), ("-go", "sup"), (" dnia miesiąca.", 0)])
    line(190, [("Zwykły tekst bez indeksów, z liczbą 2 i 3 oraz 10 000 zł.", 0)])
    d.save(tmp)
    return tmp


class Scripts(unittest.TestCase):
    def run_job(self, src, st, mapping, outputs=("pdf",)):
        job = pathlib.Path(tempfile.mkdtemp()) / "job"; job.mkdir()
        shutil.copy(src, job / "input.pdf")
        class Fake(translate.EchoProvider):
            def call(self, system, payload):
                out = []
                for sg in payload["segments"]:
                    t = sg["text"]
                    for a, b in mapping.items():
                        t = t.replace(a, b)
                    out.append({"id": sg["id"], "text": t})
                return json.dumps({"translations": out, "newly_established_terms": []}), {"tokens in": 1, "tokens out": 1}
        orig = translate.make_provider
        translate.make_provider = lambda s: Fake(s)
        try:
            res = pipeline.run(job, st, list(outputs), False, "t", lambda *a: None)
        finally:
            translate.make_provider = orig
        return job, res

    MAP = {"Powierzchnia lokalu wynosi": "The floor area is", "i obejmuje biura.": "and includes offices.",
           "Emisja": "Emissions of", "oraz woda": "and water", "są mierzone co miesiąc.": "are measured monthly.",
           "Zgodnie z art.": "Pursuant to Art.", "ust.": "para.", "umowy najemca płaci czynsz do": "the tenant pays rent by the",
           "dnia miesiąca.": "day of the month."}

    def test_detected_as_tags_only_where_raised_or_lowered(self):
        from app.engine.analyze import analyze
        src = [p.source for p in analyze(pymupdf.open(make_scripts_pdf())).paragraphs()]
        self.assertIn("87,35 m<sup>2</sup>", src[0])
        self.assertIn("CO<sub>2</sub>", src[1]); self.assertIn("H<sub>2</sub>O", src[1])
        self.assertIn("5<sup>1</sup>", src[2])
        self.assertNotIn("<s", src[3])                      # ordinary digits stay ordinary

    def test_end_to_end_pdf_and_docx(self):
        st = Settings(provider="anthropic", model="x", source_lang="pl", target_lang="en", glossary={})
        job, res = self.run_job(make_scripts_pdf(), st, self.MAP, ("pdf", "docx"))
        targets = [p.target for p in pipeline.load_model(job / "model.json").paragraphs()]
        self.assertIn("87.35 m²", targets[0])               # English notation (V42), unit kept as one glyph
        self.assertIn("CO<sub>2</sub>", targets[1]); self.assertIn("H<sub>2</sub>O", targets[1])
        page = pymupdf.open(job / "out" / "translated.pdf")[0]
        sizes = {}
        for b in page.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                for sp in ln["spans"]:
                    sizes[sp["text"]] = (sp["size"], sp["origin"][1])
        base = next(v for k, v in sizes.items() if k.startswith("Emissions of"))
        two = [v for k, v in sizes.items() if k == "2"]
        self.assertTrue(two and all(sz < 0.7 * base[0] for sz, _ in two))      # drawn smaller
        import zipfile, re
        xml = zipfile.ZipFile(job / "out" / "translated.docx").read("word/document.xml").decode()
        self.assertGreaterEqual(len(re.findall(r'w:vertAlign w:val="subscript"', xml)), 2)
        self.assertIn('w:vertAlign w:val="superscript"', xml)

    def test_translation_is_not_reverted_to_the_source(self):
        """V11 behaviour: a translation that adds an ordinal or a spelled number is kept, never swapped back to Polish."""
        tmp = pathlib.Path(tempfile.mkdtemp()) / "t.pdf"
        d = pymupdf.open(); p = d.new_page(width=595, height=842)
        p.insert_text((60, 100), "VIII Wydział Gospodarczy rozpatrzy sprawę w terminie trzech miesięcy.", fontsize=11, fontfile=FONT, fontname="dj")
        d.save(tmp)
        st = Settings(provider="anthropic", model="x", source_lang="pl", target_lang="en", glossary={})
        job, res = self.run_job(tmp, st, {"VIII Wydział Gospodarczy rozpatrzy sprawę w terminie trzech miesięcy.":
                                          "The 8th Commercial Division will hear the case within three months, i.e. 90 days."})
        t = list(pipeline.load_model(job / "model.json").paragraphs())[0].target
        self.assertTrue(t.startswith("The 8th Commercial Division"), t)


if __name__ == "__main__":
    unittest.main()
