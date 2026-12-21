"""Swedish and French scans: make the OCR blocks usable for the existing layout planner. Used for Swedish only.

The page reader returns one block per printed line. Two things follow from that:
* a sentence that runs over several lines is translated in pieces, and an English line that is a little longer
  than its Swedish line cannot be placed, so the original Swedish was kept in the PDF;
* a line's box ends exactly at the ink, but the planner asks for a descender allowance below the last line, so even
  a short label was judged "too big" by a fraction of a point.

join_lines() puts the lines of one paragraph back together (same cell, same text size, the sentence continues).
descender_room() gives each block the room the planner asks for, never reaching into the next block below.
Nothing else changes: positions, font sizes, cells and every other block stay as the page reader found them."""
from __future__ import annotations

import re
import statistics

END = tuple(".:;!?")


BOX = re.compile(r"^\s*[\[\(|]*\s*[xXvV\u2715\u2717\u2713]{0,2}\s*[\]\)|]+\s+")


def keep_check_boxes(pm):
    """A tick box that the page reader returned as the first 'word' of a line ('Xx] Hyresgasten ...') is not text:
    it is taken out of the block, so it is neither translated nor erased, and the line keeps its real text height."""
    n = 0
    for p in pm.paragraphs:
        if not p.lines or not BOX.match(p.source):
            continue
        words = [list(w) for w in p.lines[0].get("words", [])]
        if len(words) < 3:
            continue
        w0, rest = words[0], words[1:]
        h0, w0w = w0[3] - w0[1], w0[2] - w0[0]
        heights = [w[3] - w[1] for w in rest]
        if not (.7 <= w0w / max(h0, .1) <= 1.4 and h0 >= 1.4 * statistics.median(heights)):
            continue
        x0, y0 = min(w[0] for w in rest), min(w[1] for w in rest)
        x1, y1 = max(w[2] for w in rest), max(w[3] for w in rest)
        size = max(4.0, statistics.median(heights) * 1.25)
        p.lines[0].update({"words": rest, "bbox": [x0, y0, x1, y1], "baseline": y1 - .12 * size})
        p.source = BOX.sub("", p.source, count=1)
        p.size = size
        p.bbox = (x0, min([y0] + [ln["bbox"][1] for ln in p.lines[1:]]), max(p.bbox[2], x1), max([y1] + [ln["bbox"][3] for ln in p.lines[1:]]))
        pad = 1.0
        pm.protected = list(pm.protected) + [(w0[0] - pad, w0[1] - pad, w0[2] + pad, w0[3] + pad)]  # keep the box's own pixels
        n += 1
    return n


def _can_join(a, b):
    if a.cell != b.cell or (a.rich and a.rich.get("deleted")) or (b.rich and b.rich.get("deleted")):
        return False
    if not (a.translate and b.translate) or "-img" in a.id or "-img" in b.id:
        return False
    sa, sb = a.source.strip(), b.source.strip()
    if not sa or not sb or sa.endswith(END):
        return False
    if abs(a.size - b.size) > .15 * max(a.size, b.size):
        return False
    gap = b.bbox[1] - a.bbox[3]
    if gap < -1.0 or gap > .7 * max(a.size, b.size):
        return False
    # the next line must sit under the first one (not in another column)
    if min(a.bbox[2], b.bbox[2]) - max(a.bbox[0], b.bbox[0]) < 0.3 * min(a.bbox[2] - a.bbox[0], b.bbox[2] - b.bbox[0]):
        return False
    shift = b.bbox[0] - a.bbox[0]
    if abs(shift) <= 3.0:
        return len(sb) > 1 and a.bbox[2] > a.avail[0] + 0.6 * (a.avail[2] - a.avail[0])  # a full-width line continues
    return 0 < shift <= 40 and sb[:1].islower()   # hanging indent, e.g. text next to a check box


