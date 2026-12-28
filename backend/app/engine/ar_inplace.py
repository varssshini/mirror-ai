"""Arabic -> English in place: digital PDFs only, no other language. The pages stay as they are; every Arabic run is
replaced by English at the same position.

is_scan()      invisible text over a picture is a scan: this module refuses it (ar_scan.py reads scans)
repair_*()     /ActualText, /ReversedChars and the letter tables of the fonts, on a copy of the file
read()         Arabic runs with their exact places -> units (one line, or the lines of one paragraph or cell)
chains()       a sentence that runs over several units is translated as one text and shared out again in reading order
render()       only the unit rectangles are erased; English in Calibri / Carlito, in the original colour
check()        the finished file is compared with the original; report() writes the result as a web page with pictures

Words come from ar_text.lines_of and not from get_text("words"): the latter cuts joined Arabic words into pieces and
reverses figures (1435 is read as 5341). Prompts, batches and retries are those of translate.py, unchanged."""
from __future__ import annotations

import base64
import html
import re
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import pymupdf

from . import analyze as an
from . import ar_text, calibri_pdf
from .model import DocModel, Page, Paragraph
from .protect import needs_translation, restore
from .typeset import BASE14, Plan
from ..languages.ar import HAS_ARABIC, western

ENABLED = True                                           # False: digital Arabic PDFs go the way of V54
FAMILY = "inplace"
REPORT = "qa_report.html"
FLOOR_LINE, FLOOR_FLAG, SMALLEST = 0.75, 0.7, 4.6        # shrink one line to 75 %; flag below 70 %; never below 4.6 pt
LONG = 1.6                                               # English longer than this times the Arabic is flagged
SCAN = ("This Arabic PDF is a scan: its text is invisible and lies over a picture of the page. It has to be read by text "
        "recognition (OCR) first. Nothing was sent to the AI.")
_LETTERS = re.compile("[\u0621-\u064a\u066e-\u06d3\u06fa-\u06ff\ufb50-\ufdff\ufe70-\ufefc]")
_INDIC = re.compile("[\u0660-\u0669\u06f0-\u06f9]")
_TAGS = re.compile(r"</?(?:b|i|sup|sub)>")
_ENDS = re.compile(r"[.:;؛!?؟]\W*$")


# ---------------------------------------------------------------- 1. real text?
def is_scan(page) -> bool:
    return an.classify_page(page) == "scanned"


# ---------------------------------------------------------------- 2. repair
_TOKEN = re.compile(rb"%[^\r\n]*|\((?:[^()\\]|\\.)*\)|<<|>>|<[0-9A-Fa-f\s]*>|/[^\s()<>\[\]{}/%]*|[\[\]{}()]|[^\s()<>\[\]{}/%]+", re.S)


def _string_end(data: bytes, at: int) -> int:
    """End of a (string) that may hold brackets of its own."""
    depth = 0
    while at < len(data):
        c = data[at]
        if c == 0x5c:
            at += 1
        elif c == 0x28:
            depth += 1
        elif c == 0x29:
            depth -= 1
            if not depth:
                return at + 1
        at += 1
    return len(data)


def _tokens(data: bytes):
    at = 0
    while m := _TOKEN.search(data, at):
        start, at = m.span()
        if data[start:start + 1] == b"(":
            at = _string_end(data, start)
        yield data[start:at], start, at
        if data[start:at] == b"ID":                      # picture data inside the page: not text
            end = re.compile(rb"\sEI(?=\s|$)").search(data, at)
            at = end.end() if end else len(data)


def strip_marks(data: bytes) -> bytes:
    """A content stream without /ActualText entries and /ReversedChars marks. What is drawn does not change."""
    if b"/ActualText" not in data and b"/ReversedChars" not in data:
        return data
    out, last, value_of = [], 0, None
    for token, a, b in _tokens(data):
        if value_of is not None:                         # the string after /ActualText
            out.append(data[last:value_of])
            last, value_of = b, None
        elif token == b"/ActualText":
            value_of = a
        elif token == b"/ReversedChars":
            out += [data[last:a], b"/Span"]
            last = b
    return b"".join(out) + data[last:]


def _letters_of(value: str) -> str:
    """One entry of a font's letter table: ordinary letters, no leading blanks, lam-alef in the order it is read."""
    text = unicodedata.normalize("NFKC", value)
    text = text.lstrip() if len(text) > 1 and text.strip() else text
    return text[::-1] if re.fullmatch("[اأإآ]ل", text) else text


def repair_marks(doc) -> int:
    """Before reading. In place; the caller passes a copy. -> how many places were changed"""
    done, streams = 0, set()
    for page in doc:
        streams |= set(page.get_contents()) | {x[0] for x in page.get_xobjects()}
    for x in streams:
        old = doc.xref_stream(x) or b""
        new = strip_marks(old)
        if new != old:
            doc.update_stream(x, new)
            done += 1
    for x in range(1, doc.xref_length()):                # named property lists and the structure tree
        if doc.xref_get_key(x, "ActualText")[0] == "string":
            doc.xref_set_key(x, "ActualText", "null")
            done += 1
    return done


def repair_letters(doc) -> int:
    """After reading: ordinary letters in the letter tables. ar_text.py needs the joined forms (beginning, middle, end of
    a word) that this takes away, to see where a word ends; the second reader and the finished file are better off without."""
    done = 0
    for x in {f[0] for page in doc for f in page.get_fonts(full=True)}:
        kind, value = doc.xref_get_key(x, "ToUnicode")
        if kind != "xref":
            continue
        stream = int(value.split()[0])
        cmap = (doc.xref_stream(stream) or b"").decode("latin-1")
        table = calibri_pdf._mapping(cmap)
        new = {c: _letters_of(v) for c, v in table.items()}
        wide = re.search(r"begincodespacerange\s*<(\w+)>", cmap)
        if new != table and wide and len(wide.group(1)) == 4:
            doc.update_stream(stream, calibri_pdf._cmap(new))
            done += 1
    return done


