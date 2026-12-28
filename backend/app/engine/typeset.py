"""Stage 5 - typeset translated paragraphs back into their original boxes.

Each paragraph keeps its first baseline, left edge, first-line indent, alignment
(left / center / right / justify), line pitch, colour and bold/italic runs. If the
translation is longer, we first let it grow into free space (to the right for
one-line items, downwards until the next element), then shrink the font in small
steps; never below 60 % of the original size."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache

import pymupdf

from .model import DocModel, Paragraph, retyped

BASE14 = {
    ("serif", False, False): "tiro", ("serif", True, False): "tibo",
    ("serif", False, True): "tiit", ("serif", True, True): "tibi",
    ("sans", False, False): "helv", ("sans", True, False): "hebo",
    ("sans", False, True): "heit", ("sans", True, True): "hebi",
    ("mono", False, False): "cour", ("mono", True, False): "cobo",
    ("mono", False, True): "coit", ("mono", True, True): "cobi",
}
# Calibri, the house font of every translation (V43, house_style.py). Carlito has the same letter widths.
CALIBRI_FILES = {
    (False, False): ("calibri.ttf", "Carlito-Regular.ttf"), (True, False): ("calibrib.ttf", "Carlito-Bold.ttf"),
    (False, True): ("calibrii.ttf", "Carlito-Italic.ttf"), (True, True): ("calibriz.ttf", "Carlito-BoldItalic.ttf"),
}
FONT_DIRS = ["C:/Windows/Fonts", "/usr/share/fonts/truetype/crosextra", "/usr/share/fonts/truetype/carlito",
             "/Library/Fonts", "/System/Library/Fonts/Supplemental"]
for (_bold, _italic), _names in CALIBRI_FILES.items():
    _found = next((f"{d}/{n}" for d in FONT_DIRS for n in _names if os.path.exists(f"{d}/{n}")), None)
    if _found:
        BASE14[("calibri", _bold, _italic)] = _found

SYSTEM_FALLBACKS = [
    "C:/Windows/Fonts/Nirmala.ttc", "C:/Windows/Fonts/NirmalaUI.ttf", "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/seguisym.ttf", "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
]
SCALES = [1.0, 0.97, 0.94, 0.91, 0.88, 0.85, 0.82, 0.79, 0.76, 0.73, 0.70, 0.66, 0.63, 0.60]


@lru_cache(maxsize=None)
def _font(name: str) -> pymupdf.Font:
    if os.path.sep in name or "/" in name:
        return pymupdf.Font(fontfile=name)
    return pymupdf.Font(name)


@lru_cache(maxsize=None)
def _fallbacks() -> tuple:
    names = ["symbol2", "cjk", "math", "symbol1"]
    names += [p for p in SYSTEM_FALLBACKS if os.path.exists(p)]
    return tuple(names)


@lru_cache(maxsize=200000)
def _font_for_char(primary: str, ch: str) -> str:
    if ch.isspace() or _font(primary).has_glyph(ord(ch)):
        return primary
    for name in _fallbacks():
        try:
            if _font(name).has_glyph(ord(ch)):
                return name
        except Exception:  # noqa: BLE001
            continue
    return primary


SCRIPT_SCALE = 0.62     # superscript / subscript glyphs are drawn at this share of the text size
SUP_LIFT, SUB_DROP = 0.36, 0.14   # baseline shift as a share of the text size


@dataclass
class Piece:
    text: str
    font: str
    script: str = ""        # "", "sup" or "sub"


def _pieces(text: str, family: str, bold: bool, italic: bool, script: str = "") -> list[Piece]:
    primary = BASE14[(family, bold, italic)]
    out: list[Piece] = []
    for ch in text:
        f = _font_for_char(primary, ch)
        if out and out[-1].font == f and out[-1].script == script:
            out[-1].text += ch
        else:
            out.append(Piece(ch, f, script))
    return out


def parse_words(text: str, family: str, base_bold: bool, base_italic: bool) -> list[list[Piece]]:
    """'<b>Lessor:</b> Mr X' -> words, each a list of styled pieces."""
    words: list[list[Piece]] = []
    cur: list[Piece] = []
    b, i, sc = False, False, ""
    for tok in re.split(r"(</?(?:b|i|sup|sub)>|\s+)", text):
        if not tok:
            continue
        if tok in ("<sup>", "<sub>"):
            sc = tok[1:-1]
            continue
        if tok in ("</sup>", "</sub>"):
            sc = ""
            continue
        if tok in ("<b>", "</b>", "<i>", "</i>"):
            on = not tok.startswith("</")
            if "b" in tok:
                b = on
            else:
                i = on
            continue
        if tok.isspace():
            if cur:
                words.append(cur)
                cur = []
            continue
        cur.extend(_pieces(tok, family, base_bold or b, base_italic or i, sc))
    if cur:
        words.append(cur)
    return _glue_punctuation(words, family, base_bold, base_italic)


OPENERS = set("«“„‘¿¡([")
CLOSERS = set("»”’:;!?%)]")


def _glue_punctuation(words, family, bold, italic):
    """Keep French-style spaced punctuation on the same line as its word ('« Lu', 'bailleur :')."""
    out: list[list[Piece]] = []
    pending_open = None
    for wd in words:
        txt = "".join(p.text for p in wd)
        if pending_open is not None:
            wd = pending_open + _pieces(" ", family, bold, italic) + wd
            pending_open = None
            txt = "".join(p.text for p in wd)
        if txt and all(c in OPENERS for c in txt):
            pending_open = wd
            continue
        if out and txt and all(c in CLOSERS for c in txt):
            out[-1] = out[-1] + _pieces(" ", family, bold, italic) + wd
            continue
        out.append(wd)
    if pending_open is not None:
        out.append(pending_open)
    return out


@lru_cache(maxsize=200000)
def _unit_width(font: str, text: str) -> float:
    """Width at size 1. text_length() is exactly this times the size, and the same words are measured again for every
    width and size tried: remembering them made "Apply changes" several times faster (V45)."""
    return _font(font).text_length(text, fontsize=1)


def _w(word: list[Piece], fs: float) -> float:
    return sum(_unit_width(p.font, p.text) * (fs * (SCRIPT_SCALE if p.script else 1.0)) for p in word)


def _wrap(words, fs, first_width, width, space):
    lines, cur, cur_w = [], [], 0.0
    limit = first_width
    for wd in words:
        ww = _w(wd, fs)
        if cur and cur_w + space + ww > limit + 0.01:
            lines.append((cur, cur_w))
            cur, cur_w = [], 0.0
            limit = width
        cur_w = ww if not cur else cur_w + space + ww
        cur.append((wd, ww))
    if cur:
        lines.append((cur, cur_w))
    return lines


@dataclass
class Plan:
    fs: float
    lines: list
    x_first: float
    x_rest: float
    right: float
    top: float
    b0: float
    pitch: float
    overflow: bool
    space: float


def plan_paragraph(p: Paragraph, text: str) -> Plan:
    orig = p.size or 10.0
    x0, top, x1, bottom = p.bbox
    ax0, _, ax1, ay1 = p.avail
    first_base = p.lines[0]["baseline"] if p.lines else bottom - 0.25 * orig
    b0_orig = max(first_base - top, 0.6 * orig)
    n_orig = max(1, len(p.lines))
    pitch_orig = p.pitch if (p.pitch and n_orig > 1) else max(orig * 1.2, (bottom - top) if n_orig == 1 else 0)
    if p.indent > 0:
        x_first, x_rest = x0 + p.indent, x0
    elif p.indent < 0:
        x_first, x_rest = x0, x0 - p.indent
    else:
        x_first = x_rest = x0
    words = parse_words(text, p.family, p.bold, p.italic)

    def boxes():
        yield x_first, x_rest, x1, bottom
        if p.align == "center":
            c = (x0 + x1) / 2
            half = max(min(c - ax0, ax1 - c), (x1 - x0) / 2)
            yield c - half, c - half, c + half, bottom
            yield c - half, c - half, c + half, ay1
        elif p.align == "right":
            yield ax0, ax0, x1, bottom
            yield ax0, ax0, x1, ay1
        else:
            yield x_first, x_rest, max(x1, ax1), bottom
            yield x_first, x_rest, x1, ay1
            yield x_first, x_rest, max(x1, ax1), ay1

    last = None
    for sc in SCALES:
        fs = orig * sc
        space = _font(BASE14[(p.family, p.bold, p.italic)]).text_length(" ", fontsize=fs)
        b0 = b0_orig * sc
        pitch = pitch_orig * sc
        desc = 0.28 * fs
        for xf, xr, right, limit in boxes():
            lines = _wrap(words, fs, right - xf, right - xr, space)
            need = b0 + (len(lines) - 1) * pitch + desc
            plan = Plan(fs, lines, xf, xr, right, top, b0, pitch, False, space)
            if top + need <= limit + 0.2 * fs and all(w <= (right - (xf if k == 0 else xr)) + 0.5
                                                       for k, (_, w) in enumerate(lines)):
                return plan
            last = plan
    last.overflow = True
    return last


def draw_plan(page: pymupdf.Page, p: Paragraph, plan: Plan) -> None:
    color = ((p.color >> 16) & 255) / 255, ((p.color >> 8) & 255) / 255, (p.color & 255) / 255
    tw = pymupdf.TextWriter(page.rect)
    n = len(plan.lines)
    for k, (line, width) in enumerate(plan.lines):
        x_start = plan.x_first if k == 0 else plan.x_rest
        avail = plan.right - x_start
        y = plan.top + plan.b0 + k * plan.pitch
        gap = plan.space
        if p.align == "center":
            x = x_start + (avail - width) / 2
        elif p.align == "right":
            x = plan.right - width
        else:
            x = x_start
            if p.align == "justify" and k < n - 1 and len(line) > 1:
                extra = (avail - width) / (len(line) - 1)
                if extra < 3 * plan.fs:
                    gap = plan.space + extra
        for wd, ww in line:
            cx = x
            for piece in wd:
                f = _font(piece.font)
                fs_piece = plan.fs * (SCRIPT_SCALE if piece.script else 1.0)
                dy = -SUP_LIFT * plan.fs if piece.script == "sup" else SUB_DROP * plan.fs if piece.script == "sub" else 0.0
                tw.append((cx, y + dy), piece.text, font=f, fontsize=fs_piece)
                cx += f.text_length(piece.text, fontsize=fs_piece)
            x += ww + gap
    tw.write_text(page, color=color)


def paragraph_text(p: Paragraph, use_target: bool = True) -> str:
    if use_target and p.translate and p.target:
        return p.target
    return p.source


def render_pdf(model: DocModel, clean_path: str, out_path: str, use_target: bool = True) -> None:
    if any(p.family == "inplace" for p in model.paragraphs()):   # digital Arabic -> English only
        from .ar_inplace import render
        return render(model, clean_path, out_path)
    doc = pymupdf.open(clean_path)
    from .calibri_pdf import fix_text_layer, font_xrefs
    source_fonts = font_xrefs(doc)
    from ..languages.features import advanced
    dutch = advanced(model.source_lang, model.target_lang)
    import os
    from ..languages import pl as polish_rules
    # the collision-aware planner for Polish jobs is opt-in (MIRROR_PL_LAYOUT=1); the V11 layout is the default
    polish = polish_rules.direction(model.source_lang, model.target_lang) and use_target and os.environ.get("MIRROR_PL_LAYOUT") == "1"
    arabic = use_target and any(p.family == "arabic" for p in model.paragraphs())
    if arabic:                                               # into Arabic: right to left, joined letters
        from .ar_layout import draw as draw_arabic
        draw_arabic(doc, model)
    for pm in [] if arabic else model.pages:
        page = doc[pm.number]
        pl_ctx = None
        if polish:
            from .pl_layout import Context
            pl_ctx = Context(page, pm, model)
        for p in (sorted(pm.paragraphs, key=lambda q: (round(q.bbox[1] / 4), q.bbox[0])) if polish else pm.paragraphs):
            if use_target and not retyped(p, pm.kind, model.retype_all):
                if not (dutch and p.fit.get("layout_deferred")):
                    p.fit = {"size": p.size, "scale": 1.0, "lines": len(p.lines), "overflow": False, "kept": True}
                continue
            if use_target and p.rich is not None:
                from .rich_editor import draw
                p.fit = draw(page,p)
                continue
            text = paragraph_text(p, use_target)
            if p.family == "calibri" and use_target:             # V43: fixed house sizes, never shrunk
                from .house_style import plan as house_plan
                plan = house_plan(p, text, pm)
            elif dutch and use_target:
                from .tr_layout import planner_for          # dutch_layout.plan for every language except Turkish
                plan = planner_for(model)(p, text, pm)
            elif polish:
                from .pl_layout import plan as pl_plan
                plan = pl_plan(p, text, pm, pl_ctx)
            else:
                plan = plan_paragraph(p, text)
            draw_plan(page, p, plan)
            if use_target:
                p.fit = {"size": round(plan.fs, 2), "scale": round(plan.fs / (p.size or 1), 3),
                         "lines": len(plan.lines), "overflow": plan.overflow}
                if dutch:
                    p.fit["box"] = [min(plan.x_first,plan.x_rest),plan.top,plan.right,min(pm.height,plan.top+plan.b0+max(0,len(plan.lines)-1)*plan.pitch+plan.fs*0.35)]
                    p.fit["spacing"] = plan.pitch / plan.fs
                    p.fit["indent"] = plan.x_first - plan.x_rest
                    p.fit["baseline"] = plan.top + plan.b0
                    # Browser needs one line-height per line; reserve it only inside the page.
                    p.fit["box"][3] = min(pm.height, max(p.fit["box"][3], plan.top + len(plan.lines) * plan.pitch))
    if any(p.family == "calibri" or (p.rich and "calibri" in p.rich.get("html", "").lower()) for p in model.paragraphs()):
        doc.subset_fonts()                                       # keep only the Calibri letters that are used
        fix_text_layer(doc, source_fonts)
    doc.set_metadata({**(doc.metadata or {}), "producer": "Doc Translation Studio"})
    doc.save(out_path, garbage=3, deflate=True)


def render_review(original_path: str, translated_path: str, out_path: str) -> None:
    """Side-by-side PDF: original on the left, translation on the right."""
    src = pymupdf.open(original_path)
    tr = pymupdf.open(translated_path)
    out = pymupdf.open()
    gutter = 18
    for i in range(min(len(src), len(tr))):
        r = src[i].rect
        page = out.new_page(width=r.width * 2 + gutter, height=r.height)
        page.show_pdf_page(pymupdf.Rect(0, 0, r.width, r.height), src, i)
        page.show_pdf_page(pymupdf.Rect(r.width + gutter, 0, r.width * 2 + gutter, r.height), tr, i)
        page.draw_line((r.width + gutter / 2, 12), (r.width + gutter / 2, r.height - 12), color=(0.7, 0.7, 0.7), width=0.5)
    out.save(out_path, garbage=3, deflate=True)
