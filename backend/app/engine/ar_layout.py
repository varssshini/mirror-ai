"""Where translated blocks stand when the reading direction changes (Arabic <-> English only), and how Arabic is drawn.

swap_sides()  a paragraph starts at the other margin; indents and clause numbers change sides with it. Columns, table
              cells and blocks that stand side by side keep their place, only the text in them starts at the other side.
apply()       English -> Arabic: house sizes (house_style.py: Calibri, 12 / 11 pt, small documents 9 / 8 pt).
draw()        the Arabic text of the whole document, joined letters, right to left. Never made smaller, never cut off:
              a block that needs more room moves the text below it down; what does not fit the page is reported.
Figures and Latin words inside Arabic are held together by invisible direction marks, only in the drawn file."""
from __future__ import annotations

import html
import re
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import pymupdf

from . import house_style
from .model import retyped
from .typeset import BASE14, FONT_DIRS, Plan, _font, paragraph_text
from ..languages.ar import HAS_ARABIC

FORM = "scan-form"                                       # see ar_scan.py

FAMILY = "arabic"
LRM = "\u200e"
_TAGS = re.compile(r"</?(?:b|i|sup|sub)>")
_MARKER = re.compile(r"\(?(?:[\d\u0660-\u0669]{1,3}(?:[./-][\d\u0660-\u0669]{1,3})*|[A-Za-z\u0621-\u064a]|[ivxIVX]{1,5})[.)\-]{0,2}|[•▪●○·–-]")
_OTHER = {"left": "right", "right": "left"}


# ---------------------------------------------------------------- sides
def _rows_meet(a, b) -> bool:
    return min(a[3], b[3]) - max(a[1], b[1]) > 0.3 * min(a[3] - a[1], b[3] - b[1])


def _centred(p, pm) -> bool:
    """The value of a form row: other print on both sides of it, or in the middle of its column."""
    row = [q for q in pm.paragraphs if q is not p and _rows_meet(q.bbox, p.bbox)]
    gap_l = p.bbox[0] - max([q.bbox[2] for q in row if q.bbox[2] <= p.bbox[0] + 1] + [p.cell[0]])
    gap_r = min([q.bbox[0] for q in row if q.bbox[0] >= p.bbox[2] - 1] + [p.cell[2]]) - p.bbox[2]
    return gap_l > 12 and gap_r > 12