def _bag(text: str) -> Counter:
    text = unicodedata.normalize("NFKC", text).translate({0x6cc: 0x64a, 0x649: 0x64a, 0x6be: 0x647, 0x6c1: 0x647, 0x6a9: 0x643})
    return Counter(c for c in western(ar_text.plain_letters(text)) if _LETTERS.match(c) or c.isdigit())


def second_reading(data: bytes, pages: list[str]) -> list[dict]:
    """Letters and digits per page, compared with another PDF reader (pypdf). Order plays no part."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return []
    import io
    out = []
    reader = PdfReader(io.BytesIO(data))
    for n, mine in enumerate(pages):
        try:
            other = _bag(reader.pages[n].extract_text() or "")
        except Exception:  # noqa: BLE001 - the comparison is a check, not a step of the work
            out.append({"page": n + 1, "same": None, "missing": "", "extra": ""})
            continue
        own = _bag(mine)
        out.append({"page": n + 1, "same": own == other, "missing": "".join((other - own).elements()),
                    "extra": "".join((own - other).elements())})
    return out


# ---------------------------------------------------------------- 3. runs
@dataclass
class Run:
    text: str
    box: tuple
    baseline: float
    size: float
    bold: bool
    color: int
    cell: tuple | None
    first: float = 0.0                                   # width of its first word


@dataclass
class Unit:
    page: int
    runs: list[Run]
    id: str = ""
    align: str = "right"
    group: int = -1                                      # units of one sentence
    target: str | None = None
    flags: list[str] = field(default_factory=list)

    @property
    def box(self) -> tuple:
        b = [r.box for r in self.runs]
        return min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)

    @property
    def text(self) -> str:
        return " ".join(r.text for r in self.runs)


def _union(boxes) -> tuple:
    boxes = list(boxes)
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def _kind(text: str) -> str:
    text = _TAGS.sub("", text)
    return "A" if _LETTERS.search(text) else "L" if re.search(r"[^\W\d_]", text) else "N" if re.search(r"\d", text) else "P"


def _split_line(line) -> tuple[list[list], list]:
    """-> (word groups to translate, words that stay on the page).
    Latin words at the edge of a short label stay ("نوع العقد  Contract Type"). Inside a sentence they and the figures move
    with it: English runs the other way, and "5 % of" would otherwise read "of 5 %"."""
    seen = sorted(line.words, key=lambda w: -w.bbox[2])
    clusters: list[list] = []
    for w in seen:
        if clusters and clusters[-1][-1].bbox[0] - w.bbox[2] <= 0.9 * line.size:
            clusters[-1].append(w)
        else:
            clusters.append([w])
    groups, stay = [], []
    for c in clusters:
        kinds = [_kind(w.text) for w in c]
        if "A" not in kinds:
            stay += c
            continue
        a, b = 0, len(c)
        if kinds.count("A") <= 3:
            first, last = kinds.index("A"), len(kinds) - 1 - kinds[::-1].index("A")
            if "L" in kinds[:first]:
                a = max(i for i in range(first) if kinds[i] == "L") + 1
                a += next((i for i, k in enumerate(kinds[a:]) if k != "P"), 0)
            if "L" in kinds[last + 1:]:
                b = min(i for i in range(last + 1, len(c)) if kinds[i] == "L")
                while kinds[b - 1] == "P":
                    b -= 1
        inside = {id(w) for w in c[a:b]}
        groups.append([w for w in line.words if id(w) in inside])
        stay += [w for w in c if id(w) not in inside]
    return groups, stay


def _indic(page) -> list[tuple]:
    """Places of Arabic-Indic digits: a figure that stands alone is written with Western digits too."""
    return [c[3] for t in page.get_texttrace() for c in t["chars"] if c[0] > 0 and _INDIC.match(chr(c[0]))]


def _surfaces(page) -> list[tuple]:
    """Coloured surfaces and boxes: text on one of them does not leave it."""
    out = []
    for d in page.get_drawings():
        r = d["rect"]
        if d.get("fill") is not None and r.width > 12 and r.height > 6 and (r.width < 0.97 * page.rect.width or r.height < 0.5 * page.rect.height):
            out.append(tuple(r))
    return out


def _within(box, frames, slack=1.5) -> tuple | None:
    """The smallest frame around a box."""
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    fits = [f for f in frames if f[0] - slack < box[0] and box[2] < f[2] + slack and f[1] < y < f[3] and f[0] < x < f[2]]
    return min(fits, key=lambda f: (f[2] - f[0]) * (f[3] - f[1]), default=None)


@dataclass
class Sheet:
    """What is on a page besides the units."""
    width: float
    height: float
    cells: list
    rules: list
    stay: list                                           # boxes of words that are not touched
    frames: list
    pictures: list
    text: str
    skipped: int
    doubtful: bool
    units: list = field(default_factory=list)


def _runs(page, number: int) -> tuple[list[Run], Sheet]:
    rules = [tuple(float(v) for v in r) for r in an._rules_from_drawings(page)]
    pw, ph = page.rect.width, page.rect.height
    cells = an._merge_cells(an.detect_cells(rules, pw, ph), an._cells_from_find_tables(page, rules))
    cells = [tuple(float(v) for v in c) for c in cells if c[2] - c[0] < 0.97 * pw or c[3] - c[1] < 0.5 * ph]
    lines, skipped, doubtful = ar_text.lines_of(page, cells)
    digits = _indic(page)
    runs, stay = [], []
    for ln in lines:
        groups, rest = _split_line(ln)
        for w in rest:
            x0, y0, x1, y1 = w.bbox
            if _kind(w.text) == "N" and any(x0 - .5 < (d[0] + d[2]) / 2 < x1 + .5 and y0 < (d[1] + d[3]) / 2 < y1 for d in digits):
                groups.append([w])
            else:
                stay.append(w.bbox)
        for g in groups:
            box = _union(w.bbox for w in g)
            text = _TAGS.sub("", " ".join(w.text for w in g)).strip()
            lead = max(g, key=lambda w: len(w.text))
            runs.append(Run(text, box, ln.baseline, ln.size, sum(w.bold for w in g) * 2 > len(g), lead.color,
                            _within(box, cells), g[0].bbox[2] - g[0].bbox[0]))
    pictures = [tuple(i["bbox"]) for i in page.get_image_info() if i["bbox"][2] - i["bbox"][0] < 0.9 * pw]
    sheet = Sheet(pw, ph, cells, rules, stay, cells + _surfaces(page), pictures, " ".join(ln.text for ln in lines), skipped, doubtful)
    return runs, sheet


# ---------------------------------------------------------------- 4. units
def _between(rules, a: tuple, b: tuple) -> bool:
    """A drawn line between two boxes that stand one above the other."""
    x0, x1 = max(a[0], b[0]), min(a[2], b[2])
    ya, yb = (a[1] + a[3]) / 2, (b[1] + b[3]) / 2
    return any(r[2] - r[0] > r[3] - r[1] and ya < (r[1] + r[3]) / 2 < yb and min(x1, r[2]) - max(x0, r[0]) > 0 for r in rules)


def _left_of_column(run: Run, runs: list[Run], sheet: Sheet) -> float:
    if run.cell:
        return run.cell[0] + 3
    same = [r.box[0] for r in runs if not r.cell and abs(r.box[2] - run.box[2]) < 3 and r.size < 1.1 * run.size]
    return min(same + [run.box[0]])


def _continues(u: Unit, r: Run, runs: list[Run], sheet: Sheet) -> bool:
    a = u.runs[-1]
    pitch = r.baseline - a.baseline
    if a.cell != r.cell or abs(a.size - r.size) > 0.05 * a.size or a.color != r.color or a.bold != r.bold \
            or not 0.9 * a.size <= pitch <= 1.55 * a.size or _between(sheet.rules, a.box, r.box) or ar_text._LIST.match(r.text):
        return False
    if min(a.box[2], r.box[2]) - max(a.box[0], r.box[0]) <= 0:
        return False
    right, centre = abs(a.box[2] - r.box[2]) < 2.5, abs(a.box[0] + a.box[2] - r.box[0] - r.box[2]) < 5
    if not right and not centre:
        return False
    if a.cell:
        return not _ENDS.search(a.text) or a.box[0] - a.cell[0] < r.first + a.size
    # free text: the line was full, so the next word had to go to the next line
    left = _left_of_column(a, runs, sheet)
    return right and a.box[0] - left < r.first + 0.6 * a.size and a.box[2] - a.box[0] > 0.2 * sheet.width


def _alignment(u: Unit, sheet: Sheet) -> str:
    boxes = [r.box for r in u.runs]
    middle = [(b[0] + b[2]) / 2 for b in boxes]
    frame = _within(u.box, sheet.frames)
    if len(boxes) > 1 and max(middle) - min(middle) < 2.5 and max(b[2] for b in boxes) - min(b[2] for b in boxes) > 2.5:
        return "center"
    b = u.box
    if frame:
        lo, hi = b[0] - frame[0], frame[2] - b[2]
        if min(lo, hi) > 3 and abs(lo - hi) < max(3.0, 0.06 * (frame[2] - frame[0])) and hi > 6:
            return "center"
    elif len(boxes) == 1 and abs(b[0] + b[2] - sheet.width) < 6 and b[2] - b[0] < 0.7 * sheet.width:
        return "center"
    return "left" if len(boxes) > 1 and (not frame or max(r[2] - r[0] for r in boxes) > 150) else "right"


def _overlap(a, b, by=0.5) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > by and min(a[3], b[3]) - max(a[1], b[1]) > by


def _core(r: Run) -> tuple:
    """The printed height of a line: font boxes of neighbouring lines may touch."""
    return r.box[0], max(r.box[1], r.baseline - 0.8 * r.size), r.box[2], min(r.box[3], r.baseline + 0.25 * r.size)


def _core_of(u: Unit) -> tuple:
    return _union(_core(r) for r in u.runs)


def units_of(runs: list[Run], sheet: Sheet, number: int) -> list[Unit]:
    units: list[Unit] = []
    for r in sorted(runs, key=lambda r: (round(r.baseline, 1), -r.box[2])):
        host = next((u for u in reversed(units) if _continues(u, r, runs, sheet)), None)
        if host:
            host.runs.append(r)
        else:
            units.append(Unit(number, [r]))
    # another run on the last line of a paragraph: the boxes overlap, so the paragraph is cut again
    again = True
    while again:
        again = False
        for u in units:
            hit = [v for v in units if v is not u and _overlap(_core_of(u), _core_of(v))]
            if len(u.runs) > 1 and hit:
                k = next((i for i, r in enumerate(u.runs) if i and any(min(_core(r)[3], _core_of(v)[3]) - max(_core(r)[1], _core_of(v)[1]) > .5
                                                                      for v in hit)), len(u.runs) - 1)
                at = units.index(u)
                units[at:at + 1] = [Unit(number, u.runs[:k]), Unit(number, u.runs[k:])]
                again = True
                break
    units.sort(key=lambda u: (round(u.box[1] / 4), -u.box[2]))
    for i, u in enumerate(units):
        u.id, u.align = f"p{number}-{i}", _alignment(u, sheet)
    return units


def chains(units: list[Unit], sheet: Sheet) -> list[list[Unit]]:
    """Units that hold one sentence. A label in a list of short lines is never joined to the next one."""
    runs = [r for u in units for r in u.runs]
    out: list[list[Unit]] = []
    for u in units:
        a = out[-1][-1] if out else None
        last, first = (a.runs[-1], u.runs[0]) if a else (None, None)
        if a and not last.cell and not first.cell and not _ENDS.search(a.text) and not ar_text._LIST.match(first.text) \
                and abs(last.size - first.size) < 0.05 * last.size and last.bold == first.bold and last.color == first.color \
                and abs(last.box[2] - first.box[2]) < 3 and 0.9 * last.size <= first.baseline - last.baseline <= 2 * last.size \
                and not _between(sheet.rules, last.box, first.box):
            left = _left_of_column(last, runs, sheet)
            width = last.box[2] - left
            full = lambda r: r.box[2] - r.box[0] > 0.8 * width and width > 0.45 * sheet.width  # noqa: B023,E731
            if full(last) or full(first) and len(out[-1]) > 1:       # "long line / short rest / long line" was wrapped twice
                out[-1].append(u)
                continue
        out.append([u])
    return out


def read(doc) -> list[Sheet]:
    sheets, group = [], 0
    for n, page in enumerate(doc):
        runs, sheet = _runs(page, n)
        sheet.units = units_of(runs, sheet, n)
        for chain in chains(sheet.units, sheet):
            if len(chain) > 1:
                for u in chain:
                    u.group, u.align = group, "left"
            group += 1
        sheets.append(sheet)
    clause_order([u for s in sheets for u in s.units])
    return sheets


_NUMBER = re.compile(r"\d{1,3}(?:[-.]\d{1,3}){1,4}(?![\d/.-])")


def clause_order(units: list[Unit]) -> None:
    """A clause number is drawn as 5-1 or as 1-5, depending on the program that wrote the PDF. The order of the numbers in the
    document tells which it is: 5-1, 5-2, 5-3 goes on, 1-5, 2-5, 3-5 does not."""
    rows = [(u, m.group()) for u in units if (m := _NUMBER.match(u.text))]
    ways = []
    for step in (1, -1):
        seen = [[int(v) for v in re.split("[-.]", number)][::step] for _, number in rows]
        ways.append(sum(b == a + [1] or any(b == a[:k] + [a[k] + 1] + [1] * n for k in range(len(a)) for n in range(3))
                        for a, b in zip(seen, seen[1:])))
    for u, number in rows:
        parts = re.split("([-.])", number)
        if ways[1] > ways[0]:
            u.runs[0].text = "".join(parts[::-1]) + u.runs[0].text[len(number):]
        elif ways[0] == ways[1] and parts != parts[::-1]:
            u.flags.append(f"Check the clause number: {number} or {''.join(parts[::-1])}")


# ---------------------------------------------------------------- 5. translate
def share(text: str, room: list[float]) -> list[str]:
    """One English sentence over several places, in proportion to their room. Read one after the other they give the text."""
    words = text.split()
    total, out, at, used = sum(room) or 1.0, [], 0, 0.0
    length = sum(len(w) + 1 for w in words) or 1
    upto = 0.0
    for k, part in enumerate(room):
        upto += part
        take = []
        while at < len(words) and (k == len(room) - 1 or used + (len(words[at]) + 1) / 2 <= length * upto / total):
            take.append(words[at])
            used += len(words[at]) + 1
            at += 1
        out.append(" ".join(take))
    return out


def translate(sheets: list[Sheet], settings, progress=None) -> dict:
    """Fills in the targets. -> {"segments", "characters"}"""
    from .translate import translate_segments
    from ..languages import ar
    texts: list[tuple[list[Unit], str, list[str], list[str]]] = []
    for sheet in sheets:
        by: dict = {}
        for u in sheet.units:
            by.setdefault(u.group if u.group >= 0 else u.id, []).append(u)
        for units in by.values():
            text, values, hints = ar.protect(western(" ".join(u.text for u in units)), "ar", as_shown=True)   # list items are units of their own
            texts.append((units, text, values, hints))
    unique: dict[str, str] = {}
    for _, text, _, _ in texts:
        if needs_translation(text) or HAS_ARABIC.search(text):
            unique.setdefault(text, f"s{len(unique)}")
    segments = [{"id": i, "text": t} for t, i in unique.items()]
    results, problems = translate_segments(segments, settings, progress) if segments else ({}, {})
    for units, text, values, hints in texts:
        sid = unique.get(text)
        got = results.get(sid) if sid else text          # a figure alone: Western digits, no AI
        notes = list(problems.get(sid, [])) + hints
        if got is None:
            notes = notes or ["no translation returned"]
        else:
            got = _TAGS.sub("", restore(got, values)).strip()
            left = _LETTERS.search(got)
            if left:
                notes.append("Check: Arabic text left in the translation")
            if not got:
                notes.append("Check: the translation is empty, the Arabic was only erased")
            source = " ".join(u.text for u in units)
            if len(got) > LONG * len(source) and len(got) > 12:
                notes.append(f"Check: the English is {len(got) / max(1, len(source)):.1f} times as long as the Arabic")
            lost = Counter(re.findall(r"\d+", western(source))) - Counter(re.findall(r"\d+", got))
            if lost:
                notes.append("Check the figures: missing in the English: " + ", ".join(lost))
            gone = [w for w in dict.fromkeys(re.findall(r"[A-Za-z]{2,}", source)) if w.lower() not in got.lower()]
            if gone:
                notes.append("Check: words in Latin letters missing in the English: " + ", ".join(gone[:5]))
            notes += [f"Check: {m}" for m in ar.validate(text, got, "ar") if "FLAG" in m]
        room = [len(u.runs) * max(u.box[2] - u.box[0], 1) for u in units]
        parts = [got] if len(units) == 1 or got is None else share(got, room)
        for k, u in enumerate(units):
            u.target = parts[k] if got is not None else None
            u.flags += notes
    return {"segments": len(segments), "characters": sum(len(s["text"]) for s in segments)}


# ---------------------------------------------------------------- 6. room and size
@lru_cache(maxsize=2)
def _font(bold: bool) -> pymupdf.Font:
    name = BASE14.get(("calibri", bold, False))
    return pymupdf.Font(fontbuffer=calibri_pdf.without_ligatures(name)) if name else pymupdf.Font("hebo" if bold else "helv")


@lru_cache(maxsize=20000)
def _width(bold: bool, word: str) -> float:
    """Width of a word at 1 pt: widths add up and grow with the size, so each word is measured once."""
    return _font(bold).text_length(word, 1)


def _wrap(bold: bool, text: str, size: float, width: float) -> list[str] | None:
    """None: one word is wider than the place."""
    out, limit, blank = [], (width + 0.01) / size, _width(bold, " ")
    for part in text.split("\n"):
        line, used = [], 0.0
        for word in part.split():
            w = _width(bold, word)
            if w > limit:
                return None
            if line and used + blank + w > limit:
                out.append(" ".join(line))
                line, used = [word], w
            else:
                used += w + (blank if line else 0)
                line.append(word)
        out.append(" ".join(line))
    return out


def _free(box: tuple, frame: tuple, obstacles: list, align: str) -> tuple:
    """How far a block may grow: (left, right) beside its lines, then (top, bottom) over that width."""
    x0, y0, x1, y1 = box
    beside = [o for o in obstacles if min(o[3], y1) - max(o[1], y0) > 0.3]
    left = max([frame[0]] + [o[2] + 2 for o in beside if o[2] <= x0 + 1])
    right = min([frame[2]] + [o[0] - 2 for o in beside if o[0] >= x1 - 1])
    if align == "center":
        half = max((x1 - x0) / 2, min((x0 + x1) / 2 - left, right - (x0 + x1) / 2))
        left, right = (x0 + x1) / 2 - half, (x0 + x1) / 2 + half
    else:
        right = x1
    left, right = min(left, x0), max(right, x1)
    over = [o for o in obstacles if min(o[2], right) - max(o[0], left) > 0.3]
    top = max([frame[1]] + [o[3] + 0.5 for o in over if o[3] <= y0 + 1])
    low = min([frame[3]] + [o[1] - 0.5 for o in over if o[1] >= y1 - 1])
    return left, min(top, y0), right, max(low, y1)


def _fit(p: Paragraph, frame: tuple, obstacles: list) -> dict:
    """-> {"size", "lines": [(x, baseline, text)], "forced"}"""
    font, text = _font(p.bold), (p.target or "").strip()
    n0 = len(p.lines)
    base = [ln["baseline"] for ln in p.lines]
    y0, y1 = base[0] - 0.75 * p.size, base[-1] + 0.22 * p.size
    box = (p.bbox[0], y0, p.bbox[2], y1)
    left, top, right, low = _free(box, frame, obstacles, p.align)
    p.avail = tuple(round(v, 2) for v in (left, top, right, low))
    width = right - left
    if not text:
        return {"size": p.size, "lines": [], "forced": False}

    def place(lines, size, pitch, first):
        out = []
        for i, t in enumerate(lines):
            w = font.text_length(t, size)
            x = left if p.align == "left" else (left + right - w) / 2 if p.align == "center" else right - w
            out.append((x, first + i * pitch, t))
        return out

    def block(lines, size):
        """Lines at 1.15 times the size, in the free height: around the old place in a cell, else downwards."""
        pitch = 1.15 * size
        height = 0.75 * size + (len(lines) - 1) * pitch + 0.22 * size
        if height > low - top + 0.01:
            return None
        at = (y0 + y1 - height) / 2 if p.cell else y0
        at = max(top, min(at, low - height))
        return place(lines, size, pitch, at + 0.75 * size)

    steps = lambda lo: [p.size - 0.2 * k for k in range(int((p.size - lo) / 0.2 + 1e-6) + 1)]  # noqa: E731
    if n0 == 1 and "\n" not in text:
        size = min(p.size, p.size * width / max(font.text_length(text, p.size), 0.01))
        if size >= FLOOR_LINE * p.size:
            return {"size": size, "lines": place([text], size, 0, base[0]), "forced": False}
    else:
        pitch = (base[-1] - base[0]) / (n0 - 1) if n0 > 1 else 1.15 * p.size
        for size in steps(FLOOR_LINE * p.size):
            lines = _wrap(p.bold, text, size, width)
            if lines and len(lines) <= n0:
                if p.align == "center":                  # fewer lines than before stay in the middle of the old place
                    base = [base[0] + (n0 - len(lines)) * pitch / 2]
                return {"size": size, "lines": place(lines, size, pitch, base[0]), "forced": False}
    for size in steps(min(SMALLEST, p.size)):
        lines = _wrap(p.bold, text, size, width)
        got = block(lines, size) if lines else None
        if got:
            return {"size": size, "lines": got, "forced": False}
    size = min(SMALLEST, p.size)                         # forced: smaller still, so that nothing leaves the place
    while size > 2:
        lines = _wrap(p.bold, text, size, width)
        got = block(lines, size) if lines else None
        if got:
            break
        size -= 0.2
    else:
        got = place([text], size, 0, base[0])
    return {"size": size, "lines": got, "forced": True}


def to_model(sheets: list[Sheet]) -> DocModel:
    pages = []
    for n, s in enumerate(sheets):
        paras = []
        for u in s.units:
            base = [r.baseline for r in u.runs]
            paras.append(Paragraph(
                id=u.id, page=n, bbox=u.box, avail=u.box, source=u.text, size=round(u.runs[0].size, 2), bold=u.runs[0].bold,
                lines=[{"bbox": r.box, "baseline": r.baseline} for r in u.runs], color=u.runs[0].color, family=FAMILY,
                align=u.align, pitch=(base[-1] - base[0]) / (len(base) - 1) if len(base) > 1 else 0.0, cell=u.runs[0].cell,
                target=u.target, flags=u.flags, translate=u.target is not None))
        pages.append(Page(number=n, width=s.width, height=s.height, kind="digital", paragraphs=paras, cells=s.cells, rules=s.rules,
                          skipped_lines=s.skipped))
    return DocModel(pages=pages, source_lang="ar", target_lang="en")


def owns(model: DocModel) -> bool:
    return any(p.family == FAMILY for p in model.paragraphs())


def lay_out(model: DocModel, sheets: list[Sheet]) -> None:
    """The place and size of every line; kept with the paragraph, so that an edit can be fitted without the source file."""
    for pm, sheet in zip(model.pages, sheets):
        todo = [p for p in pm.paragraphs if p.translate]
        fixed = [*sheet.stay, *sheet.pictures] + [b for p in pm.paragraphs if not p.translate for b in [ln["bbox"] for ln in p.lines]]
        # drawn lines stop a block from the side they are on
        lines = [r for r in sheet.rules if min(r[2] - r[0], r[3] - r[1]) < 3]
        seams = [e for f in sheet.frames for e in ((f[0], f[1], f[0], f[3]), (f[2], f[1], f[2], f[3]), (f[0], f[1], f[2], f[1]), (f[0], f[3], f[2], f[3]))]
        inked = [b for b in [*fixed, *sheet.frames, *sheet.rules, *(p.bbox for p in pm.paragraphs)] if b[2] - b[0] < 0.97 * pm.width]
        margin = min([b[0] for b in inked] + [pm.width - max([b[2] for b in inked], default=pm.width)])
        for p in todo:
            frame = _within(p.bbox, sheet.frames)
            area = (frame[0] + 2, frame[1] + 0.8, frame[2] - 2, frame[3] - 0.8) if frame else \
                (max(4.0, margin), 4.0, pm.width - 4, pm.height - 4)
            near = [*fixed, *lines, *[s for s in seams if not frame or _overlap((s[0] - 1, s[1] - 1, s[2] + 1, s[3] + 1), frame, 0)]]
            others = [q for q in todo if q is not p]
            taken = [q.fit["box"] if q.fit.get("box") else (q.bbox[0], q.lines[0]["baseline"] - 0.75 * q.size, q.bbox[2],
                                                            q.lines[-1]["baseline"] + 0.22 * q.size) for q in others]
            p.fit = {"room": [area, [tuple(round(v, 2) for v in b) for b in near + taken
                                     if b[3] > p.bbox[1] - 3 * p.size and b[1] < p.bbox[3] + 80]]}
            _apply(p)


def _apply(p: Paragraph) -> None:
    room = p.fit["room"]
    got = _fit(p, tuple(room[0]), [tuple(b) for b in room[1]])
    size, scale = got["size"], got["size"] / p.size
    font = _font(p.bold)
    boxes = [(x, y - 0.75 * size, x + font.text_length(t, size), y + 0.22 * size) for x, y, t in got["lines"]]
    p.fit = {"size": round(size, 2), "scale": round(scale, 3), "lines": len(got["lines"]), "overflow": got["forced"], "room": room,
             "placed": [[round(x, 2), round(y, 2), t] for x, y, t in got["lines"]], "text": p.target,
             "box": [round(v, 2) for v in _union(boxes)] if boxes else None}
    p.flags = [f for f in p.flags if not f.startswith("Layout:")]
    if got["forced"]:
        p.flags.append(f"Layout: no room for the English, set in {size:.1f} pt")
    elif scale < FLOOR_FLAG:
        p.flags.append(f"Layout: the English had to be set at {100 * scale:.0f} % of the original size")


# ---------------------------------------------------------------- 7. draw
def erase(doc, model: DocModel) -> None:
    """Only the text in the unit rectangles; pictures, lines and coloured surfaces are not touched."""
    for pm in model.pages:
        page = doc[pm.number]
        links = page.get_links()
        rects = [ln for p in pm.paragraphs if p.translate for ln in p.lines]
        for ln in rects:
            x0, y0, x1, y1 = ln["bbox"]
            h = y1 - y0
            page.add_redact_annot(pymupdf.Rect(x0 + 0.2, max(y0 + 0.2, y0 + 0.2 * h), x1 - 0.2, min(y1 - 0.2, y1 - 0.2 * h)), fill=False, cross_out=False)
        if rects:
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                                  text=pymupdf.PDF_REDACT_TEXT_REMOVE)
            left = [tuple(k["from"]) for k in page.get_links()]
            for k in links:                              # erasing text also removes the links over it
                if tuple(k["from"]) not in left:
                    page.insert_link(k)


def render(model: DocModel, clean_path: str, out_path: str) -> None:
    doc = pymupdf.open(clean_path)
    before = calibri_pdf.font_xrefs(doc)
    layer = pymupdf.open()
    for pm in model.pages:
        sheet = layer.new_page(width=pm.width, height=pm.height)
        writers: dict = {}
        for p in pm.paragraphs:
            if not p.translate:
                continue
            if p.fit.get("room") and p.fit.get("text") != p.target:      # changed in the editor
                p.target = _TAGS.sub("", p.target or "")
                _apply(p)
            if "placed" not in p.fit:                                    # a block that was added in the editor
                p.fit = {**p.fit, "room": [[p.bbox[0], p.bbox[1], pm.width - 4, pm.height - 4], []]}
                p.target = _TAGS.sub("", p.target or "")
                p.lines = p.lines or [{"bbox": p.bbox, "baseline": p.bbox[1] + p.size}]
                _apply(p)
            w = writers.setdefault(p.color, pymupdf.TextWriter(sheet.rect))
            for x, y, t in p.fit["placed"]:
                if t:
                    w.append((x, y), t, font=_font(p.bold), fontsize=p.fit["size"])
        for color, w in writers.items():
            w.write_text(sheet, color=tuple((color >> k & 255) / 255 for k in (16, 8, 0)))
    layer.subset_fonts()
    for pm in model.pages:
        if any(p.translate and p.fit.get("placed") for p in pm.paragraphs):
            doc[pm.number].show_pdf_page(doc[pm.number].rect, layer, pm.number)
    calibri_pdf.fix_text_layer(doc, before)
    doc.save(out_path, garbage=3, deflate=True)
    doc.close()


def word_plan(p: Paragraph) -> Plan:
    """The same lines for the Word file (docx_export.py)."""
    placed = p.fit.get("placed") or [[p.bbox[0], p.bbox[3], ""]]
    size, font = p.fit.get("size") or p.size, _font(p.bold)
    pitch = placed[1][1] - placed[0][1] if len(placed) > 1 else 1.15 * size
    left = min(x for x, _, _ in placed)
    right = max(x + font.text_length(t, size) for x, _, t in placed)
    width = lambda t: font.text_length(t, size)  # noqa: E731
    lines = [([(t.split(" ")[0], width(t.split(" ")[0]))], width(t)) for _, _, t in placed]
    return Plan(size, lines, left, left, right, placed[0][1] - 0.75 * size, 0.75 * size, pitch, False, width(" "))


# ---------------------------------------------------------------- 8. check
def _pixels(page, zoom=2.0) -> np.ndarray:
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, pix.n)[:, :, :3].astype(int)


def _places(page) -> dict:
    """Every visible character with its place on a grid of half a point."""
    return {(round(c[2][0] * 2), round(c[2][1] * 2), c[1]): chr(c[0]) for t in page.get_texttrace() if t.get("type") != 3
            for c in t["chars"] if c[0] > 32}


def check(source, result, model: DocModel, sheets: list[Sheet]) -> dict:
    """source, result: open documents."""
    zoom, out = 2.0, {"changed pixels": 0, "arabic left": [], "overlaps": [], "on lines": [], "no output": [], "text lost": [], "pages": len(model.pages)}
    out["same page count"] = len(source) == len(result)
    for pm, sheet in zip(model.pages, sheets):
        a, b = _pixels(source[pm.number], zoom), _pixels(result[pm.number], zoom)
        if a.shape != b.shape:
            out["changed pixels"] += a.shape[0] * a.shape[1]
            continue
        diff = np.abs(a - b).max(2) > 8
        done = [p for p in pm.paragraphs if p.translate]
        for p in done:
            for x0, y0, x1, y1 in [ln["bbox"] for ln in p.lines] + ([p.fit["box"]] if p.fit.get("box") else []):
                m, tail = 1.5, 0.35 * p.size             # letters reach a little beyond their boxes, tails more
                diff[max(0, int((y0 - m) * zoom)):int((y1 + max(m, tail)) * zoom) + 1, max(0, int((x0 - m) * zoom)):int((x1 + m) * zoom) + 1] = False
        out["changed pixels"] += int(diff.sum())
        for span in result[pm.number].get_texttrace():
            text = "".join(chr(c[0]) for c in span["chars"] if c[0] > 0)
            if _LETTERS.search(text) or _INDIC.search(text):
                out["arabic left"].append([pm.number + 1, text[:40]])
        ours = [ln["bbox"] for p in done for ln in p.lines]
        before, after = (_places(d[pm.number]) for d in (source, result))
        gone = [c for at, c in before.items() if at not in after and not any(
            b[0] - .5 < at[0] / 2 + 1 < b[2] + .5 and b[1] - 1 < at[1] / 2 < b[3] + 1 for b in ours)]
        if gone:
            out["text lost"].append([pm.number + 1, "".join(gone)[:40]])
        placed = [(p, p.fit["box"]) for p in done if p.fit.get("box")]
        for i, (p, box) in enumerate(placed):
            for q, other in placed[i + 1:]:
                if _overlap(box, other):
                    out["overlaps"].append([p.id, q.id])
            if any(_overlap(box, (w[0], w[1] + 0.2 * (w[3] - w[1]), w[2], w[3] - 0.2 * (w[3] - w[1]))) for w in sheet.stay):
                out["overlaps"].append([p.id, "text that stays"])
            if any(_overlap(box, r, 0.15) for r in sheet.rules if min(r[2] - r[0], r[3] - r[1]) < 3):
                out["on lines"].append(p.id)
        out["no output"] += [p.id for p in pm.paragraphs if p.target is None]
    out["passed"] = out["same page count"] and not any(out[k] for k in ("changed pixels", "arabic left", "overlaps", "on lines", "no output", "text lost"))
    return out


def report(source, result, model: DocModel, found: dict, readings: list[dict], repaired: dict, path: Path) -> None:
    e = html.escape
    row = lambda name, ok, note="": f"<tr><td>{e(name)}</td><td class={'ok' if ok else 'bad'}>{'OK' if ok else 'CHECK'}</td><td>{e(note)}</td></tr>"  # noqa: E731
    names = lambda v: ", ".join(" / ".join(map(str, x)) if isinstance(x, list) else str(x) for x in v[:12])  # noqa: E731
    differ = [r for r in readings if r["same"] is False]
    rows = [row("Nothing changed outside the translated places", not found["changed pixels"], f"{found['changed pixels']} changed pixels"),
            row("No other text was erased", not found["text lost"], names(found["text lost"])),
            row("No Arabic left", not found["arabic left"], names(found["arabic left"])),
            row("English blocks do not overlap", not found["overlaps"], names(found["overlaps"])),
            row("No text on table lines", not found["on lines"], names(found["on lines"])),
            row("Every block has a translation", not found["no output"], names(found["no output"])),
            row("Letters and digits agree with a second PDF reader", bool(readings) and not differ,
                "; ".join(f"page {r['page']}: only there: {r['missing'][:30] or '-'}, only here: {r['extra'][:30] or '-'}" for r in differ)
                if readings else "pypdf is not installed: not checked")]

    def crop(doc, p):
        page, boxes = doc[p.page], [p.bbox] + ([p.fit["box"]] if p.fit.get("box") else [])
        r = (pymupdf.Rect(_union(boxes)) + (-25, -10, 25, 10)) & page.rect
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=r, alpha=False)
        return f'<img src="data:image/png;base64,{base64.b64encode(pix.tobytes("png")).decode()}">'

    shown = ""
    for p in model.paragraphs():
        if p.flags or p.fit.get("scale", 1) < 0.9:
            why = p.flags or [f"set at {100 * p.fit['scale']:.0f} % of the original size"]
            shown += (f"<tr><td>{e(p.id)}<br>page {p.page + 1}</td><td>{p.size:.1f} → {p.fit.get('size', p.size):.1f} pt</td>"
                      f"<td>{'<br>'.join(e(f) for f in why)}</td><td dir=rtl>{e(p.source)}</td><td>{e(p.target or '')}</td>"
                      f"<td>{crop(source, p)}<br>{crop(result, p)}</td></tr>")
    path.write_text(f"""<!DOCTYPE html><html><head><meta charset=utf-8><title>QA report</title><style>
