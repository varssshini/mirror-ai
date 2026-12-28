"""Arabic pages are read here (Arabic source only).

A PDF stores Arabic in many ways: in reading order, in the order it is painted, as joined shapes, with figures inside.
What never lies is where each character stands on the page. So the characters of a line are sorted from left to right,
as the eye sees them, and turned back into reading order: Arabic from right to left, Latin words and figures kept as
they stand. Paragraphs are then built by analyze.py on the mirrored page, where a right-to-left text looks like any
other text; the result is mirrored back."""
from __future__ import annotations

import re
import statistics
import unicodedata

import pymupdf

from . import analyze as an
from . import ar_glyphs
from .analyze import _unmapped
from .model import Line, Paragraph, Word
from ..languages.ar import _LETTER, HAS_ARABIC, plain_letters, western

_MIRROR = str.maketrans("()[]{}<>«»", ")(][}{><»«")
_VARIANTS = str.maketrans("ھہیک", "ههيك")                # some fonts store the Persian / Urdu form of an Arabic letter
_LEAD_DOT = re.compile(r"\.(?=[A-Za-z][A-Za-z ]*$)")     # ".ID No" / "966...+": a right-to-left program moved the sign
_END_PLUS = re.compile(r"(\d{8,15})\+$")
LOST = "\ue0ff"                                         # stands for a drawn shape without a known letter
LOST_NOTE = "Check this text against the original: the PDF stores a blank where it shows a letter or sign"
DOUBT = "Check the figures against the original: the PDF stores letters and figures that differ from what it shows"
_BRACKETS = "()[]{}<>«»"
_LIST = re.compile(r"^\s*(?:\(?[\u0621-\u064a]\s?[).](?=\s)|\(?[\u0621-\u064a]\s?[-–]\s|\(?\d{1,3}(?:\.\d{1,3})*\s?[.)-]|\d{1,3}(?:\.\d{1,3})+\s|[-•–·▪●○]|"
                   r"(?:المادة|البند|الفصل)\s[^.،]{1,25}[:\-–]|[\u0621-\u064a]{4,6}[\u064b]?ا?ً?\s?[:\-–]\s)")
_VOWEL = re.compile("[\u064b-\u065f\u0670\ufc5e-\ufc63\ufe70-\ufe7f]")
_LATIN_RUN = re.compile("[LN](?:[^R]*[LN])?")
_NUMBER_RUN = re.compile(r"[$€£]?N+(?:[.,/:]N+)*%?")
_DASH_DATE = re.compile(r"N{4}-N{1,2}-N{1,2}|N{1,2}-N{1,2}-N{4}")


class _Unit:
    """One character as it stands on the page, with the marks that belong to it."""
    __slots__ = ("text", "bbox", "style", "script", "joins", "joined")

    def __init__(self, text, bbox, style, script="", joins=False, joined=False):
        self.text, self.bbox, self.style, self.script = text, tuple(bbox), style, script
        self.joins = joins                               # drawn in the form that goes on to the next letter
        self.joined = joined                             # drawn in the form that hangs on the letter before


def _kind(u: _Unit) -> str:
    c = u.text[0]
    if c.isspace():
        return " "
    if HAS_ARABIC.match(c) and unicodedata.category(c)[0] in "LM":
        return "R"
    if c.isdigit() and not u.script:
        return "N"
    return "L" if c.isalpha() else c