def swap_sides(model) -> None:
    """Called after cleaning: the cleaner needs the blocks where the source text is."""
    from_arabic = model.source_lang == "ar"
    for pm in model.pages:
        w = pm.width
        flip = (lambda b: (w - b[2], b[1], w - b[0], b[3])) if from_arabic else (lambda b: tuple(b))
        box = {id(p): flip(p.bbox) for p in pm.paragraphs}               # every source reads from left to right here
        free = [p for p in pm.paragraphs if not p.cell and p.lines]
        left = min([box[id(p)][0] for p in free] + [0.15 * w])
        right = min(w - 10, max([box[id(p)][2] for p in free] + [w - left]))
        markers = {}                                                     # id(text) -> its clause number, both ways
        for m in free:
            if not _MARKER.fullmatch(_TAGS.sub("", m.source).strip()):
                continue
            beside = [q for q in free if q is not m and _rows_meet(box[id(m)], box[id(q)]) and box[id(q)][0] >= box[id(m)][2] - 1]
            if beside:
                q = min(beside, key=lambda q: box[id(q)][0])
                if box[id(q)][0] - box[id(m)][2] < 72 and id(q) not in markers:
                    markers[id(m)], markers[id(q)] = q, m
        for p in pm.paragraphs:
            if not p.lines or pm.kind == "scanned" and not retyped(p, pm.kind, model.retype_all):
                continue                                                 # what stays on the scan stays where it is
            if from_arabic and not HAS_ARABIC.search(p.source) and re.search("[A-Za-z]", p.source):
                b = box[id(p)]
                if p.cell or b[0] - left > 12 or b[2] > right - 0.15 * w or \
                        any(q is not p and _rows_meet(box[id(q)], b) for q in free):
                    continue                                             # English in an Arabic document stays
                p.align, p.indent = "right", 0.0                                  # a line of its own at the Arabic margin goes with the text
            x0, y0, x1, y1 = box[id(p)]
            align = _OTHER.get(p.align, p.align) if from_arabic else p.align
            if p.cell:
                c = flip(p.cell)
                pad = max(1.5, min(x0 - c[0], c[2] - x1, 6))
                if p.font == FORM:                                       # label | value | label: every column keeps its side
                    align = "center" if p.align == "center" or _centred(p, pm) else _OTHER.get(p.align, p.align)
                    align = {"justify": "left"}.get(align, align)
                    p.align = {"left": "right", "right": "left"}.get(align, align)
                    c = p.cell
                    lo, hi = c[0] + 1.5, c[2] - 1.5
                    if align == "center":
                        half = min((p.bbox[0] + p.bbox[2]) / 2 - lo, hi - (p.bbox[0] + p.bbox[2]) / 2)
                        lo, hi = (p.bbox[0] + p.bbox[2]) / 2 - half, (p.bbox[0] + p.bbox[2]) / 2 + half
                    else:
                        lo, hi = (lo, p.bbox[2]) if p.align == "right" else (p.bbox[0], hi)
                    p.bbox = (round(min(lo, p.bbox[0]), 2), y0, round(max(hi, p.bbox[2]), 2), y1)
                    p.avail = (p.bbox[0], p.avail[1], p.bbox[2], p.avail[3])
                    continue
                new = (c[0] + pad, y0, c[2] - pad, y1)
                near = [box[id(q)] for q in pm.paragraphs if q is not p and q.cell == p.cell and _rows_meet(box[id(q)], (x0, y0, x1, y1))]
                new = (max([new[0]] + [b[2] + 4 for b in near if b[2] <= x0 + 1]), y0,
                       min([new[2]] + [b[0] - 4 for b in near if b[0] >= x1 - 1]), y1)
            else:
                partner = markers.get(id(p))
                near = [box[id(q)] for q in free if q is not p and _rows_meet(box[id(q)], (x0, y0, x1, y1))]
                alone = not [q for q in free if q is not p and q is not partner and _rows_meet(box[id(q)], (x0, y0, x1, y1))]
                lo = max([left] + [b[2] + 6 for b in near if b[2] <= x0 + 1])
                hi = min([right] + [b[0] - 6 for b in near if b[0] >= x1 - 1])
                if align == "center":
                    half = max(min((x0 + x1) / 2 - lo, hi - (x0 + x1) / 2), (x1 - x0) / 2)
                    c = (x0 + x1) / 2
                    new = (c - half, y0, c + half, y1)
                else:
                    is_marker = partner is not None and x0 < box[id(partner)][0]
                    if align == "right":
                        new = (min(lo, x0), y0, x1, y1)
                    elif is_marker or (len(p.lines) > 1 and x1 > x0 + 0.5 * (hi - x0)):
                        new = (x0, y0, max(x1, hi) if len(p.lines) > 1 and hi - x1 < 0.1 * w else x1, y1)
                    else:
                        new = (x0, y0, max(x1, hi), y1)
                    if alone:                                            # the whole line changes sides, indent included
                        new = (left + right - new[2], y0, left + right - new[0], y1)
            new = flip(new)
            if from_arabic:
                p.align = {"left": "left", "right": "right"}.get(align, align)
            else:
                p.align = _OTHER.get(align, align)
            p.bbox = tuple(round(v, 2) for v in new)
            p.avail = (p.bbox[0], p.avail[1], p.bbox[2], p.avail[3])


