"""Scanned Arabic pages (Arabic source only, V55).

The hidden text of such scans is not used: in the first client file it said 5341 for the year 1435. The picture is read:
  picture()   every printed line of every table cell is found on the picture itself (background, letters, lines, colours)
  read()      Tesseract reads each line alone: words with the Arabic data, Latin lines and ALL figures with the English data,
              because the Arabic data drops digits without noticing ("2025-12-2" for 2025-12-12, at 95 % confidence).
              Arabic-Indic digits are told by their shape. Where the readings of a figure disagree, the block is marked.
  page_text() lines -> words in reading order, right to left, with the table cell they stand in (ar_text.py does the rest)
  clean()     takes the replaced words off the picture; colours, lines, logos and all figures stay as printed
The program is looked for in `ocr_ar`, then `ocr_ru` and the usual places; the Arabic data only in `ocr_ar/tessdata`."""
from __future__ import annotations

import csv
import io
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import pymupdf

from .model import Line, Word, retyped
from .pl_ocr import ROOT, _candidates, _version

OWN = ROOT / "ocr_ar"
FORM_DIGITS = Path(__file__).with_name("ar_form_digits.npz")
DATA = OWN / "tessdata"
WORKERS = max(2, min(6, (os.cpu_count() or 4) - 2))
MISSING = ("This Arabic PDF is a scan, and the Arabic text recognition is not installed. Put ara.traineddata and eng.traineddata "
           "in the folder 'ocr_ar/tessdata' of Mirror AI, then try again. Nothing was sent to the AI and nothing was charged.")
FIGURES = "Check the figures against the original: they could not be read from the scan with certainty"
UNREAD = "Beside this text there is print on the scan that could not be read. It was left as it is: check whether it needs translation"
WORDS = "Check this text against the original: the scan is hard to read here"
FORM = "scan-form"                                       # Paragraph.font of a cell in a form row: it keeps its alignment
_AR = re.compile("[\u0621-\u064a]")
_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_TO_INDIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
_DOT = "٠"
_CLAUSE_NO = re.compile(r"\d{1,2}(?:[/.-]\d{1,2}){1,3}")
_FIGURE = re.compile(r"[\d.,/:+\-()%\s]*\d[\d.,/:+\-()%\s]*")


@lru_cache(maxsize=1)
def find() -> str | None:
    """The Tesseract program, when the Arabic data is there too."""
    if not all((DATA / f"{x}.traineddata").exists() for x in ("ara", "eng")):
        return None
    own = [str(ROOT / d / n) for d in ("ocr_ar", "ocr_ru") for n in ("tesseract.exe", "tesseract") if (ROOT / d / n).exists()]
    return next((exe for exe in own + list(_candidates()) if (_version(exe) or (0, 0))[0] >= 4), None)


# ---------------------------------------------------------------- the picture
def _odd(v: float) -> int:
    return int(v) | 1


def split(img: np.ndarray, u: float) -> tuple[np.ndarray, np.ndarray]:
    """-> (background without print, strength of the print). u = 1 at 150 dpi.
    A surface is a spot with one colour all around. Behind a letter lies the surface next to it in the same row: tables, bars
    and headings run across the page, and text may stand close above another colour."""
    k = np.ones((_odd(9 * u),) * 2, np.uint8)
    spread = np.max([cv2.subtract(cv2.dilate(img[:, :, c].copy(), k), cv2.erode(img[:, :, c].copy(), k)) for c in range(3)], axis=0)
    plain = cv2.dilate((spread < 14).astype(np.uint8), k) > 0
    H, W = plain.shape
    col = np.arange(W)
    left = np.maximum.accumulate(np.where(plain, col, -10 ** 6), axis=1)
    right = np.minimum.accumulate(np.where(plain, col, 10 ** 6)[:, ::-1], axis=1)[:, ::-1]
    near = np.where(col - left <= right - col, left, right)
    none = (near < 0) | (near >= W)
    bg = img[np.arange(H)[:, None], np.clip(near, 0, W - 1)]
    if none.any():                                                   # a row without a plain spot, uneven paper
        soft = np.dstack([cv2.medianBlur(img[:, :, c].copy(), _odd(31 * u)) for c in range(3)])
        bg[none] = soft[none]
    ink = cv2.absdiff(img, bg).max(2)
    ink[plain] = 0
    return bg, ink


def drawings(img: np.ndarray, ink: np.ndarray, u: float) -> list[tuple]:
    """Logos: small spots of solid dark or strong colour, with the large letters that stand by them. The lettering in and
    close to a logo is part of it and is not translated."""
    k = np.ones((_odd(5 * u),) * 2, np.uint8)
    spread = np.max([cv2.subtract(cv2.dilate(img[:, :, c].copy(), k), cv2.erode(img[:, :, c].copy(), k)) for c in range(3)], axis=0)
    n, lab, st, mid = cv2.connectedComponentsWithStats((spread < 30).astype(np.uint8), connectivity=8)
    tones = np.stack([np.bincount(lab.ravel(), img[:, :, c].ravel(), n) for c in range(3)], 1) / np.maximum(st[:, 4:5], 1)
    page = np.median(img[::7, ::7].reshape(-1, 3), axis=0)
    small = (st[:, 2] < 60 * u) & (st[:, 3] < 60 * u) & (st[:, 4] >= 3) & (np.abs(tones - page).max(1) > 60)
    small[0] = False
    for i in np.nonzero((st[:, 2] > 120 * u) & (np.abs(tones - page).max(1) > 12))[0]:
        if i:                                                        # the inside of a letter on a coloured bar is no spot
            x, y, w, h, _ = st[i]
            small &= ~((np.abs(tones - tones[i]).max(1) < 40) & (mid[:, 0] > x) & (mid[:, 0] < x + w) & (mid[:, 1] > y) & (mid[:, 1] < y + h))
    spots = small[lab]
    _, big, bs, _ = cv2.connectedComponentsWithStats((ink > 45).astype(np.uint8), connectivity=8)
    large = (bs[:, 3] > 34 * u) & (bs[:, 2] > 8 * u) & (bs[:, 2] < 300 * u) & (bs[:, 3] < 200 * u)
    large[0] = False
    mark = (spots | large[big]).astype(np.uint8)
    reach = _odd(25 * u)
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(mark, np.ones((reach, reach), np.uint8)), connectivity=8)
    solid = np.bincount(lab[spots], minlength=n)
    edge = reach // 2
    return [(int(x) + edge, int(y) + edge, int(x + w) - edge, int(y + h) - edge) for i, (x, y, w, h, _) in enumerate(st)
            if i and solid[i] > 80 * u * u and w - 2 * edge > 28 * u and h - 2 * edge > 28 * u]


class Piece:
    """One printed line of one cell."""
    __slots__ = ("box", "mask", "words", "conf", "kind", "flags", "color", "bold", "size", "cell", "form", "tall", "thick",
                 "others", "at", "bar")

    def __init__(self, box, mask):
        self.box, self.mask = box, mask
        self.words, self.conf, self.kind, self.flags = [], 0.0, "", []
        self.others, self.at = None, (0, 0)                          # print of other lines that reaches into this box
        self.color, self.bold, self.size, self.cell, self.form = 0, False, 0.0, None, False
        self.bar = None                                              # top of the coloured bar a heading stands on


