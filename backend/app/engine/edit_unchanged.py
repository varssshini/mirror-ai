"""V36: the server ignores an editor edit that changes nothing.

An editor edit carries the block's whole state (text, box, size, ...). Up to V33 the editor re-sent blocks nobody had
touched (an apostrophe is written &#39; by the browser and &#x27; by the server), and a browser can still run that old
editor from its cache. One of those untouched blocks, a stray mark 1 pt wide (p8-28 of the Istanbul lease), cannot
hold a single letter, so the whole save - and with it the PDF download - failed.

Here an edit is compared with the block exactly as the editor first shows it (frontend/dutch-editor.js `initial()` and
`clampBox()`). When text, position and formatting are all the same, the block is left as it is: no rich re-render and
no fit check. Real changes, deletions, resets, added blocks and blocks already edited in the editor go through as before.
"""
import html
import re

from .rich_editor import sanitize

TOL = 0.05          # pt (box) and ratio (size, spacing): rounding between the browser and the server


def _rich_text(text):
    """frontend/app.js richText(): escape, then <b>/<i> become <strong>/<em>; <sup>/<sub> stay."""
    return re.sub(r"&lt;(/?)(b|i|sup|sub)&gt;",
                  lambda m: f"<{m.group(1)}{ {'b': 'strong', 'i': 'em'}.get(m.group(2), m.group(2))}>",
                  html.escape(text or ""))


def _clamp(box, pm):
    """dutch-editor.js clampBox(): inside the page and below a protected letterhead."""
    w, h = float(pm.width), float(pm.height)
    top = max([0.0] + [float(r[3]) for r in (pm.protected or [])])
    x = max(0.0, min(w - 0.1, float(box[0])))
    y = max(top, min(h - 0.1, float(box[1])))
    return [x, y, max(x + 0.1, min(w, float(box[2]))), max(y + 0.1, min(h, float(box[3])))]


def shown(p, pm):
    """The block as the editor shows it before anyone changes it (dutch-editor.js initial())."""
    fit = p.fit or {}
    target = p.target if p.translate else None
    text = target if target is not None else p.source
    size = p.size or 10
    box = list(fit["box"]) if fit.get("box") else [p.bbox[0], p.bbox[1], p.bbox[2],
                                                   max(p.bbox[3], p.bbox[1] + (p.pitch or 1.15 * size))]
    spacing = fit.get("spacing") or (p.pitch / p.size if p.pitch and p.size else 1.15)
    return {"html": sanitize(_rich_text(text)), "box": _clamp(box, pm),
            "size": max(4.0, min(96.0, float(fit.get("size") or p.size or 10))),
            "spacing": max(0.75, min(3.0, float(spacing))), "indent": float(fit.get("indent") or 0),
            "family": p.family or "serif", "align": p.align or "left", "color": p.color or 0,
            "bold": bool(p.bold), "italic": bool(p.italic)}


def unchanged(edit, p, pm):
    """True when this editor edit leaves block p exactly as the editor first showed it."""
    rich = edit.get("rich")
    if not isinstance(rich, dict) or edit.get("reset") or p.rich is not None or rich.get("deleted"):
        return False
    want = shown(p, pm)
    try:
        if sanitize(str(rich.get("html", ""))) != want["html"]:
            return False
        if any(rich.get(k, want[k]) != want[k] for k in ("family", "align", "color")):
            return False
        if any(bool(rich.get(k, want[k])) != want[k] for k in ("bold", "italic")):
            return False
        if any(abs(float(rich.get(k, want[k])) - want[k]) > TOL for k in ("size", "spacing", "indent")):
            return False
        box = rich.get("box", want["box"])
        return isinstance(box, list) and len(box) == 4 and all(abs(float(a) - b) <= TOL for a, b in zip(box, want["box"]))
    except (TypeError, ValueError):
        return False
