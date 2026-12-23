"""V43: one house style for all translated text, in every language (user rule, 2026-12-23).

Calibri (bold / italic as in the source), headers 12 pt, all other translated text 11 pt. Exception (user, same day):
a document whose own text is small (body below 9 pt, e.g. an 8 pt lease) keeps that scale, headers 9 pt and text 8 pt,
because 11 pt does not fit its pages. The size is fixed: a block
that does not fit grows wider, then taller; the text below it moves down into the page's spare space. A block that
still collides or leaves the page is flagged. The type is never made smaller.

A block is a header when its SOURCE style says so:
  * it is bold, short (at most 12 words) and does not end with a full stop;
  * its source font size is at least 15 % above the median size of the page's body text;
  * it is a short numbered heading (8.0, Article 4, ANNEXE A), a short title in capitals, or a table-of-contents entry.

A block in the house style is recognised by its family, "calibri", so it stays that way in the saved model, the editor,
the PDF and the Word file."""
from __future__ import annotations

import re
from dataclasses import replace

from .model import DocModel, Paragraph, retyped
from .tr_layout import STEP, _free_below, _free_left, _free_right
from .typeset import BASE14, Plan, _font, _wrap, parse_words

FAMILY = "calibri"
HEADER_PT, LINE_PT, SHORT_WORDS = 12.0, 11.0, 12
SMALL_BODY, SMALL_HEADER_PT, SMALL_LINE_PT = 9.0, 9.0, 8.0       # documents printed small keep their scale

_TAGS = re.compile(r"</?(?:b|i|sup|sub)>")
_ALL_BOLD = re.compile(r"\s*<b>(?:(?!</b>).)*</b>\s*", re.S)
_NUMBERED = re.compile(r"^(?:(?:\d{1,2}(?:\.\d{1,2})+\.?|\d{1,2}\.|[IVXLC]+\.)\s+[^\W\d_a-zß-ÿ]|\d{1,2}\.0\.?$)")
_NAMED = re.compile(r"^[^\W\d_a-zß-ÿ][^\W\d_]{2,}\s+(?:\d{1,3}(?:\.\d{1,2})*|[IVXLC]+|[A-Z])(?:\s*[-–—:.].*)?$")
_TOC = re.compile(r"(?:\.{3,}|…{2,}|(?:\.\s){3,}|\t)\s*(?:\d{1,3}|[ivxl]+)$")


def available() -> bool:
    return (FAMILY, False, False) in BASE14          # typeset.py registers Calibri when the font files are present


def body_size(paragraphs: list[Paragraph]) -> float:
    """Median font size of the page's text, each block weighted by its length."""
    sizes = sorted((p.size, len(_TAGS.sub("", p.source))) for p in paragraphs if p.size and p.source.strip())
    half, seen = sum(n for _, n in sizes) / 2, 0
    for size, n in sizes:
        seen += n
        if seen >= half:
            return size
    return 0.0


def is_header(p: Paragraph, body: float, page_height: float = 0.0) -> bool:
    text = _TAGS.sub("", p.source).strip()
    if not text:
        return False
    if body and p.size >= 1.15 * body:
        return True
    if _TOC.search(text):
        return True
    if len(text.split()) > SHORT_WORDS:
        return False
    if (p.bold or _ALL_BOLD.fullmatch(p.source)) and not text.endswith("."):
        return True
    if text.endswith((".", ";", ",")) and not re.fullmatch(r"\d{1,2}\.0\.", text):
        return False
    if _NUMBERED.match(text):
        return True
    footer = page_height and p.bbox[3] > 0.93 * page_height          # "Page 3" is not a heading
    if not footer and _NAMED.match(text) and not re.search(r"\b(?:19|20)\d\d\b", text):
        return True
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 4 and all(c.isupper() for c in letters)


