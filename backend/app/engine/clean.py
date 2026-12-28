"""Stage 4 - remove the original text while keeping everything else.

Digital pages: the text objects are removed with redactions that leave images and
vector graphics (table borders, shading, logos) untouched.
Scanned pages: the text pixels under each OCR line are erased (inpainted) on the
scan image, while table lines detected earlier are protected.

The result is one 'clean.pdf' whose pages are the backgrounds for the translated
PDF and for the Word export."""
from __future__ import annotations

import os
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import pymupdf

from .analyze import SCAN_DPI, page_image, rules_mask_from_image
from .model import DocModel, retyped


WORKERS = 2 if (os.cpu_count() or 1) >= 4 else 1        # scanned pages cleaned at once: a third saved no time, only cost memory


def _clean_scan(img: np.ndarray, page_width: float, pm, retype_all: bool = False, dutch: bool = False) -> bytes:
    """Only pictures and numbers in here, never the PDF library: it runs on several threads at once (V53)."""
    s = img.shape[1] / page_width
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


def _cleaned_scans(src, model: DocModel, reuse, dutch: bool):
    """The cleaned pictures of the scanned pages, in page order. The pages are drawn here, on the caller's thread,
    because PyMuPDF must not be used by two threads; at most WORKERS pages are in memory (V53)."""
    todo = [pm for i, pm in enumerate(model.pages) if i not in reuse and pm.kind not in ("digital", "image_only")]
    with ThreadPoolExecutor(WORKERS, thread_name_prefix="clean") as pool:
        waiting: deque = deque()
        for pm in todo:
            if len(waiting) >= WORKERS:
                yield waiting.popleft().result()
            sp = src[pm.number]
            if sp.rotation:
                sp.remove_rotation()
            worker, dpi = _clean_scan, 300 if dutch else SCAN_DPI
            if model.source_lang == "ar":                # Arabic only (V55): letters of any colour on any colour
                from .ar_scan import clean as worker
                dpi = 200
            waiting.append(pool.submit(worker, page_image(sp, dpi), sp.rect.width, pm,
                                       model.retype_all, dutch))
        while waiting:
            yield waiting.popleft().result()


def _erase_inputs(pm, retype_all: bool) -> str:
    """Everything that decides what is erased on a page. The translated wording is not part of it: a corrected word
    changes what is typeset on top of the cleaned page, not the cleaned page itself."""
    return repr((pm.kind, pm.width, pm.height, retype_all, pm.rules, pm.cells, pm.protected,
                 [(p.id, retyped(p, pm.kind, retype_all), p.source, list(p.bbox), p.lines, p.cell, p.size)
                  for p in pm.paragraphs if p.lines or p.source]))   # a block added in the editor erases nothing


def unchanged_pages(before: DocModel, after: DocModel) -> set[int]:
    """Indices of the pages whose cleaned background is the same for both models (V41)."""
    if len(before.pages) != len(after.pages):
        return set()
    return {i for i, (a, b) in enumerate(zip(before.pages, after.pages))
            if _erase_inputs(a, before.retype_all) == _erase_inputs(b, after.retype_all)}


def make_clean(src_path: str, model: DocModel, out_path: str, progress=None,
               previous: str | None = None, reuse: set[int] = frozenset()) -> None:
    """Write the cleaned backgrounds. Pages listed in `reuse` are copied, without re-encoding, from the earlier
    clean.pdf `previous` (which may be the same file as out_path) instead of being cleaned again."""
    old = None
    if previous and reuse and Path(previous).exists():
        data = Path(previous).read_bytes()
        old = pymupdf.open("pdf", data)
        if old.page_count != len(model.pages):
            old = None
        elif set(range(len(model.pages))) <= set(reuse):          # nothing to clean at all
            Path(out_path).write_bytes(data)
            return
    if old is None:
        reuse = frozenset()
    from ..languages.features import advanced
    dutch = advanced(model.source_lang, model.target_lang)
    src = pymupdf.open(src_path)
    red = pymupdf.open(src_path)  # copy we redact in place (digital pages)
    for i, pm in enumerate(model.pages):
        if pm.kind != "digital" or i in reuse:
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
    scans = _cleaned_scans(src, model, reuse, dutch)
    for i, pm in enumerate(model.pages):
        if i in reuse:
            out.insert_pdf(old, from_page=i, to_page=i)
        elif pm.kind == "digital" or pm.kind == "image_only":
            out.insert_pdf(red if pm.kind == "digital" else src, from_page=pm.number, to_page=pm.number)
        else:
            page = out.new_page(width=pm.width, height=pm.height)
            page.insert_image(page.rect, stream=next(scans))
        if progress:
            progress(pm.number + 1, len(model.pages))
    out.save(out_path, garbage=3, deflate=True)
