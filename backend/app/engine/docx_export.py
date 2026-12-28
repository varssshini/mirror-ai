"""Stage 6 - Word export that looks like the PDF.

Each PDF page becomes one Word page of the same size. The cleaned page (tables,
lines, logos, stamps, scan texture - without the original text) is placed behind
the text. The text itself is ordinary flowing Word content - NO text boxes or
frames: paragraphs are normal paragraphs whose vertical gap, left/right indent,
font size, bold/italic runs, colour, alignment and line spacing reproduce the
original position. Blocks that sit side by side (columns, table cells, label +
value) are cells of a borderless layout table, so the whole document stays
selectable, editable and reflowable."""
from __future__ import annotations

import io
import re
from html.parser import HTMLParser
from xml.sax.saxutils import escape

import pymupdf
from docx import Document
from docx.oxml import parse_xml
from docx.shared import Emu, Pt

from .model import DocModel, retyped
from .typeset import BASE14, _font, paragraph_text, plan_paragraph

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
WP_NS = 'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
FAMILY_FONT = {"serif": "Times New Roman", "sans": "Arial", "mono": "Courier New", "calibri": "Calibri",
               "inplace": "Calibri"}
SLACK_PT = 1.0          # extra width for centred / right-aligned text (their edges must stay put)
JUSTIFY_DRIFT = 4.0     # how far a justified paragraph's right edge may move to keep the PDF's line breaks
JC = {"left": "left", "center": "center", "right": "right", "justify": "both"}


def _tw(pt: float) -> int:
    return int(round(pt * 20))


def _runs(text: str, base_bold: bool, base_italic: bool):
    b = i = False
    sc = ""
    for tok in re.split(r"(</?(?:b|i|sup|sub)>)", text):
        if tok in ("<sup>", "<sub>", "</sup>", "</sub>"):
            sc = "" if tok.startswith("</") else tok[1:-1]
            continue
        if tok in ("<b>", "</b>", "<i>", "</i>"):
            on = not tok.startswith("</")
            if "b" in tok:
                b = on
            else:
                i = on
            continue
        if tok:
            yield tok, base_bold or b, base_italic or i, sc


def _run_xml(text, font, size, bold, italic, color, script="") -> str:
    rpr = [f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}" w:eastAsia="{font}"/>']
    if bold:
        rpr.append("<w:b/><w:bCs/>")
    if italic:
        rpr.append("<w:i/><w:iCs/>")
    rpr.append(f'<w:color w:val="{color:06X}"/>')
    hs = max(2, int(round(size * 2)))
    # Word only knows half-point sizes: scale the glyph width so the text is as wide as in the PDF
    wscale = int(round(100.0 * size / (hs / 2.0)))
    if wscale != 100 and 50 <= wscale <= 200:
        rpr.append(f'<w:w w:val="{wscale}"/>')
    rpr.append(f'<w:sz w:val="{hs}"/><w:szCs w:val="{hs}"/>')
    if script:
        rpr.append(f'<w:vertAlign w:val="{"superscript" if script == "sup" else "subscript"}"/>')
    return f'<w:r><w:rPr>{"".join(rpr)}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


class _Item:
    """One paragraph placed on a page, with the geometry Word needs."""

    def __init__(self, p, text: str, plan=None):
        self.p, self.text = p, text
        plan = plan or plan_paragraph(p, text)
        self.plan = plan
        self.fs = plan.fs
        self.nlines = max(1, len(plan.lines))
        self.pitch = plan.pitch if len(plan.lines) > 1 or len(p.lines) > 1 else max(plan.pitch, plan.fs * 1.15)
        # Word puts the baseline of an 'exact' line at roughly 80 % of the line height
        self.top = max(0.0, plan.top + plan.b0 - 0.8 * self.pitch)
        self.height = self.pitch * self.nlines
        self.bottom = self.top + self.height
        self.left = min(plan.x_first, plan.x_rest)
        self.right = plan.right

    def wrap_window(self):
        """(lo, hi): any right edge in [lo, hi) gives the PDF's line breaks under the typesetter's own text
        measure. lo = the widest line; hi = the first point where a line could take the next word.
        hi is None for a one-line paragraph (nothing to push to the next line)."""
        pl = self.plan
        lo, hi = 0.0, None
        for k, (line, w) in enumerate(pl.lines):
            x = pl.x_first if k == 0 else pl.x_rest
            lo = max(lo, x + w)
            if k + 1 < len(pl.lines):
                nxt = x + w + pl.space + pl.lines[k + 1][0][0][1]
                hi = nxt if hi is None else min(hi, nxt)
        return lo, hi


