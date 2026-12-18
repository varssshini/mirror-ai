"""Dutch-English handwriting removal for scanned and digital pages.

Goal: remove pen marks (signatures, initials, handwritten dates, places, notes,
ticks) whatever the ink colour, while keeping printed text, signature lines,
table rules, coloured fills and graphics.

Scanned pages (pure numpy/OpenCV, see `pen_mask`):
  1. Ink = pixels clearly darker than, or clearly different in colour from, the local paper.
  2. Everything that is known to be printed is subtracted first: OCR word boxes,
     table rules, protected letterhead bands and filled colour cells.
  3. What remains is grouped into marks (connected strokes). A mark is handwriting when
     it has pen geometry (thin, uniform, long and winding strokes, no baseline
     alignment with printed text) or when it is chromatic pen ink outside printed
     colour. Compact, filled or ruler-straight marks (stamps, logos, rules, box
     corners, dots) are kept.

Digital pages (`clean_digital_page`): ink annotations, freehand vector scribbles and
small signature images inside signing zones are removed.

Every decision is conservative: a mark that is neither clearly handwriting nor clearly
printed is kept and reported by `review_marks`, so a reviewer can look at it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import cv2
import numpy as np

TAGS = re.compile(r"</?[bi]>")
SIGN_CUE = re.compile(
    r"(?:paraaf|handtekening|initials|signature|signed|getekend|opgemaakt|drawn up|"
    r"voor akkoord|for agreement|gezien|read and approved|gelezen)", re.I)

# Tunables (300 DPI scan; expressed relative to the page's own text height where possible).
MIN_INK_AREA_FRAC = 0.00000045   # of page pixels; below this a speck is scan noise
MAX_MARK_PAGE_FRAC = 0.045       # a mark larger than this share of the page is artwork, not a signature
CHROMA_MIN = 26                  # max(rgb)-min(rgb) for chromatic pen ink
STROKE_UNIFORM_MAX = 0.55        # std/mean of stroke width along the skeleton
SOLIDITY_MAX = 0.62              # filled shapes (stamps, logos) have higher area/hull ratio
TORTUOSITY_MIN = 1.9             # skeleton length / bbox diagonal: handwriting winds, print is compact


@dataclass
class Mark:
    box: tuple          # x0, y0, x1, y1 in pixels
    area: int
    chromatic: bool
    tortuosity: float
    solidity: float
    width_cv: float
    stroke_w: float
    verdict: str        # "handwriting" | "keep" | "review"
    reason: str


def _plain(t: str) -> str:
    return TAGS.sub("", t or "")


def _text_height_px(pm, scale: float) -> float:
    sizes = [p.size for p in getattr(pm, "paragraphs", []) if getattr(p, "size", 0) > 4]
    h = float(np.median(sizes)) if sizes else 10.0
    return max(14.0, h * scale * 0.95)


SHORT_WORDS = {"op", "te", "en", "of", "in", "de", "het", "een", "per", "art", "nr", "ja", "nee", "to", "at",
               "on", "by", "no", "a", "i", "bv", "nv", "id", "tel", "fax", "kvk", "btw"}


def _shields(p) -> bool:
    """Can this OCR block be trusted as *printed* text? A few stray letters that are not a
    word ("Ag", "LL", "~") are usually the OCR reading of initials, and must not protect them."""
    rich = getattr(p, "rich", None)
    if rich and rich.get("deleted") and rich.get("handwriting"):
        return False
    text = re.sub(r"\s+", "", _plain(p.source))
    if not text or any(c.isdigit() for c in text):
        return True
    if len(re.findall(r"[^\W\d_]{3,}", _plain(p.source))) or len(text) > 6:
        return True
    return text.casefold().strip(".:,;") in SHORT_WORDS


def _printed_boxes(pm, extra_lines, scale: float, shape):
    """Boxes (px) that hold recognised printed words. Word level where available,
    so handwriting written in the gap between printed words stays detectable."""
    H, W = shape
    boxes = []
    for p in getattr(pm, "paragraphs", []):
        if not _shields(p):
            continue  # OCR junk / a block already identified as handwriting is not printed text
        for ln in p.lines:
            words = ln.get("words") or []
            if words:
                for w in words:
                    b = w[1] if isinstance(w, (tuple, list)) and len(w) >= 2 and isinstance(w[1], (tuple, list)) else w
                    if isinstance(b, (tuple, list)) and len(b) == 4 and all(isinstance(v, (int, float)) for v in b):
                        boxes.append(tuple(b))
            else:
                boxes.append(tuple(ln["bbox"]))
    for l in extra_lines or []:
        if l.get("conf", 90) < 80:
            continue
        for w in l.get("words") or [(l["text"], l["box"], l.get("conf", 90))]:
            if len(w) > 2 and w[2] < 70:
                continue
            boxes.append(tuple(w[1]))
    out = []
    for x0, y0, x1, y1 in boxes:
        out.append((max(0, int(x0 * scale)), max(0, int(y0 * scale)), min(W, int(np.ceil(x1 * scale))), min(H, int(np.ceil(y1 * scale)))))
    return out


def _skeleton(binary: np.ndarray) -> np.ndarray:
    """Zhang-Suen thinning via OpenCV (ximgproc if present, otherwise iterative morphology)."""
    try:
        return cv2.ximgproc.thinning(binary)
    except Exception:  # noqa: BLE001 - contrib module missing
        img = (binary > 0).astype(np.uint8) * 255
        skel = np.zeros_like(img)
        kernel = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
        for _ in range(200):
            eroded = cv2.erode(img, kernel)
            opened = cv2.dilate(eroded, kernel)
            skel = cv2.bitwise_or(skel, cv2.subtract(img, opened))
            img = eroded
            if not img.any():
                break
        return skel


def _stroke_stats(comp: np.ndarray):
    """Skeleton length, mean/CV of stroke width and tortuosity for one mark."""
    dist = cv2.distanceTransform(comp, cv2.DIST_L2, 3)
    skel = _skeleton(comp)
    ys, xs = np.where(skel > 0)
    if len(ys) < 4:
        return 0.0, 0.0, 0.0, 0.0
    widths = dist[ys, xs] * 2.0
    mean_w = float(widths.mean())
    cv = float(widths.std() / max(mean_w, 1e-6))
    h = comp.shape[0]; w = comp.shape[1]
    diag = float(np.hypot(h, w))
    return float(len(ys)), mean_w, cv, float(len(ys)) / max(diag, 1.0)


def _paper_and_ink(img: np.ndarray):
    """Local-paper-relative ink mask. Handles tinted paper and low-contrast pen."""
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    k = max(31, (min(gray.shape) // 40) | 1)
    paper = cv2.medianBlur(cv2.resize(gray, (gray.shape[1] // 4, gray.shape[0] // 4), interpolation=cv2.INTER_AREA), 31)
    paper = cv2.resize(paper, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_LINEAR)
    darker = (paper.astype(np.int16) - gray.astype(np.int16)) > 38
    rgb = img.astype(np.int16)
    chroma = (rgb.max(axis=2) - rgb.min(axis=2))
    paper_rgb = cv2.resize(cv2.medianBlur(cv2.resize(img, (img.shape[1] // 4, img.shape[0] // 4), interpolation=cv2.INTER_AREA), 31),
                           (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR).astype(np.int16)
    colour_shift = np.abs(rgb - paper_rgb).sum(axis=2) > 70
    chromatic = (chroma > CHROMA_MIN) & colour_shift & (gray < 235)
    ink = (darker | chromatic)
    return ink.astype(np.uint8) * 255, chromatic.astype(np.uint8) * 255, gray


def _filled_regions(img: np.ndarray, pm, scale: float, shape):
    """Colour-filled table cells / panels. Printed coloured artwork must not be erased."""
    H, W = shape
    m = np.zeros(shape, np.uint8)
    for x0, y0, x1, y1 in getattr(pm, "cells", []) or []:
        sub = img[max(0, int(y0 * scale)):min(H, int(y1 * scale)), max(0, int(x0 * scale)):min(W, int(x1 * scale))]
        if sub.size == 0:
            continue
        rgb = sub.reshape(-1, 3).astype(np.int16)
        if (rgb.max(axis=1) - rgb.min(axis=1)).mean() > 18 or rgb.mean() < 200:
            m[max(0, int(y0 * scale)):min(H, int(y1 * scale)), max(0, int(x0 * scale)):min(W, int(x1 * scale))] = 255
    return m


def pen_mask(img: np.ndarray, pm, extra_lines=None, scale: float | None = None, return_marks: bool = False):
    """Return a uint8 mask (255 = handwriting pixels to inpaint) for one scanned page image."""
    H, W = img.shape[:2]
    scale = scale or W / float(pm.width)
    ink, chroma_ink, gray = _paper_and_ink(img)

    keep = np.zeros((H, W), np.uint8)
    for x0, y0, x1, y1 in _printed_boxes(pm, extra_lines, scale, (H, W)):
        # Shrink a little: a pen stroke touching a word box edge must not be shielded.
        sx = int(.04 * (x1 - x0)); sy = int(.12 * (y1 - y0))
        keep[y0 + sy:max(y0 + sy + 1, y1 - sy), x0 + sx:max(x0 + sx + 1, x1 - sx)] = 255
    for x0, y0, x1, y1 in getattr(pm, "protected", []) or []:
        keep[max(0, int(y0 * scale)):min(H, int(y1 * scale) + 1), max(0, int(x0 * scale)):min(W, int(x1 * scale) + 1)] = 255
    rules = np.zeros((H, W), np.uint8)
    for x0, y0, x1, y1 in getattr(pm, "rules", []) or []:
        pad = 2
        rules[max(0, int(y0 * scale) - pad):min(H, int(np.ceil(y1 * scale)) + pad + 1), max(0, int(x0 * scale) - pad):min(W, int(np.ceil(x1 * scale)) + pad + 1)] = 255
    fills = _filled_regions(img, pm, scale, (H, W))

    residual = cv2.bitwise_and(ink, cv2.bitwise_not(keep))
    residual = cv2.bitwise_and(residual, cv2.bitwise_not(rules))
    th = _text_height_px(pm, scale)
    # Join the strokes of one mark (letters of a signature) without merging separate words far apart.
    join = max(3, int(th * .35)) | 1
    grown = cv2.dilate(residual, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (join, join)))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(grown, connectivity=8)

    mask = np.zeros((H, W), np.uint8)
    marks: list[Mark] = []
    min_area = max(30, int(MIN_INK_AREA_FRAC * H * W))
    for k in range(1, n):
        x, y, w, h, _a = stats[k]
        comp = ((lab[y:y + h, x:x + w] == k) & (residual[y:y + h, x:x + w] > 0)).astype(np.uint8) * 255
        area = int(cv2.countNonZero(comp))
        if area < min_area:
            continue
        if w * h > MAX_MARK_PAGE_FRAC * H * W:
            marks.append(Mark((x, y, x + w, y + h), area, False, 0, 1, 0, 0, "keep", "artwork-sized"))
            continue
        chromatic = cv2.countNonZero(cv2.bitwise_and(chroma_ink[y:y + h, x:x + w], comp)) > .55 * area
        if chromatic and cv2.countNonZero(cv2.bitwise_and(fills[y:y + h, x:x + w], comp)) > .35 * area:
            marks.append(Mark((x, y, x + w, y + h), area, True, 0, 0, 0, 0, "keep", "inside coloured printed fill"))
            continue
        cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        pts = np.vstack(cnts) if cnts else None
        hull_area = cv2.contourArea(cv2.convexHull(pts)) if pts is not None and len(pts) >= 3 else 0.0
        solidity = area / hull_area if hull_area > 0 else 1.0
        length, stroke_w, cv_w, tort = _stroke_stats(comp)
        aspect = max(w, h) / max(1, min(w, h))
        verdict, reason = "keep", "compact or printed-like"
        # A large compact closed outline (round stamp, box, frame) is artwork, not a signature.
        outline = np.zeros_like(comp)
        if cnts:
            cv2.drawContours(outline, cnts, -1, 255, -1)
        filled_area = float(cv2.countNonZero(outline))
        filled_solidity = filled_area / hull_area if hull_area > 0 else 0.0
        closed_artwork = (max(w, h) >= 2.5 * th and filled_solidity > 0.85 and aspect < 3.0
                          and area < 0.75 * filled_area)
        thin_uniform = stroke_w <= max(7.0, th * .42) and cv_w <= STROKE_UNIFORM_MAX
        ruler_like = aspect > 14 and min(w, h) <= max(6, th * .3) and tort < 1.25
        if ruler_like:
            verdict, reason = "keep", "straight rule"
        elif closed_artwork:
            verdict, reason = "keep", "closed outline (stamp/frame)"
        elif solidity > SOLIDITY_MAX and not chromatic:
            verdict, reason = "keep", "filled shape (stamp/logo/mark)"
        elif tort >= TORTUOSITY_MIN and thin_uniform and max(w, h) >= th * .8:
            verdict, reason = "handwriting", "winding thin pen stroke"
        elif chromatic and thin_uniform and max(w, h) >= th * .5 and solidity <= .75:
            verdict, reason = "handwriting", "chromatic pen stroke"
        elif chromatic and area >= 3 * min_area and tort >= 1.2:
            verdict, reason = "review", "chromatic mark of uncertain type"
        elif tort >= TORTUOSITY_MIN * .85 and max(w, h) >= th * 1.5:
            verdict, reason = "review", "possible dark pen mark"
        marks.append(Mark((x, y, x + w, y + h), area, chromatic, tort, solidity, cv_w, stroke_w, verdict, reason))
        if verdict == "handwriting":
            sub = mask[y:y + h, x:x + w]
            # Grow slightly so anti-aliased pen edges go too, but never into printed pixels / rules.
            grown_comp = cv2.dilate(comp, np.ones((5, 5), np.uint8))
            sub[grown_comp > 0] = 255
    mask[keep > 0] = 0
    mask[rules > 0] = 0
    if return_marks:
        return mask, marks
    return mask


def review_marks(marks: list[Mark]) -> list[Mark]:
    return [m for m in marks if m.verdict == "review"]


def garbage_ocr_blocks(pm, marks: list[Mark], scale: float):
    """Paragraph ids whose OCR text is a printed-looking reading of a handwritten mark
    (initials such as "Ag", "LL", "|", "~"). They must not be translated or typeset."""
    hw = [m for m in marks if m.verdict == "handwriting"]
    out = []
    if not hw:
        return out
    for p in getattr(pm, "paragraphs", []):
        if _shields(p):
            continue
        x0, y0, x1, y1 = (v * scale for v in p.bbox)
        area = max(1.0, (x1 - x0) * (y1 - y0))
        for m in hw:
            a, b, c, d = m.box
            inter = max(0, min(x1, c) - max(x0, a)) * max(0, min(y1, d) - max(y0, b))
            if inter >= .5 * area:
                out.append(p.id)
                break
    return out


def mark_handwriting_blocks(pm, ids) -> int:
    """Turn OCR blocks that merely read a pen mark into *deleted* blocks: not translated, not
    typeset, original pixels erased, and still restorable from the editor's deleted list."""
    ids = set(ids); n = 0
    for p in getattr(pm, "paragraphs", []):
        if p.id not in ids or (p.rich and p.rich.get("deleted")):
            continue
        p.rich = {"html": "", "box": list(p.bbox), "size": float(p.size or 10), "spacing": 1.15, "indent": 0.0,
                  "family": p.family, "align": p.align, "deleted": True, "color": int(p.color or 0),
                  "bold": bool(p.bold), "italic": bool(p.italic), "handwriting": True}
        p.edited = True; p.translate = False; p.target = ""
        n += 1
    return n


