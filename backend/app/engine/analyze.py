"""Stage 1 - read a searchable PDF and rebuild its structure.

For every page we produce paragraphs (with their exact boxes, alignment, indent,
line pitch, font size, bold/italic runs and colour) and the table cells they sit
in. Works for born-digital PDFs and for scanned PDFs that carry an invisible OCR
text layer (render mode 3)."""
from __future__ import annotations

import os
import re
import statistics
from typing import Optional

import cv2
import numpy as np
import pymupdf

from .model import DocModel, Line, Page, Paragraph, Word

MASK_SCALE = 2.0          # pixels per point for the rule/cell mask
SCAN_DPI = 200

SERIF_HINTS = ("times", "serif", "roman", "garamond", "georgia", "charis", "book", "cambria",
               "minion", "palatino", "baskerville", "caslon", "tiro", "nimbusrom", "libertin", "century")
MONO_HINTS = ("courier", "mono", "consol", "cour")
LIST_START = re.compile(r"^\s*(?:[a-zA-Z]\)|\(?\d{1,3}[.)]|[ivxlcIVXLC]{1,6}[.)]|[-•–·▪●○]|Art(?:icle|\.)\s)\s*")
SENT_END = re.compile(r"[.:;!?»)]\s*$")
SYMBOL_FONT = re.compile(r"wingding|webding|dingbat|zapf|symbol|marlett|mt\s*extra", re.I)


def _unmapped(c: str) -> bool:
    """Glyph with no usable Unicode value: U+FFFD or a private-use code point."""
    o = ord(c)
    return o == 0xFFFD or 0xE000 <= o <= 0xF8FF


# --------------------------------------------------------------------------- helpers
def _union(rects) -> tuple:
    rects = list(rects)
    return (min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects))


def _hoverlap(a, b) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0]))


def _voverlap(a, b) -> float:
    return max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def page_image(page: pymupdf.Page, dpi: int = SCAN_DPI) -> np.ndarray:
    """Render the page (invisible OCR text is not drawn) as an RGB numpy array."""
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].copy()


def classify_page(page: pymupdf.Page) -> str:
    traces = page.get_texttrace()
    n_chars = sum(len(t["chars"]) for t in traces)
    if n_chars == 0:
        return "image_only"
    invisible = sum(len(t["chars"]) for t in traces if t.get("type") == 3 or t.get("opacity", 1) == 0)
    return "scanned" if invisible / n_chars > 0.5 else "digital"


# --------------------------------------------------------------------------- rules & cells
def _rules_from_drawings(page: pymupdf.Page) -> list[tuple]:
    segs = []
    for path in page.get_drawings():
        stroke = path.get("color") is not None
        filled = path.get("fill") is not None
        w = path.get("width") or 1.0
        for item in path["items"]:
            kind = item[0]
            if kind == "l":
                p1, p2 = item[1], item[2]
                if abs(p1.y - p2.y) < 1.0 and stroke:
                    segs.append((min(p1.x, p2.x), p1.y - w / 2, max(p1.x, p2.x), p1.y + w / 2))
                elif abs(p1.x - p2.x) < 1.0 and stroke:
                    segs.append((p1.x - w / 2, min(p1.y, p2.y), p1.x + w / 2, max(p1.y, p2.y)))
            elif kind == "re":
                r = item[1]
                if (r.height <= 2.5 or r.width <= 2.5) and (filled or stroke):
                    segs.append((r.x0, r.y0, r.x1, r.y1))
                elif stroke:
                    segs += [(r.x0, r.y0 - w / 2, r.x1, r.y0 + w / 2), (r.x0, r.y1 - w / 2, r.x1, r.y1 + w / 2),
                             (r.x0 - w / 2, r.y0, r.x0 + w / 2, r.y1), (r.x1 - w / 2, r.y0, r.x1 + w / 2, r.y1)]
            elif kind == "qu":
                q = item[1]
                r = q.rect
                if (r.height <= 2.5 or r.width <= 2.5) and (filled or stroke):
                    segs.append((r.x0, r.y0, r.x1, r.y1))
    # keep only real lines (long enough)
    return [s for s in segs if max(s[2] - s[0], s[3] - s[1]) >= 6]