def _moved(p: Paragraph) -> Paragraph:
    """The block where the house layout puts it. The move is kept beside the first line ("dy"), so the original
    line boxes, which the cleaner erases, stay where they are."""
    dy = p.lines[0].get("dy", 0.0) if p.lines else 0.0
    if not dy:
        return p
    x0, y0, x1, y1 = p.bbox
    a0, a1, a2, a3 = p.avail
    lines = [{**ln, "baseline": ln["baseline"] + dy} for ln in p.lines]
    return replace(p, bbox=(x0, y0 + dy, x1, y1 + dy), avail=(a0, a1 + dy, a2, max(a3, y1 + dy)), lines=lines)


def _extent(pl: Plan):
    """(left, top, right, bottom) of the ink of a plan."""
    right = max((pl.x_first if k == 0 else pl.x_rest) + w for k, (_, w) in enumerate(pl.lines))
    base = pl.top + pl.b0
    return min(pl.x_first, pl.x_rest), base - 0.7 * pl.fs, right, base + max(0, len(pl.lines) - 1) * pl.pitch + 0.22 * pl.fs


def _meet(a, b) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > 3 and min(a[3], b[3]) - max(a[1], b[1]) > 1.5


def reflow(pm, retype_all: bool = False) -> None:
    """Top to bottom: a block that the one above has grown into moves down by just that much. Table cells, the scan's
    own (not retyped) text and blocks placed by hand in the editor stay where they are."""
    from .typeset import paragraph_text
    moving = [p for p in pm.paragraphs if p.lines and retyped(p, pm.kind, retype_all) and not p.rich]
    ids = {id(p) for p in moving}
    by_hand = [p for p in pm.paragraphs if p.rich and not p.rich.get("deleted")]
    fixed = [tuple(p.bbox) for p in pm.paragraphs if id(p) not in ids and p.lines and not p.rich]
    for p in moving:
        p.lines[0].pop("dy", None)
        p.lines[0].pop("crowded", None)
    placed: list[tuple[float, tuple]] = []               # (original top, ink) of the blocks already set
    for p in sorted(moving + by_hand, key=lambda q: (q.bbox[1], q.bbox[0])):
        if p.rich:                                      # its box is where the user put it; text below makes room
            placed.append((p.bbox[1], tuple(p.rich["box"])))
            continue
        ink = _extent(plan(p, paragraph_text(p), pm))
        if not p.cell:
            need = 0.0
            for top, other in placed:
                if top < p.bbox[1] - 2 and min(ink[2], other[2]) - max(ink[0], other[0]) > 3:
                    need = max(need, other[3] - ink[1])
            room = pm.height - 2 - ink[3]
            dy = min(need, max(0.0, room))
            if dy > 0.5:
                p.lines[0]["dy"] = round(dy, 2)
                ink = _extent(plan(p, paragraph_text(p), pm))
        if any(_meet(ink, other) for _, other in placed) or ink[3] > pm.height or \
                any(_meet(ink, box) and not _meet(tuple(p.bbox), box) for box in fixed):
            p.lines[0]["crowded"] = True
        placed.append((p.bbox[1], ink))


def _hang(p: Paragraph, pm) -> None:
    """A one-line clause that may now wrap: a full-width line read as "centred" is set left, and its second line
    starts where the text below it starts."""
    if len(p.lines) != 1 or p.cell:
        return
    x0, _, x1, bottom = p.bbox
    if p.align == "center" and x1 - x0 > 0.55 * pm.width:
        p.align = "left"
    if p.align in ("left", "justify") and not p.indent:
        below = [q.bbox for q in pm.paragraphs if q is not p and -1 <= q.bbox[1] - bottom <= p.size and x0 + 3 < q.bbox[0] < x0 + 90]
        if below:
            p.indent = -(min(below, key=lambda b: b[1])[0] - x0)