def _merge(a, b):
    from .model import Paragraph
    lines = list(a.lines) + list(b.lines)
    baselines = [ln["baseline"] for ln in lines if "baseline" in ln]
    pitch = statistics.median(y - x for x, y in zip(baselines, baselines[1:])) if len(baselines) > 1 else a.pitch
    x0 = min(a.bbox[0], b.bbox[0])
    bbox = (x0, min(a.bbox[1], b.bbox[1]), max(a.bbox[2], b.bbox[2]), max(a.bbox[3], b.bbox[3]))
    avail = (min(a.avail[0], b.avail[0]), min(a.avail[1], b.avail[1]), max(a.avail[2], b.avail[2]), max(a.avail[3], b.avail[3]))
    rest = b.bbox[0] - a.bbox[0]
    return Paragraph(
        id=a.id, page=a.page, bbox=bbox, avail=avail, source=(a.source.rstrip() + " " + b.source.lstrip()),
        lines=lines, size=a.size, bold=a.bold, italic=a.italic, color=a.color, family=a.family, font=a.font,
        align="left", indent=(-rest if rest > 3.0 else 0.0), pitch=pitch if pitch > 0 else a.pitch,
        cell=a.cell, translate=True, rich=a.rich, flags=list(dict.fromkeys(a.flags + b.flags)))


def join_lines(pm):
    """Merge, on one scanned page, the consecutive lines that belong to one paragraph. Returns the number of joins."""
    paras = sorted(pm.paragraphs, key=lambda p: (p.bbox[1], p.bbox[0]))
    out, joined = [], 0
    for p in paras:
        # the line directly above p that p continues
        prev = next((q for q in reversed(out) if q.bbox[3] <= p.bbox[3] and abs(q.bbox[3] - p.bbox[1]) < 2 * max(q.size, p.size)
                     and min(q.bbox[2], p.bbox[2]) > max(q.bbox[0], p.bbox[0])), None)
        if prev is not None and _can_join(prev, p) and not any(
                r is not prev and r is not p and r.bbox[1] < p.bbox[3] and r.bbox[3] > prev.bbox[1]
                and r.bbox[2] > prev.bbox[0] and r.bbox[0] < prev.bbox[2] and r.bbox[1] > prev.bbox[1] for r in out):
            out[out.index(prev)] = _merge(prev, p)
            joined += 1
        else:
            out.append(p)
    order = {id(p): i for i, p in enumerate(pm.paragraphs)}
    pm.paragraphs = out
    return joined


def descender_room(pm):
    """Give each block the descender room the planner asks for, but never into the next block below it."""
    for p in pm.paragraphs:
        x0, y0, x1, y1 = p.bbox
        want = y1 + .35 * p.size
        for q in pm.paragraphs:
            if q is p:
                continue
            l, t, r, b = q.bbox
            if t >= y1 - .5 and min(x1, r) - max(x0, l) > 1:
                want = min(want, t + .4)
        if want > y1:
            p.bbox = (x0, y0, x1, want)
            ax0, ay0, ax1, ay1 = p.avail
            p.avail = (ax0, ay0, ax1, max(ay1, want))


def prepare(model):
    """Entry point for the pipeline. Returns review notes."""
    notes = []
    for pm in model.pages:
        if pm.kind != "scanned":
            continue
        keep_check_boxes(pm)
        n = join_lines(pm)
        descender_room(pm)
        if n:
            notes.append(f"Page {pm.number + 1}: {n} printed line(s) joined into their paragraphs before translation.")
    return notes


def shrink_to_fit(model, floor=.75, min_pt=5.0):
    """Translations that do not fit their original box at the original size (French runs 15-30 % longer than English)
    would otherwise keep the untranslated original in the PDF. Try slightly smaller type first, in 5 % steps, never
    below `floor` of the original size or `min_pt` points. The box itself, its position and every neighbour stay
    as they are. Blocks that still do not fit go through the existing check unchanged (flagged for review)."""
    from .tr_layout import planner_for          # dutch_layout.plan for every language except Turkish
    plan = planner_for(model)
    from .model import retyped
    changed = 0
    for pm in model.pages:
        for p in pm.paragraphs:
            if p.edited or not p.target or not retyped(p, pm.kind, model.retype_all) or (p.rich and p.rich.get("deleted")):
                continue
            def fits(par):
                try:
                    return not plan(par, par.target, pm).overflow
                except ValueError:
                    return False
            if fits(p):
                continue
            orig = p.size
            sc = .95
            while sc >= floor - 1e-9 and orig * sc >= min_pt:
                p.size = orig * sc
                if fits(p):
                    changed += 1
                    p.flags = [f for f in p.flags] + [f"Type reduced to {round(sc * 100)} % to fit the original box"]
                    break
                sc -= .05
            else:
                p.size = orig
    return changed
