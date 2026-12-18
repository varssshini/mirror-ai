"""Deterministic Dutch / Italian fixtures and a snapshot of what the pipeline produces for them.
Used to LOCK behaviour: tests/test_lock_nl_it.py compares a fresh run with tests/golden/*.json."""
import hashlib, json, pathlib, shutil, sys, tempfile

import cv2
import numpy as np
import pymupdf

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

TEXT = {
    "nl": ["HUUROVEREENKOMST", "Partijen komen het volgende overeen.",
           "De huurder betaalt maandelijks een huur van 1.234,56 euro aan de verhuurder.",
           "De verhuurder onderhoudt het gehuurde en vergoedt gebreken binnen 14 dagen.",
           "Artikel 4.1.2 blijft ongewijzigd."],
    "it": ["CONTRATTO DI LOCAZIONE", "Le parti convengono quanto segue.",
           "Il conduttore paga mensilmente un canone di 1.234,56 euro al locatore.",
           "Il locatore provvede alla manutenzione dell'immobile entro 14 giorni.",
           "Il presente articolo 4.1.2 resta invariato."],
    "fr": ["CONTRAT DE BAIL", "Les parties conviennent de ce qui suit.",
           "Le locataire paie mensuellement un loyer de 1.234,56 euros au bailleur.",
           "Le bailleur entretient le logement et corrige les défauts sous 14 jours.",
           "L'article 4.1.2 reste inchangé."],
    "pl": ["UMOWA NAJMU", "Strony uzgadniaja co nastepuje.",
           "Najemca placi miesiecznie czynsz w wysokosci 1.234,56 zl na rzecz wynajmujacego.",
           "Wynajmujacy utrzymuje przedmiot najmu i usuwa wady w terminie 14 dni.",
           "Paragraf 4.1.2 pozostaje bez zmian."],
    "en": ["LEASE AGREEMENT", "The parties agree as follows.",
           "The tenant pays a monthly rent of 1,234.56 euro to the landlord.",
           "The landlord maintains the premises and remedies defects within 14 days.",
           "Article 4.1.2 remains unchanged."],
}
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
Y = [90, 140, 190, 240, 290]


def digital(path, lang):
    d = pymupdf.open(); p = d.new_page(width=595, height=842)
    p.draw_rect(pymupdf.Rect(0, 0, 595, 60), color=None, fill=(0.85, 0.9, 1))
    p.insert_text((40, 30), "Voorbeeld Vastgoed BV - Voorbeeldstraat 1 - www.example.test", fontsize=10)
    for t, y in zip(TEXT[lang], Y):
        p.insert_text((50, y + 60), t, fontsize=11 if y > 90 else 14, fontname="helv")
    p.draw_line((50, 400), (300, 400))
    d.save(path)


def scanned(path, lang):
    S = 300 / 72
    img = np.full((int(842 * S), int(595 * S), 3), 253, np.uint8)
    cv2.rectangle(img, (0, 0), (img.shape[1], int(60 * S)), (255, 235, 215), -1)
    cv2.putText(img, "Voorbeeld Vastgoed BV", (int(40 * S), int(35 * S)), cv2.FONT_HERSHEY_SIMPLEX, 2.2, (60, 60, 60), 3, cv2.LINE_AA)
    boxes = []
    for t, y in zip(TEXT[lang], Y):
        scale = 1.7 if y > 90 else 2.4
        (tw, th), base = cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
        px, py = int(50 * S), int((y + 60) * S)
        cv2.putText(img, t, (px, py), cv2.FONT_HERSHEY_SIMPLEX, scale, (25, 25, 25), 2, cv2.LINE_AA)
        boxes.append((t, px / S, (py - th) / S, (px + tw) / S, (py + base) / S))
    # blue-pen signature under the text
    pts = np.array([[int((60 + i * 6) * S), int((520 + 22 * np.sin(i / 2.0)) * S)] for i in range(30)], np.int32)
    cv2.polylines(img, [pts], False, (180, 40, 30), 4, cv2.LINE_AA)
    d = pymupdf.open(); p = d.new_page(width=595, height=842)
    p.insert_image(p.rect, stream=cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes())
    for t, x0, y0, x1, y1 in boxes:                                  # an OCR text layer, as V11 expects
        fs = (y1 - y0) * 0.8
        f = pymupdf.Font("helv")
        p.insert_text((x0, y1 - (y1 - y0) * 0.2), t, fontsize=max(4, (x1 - x0) / max(1, f.text_length(t, 1))), render_mode=3)
    d.save(path)


def make_all(folder):
    folder = pathlib.Path(folder); folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, fn, lang in (("nl_digital", digital, "nl"), ("nl_scan", scanned, "nl"), ("en_digital", digital, "en"),
                           ("it_digital", digital, "it"), ("it_scan", scanned, "it"),
                           ("fr_digital", digital, "fr"), ("fr_scan", scanned, "fr"), ("en_fr_digital", digital, "en")):
        fn(folder / f"{name}.pdf", lang); out[name] = folder / f"{name}.pdf"
    return out