class _RichText(HTMLParser):
    """The editor's HTML -> the <b>/<i> mini markup the typesetter understands; '\n' marks a hard line break."""

    BLOCKS = ("p", "div", "li")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[tuple[str, bool, bool]] = []
        self.b = self.i = False       # what is currently open in self.out
        self.sc = ""                  # "sup" / "sub" while open

    def _want(self):
        return any(b for _, b, _ in self.stack), any(i for _, _, i in self.stack)

    def _script(self):
        for tag, _, _ in reversed(self.stack):
            if tag in ("sup", "sub"):
                return tag
        return ""

    def _sync(self, want_b, want_i, want_sc=""):
        if self.sc != want_sc:
            if self.sc:
                self.out.append(f"</{self.sc}>")
            if want_sc:
                self.out.append(f"<{want_sc}>")
            self.sc = want_sc
        if self.b and not want_b:
            self.out.append("</b>"); self.b = False
        if self.i and not want_i:
            self.out.append("</i>"); self.i = False
        if want_b and not self.b:
            self.out.append("<b>"); self.b = True
        if want_i and not self.i:
            self.out.append("<i>"); self.i = True

    def _nl(self):
        self._sync(False, False)
        self.out.append("\n")

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self._nl()
            return
        style = dict(attrs).get("style") or ""
        bold = tag in ("b", "strong") or bool(re.search(r"font-weight:\s*(bold|[6-9]00)", style))
        ital = tag in ("i", "em") or "font-style:italic" in style.replace(" ", "")
        if tag in self.BLOCKS and self.out and not self._at_line_start():
            self._nl()
        if tag == "li":
            self.out.append("• ")
        self.stack.append((tag, bold, ital))

    def handle_endtag(self, tag):
        for k in range(len(self.stack) - 1, -1, -1):
            if self.stack[k][0] == tag:
                del self.stack[k:]
                break
        if tag in self.BLOCKS and not self._at_line_start():
            self._nl()

    def handle_data(self, data):
        if data:
            self._sync(*self._want(), self._script())
            self.out.append(data)

    def _at_line_start(self):
        for t in reversed(self.out):
            if t in ("<b>", "</b>", "<i>", "</i>", "<sup>", "</sup>", "<sub>", "</sub>"):
                continue
            return t.endswith("\n")
        return True

    def text(self) -> str:
        self._sync(False, False)
        return "".join(self.out).rstrip("\n")


def _rich_markup(html: str) -> str:
    p = _RichText()
    p.feed(html)
    p.close()
    return p.text()


def _rich_items(p, page_h: float) -> list[_Item]:
    """An editor block as paragraphs with exactly what the PDF draws: the block's own size, line height,
    hanging/first-line indent, colour and bold/italic. The text starts at the top of its box; each hard line
    break (Enter / <br>) starts a new paragraph so it is kept in Word."""
    from copy import copy

    d = p.rich
    x0, y0, x1, y1 = d["box"]
    fs, pitch = float(d["size"]), float(d["size"]) * float(d["spacing"])
    indent = float(d.get("indent", 0) or 0)
    base = BASE14[(d["family"], bool(d["bold"]), bool(d["italic"]))]
    font = _font(base)
    # first baseline below the top of a CSS line box of height `pitch`
    b0 = (pitch - (font.ascender - font.descender) * fs) / 2 + font.ascender * fs
    items: list[_Item] = []
    y = y0
    for k, chunk in enumerate(_rich_markup(d["html"]).split("\n")):
        if not chunk.strip():
            y += pitch
            continue
        q = copy(p)
        left = x0 if (k == 0 or indent >= 0) else x0 - indent     # after a line break only the hanging block indent stays
        q.bbox = (left, y, x1, max(y1, y + pitch))
        q.avail = (left, y, x1, max(page_h, y + pitch))
        q.family, q.size, q.align, q.pitch = d["family"], fs, d["align"], pitch
        q.bold, q.italic, q.color = bool(d["bold"]), bool(d["italic"]), d["color"]
        q.indent = indent if k == 0 else 0.0
        q.lines = [{"baseline": y + b0}, {"baseline": y + b0 + pitch}]   # two entries: tells the planner the pitch is real
        it = _Item(q, chunk)
        items.append(it)
        y += it.nlines * it.pitch
    return items