def settle(model) -> None:
    """From an Arabic scan: a translation with more lines than the source is centred in its table cell, so that it does not
    run over the line below. The size of the type is not touched."""
    for pm in model.pages:
        for p in pm.paragraphs:                                      # "2. notify" in a table is an item of a list, not a heading
            if p.cell and not p.bold and p.size == house_style.SMALL_HEADER_PT and re.match(r"\s*\d{1,2}\.\s", p.source):
                p.pitch, p.size = p.pitch * house_style.SMALL_LINE_PT / p.size, house_style.SMALL_LINE_PT
        free = sorted((p for p in pm.paragraphs if not p.cell and p.lines and retyped(p, pm.kind, model.retype_all)), key=lambda p: p.bbox[1])
        for a in free:                                               # closer lines before a clause runs into the next one
            tops = [min(q.bbox[1], q.lines[0].get("bar", q.bbox[1])) for q in pm.paragraphs if q is not a and q.lines and q.bbox[1] > a.bbox[3] - 2
                    and min(q.bbox[2], a.bbox[2]) - max(q.bbox[0], a.bbox[0]) > 3]
            for _ in range(8):
                if not tops or not a.pitch or house_style._extent(house_style.plan(a, paragraph_text(a), pm))[3] <= min(tops) - 2 \
                        or a.pitch <= 1.12 * a.size:
                    break
                a.pitch = max(1.1 * a.size, 0.95 * a.pitch)
        cells: dict = {}
        for p in pm.paragraphs:
            if p.cell and p.lines and retyped(p, pm.kind, model.retype_all):
                cells.setdefault(tuple(round(v / 3) for v in p.cell), []).append(p)
        for ps in cells.values():
            ps.sort(key=lambda p: p.bbox[1])
            top, low = ps[0].cell[1] + 1, ps[0].cell[3] - 1
            mine = {id(p) for p in ps}
            for q in pm.paragraphs:                                  # print that stays: the English line under an Arabic label
                if id(q) in mine or not q.lines or min(q.bbox[2], ps[0].cell[2]) - max(q.bbox[0], ps[0].cell[0]) < 3 \
                        or not ps[0].cell[1] < (q.bbox[1] + q.bbox[3]) / 2 < ps[0].cell[3] or retyped(q, pm.kind, model.retype_all):
                    continue
                if q.bbox[1] >= ps[-1].bbox[1]:
                    low = min(low, q.bbox[1] - 0.5)
                else:
                    top = max(top, q.bbox[3] + 0.5)
            ink = [house_style._extent(house_style.plan(p, paragraph_text(p), pm)) for p in ps]
            shorter = (ps[0].bbox[3] - ps[0].bbox[1]) - (ink[0][3] - ink[0][1]) if len(ps) == 1 and len(ps[0].lines) > 1 else 0
            if shorter < 4 and ink[0][1] >= top - 0.5 and ink[-1][3] <= low + 0.5 and all(a[3] <= b[1] + 1 for a, b in zip(ink, ink[1:])):
                continue
            total = sum(i[3] - i[1] for i in ink) + 1.5 * (len(ink) - 1)
            y = max(top, (top + low - total) / 2)
            for p, i in zip(ps, ink):
                dy = round(y - i[1], 2)
                p.bbox = (p.bbox[0], p.bbox[1] + dy, p.bbox[2], p.bbox[3] + dy)
                p.avail = (p.avail[0], min(p.avail[1], p.bbox[1]), p.avail[2], max(p.avail[3], p.bbox[3]))
                p.lines = [{**ln, "baseline": ln["baseline"] + dy} for ln in p.lines]
                y += i[3] - i[1] + 1.5


_CLAUSE = re.compile(r"\s*(?:<b>)?\(?(?:\d{1,3}(?:\.\d{1,3})*|[A-Za-z\u0621-\u064a]|[ivx]{1,5})[.)\-]{0,2}(?:</b>)?\s+\S")


_AMOUNT = re.compile(r"\s*[\d.,]+\s*(?:ريال|درهم|دينار|جنيه|دولار|﷼)")