def logical(units: list, mirror: bool = False, seen_brackets: list | None = None) -> list:
    """Units from left to right -> units in reading order. A line without Arabic stays as it is.
    mirror: the PDF stores brackets by their shape, so they turn round with the text."""
    seen = "".join(_kind(u) for u in units)
    if "R" not in seen:
        return units
    runs: list[tuple[int, int]] = []
    for m in _LATIN_RUN.finditer(seen):
        if "L" in m.group():
            s, e = m.span()
            while s and seen[s - 1] in "$€£":
                s -= 1
            if seen[e:e + 1] == ")" and seen[s:e].count("(") > seen[s:e].count(")"):          # 7.2(b)
                e += 1
            runs.append((s, e))
            continue
        part, base = m.group(), m.start()
        dates = [(base + d.start(), base + d.end()) for d in _DASH_DATE.finditer(part)]
        runs += dates
        lead = base - 1 if base and seen[base - 1] in "$€£" else base
        for n in _NUMBER_RUN.finditer(seen, lead, min(len(seen), m.end() + 1)):
            if not any(s < n.end() and n.start() < e for s, e in dates):
                runs.append(n.span())
    keep = {}
    for s, e in runs:
        keep[e - 1] = s
    out, k = [], len(units) - 1
    while k >= 0:
        if k in keep:
            out.extend(units[keep[k]:k + 1])
            k = keep[k] - 1
            continue
        u = units[k]
        if u.text in _BRACKETS:
            if seen_brackets is not None:
                seen_brackets.append(u.text)
            if mirror:
                u = _Unit(u.text.translate(_MIRROR), u.bbox, u.style, u.script)
        out.append(u)
        k -= 1
    return out


def _unbalanced(brackets: str) -> int:
    """How many brackets of a line have no partner."""
    open_, bad = [], 0
    for c in brackets:
        if c in "([{«<":
            open_.append(c.translate(_MIRROR))
        elif open_ and open_[-1] == c:
            open_.pop()
        else:
            bad += 1
    return bad + len(open_)


def _drawn(page) -> tuple[list, int, bool]:
    """Every drawn shape of the page with its letter. The true letter of the shape (ar_glyphs.py) wins over the stored one."""
    truth, signs, fonts = ar_glyphs.table(page.parent, page)
    skipped = 0
    chars = []
    shapes: dict[tuple, set] = {}
    for span in page.get_texttrace():
        if abs(span["dir"][1]) > 0.05:
            skipped += 1
            continue
        name = ar_glyphs.plain_name(span["font"])
        known = truth.get(name, {})
        r, g, b = (list(span["color"]) * 3)[:3] if len(span["color"]) in (1, 3) else (0, 0, 0)
        style = {"size": span["size"], "font": span["font"], "flags": span["flags"],
                 "color": int(r * 255 + .5) << 16 | int(g * 255 + .5) << 8 | int(b * 255 + .5)}
        settled = False
        for code, shape, origin, bbox in span["chars"]:
            if shape < 0:                                # one more letter stored for the shape before (lam-alef)
                if not settled and chars and chars[-1][0]["font"] == span["font"]:
                    chars[-1][1]["c"] += chr(code)
                continue
            settled = shape in known
            text = known[shape] if settled else chr(code)
            if not settled and text.isspace() and ar_glyphs.visible(fonts.get(name, []), shape):
                text = signs.get(name, {}).get(shape, LOST)      # a blank is stored, but something is drawn
            if not settled and unicodedata.category(text) == "Nd" and HAS_ARABIC.match(text):
                shapes.setdefault((span["font"], text), set()).add(shape)
            if len(text) == 1 and _unmapped(text) and an.SYMBOL_FONT.search(span["font"]):
                text = "☐"
            chars.append((style, {"c": text, "origin": origin, "bbox": bbox}, len(chars)))
    # a font that cannot be checked, and two different shapes stored as the same digit: the stored figures are wrong
    return chars, skipped, any(len(s) > 1 for s in shapes.values())


def _stored(page) -> list:
    """The text as stored in the PDF, for fonts that draw one letter with several shapes (Calibri: body and dots)."""
    raw = page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP)
    chars: list = []
    for block in raw["blocks"]:
        for line in block.get("lines", []):
            if abs(line.get("dir", (1, 0))[1]) <= 0.05:
                chars += [(span, ch) for span in line["spans"] for ch in span["chars"] if not ch.get("synthetic")]
    return [(span, ch, n) for n, (span, ch) in enumerate(chars)]


