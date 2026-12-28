"""LOCK of French, Italian, Polish, Dutch, Swedish and Turkish (V47), Russian (V51) and Arabic (V60), to and from English.

Records, for each of the 16 directions, the complete instructions sent to the AI and everything the program makes from a
digital and a scanned sample page with a stand-in AI: texts, positions, flags, warnings, PDF pixels and Word content.
tests/test_lock_languages.py compares every run with tests/golden/language_lock.json.

Re-record ONLY when the user asks to change one of these languages, or asks for a change to all languages:
    python tools/language_lock.py            Say so in the release notes and look at what changed first.
To lock one more language, add it below and record only what is new; everything already recorded stays as it is:
    python tools/language_lock.py --add
Record in a clean copy of the last commit, so that unfinished work in the folder is not recorded."""
import hashlib, json, os, pathlib, shutil, sys, tempfile, zipfile
from unittest import mock

import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
GOLD = ROOT / "tests" / "golden" / "language_lock.json"
ARIAL = "C:/Windows/Fonts/arial.ttf"

LOCKED = ("fr", "it", "nl", "pl", "sv", "tr", "ru", "ar")
PAIRS = [f"{x}>en" for x in LOCKED] + [f"en>{x}" for x in LOCKED]
# the languages' own files, and the engine files that exist for one of them
FILES = [f"languages/{x}.py" for x in LOCKED] + [f"engine/{x}.py" for x in (
    "doc_fixes", "dutch_layout", "dutch_scan", "handwriting", "layout_lock", "pl_layout", "pl_ocr", "stamps", "sv_layout",
    "tr_layout", "tr_ocr", "tr_repair", "tr_words", "ru_layout", "ru_ocr",
    "ar_glyphs", "ar_inplace", "ar_layout", "ar_scan", "ar_text", "ar_textfix")] + ["engine/ar_form_digits.npz"]

TEXT = {
    "fr": ["CONTRAT DE BAIL", "Le locataire paie un loyer de 1 234,56 € le 1er janvier 2026.", "La surface est de 87,35 m² au 2e étage.",
           "Le bailleur corrige les défauts sous 14 jours, article 4.1.2.", "Dépôt de garantie : 28 000,00 $ (10 %)"],
    "it": ["CONTRATTO DI LOCAZIONE", "Il conduttore paga un canone di 1.234,56 € il 1° gennaio 2026.", "La superficie è di 87,35 mq al 2° piano.",
           "Il locatore ripara i difetti entro 14 giorni, articolo 4.1.2.", "Deposito cauzionale: € 28.000,00 (10 %)"],
    "nl": ["HUUROVEREENKOMST", "De huurder betaalt een huur van € 1.234,56 op 1 januari 2026.", "De oppervlakte is 87,35 m² op de 2e verdieping.",
           "De verhuurder herstelt gebreken binnen 14 dagen, artikel 4.1.2.", "Waarborgsom: € 28.000,00 (10%)"],
    "pl": ["UMOWA NAJMU", "Najemca płaci czynsz w wysokości 1 234,56 zł dnia 1 stycznia 2026 r.", "Powierzchnia wynosi 87,35 m² na 2. piętrze.",
           "Wynajmujący usuwa wady w terminie 14 dni, § 4.1.2.", "Kaucja: 28 000,00 zł (10%)"],
    "sv": ["HYRESAVTAL", "Hyresgästen betalar en hyra om 1 234,56 kr den 1 januari 2026.", "Ytan är 87,35 kvm på 2:a våningen.",
           "Hyresvärden avhjälper fel inom 14 dagar, punkt 4.1.2.", "Deposition: 28 000 kr (10 %)"],
    "tr": ["KİRA SÖZLEŞMESİ", "Kiracı 01.01.2026 tarihinde 1.234,56 TL kira öder.", "Alan 2. katta 87,35 m²'dir.",
           "Kiraya veren kusurları 14 gün içinde giderir, madde 4.1.2.", "Depozito: 28.000,00 TL (%10)"],
    "ru": ["ДОГОВОР АРЕНДЫ", "Арендатор платит арендную плату 25 700,50 руб. до 01.02.2026.", "Площадь помещения 87,35 кв. м на 2 этаже.",
           "Арендодатель устраняет недостатки в течение 14 дней, пункт 4.1.2.", "Обеспечительный платеж: 28 000,00 руб. (10 %)"],
    "ar": ["عقد إيجار", "يدفع المستأجر إيجارا قدره 25,700.50 ريال قبل تاريخ 2026/02/01.", "مساحة الوحدة 87.35 متر مربع في الطابق 2.",
           "يلتزم المؤجر بإصلاح العيوب خلال 14 يوما، المادة 4.1.2.", "مبلغ الضمان: 28,000.00 ريال (10%)"],
    "en": ["LEASE AGREEMENT", "The tenant pays a rent of $1,234.56 on January 1, 2026.", "The area is 87.35 m² on the 2nd floor.",
           "The landlord remedies defects within 14 days, clause 4.1.2.", "Security deposit: $28,000.00 (10%)"],
}


