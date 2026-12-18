"""ITALIAN ONLY. Changes here do not affect other languages."""
import csv
import io
import os
import re
import shutil
import statistics
import subprocess

import pymupdf

PROMPT_RULES = """ITALIAN SOURCE RULES:
- Use formal legal English. Translate every Italian word, including headings and single words such as "e" or "TRA".
- Defined terms: use the locked glossary; Conduttore and Conduttrice are the same party.
- Write quotation marks once (never doubled).
- Keep titles: "Dott." = "Dr.", "Sig." = "Mr.", "Sig.ri" = "Messrs.".
- "1°" in a date is "1st". Write the currency word as "euros" every time; keep the € sign where it is used.
- "valida ad ogni effetto di legge" = "valid for all legal purposes".
- The text comes from OCR: a stray "1" or "11" standing for "l'" or "Il" is the Italian article; never copy it.
- "n°" means "no."; keep every address number, amount, code and date exactly as read.
- If the original contradicts itself (e.g. amount in words differs from figures), translate it as written; do not correct it."""

GLOSSARY = {
    "locatore": "Landlord", "locatori": "Landlords", "conduttore": "Tenant", "conduttrice": "Tenant",
    "canone di locazione": "rent", "deposito cauzionale": "security deposit", "recesso": "withdrawal",
    "disdetta": "notice of non-renewal", "pignoramento": "attachment", "oneri accessori": "ancillary charges",
    "allegato": "Annex", "premesse": "recitals", "sublocazione": "subletting",
}


SINGLE_WORDS = {"e": "and", "E": "AND"}


def looks_like(text: str) -> bool:
    words = re.findall(r"[a-zà-ù]+", text.lower())
    marks = sum(w in {"della", "delle", "degli", "che", "nella", "presente", "sono", "dalla", "dell"} for w in words)
    return len(words) > 20 and marks / len(words) > 0.02


def fix_ocr(line: str) -> str:
    """Usual Italian OCR confusions: l read as 1, split numbers."""
    line = re.sub(r"(?<![\w.,/])(?:1|\||\{)(?=['’][A-Za-zà])", "l", line)
    line = re.sub(r"(?<![\w.,/])(?:11|II|1l)(?= (?:contratto|Contratto|Locatore|predetto|Canone)\b)", "Il", line)
    line = re.sub(r"\bde11(?=['’])", "dell", line)
    return re.sub(r"(?<![\d/.,])(\d) (?=\d{1,2}/\d{2})", r"\1", line)


def clean(text: str) -> str:
    return re.sub(r'"{2,}|“{2,}|”{2,}', '"', text)


def _tesseract() -> str:
    exe = os.getenv("TESSERACT_CMD") or shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    try:
        langs = subprocess.run([exe, "--list-langs"], capture_output=True, text=True).stdout.split()
    except OSError:
        raise ValueError("Italian needs Tesseract OCR. Install it with the Italian language, then try again.")
    if "ita" not in langs:
        raise ValueError("Tesseract is installed without Italian. Add the 'Italian' language data (ita).")
    return exe


