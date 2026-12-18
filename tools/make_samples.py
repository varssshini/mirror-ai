"""Generate sample French lease PDFs for testing.

Creates in ./samples:
  bail_habitation_digital.pdf   - a born-digital PDF (real text, vector table lines)
  bail_habitation_scanned.pdf   - the same document as a scanned image + invisible
                                  OCR text layer (what an OCR tool such as ocrmypdf outputs)

Run:  .venv/Scripts/python tools/make_samples.py
"""
from __future__ import annotations

import random
from pathlib import Path

import cv2
import numpy as np
import pymupdf

OUT = Path(__file__).resolve().parent.parent / "samples"

CSS = """
* { font-family: serif; }
body { font-size: 10.5pt; color: #111; }
h1 { font-size: 16pt; text-align: center; font-weight: bold; margin: 0 0 4pt 0; }
h2 { font-size: 11.5pt; font-weight: bold; margin: 12pt 0 4pt 0; }
p { text-align: justify; margin: 0 0 6pt 0; line-height: 1.3; }
.center { text-align: center; }
.small { font-size: 9pt; color: #333; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0 8pt 0; }
td, th { border: 0.8pt solid #222; padding: 4pt 6pt; font-size: 10pt; vertical-align: top; }
th { font-weight: bold; background: #e6e6e6; text-align: left; }
td.num { text-align: right; }
"""

PAGE1 = """
<h1>CONTRAT DE BAIL D'HABITATION</h1>
<p class="center small">Logement nu soumis à la loi n° 89-462 du 6 juillet 1989</p>

<h2>I. DÉSIGNATION DES PARTIES</h2>
<p>Le présent contrat est conclu entre les soussignés :</p>
<p><b>Le Bailleur :</b> M. Jean-Pierre DURAND, demeurant au 14 rue des Lilas, 69003 Lyon, ci-après dénommé « le bailleur ».</p>
<p><b>Le Preneur :</b> Nom : ______________________ Prénom : ______________________, né(e) le ____/____/________ à ______________________, ci-après dénommé « le locataire ».</p>

<h2>II. OBJET DU CONTRAT</h2>
<p>Le présent contrat a pour objet la location d'un logement ainsi déterminé : appartement de type T3 d'une surface habitable de 68,50 m², situé au 2e étage du bâtiment B, 27 avenue Jean Jaurès, 69007 Lyon. Le logement comprend une entrée, un séjour, deux chambres, une cuisine équipée, une salle d'eau et un WC séparé.</p>
<p>Le locataire déclare avoir visité les lieux et les accepter dans l'état où ils se trouvent au jour de l'entrée en jouissance, tel que décrit dans l'état des lieux annexé au présent contrat.</p>

<h2>III. DATE DE PRISE D'EFFET ET DURÉE DU CONTRAT</h2>
<p>Le présent bail prend effet le 1er février 2027 pour une durée de trois (3) ans. À défaut de congé délivré dans les conditions prévues par la loi, le contrat sera reconduit tacitement pour une durée identique.</p>

<h2>IV. CONDITIONS FINANCIÈRES</h2>
<table>
<tr><th>Désignation</th><th>Montant mensuel</th><th>Échéance</th></tr>
<tr><td>Loyer hors charges</td><td class="num">1 150,00 €</td><td>Le 5 de chaque mois</td></tr>
<tr><td>Provision pour charges</td><td class="num">95,00 €</td><td>Le 5 de chaque mois</td></tr>
<tr><td><b>Total mensuel</b></td><td class="num"><b>1 245,00 €</b></td><td>Payable d'avance</td></tr>
<tr><td>Dépôt de garantie</td><td class="num">1 150,00 €</td><td>À la signature du bail</td></tr>
</table>
<p>Le loyer sera révisé chaque année à la date anniversaire du contrat en fonction de la variation de l'indice de référence des loyers (IRL) publié par l'INSEE.</p>
"""

PAGE2 = """
<h2>V. OBLIGATIONS DU LOCATAIRE</h2>
<p>Le locataire est tenu des obligations principales suivantes :</p>
<p>a) payer le loyer et les charges récupérables aux termes convenus ;</p>
<p>b) user paisiblement des locaux loués suivant la destination qui leur a été donnée par le contrat de location ;</p>
<p>c) répondre des dégradations et pertes qui surviennent pendant la durée du contrat dans les locaux dont il a la jouissance exclusive, à moins qu'il ne prouve qu'elles ont eu lieu par cas de force majeure ;</p>
<p>d) prendre à sa charge l'entretien courant du logement, des équipements mentionnés au contrat et les menues réparations ;</p>
<p>e) s'assurer contre les risques locatifs et en justifier lors de la remise des clés, puis chaque année à la demande du bailleur.</p>

<h2>VI. OBLIGATIONS DU BAILLEUR</h2>
<p>Le bailleur est obligé de remettre au locataire un logement décent ne laissant pas apparaître de risques manifestes pouvant porter atteinte à la sécurité physique ou à la santé, d'assurer au locataire la jouissance paisible du logement et d'entretenir les locaux en état de servir à l'usage prévu par le contrat.</p>

<h2>VII. CLAUSE RÉSOLUTOIRE</h2>
<p>Il est expressément convenu qu'à défaut de paiement du loyer, des charges ou du dépôt de garantie aux termes convenus, et deux (2) mois après un commandement de payer demeuré infructueux, le présent bail sera résilié de plein droit si bon semble au bailleur.</p>

<h2>VIII. ANNEXES</h2>
<p>Sont annexés au présent contrat : ☐ l'état des lieux d'entrée ; ☐ le dossier de diagnostic technique ; ☐ la notice d'information ; ☐ l'attestation d'assurance du locataire.</p>

<p style="margin-top:18pt">Fait à Lyon, le ____/____/________, en deux (2) exemplaires originaux.</p>
"""