def rules_mask_from_image(img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Detect long horizontal / vertical lines (table borders, underlines) in a scan."""
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    binv = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 15)
    h, w = gray.shape
    horiz = cv2.morphologyEx(binv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w // 25), 1)))
    vert = cv2.morphologyEx(binv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(30, h // 45))))
    return horiz, vert


def _segments_from_mask(mask: np.ndarray, scale: float, horizontal: bool) -> list[tuple]:
    segs = []
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    for i in range(1, n):
        x, y, w, h, _a = stats[i]
        if (w if horizontal else h) / scale < 6:
            continue
        if horizontal and h > 0.6 * w or (not horizontal) and w > 0.6 * h:
            continue
        segs.append((x / scale, y / scale, (x + w) / scale, (y + h) / scale))
    return segs


def rules_from_image(img: np.ndarray, page_w: float) -> tuple[list[tuple], np.ndarray]:
    horiz, vert = rules_mask_from_image(img)
    s = img.shape[1] / page_w
    segs = _segments_from_mask(horiz, s, True) + _segments_from_mask(vert, s, False)
    return segs, cv2.dilate(cv2.bitwise_or(horiz, vert), np.ones((5, 5), np.uint8))


def detect_cells(segs: list[tuple], pw: float, ph: float) -> list[tuple]:
    """Closed rectangles formed by rule lines = table cells / framed boxes."""
    if not segs:
        return []
    W, H = int(pw * MASK_SCALE) + 2, int(ph * MASK_SCALE) + 2
    mask = np.zeros((H, W), np.uint8)
    for x0, y0, x1, y1 in segs:
        cv2.rectangle(mask, (int(x0 * MASK_SCALE), int(y0 * MASK_SCALE)),
                      (int(np.ceil(x1 * MASK_SCALE)), int(np.ceil(y1 * MASK_SCALE))), 255, -1)
    mask = cv2.dilate(mask, np.ones((3, 3), np.uint8))
    inv = cv2.bitwise_not(mask)
    n, _, stats, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
    cells = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if x <= 0 or y <= 0 or x + w >= W - 1 or y + h >= H - 1:
            continue
        if area / float(w * h) < 0.85:
            continue
        cw, ch = w / MASK_SCALE, h / MASK_SCALE
        if cw < 8 or ch < 6 or cw * ch > 0.5 * pw * ph:
            continue
        cells.append((x / MASK_SCALE, y / MASK_SCALE, (x + w) / MASK_SCALE, (y + h) / MASK_SCALE))
    return cells


def _cell_of(bbox, cells) -> int:
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    best, best_area = -1, None
    for i, c in enumerate(cells):
        if c[0] <= cx <= c[2] and c[1] <= cy <= c[3]:
            a = (c[2] - c[0]) * (c[3] - c[1])
            if best_area is None or a < best_area:
                best, best_area = i, a
    return best


# --------------------------------------------------------------------------- words & lines
def _style_of_span(span) -> dict:
    flags = span.get("flags", 0)
    font = span.get("font", "")
    fl = font.lower()
    return {
        "bold": bool(flags & 16) or "bold" in fl or "black" in fl or "heavy" in fl or "semibold" in fl,
        "italic": bool(flags & 2) or "italic" in fl or "oblique" in fl,
        "color": span.get("color", 0),
        "font": font,
        "size": span.get("size", 10.0),
    }


SCRIPT_SIZE = 0.86      # a raised or lowered glyph must be smaller than this share of the line's text size
SUP_RAISE, SUB_DROP = 0.20, 0.07


def _scripts_of(line) -> dict:
    """id(char) -> 'sup' | 'sub' for the glyphs of one PDF line that are raised or lowered AND smaller than
    the text around them (m2 as m + raised 2, CO + lowered 2, footnote marks). Same baseline = never a script."""
    chars = [(sp, ch) for sp in line["spans"] for ch in sp["chars"] if not ch["c"].isspace()]
    if len(chars) < 2:
        return {}
    votes: dict = {}
    for sp, ch in chars:
        k = round(ch["origin"][1] * 2) / 2
        votes[k] = votes.get(k, 0) + 1
    base = max(votes, key=votes.get)
    on_base = [sp["size"] for sp, ch in chars if abs(ch["origin"][1] - base) <= 0.6]
    if not on_base:
        return {}
    dom = max(on_base)
    out = {}
    for sp, ch in chars:
        if sp["size"] >= SCRIPT_SIZE * dom or sp["size"] < 3:
            continue
        dy = base - ch["origin"][1]
        if dy > SUP_RAISE * dom:
            out[id(ch)] = "sup"
        elif dy < -SUB_DROP * dom:
            out[id(ch)] = "sub"
    if len(out) * 2 > len(chars):          # mostly small text: this is a small-print line, not scripts
        return {}
    return out


def _tagged(chars: list, scripts: dict) -> str:
    """Characters -> text, with <sup>..</sup> / <sub>..</sub> around each run of raised / lowered glyphs."""
    out, cur = [], None
    for ch in chars:
        s = scripts.get(id(ch))
        if s != cur:
            if cur:
                out.append(f"</{cur}>")
            if s:
                out.append(f"<{s}>")
            cur = s
        out.append(ch["c"])
    if cur:
        out.append(f"</{cur}>")
    return "".join(out)


def extract_lines(page: pymupdf.Page, cells: list[tuple], script_tags: bool = True) -> tuple[list[Line], int]:
    """Characters -> words -> line pieces. A PDF 'line' is split where it crosses table
    cells or has a large gap (e.g. two signature columns on one baseline)."""
    raw = page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP)
    pieces: list[Line] = []
    skipped = 0
    for block in raw["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            dx, dy = line.get("dir", (1, 0))
            if abs(dy) > 0.05 or dx < 0:
                skipped += 1
                continue
            words: list[Word] = []
            scripts = _scripts_of(line) if script_tags else {}
            cur_chars, cur_style, baseline = [], None, None
            styles_count: dict = {}

            def flush():
                nonlocal cur_chars, styles_count
                if cur_chars:
                    text = _tagged(cur_chars, scripts) if scripts else "".join(c["c"] for c in cur_chars)
                    bb = _union([c["bbox"] for c in cur_chars])
                    st = max(styles_count.items(), key=lambda kv: kv[1])[0]
                    stp = dict(st)
                    words.append(Word(text=text, bbox=bb, size=stp["size"], bold=stp["bold"], italic=stp["italic"],
                                      color=stp["color"], font=stp["font"]))
                cur_chars, styles_count = [], {}

            for span in line["spans"]:
                st = _style_of_span(span)
                key = tuple(sorted({**st, "size": round(st["size"], 1)}.items()))
                symbol_font = bool(SYMBOL_FONT.search(span.get("font", "")))
                for ch in span["chars"]:
                    c = ch["c"]
                    if baseline is None:
                        baseline = ch["origin"][1]
                    if c.isspace():
                        flush()
                        continue
                    if _unmapped(c) and symbol_font:
                        # Wingdings/ZapfDingbats boxes without a Unicode mapping -> a real check box.
                        # It becomes its own word so it is protected and redrawn in place.
                        flush()
                        cur_chars.append({**ch, "c": "☐"})
                        styles_count[key] = styles_count.get(key, 0) + 1
                        flush()
                        continue
                    cur_chars.append(ch)
                    styles_count[key] = styles_count.get(key, 0) + 1
            flush()
            if not words:
                continue
            for w in words:
                w.cell = _cell_of(w.bbox, cells)
            # split into pieces at cell changes / big gaps
            piece = [words[0]]
            for prev, w in zip(words, words[1:]):
                gap = w.bbox[0] - prev.bbox[2]
                size = max(prev.size, w.size, 4)
                if w.cell != prev.cell or gap > 2.2 * size:
                    pieces.append(_make_line(piece, baseline))
                    piece = [w]
                else:
                    piece.append(w)
            pieces.append(_make_line(piece, baseline))
    return _merge_same_baseline(pieces), skipped


def _make_line(words: list[Word], baseline) -> Line:
    bb = _union(w.bbox for w in words)
    sizes = [w.size for w in words for _ in range(max(1, len(w.text)))]
    size = statistics.median(sizes) if sizes else 10.0
    return Line(words=words, bbox=bb, baseline=baseline if baseline is not None else bb[3], size=size, cell=words[0].cell)


def _merge_same_baseline(pieces: list[Line]) -> list[Line]:
    """OCR layers sometimes emit every word as its own 'line' - glue them back."""
    pieces.sort(key=lambda l: (l.cell, round(l.baseline), l.bbox[0]))
    out: list[Line] = []
    for ln in pieces:
        if out:
            prev = out[-1]
            gap = ln.bbox[0] - prev.bbox[2]
            if (prev.cell == ln.cell and abs(prev.baseline - ln.baseline) < 0.35 * max(prev.size, ln.size)
                    and -2.0 * max(prev.size, ln.size) < gap < 2.2 * max(prev.size, ln.size)):
                # (OCR boxes of two halves of one line can overlap by a word or so)
                words = prev.words + ln.words
                out[-1] = _make_line(words, prev.baseline)
                out[-1].cell = prev.cell
                continue
        out.append(ln)
    return out


# --------------------------------------------------------------------------- scanned: style from pixels
def scan_styles(lines: list[Line], img: np.ndarray, page_w: float, rule_mask: Optional[np.ndarray] = None) -> None:
    """Estimate bold and ink colour from the scan (an OCR layer carries no style).
    Bold = higher ink mass per inked column relative to the text height."""
    s = img.shape[1] / page_w
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)
    bg = float(np.percentile(gray, 90)) or 255.0
    dark = np.clip(bg - gray, 0, None) / bg
    if rule_mask is not None:
        dark[rule_mask > 0] = 0  # table borders must not count as ink
    values = []
    for ln in lines:
        for w in ln.words:
            x0, y0 = max(0, int(w.bbox[0] * s)), max(0, int(w.bbox[1] * s))
            x1, y1 = int(np.ceil(w.bbox[2] * s)), int(np.ceil(w.bbox[3] * s))
            m = dark[y0:y1, x0:x1]
            w._v = None  # type: ignore[attr-defined]
            if m.size == 0 or not any(ch.isalpha() for ch in w.text):
                continue
            cols = m.sum(axis=0)
            ink = cols[cols > 0.5]
            if ink.size < 2:
                continue
            w._v = float(ink.mean()) / max(1, y1 - y0)  # type: ignore[attr-defined]
            values.append(w._v)
            # ink colour: mean of the darkest pixels
            crop = img[y0:y1, x0:x1].reshape(-1, 3).astype(np.int32)
            lum = crop.sum(axis=1)
            sel = crop[lum <= np.percentile(lum, 8)]
            c = sel.mean(axis=0) if len(sel) else np.zeros(3)
            c = np.clip((c - 20) * 1.1, 0, 255)
            w.color = (int(c[0]) << 16) | (int(c[1]) << 8) | int(c[2])
    if len(values) < 8:
        return
    med = statistics.median(values)
    thr, thr_label = med * 1.15, med * 1.12
    for ln in lines:
        scored = [(w, w._v) for w in ln.words if getattr(w, "_v", None) is not None]  # type: ignore[attr-defined]
        for w in ln.words:
            w.bold = False
        if not scored:
            continue
        tot = sum(len(w.text) for w, _ in scored)
        mean = sum(v * len(w.text) for w, v in scored) / tot
        if mean > thr:
            for w in ln.words:
                w.bold = True
            continue
        # leading bold label such as "Le Bailleur :" (at most 5 words, ends with a colon)
        for k, w in enumerate(ln.words[:6]):
            if w.text.endswith(":") and k + 1 < len(ln.words):
                run = ln.words[:k + 1]
                vs = [(getattr(x, "_v", None), len(x.text)) for x in run]
                vs = [(v, n) for v, n in vs if v is not None]
                if vs and sum(v * n for v, n in vs) / sum(n for _, n in vs) > thr_label:
                    for x in run:
                        x.bold = True
                break
    # colour: unify near-black inks to one value per page (scanner noise)
    cols = [w.color for ln in lines for w in ln.words]
    if cols:
        def lum(c):
            return ((c >> 16) & 255) + ((c >> 8) & 255) + (c & 255)
        for ln in lines:
            for w in ln.words:
                if lum(w.color) < 3 * 70:
                    w.color = 0x111111


# --------------------------------------------------------------------------- paragraphs
def _family(font: str, page_kind: str) -> str:
    f = font.lower()
    if any(h in f for h in MONO_HINTS):
        return "mono"
    if any(h in f for h in SERIF_HINTS):
        return "serif"
    if not f:
        return "serif"
    return "sans"  # scans too: OCR layers name no real font, and most office documents use a sans


def _group_paragraphs(lines: list[Line], list_start=LIST_START) -> list[list[Line]]:
    lines = sorted(lines, key=lambda l: (l.bbox[1], l.bbox[0]))
    paras: list[list[Line]] = []
    for ln in lines:
        best, best_gap = None, None
        for para in paras:
            last = para[-1]
            if last.cell != ln.cell:
                continue
            h = max(last.bbox[3] - last.bbox[1], 1)
            gap = ln.bbox[1] - last.bbox[3]
            if ln.baseline <= last.baseline + 0.5 * last.size or gap > 0.85 * h:
                continue
            if abs(ln.size - last.size) / max(last.size, 1) > 0.2:
                continue
            pb = _union(l.bbox for l in para)
            tol = max(3.0, 0.7 * ln.size)
            body_left = para[1].bbox[0] if len(para) > 1 else last.bbox[0]
            centered = abs((ln.bbox[0] + ln.bbox[2]) / 2 - (last.bbox[0] + last.bbox[2]) / 2) < tol and \
                abs(last.bbox[0] - pb[0]) > tol
            left_ok = abs(ln.bbox[0] - body_left) < tol or (len(para) == 1 and ln.bbox[0] < last.bbox[0] + tol
                                                             and _hoverlap(ln.bbox, pb) > 0.5 * (ln.bbox[2] - ln.bbox[0]))
            if not (left_ok or centered):
                continue
            # a new paragraph starts when the previous line was short and ended a sentence,
            # at list markers, or at a bold/plain switch (headings)
            last_short = last.bbox[2] < max(pb[2], ln.bbox[2]) - 2.5 * last.size
            if len(para) >= 2:
                rights = [l.bbox[2] for l in para[:-1]]
                justified_so_far = max(rights) - min(rights) < tol
            else:
                justified_so_far = False
            if last_short and (SENT_END.search(last.text) or len(para) == 1 or justified_so_far):
                continue
            if SENT_END.search(last.text) and len(para) == 1 and _line_is_heading(last):
                continue
            if list_start.match(ln.text) and not centered:
                continue
            if _all_bold(ln) != _all_bold(last):
                continue
            if len(para) >= 2:
                pitch = statistics.median([b.baseline - a.baseline for a, b in zip(para, para[1:])])
                if ln.baseline - last.baseline > 1.45 * pitch:
                    continue
            if best is None or gap < best_gap:
                best, best_gap = para, gap
        if best is None:
            paras.append([ln])
        else:
            best.append(ln)
    return paras


def _all_bold(ln: Line) -> bool:
    n = sum(len(w.text) for w in ln.words)
    return n > 0 and sum(len(w.text) for w in ln.words if w.bold) / n > 0.8


def _line_is_heading(ln: Line) -> bool:
    t = ln.text.strip()
    return _all_bold(ln) or (t.isupper() and len(t) > 3)


def _alignment(para: list[Line], container: tuple) -> tuple[str, float]:
    cx0, cx1 = container[0], container[2]
    cw = max(cx1 - cx0, 1)
    tol = max(2.5, 0.5 * para[0].size)
    first = para[0]
    if len(para) == 1:
        x0, x1 = first.bbox[0], first.bbox[2]
        mid = (x0 + x1) / 2
        if abs(mid - (cx0 + cx1) / 2) < 0.04 * cw and x0 > cx0 + 0.06 * cw:
            return "center", 0.0
        if x1 > cx1 - tol and x0 > cx0 + 0.3 * cw:
            return "right", 0.0
        return "left", 0.0
    lefts = [l.bbox[0] for l in para[1:]]
    rights = [l.bbox[2] for l in para[:-1]]
    body_left = statistics.median(lefts)
    indent = first.bbox[0] - body_left
    if abs(indent) < tol:
        indent = 0.0
    left_ok = max(lefts) - min(lefts) < tol
    if len(rights) >= 2:
        right_ok = max(rights) - min(rights) < tol
    else:  # two-line paragraph: justified only if the first line fills the column
        right_ok = bool(rights) and rights[0] >= cx1 - max(tol, 1.5 * first.size)
    mids = [(l.bbox[0] + l.bbox[2]) / 2 for l in para]
    centered = max(mids) - min(mids) < tol and not left_ok
    if left_ok and right_ok:
        return "justify", indent
    if centered:
        return "center", 0.0
    if right_ok and not left_ok:
        return "right", 0.0
    return "left", indent


def _para_text(para: list[Line]) -> tuple[str, bool, bool]:
    words = [w for ln in para for w in ln.words]
    n = sum(len(w.text) for w in words) or 1
    all_bold = sum(len(w.text) for w in words if w.bold) / n > 0.8
    all_italic = sum(len(w.text) for w in words if w.italic) / n > 0.8
    parts: list[str] = []
    cur_b = cur_i = False
    for li, ln in enumerate(para):
        for wi, w in enumerate(ln.words):
            b = w.bold and not all_bold
            it = w.italic and not all_italic
            token = w.text
            prefix = ""
            if it != cur_i and cur_i:
                prefix += "</i>"
            if b != cur_b and cur_b:
                prefix += "</b>"
            if b and not cur_b:
                prefix += "<b>"
            if it and not cur_i:
                prefix += "<i>"
            cur_b, cur_i = b, it
            sep = " "
            if not parts:
                sep = ""
            elif wi == 0 and parts[-1].endswith("-") and len(parts[-1]) > 2 and parts[-1][-2].isalpha() and token[:1].islower():
                parts[-1] = parts[-1][:-1]   # hyphenated line break: "dé-" + "nommé"
                sep = ""
            # put closing tags before the space
            if prefix.startswith("</"):
                closes = re.match(r"^((?:</[bi]>)+)", prefix).group(1)
                parts[-1] += closes
                prefix = prefix[len(closes):]
            parts.append(sep + prefix + token)
    tail = ("</i>" if cur_i else "") + ("</b>" if cur_b else "")
    text = "".join(parts) + tail
    return text, all_bold, all_italic


def build_paragraphs(page_no: int, lines: list[Line], cells: list[tuple], rules: list[tuple],
                     pw: float, ph: float, kind: str, list_start=LIST_START) -> list[Paragraph]:
    groups = _group_paragraphs(lines, list_start)
    free_lines = [l for l in lines if l.cell < 0]
    if free_lines:
        xs0 = sorted(l.bbox[0] for l in free_lines)
        xs1 = sorted(l.bbox[2] for l in free_lines)
        body = (xs0[int(len(xs0) * 0.05)], 0, xs1[int(len(xs1) * 0.95) - 1 if len(xs1) > 1 else 0], ph)
    else:
        body = (36, 0, pw - 36, ph)
    body = (min(body[0], pw * 0.15), 0, max(body[2], pw * 0.85), ph)

    out: list[Paragraph] = []
    for gi, g in enumerate(groups):
        g.sort(key=lambda l: l.baseline)
        bb = _union(l.bbox for l in g)
        cell = cells[g[0].cell] if g[0].cell >= 0 else None
        container = cell if cell else (body[0], 0, max(body[2], bb[2]), ph)
        align, indent = _alignment(g, container)
        text, all_bold, all_italic = _para_text(g)
        words = [w for l in g for w in l.words]
        sizes = [w.size for w in words for _ in w.text]
        size = statistics.median(sizes) if sizes else 10.0
        if kind == "scanned":
            # OCR layers often report slightly inflated sizes; trust glyph height instead
            hs = [l.bbox[3] - l.bbox[1] for l in g]
            size = min(size, statistics.median(hs) * 0.78) if hs else size
        colors = [w.color for w in words]
        color = max(set(colors), key=colors.count) if colors else 0
        fonts = [w.font for w in words if w.font]
        font = max(set(fonts), key=fonts.count) if fonts else ""
        pitch = statistics.median([b.baseline - a.baseline for a, b in zip(g, g[1:])]) if len(g) > 1 else size * 1.22
        plain = re.sub(r"</?[bi]>", "", text)
        out.append(Paragraph(
            id=f"p{page_no}-{gi}", page=page_no, bbox=bb, avail=bb, source=text,
            lines=[{"bbox": l.bbox, "baseline": l.baseline} for l in g],
            size=round(size, 2), bold=all_bold, italic=all_italic, color=color,
            family=_family(font, kind), font=font, align=align, indent=round(indent, 2),
            pitch=round(pitch, 2), cell=cell,
            translate=bool(re.search(r"[^\W\d_]{2,}", plain)),
        ))
    if kind == "scanned":
        _even_scan_sizes(out)
    _compute_avail(out, rules, body, pw, ph)
    out.sort(key=lambda p: (round(p.bbox[1] / 4), p.bbox[0]))
    for i, p in enumerate(out):
        p.id = f"p{page_no}-{i}"
    return out


def _even_scan_sizes(paras: list[Paragraph]) -> None:
    """OCR layers guess a slightly different size for every line. Snap paragraphs that are
    close to the page's body size onto it, so the retyped page doesn't look patchy;
    clearly bigger or smaller text (titles, fine print) keeps its own size."""
    weighted = []
    for p in paras:
        n = len(re.sub(r"</?[bi]>", "", p.source))
        if n >= 30:
            weighted += [p.size] * n
    if not weighted:
        return
    base = statistics.median(weighted)
    for p in paras:
        if abs(p.size - base) <= base * 0.2:
            p.size = round(base, 2)


def _compute_avail(paras: list[Paragraph], rules: list[tuple], body: tuple, pw: float, ph: float) -> None:
    """Free space each paragraph may grow into without touching neighbours, cell borders or rules."""
    for p in paras:
        x0, y0, x1, y1 = p.bbox
        if p.cell:
            pad = max(1.5, min(x0 - p.cell[0], 6))
            ax0, ax1 = p.cell[0] + pad, p.cell[2] - pad
            ay1 = p.cell[3] - max(1.0, min(p.cell[3] - y1, 4))
        else:
            ax0 = min(x0, body[0])
            ax1 = max(x1, body[2])
            ay1 = ph - 18
        if p.align == "left" or p.align == "justify":
            ax0 = x0  # never move the start of a left-aligned paragraph
        if p.align == "right":
            ax1 = x1
        # neighbours on the same rows
        for q in paras:
            if q is p:
                continue
            if _voverlap(q.bbox, (x0, y0, x1, y1)) > 0.3 * min(y1 - y0, q.bbox[3] - q.bbox[1]):
                if q.bbox[0] >= x1 - 1:
                    ax1 = min(ax1, q.bbox[0] - 6)
                elif q.bbox[2] <= x0 + 1:
                    ax0 = max(ax0, q.bbox[2] + 6)
        ax0, ax1 = min(ax0, x0), max(ax1, x1)
        # below: next paragraph / rule that overlaps horizontally
        for q in paras:
            if q is not p and q.bbox[1] >= y1 - 1 and _hoverlap(q.bbox, (ax0, 0, ax1, 0)) > 1:
                ay1 = min(ay1, q.bbox[1] - 1.5)
        for r in rules:
            if r[3] - r[1] < 3 and r[1] >= y1 - 0.5 and _hoverlap(r, (ax0, 0, ax1, 0)) > 4:
                ay1 = min(ay1, r[1] - 1.5)
        p.avail = (round(ax0, 2), round(y0, 2), round(ax1, 2), round(max(ay1, y1), 2))


def _drop_text_underlines(rules: list[tuple], lines: list[Line]) -> list[tuple]:
    """Underscore blanks (____) in a scan look like rules - they are text, not borders."""
    keep = []
    for r in rules:
        horizontal = (r[2] - r[0]) > (r[3] - r[1])
        inside = horizontal and any(
            l.bbox[1] - 1 <= (r[1] + r[3]) / 2 <= l.bbox[3] + 1 and r[0] >= l.bbox[0] - 3 and r[2] <= l.bbox[2] + 3
            for l in lines)
        if not inside:
            keep.append(r)
    return keep


# --------------------------------------------------------------------------- find_tables (PyMuPDF)
# MIRROR_TABLES=both (default): cells from detect_cells + cells from PyMuPDF page.find_tables().
# MIRROR_TABLES=own: only detect_cells, exactly as before this change.
TABLE_MODE = os.environ.get("MIRROR_TABLES", "both").strip().lower()


def _cells_from_find_tables(page: pymupdf.Page, rules: list[tuple]) -> list[tuple]:
    """Table cells found by page.find_tables(). Scans have no vector lines, so the rule
    segments already detected (from drawings or from the page image) are passed as add_lines."""
    extra = []
    for x0, y0, x1, y1 in rules:
        if x1 - x0 >= y1 - y0:
            y = (y0 + y1) / 2
            extra.append(((x0, y), (x1, y)))
        else:
            x = (x0 + x1) / 2
            extra.append(((x, y0), (x, y1)))
    try:
        found = page.find_tables(strategy="lines", add_lines=extra or None)
    except Exception:  # noqa: BLE001 - a failed table search must never stop the analysis
        return []
    pw, ph = page.rect.width, page.rect.height
    cells = []
    for t in found.tables:
        for c in t.cells:
            if not c:
                continue
            cw, ch = c[2] - c[0], c[3] - c[1]
            if cw >= 8 and ch >= 6 and cw * ch <= 0.5 * pw * ph:   # same size limits as detect_cells
                cells.append(tuple(float(v) for v in c))
    return cells


def _merge_cells(own: list[tuple], extra: list[tuple]) -> list[tuple]:
    """Keep every cell of detect_cells; add a find_tables cell only if no near-identical one exists."""
    out = list(own)
    for c in extra:
        if not any(all(abs(c[k] - d[k]) < 3 for k in range(4)) for d in out):
            out.append(c)
    return out


# --------------------------------------------------------------------------- entry
def analyze(doc: pymupdf.Document, progress=None, script_tags: bool = True, arabic: bool = False) -> DocModel:
    """arabic: the source is Arabic, which is read from right to left (ar_text.py; scans: ar_scan.py)."""
    pages = []
    for i, page in enumerate(doc):
        if page.rotation:
            page.remove_rotation()
        kind = classify_page(page)
        pw, ph = page.rect.width, page.rect.height
        img: Optional[np.ndarray] = None
        rule_mask: Optional[np.ndarray] = None
        if kind == "digital":
            rules = _rules_from_drawings(page)
        else:
            img = page_image(page)
            rules, rule_mask = rules_from_image(img, pw)
        cells = detect_cells(rules, pw, ph)
        if TABLE_MODE == "both":
            cells = _merge_cells(cells, _cells_from_find_tables(page, rules))
        pm = Page(number=i, width=pw, height=ph, kind=kind, cells=cells, rules=rules)
        if arabic and kind == "digital":
            from .ar_text import paragraphs as arabic_paragraphs
            pm.paragraphs, pm.skipped_lines = arabic_paragraphs(page, i, cells, rules, pw, ph)
        elif arabic:                                     # a scan: its text layer cannot be trusted, the picture is read
            from . import ar_scan
            pm.kind, pm.cells, pm.rules = "image_only", [], []
            if ar_scan.find():
                pm.paragraphs, pm.cells = ar_scan.paragraphs(page, i, pw, ph)
                pm.kind = "scanned" if pm.paragraphs else "image_only"
        elif kind != "image_only":
            lines, skipped = extract_lines(page, cells, script_tags)
            if kind == "scanned" and img is not None:
                scan_styles(lines, img, pw, rule_mask)
            if kind == "scanned":
                rules = _drop_text_underlines(rules, lines)
                pm.rules = rules
            pm.paragraphs = build_paragraphs(i, lines, cells, rules, pw, ph, kind)
            pm.skipped_lines = skipped
        pages.append(pm)
        if progress:
            progress(i + 1, doc.page_count)
    return DocModel(pages=pages)