def _join_wrapped(model) -> None:
    """From Arabic: a text wrapped twice (long line, short rest, long line ...) is one paragraph while its sentence runs on."""
    from .ar_text import _LIST
    for pm in model.pages:
        free = [p for p in pm.paragraphs if not p.cell and p.lines]
        if not free:
            continue
        column = max(p.bbox[2] for p in free) - min(p.bbox[0] for p in free)
        wide = lambda p: p.lines[0]["bbox"][2] - p.lines[0]["bbox"][0] > 0.8 * column  # noqa: E731
        out: list = []
        for b in pm.paragraphs:
            a = out[-1] if out else None
            end = _TAGS.sub("", a.source).rstrip()[-1:] if a else ""
            if (a and a.translate and b.translate and a.lines and b.lines and not a.cell and not b.cell
                    and (len(a.lines) > 1 or pm.kind == "scanned" and len(b.lines) > 1 and re.match(r"\d{1,2}(?:-\d{1,2})+ ", a.source))
                    and wide(a) and wide(b) and a.bold == b.bold and abs(a.size - b.size) < 0.1 * b.size
                    and abs(a.bbox[2] - b.bbox[2]) < 4 and HAS_ARABIC.search(a.source) and HAS_ARABIC.search(b.source)
                    and not _LIST.match(b.source) and (end not in ".:;؛!?؟" or end == ":" and _AMOUNT.match(b.source))
                    and 0 < b.lines[0]["baseline"] - a.lines[-1]["baseline"]
                    < 1.25 * abs((a if len(a.lines) > 1 else b).lines[-1]["baseline"] - (a if len(a.lines) > 1 else b).lines[-2]["baseline"])):
                a.bbox = (min(a.bbox[0], b.bbox[0]), a.bbox[1], max(a.bbox[2], b.bbox[2]), b.bbox[3])
                a.avail = (min(a.avail[0], b.avail[0]), a.avail[1], max(a.avail[2], b.avail[2]), max(a.avail[3], b.avail[3]))
                a.source, a.lines, a.flags = a.source.rstrip() + " " + b.source.lstrip(), a.lines + b.lines, a.flags + b.flags
            else:
                out.append(b)
        pm.paragraphs = out


def join_clauses(model) -> None:
    """Before translation: "1.1 text" whose next lines stand under the text and not under the number is one clause."""
    if model.source_lang == "ar":
        _join_wrapped(model)
    for pm in model.pages:
        w = pm.width
        flip = (lambda b: (w - b[2], b[1], w - b[0], b[3])) if model.source_lang == "ar" else (lambda b: tuple(b))
        out: list = []
        for b in sorted(pm.paragraphs, key=lambda p: (p.bbox[1], flip(p.bbox)[0])):
            y = flip(b.bbox)
            a = next((q for q in reversed(out) if q.cell == b.cell and q.translate and b.translate and q.bold == b.bold
                      and _CLAUSE.match(q.source) and not _CLAUSE.match(b.source) and not re.search(r"[.:;؛!?؟]\s*$", _TAGS.sub("", q.source))
                      and abs(q.size - b.size) < 0.1 * b.size and -0.4 * b.size < b.bbox[1] - q.bbox[3] < 0.8 * b.size
                      and 8 < y[0] - flip(q.bbox)[0] < 72 and flip(q.bbox)[2] > y[0] + 0.6 * (y[2] - y[0])), None)
            if a is None:
                out.append(b)
                continue
            x = flip(a.bbox)
            a.indent = round(x[0] - y[0], 2)
            a.bbox = flip((x[0], min(x[1], y[1]), max(x[2], y[2]), max(x[3], y[3])))
            a.avail = (min(a.avail[0], b.avail[0]), a.avail[1], max(a.avail[2], b.avail[2]), max(a.avail[3], b.avail[3]))
            a.source, a.lines, a.flags = a.source.rstrip() + " " + b.source.lstrip(), a.lines + b.lines, a.flags + b.flags
            tops = [ln["baseline"] for ln in a.lines]
            a.pitch = round((tops[-1] - tops[0]) / (len(tops) - 1), 2)
        kept = {id(p) for p in out}
        pm.paragraphs = [p for p in pm.paragraphs if id(p) in kept]