body{{font:14px Calibri,Arial,sans-serif;margin:24px;color:#222}}table{{border-collapse:collapse;margin:12px 0}}td,th{{border:1px solid #ccc;
padding:6px 8px;vertical-align:top;text-align:left}}.ok{{color:#087a3d}}.bad{{color:#b00020;font-weight:bold}}img{{max-width:460px;border:1px solid #ddd;margin:2px}}
</style></head><body><h1>QA report: Arabic to English, in place</h1>
<table><tr><th>Check</th><th>Result</th><th>Details</th></tr>{''.join(rows)}</table>
<p>Repaired before reading: {repaired['marks']} text mark(s), {repaired['letter tables']} letter table(s) of fonts.</p>
<h2>Blocks to look at</h2><table><tr><th>Block</th><th>Size</th><th>Reason</th><th>Arabic</th><th>English</th><th>Original / result</th></tr>
{shown or '<tr><td colspan=6>None</td></tr>'}</table>
<h2>Good to know</h2><ul><li>In narrow cells the English is set smaller than the Arabic was.</li>
<li>A form that has each label in Arabic and English shows it twice in English.</li>
<li>Scanned pages need text recognition (OCR) first; this method does not apply to them.</li>
<li>The checks compare places, letters and figures. They do not judge the wording: a person must read the translation.</li></ul></body></html>""",
                    encoding="utf-8")


# ---------------------------------------------------------------- the whole job
def applies(doc, settings) -> bool:
    return ENABLED and settings.source_lang == "ar" and settings.target_lang == "en" and settings.provider != "none" \
        and not doc.needs_pass and doc.page_count > 0 and not any(is_scan(p) for p in doc) \
        and any(_LETTERS.search(p.get_text()) for p in doc)


def verify(job_dir: Path, stage: Path, model: DocModel) -> dict:
    """stage/out/translated.pdf against job_dir/input.pdf, and the report beside it. Also after an edit."""
    source = _upright(job_dir / "input.pdf")
    work = pymupdf.open("pdf", source.tobytes())
    marks = repair_marks(work)
    sheets = read(work)
    tables = repair_letters(work)
    readings = second_reading(work.tobytes(), [s.text for s in sheets])
    with pymupdf.open(stage / "out/translated.pdf") as result:
        found = check(source, result, model, sheets)
        report(source, result, model, found, readings, {"marks": marks, "letter tables": tables}, stage / "out" / REPORT)
    found["readers differ"] = [r["page"] for r in readings if r["same"] is False]
    return found


def warnings_of(model: DocModel, found: dict) -> list[dict]:
    out = []
    if not found["passed"]:
        names = [k for k in ("changed pixels", "text lost", "arabic left", "overlaps", "on lines", "no output") if found[k]]
        out.append({"type": "qa", "message": f"The check of the finished pages found something to look at ({', '.join(names)}). See the QA report."})
    if found["readers differ"]:
        out.append({"type": "qa", "pages": found["readers differ"], "message": f"Page(s) {', '.join(map(str, found['readers differ']))}: "
                    "two PDF readers do not find the same letters or figures. Compare these pages with the original."})
    flagged = sum(bool(p.flags) for p in model.paragraphs())
    if flagged:
        out.append({"type": "flagged", "count": flagged, "message": f"{flagged} segment(s) need a look. The reason is shown on each segment "
                    "and in the QA report."})
    return out


def _upright(path: Path):
    """A copy in memory: the uploaded file is only read."""
    doc = pymupdf.open("pdf", path.read_bytes())
    for page in doc:
        if page.rotation:
            page.remove_rotation()
    return doc


def run(job_dir: Path, settings, outputs: list[str], use_default_glossary: bool, title: str, progress) -> dict:
    """The whole job; the same answer as pipeline.run()."""
    from . import ordinals
    from .pipeline import render_outputs
    from .translate import DEFAULT_GLOSSARY
    from ..languages import ar
    t0 = time.time()
    work = _upright(job_dir / "input.pdf")
    if any(is_scan(p) for p in work):
        raise ValueError(SCAN)
    progress("analyze", 2, f"Reading {work.page_count} page(s) in place")
    repair_marks(work)
    sheets = read(work)
    empty = [n + 1 for n, p in enumerate(work) if an.classify_page(p) == "image_only" and p.get_images()]
    settings.glossary = {**(DEFAULT_GLOSSARY.get(("ar", "en"), {}) if use_default_glossary else {}), **ar.GLOSSARY, **ar.IN_PLACE_GLOSSARY,
                         **(settings.glossary or {})}
    progress("translate", 20, f"Translating with {settings.model}")
    counts = translate(sheets, settings, lambda d, n: progress("translate", 20 + 60 * d / max(n, 1), f"Translating: {d} of {n} segments"))
    for s in sheets:
        for u in s.units if s.doubtful else []:
            if re.search(r"\d", u.text):
                u.flags.append(ar_text.DOUBT)
    model = to_model(sheets)
    ordinals.apply(model, "en", "ar")
    lay_out(model, sheets)
    progress("clean", 80, "Removing the Arabic text, nothing else")
    repair_letters(work)
    erase(work, model)
    work.save(job_dir / "clean.pdf", garbage=3, deflate=True)
    files = render_outputs(job_dir, model, outputs, title, progress)
    progress("render", 98, "Comparing the finished pages with the original")
    found = verify(job_dir, job_dir, model)
    files["report"] = REPORT
    warnings: list[dict] = []
    if empty:
        warnings.append({"type": "no_text", "pages": empty, "message": f"Page(s) {', '.join(map(str, empty))} hold a picture without text. "
                         "They are copied unchanged. If there is Arabic in the picture, run OCR on it first."})
    skipped = sum(s.skipped for s in sheets)
    if skipped:
        warnings.append({"type": "layout_review", "message": f"{skipped} piece(s) of rotated text were left as they are."})
    if not BASE14.get(("calibri", False, False)):
        warnings.append({"type": "layout_review", "message": "Neither Calibri nor Carlito is installed: the English was set in Helvetica."})
    paras = list(model.paragraphs())
    return {"files": files, "warnings": warnings + warnings_of(model, found),
            "stats": {"pages": len(sheets), "scanned_pages": 0, "paragraphs": len(paras), **counts, "flagged": sum(bool(p.flags) for p in paras),
                      "shrunk": sum(p.fit.get("scale", 1) < 0.9 for p in paras), "overflow": sum(bool(p.fit.get("overflow")) for p in paras),
                      "seconds": round(time.time() - t0, 1)}}
