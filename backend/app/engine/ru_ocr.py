"""Russian OCR: scanned pages whose hidden text is not usable Russian are read again with Tesseract (V48).

Many Russian scans carry a text layer made by a program set to a Latin language: "feHepa.n:1,:s:oro" for "генерального".
No translation can be made from that. Used only when the source language is Russian.
The program is looked for in the folder `ocr_ru` first. That copy is private to Russian: the other languages do not look
there, so adding it changes nothing for them."""
from __future__ import annotations

import csv
import io
import os
import re
import statistics
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import pymupdf

from .pl_ocr import ROOT, TESSDATA, _candidates, _full_page_image, _version

OWN = ROOT / "ocr_ru"
DPI = 300
WORKERS = max(2, min(5, (os.cpu_count() or 4) // 2))
MISSING = ("This Russian scan has no usable Russian text (its hidden text layer is damaged), and the Russian text recognition is "
           "not installed. Put Tesseract 5 with rus.traineddata in the folder 'ocr_ru' of Mirror AI, then try again. Nothing was "
           "sent to the AI and nothing was charged.")


def find() -> tuple[str, str] | None:
    """-> (program, folder with rus.traineddata), or None."""
    own = [str(p) for p in (OWN / "tesseract.exe", OWN / "tesseract") if p.exists()]
    for exe in own + list(_candidates()):
        v = _version(exe)
        if v is None or v[0] < 4:
            continue
        for data in (OWN / "tessdata", TESSDATA, Path(exe).parent / "tessdata"):
            if (data / "rus.traineddata").exists() and (data / "eng.traineddata").exists():
                return exe, str(data)
    return None


_CYR = re.compile(r"[А-Яа-яЁё]")
_LAT = re.compile(r"[A-Za-z]")
_ENGLISH = re.compile(r"\b(?:the|and|of|to|in|for|shall|this|agreement|tenant|landlord|by|or|is|be|with|on)\b", re.I)


def usable(text: str) -> bool:
    """The layer reads as Russian, or as real English (bilingual documents), so it is kept."""
    letters = len(_CYR.findall(text)) + len(_LAT.findall(text))
    if letters < 40:
        return False
    words = re.findall(r"\S+", text)
    mixed = sum(1 for w in words if _CYR.search(w) and _LAT.search(w)) / max(1, len(words))
    russian = len(_CYR.findall(text)) / letters
    english = len(_ENGLISH.findall(text)) / max(1, len(words))
    return mixed < 0.04 and (russian > 0.6 or english > 0.12 or russian > 0.2 and english > 0.05)


def picture(page: pymupdf.Page) -> bytes:
    """The page in grey, with pale print (watermarks, show-through) washed out."""
    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY, alpha=False)
    grey = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, :pix.width].astype(np.float32)
    return cv2.imencode(".png", np.clip((grey - 40) * 255 / 110, 0, 255).astype(np.uint8))[1].tobytes()