# ---------------------------------------------------------------- Arabic: sizes
def apply(model) -> None:
    whole = house_style.body_size([p for pm in model.pages for p in pm.paragraphs])
    header, line = (house_style.SMALL_HEADER_PT, house_style.SMALL_LINE_PT) if 0 < whole < house_style.SMALL_BODY \
        else (house_style.HEADER_PT, house_style.LINE_PT)
    for pm in model.pages:
        body = house_style.body_size(pm.paragraphs)
        sizes = [header if house_style.is_header(p, body, pm.height) else line for p in pm.paragraphs]
        for p, size in zip(pm.paragraphs, sizes):
            ratio = min(1.4, max(1.2, p.pitch / p.size)) if p.pitch and p.size else 1.25
            p.family, p.size, p.pitch = FAMILY, size, size * ratio


# ---------------------------------------------------------------- Arabic: text
_SEGMENT = re.compile(r"[^\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufefc،؛؟]+")


def hold(text: str) -> str:
    """Direction marks around every Latin word and figure ($12,500.00, 10%, 7.2(b)), so that no part changes sides."""
    def one(m):
        s = m.group()
        core = re.search(r"[A-Za-z0-9À-ɏ]", s)
        if not core:
            return s
        a = core.start()
        while a and s[a - 1] in "$€£+#-@" and (a < 2 or s[a - 1] != "-" or not s[a - 2].isspace() or s[a].isdigit()):
            a -= 1
        b = max(i for i, c in enumerate(s) if re.match(r"[A-Za-z0-9À-ɏ²³°%®™]", c)) + 1
        while b < len(s) and s[b] == ")" and s[a:b].count("(") > s[a:b].count(")"):
            b += 1
        if a and s[a - 1] == "(" and s[b:b + 1] == ")" and re.fullmatch(r"[A-Za-z]{1,4}", s[a:b]) and not re.search(r"[\u0600-\u06ff]", s):
            a, b = a - 1, b + 1                          # (b)
        return s[:a] + LRM + s[a:b] + LRM + s[b:]
    return "".join(part if part.startswith("<") and _TAGS.fullmatch(part) else _SEGMENT.sub(one, part)
                   for part in re.split(r"(</?(?:b|i|sup|sub)>)", text))


def _markup(text: str) -> str:
    def latin(part: str) -> str:                         # Latin words keep their italics, see _fonts()
        return _LATIN.sub(lambda m: f'<span class="latin">{m.group(0)}</span>', html.escape(part)).replace("\n", "<br/>")
    return "".join(part if _TAGS.fullmatch(part) else latin(part)
                   for part in re.split(r"(</?(?:b|i|sup|sub)>)", hold(text)))


@lru_cache(maxsize=1)
def _fonts():
    """(css, archive, regular font): Calibri with all its tables, which joined letters need; else Arial.
    Calibri has no italic Arabic letters: family "House" is upright there, so that Arabic never changes to another
    font (V59). "HouseLatin" has the real italics."""
    files = {k[1:]: v for k, v in BASE14.items() if k[0] == "calibri"}
    if len(files) < 4 or not _font(files[(False, False)]).has_glyph(0x0639):
        arial = {(False, False): "arial.ttf", (True, False): "arialbd.ttf", (False, True): "ariali.ttf", (True, True): "arialbi.ttf"}
        files = {k: next((f"{d}/{n}" for d in FONT_DIRS if Path(d, n).exists()), "") for k, n in arial.items()}
        if not all(files.values()):
            return "", None, _font("helv")
    archive, css = pymupdf.Archive(), ""
    for (bold, italic), path in files.items():
        archive.add(Path(path).read_bytes(), Path(path).name)
        arabic = path if _font(path).has_glyph(0x0639) else files[(bold, False)]
        for family, file in (("House", arabic), ("HouseLatin", path)):
            css += (f"@font-face{{font-family:{family};src:url({Path(file).name});font-weight:{'bold' if bold else 'normal'};"
                    f"font-style:{'italic' if italic else 'normal'}}}")
    return css, archive, _font(files[(False, False)])