def _plan_like_pdf(p, text: str, pm, advanced_pair: bool, planner=None):
    """The plan the PDF was typeset with: advanced language pairs use dutch_layout (Turkish its own, tr_layout), the
    rest plan_paragraph. Word must start from the same lines, size and pitch as the PDF or its layout drifts from it."""
    if p.family == "inplace" and p.fit.get("placed"):    # digital Arabic -> English only
        from .ar_inplace import word_plan
        return word_plan(p)
    if p.family == "calibri":
        from .house_style import plan as house_plan
        return house_plan(p, text, pm)
    if advanced_pair:
        from .dutch_layout import plan as dutch_plan
        try:
            return (planner or dutch_plan)(p, text, pm)
        except ValueError:
            pass            # the PDF refuses such a block; Word still gets a best-effort plan
    return plan_paragraph(p, text)


def _flow_paragraph(it: _Item, before: float, cont_left: float, cont_right: float) -> str:
    """An ordinary Word paragraph (no frame) inside a container spanning cont_left..cont_right (pt)."""
    if it.p.family == "arabic":
        from .ar_layout import word_paragraph
        return word_paragraph(it, before, cont_left, cont_right)
    p, plan = it.p, it.plan
    left, right = it.left, it.right
    # Word measures text a little differently from the typesetter, so the right edge is not simply the PDF's:
    # it is put in the middle of the range that yields the same line breaks, which tolerates the most error.
    if p.align == "right":
        left -= SLACK_PT
    elif p.align == "center":
        left -= SLACK_PT / 2
        right += SLACK_PT / 2
    elif it.plan.lines:
        lo, hi = it.wrap_window()
        if hi is None:                              # one line: just make sure it never wraps
            target = max(right, lo + 0.02 * (lo - left) + 2.0)
        elif hi - lo > 0.5:
            target = (lo + hi) / 2
        else:
            target = right
        if p.align == "justify":                    # justified lines are stretched to the right edge: keep it close
            target = min(max(target, right - JUSTIFY_DRIFT), right + JUSTIFY_DRIFT)
        right = max(right, target) if hi is None else target
    left, right = max(left, cont_left), min(right, cont_right)
    ind_left = left - cont_left
    first = plan.x_first - plan.x_rest
    ind_right = cont_right - right
    attrs = f'w:left="{_tw(ind_left + max(0.0, -first))}" w:right="{_tw(ind_right)}"'
    if first > 0.5:
        attrs += f' w:firstLine="{_tw(first)}"'
    elif first < -0.5:
        attrs += f' w:hanging="{_tw(-first)}"'
    ppr = (
        f'<w:pPr><w:widowControl w:val="0"/>'
        f'<w:spacing w:before="{_tw(max(0.0, before))}" w:after="0" w:line="{_tw(it.pitch)}" w:lineRule="exact"/>'
        f'<w:ind {attrs}/><w:jc w:val="{JC.get(p.align, "left")}"/></w:pPr>'
    )
    font = FAMILY_FONT.get(p.family, "Times New Roman")
    # keep spaced French punctuation with its word (Word wraps on normal spaces)
    text = re.sub(r"([«“„¿¡])\s+", lambda m: m.group(1) + "\u00a0", it.text)
    text = re.sub(r"\s+([»”:;!?%])", lambda m: "\u00a0" + m.group(1), text)
    runs = "".join(_run_xml(t, font, it.fs, b, i, p.color, sc) for t, b, i, sc in _runs(text, p.bold, p.italic))
    return f'<w:p {W_NS}>{ppr}{runs}</w:p>'


def _spacer(height: float) -> str:
    """An empty paragraph of an exact height: vertical gap before a table, or a separator between tables."""
    h = min(max(height, 1.0), 1500.0)
    return (f'<w:p {W_NS}><w:pPr><w:spacing w:before="0" w:after="0" w:line="{_tw(h)}" w:lineRule="exact"/>'
            f'<w:rPr><w:sz w:val="2"/><w:szCs w:val="2"/></w:rPr></w:pPr></w:p>'), h


def _bands(items: list[_Item]) -> list[list[_Item]]:
    """Group paragraphs whose vertical extents overlap: those sit side by side on the page."""
    bands: list[list[_Item]] = []
    top = bottom = 0.0
    for it in sorted(items, key=lambda i: (i.top, i.left)):
        if bands:
            overlap = min(it.bottom, bottom) - max(it.top, top)
            if overlap > 0.3 * it.height:
                bands[-1].append(it)
                bottom = max(bottom, it.bottom)
                continue
        bands.append([it])
        top, bottom = it.top, it.bottom
    return bands


