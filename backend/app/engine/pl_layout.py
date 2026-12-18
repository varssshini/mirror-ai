"""Collision-aware placement of translated blocks (used for Polish jobs).

Each block keeps its original left edge, first baseline, indent, alignment and line pitch. If the translation
is longer it may use free whitespace - to the right until the next element, downwards until the next element -
but never a place where another block, a picture, a protected letterhead or a table border already is. The
font size is reduced only when no free space is left, in small steps, and never below MIN_SCALE; a block that
still does not fit is flagged instead of being drawn over its neighbours.
"""
from __future__ import annotations

import pymupdf

from .model import retyped
from .typeset import BASE14, Plan, SCALES, _font, _wrap, parse_words

MIN_SCALE = 0.80
GAP = 6.0
SCALES_PL = [s for s in SCALES if s >= MIN_SCALE]


class Context:
    """Per-page obstacles. Blocks that are re-typeset free their old area once they are placed."""

    def __init__(self, page: pymupdf.Page, pm, model):
        self.pm = pm
        self.fixed: list[pymupdf.Rect] = [pymupdf.Rect(r) for r in pm.protected]
        area = page.rect.width * page.rect.height
        try:
            for info in page.get_image_info():
                r = pymupdf.Rect(info["bbox"])
                if 0 < r.get_area() < 0.6 * area and r.width > 6 and r.height > 6:
                    self.fixed.append(r)
        except Exception:  # noqa: BLE001
            pass
        self.model = model
        self.boxes: dict[str, pymupdf.Rect] = {}
        self.placed: set[str] = set()
        self.shift: dict[str, float] = {}                  # blocks pushed down to make room for a longer neighbour
        self.movable: set[str] = set()
        for q in pm.paragraphs:
            self.boxes[q.id] = pymupdf.Rect(q.bbox)
            if not retyped(q, pm.kind, model.retype_all):
                self.fixed.append(pymupdf.Rect(q.bbox))     # stays printed where it is
            else:
                self.movable.add(q.id)

    def original_boxes(self, me):
        """Where the other blocks stood in the source: the column structure the layout has to keep."""
        for q in self.pm.paragraphs:
            if q.id != me.id:
                yield pymupdf.Rect(q.bbox)

    def obstacles(self, me):
        for r in self.fixed:
            yield r
        for pid, r in self.boxes.items():
            if pid != me.id:
                yield r


def _need(plan_lines, b0, pitch, fs):
    return b0 + max(0, len(plan_lines) - 1) * pitch + 0.30 * fs


def _ov(a, b):
    return min(a.x1, b.x1) - max(a.x0, b.x0) > 0.6 and min(a.y1, b.y1) - max(a.y0, b.y0) > 0.6


def _push(ctx, me, box, floor):
    """Move the not-yet-placed blocks below `box` down until nothing overlaps. Returns False (and changes nothing) if
    that would push something into a fixed element or off the page."""
    moves: dict[str, pymupdf.Rect] = {}
    queue = [(box, me.id)]
    fixed = list(ctx.fixed)
    while queue:
        cur, owner = queue.pop()
        for q in ctx.pm.paragraphs:
            if q.id in (me.id, owner) or q.id not in ctx.movable or q.id in ctx.placed:
                continue
            r = moves.get(q.id, ctx.boxes[q.id])
            if r.y0 < box.y0 - 0.5 or not _ov(cur, r):
                continue
            dy = cur.y1 + GAP - r.y0
            nr = pymupdf.Rect(r.x0, r.y0 + dy, r.x1, r.y1 + dy)
            if nr.y1 > floor or any(_ov(nr, f) for f in fixed):
                return False
            moves[q.id] = nr
            queue.append((nr, q.id))
    for qid, nr in moves.items():
        ctx.shift[qid] = ctx.shift.get(qid, 0.0) + (nr.y0 - ctx.boxes[qid].y0)
        ctx.boxes[qid] = nr
    return True