def _story(p, text: str) -> pymupdf.Story:
    css, archive, _ = _fonts()
    rtl = bool(HAS_ARABIC.search(text))
    align = _OTHER.get(p.align, p.align) if rtl else p.align       # in a right-to-left paragraph MuPDF counts from the right
    side = "right" if rtl else "left"
    house = "House" if rtl else "HouseLatin"
    css += (f"body{{font-family:{house if archive else 'sans-serif'};font-size:{p.size}pt;line-height:{p.pitch / p.size:.3f};margin:0;"
            f"color:#{p.color:06x};font-weight:{'bold' if p.bold else 'normal'};font-style:{'italic' if p.italic else 'normal'}}}"
            f"p{{margin:0;text-align:{align};text-indent:{p.indent:.1f}pt;padding-{side}:{max(0.0, -p.indent):.1f}pt}}"
            + (".latin{font-family:HouseLatin}" if archive else "") +
            "sup{font-size:62%;vertical-align:super}sub{font-size:62%;vertical-align:sub}")
    body = _markup(text) if rtl else "".join(x if _TAGS.fullmatch(x) else html.escape(x) for x in re.split(r"(</?(?:b|i|sup|sub)>)", text))
    return pymupdf.Story(f'<p dir="{"rtl" if rtl else "ltr"}">{body}</p>', user_css=css, archive=archive)


# ---------------------------------------------------------------- Arabic: places
def places(model, pm) -> list[tuple]:
    """[(paragraph, text, rectangle, fits)] top to bottom. A block that grew moves the text below it down."""
    font = _fonts()[2]
    out: list[tuple] = []
    taken: list[tuple] = []                              # (top in the source, rectangle)
    for p in sorted(pm.paragraphs, key=lambda q: (q.bbox[1], -q.bbox[2])):
        if not retyped(p, pm.kind, model.retype_all):
            continue
        text = paragraph_text(p)
        if not text.strip():
            continue
        x0, y0, x1, y1 = p.bbox
        x0, x1 = max(0.0, x0), min(pm.width, max(x1, x0 + p.size))
        first = p.lines[0]["baseline"] if p.lines else y0 + p.size
        above = (p.pitch - (font.ascender - font.descender) * p.size) / 2 + font.ascender * p.size
        top = max(0.0, first - above)
        if not p.cell:                                   # one word wider than its box: more room, never cut
            widest = max(font.text_length(t, fontsize=p.size) for t in _TAGS.sub("", text).split()) + abs(p.indent) + 2
            x0 = max(0.0, min(x0, x1 - widest))
        _, filled = _story(p, text).place(pymupdf.Rect(0, 0, x1 - x0, 20000))
        height = filled[3]
        if not p.cell:
            for y, r in taken:
                if y < y0 - 2 and min(x1, r[2]) - max(x0, r[0]) > 3 and r[3] > top + 0.15 * p.size:
                    top = r[3]
        fits = top + height <= pm.height and not (p.cell and top + height > p.cell[3] + 0.35 * p.size)
        if top + height > pm.height:
            top = max(0.0, pm.height - height)
        fits = fits and not any(min(x1, r[2]) - max(x0, r[0]) > 3 and min(top + height, r[3]) - max(top, r[1]) > 0.35 * p.size
                                for _, r in taken)
        rect = (x0, top, x1, min(pm.height, top + height))
        taken.append((y0, rect))
        out.append((p, text, rect, fits))
    return out


