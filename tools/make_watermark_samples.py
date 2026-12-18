"""Build synthetic PDFs with every watermark type (and legitimate look-alikes that must survive).
Usage: python tools/make_watermark_samples.py OUT_DIR"""
import sys, pathlib, io, os
FONT = next((f for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf") if os.path.exists(f)), None)
FK = dict(fontname="pf", fontfile=FONT) if FONT else dict(fontname="helv")
import numpy as np, cv2, pymupdf

BODY = ["§ 1. Wynajmujący oddaje Najemcy w najem powierzchnie biurowe o łącznej powierzchni 87,35 m2.",
        "§ 2. Czynsz najmu wynosi 350,00 zł (trzysta pięćdziesiąt złotych) miesięcznie.",
        "§ 3. Pozostałe warunki Umowy pozostają bez zmian.",
        "Aneks sporządzono w dwóch jednobrzmiących egzemplarzach."]

def body(page, y0=150):
    for i, line in enumerate(BODY):
        page.insert_text((60, y0 + i * 40), line, fontsize=11, **FK)
    page.insert_text((60, 800), "Strona 1 z 2  -  Aneks nr 1", fontsize=8, color=(.45, .45, .45), **FK)   # legit light-gray footer
    page.draw_rect(pymupdf.Rect(0, 0, 595, 70), color=None, fill=(.1, .2, .45))
    page.insert_text((60, 45), "ANEKS DO UMOWY NAJMU", fontsize=20, color=(1, 1, 1), **FK)              # legit white-on-dark title
    page.draw_rect(pymupdf.Rect(60, 350, 535, 380), color=(0, 0, 0), fill=(.9, .9, .9))              # legit gray table cell
    page.insert_text((70, 370), "Tabela: powierzchnia / czynsz", fontsize=10, **FK)
    logo = np.zeros((60, 120, 3), np.uint8); logo[:] = (30, 90, 200); cv2.putText(logo, "ACME", (8, 40), 0, 1.0, (255, 255, 255), 2)
    page.insert_image(pymupdf.Rect(430, 90, 550, 150), stream=cv2.imencode(".png", logo)[1].tobytes())  # legit opaque logo

def wm_png():
    img = np.zeros((300, 600, 4), np.uint8)
    cv2.putText(img, "COPY", (40, 200), cv2.FONT_HERSHEY_SIMPLEX, 5, (120, 120, 120, 255), 14)
    img[..., 3] = np.where(img[..., :3].sum(axis=2) > 0, 110, 0)
    return cv2.imencode(".png", img)[1].tobytes()

def make(out):
    out = pathlib.Path(out); out.mkdir(parents=True, exist_ok=True)
    # 1 diagonal native text, light gray
    d = pymupdf.open(); p = d.new_page(); body(p)
    p.insert_text((90, 650), "CONFIDENTIAL", fontsize=80, color=(.8, .8, .8), morph=(pymupdf.Point(90, 650), pymupdf.Matrix(45)))
    d.save(out / "wm_diagonal_text.pdf")
    # 2 transparent horizontal text
    d = pymupdf.open(); p = d.new_page(); body(p)
    p.insert_text((60, 500), "DRAFT", fontsize=120, color=(1, 0, 0), fill_opacity=0.15)
    d.save(out / "wm_transparent_text.pdf")
    # 3 transparent rotated image
    d = pymupdf.open(); p = d.new_page(); body(p)
    p.insert_image(pymupdf.Rect(60, 400, 540, 650), stream=wm_png(), rotate=0, overlay=True)
    d.save(out / "wm_image_alpha.pdf")
    # 4 watermark overlaid as a shared form XObject on every page (+ tiled)
    wmd = pymupdf.open(); wp = wmd.new_page(); wp.insert_text((80, 600), "CONFIDENTIAL", fontsize=70, color=(.75, .75, .75), morph=(pymupdf.Point(80, 600), pymupdf.Matrix(40)))
    d = pymupdf.open()
    for _ in range(2):
        p = d.new_page(); body(p)
        p.show_pdf_page(p.rect, wmd, 0)
    d.save(out / "wm_form_overlay.pdf")
    # 5 scanned page with baked-in gray diagonal watermark + invisible OCR text layer
    s = pymupdf.open(); p = s.new_page(); body(p)
    pix = p.get_pixmap(dpi=200); arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[..., :3].copy()
    layer = np.full(arr.shape, 255, np.uint8)
    M = cv2.getRotationMatrix2D((arr.shape[1] // 2, arr.shape[0] // 2), 45, 1)
    cv2.putText(layer, "CONFIDENTIAL", (180, arr.shape[0] // 2 + 60), cv2.FONT_HERSHEY_SIMPLEX, 6.0, (205, 205, 205), 28)
    layer = cv2.warpAffine(layer, M, (arr.shape[1], arr.shape[0]), borderValue=(255, 255, 255))
    arr = np.minimum(arr, layer)
    d = pymupdf.open(); q = d.new_page()
    q.insert_image(q.rect, stream=cv2.imencode(".png", cv2.cvtColor(arr, cv2.COLOR_RGB2BGR))[1].tobytes())
    for i, line in enumerate(BODY):
        q.insert_text((60, 150 + i * 40), line, fontsize=11, render_mode=3)
    q.insert_text((150, 560), "CONFIDENTIAL", fontsize=60, render_mode=3)
    d.save(out / "wm_scanned.pdf")
    # 6 clean document, nothing to remove
    d = pymupdf.open(); p = d.new_page(); body(p); d.save(out / "clean_no_watermark.pdf")

if __name__ == "__main__":
    make(sys.argv[1])