def plan(p, text: str, pm, ctx: Context) -> Plan:
    orig = max(4.0, p.size or 10.0)
    x0, top0, x1, bottom0 = p.bbox
    first = p.lines[0]["baseline"] if p.lines else bottom0 - 0.25 * orig
    b0_orig = max(first - top0, 0.6 * orig)
    n_orig = max(1, len(p.lines))
    pitch_orig = p.pitch if (p.pitch and n_orig > 1) else max(orig * 1.2, (bottom0 - top0) if n_orig == 1 else 0)
    dy = ctx.shift.get(p.id, 0.0)                         # earlier blocks may already have pushed this one down
    top, bottom = top0 + dy, bottom0 + dy
    if p.indent > 0:
        x_first, x_rest = x0 + p.indent, x0
    elif p.indent < 0:
        x_first, x_rest = x0, x0 - p.indent
    else:
        x_first = x_rest = x0
    words = parse_words(text, p.family, p.bold, p.italic)
    page_w, page_h = pm.width, pm.height
    margin = max(14.0, min(x0, page_w - x1, 40.0))
    own = pymupdf.Rect(p.bbox)
    # a picture or protected area that already overlapped this block in the source is not a new obstacle
    others = [r for r in ctx.obstacles(p) if not r.is_empty and not (any(r == f for f in ctx.fixed) and _ov(r, own))]

    # widths to try: the original box, then as far right as the neighbours on the original rows allow
    right_cap = page_w - margin
    if p.cell:
        right_cap = min(right_cap, p.cell[2] - 1)
    for band_top, band_bottom in {(top, bottom), (top0, bottom0)}:      # neighbours beside the block now and at its original row
        for r in ctx.original_boxes(p):
            if r.x0 >= x1 - 0.5 and r.intersects(pymupdf.Rect(x1, band_top + 0.5, right_cap, band_bottom - 0.5)):
                right_cap = min(right_cap, r.x0 - GAP)
        for r in others:
            if r.x0 >= x1 - 0.5 and r.intersects(pymupdf.Rect(x1, band_top + 0.5, right_cap, band_bottom - 0.5)):
                right_cap = min(right_cap, r.x0 - GAP)
    right_cap = max(x1, right_cap)
    if p.align == "center":
        c = (x0 + x1) / 2
        half_cap = min(c - margin, right_cap - c) if right_cap > x1 else (x1 - x0) / 2
        half = max(half_cap, (x1 - x0) / 2)
        spans = [(x0, x1), (c - half, c + half)]
    elif p.align == "right":
        left_cap = max(margin, p.cell[0] + 1 if p.cell else margin)
        for r in others:
            if r.x1 <= x0 + 0.5 and r.intersects(pymupdf.Rect(left_cap, top + 0.5, x0, bottom - 0.5)):
                left_cap = max(left_cap, r.x1 + GAP)
        spans = [(x0, x1), (min(x0, left_cap), x1)]
    else:
        spans = [(x0, x1), (x0, right_cap)] if right_cap > x1 + 0.5 else [(x0, x1)]

    floor_page = (p.cell[3] - 1) if p.cell else page_h - 8
    movable_below = [ctx.boxes[q.id] for q in pm.paragraphs
                     if q.id != p.id and q.id in ctx.movable and q.id not in ctx.placed and ctx.boxes[q.id].y0 >= top - 0.5]
    # attempts in order of preference: keep the size, use free space; shrink a little; push neighbours down; shrink more
    attempts = [(s, False) for s in SCALES_PL if s >= 0.97] + [(1.0, True)] + \
               [(s, False) for s in SCALES_PL if s < 0.97] + [(0.90, True), (SCALES_PL[-1], True)]
    for sc, push in attempts:
        fs = orig * sc
        space = _font(BASE14[(p.family, p.bold, p.italic)]).text_length(" ", fontsize=fs)
        b0, pitch = b0_orig * sc, max(fs * 1.05, pitch_orig * sc)
        for left, right in spans:
            if p.align in ("left", "justify"):
                xf, xr = x_first, x_rest
            else:
                xf, xr = left + (x_first - x0), left + (x_rest - x0)
            lines = _wrap(words, fs, right - xf, right - xr, space)
            box = pymupdf.Rect(min(xf, xr), top, right, top + _need(lines, b0, pitch, fs))
            if not all(w <= right - (xf if k == 0 else xr) + 0.5 for k, (_, w) in enumerate(lines)):
                continue
            if box.y1 > floor_page + 0.2:
                continue
            hits = [r for r in others if _ov(box, r)]
            if push:
                hits = [r for r in hits if not any(r is m or r == m for m in movable_below)]
            if hits:
                continue
            if push and not _push(ctx, p, box, floor_page):
                continue
            ctx.boxes[p.id] = box
            ctx.placed.add(p.id)
            return Plan(fs, lines, xf, xr, right, top, b0, pitch, False, space)
    # nothing fits without touching a neighbour: draw at the smallest allowed size, widest span, and flag it
    left, right = spans[-1]
    fs = orig * SCALES_PL[-1]
    space = _font(BASE14[(p.family, p.bold, p.italic)]).text_length(" ", fontsize=fs)
    b0, pitch = b0_orig * SCALES_PL[-1], max(fs * 1.05, pitch_orig * SCALES_PL[-1])
    lines = _wrap(words, fs, right - x_first, right - x_rest, space)
    ctx.boxes[p.id] = pymupdf.Rect(min(x_first, x_rest), top, right, top + _need(lines, b0, pitch, fs))
    ctx.placed.add(p.id)
    return Plan(fs, lines, x_first, x_rest, right, top, b0, pitch, True, space)