def sample_ar(path, scan):
    """Right to left with joined letters. The scan is a picture only: it is read with the Arabic text recognition."""
    d = pymupdf.open(); p = d.new_page(width=595, height=842)
    css = "@font-face{font-family:X;src:url(arial.ttf)} body{font-family:X;margin:0} p{margin:0}"
    for i, t in enumerate(TEXT["ar"]):
        p.insert_htmlbox(pymupdf.Rect(60, 95 + 50 * i, 535, 125 + 50 * i), f'<p dir="rtl" style="font-size:{14 if i == 0 else 11}pt">{t}</p>',
                         css=css, archive=pymupdf.Archive(os.path.dirname(ARIAL)))
    p.draw_rect(pymupdf.Rect(175, 290, 540, 318), color=(0, 0, 0), width=0.7)
    if scan:
        pix = p.get_pixmap(dpi=150, alpha=False)
        d = pymupdf.open(); q = d.new_page(width=595, height=842)
        q.insert_image(q.rect, stream=pix.tobytes("png"))
    d.save(path)


def ready(name: str) -> bool:
    """Arabic scans need the private ocr_ar folder, which is not in git."""
    from app.engine import ar_scan
    return name != "ar>en scan" or bool(ar_scan.find())


def sample(path, lang, scan):
    if lang == "ar":
        return sample_ar(path, scan)
    d = pymupdf.open(); p = d.new_page(width=595, height=842)
    p.insert_font("ar", fontfile=ARIAL)
    for i, t in enumerate(TEXT[lang]):
        p.insert_text((60, 110 + 50 * i), t, fontsize=14 if i == 0 else 11, fontname="ar")
    p.draw_rect(pymupdf.Rect(55, 292, 420, 318), color=(0, 0, 0), width=0.7)
    if scan:                                             # the page as a picture, with the text as an invisible layer
        pix = p.get_pixmap(dpi=150, alpha=False)
        out = pymupdf.open(); q = out.new_page(width=595, height=842)
        q.insert_image(q.rect, stream=pix.tobytes("png")); q.insert_font("ar", fontfile=ARIAL)
        for i, t in enumerate(TEXT[lang]):
            q.insert_text((60, 110 + 50 * i), t, fontsize=14 if i == 0 else 11, fontname="ar", render_mode=3)
        d = out
    d.save(path)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:20]


def files() -> dict:
    return {f: sha((ROOT / "backend/app" / f).read_bytes().replace(b"\r\n", b"\n")) for f in FILES}


def run(pair: str, scan: bool) -> dict:
    """The whole program on one sample. Tesseract is switched off, so installing it does not disturb the lock
    (except for Arabic scans, which cannot be read without it)."""
    from app.engine import ar_scan, pipeline, pl_ocr, ru_ocr, tr_ocr, translate
    src, tgt = pair.split(">")
    system = []
    mark = "نص " if tgt == "ar" else "Zz "              # Arabic words, so that the page is set from right to left

    class StandIn(translate.EchoProvider):
        def call(self, prompt, payload):
            system.append(prompt)
            return json.dumps({"translations": [{"id": s["id"], "text": mark + s["text"]} for s in payload["segments"]],
                               "newly_established_terms": []}), {}

    arabic_reader = ar_scan.find()
    folder = pathlib.Path(tempfile.mkdtemp()); job = folder / "job"; job.mkdir()
    try:
        sample(job / "input.pdf", src, scan)
        with mock.patch.object(translate, "make_provider", lambda s: StandIn(s)), \
                mock.patch.dict(os.environ, {"TESSERACT_CMD": str(folder / "none.exe")}), \
                mock.patch.object(pl_ocr, "_candidates", lambda: []), mock.patch.object(tr_ocr, "_candidates", lambda: []), \
                mock.patch.object(ru_ocr, "find", lambda: None), mock.patch.object(ar_scan, "find", lambda: arabic_reader):
            try:
                res = pipeline.run(job, translate.Settings(provider="anthropic", model="x", source_lang=src, target_lang=tgt,
                                                           glossary={}), ["pdf", "docx"], True, "t", lambda *a: None)
            except ValueError as e:                      # Italian scans stop without Tesseract, and must go on doing so
                return {"stops": str(e)}
        blocks = [[p.id, [round(v, 1) for v in p.bbox], p.source, p.target, list(p.flags), p.family, p.size]
                  for p in pipeline.load_model(job / "model.json").paragraphs()]
        with pymupdf.open(job / "out/translated.pdf") as d:
            pixels = [sha(p.get_pixmap(dpi=100, alpha=False).samples) for p in d]
        word = sha(zipfile.ZipFile(job / "out/translated.docx").read("word/document.xml"))
        return {"instructions": sorted({sha(s.encode()) for s in system}), "blocks": blocks,
                "warnings": sorted(w["type"] for w in res["warnings"]), "pdf": pixels, "word": word}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def record(skip=()) -> dict:
    from concurrent.futures import ProcessPoolExecutor
    names = [(pair, scan) for pair in PAIRS for scan in (False, True)
             if f"{pair} {'scan' if scan else 'digital'}" not in skip]
    with ProcessPoolExecutor(3) as pool:
        got = list(pool.map(run, *zip(*names)))
    return {"files": files(), "runs": {f"{p} {'scan' if s else 'digital'}": r for (p, s), r in zip(names, got)}}


if __name__ == "__main__":
    if set(sys.argv[1:]) - {"--add"}:                    # a mistyped option must never record everything again
        sys.exit(__doc__)
    if "--add" in sys.argv:
        if not ready("ar>en scan"):
            sys.exit("ocr_ar is missing: the Arabic scan cannot be recorded")
        old = json.loads(GOLD.read_text(encoding="utf-8"))
        new = record(skip=old["runs"])
        new = {k: {**new[k], **old[k]} for k in ("files", "runs")}       # what is already locked wins
    else:
        new = record()
    GOLD.write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
    print("recorded", GOLD)
