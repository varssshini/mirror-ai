"""Stage 6 - Word export that looks like the PDF.

Each PDF page becomes one Word page of the same size. The cleaned page (tables,
lines, logos, stamps, scan texture - without the original text) is placed behind
the text, and every paragraph is an editable, absolutely positioned Word frame at
its original x/y with the same font size, bold/italic runs, colour, alignment and
line spacing."""
from __future__ import annotations

import io
import re
from xml.sax.saxutils import escape

import pymupdf
from docx import Document
from docx.oxml import parse_xml
from docx.shared import Emu, Pt

from .model import DocModel, retyped
from .typeset import paragraph_text, plan_paragraph

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
WP_NS = 'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
FAMILY_FONT = {"serif": "Times New Roman", "sans": "Arial", "mono": "Courier New"}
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
    rpr.append(f'<w:sz w:val="{hs}"/><w:szCs w:val="{hs}"/>')
    if script:
        rpr.append(f'<w:vertAlign w:val="{"superscript" if script == "sup" else "subscript"}"/>')
    return f'<w:r><w:rPr>{"".join(rpr)}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _frame_paragraph(p, text: str) -> str:
    plan = plan_paragraph(p, text)
    fs = plan.fs
    x = min(plan.x_first, plan.x_rest)
    width = plan.right - x
    # Word measures text slightly differently: a little slack keeps the same line breaks
    width = width * 1.02 + 1.5
    first_indent = plan.x_first - plan.x_rest
    pitch = plan.pitch if len(plan.lines) > 1 or len(p.lines) > 1 else max(plan.pitch, fs * 1.15)
    # Word puts the baseline of an 'exact' line at roughly 80 % of the line height
    y = plan.top + plan.b0 - 0.8 * pitch
    height = pitch * len(plan.lines)
    font = FAMILY_FONT.get(p.family, "Times New Roman")
    ind = ""
    if first_indent > 0.5:
        ind = f'<w:ind w:left="0" w:right="0" w:firstLine="{_tw(first_indent)}"/>'
    elif first_indent < -0.5:
        ind = f'<w:ind w:left="{_tw(-first_indent)}" w:right="0" w:hanging="{_tw(-first_indent)}"/>'
    ppr = (
        f'<w:pPr><w:framePr w:w="{_tw(width)}" w:h="{_tw(height)}" w:hRule="atLeast" w:hSpace="0" w:vSpace="0" '
        f'w:wrap="around" w:vAnchor="page" w:hAnchor="page" w:x="{_tw(x)}" w:y="{_tw(max(0, y))}"/>'
        f'<w:widowControl w:val="0"/><w:spacing w:before="0" w:after="0" w:line="{_tw(pitch)}" w:lineRule="exact"/>'
        f'{ind}<w:jc w:val="{JC.get(p.align, "left")}"/></w:pPr>'
    )
    # keep spaced French punctuation with its word (Word wraps on normal spaces)
    text = re.sub(r"([«“„¿¡])\s+", lambda m: m.group(1) + " ", text)
    text = re.sub(r"\s+([»”:;!?%])", lambda m: " " + m.group(1), text)
    runs = "".join(_run_xml(t, font, fs, b, it, p.color, sc) for t, b, it, sc in _runs(text, p.bold, p.italic))
    return f'<w:p {W_NS}>{ppr}{runs}</w:p>'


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


def export_docx(model: DocModel, clean_path: str, out_path: str, title: str = "") -> None:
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

    for idx, pm in enumerate(model.pages):
        # frames first, then the page's anchor paragraph (background + page break)
        for p in pm.paragraphs:
            if not retyped(p, pm.kind, model.retype_all):
                continue
            if p.rich is not None:
                if p.rich.get("deleted"):
                    continue
                from copy import copy
                from .rich_editor import plain
                q = copy(p)
                d = p.rich
                q.bbox = q.avail = tuple(d["box"])
                q.family, q.size, q.align = d["family"], d["size"], d["align"]
                q.pitch = d["size"] * d["spacing"]
                q.lines = []
                q.indent = 0
                body.append(parse_xml(_frame_paragraph(q, plain(d["html"]))))
                continue
            body.append(parse_xml(_frame_paragraph(p, paragraph_text(p, True))))
        pix = clean[pm.number].get_pixmap(dpi=150, alpha=False)
        img = pix.tobytes("jpeg", jpg_quality=85)
        para = doc.add_paragraph()
        pf = para.paragraph_format
        pf.space_before = pf.space_after = Pt(0)
        pf.line_spacing = Pt(1)
        _anchor_background(para.add_run(), img, pm.width, pm.height, idx)
        if idx < len(model.pages) - 1:
            br = para.add_run()
            br._r.append(parse_xml(f'<w:br {W_NS} w:type="page"/>'))
    if sect is not None:
        body.append(sect)
    doc.save(out_path)