def _digits(chars: list) -> list[str]:
    return sorted(c for _, ch, _ in chars for c in western(ch["c"]) if c.isdigit())


def _units(page) -> tuple[list, int, bool]:
    """-> (rows of characters, rotated lines left out, may the figures be wrong?)"""
    chars, skipped, doubtful = _drawn(page)
    if any(ch["c"] == "\ufffd" for _, ch, _ in chars):
        drawn, chars = chars, _stored(page)
        doubtful = doubtful or _digits(drawn) != _digits(chars)
    rows: list[list] = []                                # [baseline, size, shapes, letters without a width]

    def hidden(t):
        """Several letters drawn as one shape (lam-alef, Allah): only one of them has a width."""
        return t[1]["bbox"][2] - t[1]["bbox"][0] < 0.02 * t[0]["size"] and not t[1]["c"].isspace() \
            and unicodedata.category(t[1]["c"][0]) != "Zs"

    # large type first, so that raised and lowered small characters join the line they belong to
    for item in sorted(chars, key=lambda t: (hidden(t), -round(t[0]["size"], 1))):
        y, size = item[1]["origin"][1], item[0]["size"]
        reach = lambda r: 0.9 if hidden(item) else 0.62 if size < 0.8 * r[1] else 0.45  # noqa: B023,E731
        row = min((r for r in rows if abs(r[0] - y) < reach(r) * r[1]), key=lambda r: abs(r[0] - y), default=None)
        if row is None:
            rows.append([y, size, [item], []])
        else:
            row[3 if hidden(item) else 2].append(item)
    return rows, skipped, doubtful


def _letters(c: str) -> str:
    """One character of the PDF as ordinary text. Vowel marks and invisible direction signs are left out."""
    text = western(plain_letters(c)).translate(_VARIANTS)
    if c in "\ufbfc\ufbfd":                              # Persian yeh at the end of a word is drawn without dots
        text = "ى"
    return "" if text and all(unicodedata.category(x) in ("Mn", "Cf") for x in text) else text


def _place_hidden(units: list, hidden: list) -> None:
    """Give the letters without a width their place beside the shape that was drawn for them."""
    hidden = [h for h in hidden if h[0]]
    for u in [u for u in units if not u.text]:           # the mark and its letter were stored the wrong way round
        near = [h for h in hidden if u.bbox[0] - 0.5 < h[1] < u.bbox[2] + 0.5]
        if near:
            h = min(near, key=lambda h: abs(h[1] - u.bbox[0]))
            u.text = h[0]
            hidden.remove(h)
        else:
            units.remove(u)
    at_edge: dict[int, list] = {}
    loose = []
    for h in hidden:
        host = next((u for u in units if u.text != " " and abs(u.bbox[2] - h[1]) < 0.35), None)
        if host is not None and HAS_ARABIC.match(host.text[0]):
            at_edge.setdefault(id(host), [host]).append(h)
        else:
            loose.append(h)
    for host, *letters in at_edge.values():              # lam + (alef): the wide letter comes first
        host.text += "".join(h[0] for h in sorted(letters, key=lambda h: -h[2]))
    loose.sort(key=lambda h: h[1])
    groups: list[list] = []
    for h in loose:
        if groups and h[1] - groups[-1][-1][1] < 0.8 * h[3]["size"] and \
                not any(u.text != " " and groups[-1][-1][1] < (u.bbox[0] + u.bbox[2]) / 2 < h[1] for u in units):
            groups[-1].append(h)
        else:
            groups.append([h])
    for g in groups:
        text, x = "".join(h[0] for h in g), sum(h[1] for h in g) / len(g)
        host = next((u for u in units if u.bbox[0] < x < u.bbox[2] and HAS_ARABIC.match(u.text[0])), None)
        if host is not None:
            host.text = text + host.text
        else:
            y0, y1 = g[0][4]["bbox"][1], g[0][4]["bbox"][3]
            units.append(_Unit(text, (x, y0, x, y1), an._style_of_span(g[0][3])))


