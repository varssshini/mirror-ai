"""Dutch-English: printed text inside raster images and diagrams on born-digital pages.

A digital page's text layer does not contain words that are part of a picture (a chart,
a floor plan, a screenshot, a stamped table). `add_image_paragraphs` runs Tesseract over
each embedded picture, creates ordinary paragraphs for the printed lines it finds (ids
contain "-img"), so they are translated like any other block, and `erase_image_text`
removes the original words from the picture's pixels (colour-aware inpainting, only under
the recognised words) so the translation can be typeset in their place.

Everything degrades safely: without Tesseract or the Dutch language pack the page keeps
its picture untouched and a review note says so.
"""
from __future__ import annotations

import csv
import io
import os
import re
import shutil
import statistics
import subprocess
from collections import defaultdict

import cv2
import numpy as np

from .model import Paragraph

DPI = 300
MIN_CONF = 70
TAGS = re.compile(r"</?[bi]>")


def _tesseract_exe() -> str:
    return os.getenv("TESSERACT_CMD") or shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def _lang_for(source: str, exe: str) -> str:
    wanted = "nld" if source == "nl" else "eng"
    langs = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=15, check=True).stdout.split()
    if wanted not in langs:
        raise RuntimeError("Missing OCR language " + wanted)
    return wanted + ("+eng" if wanted == "nld" and "eng" in langs else "")


def ocr_lines(img_rgb: np.ndarray, lang: str, exe: str | None = None, dpi: int = DPI):
    """Tesseract word boxes grouped into lines. Boxes are in points relative to the image."""
    exe = exe or _tesseract_exe()
    ok, png = cv2.imencode(".png", cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR))
    if not ok:
        return []
    out = subprocess.run([exe, "stdin", "stdout", "-l", lang, "--psm", "11", "tsv"], input=png.tobytes(),
                         capture_output=True, timeout=120, check=True).stdout.decode("utf-8", errors="replace")
    k = 72.0 / dpi
    groups = defaultdict(list)
    for row in csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row.get("level") != "5" or not text:
            continue
        x, y, w, h = (int(row[c]) for c in ("left", "top", "width", "height"))
        if w <= 0 or h <= 0:
            continue
        groups[(row["block_num"], row["par_num"], row["line_num"])].append(
            (text, (x * k, y * k, (x + w) * k, (y + h) * k), float(row["conf"])))
    lines = []
    for words in groups.values():
        words.sort(key=lambda w: w[1][0])
        conf = statistics.mean(w[2] for w in words)
        text = " ".join(w[0] for w in words)
        if conf >= MIN_CONF and sum(c.isalpha() for c in text) >= 2:
            x0 = min(w[1][0] for w in words); y0 = min(w[1][1] for w in words)
            x1 = max(w[1][2] for w in words); y1 = max(w[1][3] for w in words)
            lines.append({"text": text, "box": (x0, y0, x1, y1), "words": words, "conf": conf})
    lines.sort(key=lambda l: (round(l["box"][1] / 3), l["box"][0]))
    return lines


def group_lines(lines):
    """Join vertically adjacent, left-aligned lines of one caption/label into one block."""
    blocks = []
    for l in lines:
        h = l["box"][3] - l["box"][1]
        for b in blocks:
            last = b[-1]
            lh = last["box"][3] - last["box"][1]
            gap = l["box"][1] - last["box"][3]
            if -0.2 * h <= gap <= 0.7 * max(h, lh) and abs(l["box"][0] - b[0]["box"][0]) <= 0.8 * max(h, lh) \
                    and 0.7 <= h / max(lh, 1e-6) <= 1.4:
                b.append(l)
                break
        else:
            blocks.append([l])
    return blocks


def _paragraph(page_no: int, tag: str, block, image_rect) -> Paragraph:
    ox, oy = image_rect[0], image_rect[1]
    lines = []
    for l in block:
        b = (l["box"][0] + ox, l["box"][1] + oy, l["box"][2] + ox, l["box"][3] + oy)
        lines.append({"bbox": b, "baseline": b[3] - 0.2 * (b[3] - b[1]),
                      "words": [[w[1][0] + ox, w[1][1] + oy, w[1][2] + ox, w[1][3] + oy] for w in l["words"]],
                      "image": [float(v) for v in image_rect]})
    x0 = min(l["bbox"][0] for l in lines); y0 = min(l["bbox"][1] for l in lines)
    x1 = max(l["bbox"][2] for l in lines); y1 = max(l["bbox"][3] for l in lines)
    height = statistics.median(l["bbox"][3] - l["bbox"][1] for l in lines)
    size = max(5.0, min(40.0, height / 0.82))
    pitch = (lines[1]["baseline"] - lines[0]["baseline"]) if len(lines) > 1 else size * 1.2
    ir = image_rect
    avail = (x0, y0, max(x1, min(ir[2], x1 + 0.35 * (x1 - x0))), min(ir[3], y1 + 0.5 * height))
    return Paragraph(id=tag, page=page_no, bbox=(x0, y0, x1, y1), avail=avail,
                     source=" ".join(l["text"] for l in block), lines=lines, size=size, family="sans",
                     align="left", pitch=pitch, flags=["Text inside an image: verify against the original picture"])


