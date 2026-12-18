"""Polish OCR support: pick a compatible Tesseract, read scanned pages again, keep the more reliable text layer.

* find_tesseract(): looks for a Tesseract 4 or 5 executable (project folder, TESSERACT_CMD, PATH, usual Windows
  folders), rejects 3.x and executables that cannot load the Polish data, and always passes the project's own
  `tessdata` folder with --tessdata-dir, so an old Tesseract installation or a stray TESSDATA_PREFIX cannot interfere.
* reread(): native text is kept when it is reliable. A page with a damaged text layer (^ ? 6 inside words, ...) is
  read again with Polish+English; the fresh words replace the layer only when they look clearly better. Nothing is
  guessed: unreadable text stays as it is and the model is told to repair only obvious errors.
"""
from __future__ import annotations

import csv
import io
import logging
import os
import re
import shutil
import statistics
import subprocess
from pathlib import Path

import pymupdf

log = logging.getLogger("pl_ocr")
ROOT = Path(__file__).resolve().parents[3]
TESSDATA = ROOT / "tessdata"                      # pol.traineddata and eng.traineddata ship with the application
LANGS = "pol+eng"


class OcrUnavailable(RuntimeError):
    pass


def _candidates():
    seen = set()
    env = os.getenv("TESSERACT_CMD")
    local = [ROOT / "tesseract" / "tesseract.exe", ROOT / "tesseract" / "tesseract"]
    pf = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA", "ProgramW6432")]
    win = [Path(b) / sub / "tesseract.exe" for b in pf if b for sub in ("Tesseract-OCR", "Programs/Tesseract-OCR")]
    for c in [env, *local, shutil.which("tesseract"), *win, "/usr/bin/tesseract", "/usr/local/bin/tesseract"]:
        if c and str(c) not in seen and Path(c).exists():
            seen.add(str(c))
            yield str(c)


def _version(exe: str):
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"tesseract\s+v?(\d+)\.(\d+)", (out.stdout + out.stderr), re.I)
    return (int(m[1]), int(m[2])) if m else None


def find_tesseract() -> tuple[str, str]:
    """-> (executable, tessdata dir). Raises OcrUnavailable with a message the user can act on."""
    problems = []
    for exe in _candidates():
        v = _version(exe)
        if v is None or v[0] < 4:
            problems.append(f"{exe}: version {'.'.join(map(str, v)) if v else 'unknown'} is too old (need 4 or 5)")
            continue
        for data in [str(TESSDATA)] + ([os.environ["TESSDATA_PREFIX"]] if os.environ.get("TESSDATA_PREFIX") else []) + [""]:
            cmd = [exe, "--list-langs"] + (["--tessdata-dir", data] if data else [])
            try:
                langs = subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.split()
            except (OSError, subprocess.SubprocessError):
                continue
            if "pol" in langs and "eng" in langs:
                return exe, data
        problems.append(f"{exe}: Polish/English language data not found")
    raise OcrUnavailable(
        "Tesseract OCR 4 or 5 with Polish language data was not found. Install it from "
        "https://github.com/UB-Mannheim/tesseract/wiki (the installer is for Windows), or put its folder "
        "next to start.bat as 'tesseract'. The Polish and English language data are already in the 'tessdata' folder."
        + (" Checked: " + "; ".join(problems) if problems else ""))


# --------------------------------------------------------------------------- reliability of a text layer
_GARBLE = [
    re.compile(r"[A-Za-ząćęłńóśźżĄĆĘŁŃÓŚŹŻ][\^?\\|~`@#<>{}\[\]][A-Za-ząćęłńóśźż]"),          # nast^puje
    re.compile(r"[a-ząćęłńóśźż]{2}\d[a-ząćęłńóśźż]{2}"),                                     # G6rze
    re.compile(r"[a-ząćęłńóśźż][A-Z][a-ząćęłńóśźż]"),                                        # wysokosO
    re.compile(r"[�·]"),                                                           # lost glyphs
]


def garble_rate(text: str) -> float:
    """Share of words that show typical Polish OCR damage (lower is better)."""
    words = re.findall(r"\S+", text)
    if len(words) < 5:
        return 1.0
    bad = sum(any(rx.search(w) for rx in _GARBLE) for w in words)
    return bad / len(words)


def _read_lines(exe: str, data: str, page: pymupdf.Page, dpi: int = 300):
    png = page.get_pixmap(dpi=dpi, alpha=False).tobytes("png")
    cmd = [exe, "stdin", "stdout", "-l", LANGS, "--psm", "4", "-c", "tessedit_create_tsv=1"]
    if data:
        cmd += ["--tessdata-dir", data]
    run = subprocess.run(cmd, input=png, capture_output=True, timeout=600)
    if run.returncode:
        raise OcrUnavailable("Polish OCR failed: " + run.stderr.decode(errors="replace")[:200])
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
        x, y = int(r["left"]) * k, int(r["top"]) * k
        box = pymupdf.Rect(x, y, x + int(r["width"]) * k, y + int(r["height"]) * k)
        if conf < 30:
            continue
        lines.setdefault((r["block_num"], r["par_num"], r["line_num"]), []).append((box, text, conf))
    return [[(b, t) for b, t, _ in ln] for ln in lines.values()]


def _full_page_image(page) -> bool:
    return any(abs(pymupdf.Rect(i["bbox"]) & page.rect) > 0.7 * abs(page.rect) for i in page.get_image_info())


def reread(src, dst) -> str:
    """Write dst with fresh Polish OCR text on the scanned pages whose text layer is damaged. -> note ('' if unchanged)."""
    doc = pymupdf.open(src)
    scanned = [p for p in doc if _full_page_image(p)]
    if not scanned:
        return ""
    exe, data = find_tesseract()
    font = pymupdf.Font("tiro")
    replaced, kept = [], 0
    for page in scanned:
        native = page.get_text()
        lines = _read_lines(exe, data, page)
        fresh = " ".join(t for ln in lines for _, t in ln)
        n_old, n_new = garble_rate(native), garble_rate(fresh)
        # keep the native layer unless it is empty or clearly more damaged than the fresh reading
        if native.strip() and not (n_old - n_new >= 0.03 or (n_old > 0.05 and n_new < n_old * 0.7)):
            kept += 1
            continue
        if not lines:
            continue
        body = statistics.median([b.height for ln in lines for b, _ in ln]) * 1.2
        page.add_redact_annot(page.rect, fill=False)       # remove the old hidden text only
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        for line in lines:
            base = statistics.median(b.y1 for b, _ in line)
            size = max(4.0, min(statistics.median(b.height for b, _ in line) * 1.2, body * 2.2))
            for box, text in line:
                pt = pymupdf.Point(box.x0, base - size * 0.15)
                w = pymupdf.TextWriter(page.rect)
                w.append(pt, text + " ", font=font, fontsize=size)
                stretch = box.width / max(font.text_length(text, fontsize=size), 0.1)
                w.write_text(page, render_mode=3, morph=(pt, pymupdf.Matrix(stretch, 1)))
        replaced.append(page.number + 1)
    if not replaced:
        return ""
    doc.save(dst, garbage=3, deflate=True)
    return (f"Polish OCR: text layer of page(s) {', '.join(map(str, replaced))} replaced by a fresh reading "
            f"(damaged layer); {kept} page(s) kept their existing text.")
