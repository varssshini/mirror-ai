"""A block's box grows to fit its text by default (every language that uses the advanced layout: nl, pl, sv, fr, tr).

The planner used by the other advanced languages (dutch_layout.plan) keeps every translated block inside the box of
its original text. A translation that is longer than the original ("CİNSİ" -> "DESCRIPTION", a short second line ->
a whole English sentence) then wraps in the middle of a word or overflows, and the reviewer has to drag the handles
by hand. This planner starts from exactly that plan and only when it does not fit does it make the box larger:

  1. wider, into the free space beside the block (same height);
  2. taller, into the free space below it;
  3. both.

"Free" means: not in another block, not across a table line, not outside the table cell the text is in, not in a
protected letterhead area, and not beyond the right edge of the page's text. The box grows only as much as the text
needs. A block that fits where it is is left exactly as the other languages would leave it.

planner_for(model) is the single switch the PDF, the pre-flight check, shrink-to-fit and the Word export all use.
"""
from __future__ import annotations

from .dutch_layout import Plan, BASE14, _font, parse_words, _wrap, plan as dutch_plan

STEP = 2.0        # pt, how finely the width is searched


def planner_for(model):
    """The planner the PDF, the pre-flight check, shrink-to-fit and the Word export must all use for this job."""
    return plan


def _vspan(a0, a1, b0, b1):
    return min(a1, b1) - max(a0, b0)


def _free_right(p, pm, x1, top, bottom):
    """Furthest right edge the block may reach, starting from its original right edge x1."""
    bound = pm.width - 1.0
    others = [q for q in pm.paragraphs if q is not p and not (q.rich and q.rich.get("deleted"))]
    if others:                                             # the right edge of the page's text column
        bound = min(bound, max(max(q.bbox[2] for q in others), p.avail[2], x1))
    for q in others:
        l, t, r, b = q.bbox
        if l >= x1 - .5 and _vspan(top, bottom, t, b) > 1:
            gap = l - x1
            bound = min(bound, x1 + gap / 2 if q.align in ("center", "right") else l - 1.0)
    for r in pm.rules:                                     # a vertical table line
        if r[2] - r[0] <= 3 and r[0] >= x1 - .5 and _vspan(top, bottom, r[1], r[3]) > 2:
            bound = min(bound, r[0] - 1.5)
    for r in getattr(pm, "protected", []) or []:
        if r[0] >= x1 - .5 and _vspan(top, bottom, r[1], r[3]) > 1:
            bound = min(bound, r[0] - 1.0)
    if p.cell:
        bound = min(bound, p.cell[2] - 1.5)
    return max(bound, x1)


def _free_left(p, pm, x0, top, bottom):
    """Furthest left edge the block may reach, starting from its original left edge x0."""
    bound = 1.0
    others = [q for q in pm.paragraphs if q is not p and not (q.rich and q.rich.get("deleted"))]
    if others:
        bound = max(bound, min(min(q.bbox[0] for q in others), p.avail[0], x0))
    for q in others:
        l, t, r, b = q.bbox
        if r <= x0 + .5 and _vspan(top, bottom, t, b) > 1:
            gap = x0 - r
            bound = max(bound, x0 - gap / 2 if q.align in ("center", "right") else r + 1.0)
    for r in pm.rules:
        if r[2] - r[0] <= 3 and r[2] <= x0 + .5 and _vspan(top, bottom, r[1], r[3]) > 2:
            bound = max(bound, r[2] + 1.5)
    for r in getattr(pm, "protected", []) or []:
        if r[2] <= x0 + .5 and _vspan(top, bottom, r[1], r[3]) > 1:
            bound = max(bound, r[2] + 1.0)
    if p.cell:
        bound = max(bound, p.cell[0] + 1.5)
    return min(bound, x0)


def _free_below(p, pm, left, right, top, bottom):
    """Furthest bottom edge the block may reach (never above its original bottom)."""
    limit = pm.height - 1.0
    if p.avail:
        limit = min(limit, max(p.avail[3], bottom))
    for q in pm.paragraphs:
        if q is p or (q.rich and q.rich.get("deleted")):
            continue
        l, t, r, b = q.bbox
        if t >= bottom - .5 and min(right, r) - max(left, l) > 1:
            limit = min(limit, t - 1.0)
    for r in pm.rules:                                     # a horizontal table line
        if r[3] - r[1] <= 3 and r[1] >= bottom - .5 and min(right, r[2]) - max(left, r[0]) > 2:
            limit = min(limit, r[1] - 1.0)
    for r in getattr(pm, "protected", []) or []:
        if r[1] >= bottom - .5 and min(right, r[2]) - max(left, r[0]) > 1:
            limit = min(limit, r[1] - 1.0)
    if p.cell:
        limit = min(limit, p.cell[3] - 1.5)
    return max(limit, min(pm.height, bottom))


