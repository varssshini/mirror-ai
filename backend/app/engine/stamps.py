"""Stamps on scanned pages stay exactly as in the original (Swedish, French, Turkish jobs).

Detection on the page image:
  * coloured ink (blue, violet, red, green: clearly saturated pixels, not grey or black) grouped into regions; a
    region is a stamp when it has a ring or rectangle outline. Freehand signatures (no outline) are NOT taken here:
    the existing handwriting remover decides about them, as before (French/Polish locks record that behaviour);
  * in black-and-white scans only ring-shaped stamps (round or oval outline with ink inside) are found; rectangular
    black stamps cannot be told apart from table cells and are left to the existing logic.
Each area goes to pm.protected: the handwriting remover, the image-text reader and the cleaner leave it alone, the
scan cleaner copies its pixels back from the original, and OCR text inside it is neither translated nor erased.
"""
from __future__ import annotations

import cv2
import numpy as np
import pymupdf

DPI = 100
PAD = 2.0          # pt around a detected area


def _shape(mask) -> str:
    """'ring', 'rect' or '' for the outline of one ink region (binary mask, 255 = ink)."""
    closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, hierarchy = cv2.findContours(closed, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return ""
    for i, c in enumerate(contours):
        if hierarchy[0][i][3] != -1:          # a hole, not an outline
            continue
        area = cv2.contourArea(c)
        x, y, w, h = cv2.boundingRect(c)
        if area < 0.3 * w * h or min(w, h) < 20:
            continue
        child = hierarchy[0][i][2]
        if child == -1:                       # no hole: not an outline
            continue
        hole = max(cv2.contourArea(contours[j]) for j in range(len(contours)) if hierarchy[0][j][3] == i)
        if hole < 0.35 * area:                # thick blob, not a ring
            continue
        peri = cv2.arcLength(c, True)
        poly = cv2.approxPolyDP(c, 0.02 * peri, True)
        circ = 4 * np.pi * area / max(peri * peri, 1)
        if len(poly) >= 8 and circ > 0.6:
            return "ring"
        if len(poly) == 4 and 0.2 < w / h < 5:
            return "rect"
    return ""


def find(img_rgb: np.ndarray, page_w: float) -> list[pymupdf.Rect]:
    """Stamp / signature areas (points) on one page image (RGB, any resolution)."""
    H, W = img_rgb.shape[:2]
    k = page_w / W                                   # points per pixel
    px = 1 / k                                       # pixels per point
    hsv = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2HSV)
    colour = ((hsv[:, :, 1] >= 80) & (hsv[:, :, 2] >= 50)).astype(np.uint8) * 255
    colour = cv2.morphologyEx(colour, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    found: list[pymupdf.Rect] = []
    if int(colour.sum() // 255) >= 80:
        grow = max(3, int(round(6 * px)))            # parts of one stamp / signature are ~6 pt apart at most
        grouped = cv2.dilate(colour, np.ones((grow, grow), np.uint8))
        n, labels, stats, _ = cv2.connectedComponentsWithStats(grouped)
        for i in range(1, n):
            x, y, w, h, _ = stats[i]
            ink = cv2.bitwise_and(colour[y:y + h, x:x + w], ((labels[y:y + h, x:x + w] == i) * 255).astype(np.uint8))
            if int(ink.sum() // 255) < 40:
                continue
            wpt, hpt = w * k, h * k
            if wpt >= 18 and hpt >= 18 and _shape(ink):
                found.append(pymupdf.Rect(x * k, y * k, (x + w) * k, (y + h) * k))
    # black-and-white: round / oval stamps only
    gray = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2GRAY)
    dark = (gray < 140).astype(np.uint8) * 255
    contours, hierarchy = cv2.findContours(dark, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is not None:
        for i, c in enumerate(contours):
            if hierarchy[0][i][3] != -1 or len(c) < 20:
                continue
            x, y, w, h = cv2.boundingRect(c)
            if not (30 * px <= w <= 230 * px and 30 * px <= h <= 230 * px and 0.5 < w / h < 2):
                continue
            area = cv2.contourArea(c)
            peri = cv2.arcLength(c, True)
            if area < 0.5 * w * h or 4 * np.pi * area / max(peri * peri, 1) < 0.7:
                continue
            if len(cv2.approxPolyDP(c, 0.02 * peri, True)) < 8:
                continue                              # rectangle (table cell), not a round stamp
            holes = [j for j in range(len(contours)) if hierarchy[0][j][3] == i]
            if not holes or max(cv2.contourArea(contours[j]) for j in holes) < 0.5 * area:
                continue
            found.append(pymupdf.Rect(x * k, y * k, (x + w) * k, (y + h) * k))
    return merge(found)


def merge(rects: list[pymupdf.Rect], gap: float = 4.0) -> list[pymupdf.Rect]:
    rects = [pymupdf.Rect(r) for r in rects]
    changed = True
    while changed:
        changed = False
        out: list[pymupdf.Rect] = []
        for r in rects:
            for o in out:
                if pymupdf.Rect(o.x0 - gap, o.y0 - gap, o.x1 + gap, o.y1 + gap).intersects(r):
                    o |= r
                    changed = True
                    break
            else:
                out.append(pymupdf.Rect(r))
        rects = out
    return [pymupdf.Rect(r.x0 - PAD, r.y0 - PAD, r.x1 + PAD, r.y1 + PAD) for r in rects]


def page_image(page: pymupdf.Page) -> np.ndarray:
    pix = page.get_pixmap(dpi=DPI, alpha=False, colorspace=pymupdf.csRGB)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.h, pix.w, 3).copy()


def protect(doc, model):
    """Add the stamp / signature areas of every scanned page to pm.protected.
    -> (warnings with pages, {page number: [areas]}). Blocks that only touch an area are reported now, because the
    existing layout lock removes every block that touches a protected area."""
    warnings, found = [], {}
    for pm in model.pages:
        if pm.kind != "scanned":
            continue
        areas = find(page_image(doc[pm.number]), pm.width)
        if not areas:
            continue
        found[pm.number] = [tuple(r) for r in areas]
        pm.protected = list(pm.protected or []) + found[pm.number]
        warnings.append({"type": "stamp", "page": pm.number + 1,
                         "message": f"Page {pm.number + 1}: {len(areas)} stamp/signature area(s) kept exactly as in "
                                    "the original; text inside them is not translated."})
    warnings += drop_text(model, found)
    return warnings, found


def drop_text(model, stamp_areas: dict | None = None) -> list[dict]:
    """Blocks inside a stamp area leave the model (kept as original pixels). A block that only touches one is
    reported, because it stays in the original language too (the stamp must not be erased)."""
    warnings = []
    for pm in model.pages:
        rects = [pymupdf.Rect(r) for r in (stamp_areas or {}).get(pm.number, [])]
        if not rects:
            continue
        keep = []
        for p in pm.paragraphs:
            box = pymupdf.Rect(p.bbox)
            hit = [r for r in rects if box.intersects(r)]
            if not hit:
                keep.append(p)
                continue
            inside = max(abs(box & r) for r in hit) / max(abs(box), 1e-6)
            if inside < 0.5:
                warnings.append({"type": "kept_original", "page": pm.number + 1,
                                 "message": f"Page {pm.number + 1}, {p.id}: overlaps a stamp or signature, kept in "
                                            f"the original language: {p.source[:80]}"})
        pm.paragraphs = [p for p in keep]
    return warnings
