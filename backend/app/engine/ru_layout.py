"""Layout step for documents translated FROM Russian (V48). It takes the place of layout_regions.refine and image_text,
whose second reading knows only Dutch and English and turns Russian into Latin nonsense. The text itself was already read
by ru_ocr. What stays the same: column limits, repeated letterheads, and handwriting that was misread as text."""
from __future__ import annotations

import re
import statistics
from dataclasses import replace

import cv2
import numpy as np
import pymupdf

from . import analyze, dutch_scan, handwriting, stamps
from .layout_lock import exclude_header
from .layout_regions import _protected, _restrict, repeated_branding
from .sv_layout import _merge, descender_room

STAMP_RING = 0.3                                                         # text pages stay below 0.3, real stamps reach 0.33-0.73
TAG = re.compile(r"</?[bi]>")
# A line that opens a new clause: "2.1.6. В случае", "11. Действие", "1) ", "а) ", "• ", "- ". Not a date or an amount.
OPENS = re.compile(r"(?!\d{2}\.\d{2}\.(?:\d{4}|\d{2})\b)(?:\d{1,2}(?:\.\d{1,3}){1,4}[.,]?(?=\s*[А-ЯЁA-Z«\"~-])|\d{1,2}[.)]\s*(?=[А-ЯЁA-Z«])|[а-я]\)|стр\.?\s*\d+\s*из|[•▪●○–—-]\s)")


def even_sizes(pm) -> None:
    """One size for the running text: the height of a scanned line depends on the letters that happen to be in it."""
    letters = [(p.size, len(TAG.sub("", p.source))) for p in pm.paragraphs]
    if not letters:
        return
    body = statistics.median([s for s, n in letters for _ in range(n)] or [letters[0][0]])
    for p in pm.paragraphs:
        if abs(p.size - body) <= 0.25 * body:
            p.size = body


def drawings(page: pymupdf.Page, pm) -> list[tuple]:
    """Large line drawings (floor plans). Without this their thin lines count as pen strokes and are wiped out."""
    grey = page.get_pixmap(dpi=72, colorspace=pymupdf.csGRAY, alpha=False)
    ink = (np.frombuffer(grey.samples, np.uint8).reshape(grey.height, grey.stride)[:, :grey.width] < 140).astype(np.uint8)
    for x0, y0, x1, y1 in (ln["bbox"] for p in pm.paragraphs if len(TAG.sub("", p.source).split()) > 2 for ln in p.lines):
        ink[max(0, int(y0)):int(y1) + 1, max(0, int(x0)):int(x1) + 1] = 0
    ink[:, :int(0.03 * grey.width)] = 0                                   # the dark edge of the scan
    count, _, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(ink, np.ones((5, 5), np.uint8)))
    out, parts = [], []
    for x, y, w, h, _ in stats[1:count]:
        if max(w, h) > 20 and max(w, h) < 0.8 * max(pm.width, pm.height):
            parts.append(pymupdf.Rect(x, y, x + w, y + h))
        if w > 0.2 * pm.width and h > 0.1 * pm.height and 0.06 < w * h / (pm.width * pm.height) < 0.7 and y > 0.05 * pm.height:
            out.append(pymupdf.Rect(x, y, x + w, y + h))
    plans = [pymupdf.Rect(r) for r in stamps.merge(out)]
    for i in range(len(plans)):                                           # wings and walls that are not connected to it
        for _ in range(3):
            for r in parts:
                if (plans[i] + (-10, -10, 10, 10)).intersects(r):
                    plans[i] = plans[i] | r
    return [tuple(r) for r in stamps.merge(plans)] if plans else []