def _boxes(labels, mask, n):
    ys, xs = np.nonzero(mask)
    lab = labels[ys, xs]
    b = np.zeros((n, 4), int)
    b[:, :2] = 10 ** 6
    np.minimum.at(b[:, 0], lab, xs)
    np.minimum.at(b[:, 1], lab, ys)
    np.maximum.at(b[:, 2], lab, xs + 1)
    np.maximum.at(b[:, 3], lab, ys + 1)
    return b, np.bincount(lab, minlength=n)


def pieces(ink: np.ndarray, u: float, logos=()) -> list[Piece]:
    n, lab, st, _ = cv2.connectedComponentsWithStats((ink > 45).astype(np.uint8), connectivity=8)
    w, h, area = st[:, 2], st[:, 3], st[:, 4]
    art = (h > 34 * u) | (w > 150 * u) | ((h <= 3 * u) & (w > 16 * u))
    art[0] = False
    letters = ~art & (area >= 2)
    letters[0] = False
    small = letters[lab].astype(np.uint8)
    join = cv2.dilate(small, np.ones((1, _odd(13 * u)), np.uint8))
    join = cv2.dilate(join, np.ones((_odd(5 * u), 1), np.uint8))
    n, lab, _, _ = cv2.connectedComponentsWithStats(join, connectivity=8)
    box, count = _boxes(lab, small, n)
    out = []
    for i in range(1, n):
        if count[i] < 8 * u:
            continue
        x0, y0, x1, y1 = box[i]
        m = (lab[y0:y1, x0:x1] == i) & (small[y0:y1, x0:x1] > 0)
        if any(max(0, min(x1, g[2] + 20 * u) - max(x0, g[0] - 20 * u)) * max(0, min(y1, g[3] + 28 * u) - max(y0, g[1] - 20 * u))
               > 0.5 * (x1 - x0) * (y1 - y0) for g in logos):
            continue
        cuts, height = [0], y1 - y0
        if height > 34 * u:                                          # lines so close that their marks touch
            rows = np.convolve(m.sum(1).astype(float), np.ones(3) / 3, "same")
            k = max(2, round(height / (22.4 * u)))
            for q in range(1, k):
                lo, hi = int(q * height / k - 6 * u), int(q * height / k + 7 * u)
                cuts.append(lo + int(np.argmin(rows[lo:hi])))
        cuts.append(height)
        for a, b in zip(cuts, cuts[1:]):
            ys, xs = np.nonzero(m[a:b])
            if len(ys) < 8 * u:
                continue
            bx = (int(x0 + xs.min()), int(y0 + a + ys.min()), int(x0 + xs.max() + 1), int(y0 + a + ys.max() + 1))
            out.append(Piece(bx, m[bx[1] - y0:bx[3] - y0, bx[0] - x0:bx[2] - x0]))
    owner = np.zeros(ink.shape, np.int32)
    for i, p in enumerate(out, 1):
        x0, y0, x1, y1 = p.box
        owner[y0:y1, x0:x1][p.mask] = i
    for i, p in enumerate(out, 1):
        p.at = (max(0, p.box[0] - 1), max(0, p.box[1] - 1))
        part = owner[p.at[1]:p.box[3] + 1, p.at[0]:p.box[2] + 1]
        other = (part > 0) & (part != i)
        p.others = other if other.any() else None
    return out


def _looks(img, ink, ps: list[Piece], u: float) -> None:
    """Colour, bold and size of every line."""
    for p in ps:
        x0, y0, x1, y1 = p.box
        part, strength = img[y0:y1, x0:x1], ink[y0:y1, x0:x1]
        core = p.mask & (strength >= np.percentile(strength[p.mask], 80))
        r, g, b = (int(v) for v in np.median(part[core], axis=0))
        p.color = r << 16 | g << 8 | b
        m = p.mask.astype(np.uint8)
        weight = float((strength[p.mask] / max(1.0, float(np.percentile(strength[p.mask], 95)))).sum())
        edge = sum(cv2.arcLength(c, True) for c in cv2.findContours(m, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0])
        p.thick = 2 * weight / max(1.0, edge)
        st = cv2.connectedComponentsWithStats(m, connectivity=8)[2][1:]
        bars = [h for _, _, w, h, _ in st if h > 6 * u and w < 0.75 * h]
        p.tall = float(np.median(bars)) if bars else 0.0
    wide = [p for p in ps if p.box[2] - p.box[0] > 25 * u]
    thick = float(np.median([p.thick for p in wide])) if wide else 1.0
    tall = float(np.median([p.tall for p in wide if p.tall])) if any(p.tall for p in wide) else 11 * u
    for p in ps:
        p.bold = p.thick > 1.25 * thick
        ratio = p.tall / tall if p.tall else 1.0
        p.size = tall / 0.70 * (ratio if ratio > 1.22 or ratio < 0.75 else 1.0)


# ---------------------------------------------------------------- reading
def _crop(ink, p: Piece, x0=None, x1=None, zoom=3.0) -> np.ndarray:
    a, b = (p.box[0] if x0 is None else x0), (p.box[2] if x1 is None else x1)
    c, d = max(0, p.box[1] - 1), p.box[3] + 1
    a, b = max(0, a - 1), b + 1
    g = ink[c:d, a:b].astype(float)
    if p.others is not None:
        g[p.others[c - p.at[1]:d - p.at[1], a - p.at[0]:b - p.at[0]]] = 0
    g = 255 - np.clip(g * 255 / max(80.0, float(np.percentile(g, 99.5))), 0, 255)
    g = cv2.copyMakeBorder(g.astype(np.uint8), 7, 7, 7, 7, cv2.BORDER_CONSTANT, value=255)
    return cv2.resize(g, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)


_TURN = BoundedSemaphore(WORKERS)                        # never more programs than that at once, whatever asks for them


def _together(ocr, jobs: list[tuple]) -> list:
    """Independent readings at the same time. jobs: [(pictures, language, psm)]"""
    with ThreadPoolExecutor(len(jobs) or 1) as pool:
        return list(pool.map(lambda job: ocr(*job), jobs))