def _columns(band: list[_Item]) -> list[list[_Item]]:
    """Split a band into horizontal columns (groups whose x-ranges overlap)."""
    cols: list[list[_Item]] = []
    col_right = 0.0
    for it in sorted(band, key=lambda i: (i.left, i.top)):
        if cols and it.left < col_right - 1.0:
            cols[-1].append(it)
            col_right = max(col_right, it.right)
        else:
            cols.append([it])
            col_right = it.right
    for c in cols:
        c.sort(key=lambda i: i.top)
    return cols


def _stack(items: list[_Item], origin: float, cont_left: float, cont_right: float) -> tuple[list[str], float]:
    """Paragraphs one under the other, gaps from their original y. Returns (xml, bottom y reached)."""
    out, cursor = [], origin
    for it in items:
        before = max(0.0, it.top - cursor)
        out.append(_flow_paragraph(it, before, cont_left, cont_right))
        cursor += before + it.height
    return out, cursor


def _layout_table(cols: list[list[_Item]], top: float, page_w: float) -> tuple[str, float]:
    """A borderless table: one cell per column. Returns (xml, row height)."""
    starts = [min(i.left for i in c) for c in cols]
    ends = starts[1:] + [min(page_w, max(i.right for c in cols for i in c) + 3.0)]
    ends[-1] = max(ends[-1], starts[-1] + 5.0)
    cells, heights = [], []
    for c, x0, x1 in zip(cols, starts, ends):
        paras, bottom = _stack(c, top, x0, x1)
        heights.append(bottom - top)
        cells.append((x0, x1, paras))
    row_h = max(heights)
    grid = "".join(f'<w:gridCol w:w="{_tw(x1 - x0)}"/>' for x0, x1, _ in cells)
    tcs = "".join(
        f'<w:tc><w:tcPr><w:tcW w:w="{_tw(x1 - x0)}" w:type="dxa"/></w:tcPr>{"".join(paras)}</w:tc>'
        for x0, x1, paras in cells
    )
    total = sum(x1 - x0 for x0, x1, _ in cells)
    xml = (
        f'<w:tbl {W_NS}><w:tblPr><w:tblW w:w="{_tw(total)}" w:type="dxa"/><w:tblInd w:w="{_tw(starts[0])}" w:type="dxa"/>'
        f'<w:tblLayout w:type="fixed"/>'
        f'<w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="0" w:type="dxa"/>'
        f'<w:bottom w:w="0" w:type="dxa"/><w:right w:w="0" w:type="dxa"/></w:tblCellMar></w:tblPr>'
        f'<w:tblGrid>{grid}</w:tblGrid>'
        f'<w:tr><w:trPr><w:cantSplit/><w:trHeight w:val="{_tw(row_h)}" w:hRule="atLeast"/></w:trPr>{tcs}</w:tr></w:tbl>'
    )
    return xml, row_h


def _page_flow(items: list[_Item], start: float, page_w: float) -> list[str]:
    """The page's text as normal Word content, starting at y = start (below the background anchor)."""
    out: list[str] = []
    cursor = start
    prev_table = False
    for band in _bands(items):
        cols = _columns(band)
        top = min(i.top for i in band)
        if len(cols) == 1:
            xml, cursor = _stack(cols[0], cursor, 0.0, page_w)
            out.extend(xml)
            prev_table = False
            continue
        gap = top - cursor
        if gap > 0.5 or prev_table:
            sp, h = _spacer(gap)
            out.append(sp)
            cursor += h
        tbl, row_h = _layout_table(cols, cursor, page_w)
        out.append(tbl)
        cursor += row_h
        prev_table = True
    if prev_table:
        sp, h = _spacer(1.0)    # Word needs a paragraph after a table
        out.append(sp)
    return out