def round_stamps(page: pymupdf.Page, pm) -> list[tuple]:
    """Black round company stamps (about 4 cm across, in Russia on every signature page), also pale and broken ones that
    stamps.find misses: a circle counts when ink lies on most of its outline."""
    k = 1.5                                                               # pixels per point
    pix = page.get_pixmap(matrix=pymupdf.Matrix(k, k), colorspace=pymupdf.csGRAY, alpha=False)
    grey = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width].copy()
    for p in pm.paragraphs:                                               # running text is full of accidental circles
        if len(p.lines) > 1 or len(TAG.sub("", p.source).split()) > 7:
            for x0, y0, x1, y1 in (ln["bbox"] for ln in p.lines):
                grey[max(0, int(y0 * k)):int(y1 * k) + 1, max(0, int(x0 * k)):int(x1 * k) + 1] = 255
    ink = (grey < 150).astype(np.uint8)
    found = cv2.HoughCircles(cv2.GaussianBlur(grey, (5, 5), 0), cv2.HOUGH_GRADIENT, 1.5, 40 * k, param1=120, param2=40,
                             minRadius=int(42 * k), maxRadius=int(68 * k))
    angles = np.linspace(0, 2 * np.pi, 180, endpoint=False)
    cos, sin = np.cos(angles), np.sin(angles)

    def ring(x, y, r):
        xs, ys = (x + r * cos).round().astype(int), (y + r * sin).round().astype(int)
        ok = (xs >= 0) & (ys >= 0) & (xs < pix.width) & (ys < pix.height)
        return float(ink[ys[ok], xs[ok]].sum()) / len(angles)

    out = []
    for x, y, r in (found[0][:25] if found is not None else []):
        best = (ring(x, y, r), x, y, r)
        for step in (4, 2, 1):                                            # the first guess is a few points off
            for _ in range(4):
                _, x0, y0, r0 = best
                now = max((ring(x0 + dx * step, y0 + dy * step, r0 + dr * step), x0 + dx * step, y0 + dy * step, r0 + dr * step)
                          for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dr in (-1, 0, 1))
                if now[0] <= best[0]:
                    break
                best = now
        score, x, y, r = best
        if score > STAMP_RING and r > 40 * k:
            out.append(pymupdf.Rect((x - r) / k - 4, (y - r) / k - 4, (x + r) / k + 4, (y + r) / k + 4))
    return [tuple(r) for r in stamps.merge(out, 0)]


def _right(pm) -> float:
    edges = sorted(ln["bbox"][2] for p in pm.paragraphs for ln in p.lines)
    return edges[int(0.7 * (len(edges) - 1))] if edges else pm.width


def _line_texts(p, words) -> list[str]:
    out = []
    for ln in p.lines:
        x0, y0, x1, y1 = ln["bbox"]
        mine = sorted((w for w in words if y0 <= (w[1] + w[3]) / 2 <= y1 and x0 - 1 <= (w[0] + w[2]) / 2 <= x1 + 1), key=lambda w: w[0])
        out.append(" ".join(w[4] for w in mine))
    return out


def restyle(page: pymupdf.Page, pm) -> None:
    """Bold as ru_ocr.bold_lines decided it. The shared pixel measure takes dark spots of a poor scan for bold print."""
    spans = [s for b in page.get_text("dict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"]]
    if not spans or not all(s["font"].startswith("Times New Roman") for s in spans):
        return                                                            # not a layer written by ru_ocr
    heavy = [pymupdf.Rect(s["bbox"]) for s in spans if s["flags"] & 16 and s["text"].strip()]
    words = page.get_text("words")
    for p in pm.paragraphs:
        flags = [any((r & pymupdf.Rect(ln["bbox"])).height > 0.6 * r.height and r.x0 < ln["bbox"][2] and r.x1 > ln["bbox"][0] for r in heavy)
                 for ln in p.lines]
        p.bold = bool(flags) and all(flags)
        p.source = TAG.sub("", p.source)
        if any(flags) and not p.bold:
            p.source = " ".join(f"<b>{t}</b>" if f else t for f, t in zip(flags, _line_texts(p, words)) if t).replace("</b> <b>", " ")