def _words(exe: str, data: str, png: bytes, langs: str) -> list[dict]:
    cmd = [exe, "stdin", "stdout", "-l", langs, "--psm", "4", "--dpi", str(DPI), "--tessdata-dir", data, "-c", "tessedit_create_tsv=1"]
    run = subprocess.run(cmd, input=png, capture_output=True, timeout=300, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    if run.returncode:
        raise RuntimeError("Russian text recognition failed: " + run.stderr.decode(errors="replace")[:200])
    k, out = 72 / DPI, []
    for r in csv.DictReader(io.StringIO(run.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (r.get("text") or "").strip()
        if r.get("level") != "5" or not text or float(r["conf"]) < 0:
            continue
        x, y = int(r["left"]) * k, int(r["top"]) * k
        out.append({"line": (r["block_num"], r["par_num"], r["line_num"]), "text": text, "conf": float(r["conf"]),
                    "box": pymupdf.Rect(x, y, x + int(r["width"]) * k, y + int(r["height"]) * k)})
    return out


def _account(line: list) -> None:
    """A bank account has 20 digits without spaces; specks split it: "30101 81024525000047 6"."""
    i = 0
    while i < len(line):
        j = i
        while j < len(line) and line[j][1].isdigit():
            j += 1
        if j - i > 1 and sum(len(t) for _, t in line[i:j]) == 20:
            line[i:j] = [(line[i][0] | line[j - 1][0], "".join(t for _, t in line[i:j]))]
        i = max(j, i + 1)


_REAL = re.compile(r"[«\"(„]*(?:[А-ЯЁ]?[а-яё]{3,}|[А-ЯЁ]{3,})(?:-(?:[А-ЯЁ]?[а-яё]+|[А-ЯЁ]+))*[»\")“.,:;]*|\d{5,}[.,:;]?")


def real_text(texts: list[str]) -> bool:
    """Reads like words, whatever confidence Tesseract gives: it was 0 for a perfectly read "Помещений," under a watermark.
    Marks from stamps and drawings are mixtures such as "МАКСОЦН-КО5" or "нАСбЦЕ-"."""
    if re.match(r"стр\.?$", texts[0]) and "из" in texts:
        return True
    size = sum(len(t) for t in texts)
    return size >= 5 and sum(len(t) for t in texts if _REAL.fullmatch(t)) >= 0.6 * size


def read(exe: str, data: str, png: bytes, lost: list | None = None) -> list[list]:
    """-> lines of (box, word). Russian first: with English beside it, "арестом" comes back as "apecrom". English is asked
    only where the Russian reading is unsure, for Latin names and for English columns."""
    words = _words(exe, data, png, "rus")
    unsure = [w for w in words if w["conf"] < 60 and len(w["text"]) > 1]
    if words and len(unsure) > 0.04 * len(words):
        latin = [w for w in _words(exe, data, png, "rus+eng") if w["conf"] >= 70 and len(w["text"]) > 2
                 and re.search(r"[A-Za-z]{2}", w["text"]) and not _CYR.search(w["text"])
                 and re.search(r"[bdfghijklnqrstuvwzDFGIJLNQRSUVWYZ]", w["text"])]           # not only lookalike letters
        for w in unsure:
            line = [x for x in words if x["line"] == w["line"]]
            for other in latin:
                if not (other["text"][0].isupper() or "@" in other["text"] or
                        2 * sum(x in unsure for x in line) > len(line)):    # "agpecy" is a misread "адресу"
                    continue
                if (w["box"] & other["box"]).get_area() > 0.6 * max(w["box"].get_area(), other["box"].get_area(), 0.1):
                    w["text"] = other["text"]
                    break
    groups: dict = {}
    for w in words:
        groups.setdefault(w["line"], []).append(w)
    lines: dict = {}
    for key, ws in groups.items():                                       # single unsure words stay (never lose text); a line that is
        letters = sum(len(w["text"]) for w in ws)                        # unsure as a whole is a stamp, a drawing or handwriting
        texts = [w["text"] for w in ws]
        if sum(w["conf"] * len(w["text"]) for w in ws) < 45 * letters and not real_text(texts):
            if lost is not None and len(_CYR.findall(" ".join(texts))) >= 5:
                lost.append(" ".join(texts))
        else:
            ws = [w for w in ws if w["conf"] >= 25 or re.search(r"\w", w["text"])]
            lines[key] = [(w["box"], w["text"]) for w in ws]
    whole: list[list] = []                                               # pieces of one printed line, read as separate blocks
    for ln in sorted(lines.values(), key=lambda ln: ln[0][0].x0):
        ln = [(b, t) for b, t in ln if not any(abs(b & o) > 0.5 * abs(b) for other in whole for o, _ in other)]   # read twice
        if not ln:
            continue
        h = statistics.median(b.height for b, _ in ln)
        for other in whole:
            last, first = other[-1][0], ln[0][0]
            if abs((last.y0 + last.y1) - (first.y0 + first.y1)) < 0.7 * h and -1 < first.x0 - last.x1 < 1.2 * h:
                other += ln
                break
        else:
            whole.append(list(ln))
    whole.sort(key=lambda ln: (ln[0][0].y0, ln[0][0].x0))
    for ln in whole:
        _account(ln)
        while len(ln) > 2 and len(ln[0][1]) == 1 and not re.match(r"[вскоуиаяВСКОУИАЯ\d•®©*°¢—–-]|е$", ln[0][1]):
            del ln[0]                                                    # a speck in the margin
        ln[:] = [(box, tidy_word(t, k == 0 and len(ln) > 1)) for k, (box, t) in enumerate(ln)]
    return [ln for ln in whole if any(re.search(r"\w", t) for _, t in ln)]


def tidy_word(word: str, first: bool) -> str:
    """Slips that are certain, whatever the word is. Everything else is left to the AI, which sees the context."""
    if first and word in ("е", "®", "©", "*", "°", "¢", "о", "®)", "e", "«"):
        return "•"                                                       # a list mark: no Russian line starts with these
    if first:
        word = re.sub(r"^(\d{1,2}(?:\.\d{1,2})*),$", r"\1.", word)       # "1, Предмет" / "12.4, В случае"
    if word == "Ю" and not first:                                        # "стр. 5 из 10" read as "из Ю"
        word = "10"
    word = {"©": "с", "®": "в"}.get(word, word)
    word = re.sub(r"^[ГТIl|](?=из$)", "1 ", word)                           # "стр. 1 из 10" read as "стр. Гиз 10"
    word = re.sub(r"^[©O0]ОО$|^ОО[O0]$", "ООО", word)
    word = re.sub(r"^['‘’`/|„]+(?=[а-яё])", "", word)                      # specks before a word
    word = re.sub(r"^(\d{1,2}(?:\.\d{1,2})+\.)['‘’`]+", r"\1", word)
    return re.sub(r"(?<=[а-яё]{3})\.(?=[а-яё]{3})", " ", word)


_TALL = re.compile(r"[А-ЯЁA-Z0-9бф]")


def _height(line) -> float | None:
    """Height of the line's capitals, digits and tall letters; None when it has none (such lines only look smaller)."""
    tall = [b.height for b, t in line if _TALL.search(t)]
    return statistics.median(tall) if tall else None


_HEADING = re.compile(r"\d{1,2}\.\s*[А-ЯЁ][^.;:]*$|[А-ЯЁ\d№«» .,/-]{6,}$")


def bold_lines(page: pymupdf.Page, lines) -> set[int]:
    """Lines printed in bold. The old hidden layer knows it roughly, but also calls dark spots of the scan bold, and the
    thickness of the print does not tell in a blurred scan. So its word counts only for centred lines and for lines that open
    a paragraph; a centred clause title ("2. Права Арендодателя") is a heading in any case."""
    old = [pymupdf.Rect(s["bbox"]) for b in page.get_text("dict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"]
           if s["flags"] & 16 and s["text"].strip()]
    wide = [ln for ln in lines if ln[-1][0].x1 - ln[0][0].x0 > 0.5 * page.rect.width]
    left = statistics.median(ln[0][0].x0 for ln in wide) if wide else page.rect.width * 0.1
    right = statistics.median(ln[-1][0].x1 for ln in wide) if wide else page.rect.width * 0.9
    out = set()
    for i, ln in enumerate(lines):
        text = " ".join(t for _, t in ln)
        x0, x1 = ln[0][0].x0, ln[-1][0].x1
        centred = x0 > left + 25 and x1 < right - 25 and abs((x0 + x1) - (left + right)) < 60
        marked = sum(any(r.contains(pymupdf.Point((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2)) for r in old) for b, _ in ln) > 0.7 * len(ln)
        if centred and (marked or _HEADING.match(text)) or marked and re.match(r"[«\"\d]*[А-ЯЁA-Z]", text) and len(text) > 12:
            out.add(i)
    return out


def _fonts() -> tuple[pymupdf.Font, pymupdf.Font]:
    regular, bold = "C:/Windows/Fonts/times.ttf", "C:/Windows/Fonts/timesbd.ttf"
    if os.path.exists(regular) and os.path.exists(bold):
        return pymupdf.Font(fontfile=regular), pymupdf.Font(fontfile=bold)
    return pymupdf.Font("cjk"), pymupdf.Font("cjk")                      # has Cyrillic, no bold


def write_layer(page: pymupdf.Page, lines, fonts) -> None:
    """Replace the hidden text of a page by `lines`, invisible, at the positions of the words."""
    bold = bold_lines(page, lines)
    page.add_redact_annot(page.rect, fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    heights = [_height(ln) for ln in lines for _ in ln]
    body = statistics.median([h for h in heights if h] or [10.0]) * 1.12
    spans = [pymupdf.Rect(ln[0][0].x0, min(b.y0 for b, _ in ln), ln[-1][0].x1, max(b.y1 for b, _ in ln)) for ln in lines]
    for i, line in enumerate(lines):
        size = max(4.0, min((_height(line) or 0) * 1.12 or body, body * 2.2))
        larger = not any((spans[i] & s).height > 0.12 * s.height and (spans[i] & s).width > 0   # really large print has room;
                         for k, s in enumerate(spans) if k != i)                                # specks make boxes overlap
        if abs(size - body) < 0.2 * body or size < 0.7 * body or size > body and not larger:
            size = body
        base = statistics.median(b.y1 for b, _ in line) - size * 0.1
        for box, text in line:
            font = fonts[i in bold]
            at = pymupdf.Point(box.x0, base)
            w = pymupdf.TextWriter(page.rect)
            w.append(at, text + " ", font=font, fontsize=size)
            w.write_text(page, render_mode=3, morph=(at, pymupdf.Matrix(box.width / max(font.text_length(text, fontsize=size), 0.1), 1)))


def reread(src, dst, warnings: list, reader=None) -> str:
    """Write dst with a fresh reading of the scanned pages that need it. -> note ('' = nothing changed).
    `reader(png) -> lines` replaces Tesseract (tests)."""
    doc = pymupdf.open(src)
    try:
        pages = [p.number for p in doc if _full_page_image(p) and not usable(p.get_text())]
        if not pages:
            return ""
        if reader is None:
            found = find()
            if not found:
                damaged = [n for n in pages if len(doc[n].get_text().strip()) > 40]
                if len(pages) * 2 >= doc.page_count:
                    raise ValueError(MISSING)
                warnings.append("Russian text recognition is not installed: page(s) "
                                + ", ".join(str(n + 1) for n in (damaged or pages)) + " could not be read properly.")
                return ""
            reader = lambda png: read(*found, png, lost.setdefault(id(png), []))      # noqa: E731
        lost: dict[int, list[str]] = {}
        fonts, done, empty = _fonts(), [], []
        for start in range(0, len(pages), WORKERS):                      # a few pages at a time: memory stays small
            part = pages[start:start + WORKERS]
            pngs = [picture(doc[n]) for n in part]
            with ThreadPoolExecutor(WORKERS) as pool:
                results = list(pool.map(reader, pngs))
            for n, lines, png in zip(part, results, pngs):
                if lost.get(id(png)):
                    warnings.append(f"Page {n + 1}: {len(lost[id(png)])} line(s) could not be read (usually inside a stamp or a drawing) "
                                    "and stay as they are: " + "; ".join(x[:40] for x in lost[id(png)]))
            for n, lines in zip(part, results):
                if sum(len(re.findall(r"[^\W\d_]", t)) for ln in lines for _, t in ln) < 25:
                    empty.append(n + 1)                                  # stamps and signatures only: left as it is
                    continue
                write_layer(doc[n], lines, fonts)
                done.append(n + 1)
        if empty:
            warnings.append(f"Page(s) {', '.join(map(str, empty))}: no readable Russian text found (stamps or handwriting).")
        if not done:
            return ""
        doc.subset_fonts()
        doc.save(dst, garbage=3, deflate=True)
    finally:
        doc.close()                                                      # never leave the upload locked (Windows)
    return f"Russian text recognition: page(s) {', '.join(map(str, done))} were read again because their text layer was not usable."