# --------------------------------------------------------------------------- digital pages
def signing_zones(pm):
    """(y0, y1) bands in points where a signature/initials/date is expected on a digital page."""
    zones = []
    paras = list(getattr(pm, "paragraphs", []))
    for p in paras:
        t = _plain(p.source)
        if SIGN_CUE.search(t) and len(t.split()) <= 40:
            lower = [q.bbox[1] for q in paras if q.bbox[1] > p.bbox[3] + 4 and len(_plain(q.source).split()) >= 12]
            end = min(lower + [min(pm.height, p.bbox[3] + pm.height * .22)])
            zones.append((max(0, p.bbox[1] - 2), end))
    return zones


def clean_digital_page(page, pm) -> dict:
    """Remove ink annotations, freehand scribbles and signature-sized images in signing zones.
    Returns counts; never touches text, table rules or the protected letterhead."""
    import pymupdf  # lazy: the pure scan core above needs only numpy/OpenCV
    report = {"ink_annots": 0, "scribbles": 0, "signature_images": 0}
    protected = [pymupdf.Rect(r) for r in getattr(pm, "protected", []) or []]
    # 1. Ink annotations (pen tool in a PDF reader).
    try:
        annots = list(page.annots() or [])
    except Exception:  # noqa: BLE001
        annots = []
    for a in annots:
        try:
            kind = a.type[0]
            if kind == pymupdf.PDF_ANNOT_INK and not any(pymupdf.Rect(a.rect).intersects(r) for r in protected):
                page.delete_annot(a); report["ink_annots"] += 1
        except Exception:  # noqa: BLE001
            continue
    text_boxes = [pymupdf.Rect(p.bbox) for p in getattr(pm, "paragraphs", [])]
    cells = [pymupdf.Rect(c) for c in getattr(pm, "cells", []) or []]
    zones = signing_zones(pm)
    # 2. Freehand vector scribbles: many curve segments, small, stroke-only, outside text and cells.
    kill = []
    try:
        drawings = page.get_drawings()
    except Exception:  # noqa: BLE001
        drawings = []
    for d in drawings:
        items = d.get("items") or []
        r = pymupdf.Rect(d["rect"])
        if len(items) < 6 or d.get("fill") or r.width < 5 or r.height < 4 or r.width > 260 or r.height > 90:
            continue
        curves = sum(1 for it in items if it[0] == "c")
        if curves < .6 * len(items) or d.get("closePath"):
            continue
        if any(r.intersects(t) and abs(r & t) > .3 * abs(r) for t in text_boxes + cells) or any(r.intersects(q) for q in protected):
            continue
        if (d.get("width") or 1) > 3:
            continue
        in_zone = any(z[0] <= r.y0 and r.y1 <= z[1] + 40 for z in zones)
        free_floating = curves >= 12   # long winding pen path is handwriting even outside a signing zone
        if in_zone or free_floating:
            kill.append(r)
    # 3. Small raster signatures dropped into a signing zone (stamps/logos are larger or outside zones).
    try:
        images = page.get_image_info()
    except Exception:  # noqa: BLE001
        images = []
    image_kill = []
    for im in images:
        r = pymupdf.Rect(im["bbox"])
        if r.is_empty or any(r.intersects(q) for q in protected):
            continue
        share = abs(r) / max(1.0, page.rect.width * page.rect.height)
        in_zone = any(z[0] - 4 <= r.y0 and r.y1 <= z[1] + 30 for z in zones)
        if in_zone and share < .04 and r.width < page.rect.width * .45 and not any(abs(r & t) > .25 * abs(r) for t in text_boxes):
            image_kill.append(r)
    for r in kill:
        page.add_redact_annot(r, fill=False)
    if kill:
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
                              text=pymupdf.PDF_REDACT_TEXT_NONE)
        report["scribbles"] = len(kill)
    for r in image_kill:
        page.add_redact_annot(r, fill=False)
    if image_kill:
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_NONE)
        report["signature_images"] = len(image_kill)
    return report