def _tesseract(exe: str, crops: list, lang: str, psm: int) -> list[list]:
    """One start of the program for many small pictures. -> per picture [(text, confidence, left, right)]"""
    with tempfile.TemporaryDirectory(prefix="ar_scan_") as folder:
        names = []
        for i, c in enumerate(crops):
            names.append(f"{i:04}.png")
            Path(folder, names[-1]).write_bytes(cv2.imencode(".png", c)[1].tobytes())
        Path(folder, "list.txt").write_text("\n".join(names), encoding="ascii")
        with _TURN:
            run = subprocess.run([exe, "list.txt", "stdout", "-l", lang, "--psm", str(psm), "--dpi", "450", "--tessdata-dir", str(DATA),
                                  "-c", "tessedit_create_tsv=1"], cwd=folder, capture_output=True, timeout=600,
                                 env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    if run.returncode:
        raise RuntimeError("Arabic text recognition failed: " + run.stderr.decode(errors="replace")[:200])
    out: list[list] = [[] for _ in crops]
    for r in csv.DictReader(io.StringIO(run.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = re.sub("[\u200e\u200f\u202a-\u202e]", "", r.get("text") or "").strip()
        if r.get("level") == "5" and text:
            left = int(r["left"])
            out[int(r["page_num"]) - 1].append((text, float(r["conf"]), left, left + int(r["width"])))
    return out


def tesseract(crops: list, lang: str, psm: int = 7) -> list[list]:
    """The same for any number of pictures, shared out evenly over several programs."""
    exe = find()
    if not crops:
        return []
    order = sorted(range(len(crops)), key=lambda i: -crops[i].shape[1])
    n = min(WORKERS, 1 + len(crops) // 8)                            # starting the program costs as much as reading some words
    parts = [part for part in (order[k::n] for k in range(n)) if part]
    out: list = [None] * len(crops)
    with ThreadPoolExecutor(WORKERS) as pool:
        for part, got in zip(parts, pool.map(lambda part: _tesseract(exe, [crops[i] for i in part], lang, psm), parts)):
            for i, words in zip(part, got):
                out[i] = words
    return out


@lru_cache(maxsize=1)
def _shapes() -> list[tuple[str, bool, np.ndarray, float]]:
    """(digit, Arabic-Indic?, its shape, width / height) from the fonts of this computer."""
    out = []
    for name in ("bahnschrift.ttf", "arial.ttf", "tahoma.ttf", "segoeui.ttf", "segoeuib.ttf", "calibri.ttf", "arialbd.ttf"):
        path = Path("C:/Windows/Fonts", name)
        if not path.exists():
            continue
        font = pymupdf.Font(fontfile=str(path))
        for indic, digits in ((False, "0123456789/()%"), (True, "٠١٢٣٤٥٦٧٨٩/()")):
            for value, c in zip("0123456789/()%", digits):
                if not font.has_glyph(ord(c)):
                    continue
                doc = pymupdf.open()
                page = doc.new_page(width=80, height=80)
                w = pymupdf.TextWriter(page.rect)
                w.append((20, 60), c, font=font, fontsize=48)
                w.write_text(page)
                pix = page.get_pixmap(colorspace=pymupdf.csGRAY)
                g = 255 - np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width]
                ys, xs = np.nonzero(g > 100)
                if len(ys):
                    part = g[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
                    out.append((value, indic, _norm(part), part.shape[1] / part.shape[0]))
                doc.close()
    if FORM_DIGITS.exists():                                         # the Saudi standard lease (Ejar): flat 2, 3, 4 and a 5 like a 0
        stored = np.load(FORM_DIGITS)
        out += [(str(v), True, _norm(g), float(r)) for v, g, r in zip(stored["value"], stored["shape"], stored["ratio"])]
    return out


def _norm(g: np.ndarray) -> np.ndarray:
    v = cv2.resize(g.astype(np.float32), (16, 24), interpolation=cv2.INTER_AREA)
    v = cv2.GaussianBlur(v, (3, 3), 0)
    v -= v.mean()
    return v / (np.linalg.norm(v) or 1.0)


@lru_cache(maxsize=2)
def _table(indic: bool) -> tuple[list[str], np.ndarray, np.ndarray]:
    """The patterns of _shapes() as one matrix."""
    rows = sorted((q for q in _shapes() if q[1] is indic), key=lambda q: q[0], reverse=True)
    return [q[0] for q in rows], np.array([q[2].ravel() for q in rows], np.float32).reshape(len(rows), -1), np.array([q[3] for q in rows], np.float32)


def _by_shape(ink, p: Piece, x0: int, x1: int) -> tuple[str, bool, float]:
    """The figures of one word told by their shapes, from left to right. -> (text, Arabic-Indic?, certainty 0..1)"""
    if min(x1, p.box[2]) <= max(x0, p.box[0]):
        return "", False, 0.0
    x0 = max(x0, p.box[0])
    m = p.mask[:, x0 - p.box[0]:x1 - p.box[0]].astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    parts = sorted((tuple(int(v) for v in st[i]) + (i,) for i in range(1, n) if st[i][4] >= 2), key=lambda s: s[0] + s[2] / 2)
    if not parts or not _shapes():
        return "", False, 0.0
    full = max(s[3] for s in parts)
    base = max(s[1] + s[3] for s in parts)
    found: dict = {False: [], True: []}

    def match(x, y, w, h, i, indic):
        g = ink[p.box[1] + y:p.box[1] + y + h, x0 + x:x0 + x + w].astype(np.float32) * (lab[y:y + h, x:x + w] == i)
        v, shape = _norm(g), w / h
        signs, table, ratio = _table(indic)
        if not signs:
            return "?", 0.0
        score = table @ v.ravel() - 0.5 * np.abs(shape - ratio)
        k = int(np.argmax(score))
        return signs[k], float(score[k])

    for x, y, w, h, _, i in parts:
        for indic in found:
            if h < 0.45 * full:
                low = y + h / 2 > base - 0.25 * full                 # a full stop; the Arabic zero is a dot at half height
                found[indic].append(("-" if w > 1.4 * h and not low else "." if low else _DOT if indic else ".", 0.8))
                continue
            got = [match(x, y, w, h, i, indic)]
            if got[0][1] < 0.75 and w > 4:                           # a dash or a full stop may touch the digit after it
                rows = [np.nonzero(lab[y:y + h, k] == i)[0] for k in range(x, x + w)]
                cut = next((k for k, v in enumerate(rows) if len(v) > 0.35 * h), 0)
                if 2 <= cut < 0.6 * w and w - cut > 1:
                    high, low = min(v.min() for v in rows[:cut]), max(v.max() for v in rows[:cut])
                    rest = match(x + cut, y, w - cut, h, i, indic)
                    if high > 0.3 * h and low - high < 0.3 * h and rest[1] > 0.8:
                        got = [("." if high > 0.75 * h else "-", 0.8), rest]
                if len(got) == 1 and w > 0.8 * h:                    # two digits that touch
                    pairs = [(match(x, y, k, h, i, indic), match(x + k, y, w - k, h, i, indic)) for k in range(int(0.3 * w), int(0.7 * w) + 1)]
                    pair = max(pairs, key=lambda q: q[0][1] + q[1][1])
                    if min(pair[0][1], pair[1][1]) > 0.72:
                        got = list(pair)
            found[indic] += got
    score = {k: sum(s for _, s in v) / len(v) for k, v in found.items()}
    indic = score[True] > score[False]
    return "".join(c for c, _ in found[indic]), indic, score[indic]


def _words_at(p: Piece, u: float) -> list[tuple[int, int]]:
    """The words of a line as [left, right) on the page, by the gaps between them."""
    seen = p.mask.any(0)
    out, start, gap = [], None, 0
    for x, on in enumerate(seen):
        if on:
            if start is None:
                start = x
            end, gap = x + 1, 0
        elif start is not None:
            gap += 1
            if gap >= 3.6 * u:
                out.append((p.box[0] + start, p.box[0] + end))
                start = None
    if start is not None:
        out.append((p.box[0] + start, p.box[0] + end))
    return out


def _close_number(ink, p: Piece, u: float) -> tuple[int, int] | None:
    """A clause number that almost touches its first word: letter by letter from the margin, as long as it reads as a number."""
    st = cv2.connectedComponentsWithStats(p.mask.astype(np.uint8), connectivity=8)[2][1:]
    lefts = sorted({int(q[0]) + p.box[0] for q in st if q[4] >= 2 and q[0] + p.box[0] > p.box[2] - 52 * u}, reverse=True)
    best = None
    for x in lefts[2:8]:
        shape, indic, sure = _by_shape(ink, p, x, p.box[2])
        if indic and sure > 0.85 and re.fullmatch(r"[0-9][0-9٠]?(?:-[0-9٠]{1,2})+", shape) and int(shape.split("-")[0].replace(_DOT, "0")) <= 16:
            best = (x, p.box[2])
    return best


def _once_more(ink, ps: list[Piece], u: float, zoom: float, ocr) -> None:
    """Short words that were read badly are read again without their list number, one word at a time and in other sizes."""
    poor = []
    for p in ps:
        text = "".join(w[0] for w in p.words)
        if p.box[3] - p.box[1] < 8 * u or p.box[2] - p.box[0] < 9 * u or p.kind not in ("", "arabic") \
                or p.kind and (p.conf >= 72 or len(_AR.findall(text)) > 12):
            continue
        spans = _words_at(p, u)
        head = 1 if len(spans) > 1 and (re.match(r"[\d.]+$", p.words[0][0]) if p.words else False) else 0
        first = max(spans) if spans else (0, 0)
        if not head and len(spans) > 1 and first[1] - first[0] < 12 * u:             # "8." that was read as part of the word
            shape, indic, _ = _by_shape(ink, p, *first)
            if indic and re.fullmatch(r"\.?[1-9]\.?", shape):
                p.words, head = [(_digits(shape), 60.0, float(first[0]), float(first[1])), *p.words], 1
        body = sorted(spans, reverse=True)[head:]
        if body and len(body) <= 3:
            poor.append((p, p.words[:head], (body[-1][0], body[0][1])))
    best: dict = {}
    ways = ((8, 1.0), (7, 0.8), (8, 1.35), (13, 0.7))
    answers = _together(ocr, [([_crop(ink, p, *s, zoom=zoom * z) for p, _, s in poor], "ara", psm) for psm, z in ways])
    for (_, z), answer in zip(ways, answers):
        for k, words in enumerate(answer):
            words = [(t.strip("|"), c, a / (zoom * z) - 8 + poor[k][2][0], b / (zoom * z) - 8 + poor[k][2][0]) for t, c, a, b in words]
            words = [w for w in words if re.search(r"[^\W_]", w[0])]
            if sum(len(_AR.findall(w[0])) for w in words) >= 2 and _mean(words) > _mean(best.get(k, [])):
                best[k] = words
    for k, (p, head, _) in enumerate(poor):
        old = [w for w in p.words if w not in head]
        if k in best and _mean(best[k]) > max(45, _mean(old)):
            p.kind, p.words = "arabic", head + sorted(best[k], key=lambda w: -(w[2] + w[3]))
            p.conf = _mean(best[k])
            p.flags = [WORDS] if p.conf < 85 else []


def _in_brackets(ink, p: Piece, w: tuple, u: float) -> tuple | None:
    """"1)" where (12) is printed close to a word: the whole figure between its brackets, told by its shape."""
    st = cv2.connectedComponentsWithStats(p.mask.astype(np.uint8), connectivity=8)[2][1:]
    lo = [int(q[0]) + p.box[0] for q in st if w[2] - 22 * u < q[0] + p.box[0] <= w[2] + 2]
    hi = [int(q[0] + q[2]) + p.box[0] for q in st if w[3] - 2 <= q[0] + q[2] + p.box[0] < w[3] + 22 * u]
    best = None
    for a in lo:
        for b in hi:
            shape, _, sure = _by_shape(ink, p, a, b)
            if re.fullmatch(r"\([0-9٠]{1,4}\)", shape) and sure > max(0.8, best[1] if best else 0):
                best = (shape.replace(_DOT, "0"), 100 * sure, float(a), float(b))
    return best


def _mean(words) -> float:
    size = sum(len(w[0]) for w in words)
    return sum(w[1] * len(w[0]) for w in words) / size if size else 0.0


def _over(a, b) -> float:
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))


def _digits(text: str) -> str:
    return "".join(c for c in text if c.isdigit())


def read(ink: np.ndarray, ps: list[Piece], u: float, ocr=tesseract) -> list[Piece]:
    """Fill in the words of every line, in reading order. Lines without readable print are left out (they stay as printed)."""
    zoom = 3.0 / u
    crops = [_crop(ink, p, zoom=zoom) for p in ps]
    arabic, english = _together(ocr, [(crops, "ara", 7), (crops, "eng", 7)])
    again = [i for i in range(len(ps)) if max(_mean(arabic[i]), _mean(english[i])) < 60 and ps[i].box[2] - ps[i].box[0] > 12 * u]
    ways = [(psm, z, lang) for psm, z in ((13, zoom), (7, zoom * 0.67), (7, zoom * 1.33)) for lang in ("ara", "eng")]
    more = _together(ocr, [([_crop(ink, ps[i], zoom=z) for i in again], lang, psm) for psm, z, lang in ways])
    for (_, z, lang), answer in zip(ways, more):                     # an empty or poor answer: ask again in another way
        for got in ((arabic if lang == "ara" else english),):
            for i, words in zip(again, answer):
                words = [(t, c, a * zoom / z, b * zoom / z) for t, c, a, b in words]
                if _mean(words) > _mean(got[i]) + 3:
                    got[i] = words
    for i, p in enumerate(ps):                                       # "414" for 4/4: the slash is told by its shape
        if len(english[i]) == 1 and re.fullmatch(r"[\d/]{3,5}", english[i][0][0]):
            t, *rest = english[i][0]
            shape = _by_shape(ink, p, p.box[0], p.box[2])[0]
            if len(shape) == len(t):
                english[i] = [("".join("/" if b == "/" and a in "17" else a for a, b in zip(t, shape)), *rest)]
    witness: dict = {}
    todo = []                                                        # (piece, word range) of figures inside Arabic text
    for i, p in enumerate(ps):
        place = lambda ws: [(t, c, a / zoom - 8 + p.box[0], b / zoom - 8 + p.box[0]) for t, c, a, b in ws]  # noqa: B023,E731
        ar, en = place(arabic[i]), place(english[i])
        text = " ".join(w[0] for w in en)
        latin = len(re.findall("[A-Za-z]", text))
        letters = len(_AR.findall("".join(w[0] for w in ar)))
        spans = _words_at(p, u)
        if re.fullmatch(r"\(?\S\)?", text) and p.box[2] - p.box[0] < 22 * u and re.search("[(].{0,2}[مه]", "".join(w[0] for w in ar)):
            era = "(م)" if "م" in "".join(w[0] for w in ar) else "(هـ)"     # calendar marks in table heads
            p.kind, p.words, p.conf = "arabic", [(era, 90.0, float(p.box[0]), float(p.box[2]))], 90.0
        elif re.search(r"\d\.\d\d(?!\d)", text) and latin == 0 and letters <= 4 and len(en) <= 3:       # sign of the riyal + amount
            p.kind, p.words, p.conf = "figure", [w for w in en if re.search(r"\d\.\d\d", w[0])], _mean(en)
            if len(spans) == 2 and spans[0][1] - spans[0][0] < 16 * u:
                todo.append((i, spans[1]))                           # without the sign, which may be taken for a digit
        elif letters <= 4 and len(spans) > 1 and any(len(_digits(w[0])) >= 6 and w[3] - w[2] > 0.6 * (p.box[2] - p.box[0]) for w in en):
            p.kind, p.words, p.conf = "figure", [w for w in en if _digits(w[0])], _mean(en)
            todo.append((i, (spans[spans[0][1] - spans[0][0] < 16 * u][0], spans[-1][1])))
        elif any(re.fullmatch(r"\D{0,3}\d{1,10}[.,]\d\d", w[0]) and w[3] - w[2] > 0.6 * (p.box[2] - p.box[0]) for w in en):
            p.kind, p.words, p.conf = "figure", [w for w in en if re.search(r"\d[.,]\d\d", w[0])], _mean(en)
            todo.append((i, spans[-1]))
        elif _FIGURE.fullmatch(text) and _mean(en) >= 55 and not (len(_AR.findall("".join(w[0] for w in ar))) >= 3 and _mean(ar) > 80):
            p.kind, p.words, p.conf = "figure", en, _mean(en)
        elif len(spans) == 1 and letters in (2, 3) and _mean(ar) >= 85 and _mean(en) < 75:      # "no"
            p.kind, p.words, p.conf = "arabic", ar, _mean(ar)
        elif latin >= 2 and not (letters >= 3 and any(w[1] >= 90 and _AR.search(w[0]) for w in ar)
                                 and not any(w[1] >= 85 and re.search("[A-Za-z]{2}", w[0]) for w in en)) and _mean(en) > _mean(ar) and (_mean(en) >= 84 or _mean(en) >= 65 and re.search(r"\b[A-Z][a-z]{2,}", text)):
            p.kind, p.words, p.conf = "latin", en, _mean(en)
        elif letters and _mean(ar) < 82 and len(spans) <= 3 and any(w[1] > 85 and re.fullmatch("[A-Za-z]{4,}", w[0]) for w in en):
            p.kind, p.words, p.conf = "latin", en, _mean(en)         # a short title in both languages stays as printed
        elif letters <= 5 and len(spans) <= 3 and len(_digits("".join(w[0] for w in ar))) >= 2 and len(spans) > 1 \
                or letters <= 2 and p.box[2] - p.box[0] < 14 * u:
            todo.append((i, (p.box[0], p.box[2])))                   # a figure after all
        elif letters:
            p.kind, p.conf = "arabic", _mean(ar)
            names = [w for w in en if w[1] >= 85 and re.fullmatch(r"[(\"]?[A-Z]?[a-z]{2,}[)\",.]?|[(]?[A-Z]{3,}[)]?", w[0])
                     and not any(_AR.search(q[0]) and q[1] > 80 and _over(w[2:], q[2:]) > 0.5 * (q[3] - q[2]) for q in ar)]
            names = [w for w in names if len(names) > 1 or len(w[0]) > 4]              # "(Tenant Manual)" inside Arabic text
            ar = [w for w in ar if not any(_over(w[2:], q[2:]) > 0.3 * (w[3] - w[2]) for q in names)] + names
            spans = [q for q in spans if not any(_over(q, w[2:]) > 0.5 * (q[1] - q[0]) for w in names)]
            sure_figures = [w for w in en if w[1] >= 90 and re.fullmatch(r"\(?%?\d[\d.,/-]*%?\)?", w[0]) and len(_digits(w[0])) > 1]
            p.words = sorted(ar, key=lambda w: -(w[2] + w[3]))
            free: list[list] = []                                    # neighbouring words without letters are one figure: "18" "%"
            for s in spans:
                owner = max((w for w in ar if _over(s, w[2:]) > 0), key=lambda w: _over(s, w[2:]), default=None)
                if owner is not None and _AR.search(owner[0]):
                    free.append([])
                elif free and free[-1] and s[0] - free[-1][1] < 9 * u:
                    free[-1][1] = s[1]
                else:
                    free.append([s[0], s[1]])
            for s in free:
                for w in sure_figures if s else ():                  # a digit the Arabic reading gave to the next word
                    if _over(s, w[2:]) > 0.5 * (s[1] - s[0]) and s[0] - w[2] < 14 * u and w[3] - s[1] < 14 * u:
                        cover = [q for q in spans if _over(q, w[2:]) > 0.6 * (q[1] - q[0])]
                        s[0], s[1] = min([s[0]] + [q[0] for q in cover]), max([s[1]] + [q[1] for q in cover])
            witness[i] = sure_figures
            todo += [(i, tuple(s)) for s in free if s]
            first = [s for s in spans if s[0] > p.box[2] - 52 * u]   # a clause or list number taken for a letter: "ع." is 4.
            whole = _close_number(ink, p, u)
            for k in range(len(first)):
                s = (first[k][0], first[-1][1])
                shape, _, sure = _by_shape(ink, p, *s)
                if whole and whole[0] < s[0] - 2 and re.fullmatch(r"\d{1,2}(?:-\d{1,2})+", shape) \
                        and _by_shape(ink, p, *whole)[0].count("-") > shape.count("-"):
                    s = whole                                        # "7-1-3" whose 7 touches the first word, not "1-3"
                if sure > 0.78 and re.fullmatch(r"\.[0-9٠]{1,2}|[0-9][0-9٠]?(?:-[0-9٠]{1,2})+", shape):
                    p.words = [w for w in p.words if (w[2] + w[3]) / 2 < s[0]] + [("0", 90.0, float(s[0]), float(s[1]))]
                    todo = [t for t in todo if t[0] != i or t[1][1] <= s[0]] + [(i, s)]
                    break
            else:
                s = whole
                if s:
                    p.words = [w for w in p.words if (w[2] + w[3]) / 2 < s[0]] + [("0", 90.0, float(s[0]), float(s[1]))]
                    todo = [t for t in todo if t[0] != i or t[1][1] <= s[0]] + [(i, s)]
        elif spans:
            todo.append((i, (p.box[0], p.box[2])))
    for i, p in enumerate(ps):                                       # the Latin reading takes a single Arabic 6 for a 1
        if p.kind == "figure" and len(_digits(p.words[0][0])) <= 2 and len(p.words) == 1 and re.fullmatch(r"[\d.]+", p.words[0][0]):
            shape, indic, sure = _by_shape(ink, p, p.box[0], p.box[2])
            if indic and sure > 0.85 and shape.replace(_DOT, "0") != p.words[0][0]:
                todo.append((i, (p.box[0], p.box[2])))
    got = ocr([_crop(ink, ps[i], *s, zoom=zoom) for i, s in todo], "eng", 7)
    for (i, s), en in zip(todo, got):
        p = ps[i]
        shape, indic, sure = _by_shape(ink, p, *s)
        letters = "".join(w[0] for w in en)
        alike = letters.replace("V", "7").replace("v", "7").replace("A", "8")          # what the Arabic 7 and 8 look like
        if indic and re.search("[VvA]", letters) and re.fullmatch(r"\(?\d{1,2}(?:-\d{1,2})+\)?", alike):
            shape, sure = alike, max(sure, 0.8)
        five_like, shape = shape, shape.replace(_DOT, "0")
        plain = re.sub(r"[^\d.,/:+\-()%]", "", "".join(w[0] for w in en))
        text, conf = "", 0.0
        old = [w for w in p.words if not _AR.search(w[0]) and (_over(s, w[2:]) > 0.3 * (w[3] - w[2]) or s[0] <= (w[2] + w[3]) / 2 <= s[1])]
        opens = p.kind == "arabic" and s[1] > p.box[2] - 4 * u       # the clause or list number of an Arabic line
        five = opens and re.fullmatch(r"\.?0\.?|(?:[\d٠]{1,2}-)*0(?:-[\d٠]{1,2})*", five_like)     # drawn like the Latin 0; no clause has the number 0
        western, seen = _digits(plain), _digits(shape)
        printed = len(western) > (2 if p.kind == "figure" and indic and sure > 0.85 else 1) and _mean(en) >= 88 and ("0" != plain[0] or re.fullmatch(r"0[.,]\d\d", plain) is not None)        # clearly Western digits
        indic = indic and not printed
        if p.kind == "arabic" and indic and re.fullmatch(r"[.-]?01[.-]?" if opens else r"01\.|\.01", five_like.replace(_DOT, "0")):
            text, conf = "أ.", 80.0                                  # alef with its hamza, the first item of a list
        elif seen and (indic and sure > 0.7 and not printed or five):
            text, conf = shape, 100 * sure
            if five:
                text = re.sub(r"(?<![0-9٠])0(?![0-9٠])", "5", five_like).replace(_DOT, "0")
            if sure < 0.8:
                p.flags = [FIGURES]
        elif western and (_mean(en) >= 40 and old or _mean(en) >= 85):
            text, conf = plain, _mean(en)
            if not indic and sure > 0.75:
                if len(shape) == len(plain):                         # "372" for 3/2: the slash is told by its shape
                    text = "".join("/" if b == "/" and a in "17" else a for a, b in zip(plain, shape))
                elif len(seen) > len(western) and western in seen:   # a digit was left out
                    text = shape
            if _digits(text) != seen and (conf < 90 or not indic and sure > 0.8):
                p.flags = [FIGURES]
        elif p.kind != "arabic" and seen and sure > 0.85 and re.fullmatch(r"\d{1,2}(?:/\d{1,2}){1,2}", shape):
            text, conf = shape, 100 * sure                           # 2/2/4 beside its clause
        elif p.kind != "arabic":
            continue
        elif not old:
            continue
        elif any(re.search(r"\d", w[0]) for w in old):
            p.flags = [FIGURES]
            continue
        else:
            continue
        if p.kind == "arabic":                                       # from the order of the eye to the order of reading
            if text.startswith("."):
                text = text[1:] + "."
            if opens and re.match(r"0-\d", text):
                text = "5" + text[1:]
            right = [w for w in p.words if re.search(r"\d\)?$", w[0]) and 0 <= w[2] - s[1] < 9 * u]
            if right and s[1] - s[0] < 16 * u and sure < 0.7 and _mean(en) < 80:
                text, p.flags = "ر.س", []                            # the new sign of the riyal, left of an amount
            if any(_over(s, w[2:]) > 0.5 * (s[1] - s[0]) and _digits(w[0]) != _digits(text) for w in witness.get(i, ())):
                p.flags = [FIGURES]
            if text.count("(") != text.count(")"):
                text = "(" + text[:-1] if text.endswith(")") else text[1:] + ")" if text.startswith("(") else text
        p.words = [w for w in p.words if w not in old]
        p.words.append((text, conf, float(s[0]), float(s[1])))
        if p.kind != "arabic":
            p.kind, p.conf = "figure", conf
            if indic and sure > 0.7:                                 # is written with Western digits in the translation
                p.words[-1] = (text.translate(_TO_INDIC), *p.words[-1][1:])
        p.words.sort(key=lambda w: -(w[2] + w[3]))
    for p in ps:
        if p.kind == "arabic":                                       # Latin words keep their own order: (Tenant Manual)
            out, k = [], 0
            latin = lambda w: re.search("[A-Za-z]{2}", w[0])  # noqa: E731
            while k < len(p.words):
                e = k
                while e < len(p.words) and latin(p.words[e]):
                    e += 1
                out += p.words[k:e][::-1] or [p.words[k]]
                k = max(e, k + 1)
            p.words = out
        if p.kind == "arabic":                                       # the new sign of the riyal, left of an amount
            for k, w in enumerate(p.words):
                if k and _AR.search(w[0]) and w[3] - w[2] < 16 * u and re.search(r"\d\.\d\d$|\d{3}$", p.words[k - 1][0]) \
                        and p.words[k - 1][2] - w[3] < 9 * u and w[0] not in ("ريال", "درهم"):
                    p.words[k] = ("ر.س", *w[1:])
        if p.kind == "arabic" and p.conf < 72 and not p.flags:
            p.flags = [WORDS]
        if p.kind == "figure" and p.conf < 80:
            p.flags = [FIGURES]
    _once_more(ink, ps, u, zoom, ocr)
    for p in ps:
        if p.kind != "arabic":
            if not p.kind and 4 * u < p.box[2] - p.box[0] < 14 * u and p.box[3] - p.box[1] < 5 * u:
                p.kind, p.words, p.conf = "figure", [("-", 90.0, float(p.box[0]), float(p.box[2]))], 90.0      # "none"
            continue
        out = []
        for k, w in enumerate(p.words):
            if re.fullmatch(r"\(\d{1,4}|\d{1,4}\)", w[0]) and w[3] - w[2] < 30 * u:
                w = _in_brackets(ink, p, w, u) or w
            if re.fullmatch(r"\d", w[0]) and w[1] < 45 and k and _by_shape(ink, p, int(w[2]), int(w[3]))[2] < 0.5:
                p.flags = sorted({*p.flags, WORDS})                  # a letter taken for a figure
                continue
            if not re.search(r"[^\W_]", w[0]) and re.fullmatch("[\u064b-\u0652]+", w[0]):
                continue                                             # a vowel mark without its letter
            if w[0] in ("1", "١", "|") and w[3] - w[2] < 5 * u and k:
                x0, x1 = max(p.box[0], int(w[2]) - 1), min(p.box[2], int(w[3]) + 1)
                rows = np.nonzero((ink[p.box[1]:p.box[3], x0:x1] > 60).any(1))[0]
                after = p.words[k + 1][0] if k + 1 < len(p.words) else ""
                if re.match("ل[^ل]", after) and w[2] - p.words[k + 1][3] < 6 * u:
                    p.words[k + 1] = ("ا" + after, *p.words[k + 1][1:3], w[3])          # an alef a little apart from its word
                    continue
                if not len(rows) or rows[-1] - rows[0] < 6 * u:
                    continue                                         # a speck
            out.append(w)
        if len(out) > 1 and _CLAUSE_NO.fullmatch(out[0][0]) and _AR.match(out[1][0]):
            out[0] = (out[0][0], out[0][1], max(out[0][2], out[1][3] + 3.5 * u), out[0][3])                    # a space after it
        p.words = out
    real = lambda p: p.kind != "arabic" or p.conf >= 70 or len(_AR.findall("".join(w[0] for w in p.words))) >= 4 or WORDS in p.flags  # noqa: E731
    return [p for p in ps if p.kind and p.words and real(p)]          # specks and drawings stay as printed


# ---------------------------------------------------------------- cells
def _cells(img, bg, ink, ps: list[Piece], u: float) -> None:
    """The table cell of every line: from surfaces of one colour, drawn lines and the print beside it."""
    H, W = ink.shape
    strong = (ink > 20).astype(np.uint8)
    clear = (ink > 55).astype(np.uint8)                              # a drawn line, not the seam between two halves of a heading
    across = cv2.morphologyEx(strong, cv2.MORPH_OPEN, np.ones((1, _odd(70 * u)), np.uint8))
    down = cv2.morphologyEx(clear, cv2.MORPH_OPEN, np.ones((_odd(36 * u), 1), np.uint8))
    tone = cv2.medianBlur(np.ascontiguousarray(bg), 5).astype(np.int16)              # single rows beside a letter are a shade off

    def walk(x, y, dx, dy, stop) -> int:
        here, k = tone[y, x], 0
        while 0 <= x + dx < W and 0 <= y + dy < H:
            x, y, k = x + dx, y + dy, k + 1
            if stop[y, x] or np.abs(tone[y, x] - here).max() > 9:
                break
        return x if dx else y

    bands: dict = {}
    for p in ps:
        x0, y0, x1, y1 = p.box
        x, y = (x0 + x1) // 2, (y0 + y1) // 2
        p.cell = [walk(x, y, -1, 0, down), walk(x, y, 0, -1, across), walk(x, y, 1, 0, down), walk(x, y, 0, 1, across)]
    known = sorted({(p.cell[1], p.cell[3]) for p in ps}, key=lambda k: k[1] - k[0])
    for p in ps:                                                     # one row, one band, even where a cell was measured a little off
        y, h = (p.box[1] + p.box[3]) / 2, p.box[3] - p.box[1]
        key = next(k for k in known if k[0] - 1 <= p.box[1] + 3 * u and k[1] + 1 >= p.box[3] - 3 * u and k[0] < y < k[1]
                   and k[1] - k[0] > 1.3 * h or k == (p.cell[1], p.cell[3]))
        key = next((k for k in bands if abs(k[0] - key[0]) < 5 * u and abs(k[1] - key[1]) < 5 * u), key)
        bands.setdefault(key, []).append(p)
    line = lambda p, x: down[(p.box[1] + p.box[3]) // 2, max(0, x - 3):x + 4].any()  # noqa: E731
    rows = []
    for (top, low), row in bands.items():
        inside = [p for p in row if line(p, p.cell[0]) and line(p, p.cell[2])]
        if inside:
            rows.append((top, low, inside, True))
        row = [p for p in row if p not in inside]
        groups: list[list] = []                                      # a white surface may hold several rows without a line
        for p in sorted(row, key=lambda p: p.box[1]):
            if groups and p.box[1] - max(q.box[3] for q in groups[-1]) < 17 * u:
                groups[-1].append(p)
            else:
                groups.append([p])
        edge = [top] + [int((max(p.box[3] for p in a) + min(p.box[1] for p in b)) / 2) for a, b in zip(groups, groups[1:])] + [low]
        rows += [(max(a, min(p.box[1] for p in g) - int(26 * u)), min(b, max(p.box[3] for p in g) + int(26 * u)), g, False)
                 for a, b, g in zip(edge, edge[1:], groups)]
    for top, low, row, ruled in rows:
        columns: list[list] = []                                     # [left, right, pieces], joined where they overlap
        for p in sorted(row, key=lambda p: p.box[0]):
            if columns and p.box[0] < columns[-1][1] + 2 * u:
                columns[-1][1] = max(columns[-1][1], p.box[2])
                columns[-1][2].append(p)
            else:
                columns.append([p.box[0], p.box[2], [p]])
        marker = any(b - a < 70 * u and all(q.kind == "figure" for q in part) for a, b, part in columns[1:])
        form = not ruled and len(columns) > 1 and low - top < 150 * u and not (marker and any(b - a > 0.4 * W for a, b, _ in columns))
        head = form and len(columns) == 2 and all(p.color == 0xffffff or min(p.color >> 16, p.color >> 8 & 255, p.color & 255) > 200 for p in row)
        seam = 0
        if head:
            gap = slice(int(columns[0][1] + 2 * u), int(columns[1][0] - 2 * u))
            full = (ink[int(top + 4 * u):int(low - 4 * u), gap] > 6).mean(0) if gap.stop > gap.start else np.zeros(0)
            seam = gap.start + int(np.argmax(full)) if len(full) and full.max() > 0.8 else 0
        for k, (a, b, part) in enumerate(columns):
            for p in part:
                if not ruled and not form:
                    p.bar, p.cell = top if low - top < 60 * u else None, None
                    continue
                left, right = p.cell[0], p.cell[2]
                if k and columns[k - 1][1] > left:
                    left = _border(columns[k - 1], columns[k], u)
                if k + 1 < len(columns) and columns[k + 1][0] < right:
                    right = _border(columns[k], columns[k + 1], u)
                if seam:
                    left, right = (seam + 3 * u, right) if k else (left, seam)
                p.cell, p.form = [left, top, right, low], form and not seam
    form = [p for p in ps if p.form]                                 # beside a table without a frame the page is white too
    if form:
        lo, hi = min(p.box[0] for p in form) - 4 * u, max(p.box[2] for p in form) + 4 * u
        for p in form:
            p.cell[0], p.cell[2] = max(p.cell[0], lo), min(p.cell[2], hi)


def _border(a, b, u) -> float:
    """Between two columns without a line: print that is set anew may use the room beside print that stays."""
    stays = [all(p.kind != "arabic" for p in c[2]) for c in (a, b)]
    if stays[0] != stays[1]:
        return a[1] + 5 * u if stays[0] else b[0] - 5 * u
    return (a[1] + b[0]) / 2


# ---------------------------------------------------------------- the page
def _scale(page) -> float:
    """Pixels per point: the scan's own, so that nothing is blurred before it is read."""
    widths = [im[2] for im in page.get_images() if im[2] > 600]
    own = max(widths) / page.rect.width if widths else 0
    return own if 125 / 72 <= own <= 230 / 72 else 200 / 72


def _render(page, s: float) -> np.ndarray:
    pix = page.get_pixmap(matrix=pymupdf.Matrix(s, s), alpha=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width * pix.n].reshape(
        pix.height, pix.width, pix.n)[:, :, :3].copy()


def _rim(bg, p: Piece, u: float) -> bool:
    """The rim of a drawn shape (the disc around a page number): the surface of the same colour lies right beside it."""
    m = int(4 * u)
    x0, y0, x1, y1 = p.box
    around = bg[max(0, y0 - m):y1 + m, max(0, x0 - m):x1 + m].reshape(-1, 3).astype(int)
    tone = np.array([p.color >> 16, p.color >> 8 & 255, p.color & 255])
    return bool((np.abs(around - tone).max(1) < 40).mean() > 0.03)


def page_text(page, ocr=tesseract) -> tuple[list[Line], list[tuple], list[Piece]]:
    """-> (lines in points with words in reading order, table cells in points, pieces)"""
    s = _scale(page)
    u = s * 72 / 150
    img = _render(page, s)
    bg, ink = split(img, u)
    ps = pieces(ink, u, drawings(img, ink, u))
    if not ps:
        return [], [], []
    _looks(img, ink, ps, u)
    ps = found = [p for p in ps if not _rim(bg, p, u)]
    ps = read(ink, ps, u, ocr)
    kept = {id(p) for p in ps}
    for q in found:
        if id(q) not in kept and q.box[2] - q.box[0] > 12 * u and 8 * u < q.box[3] - q.box[1] < 34 * u and ps:
            y = (q.box[1] + q.box[3]) / 2
            near = [p for p in ps if p.kind == "arabic" and p.box[1] - 6 * u < y < p.box[3] + 6 * u]
            if near:
                p = min(near, key=lambda p: max(p.box[0] - q.box[2], q.box[0] - p.box[2]))
                p.flags = sorted({*p.flags, UNREAD})
    ps = [p for p in ps if any(re.search(r"\w", w[0]) for w in p.words) or p.box[2] - p.box[0] > 4 * u]
    _cells(img, bg, ink, ps, u)
    count: dict = {}
    for p in sorted((p for p in ps if p.kind == "arabic" and p.cell), key=lambda p: p.box[1]):
        key, m = tuple(p.cell), re.fullmatch(r"(\d{1,2})(\.?)", p.words[0][0])
        if m and count.get(key) and not m.group(2):                  # 6. 7. "4": the list is numbered on
            if int(m.group(1)) != count[key] + 1:
                p.flags = sorted({*p.flags, FIGURES})
            p.words[0] = (f"{count[key] + 1}.", *p.words[0][1:])
            m = re.match(r"(\d+)", p.words[0][0])
        if m:
            count[key] = int(m.group(1))
    cells: list[tuple] = []
    lines = []
    for p in ps:
        cell = -1
        if p.cell:
            box = tuple(round(v / s, 2) for v in p.cell)
            cell = next((i for i, c in enumerate(cells) if max(abs(a - b) for a, b in zip(c, box)) < 1.5), -1)
            if cell < 0:
                cells.append(box)
                cell = len(cells) - 1
        y0, y1 = p.box[1] / s, p.box[3] / s
        size = p.size / s
        words = [Word(text=t, bbox=(a / s, y0, b / s, y1), size=size, bold=p.bold, color=p.color, font=FORM if p.form else "Scan", cell=cell)
                 for t, _, a, b in p.words]
        ln = Line(words=words, bbox=(p.box[0] / s, y0, p.box[2] / s, y1), baseline=y1 - 0.2 * size, size=size, cell=cell)
        lines.append(ln)
    return lines, cells, ps


def paragraphs(page, number: int, pw: float, ph: float, ocr=tesseract) -> tuple[list, list[tuple]]:
    """-> (paragraphs, cells) of a scanned page."""
    from .ar_text import paragraphs as build
    lines, cells, ps = page_text(page, ocr)
    if not any(_AR.search(ln.text) for ln in lines):
        return [], []
    flags = [(tuple(ln.bbox), p.flags) for ln, p in zip(lines, ps) if p.flags]
    forms = {ln.cell for ln, p in zip(lines, ps) if p.form}
    boxes = [(tuple(ln.bbox), ln.cell) for ln in lines]
    s = _scale(page)
    bars = [(tuple(ln.bbox), p.bar / s) for ln, p in zip(lines, ps) if p.bar]
    out, _ = build(page, number, cells, [], pw, ph, given=(lines, 0, False))
    out = _whole(out)
    for p in out:
        inside = lambda b: any(abs(b[1] - ln["bbox"][1]) < 0.6 and abs(b[0] - ln["bbox"][0]) < 1.5 for ln in p.lines)  # noqa: B023,E731
        p.flags = p.flags + sorted({f for b, fs in flags if inside(b) for f in fs})
        for b, top in bars:
            if p.lines and inside(b) and not p.cell:
                p.lines[0]["bar"] = min(top, p.lines[0].get("bar", top))
        p.font = FORM if any(c in forms and inside(b) for b, c in boxes) else "Scan"
        if not p.cell and _CLAUSE_NO.fullmatch(p.source.strip()):
            p.source = p.source.strip().translate(_TO_INDIC)         # a clause number goes to the other margin with its clause
        p.source = re.sub(r"^(\d{1,2}(?:-\d{1,2})+)(?=[\u0621-\u064a])", r"\1 ", p.source)
        if re.search("[٠-٩]", p.source):
            p.translate = True
        elif not _AR.search(p.source):
            p.translate, p.flags = False, []                         # English and figures stay as printed
    _in_order(out)
    return out, cells


def _in_order(paras: list) -> None:
    """5-1-3 is followed by 5-1-4, 5-2 or 6-1. Any other number may be misread: a person looks at it."""
    last = None
    for p in sorted((p for p in paras if not p.cell), key=lambda p: p.bbox[1]):
        m = re.match(r"\s*(?:<b>)?(\d{1,2}(?:-\d{1,2})+)(?!\d)", p.source)
        if not m:
            continue
        now = [int(v) for v in m.group(1).split("-")]
        if last and not (now == last + [1] or any(now == last[:k] + [last[k] + 1] + [1] * n for k in range(len(last)) for n in range(3))):
            p.flags = sorted({*p.flags, FIGURES})
        last = now


def _whole(paras: list) -> list:
    """Short centred lines of one cell are one text ("Kingdom of" / "Saudi Arabia"), unless they form a list."""
    from .ar_text import _LIST
    out: list = []
    for b in sorted(paras, key=lambda p: p.bbox[1]):
        a = next((q for q in reversed(out) if b.cell and q.cell and max(abs(v - w) for v, w in zip(q.cell, b.cell)) < 3), None)
        if a is None or not (_AR.search(a.source) and _AR.search(b.source)) or a.bold != b.bold or _LIST.match(b.source) \
                or re.search(r"[.:؛]\s*(?:</b>)?$", a.source) or not -2 < b.bbox[1] - a.bbox[3] < 0.9 * b.size:
            out.append(b)
            continue
        a.bbox = (min(a.bbox[0], b.bbox[0]), a.bbox[1], max(a.bbox[2], b.bbox[2]), max(a.bbox[3], b.bbox[3]))
        a.avail = (min(a.avail[0], b.avail[0]), a.avail[1], max(a.avail[2], b.avail[2]), max(a.avail[3], b.avail[3]))
        a.source = a.source.rstrip() + " " + b.source.lstrip()
        a.lines, a.flags = a.lines + b.lines, a.flags + b.flags
        a.pitch = a.pitch or b.bbox[1] - a.lines[0]["bbox"][1]
    kept = {id(p) for p in out}
    return [p for p in paras if id(p) in kept]


def clean(img: np.ndarray, page_width: float, pm, retype_all: bool = False, _advanced: bool = False) -> bytes:
    """Replaced words are painted over with the colour behind them. Same arguments as clean._clean_scan."""
    s = img.shape[1] / page_width
    bg, ink = split(img, s * 72 / 150)
    out = img.copy()
    u = s * 72 / 150
    H, W = ink.shape
    strong = (ink > 40).astype(np.uint8)
    lines = cv2.morphologyEx(strong, cv2.MORPH_OPEN, np.ones((1, _odd(70 * u)), np.uint8)) | \
        cv2.morphologyEx(strong, cv2.MORPH_OPEN, np.ones((_odd(36 * u), 1), np.uint8))
    lines = cv2.dilate(lines, np.ones((3, 3), np.uint8)) > 0
    for p in pm.paragraphs:
        if not retyped(p, pm.kind, retype_all):
            continue
        for ln in p.lines:
            x0, y0, x1, y1 = ln["bbox"]
            a, b = max(0, int((x0 - 2) * s)), min(W, int((x1 + 2) * s) + 1)
            c, d = max(0, int((y0 - 1.5) * s)), min(H, int((y1 + 1.5) * s) + 1)
            back, patch = bg[c:d, a:b], ~lines[c:d, a:b]
            tone = np.median(back[patch], axis=0) if patch.any() else back[0, 0]
            same = patch & (np.abs(back.astype(int) - tone).max(2) < 25)          # not where another surface begins
            out[c:d, a:b][same] = tone.astype(np.uint8)
    return cv2.imencode(".png", cv2.cvtColor(out, cv2.COLOR_RGB2BGR))[1].tobytes()
