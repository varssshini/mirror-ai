"""Turkish OCR: read scanned pages again with Tesseract (Turkish + English) when their text layer is damaged.

Works like pl_ocr.py (which stays untouched; its executable search is reused): the native text layer is kept when it
is reliable, a damaged page is read again, and the fresh words replace the layer only when they are clearly better.
Needs tessdata/tur.traineddata (not shipped). Without it the job goes on with the existing text and says so."""
from __future__ import annotations

import csv
import io
import os
import re
import statistics
import subprocess

import pymupdf

from .pl_ocr import TESSDATA, OcrUnavailable, _candidates, _full_page_image, _version

LANGS = "tur+eng"
DATA_URL = "https://github.com/tesseract-ocr/tessdata_best/raw/main/tur.traineddata"
MISSING = ("Turkish OCR data is missing: download tur.traineddata from " + DATA_URL + " (or the smaller one from "
           "https://github.com/tesseract-ocr/tessdata_fast) and put it in the 'tessdata' folder of Mirror AI. "
           "The existing text layer of the scan was used.")


def find_tesseract() -> tuple[str, str]:
    """-> (executable, tessdata dir) that can read Turkish and English. Raises OcrUnavailable with what to do."""
    problems = []
    for exe in _candidates():
        v = _version(exe)
        if v is None or v[0] < 4:
            problems.append(f"{exe}: version too old or unknown (need 4 or 5)")
            continue
        for data in [str(TESSDATA)] + ([os.environ["TESSDATA_PREFIX"]] if os.environ.get("TESSDATA_PREFIX") else []) + [""]:
            cmd = [exe, "--list-langs"] + (["--tessdata-dir", data] if data else [])
            try:
                langs = subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.split()
            except (OSError, subprocess.SubprocessError):
                continue
            if "tur" in langs and "eng" in langs:
                return exe, data
        problems.append(f"{exe}: Turkish/English language data not found")
    if not (TESSDATA / "tur.traineddata").exists():
        raise OcrUnavailable(MISSING)
    raise OcrUnavailable("Tesseract OCR 4 or 5 was not found, so the existing text layer of the scan was used. "
                         "Install it from https://github.com/UB-Mannheim/tesseract/wiki or put its folder next to "
                         "start.bat as 'tesseract'." + (" Checked: " + "; ".join(problems) if problems else ""))


_TR = "A-Za-zÇĞİÖŞÜçğıöşü"
_GARBLE = [
    re.compile(rf"[{_TR}][\^?$}}§\\|~`@#<>{{}}\[\]][{_TR}]"),        # be^inci, S$zle$me
    re.compile(r"[a-zçğıöşü]{2}\d[a-zçğıöşü]{2}"),                # G6zl
    re.compile(r"[a-zçğıöşü][A-ZÇĞİÖŞÜ][a-zçğıöşü]"),             # TUrkl
    re.compile(r"(?<![\w$])[1Il][$;]"),                           # 1$ (İş)
    re.compile(r"[�·]"),
]


def garble_rate(text: str) -> float:
    """Share of words with typical Turkish OCR damage (lower is better)."""
    words = re.findall(r"\S+", text)
    if len(words) < 5:
        return 1.0
    return sum(any(rx.search(w) for rx in _GARBLE) for w in words) / len(words)


def _read_lines(exe: str, data: str, page: pymupdf.Page, dpi: int = 300):
    png = page.get_pixmap(dpi=dpi, alpha=False).tobytes("png")
    cmd = [exe, "stdin", "stdout", "-l", LANGS, "--psm", "4", "-c", "tessedit_create_tsv=1"]
    if data:
        cmd += ["--tessdata-dir", data]
    run = subprocess.run(cmd, input=png, capture_output=True, timeout=600)
    if run.returncode:
        raise OcrUnavailable("Turkish OCR failed: " + run.stderr.decode(errors="replace")[:200])
    k = 72 / dpi
    lines: dict = {}
    for r in csv.DictReader(io.StringIO(run.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (r.get("text") or "").strip()
        if r.get("level") != "5" or not text:
            continue
        try:
            conf = float(r["conf"])
        except (TypeError, ValueError):
            continue
        if conf < 30:
            continue
        x, y = int(r["left"]) * k, int(r["top"]) * k
        box = pymupdf.Rect(x, y, x + int(r["width"]) * k, y + int(r["height"]) * k)
        lines.setdefault((r["block_num"], r["par_num"], r["line_num"]), []).append((box, text))
    return list(lines.values())


def better(native: str, fresh: str) -> bool:
    """True when the fresh reading should replace the native layer (same rule as the Polish reader)."""
    if not native.strip():
        return bool(fresh.strip())
    n_old, n_new = garble_rate(native), garble_rate(fresh)
    return n_old - n_new >= 0.03 or (n_old > 0.05 and n_new < n_old * 0.7)


def write_layer(page: pymupdf.Page, lines) -> None:
    """Replace the hidden text of a page by `lines` (list of [(Rect, word)]), invisible, at the word positions."""
    body = statistics.median([b.height for ln in lines for b, _ in ln]) * 1.2
    page.add_redact_annot(page.rect, fill=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    font = pymupdf.Font("tiro")
    for line in lines:
        base = statistics.median(b.y1 for b, _ in line)
        size = max(4.0, min(statistics.median(b.height for b, _ in line) * 1.2, body * 2.2))
        for box, text in line:
            pt = pymupdf.Point(box.x0, base - size * 0.15)
            w = pymupdf.TextWriter(page.rect)
            w.append(pt, text + " ", font=font, fontsize=size)
            stretch = box.width / max(font.text_length(text, fontsize=size), 0.1)
            w.write_text(page, render_mode=3, morph=(pt, pymupdf.Matrix(stretch, 1)))


def reread(src, dst, reader=None) -> str:
    """Write dst with a fresh Turkish reading of the scanned pages whose layer is damaged. -> note ('' = unchanged).
    `reader(page) -> lines` replaces Tesseract (tests)."""
    doc = pymupdf.open(src)
    try:
        scanned = [p for p in doc if _full_page_image(p)]
        if not scanned:
            return ""
        if reader is None:
            exe, data = find_tesseract()
            reader = lambda page: _read_lines(exe, data, page)      # noqa: E731
        replaced, kept = [], 0
        for page in scanned:
            native = page.get_text()
            lines = reader(page)
            fresh = " ".join(t for ln in lines for _, t in ln)
            if not lines or not better(native, fresh):
                kept += 1
                continue
            write_layer(page, lines)
            replaced.append(page.number + 1)
        if not replaced:
            return ""
        doc.save(dst, garbage=3, deflate=True)
    finally:
        doc.close()                                  # never leave the upload locked (Windows)
    return (f"Turkish OCR: text layer of page(s) {', '.join(map(str, replaced))} replaced by a fresh reading "
            f"(damaged layer); {kept} page(s) kept their existing text.")