def lines_of(page, cells) -> tuple[list[Line], int, bool]:
    """The page's text as lines of words in reading order (boxes as on the page)."""
    rows, skipped, doubtful = _units(page)
    prepared = []
    for baseline, _, items, hidden in rows:
        scripts = an._scripts_of({"spans": [{"size": s["size"], "chars": [c]} for s, c, _ in items]})
        units = []
        for span, ch, _ in items:
            text = _letters(ch["c"])
            if text or _VOWEL.match(ch["c"]) and ch["bbox"][2] - ch["bbox"][0] > 0.02 * span["size"]:   # "" = see _place_hidden
                units.append(_Unit(" " if text.isspace() else text, ch["bbox"], an._style_of_span(span), scripts.get(id(ch), ""),
                                   unicodedata.decomposition(ch["c"][0]).startswith(("<initial>", "<medial>")),
                                   unicodedata.decomposition(ch["c"][0]).startswith(("<medial>", "<final>"))))
        # a hidden letter that follows its own vowel mark stands to the right of that point, where its shape is
        marks = {n: ch["bbox"][0] for _, ch, n in hidden if _VOWEL.match(ch["c"])}
        _place_hidden(units, [(_letters(ch["c"]), ch["bbox"][0] + (0.6 if abs(marks.get(n - 1, -9) - ch["bbox"][0]) < 0.1 else 0.0),
                               n, span, ch) for span, ch, n in hidden])
        units.sort(key=lambda u: (u.bbox[0] + u.bbox[2]) / 2)
        prepared.append((baseline, units))
    as_is = flipped = 0
    for _, units in prepared:                            # one page is written by one program: decide once for the page
        brackets: list[str] = []
        logical(units, False, brackets)
        text = "".join(brackets)
        as_is += _unbalanced(text)
        flipped += _unbalanced(text.translate(_MIRROR))
    mirror = flipped < as_is
    out: list[Line] = []
    for baseline, units in prepared:
        piece, last, blank = [], None, False
        cell = -1

        def close():
            if piece:
                out.append(_line(piece, baseline, cell, mirror))

        for u in units:
            if u.text == " ":
                blank = bool(piece)
                continue
            here = an._cell_of(u.bbox, cells)
            size = max(u.style["size"], 4)
            gap = u.bbox[0] - last.bbox[2] if last else 0.0
            if last and (here != cell or gap > 2.2 * size):
                close()
                piece = []
            elif last and (blank and gap > -0.5 * size
                           or gap > 0.25 * size and not u.joins and not last.joined and u.bbox[2] > u.bbox[0] and last.bbox[2] > last.bbox[0]):
                piece.append(_Unit(" ", (last.bbox[2], u.bbox[1], u.bbox[0], u.bbox[3]), u.style))
            piece.append(u)
            last, blank, cell = u, False, here
        close()
    return [ln for ln in out if ln.words], skipped, doubtful


def _line(piece: list, baseline: float, cell: int, mirror: bool) -> Line:
    words, cur = [], []

    def flush():
        if not cur:
            return
        text, script = "", ""
        for u in cur:
            if u.script != script:
                text += (f"</{script}>" if script else "") + (f"<{u.script}>" if u.script else "")
                script = u.script
            text += u.text
        text += f"</{script}>" if script else ""
        styles = [tuple(sorted(u.style.items())) for u in cur]
        st = dict(max(styles, key=styles.count))
        words.append(Word(text=re.sub("(?<=[\u0621-\u0646\u0648-\u064a])\u0640+|\u0640+(?=[\u0621-\u064a])", "", text), bbox=an._union([u.bbox for u in cur]), size=st["size"], bold=st["bold"],
                          italic=st["italic"], color=st["color"], font=st["font"], cell=cell))
        cur.clear()

    for u in logical(piece, mirror):
        if u.text == " ":
            flush()
        else:
            cur.append(u)
    flush()
    return an._make_line(words, baseline)