def _anchor_background(run, image_bytes: bytes, width_pt: float, height_pt: float, idx: int) -> None:
    run.add_picture(io.BytesIO(image_bytes), width=Emu(int(width_pt * 12700)), height=Emu(int(height_pt * 12700)))
    inline = run._r.xpath(".//wp:inline")[0]
    graphic = inline.xpath("./a:graphic")[0]
    from lxml import etree
    graphic_xml = etree.tostring(graphic).decode()
    cx, cy = int(width_pt * 12700), int(height_pt * 12700)
    anchor = parse_xml(
        f'<wp:anchor {WP_NS} distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="0" '
        f'behindDoc="1" locked="1" layoutInCell="1" allowOverlap="1">'
        f'<wp:simplePos x="0" y="0"/>'
        f'<wp:positionH relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionH>'
        f'<wp:positionV relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionV>'
        f'<wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
        f'<wp:docPr id="{1000 + idx}" name="Page background {idx + 1}"/><wp:cNvGraphicFramePr/>'
        f'{graphic_xml}</wp:anchor>'
    )
    inline.getparent().replace(inline, anchor)


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _end_section(body, width: float, height: float) -> None:
    """Close the page's section (next page) in the page's last paragraph, with the page's own size."""
    last = body[-1]
    if not last.tag.endswith("}p"):
        last = parse_xml(_spacer(1.0)[0])
        body.append(last)
    ppr = last.find(f"{W}pPr")
    if ppr is None:
        ppr = parse_xml(f"<w:pPr {W_NS}/>")
        last.insert(0, ppr)
    ppr.append(parse_xml(
        f'<w:sectPr {W_NS}><w:pgSz w:w="{_tw(width)}" w:h="{_tw(height)}"/>'
        f'<w:pgMar w:top="0" w:right="0" w:bottom="0" w:left="0" w:header="0" w:footer="0" w:gutter="0"/>'
        f'<w:cols w:space="720"/><w:docGrid w:linePitch="360"/></w:sectPr>'))


def _background(page, cached: Path | None, fresh: Path | None) -> bytes:
    """The cleaned page as a picture. Making it is the slowest part of the Word file, so an unchanged one is reused."""
    if cached and cached.exists():
        return cached.read_bytes()
    img = page.get_pixmap(dpi=150, alpha=False).tobytes("jpeg", jpg_quality=85)
    if fresh:
        fresh.write_bytes(img)
    return img


def export_docx(model: DocModel, clean_path: str, out_path: str, title: str = "",
                cached: Path | None = None, fresh: Path | None = None) -> None:
    """cached: folder with page pictures that still match clean_path; fresh: folder where new ones are written."""
    from ..languages.features import advanced
    advanced_pair = advanced(model.source_lang, model.target_lang)
    from .tr_layout import planner_for
    pdf_planner = planner_for(model)
    clean = pymupdf.open(clean_path)
    doc = Document()
    body = doc.element.body
    for el in list(body):
        if el.tag.endswith("}p"):
            body.remove(el)
    first = model.pages[0]
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Emu(int(first.width * 12700)), Emu(int(first.height * 12700))
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, side, Emu(0))
    sec.header_distance = sec.footer_distance = Emu(0)
    if title:
        doc.core_properties.title = title

    sect = body.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}sectPr")
    if sect is not None:
        body.remove(sect)  # re-added at the end so every page's content precedes it
    # Scans often have pages of slightly different sizes. Word takes one page size per section, so when the
    # sizes differ every page gets its own section; text indents are measured against the page's own width.
    mixed = any(abs(pm.width - first.width) > 0.5 or abs(pm.height - first.height) > 0.5 for pm in model.pages)

    for idx, pm in enumerate(model.pages):
        # the page's anchor paragraph first (background picture, page break), then the text as flowing content
        name = f"{pm.number}.jpg"
        img = _background(clean[pm.number], cached and cached / name, fresh and fresh / name)
        para = doc.add_paragraph()
        pf = para.paragraph_format
        pf.space_before = pf.space_after = Pt(0)
        pf.line_spacing = Pt(1)
        if idx > 0 and not mixed:         # with per-page sections the section break already starts the page
            pf.page_break_before = True
        _anchor_background(para.add_run(), img, pm.width, pm.height, idx)

        items: list[_Item] = []
        arabic = any(p.family == "arabic" for p in pm.paragraphs)
        if arabic:                        # into Arabic: the places the PDF was drawn with
            from .ar_layout import word_items
            items = word_items(model, pm, _Item)
        for p in [] if arabic else pm.paragraphs:
            if not retyped(p, pm.kind, model.retype_all):
                continue
            if p.rich is not None:
                if p.rich.get("deleted"):
                    continue
                items.extend(_rich_items(p, pm.height))
                continue
            text = paragraph_text(p, True)
            items.append(_Item(p, text, _plan_like_pdf(p, text, pm, advanced_pair, pdf_planner)))
        for xml in _page_flow(items, 1.0, pm.width):
            body.append(parse_xml(xml))
        if mixed and idx < len(model.pages) - 1:
            _end_section(body, pm.width, pm.height)
    if sect is not None:
        if mixed:
            last = model.pages[-1]
            pg = sect.find(f"{W}pgSz")
            pg.set(f"{W}w", str(_tw(last.width)))
            pg.set(f"{W}h", str(_tw(last.height)))
        body.append(sect)
    doc.save(out_path)