def _signature_block(page: pymupdf.Page, top: float) -> None:
    left = pymupdf.Rect(60, top, 280, top + 90)
    right = pymupdf.Rect(315, top, 535, top + 90)
    html_l = ("<p style='font-family:serif;font-size:10.5pt'><b>Le Bailleur</b><br/>"
              "Signature précédée de la mention<br/>« Lu et approuvé »</p>")
    html_r = ("<p style='font-family:serif;font-size:10.5pt'><b>Le Locataire</b><br/>"
              "Signature précédée de la mention<br/>« Lu et approuvé »</p>")
    page.insert_htmlbox(left, html_l)
    page.insert_htmlbox(right, html_r)
    page.draw_rect(pymupdf.Rect(60, top + 52, 260, top + 110), color=(0.3, 0.3, 0.3), width=0.6)
    page.draw_rect(pymupdf.Rect(315, top + 52, 515, top + 110), color=(0.3, 0.3, 0.3), width=0.6)


def _header_footer(page: pymupdf.Page, n: int, total: int) -> None:
    r = page.rect
    page.insert_htmlbox(pymupdf.Rect(50, 22, r.width - 50, 40),
                        "<p style='font-family:sans-serif;font-size:8pt;color:#555;text-align:right'>"
                        "Bail d'habitation – Réf. BH-2027-0142</p>")
    page.draw_line((50, 42), (r.width - 50, 42), color=(0.55, 0.55, 0.55), width=0.5)
    page.insert_htmlbox(pymupdf.Rect(50, r.height - 40, r.width - 50, r.height - 22),
                        f"<p style='font-family:sans-serif;font-size:8pt;color:#555;text-align:center'>"
                        f"Page {n} sur {total} – Paraphes : ______ / ______</p>")


def make_digital(path: Path) -> None:
    doc = pymupdf.open()
    for i, body in enumerate([PAGE1, PAGE2], start=1):
        page = doc.new_page(width=595, height=842)  # A4
        page.insert_htmlbox(pymupdf.Rect(60, 58, 535, 790), body, css=CSS)
        if i == 2:
            _signature_block(page, 640)
        _header_footer(page, i, 2)
    doc.set_metadata({"title": "Contrat de bail d'habitation (exemple)", "author": "Sample generator"})
    doc.save(path, garbage=3, deflate=True)


def make_scanned(src: Path, path: Path, dpi: int = 200) -> None:
    """Rasterise each page like a scanner and add an invisible OCR text layer."""
    rng = random.Random(7)
    src_doc = pymupdf.open(src)
    out = pymupdf.open()
    for spage in src_doc:
        pix = spage.get_pixmap(dpi=dpi)
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].copy()
        # paper tint + noise + slight blur = "scanned" look
        img = (img.astype(np.float32) * np.array([0.97, 0.96, 0.92])).clip(0, 255)
        noise = np.random.default_rng(rng.randint(0, 1000)).normal(0, 6, img.shape)
        img = (img + noise).clip(0, 255).astype(np.uint8)
        img = cv2.GaussianBlur(img, (3, 3), 0.6)
        ok, jpg = cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 82])
        page = out.new_page(width=spage.rect.width, height=spage.rect.height)
        page.insert_image(page.rect, stream=jpg.tobytes())

        # invisible OCR layer, word by word, stretched to the word's box (like ocrmypdf/tesseract)
        font = pymupdf.Font("notos")
        tw = pymupdf.TextWriter(page.rect)
        for x0, y0, x1, y1, word, *_ in spage.get_text("words"):
            h = y1 - y0
            fs = h * 0.82
            w = font.text_length(word, fontsize=fs) or 1
            sx = (x1 - x0) / w
            tw.append((x0, y1 - h * 0.22), word, font=font, fontsize=fs)
            tw.write_text(page, render_mode=3, morph=(pymupdf.Point(x0, y1), pymupdf.Matrix(sx, 1)))
            tw = pymupdf.TextWriter(page.rect)
    out.set_metadata({"title": "Contrat de bail (scan + OCR)", "producer": "sample OCR"})
    out.save(path, garbage=3, deflate=True)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    digital = OUT / "bail_habitation_digital.pdf"
    scanned = OUT / "bail_habitation_scanned.pdf"
    make_digital(digital)
    make_scanned(digital, scanned)
    for p in (digital, scanned):
        d = pymupdf.open(p)
        print(p.name, d.page_count, "pages,", sum(len(pg.get_text("words")) for pg in d), "words")