def apply(model: DocModel) -> None:
    """Give every block the house font and size (called once, after translation and cleaning, before typesetting)."""
    whole = body_size([p for pm in model.pages for p in pm.paragraphs])        # one scale for the whole document
    header_pt, line_pt = (SMALL_HEADER_PT, SMALL_LINE_PT) if 0 < whole < SMALL_BODY else (HEADER_PT, LINE_PT)
    for pm in model.pages:
        body = body_size(pm.paragraphs)
        sizes = [header_pt if is_header(p, body, pm.height) else line_pt for p in pm.paragraphs]
        for p, size in zip(pm.paragraphs, sizes):
            ratio = min(1.4, max(1.15, p.pitch / p.size)) if p.pitch and p.size else 1.2
            p.family, p.size, p.pitch = FAMILY, size, size * ratio
            if size == line_pt:
                _hang(p, pm)
    for pm in model.pages:
        reflow(pm, model.retype_all)
        for ratio in (1.08, 1.0):                     # a full page: close up the line spacing, never the type
            if not any(p.lines and p.lines[0].get("crowded") for p in pm.paragraphs):
                break
            for p in pm.paragraphs:
                p.pitch = min(p.pitch, p.size * ratio)
            reflow(pm, model.retype_all)


def reflow_model(model: DocModel) -> None:
    """Before every export, so that text below an edited block moves again."""
    for pm in model.pages:
        if any(p.family == FAMILY for p in pm.paragraphs):
            reflow(pm, model.retype_all)


def plan(p: Paragraph, text: str, pm) -> Plan:
    """Lay the block out at exactly p.size: where it is, else wider, else into the free space below."""
    view = replace(pm, paragraphs=[_moved(q) for q in pm.paragraphs])
    here = next((v for q, v in zip(pm.paragraphs, view.paragraphs) if q is p), None) or _moved(p)
    got = _fit(here, text, view)
    if p.lines and p.lines[0].get("crowded"):
        got.overflow = True
    return got


def _fit(p: Paragraph, text: str, pm) -> Plan:
    fs = p.size
    x0, top, x1, bottom = p.bbox
    first = p.lines[0]["baseline"] if p.lines else bottom - 0.25 * fs
    b0 = max(first - top, 0.75 * fs)
    pitch0 = p.pitch or 1.2 * fs
    space = _font(BASE14[(p.family, p.bold, p.italic)]).text_length(" ", fontsize=fs)
    words = parse_words(text, p.family, p.bold, p.italic)
    ind_f, ind_r = max(0.0, p.indent), max(0.0, -p.indent)
    left_cap = _free_left(p, pm, x0, top, bottom)
    right_cap = _free_right(p, pm, x1, top, bottom)
    ext = _free_below(p, pm, left_cap, right_cap, top, bottom)

    def edges(width):
        if p.align == "center":
            c = (x0 + x1) / 2
            return c - width / 2, c - width / 2, c + width / 2
        if p.align == "right":
            return x1 - width + ind_f, x1 - width + ind_r, x1
        return x0 + ind_f, x0 + ind_r, x0 + width

    w0 = max(x1 - x0, 1.0)
    if p.align == "center":
        c = (x0 + x1) / 2
        w_max = 2 * min(c - left_cap, right_cap - c)
    else:
        w_max = x1 - left_cap if p.align == "right" else right_cap - x0
    w_max = max(w_max, w0)
    widths = [w0 + STEP * k for k in range(int((w_max - w0) // STEP) + 1)] + [w_max]

    def laid(width, pitch, overflow):
        xf, xr, right = edges(width)
        lines = _wrap(words, fs, right - xf, right - xr, space)
        return Plan(fs, lines, xf, xr, right, top, b0, pitch, overflow, space)

    def fits(pl, limit):
        need = top + pl.b0 + max(0, len(pl.lines) - 1) * pl.pitch + 0.28 * fs
        return need <= limit + 0.3 * fs and all(
            w <= pl.right - (pl.x_first if k == 0 else pl.x_rest) + 0.5 for k, (_, w) in enumerate(pl.lines))

    tight = min(pitch0, 1.08 * fs)
    for limit, pitch in ((bottom, pitch0), (ext, pitch0), (ext, tight)):
        for width in widths:
            got = laid(width, pitch, False)
            if fits(got, limit):
                return got
    got = laid(w_max, tight, False)               # grows downwards; reflow() moves what is below
    got.overflow = bool(p.cell) or any(
        w > got.right - (got.x_first if k == 0 else got.x_rest) + 0.5 for k, (_, w) in enumerate(got.lines))
    return got