def split_short_lines(page: pymupdf.Page, pm) -> None:
    """Address and bank blocks: a line that ends early, followed by one with a capital, is a line of its own."""
    right, out = _right(pm), []
    words = page.get_text("words")
    for p in pm.paragraphs:
        parts = [[p.lines[0]]] if p.lines else [[]]
        texts = _line_texts(p, words)
        for k in range(1, len(p.lines)):
            early = p.lines[k - 1]["bbox"][2] < right - 0.2 * pm.width
            if early and re.match(r"[«\"]?[А-ЯЁA-Z]", texts[k]) and not TAG.search(p.source) and p.cell is None:
                parts.append([])
            parts[-1].append(p.lines[k])
        if len(parts) == 1:
            out.append(p)
            continue
        done = 0
        for n, lines in enumerate(parts):
            text = " ".join(texts[done:done + len(lines)])
            done += len(lines)
            box = (min(ln["bbox"][0] for ln in lines), lines[0]["bbox"][1], max(ln["bbox"][2] for ln in lines), lines[-1]["bbox"][3])
            out.append(replace(p, id=p.id + (f"-{n}" if n else ""), source=text, lines=lines, bbox=box, indent=0.0, align="left",
                               avail=(box[0], box[1], max(box[2], p.avail[2]), box[3]), flags=list(p.flags)))
    pm.paragraphs = out


def _continues(a, b, right: float) -> bool:
    """b is the next line(s) of the paragraph a."""
    if a.cell != b.cell or not (a.translate and b.translate) or any(p.rich and p.rich.get("deleted") for p in (a, b)):
        return False
    first, last = TAG.sub("", b.source).strip(), TAG.sub("", a.source).strip()
    if not first or not last or OPENS.match(first) or abs(a.size - b.size) > 0.15 * max(a.size, b.size):
        return False
    gap = b.bbox[1] - a.bbox[3]
    if not -0.5 * a.size < gap < 0.7 * a.size:
        return False
    if min(a.bbox[2], b.bbox[2]) - max(a.bbox[0], b.bbox[0]) < 0.3 * min(a.bbox[2] - a.bbox[0], b.bbox[2] - b.bbox[0]):
        return False
    if a.lines[-1]["bbox"][2] < right - 1.5 * a.size:                     # the line above ends early: its paragraph is finished
        return False
    if first[0].islower():
        return True
    if last[-1] in ".:;!?":                                               # a new sentence: the same paragraph unless indented
        return b.bbox[0] - a.bbox[0] < 1.2 * a.size and len(a.lines) > 1
    return True


def join(pm) -> int:
    paras = sorted(pm.paragraphs, key=lambda p: (round(p.bbox[1]), p.bbox[0]))
    if not paras:
        return 0
    right = _right(pm)
    out, joined = [], 0
    for p in paras:
        above = [q for q in out if q.bbox[1] < p.bbox[1] and min(q.bbox[2], p.bbox[2]) > max(q.bbox[0], p.bbox[0])]
        prev = max(above, key=lambda q: q.bbox[3], default=None)
        if prev is None or not _continues(prev, p, right):
            out.append(p)
            continue
        if prev.bold != p.bold:                                           # "<b>ООО «…»</b>, в лице" + ordinary text
            for q in (prev, p):
                if q.bold:
                    q.source, q.bold = f"<b>{TAG.sub('', q.source)}</b>", False
        out[out.index(prev)] = _merge(prev, p)
        joined += 1
    pm.paragraphs = out
    return joined


def word_boxes(page: pymupdf.Page, pm) -> None:
    """Give every line the exact boxes of its words. The cleaner then erases, and protects from the handwriting removal,
    exactly the printed words; without them the ends of a line count as pen strokes."""
    words = [pymupdf.Rect(w[:4]) for w in page.get_text("words")]
    for p in pm.paragraphs:
        for line in p.lines:
            if line.get("words"):
                continue
            area = pymupdf.Rect(line["bbox"])
            inside = [w for w in words if area.y0 - 1 <= (w.y0 + w.y1) / 2 <= area.y1 + 1 and area.x0 - 1 <= (w.x0 + w.x1) / 2 <= area.x1 + 1]
            if inside:
                line["words"] = [[w.x0, w.y0, w.x1, w.y1] for w in inside]