def plan(p, text, pm):
    """Same contract as dutch_layout.plan (a Plan, or ValueError when the text cannot fit on the page at all)."""
    try:
        base = dutch_plan(p, text, pm)
    except ValueError:
        base = None
    if base is not None and not base.overflow:
        return base                                        # it fits where it is: nothing to change

    x0, top, x1, bottom = p.bbox
    orig = max(4., p.size or 10.)
    first = p.lines[0]['baseline'] if p.lines else top + orig
    pitch0 = p.pitch if p.pitch > 0 else orig * 1.2
    first = max(top + .65 * orig, min(first, top + 1.3 * orig))
    fs = orig
    pitch = max(fs * 1.06, pitch0)
    b0 = first - top
    space = _font(BASE14[(p.family, p.bold, p.italic)]).text_length(' ', fontsize=fs)
    words = parse_words(text, p.family, p.bold, p.italic)
    ind_f, ind_r = max(0, p.indent), max(0, -p.indent)
    align = p.align

    left_cap = _free_left(p, pm, x0, top, bottom)
    right_cap = _free_right(p, pm, x1, top, bottom)
    ext = _free_below(p, pm, left_cap, right_cap, top, bottom)
    limit0 = min(pm.height, bottom)

    def geometry(width):
        """(first-line left, other-lines left, right edge) of a box `width` points wide, or None if it cannot exist."""
        if align == "center":
            c = (x0 + x1) / 2
            h = width / 2
            if c - h < left_cap - .01 or c + h > right_cap + .01:
                return None
            return c - h, c - h, c + h
        if align == "right":
            xl = x1 - width
            if xl < left_cap - .01:
                return None
            return xl + ind_f, xl + ind_r, x1
        edge = x0 + width
        if edge > right_cap + .01:
            return None
        return x0 + ind_f, x0 + ind_r, edge

    def attempt(width, limit):
        g = geometry(width)
        if g is None:
            return None
        xf, xr, edge = g
        lines = _wrap(words, fs, edge - xf, edge - xr, space)
        need = top + b0 + max(0, len(lines) - 1) * pitch + .35 * fs
        ok = need <= limit + .1 and all(w <= edge - (xf if k == 0 else xr) + .01 for k, (_, w) in enumerate(lines))
        return Plan(fs, lines, xf, xr, edge, top, b0, pitch, False, space) if ok else None

    w0 = max(x1 - x0, 1.0)
    w_max = (right_cap - left_cap) if align == "center" else (x1 - left_cap if align == "right" else right_cap - x0)
    widths, w = [], w0
    while w < w_max - .01:
        widths.append(w)
        w += STEP
    widths.append(max(w_max, w0))
    for limit in dict.fromkeys((limit0, ext)):             # wider first, then taller
        for width in widths:
            got = attempt(width, limit)
            if got is not None:
                return got
    if base is not None:                                   # nothing fits: the old result (flagged for review)
        return base
    raise ValueError(f"Page {pm.number + 1}, block {p.id}: translation cannot fit inside the page at a readable size. "
                     "Shorten the translation or use a larger source text area.")


def preflight(model):
    """layout_regions.preflight with the growing planner: the same checks and wording, but a block is only deferred
    (original text kept, translation left for the editor) when it does not fit even after growing. layout_regions.py
    itself is byte-locked for Italian and Dutch, so this lives here."""
    import pymupdf
    from .dutch_layout import bounds
    from .layout_regions import area, contains
    from .model import retyped
    notes = []
    for pm in model.pages:
        for p in pm.paragraphs:
            if not retyped(p, pm.kind, model.retype_all) or not p.target or p.edited:
                continue
            reason = None
            try:
                fit = plan(p, p.target, pm)
                if p.cell and (fit.overflow or not contains(p.cell, bounds(fit), .5)):
                    reason = 'Translation cannot fit within the detected cell at a readable size'
                elif any(w > fit.right - (fit.x_first if i == 0 else fit.x_rest) + .01 for i, (_, w) in enumerate(fit.lines)):
                    reason = 'A translated word exceeds the locked source width'
                elif fit.overflow:
                    actual = pymupdf.Rect(bounds(fit))
                    if any(q is not p and actual.intersects(pymupdf.Rect(q.bbox)) and area(actual & pymupdf.Rect(q.bbox)) > 2
                           for q in pm.paragraphs) or any(actual.intersects(pymupdf.Rect(r)) for r in pm.protected):
                        reason = 'Translation would overlap another original block or protected region'
            except ValueError as exc:
                reason = str(exc)
            if reason:
                message = (f'Page {pm.number + 1}, {p.id}: {reason}. Original text retained in PDF; '
                           'translated text available in editor for correction.')
                p.fit = {'layout_deferred': True, 'overflow': True, 'size': p.size, 'scale': 1, 'box': list(p.bbox),
                         'lines': len(p.lines), 'kept': True}
                p.flags.append(message)
                notes.append(message)
    return notes
