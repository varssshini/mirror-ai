"""Stage 4 - remove the original text while keeping everything else.

Digital pages: the text objects are removed with redactions that leave images and
vector graphics (table borders, shading, logos) untouched.
Scanned pages: the text pixels under each OCR line are erased (inpainted) on the
scan image, while table lines detected earlier are protected.

The result is one 'clean.pdf' whose pages are the backgrounds for the translated
PDF and for the Word export."""
from __future__ import annotations

import cv2
import numpy as np
import pymupdf

from .analyze import SCAN_DPI, page_image, rules_mask_from_image
from .model import DocModel, retyped


def _clean_scan(page: pymupdf.Page, pm, retype_all: bool = False, dutch: bool = False) -> bytes:
    img = page_image(page, 300 if dutch else SCAN_DPI)
    s = img.shape[1] / page.rect.width
    horiz, vert = rules_mask_from_image(img)
    protect_mask = cv2.dilate(cv2.bitwise_or(horiz, vert), np.ones((3, 3), np.uint8))
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    H, W = gray.shape
    # lines inside OCR text boxes are underscores (blanks), not borders -> erase them too
    paras = [p for p in pm.paragraphs if retyped(p, pm.kind, retype_all)]
    for para in paras:
        for ln in para.lines:
            x0, y0, x1, y1 = ln["bbox"]
            protect_mask[max(0, int(y0 * s)):int(np.ceil(y1 * s)) + 2, max(0, int(x0 * s)):int(np.ceil(x1 * s))] = 0
    # ...but keep the real rules the analysis found
    for r in pm.rules:
        cv2.rectangle(protect_mask, (int(r[0] * s) - 1, int(r[1] * s) - 1), (int(np.ceil(r[2] * s)) + 1, int(np.ceil(r[3] * s)) + 1), 255, -1)
    out = img.copy()
    for para in paras:
        for ln in para.lines:
            if dutch and ln.get("words"):
                from .layout_clean import erase_words
                erase_words(out, img, ln["words"], protect_mask, s, para.cell)
                continue
            x0, y0, x1, y1 = ln["bbox"]
            pad_x, pad_y = (2.3, 1.8) if dutch else (1.5, 1.2)
            X0, Y0 = max(0, int((x0 - pad_x) * s)), max(0, int((y0 - pad_y) * s))
            X1, Y1 = min(W, int(np.ceil((x1 + pad_x) * s))), min(H, int(np.ceil((y1 + pad_y) * s)))
            if X1 <= X0 or Y1 <= Y0:
                continue
            m = 6  # context margin for inpainting
            cx0, cy0, cx1, cy1 = max(0, X0 - m), max(0, Y0 - m), min(W, X1 + m), min(H, Y1 + m)
            g = gray[cy0:cy1, cx0:cx1]
            bg = float(np.percentile(g, 80))
            ink = (g < bg - (18 if dutch else 35)).astype(np.uint8) * 255
            region = np.zeros_like(ink)
            region[Y0 - cy0:Y1 - cy0, X0 - cx0:X1 - cx0] = 255
            ink = cv2.bitwise_and(ink, region)
            ink = cv2.dilate(ink, np.ones((3, 3), np.uint8), iterations=1)
            ink[protect_mask[cy0:cy1, cx0:cx1] > 0] = 0
            if not ink.any():
                continue
            crop = out[cy0:cy1, cx0:cx1]
            out[cy0:cy1, cx0:cx1] = cv2.inpaint(crop, ink, 3, cv2.INPAINT_TELEA)
    if dutch:
        from .dutch_scan import form_ink, remove_footer_ink
        mask = cv2.bitwise_or(form_ink(img, pm), remove_footer_ink(img, pm))
        if mask.any():
            out = cv2.inpaint(out, mask, 4, cv2.INPAINT_TELEA)
        for x,y,X,Y in pm.protected:
            x,y,X,Y=max(0,int(x*s)),max(0,int(y*s)),min(W,int(np.ceil(X*s))),min(H,int(np.ceil(Y*s)))
            out[y:Y,x:X]=img[y:Y,x:X]
        # PNG avoids altering untouched pixels through JPEG recompression.
        ok, buf = cv2.imencode(".png", cv2.cvtColor(out, cv2.COLOR_RGB2BGR))
        if not ok: raise ValueError("Failed to encode cleaned scan")
        return buf.tobytes()
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(out, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return buf.tobytes()


def make_clean(src_path: str, model: DocModel, out_path: str, progress=None) -> None:
    from ..languages.features import advanced
    dutch = advanced(model.source_lang, model.target_lang)
    src = pymupdf.open(src_path)
    red = pymupdf.open(src_path)  # copy we redact in place (digital pages)
    for pm in model.pages:
        if pm.kind != "digital":
            continue
        page = red[pm.number]
        if page.rotation:
            page.remove_rotation()
        if dutch:
            # Pen marks on born-digital pages: ink annotations, freehand scribbles, signature images.
            try:
                from .handwriting import clean_digital_page
                clean_digital_page(page, pm)
            except Exception:  # noqa: BLE001 - keep the page usable if a PDF object is unusual
                import logging; logging.getLogger(__name__).exception("digital handwriting removal failed on page %s", pm.number + 1)
        for para in pm.paragraphs:
            if dutch and not retyped(para,pm.kind,model.retype_all):
                continue
            for ln in para.lines:
                x0, y0, x1, y1 = ln["bbox"]
                h = y1 - y0
                r = pymupdf.Rect(x0 - 0.5, y0 + 0.12 * h, x1 + 0.5, y1 - 0.12 * h)
                page.add_redact_annot(r, fill=False, cross_out=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        if dutch:
            image_paras = [p for p in pm.paragraphs if "-img" in p.id]
            if image_paras:  # printed words inside pictures/diagrams: erase their pixels, keep the rest
                try:
                    from .image_text import erase_image_text
                    erase_image_text(page, image_paras)
                except Exception:  # noqa: BLE001
                    import logging; logging.getLogger(__name__).exception("image text erase failed on page %s", pm.number + 1)

    out = pymupdf.open()
    for pm in model.pages:
        if pm.kind == "digital" or pm.kind == "image_only":
            out.insert_pdf(red if pm.kind == "digital" else src, from_page=pm.number, to_page=pm.number)
        else:
            sp = src[pm.number]
            if sp.rotation:
                sp.remove_rotation()
            page = out.new_page(width=pm.width, height=pm.height)
            page.insert_image(page.rect, stream=_clean_scan(sp, pm, model.retype_all, dutch))
        if progress:
            progress(pm.number + 1, len(model.pages))
    out.save(out_path, garbage=3, deflate=True)