def flag_numbers(paragraphs) -> int:
    """Clause numbers that break the sequence ("4.3" straight after "4.", "5.118" after "5.1.17") are probably misread.
    They are reported, never changed: the original may really skip a number."""
    before, found = None, 0
    for p in paragraphs:
        m = OPENS.match(TAG.sub("", p.source).strip())
        parts = tuple(int(n) for n in re.findall(r"\d+", m.group())) if m else ()
        if not parts or m.group().startswith("стр") or m.group().rstrip().endswith(")"):
            continue
        if before:
            i = next((k for k, (a, b) in enumerate(zip(before, parts)) if a != b), min(len(before), len(parts)))
            step = parts[i] - before[i] if i < min(len(before), len(parts)) else 1
            if not 1 <= step <= 2 or any(n > 2 for n in parts[i + (i < len(before)):]) or parts == before:
                p.flags.append("Clause number may be misread in the scan: compare it with the original page")
                found += 1
                continue
        before = parts
    return found


def refine(doc, model, progress=None) -> list[str]:
    notes = []
    repeated = repeated_branding(model)
    for pm in model.pages:
        if pm.kind != "scanned":
            _restrict(pm)
            continue
        if progress:
            progress(pm.number + 1, len(model.pages))
        exclude_header(pm)
        word_boxes(doc[pm.number], pm)
        plans = drawings(doc[pm.number], pm)
        if plans:
            pm.protected = list(pm.protected or []) + plans
            pm.paragraphs = [p for p in pm.paragraphs if not any(abs(pymupdf.Rect(p.bbox) & pymupdf.Rect(r)) > 0.5 * abs(pymupdf.Rect(p.bbox)) for r in plans)]
            notes.append(f"Page {pm.number + 1}: {len(plans)} drawing(s) kept exactly as in the original; text inside is not translated.")
        rings = [r for r in round_stamps(doc[pm.number], pm) if not any(pymupdf.Rect(r).intersects(q) for q in pm.protected or [])]
        if rings:
            pm.protected = list(pm.protected or []) + rings
            touched = [p for p in pm.paragraphs if any(pymupdf.Rect(p.bbox).intersects(r) for r in rings)]
            pm.paragraphs = [p for p in pm.paragraphs if p not in touched]
            pm.protected += [tuple(ln["bbox"]) for p in touched for ln in p.lines]              # kept whole, not half wiped
            notes.append(f"Page {pm.number + 1}: {len(rings)} round stamp(s) kept exactly as in the original. Text touching a stamp stays in "
                         "Russian: " + "; ".join(TAG.sub("", p.source)[:60] for p in touched))
        dutch_scan.form_ink(analyze.page_image(doc[pm.number], dutch_scan.DPI), pm)          # finds the pen marks
        marks = getattr(pm, "_hw_marks", None) or []
        misread = handwriting.garbage_ocr_blocks(pm, marks, pm._hw_scale) if marks else []
        removed = handwriting.mark_handwriting_blocks(pm, misread)
        pm.paragraphs = [p for p in pm.paragraphs if not _protected(p.source, p.bbox, pm, repeated)]
        even_sizes(pm)
        restyle(doc[pm.number], pm)
        split_short_lines(doc[pm.number], pm)
        for p in pm.paragraphs:                                           # the font of the new layer returns "-" as a soft hyphen
            p.source = p.source.replace("\u00ad", "-").replace("\u00a0", " ")
        join(pm)
        _restrict(pm)
        descender_room(pm)
        found = sum(m.verdict == "handwriting" for m in marks)
        if found:
            notes.append(f"Page {pm.number + 1}: {found} handwritten mark(s) removed ({removed} misread as text).")
    flag_numbers([p for pm in model.pages if pm.kind == "scanned" for p in sorted(pm.paragraphs, key=lambda p: p.bbox[1])])
    return notes