MAP = {
    ("pl", "en"): {"UMOWA NAJMU": "LEASE AGREEMENT", "Strony uzgadniaja co nastepuje.": "The parties agree as follows.",
                   "Najemca placi miesiecznie czynsz w wysokosci": "The tenant pays a monthly rent of", "na rzecz wynajmujacego.": "to the landlord.",
                   "Wynajmujacy utrzymuje przedmiot najmu i usuwa wady w terminie": "The landlord maintains the premises and remedies defects within",
                   "dni.": "days.", "Paragraf": "Section", "pozostaje bez zmian.": "remains unchanged."},
    ("nl", "en"): {"HUUROVEREENKOMST": "LEASE AGREEMENT", "Partijen komen het volgende overeen.": "The parties agree as follows.",
                   "De huurder betaalt maandelijks een huur van": "The tenant pays a monthly rent of", "euro aan de verhuurder.": "euro to the landlord.",
                   "De verhuurder onderhoudt het gehuurde en vergoedt gebreken binnen": "The landlord maintains the premises and remedies defects within",
                   "dagen.": "days.", "Artikel": "Article", "blijft ongewijzigd.": "remains unchanged."},
    ("en", "nl"): {"LEASE AGREEMENT": "HUUROVEREENKOMST", "The parties agree as follows.": "Partijen komen het volgende overeen.",
                   "The tenant pays a monthly rent of": "De huurder betaalt maandelijks een huur van", "euro to the landlord.": "euro aan de verhuurder.",
                   "The landlord maintains the premises and remedies defects within": "De verhuurder onderhoudt het gehuurde en vergoedt gebreken binnen",
                   "days.": "dagen.", "Article": "Artikel", "remains unchanged.": "blijft ongewijzigd."},
    ("fr", "en"): {"CONTRAT DE BAIL": "LEASE AGREEMENT", "Les parties conviennent de ce qui suit.": "The parties agree as follows.",
                   "Le locataire paie mensuellement un loyer de": "The tenant pays a monthly rent of", "euros au bailleur.": "euros to the landlord.",
                   "Le bailleur entretient le logement et corrige les défauts sous": "The landlord maintains the premises and remedies defects within",
                   "jours.": "days.", "L'article": "Article", "reste inchangé.": "remains unchanged."},
    ("en", "fr"): {"LEASE AGREEMENT": "CONTRAT DE BAIL", "The parties agree as follows.": "Les parties conviennent de ce qui suit.",
                   "The tenant pays a monthly rent of": "Le locataire paie mensuellement un loyer de", "euro to the landlord.": "euros au bailleur.",
                   "The landlord maintains the premises and remedies defects within": "Le bailleur entretient le logement et corrige les défauts sous",
                   "days.": "jours.", "Article": "Article", "remains unchanged.": "reste inchangé."},
    ("it", "en"): {"CONTRATTO DI LOCAZIONE": "LEASE AGREEMENT", "Le parti convengono quanto segue.": "The parties agree as follows.",
                   "Il conduttore paga mensilmente un canone di": "The tenant pays a monthly rent of", "euro al locatore.": "euro to the landlord.",
                   "Il locatore provvede alla manutenzione dell'immobile entro": "The landlord maintains the premises within",
                   "giorni.": "days.", "Il presente articolo": "This article", "resta invariato.": "remains unchanged."},
}


def run_job(pdf, src, tgt, outputs=("pdf",)):
    """Run the whole pipeline with a deterministic offline provider. Returns (job_dir, result)."""
    from app.engine import translate, pipeline
    from app.engine.translate import Settings
    mapping = MAP[(src, tgt)]

    class Fake(translate.EchoProvider):
        def call(self, system, payload):
            out = []
            for s in payload["segments"]:
                t = s["text"]
                for a, b in mapping.items():
                    t = t.replace(a, b)
                out.append({"id": s["id"], "text": t})
            return json.dumps({"translations": out, "newly_established_terms": []}), {"tokens in": 1, "tokens out": 1}
    job = pathlib.Path(tempfile.mkdtemp()) / "job"; job.mkdir()
    shutil.copy(pdf, job / "input.pdf")
    orig = translate.make_provider
    translate.make_provider = lambda s: Fake(s)
    try:
        res = pipeline.run(job, Settings(provider="anthropic", model="x", source_lang=src, target_lang=tgt, glossary={}),
                           list(outputs), False, "t", lambda *a: None)
    finally:
        translate.make_provider = orig
    return job, res


def snapshot(job, res):
    """Everything about a job that must not drift: block text/position/fit, warnings and the rendered pixels."""
    from app.engine import pipeline
    paras = []
    for pm in pipeline.load_model(job / "model.json").pages:
        for p in pm.paragraphs:
            paras.append({"id": p.id, "page": pm.number, "kind": pm.kind, "bbox": [round(v, 1) for v in p.bbox],
                          "source": p.source, "target": p.target, "flags": list(p.flags), "translate": p.translate,
                          "fit": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in sorted(p.fit.items())}})
    pix = pymupdf.open(job / "out" / "translated.pdf")[0].get_pixmap(dpi=100, colorspace=pymupdf.csGRAY, alpha=False)
    stats = {k: v for k, v in res["stats"].items() if k != "seconds"}
    return {"paragraphs": paras, "warnings": sorted(w["type"] for w in res["warnings"]), "stats": stats,
            "render_md5": hashlib.md5(pix.samples).hexdigest(), "files": sorted(p.name for p in (job / "out").iterdir())}


CASES = [("nl_digital", "nl", "en"), ("nl_scan", "nl", "en"), ("en_digital", "en", "nl"),
         ("it_digital", "it", "en"), ("it_scan", "it", "en")]
FR_CASES = [("fr_digital", "fr", "en"), ("fr_scan", "fr", "en"), ("en_fr_digital", "en", "fr")]

if __name__ == "__main__":
    folder = pathlib.Path(tempfile.mkdtemp()); pdfs = make_all(folder)
    gold = ROOT / "tests" / "golden"; gold.mkdir(exist_ok=True)
    for name, src, tgt in CASES:
        job, res = run_job(pdfs[name], src, tgt)
        snap = snapshot(job, res)
        (gold / f"{name}.json").write_text(json.dumps(snap, indent=1, ensure_ascii=False), encoding="utf-8")
        print(name, len(snap["paragraphs"]), "blocks", snap["warnings"], snap["stats"].get("overflow"), snap["render_md5"][:8])