def draw(doc, model) -> None:
    """Draw all Arabic text over the cleaned pages in one go, so that every font is stored once."""
    import io
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    for pm in model.pages:
        device = writer.begin_page(pymupdf.Rect(0, 0, pm.width, pm.height))
        done = set()
        for p, text, rect, fits in places(model, pm):
            story = _story(p, text)
            more, _ = story.place(pymupdf.Rect(rect[0], rect[1], rect[2], rect[3] + 2))
            story.draw(device)
            n = max(1, round((rect[3] - rect[1]) / p.pitch))
            p.fit = {"size": p.size, "scale": 1.0, "lines": n, "overflow": bool(more) or not fits,
                     "box": [round(v, 2) for v in rect]}
            done.add(id(p))
        for p in pm.paragraphs:
            if id(p) not in done:
                p.fit = {"size": p.size, "scale": 1.0, "lines": len(p.lines), "overflow": False, "kept": True}
        writer.end_page()
    writer.close()
    layer = pymupdf.open("pdf", buffer.getvalue())
    layer.subset_fonts()
    for pm in model.pages:
        doc[pm.number].show_pdf_page(doc[pm.number].rect, layer, pm.number)


# ---------------------------------------------------------------- Word
def word_items(model, pm, item) -> list:
    """The same places as in the PDF, as items of docx_export.py."""
    font = _fonts()[2]
    out = []
    for p, text, rect, _ in places(model, pm):
        n = max(1, round((rect[3] - rect[1]) / p.pitch))
        b0 = (p.pitch - (font.ascender - font.descender) * p.size) / 2 + font.ascender * p.size
        q = replace(p, bbox=rect)
        out.append(item(q, text, Plan(p.size, [([], 0.0)] * n, rect[0], rect[0], rect[2], rect[1], b0, p.pitch, False, 0.0)))
    return out


_LATIN = re.compile(LRM + "([^" + LRM + "]*)" + LRM)


def word_paragraph(it, before: float, cont_left: float, cont_right: float) -> str:
    """One right-to-left Word paragraph. In such a paragraph Word counts "left" from the right-hand side."""
    from .docx_export import W_NS, _run_xml, _runs, _tw
    p = it.p
    rtl = bool(HAS_ARABIC.search(it.text))
    slack = 1.0
    right_gap, left_gap = max(0.0, cont_right - it.right - slack), max(0.0, it.left - slack - cont_left)
    start, end = (right_gap, left_gap) if rtl else (left_gap, right_gap)
    ind = f'w:left="{_tw(start + max(0.0, -p.indent))}" w:right="{_tw(end)}"'
    if p.indent > 0.5:
        ind += f' w:firstLine="{_tw(p.indent)}"'
    elif p.indent < -0.5:
        ind += f' w:hanging="{_tw(-p.indent)}"'
    jc = {"center": "center", "justify": "both"}.get(p.align)
    if jc is None:
        jc = "left" if (p.align == "right") == rtl else "right"
    ppr = (f'<w:pPr><w:widowControl w:val="0"/>{"<w:bidi/>" if rtl else ""}'
           f'<w:spacing w:before="{_tw(max(0.0, before))}" w:after="0" w:line="{_tw(it.pitch)}" w:lineRule="exact"/>'
           f'<w:ind {ind}/><w:jc w:val="{jc}"/></w:pPr>')
    runs = ""
    for text, bold, italic, script in _runs(hold(it.text) if rtl else it.text, p.bold, p.italic):
        pos = 0
        parts = []
        for m in _LATIN.finditer(text):
            parts += [(text[pos:m.start()], True), (m.group(1), False)]
            pos = m.end()
        parts.append((text[pos:], True))
        for part, arabic in parts:
            if part:
                upright = arabic and rtl                 # Calibri has no italic Arabic letters (V59)
                run = _run_xml(part, "Calibri", it.fs, bold, italic and not upright, p.color, script)
                runs += run.replace("</w:rPr>", "<w:rtl/></w:rPr>") if arabic and rtl else run
    return f'<w:p {W_NS}>{ppr}{runs}</w:p>'