def _read_lines(exe: str, page) -> list:
    png = page.get_pixmap(dpi=300, alpha=False).tobytes("png")
    run = subprocess.run([exe, "stdin", "stdout", "-l", "ita", "--psm", "4", "-c", "tessedit_create_tsv=1"], input=png, capture_output=True)
    if run.returncode:
        raise ValueError("Italian OCR failed: " + run.stderr.decode(errors="replace")[:200])
    lines: dict = {}
    for r in csv.DictReader(io.StringIO(run.stdout.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (r.get("text") or "").strip()
        if r["level"] != "5" or not text:
            continue
        k = 72 / 300
        x, y = int(r["left"]) * k, int(r["top"]) * k
        box = pymupdf.Rect(x, y, x + int(r["width"]) * k, y + int(r["height"]) * k)
        conf = float(r["conf"])
        # initials and signatures in the margins read as low-confidence junk
        margin = box.x0 > page.rect.width * 0.86
        if conf < 30 or box.height > 28 or (margin and conf < 75):
            continue
        lines.setdefault((r["block_num"], r["par_num"], r["line_num"]), []).append((box, text, conf))
    # scraps of signatures: a few characters, read with little confidence
    return [[(b, t) for b, t, _ in ln] for ln in lines.values()
            if sum(c.isalnum() for _, t, _ in ln for c in t) > 4 or statistics.mean(c for *_, c in ln) > 80]


def _handwriting(page, lines) -> list:
    """Marks outside the printed text area (right/left margin, below the last line): initials and signatures."""
    if not lines:
        return []
    boxes = [b for ln in lines for b, _ in ln]
    rights = sorted(max(b.x1 for b, _ in ln) for ln in lines)
    right, left = rights[int(len(rights) * 0.95) - 1 if len(rights) > 1 else 0], min(b.x0 for b in boxes)
    # last printed text line (the page number sits beside the signatures, so it does not count)
    bottom = max((b.y1 for ln in lines for b, t in ln if not t.isdigit() or b.y0 < page.rect.height * 0.85), default=0)
    cell = 3.0  # points
    pix = page.get_pixmap(dpi=72, colorspace=pymupdf.csGRAY, alpha=False)
    data, w, h = pix.samples, pix.width, pix.height
    dark = {(int(x // cell), int(y // cell)) for y in range(h) for x in range(w) if data[y * pix.stride + x] < 170}
    for b in boxes:  # never touch printed words
        for cx in range(int((b.x0 - 2) // cell), int((b.x1 + 2) // cell) + 1):
            for cy in range(int((b.y0 - 2) // cell), int((b.y1 + 2) // cell) + 1):
                dark.discard((cx, cy))
    found = []
    while dark:
        stack = [dark.pop()]
        group = []
        while stack:
            x, y = stack.pop()
            group.append((x, y))
            for dx in (-2, -1, 0, 1, 2):
                for dy in (-2, -1, 0, 1, 2):
                    if (x + dx, y + dy) in dark:
                        dark.remove((x + dx, y + dy))
                        stack.append((x + dx, y + dy))
        xs, ys = [g[0] for g in group], [g[1] for g in group]
        r = pymupdf.Rect(min(xs) * cell, min(ys) * cell, (max(xs) + 1) * cell, (max(ys) + 1) * cell)
        outside = r.x0 > right - 4 or r.x1 < left - 6 or r.y0 > bottom + 2
        ruled = min(r.width, r.height) <= cell * 2 and max(r.width, r.height) > 80  # lines, scan edges
        if (outside or 24 < r.height < 200) and not ruled and len(group) >= 6 and max(r.width, r.height) >= 12:
            found.append(r + (-2, -2, 2, 2))
    return found


def prepare(src, dst) -> str:
    """Replace the faulty hidden OCR layer of scanned pages with a fresh Italian one."""
    from ..engine.analyze import classify_page
    doc = pymupdf.open(src)
    def full_page_image(p):
        return any(abs(pymupdf.Rect(i["bbox"]) & p.rect) > 0.7 * abs(p.rect) for i in p.get_image_info())
    scanned = [p for p in doc if full_page_image(p) or classify_page(p) == "scanned"]
    if not scanned:
        return ""
    removed = 0
    exe, font = _tesseract(), pymupdf.Font("tiro")
    pages = [(p, _read_lines(exe, p)) for p in scanned]
    heights = [statistics.median(b.height for b, _ in ln) for _, ls in pages for ln in ls if len(ln) > 5]
    body = statistics.median(heights) * 1.2 if heights else 11.0  # one body size for the whole document
    for page, lines in pages:
        page.add_redact_annot(page.rect, fill=False)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
        # at the foot of the page, keep only page numbers and confidently printed words
        foot = page.rect.height * 0.88
        lines = [kept for ln in lines
                 if (kept := [(b, t) for b, t in ln if b.y0 < foot or t.isdigit() or (len(t) > 3 and t.isalpha())])]
        # a "word" starting beyond the right edge of the text is a scribble read as letters
        ends = sorted(max(b.x1 for b, _ in ln) for ln in lines)
        edge = ends[int(len(ends) * 0.9)] + 6 if ends else page.rect.width
        lines = [kept for ln in lines if (kept := [(b, t) for b, t in ln if b.x0 < min(edge, page.rect.width * 0.9)])]
        marks = _handwriting(page, lines)
        removed += len(marks)
        pix = page.get_pixmap(dpi=36, colorspace=pymupdf.csGRAY, alpha=False)
        paper = statistics.median(pix.samples) / 255  # match the paper shade
        for r in marks:  # blank the pixels of the scan itself, not just cover them
            page.add_redact_annot(r, fill=(paper, paper, paper))
        if marks:
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS)
        for line in lines:
            base = statistics.median(b.y1 for b, _ in line)
            tall = statistics.median(b.height for b, _ in line) * 1.2
            size = tall if tall > body * 1.35 else body
            fixed = fix_ocr(" ".join(t for _, t in line)).split()
            if len(fixed) == len(line):
                line = [(b, t) for (b, _), t in zip(line, fixed)]
            for box, text in line:
                point = pymupdf.Point(box.x0, base - size * 0.15)
                writer = pymupdf.TextWriter(page.rect)
                writer.append(point, text + " ", font=font, fontsize=size)
                stretch = box.width / max(font.text_length(text, fontsize=size), 0.1)
                writer.write_text(page, render_mode=3, morph=(point, pymupdf.Matrix(stretch, 1)))
    doc.save(dst, garbage=3, deflate=True)
    return f"Italian processing ran: {len(pages)} scanned page(s) read again, {removed} handwritten mark(s) removed."