def _flip(box, w):
    return (w - box[2], box[1], w - box[0], box[3])


def paragraphs(page, number: int, cells: list, rules: list, pw: float, ph: float, given=None) -> tuple[list[Paragraph], int]:
    """given: the lines of a scanned page, already read (ar_scan.py)."""
    lines, skipped, doubtful = given or lines_of(page, cells)
    text = " ".join(ln.text for ln in lines)
    arabic_page = len(re.findall(f"[{_LETTER}]", text)) > len(re.findall("[A-Za-z]", text))
    rtl = [ln for ln in lines if HAS_ARABIC.search(ln.text) or (arabic_page and not re.search("[A-Za-z]", ln.text))]
    ids = {id(ln) for ln in rtl}
    ltr = [ln for ln in lines if id(ln) not in ids]
    out: list[Paragraph] = []
    if rtl:
        for ln in rtl:
            ln.bbox = _flip(ln.bbox, pw)
            for w in ln.words:
                w.bbox = _flip(w.bbox, pw)
        flipped = an.build_paragraphs(number, rtl, [_flip(c, pw) for c in cells], [_flip(r, pw) for r in rules], pw, ph,
                                      "digital", _LIST)
        for p in flipped:
            p.bbox = _flip(p.bbox, pw)
            p.cell = _flip(p.cell, pw) if p.cell else None
            p.lines = [{**ln, "bbox": _flip(ln["bbox"], pw)} for ln in p.lines]
            p.align = {"left": "right", "right": "left"}.get(p.align, p.align)
        out += flipped
    if ltr:
        out += an.build_paragraphs(number, ltr, cells, rules, pw, ph, "digital")
    xs = [p.bbox for p in out if not p.cell]
    body = (min([b[0] for b in xs] + [pw * 0.15]), 0, max([b[2] for b in xs] + [pw * 0.85]), ph)
    aligns = [p.align for p in out]
    for p in out:
        p.align = "center"                               # free space is measured on both sides
    an._compute_avail(out, rules, body, pw, ph)
    for p, a in zip(out, aligns):
        p.align = a
    out.sort(key=lambda p: (round(p.bbox[1] / 4), -p.bbox[2]))      # a row is read from the right
    for i, p in enumerate(out):
        p.id = f"p{number}-{i}"
        if HAS_ARABIC.search(p.source) or arabic_page and re.search(r"\d", p.source):
            p.translate = True                           # also a cell with only an amount or a date: ar.py writes it
        if arabic_page and _LEAD_DOT.match(p.source):
            p.source = p.source[1:] + "."
        p.source = _END_PLUS.sub(r"+\1", p.source) if arabic_page and _END_PLUS.fullmatch(p.source) else p.source
        if doubtful and re.search(r"\d", p.source):
            p.flags = [DOUBT]
        if LOST in p.source:
            p.source = p.source.replace(LOST, "")
            p.flags = p.flags + [LOST_NOTE]
    return out, skipped


def unreadable(model) -> list[int]:
    """Pages whose fonts give wrong letters: Latin letters of rare alphabets in the middle of Arabic words."""
    bad = []
    for pm in model.pages:
        text = " ".join(p.source for p in pm.paragraphs)
        arabic = len(re.findall(f"[{_LETTER}]", text))
        odd = len(re.findall(f"(?<=[{_LETTER}])[\u0180-\u05ff\u1000-\u1dff\ue000-\uf8ff\ufffd]|[\u0180-\u024f\u1000-\u1dff\ue000-\uf8ff\ufffd](?=[{_LETTER}])", text))
        if odd > max(2, 0.01 * arabic):
            bad.append(pm.number + 1)
    return bad