def add_image_paragraphs(doc, model, source: str, progress=None) -> list[str]:
    """Create paragraphs for printed text inside embedded pictures on digital pages."""
    import pymupdf
    notes: list[str] = []
    wanted = [pm for pm in model.pages if pm.kind == "digital"]
    pending = []
    for pm in wanted:
        page = doc[pm.number]
        try:
            infos = page.get_image_info()
        except Exception:  # noqa: BLE001
            infos = []
        page_area = pm.width * pm.height
        for im in infos:
            r = pymupdf.Rect(im["bbox"]) & page.rect
            if r.is_empty or r.width < 50 or r.height < 18 or abs(r) < 0.004 * page_area:
                continue
            if any(r.intersects(pymupdf.Rect(q)) and abs(r & pymupdf.Rect(q)) > 0.5 * abs(r) for q in pm.protected):
                continue
            pending.append((pm, page, r))
    if not pending:
        return notes
    try:
        exe = _tesseract_exe()
        lang = _lang_for(source, exe)
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        pages = sorted({pm.number + 1 for pm, _, _ in pending})
        return [f"Page(s) {', '.join(map(str, pages))}: text inside images was not translated because OCR is unavailable "
                f"(install Tesseract with the Dutch 'nld' and English 'eng' data, or set TESSERACT_CMD). {exc}"]
    counts = defaultdict(int)
    for n, (pm, page, rect) in enumerate(pending):
        if progress:
            progress(n + 1, len(pending))
        try:
            pix = page.get_pixmap(clip=rect, dpi=DPI, alpha=False, annots=False)
            img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].copy()
            lines = ocr_lines(img, lang, exe)
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
            notes.append(f"Page {pm.number + 1}: image text could not be read ({exc}); picture kept unchanged.")
            continue
        existing = [pymupdf.Rect(p.bbox) for p in pm.paragraphs]
        prot = [pymupdf.Rect(q) for q in pm.protected]
        kept = []
        for l in lines:
            b = pymupdf.Rect(l["box"][0] + rect.x0, l["box"][1] + rect.y0, l["box"][2] + rect.x0, l["box"][3] + rect.y0)
            # Words that are also in the text layer, or in the protected letterhead, are not image text.
            if any(abs(b & e) > 0.25 * abs(b) for e in existing) or any(b.intersects(q) for q in prot):
                continue
            kept.append(l)
        for k, block in enumerate(group_lines(kept)):
            ident = f"p{pm.number}-img{n}-{k}"
            pm.paragraphs.append(_paragraph(pm.number, ident, block, (rect.x0, rect.y0, rect.x1, rect.y1)))
            counts[pm.number] += 1
    for number, c in sorted(counts.items()):
        notes.append(f"Page {number + 1}: {c} text block(s) found inside images/diagrams and translated; check them against the picture.")
    for pm in wanted:
        pm.paragraphs.sort(key=lambda p: (round(p.bbox[1] / 4), p.bbox[0]))
    return notes


def clean_picture(original: np.ndarray, words_pt, scale: float) -> np.ndarray:
    """Inpaint only the pixels of the recognised words (boxes in points relative to the picture)."""
    from .layout_clean import erase_words
    out = original.copy()
    erase_words(out, original, words_pt, np.zeros(original.shape[:2], np.uint8), scale)
    return out


def erase_image_text(page, paragraphs) -> int:
    """Inpaint the recognised words under each image-text paragraph, then lay the cleaned
    picture over the original at the same rectangle. Returns the number of pictures cleaned."""
    import pymupdf
    by_image = defaultdict(list)
    for p in paragraphs:
        for ln in p.lines:
            if ln.get("image") and ln.get("words"):
                by_image[tuple(ln["image"])].append(ln["words"])
    cleaned = 0
    for key, groups in by_image.items():
        rect = pymupdf.Rect(key)
        pix = page.get_pixmap(clip=rect, dpi=DPI, alpha=False, annots=False)
        original = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3].copy()
        words = [[w[0] - rect.x0, w[1] - rect.y0, w[2] - rect.x0, w[3] - rect.y0] for g in groups for w in g]
        out = clean_picture(original, words, pix.width / rect.width)
        ok, buf = cv2.imencode(".png", cv2.cvtColor(out, cv2.COLOR_RGB2BGR))
        if not ok:
            continue
        page.insert_image(rect, stream=buf.tobytes(), overlay=True)
        cleaned += 1
    return cleaned
