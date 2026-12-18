"""Stage 0 - remove watermarks from a working copy of the PDF (the uploaded file is never modified).

Digital PDFs: the page content streams are parsed and the watermark objects are DELETED from them
(not painted over), so no hidden text, image or transparency group is left behind:
  * marked-content watermarks (/Artifact /Subtype /Watermark, optional-content layers named "Watermark")
  * text blocks that are rotated off-axis, or large and light/transparent, or tiled
  * images that are large and transparent, or rotated and transparent, or large and pale
  * Form XObjects whose painted content is only watermark (also when shared by every page)
  * Watermark annotations and transparent rotated stamps
Scanned pages: a flat light tone that forms large text-like shapes is detected from the histogram and
replaced by the local paper colour; OCR words that sat only on the removed shapes are deleted from the text layer.

Kept on purpose: printed text, logos, opaque stamps, signature lines, table rules, photographs.
Doubtful objects are left in place and reported, never guessed.
"""
from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field

import cv2
import numpy as np
import pymupdf

log = logging.getLogger("watermark")

# --------------------------------------------------------------------------- content stream lexer
_WS = b"\x00\t\n\x0c\r "
_DELIM = b"()<>[]{}/%"
_NUM = re.compile(rb"^[+-]?(?:\d+\.?\d*|\.\d+)$")


def tokens(data: bytes):
    """Yield (kind, value, start, end). kinds: num name str hex op aopen aclose dopen dclose."""
    i, n = 0, len(data)
    while i < n:
        c = data[i]
        if c in _WS:
            i += 1
            continue
        s = i
        if c == 0x25:  # % comment
            while i < n and data[i] not in b"\r\n":
                i += 1
            continue
        if c == 0x28:  # ( string )
            depth, i = 1, i + 1
            while i < n and depth:
                ch = data[i]
                if ch == 0x5C:
                    i += 2
                    continue
                depth += (ch == 0x28) - (ch == 0x29)
                i += 1
            yield "str", data[s:i], s, i
            continue
        if c == 0x3C:
            if data[i + 1:i + 2] == b"<":
                yield "dopen", b"<<", s, i + 2
                i += 2
                continue
            j = data.find(b">", i)
            i = n if j < 0 else j + 1
            yield "hex", data[s:i], s, i
            continue
        if c == 0x3E:
            if data[i + 1:i + 2] == b">":
                yield "dclose", b">>", s, i + 2
                i += 2
            else:
                i += 1
            continue
        if c == 0x5B:
            yield "aopen", b"[", s, i + 1
            i += 1
            continue
        if c == 0x5D:
            yield "aclose", b"]", s, i + 1
            i += 1
            continue
        if c in b"{}":
            i += 1
            continue
        if c == 0x2F:
            i += 1
            while i < n and data[i] not in _WS and data[i] not in _DELIM:
                i += 1
            yield "name", data[s:i], s, i
            continue
        while i < n and data[i] not in _WS and data[i] not in _DELIM:
            i += 1
        w = data[s:i]
        if _NUM.match(w):
            yield "num", w, s, i
        else:
            if w == b"BI":  # inline image: skip its binary data
                m = re.compile(rb"\sID\s").search(data, i)
                e = re.compile(rb"\sEI(?=[\s]|$)").search(data, m.end() if m else i)
                i = e.end() if e else n
                yield "op", b"BI", s, i
                continue
            yield "op", w, s, i


# --------------------------------------------------------------------------- matrices
def mul(m, n):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + b * C, a * B + b * D, c * A + d * C, c * B + d * D, e * A + f * C + E, e * B + f * D + F)


IDENT = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _angle(m) -> float:
    return math.degrees(math.atan2(m[1], m[0]))


def _off_axis(deg: float) -> float:
    d = deg % 90
    return min(d, 90 - d)


def _lum(rgb):
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


# --------------------------------------------------------------------------- PDF object helpers
def _parse_dict(toks, i):
    """Parse tokens after a 'dopen' at index i-1 -> (dict name -> list of tokens, next index)."""
    out, depth = {}, 1
    key, cur = None, []

    def flush():
        nonlocal key, cur
        if key is not None:
            out[key] = cur
        key, cur = None, []

    while i < len(toks) and depth:
        k, v = toks[i][0], toks[i][1]
        if k == "dopen":
            depth += 1
            cur.append(toks[i])
        elif k == "dclose":
            depth -= 1
            if depth:
                cur.append(toks[i])
        elif depth == 1 and k == "name" and key is None:
            key = v.decode("latin-1").lstrip("/")
        elif depth == 1 and k == "name" and key is not None and cur:
            flush()
            key = v.decode("latin-1").lstrip("/")
        else:
            cur.append(toks[i])
        i += 1
    flush()
    return out, i


def _value_xref(vtoks):
    if len(vtoks) >= 3 and vtoks[0][0] == "num" and vtoks[2][1] == b"R":
        return int(float(vtoks[0][1]))
    return None


class Res:
    """Resources of a page or a form: resolves /ExtGState, /XObject, /Properties names."""

    def __init__(self, doc, owner_xref):
        self.doc, self.cache = doc, {}
        self.owner = self._find(owner_xref)

    def _find(self, xref):
        seen = 0
        while xref and seen < 20:
            t, v = self.doc.xref_get_key(xref, "Resources")
            if t == "xref":
                return ("x", int(v.split()[0]))
            if t == "dict":
                return ("i", v)
            t, v = self.doc.xref_get_key(xref, "Parent")
            xref = int(v.split()[0]) if t == "xref" else 0
            seen += 1
        return None

    def category(self, cat):
        if cat in self.cache:
            return self.cache[cat]
        out = {}
        if self.owner:
            kind, val = self.owner
            if kind == "x":
                t, v = self.doc.xref_get_key(val, cat)
            else:
                toks = list(tokens(val.encode("latin-1", "ignore")))
                t, v = "null", ""
                d, _ = _parse_dict(toks, 1)
                if cat in d:
                    vt = d[cat]
                    xr = _value_xref(vt)
                    if xr is not None:
                        t, v = "xref", f"{xr} 0 R"
                    else:
                        t, v = "dict", val[vt[0][2]:vt[-1][3]] if vt else ""
            if t == "xref":
                n = int(v.split()[0])
                for k in self.doc.xref_get_keys(n):
                    out[k] = self.doc.xref_get_key(n, k)[1]
            elif t == "dict" and v:
                toks = list(tokens(v.encode("latin-1", "ignore")))
                d, _ = _parse_dict(toks, 1)
                for k, vt in d.items():
                    xr = _value_xref(vt)
                    out[k] = f"{xr} 0 R" if xr is not None else v.encode("latin-1", "ignore")[vt[0][2]:vt[-1][3]].decode("latin-1") if vt else ""
        self.cache[cat] = out
        return out

    def xref_of(self, cat, name):
        v = self.category(cat).get(name)
        if v and re.match(r"^\d+ 0 R$", v.strip()):
            return int(v.split()[0])
        return None

    def alpha(self, name):
        """-> (fill alpha, stroke alpha) of an ExtGState."""
        v = self.category("ExtGState").get(name)
        if not v:
            return None, None
        if re.match(r"^\d+ 0 R$", v.strip()):
            n = int(v.split()[0])
            ca = self.doc.xref_get_key(n, "ca")[1]
            CA = self.doc.xref_get_key(n, "CA")[1]
        else:
            ca = (re.search(r"/ca\s+([\d.]+)", v) or [None, "null"])[1]
            CA = (re.search(r"/CA\s+([\d.]+)", v) or [None, "null"])[1]

        def f(x):
            try:
                return float(x)
            except (TypeError, ValueError):
                return None
        return f(ca), f(CA)


_WM_NAME = re.compile(r"water\s*-?mark", re.I)


def _ocg_is_watermark(doc, xref) -> bool:
    t, v = doc.xref_get_key(xref, "Name")
    return bool(v and _WM_NAME.search(v))


# --------------------------------------------------------------------------- scan one content stream
@dataclass
class Found:
    kind: str                 # text | image | tagged | form
    start: int
    end: int
    detail: str = ""
    bbox: tuple | None = None
    wm: bool = True


@dataclass
class State:
    ctm: tuple = IDENT
    fill: float = 0.0          # luminance 0..1
    stroke: float = 0.0
    ca: float = 1.0
    CA: float = 1.0


class Scanner:
    def __init__(self, doc, page, report, forms):
        self.doc, self.page, self.report, self.forms = doc, page, report, forms
        self.pw, self.ph = page.rect.width, page.rect.height
        self.rot = page.rotation
        self.tm_page = page.transformation_matrix

    # -- classification ---------------------------------------------------
    def _text_is_wm(self, f):
        size, ang, text, st, mode = f["size"], f["angle"], f["text"], f["state"], f["mode"]
        if mode == 3 or len(text.strip()) < 3:                 # invisible OCR layer / tiny marks
            return False
        disp = ang - self.rot
        off = _off_axis(disp)
        alpha = st.CA if mode == 1 else st.ca
        lum = st.stroke if mode == 1 else st.fill
        min_side = min(self.pw, self.ph)
        big = size >= max(24.0, 0.04 * min_side)
        extent = len(text) * size * 0.45
        if off >= 12 and size >= 18 and extent >= 0.25 * min_side:
            return True                                        # diagonal text
        if alpha <= 0.7 and big:
            return True                                        # large transparent text
        if 0.70 <= lum < 0.97 and big:
            return True                                        # large pale text (white-on-dark titles excluded)
        return False

    def _image_is_wm(self, f):
        st = f["state"]
        frac = f["area"] / (self.pw * self.ph)
        off = _off_axis(_angle(f["ctm"]) - self.rot)
        if frac >= 0.06 and st.ca <= 0.7:
            return True
        if frac >= 0.04 and off >= 12 and (st.ca < 1 or f["smask"]):
            return True
        if 0.10 <= frac < 0.85 and f["pale"]:
            return True
        if frac >= 0.08 and f["semi"]:
            return True                                        # picture whose own soft mask is semi-transparent
        return False

    def _image_info(self, xref):
        t, v = self.doc.xref_get_key(xref, "SMask")
        smask = t != "null"
        pale = semi = False
        try:
            if smask and t == "xref":
                sm = pymupdf.Pixmap(self.doc, int(v.split()[0]))
                a = np.frombuffer(sm.samples, np.uint8).reshape(sm.height, sm.width, sm.n)[::4, ::4, 0]
                vis = a[a > 8]
                semi = bool(vis.size >= 0.01 * a.size and np.median(vis) <= 190 and vis.max() <= 220)
        except Exception:  # noqa: BLE001
            pass
        try:
            pix = pymupdf.Pixmap(self.doc, xref)
            if pix.alpha or (pix.colorspace and pix.colorspace.n > 3):
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)[::6, ::6]
            g = arr.mean(axis=2) / 255.0 if arr.shape[2] >= 3 else arr[..., 0] / 255.0
            pale = g.mean() >= 0.88 and np.percentile(g, 1) >= 0.6 and (g < 0.985).mean() >= 0.01
        except Exception:  # noqa: BLE001
            pass
        return smask, pale, semi

    def _bbox(self, ctm, w, h):
        pts = [pymupdf.Point(*p) * pymupdf.Matrix(*self.tm_page) for p in
               [(x * ctm[0] + y * ctm[2] + ctm[4], x * ctm[1] + y * ctm[3] + ctm[5])
                for x, y in ((0, 0), (w, 0), (0, h), (w, h))]]
        return (min(p.x for p in pts), min(p.y for p in pts), max(p.x for p in pts), max(p.y for p in pts))

    # -- main loop --------------------------------------------------------
    def scan(self, data, res, ctm0, xref, depth=0):
        """-> (list[Found], stats). stats: non-watermark paint counts, for the 'whole form is watermark' decision."""
        found: list[Found] = []
        stats = {"text": 0, "image": 0, "wm": 0, "other_paint": 0}
        st, stack = State(ctm=ctm0), []
        mc = []                                                # marked content stack (is_wm, start)
        operands: list = []
        toks = list(tokens(data))
        in_bt, tm, tlm, fsize, mode, lead = False, IDENT, IDENT, 10.0, 0, 0.0
        blk = None
        i = 0
        while i < len(toks):
            kind, val, s, e = toks[i]
            i += 1
            if kind in ("num", "name", "str", "hex"):
                operands.append((kind, val, s, e))
                continue
            if kind in ("aopen", "dopen"):
                close = "aclose" if kind == "aopen" else "dclose"
                depth_, sub = 1, [toks[i - 1]]
                while i < len(toks) and depth_:
                    k2 = toks[i][0]
                    depth_ += (k2 == kind) - (k2 == close)
                    sub.append(toks[i])
                    i += 1
                operands.append(("dict" if kind == "dopen" else "array", sub, s, sub[-1][3]))
                continue
            if kind != "op":
                continue
            op = val
            nums = [float(o[1]) for o in operands if o[0] == "num"]
            start_of_ops = operands[0][2] if operands else s
            # ---- graphics state
            if op == b"q":
                stack.append(State(st.ctm, st.fill, st.stroke, st.ca, st.CA))
            elif op == b"Q":
                if stack:
                    st = stack.pop()
            elif op == b"cm" and len(nums) == 6:
                st.ctm = mul(tuple(nums), st.ctm)
            elif op == b"gs" and operands and operands[-1][0] == "name":
                a, A = res.alpha(operands[-1][1][1:].decode("latin-1"))
                if a is not None:
                    st.ca = a
                if A is not None:
                    st.CA = A
            elif op in (b"g", b"rg", b"k", b"sc", b"scn") and nums:
                n = len(nums)
                if n == 1:
                    c = nums[0]
                elif n == 3:
                    c = _lum(nums)
                elif n == 4:
                    k_ = nums[3]
                    c = _lum(((1 - nums[0]) * (1 - k_), (1 - nums[1]) * (1 - k_), (1 - nums[2]) * (1 - k_)))
                else:
                    c = st.fill
                st.fill = c
            elif op in (b"G", b"RG", b"K", b"SC", b"SCN") and nums:
                n = len(nums)
                st.stroke = nums[0] if n == 1 else _lum(nums) if n == 3 else st.stroke
            # ---- marked content
            elif op in (b"BDC", b"BMC"):
                is_wm = False
                if op == b"BDC" and len(operands) >= 2:
                    tag = operands[0][1]
                    prop = operands[1]
                    if prop[0] == "dict":
                        flat = b" ".join(t[1] for t in prop[1] if isinstance(t[1], bytes))
                        is_wm = bool(re.search(rb"/Subtype\s*/Watermark", flat))
                    elif prop[0] == "name" and tag == b"/OC":
                        xr = res.xref_of("Properties", prop[1][1:].decode("latin-1"))
                        is_wm = bool(xr and _ocg_is_watermark(self.doc, xr))
                mc.append((is_wm, start_of_ops))
            elif op == b"EMC":
                if mc:
                    is_wm, st0 = mc.pop()
                    if is_wm:
                        found.append(Found("tagged", st0, e, "marked as watermark"))
                        stats["wm"] += 1
            # ---- text
            elif op == b"BT":
                in_bt, tm = True, IDENT
                tlm = IDENT
                blk = {"start": s, "first": None, "text": "", "state": st, "mode": mode}
            elif op == b"ET" and in_bt:
                in_bt = False
                if blk and blk["first"] is not None:
                    f = dict(blk["first"], text=blk["text"], state=blk["st_snapshot"], mode=blk["mode_snapshot"])
                    wm = self._text_is_wm(f)
                    found.append(Found("text", blk["start"], e, blk["text"].strip()[:60],
                                       self._bbox(f["trm"], 1, 1), wm))
                    if wm:
                        stats["wm"] += 1
                    elif blk["mode_snapshot"] != 3:
                        stats["text"] += 1
                blk = None
            elif in_bt and op == b"Tf" and nums:
                fsize = nums[-1]
            elif in_bt and op == b"Tr" and nums:
                mode = int(nums[-1])
            elif in_bt and op == b"TL" and nums:
                lead = nums[-1]
            elif in_bt and op == b"Tm" and len(nums) == 6:
                tm = tlm = tuple(nums)
            elif in_bt and op in (b"Td", b"TD") and len(nums) >= 2:
                tlm = mul((1, 0, 0, 1, nums[-2], nums[-1]), tlm)
                tm = tlm
                if op == b"TD":
                    lead = -nums[-1]
            elif in_bt and op == b"T*":
                tlm = mul((1, 0, 0, 1, 0, -lead), tlm)
                tm = tlm
            elif in_bt and op in (b"Tj", b"TJ", b"'", b'"'):
                if op in (b"'", b'"'):
                    tlm = mul((1, 0, 0, 1, 0, -lead), tlm)
                    tm = tlm
                txt = _shown_text(operands)
                trm = mul(tm, st.ctm)
                if blk is not None:
                    if blk["first"] is None:
                        blk["first"] = {"size": abs(fsize) * math.hypot(trm[0], trm[1]), "angle": _angle(trm), "trm": trm}
                        blk["st_snapshot"] = State(st.ctm, st.fill, st.stroke, st.ca, st.CA)
                        blk["mode_snapshot"] = mode
                    blk["text"] += txt
            # ---- XObjects
            elif op == b"Do" and operands and operands[-1][0] == "name":
                name = operands[-1][1][1:].decode("latin-1")
                xr = res.xref_of("XObject", name)
                if xr:
                    self._do(xr, st, start_of_ops, e, found, stats, depth)
            elif op in (b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*", b"sh"):
                stats["other_paint"] += 1
            operands = [] if op not in (b"BDC",) else []
        return found, stats

    def _do(self, xr, st, start, end, found, stats, depth):
        doc = self.doc
        sub = doc.xref_get_key(xr, "Subtype")[1]
        oc = doc.xref_get_key(xr, "OC")
        if oc[0] == "xref" and _ocg_is_watermark(doc, int(oc[1].split()[0])):
            found.append(Found("form", start, end, "watermark layer"))
            stats["wm"] += 1
            return
        if sub == "/Image":
            w = float(doc.xref_get_key(xr, "Width")[1] or 0)
            h = float(doc.xref_get_key(xr, "Height")[1] or 0)
            ctm = st.ctm
            bb = self._bbox(ctm, 1, 1)
            area = abs(ctm[0] * ctm[3] - ctm[1] * ctm[2])
            # area in page units: transform unit square into page points
            area = (bb[2] - bb[0]) * (bb[3] - bb[1]) if _off_axis(_angle(ctm)) < 1 else abs(ctm[0] * ctm[3] - ctm[1] * ctm[2])
            smask, pale, semi = self._image_info(xr) if area / (self.pw * self.ph) >= 0.04 else (False, False, False)
            f = {"state": st, "ctm": ctm, "area": area, "smask": smask, "pale": pale, "semi": semi}
            wm = self._image_is_wm(f)
            found.append(Found("image", start, end, f"image {w:.0f}x{h:.0f}", bb, wm))
            if wm:
                stats["wm"] += 1
            else:
                stats["image"] += 1
        elif sub == "/Form" and depth < 4:
            if xr in self.forms:                                # shared form: decision already made
                if self.forms[xr] == "all":
                    found.append(Found("form", start, end, "watermark form"))
                    stats["wm"] += 1
                else:
                    stats["text"] += 1
                return
            data = doc.xref_stream(xr) or b""
            mt = doc.xref_get_key(xr, "Matrix")[1]
            try:
                m = tuple(float(x) for x in mt.strip("[] ").split()) if mt and mt != "null" else IDENT
                m = m if len(m) == 6 else IDENT
            except ValueError:
                m = IDENT
            res2 = Res(doc, xr)
            if res2.owner is None:
                res2 = Res(doc, self.page.xref)
            inner, istats = self.scan(data, res2, mul(m, st.ctm), xr, depth + 1)
            inner_wm = [f for f in inner if f.wm and f.kind != "form"] or [f for f in inner if f.kind in ("tagged", "form")]
            if inner_wm and istats["text"] == 0 and istats["image"] == 0 and istats["other_paint"] <= 3:
                self.forms[xr] = "all"
                found.append(Found("form", start, end, "watermark form: " + (inner_wm[0].detail or "")))
                stats["wm"] += 1
            else:
                self.forms[xr] = "partial"
                if inner_wm:
                    self.report.append(("form_inner", xr, data, inner))
                stats["text"] += 1


def _shown_text(operands) -> str:
    out = []
    for kind, val, *_ in operands:
        if kind == "str":
            out.append(_decode(val))
        elif kind == "hex":
            h = re.sub(rb"[^0-9A-Fa-f]", b"", val)
            try:
                raw = bytes.fromhex(h.decode() + ("0" if len(h) % 2 else ""))
                out.append(raw.decode("latin-1") if b"\x00" not in raw else "".join(chr(b) for b in raw[1::2]))
            except ValueError:
                pass
        elif kind == "array":
            for t in val:
                if t[0] == "str":
                    out.append(_decode(t[1]))
    return "".join(out)


def _decode(b: bytes) -> str:
    b = b[1:-1]
    b = re.sub(rb"\\([nrtbf()\\])", lambda m: {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}.get(m.group(1), m.group(1)), b)
    b = re.sub(rb"\\([0-7]{1,3})", lambda m: bytes([int(m.group(1), 8) & 255]), b)
    return b.decode("latin-1")


def _merge(ranges):
    out = []
    for a, b in sorted(ranges):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _cut(data: bytes, ranges) -> bytes:
    for a, b in reversed(_merge(ranges)):
        data = data[:a] + b"\n" + data[b:]
    return data


# --------------------------------------------------------------------------- digital pages
def _tile_filter(found: list[Found]) -> None:
    """The same short text repeated >= 3 times on a page, off-axis or pale: a tiled watermark."""
    groups: dict[str, list[Found]] = {}
    for f in found:
        if f.kind == "text" and not f.wm and len(f.detail) >= 3:
            groups.setdefault(f.detail.casefold(), []).append(f)
    for key, fs in groups.items():
        if len(fs) >= 4 and len({round(f.bbox[0] / 20) for f in fs if f.bbox}) >= 3 and len({round(f.bbox[1] / 20) for f in fs if f.bbox}) >= 2:
            for f in fs:
                f.wm = True


def clean_digital_page(doc, page, forms, notes) -> list[dict]:
    """Delete watermark objects from the content of one page. Returns report rows."""
    rows = []
    try:
        page.clean_contents(sanitize=True)
    except Exception:  # noqa: BLE001
        log.exception("clean_contents failed on page %s", page.number + 1)
    xrefs = page.get_contents()
    if not xrefs:
        return rows
    xref = xrefs[0]
    data = doc.xref_stream(xref) or b""
    scanner = Scanner(doc, page, notes, forms)
    res = Res(doc, page.xref)
    found, _ = scanner.scan(data, res, IDENT, xref)
    _tile_filter(found)
    cuts = [(f.start, f.end) for f in found if f.wm]
    for f in found:
        if f.wm:
            rows.append({"page": page.number + 1, "kind": f.kind, "detail": f.detail})
    if cuts:
        doc.update_stream(xref, _cut(data, cuts))
    return rows


def _apply_form_edits(doc, notes):
    for item in notes:
        if item[0] != "form_inner":
            continue
        _, xr, data, inner = item
        cuts = [(f.start, f.end) for f in inner if f.wm]
        if cuts:
            doc.update_stream(xr, _cut(data, cuts))


def remove_annotations(page) -> list[dict]:
    rows = []
    for a in list(page.annots() or []):
        name = a.type[1]
        info = a.info or {}
        r = a.rect
        frac = (r.width * r.height) / (page.rect.width * page.rect.height)
        transparent = (a.opacity if a.opacity is not None else 1) <= 0.7
        if name == "Watermark" or (name in ("Stamp", "FreeText") and transparent and frac >= 0.04) \
                or _WM_NAME.search(str(info.get("subject", "")) + str(info.get("title", ""))):
            rows.append({"page": page.number + 1, "kind": "annotation", "detail": name})
            page.delete_annot(a)
    return rows


# --------------------------------------------------------------------------- raster (scanned) pages
def _rectangular(lab, i, x, y, cw, ch) -> bool:
    comp = (lab[y:y + ch, x:x + cw] == i).astype(np.uint8)
    cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return bool(cnts) and sum(cv2.contourArea(c) for c in cnts) / (cw * ch) > 0.93


def detect_raster(img: np.ndarray):
    """-> (mask uint8 at full size, tone_rgb, panel mask) or None. A flat light tone forming large text-like shapes."""
    h, w = img.shape[:2]
    sc = min(1.0, 1600 / max(h, w))
    small = cv2.resize(img, (max(1, int(w * sc)), max(1, int(h * sc))), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    n = gray.size
    hist = np.bincount(gray.ravel(), minlength=256).astype(np.float64)
    hs = np.convolve(hist, np.ones(5) / 5, mode="same")
    bg = int(np.argmax(hs[128:])) + 128
    peaks = []
    for t in range(120, bg - 12):
        bump = hs[t] - 0.5 * (hs[t - 18] + hs[min(255, t + 18)])
        if hs[t] == hs[max(0, t - 8):t + 9].max() and bump >= 0.0012 * n:
            peaks.append((bump, t))
    peaks.sort(reverse=True)
    sh, sw = gray.shape
    best = None
    for _, tone in peaks[:4]:                           # table shading may be the strongest tone: try each
        sel = np.abs(gray.astype(int) - tone) <= 3
        tone_rgb = np.median(small[sel], axis=0)
        chroma = tone_rgb.max() - tone_rgb.min()
        if tone < 140 and chroma > 50:
            continue                                    # saturated mid-dark tone: pen ink, not a watermark
        mask = (np.abs(small.astype(int) - tone_rgb.astype(int)).max(axis=2) <= 16).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        num, lab, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        keep = np.zeros_like(mask)
        panel = np.zeros_like(mask)
        comps = 0
        for i in range(1, num):
            x, y, cw, ch, area = stats[i]
            if area < 12:
                continue
            if cw > 0.12 * sw and (area / (cw * ch) > 0.8 or _rectangular(lab, i, x, y, cw, ch)):
                panel[y:y + ch, x:x + cw] = 1
                continue                                # shaded table cell / panel (text inside leaves holes)
            if min(cw, ch) <= 3 and max(cw, ch) / max(1, min(cw, ch)) > 25:
                continue                                # thin light rule
            keep[lab == i] = 1
            comps += 1
        frac = keep.mean()
        if comps < 3 and not (comps >= 1 and frac > 0.01):
            continue
        ys, xs = np.nonzero(keep)
        if len(xs) == 0 or not (0.004 <= frac <= 0.35):
            continue
        if (xs.max() - xs.min()) < 0.30 * sw and (ys.max() - ys.min()) < 0.30 * sh:
            continue                                    # too small to be a page-wide watermark
        if best is None or keep.sum() > best[0]:
            best = (int(keep.sum()), keep, panel, tone_rgb)
    if best is None:
        return None
    _, keep, panel, tone_rgb = best
    full = cv2.resize(keep, (w, h), interpolation=cv2.INTER_NEAREST)
    panels = cv2.resize(cv2.dilate(panel, np.ones((5, 5), np.uint8)), (w, h), interpolation=cv2.INTER_NEAREST)
    return full, tone_rgb, panels


def detect_line_watermark(img: np.ndarray, info: dict | None = None):
    """Thin light text laid along one slanted line ("Confidential 30-Apr-2018 1:42" across a page).
    Light marks that sit evenly along a single off-axis line are the watermark; text lies on horizontal lines.
    -> mask uint8 at full size, or None."""
    h, w = img.shape[:2]
    sc = min(1.0, 1600 / max(h, w))
    g = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    g = cv2.resize(g, (max(1, int(w * sc)), max(1, int(h * sc))), interpolation=cv2.INTER_AREA)
    sh, sw = g.shape
    paper = float(np.percentile(g, 60))
    # A layer with (almost) no black ink is the paper layer of a layered scan: the text is stored elsewhere, so every
    # mark on it, however dark, is background, and the watermark letters are the marks that line up.
    paper_layer = (g < 100).mean() < 0.002
    if paper_layer:
        light = (g < min(paper - 6, 215)).astype(np.uint8)
        dark = np.zeros_like(light)
    else:
        light = ((g < paper - 6) & (g > 140)).astype(np.uint8)
        dark = cv2.dilate((g <= 140).astype(np.uint8), np.ones((7, 7), np.uint8))
        light[dark > 0] = 0
    light = cv2.morphologyEx(light, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    num, lab, st, cen = cv2.connectedComponentsWithStats(light, connectivity=8)
    ids = [i for i in range(1, num) if 8 <= st[i, 4] <= 0.004 * sh * sw and max(st[i, 2], st[i, 3]) <= 0.06 * max(sh, sw)]
    if len(ids) < 8:
        return None
    pts = cen[ids]
    best = (0, None)
    for deg in list(range(8, 82)) + list(range(98, 172)):
        t = np.radians(deg)
        d = -pts[:, 0] * np.sin(t) + pts[:, 1] * np.cos(t)          # perpendicular offset of every mark
        hist, edges = np.histogram(d, bins=np.arange(d.min() - 1, d.max() + 20, 10))
        k = int(hist.argmax())
        if hist[k] > best[0]:
            best = (int(hist[k]), (t, edges[k] - 5, edges[k] + 15))
    if best[0] < 8:
        return None
    t, lo, hi = best[1]
    d = -pts[:, 0] * np.sin(t) + pts[:, 1] * np.cos(t)
    sel = (d >= lo) & (d <= hi)
    along = np.sort((pts[sel, 0] * np.cos(t) + pts[sel, 1] * np.sin(t)))
    extent = along[-1] - along[0]
    gaps = np.diff(along)
    if extent < 0.25 * np.hypot(sw, sh) or len(gaps) < 7 or (gaps <= max(5 * np.median(gaps), 60)).mean() < 0.6:
        return None
    if sel.sum() < 0.05 * len(ids) and sel.sum() < 18:
        return None                                                  # one slanted run of ordinary marks
    # refine the line on the marks found, so that the band follows the text to both ends of the page
    vx, vy, _, _ = cv2.fitLine(pts[sel].astype(np.float32), cv2.DIST_L2, 0, 0.01, 0.01).ravel()
    t = float(np.arctan2(vy, vx))
    dsel = -pts[sel, 0] * np.sin(t) + pts[sel, 1] * np.cos(t)
    mid = float(np.median(dsel))
    heights = np.array([max(st[i, 2], st[i, 3]) for i in np.array(ids)[sel]])
    half = max(14.0, 1.1 * float(np.median(heights)))
    lo, hi = mid - half, mid + half
    # everything light that lies in the same band is part of the watermark (broken or faint letters included)
    if paper_layer:
        faint = (g < min(paper - 3, 232)).astype(np.uint8)
    else:
        faint = ((g < paper - 3) & (g > 140)).astype(np.uint8)
        faint[dark > 0] = 0
    faint = cv2.morphologyEx(faint, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n2, lab2, st2, cen2 = cv2.connectedComponentsWithStats(faint, connectivity=8)
    keep = np.zeros_like(faint)
    for i in range(1, n2):
        if st2[i, 4] > 0.004 * sh * sw or max(st2[i, 2], st2[i, 3]) > 0.06 * max(sh, sw):
            continue
        dd = -cen2[i, 0] * np.sin(t) + cen2[i, 1] * np.cos(t)
        if lo <= dd <= hi:
            keep[lab2 == i] = 1
    keep = cv2.dilate(keep, np.ones((5, 5), np.uint8))
    if info is not None:
        info["band"] = (float(t), float(lo), float(hi), sw, sh)      # the line, in the detector's own pixel grid
    return cv2.resize(keep, (w, h), interpolation=cv2.INTER_NEAREST)


def clean_raster(img: np.ndarray, info: dict | None = None):
    """-> (cleaned image, removed mask) or None if no watermark found."""
    det = detect_raster(img)
    if det is None:
        line = detect_line_watermark(img, info)
        if line is None:
            return None
        k = max(3, int(round(img.shape[1] / 400)) | 1)
        remove = line > 0
        sc = 0.25
        sw_, sh_ = max(1, int(img.shape[1] * sc)), max(1, int(img.shape[0] * sc))
        small = cv2.resize(img, (sw_, sh_), interpolation=cv2.INTER_AREA)
        m_small = cv2.resize(cv2.dilate(line, np.ones((k, k), np.uint8)), (sw_, sh_), interpolation=cv2.INTER_NEAREST)
        bg = cv2.resize(cv2.inpaint(small, m_small, 5, cv2.INPAINT_TELEA), (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)
        out = img.copy()
        # only lighten: a pixel darker than the refill is printed ink and stays
        fill = np.maximum(img, bg)
        out[remove] = fill[remove]
        return out, remove.astype(np.uint8)
    zone, tone_rgb, panels = det
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    tone_g = int(round(float(cv2.cvtColor(np.uint8([[tone_rgb]]), cv2.COLOR_RGB2GRAY)[0, 0])))
    k = max(3, int(round(w / 400)) | 1)
    zone = cv2.dilate(zone, np.ones((k * 3, k * 3), np.uint8))
    match = (np.abs(img.astype(int) - tone_rgb.astype(int)).max(axis=2) <= 16) & (zone > 0) & (panels == 0)
    dark = (gray < tone_g - 30).astype(np.uint8)
    near_dark = cv2.dilate(dark, np.ones((k, k), np.uint8)) > 0
    edge = cv2.dilate(match.astype(np.uint8), np.ones((k, k), np.uint8)) > 0
    edge &= ~near_dark & (zone > 0) & (gray < 250) & (gray > tone_g - 30)
    remove = match | edge
    # local paper colour: inpaint the removed pixels at reduced size, so a stroke crossing a shaded
    # cell is refilled with that cell's grey and not with white paper
    sc = 0.25
    sw_, sh_ = max(1, int(w * sc)), max(1, int(h * sc))
    small = cv2.resize(img, (sw_, sh_), interpolation=cv2.INTER_AREA)
    m_small = cv2.resize(cv2.dilate(remove.astype(np.uint8), np.ones((k, k), np.uint8)), (sw_, sh_),
                         interpolation=cv2.INTER_NEAREST)
    bg = cv2.resize(cv2.inpaint(small, m_small, 5, cv2.INPAINT_TELEA), (w, h), interpolation=cv2.INTER_LINEAR)
    out = img.copy()
    out[remove] = bg[remove]
    return out, remove.astype(np.uint8)


def clean_scanned_page(doc, page) -> list[dict]:
    rows = []
    page_area = page.rect.width * page.rect.height
    for info in page.get_images(full=True):
        xref = info[0]
        rects = page.get_image_rects(xref)
        if not rects or max(r.width * r.height for r in rects) < 0.6 * page_area:
            continue
        try:
            pix = pymupdf.Pixmap(doc, xref)
            if pix.alpha or pix.n - pix.alpha not in (1, 3):
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
            gray_in = pix.n == 1
            rgb = np.repeat(arr, 3, axis=2) if gray_in else arr[..., :3].copy()
            if np.median(rgb) < 128:
                continue                                      # an ink/foreground layer, not the paper layer
            info: dict = {}
            res = clean_raster(rgb, info)
            if res is None:
                continue
            out, removed = res
            ok, buf = cv2.imencode(".png", cv2.cvtColor(out, cv2.COLOR_RGB2BGR))
            if not ok:
                continue
            page.replace_image(xref, stream=buf.tobytes())
            rows.append({"page": page.number + 1, "kind": "raster", "detail": "scanned watermark"})
            if info.get("band"):
                rows.extend(_clean_ink_masks(doc, page, info["band"]))   # letters the scanner moved into the text layer
            rows.extend(_drop_ocr_words(page, removed, rects[0]))
        except Exception:  # noqa: BLE001
            log.exception("raster watermark removal failed on page %s", page.number + 1)
    return rows


def _clean_ink_masks(doc, page, band) -> list[dict]:
    """Layered scans keep the text in a 1-bit mask. A watermark letter that the scanner judged to be text lives there,
    dark and sharp. Remove a mask component only if it (a) lies on the watermark line, (b) is small, (c) stands alone
    (no other ink close by) and (d) covers no OCR word: printed text, page numbers and list markers stay."""
    t, lo, hi, bw, bh = band
    rows, words = [], page.get_text("words")
    page_area = page.rect.width * page.rect.height
    for info in page.get_images(full=True):
        fg = info[0]
        rects = page.get_image_rects(fg)
        if not rects or max(r.width * r.height for r in rects) < 0.6 * page_area:
            continue
        key = doc.xref_get_key(fg, "Mask")
        if key[0] != "xref":
            continue
        mx = int(key[1].split()[0])
        try:
            if doc.xref_get_key(mx, "ImageMask")[1] != "true" or doc.xref_get_key(mx, "BitsPerComponent")[1] != "1":
                continue
            pix = pymupdf.Pixmap(doc, mx)
            if pix.n != 1:
                continue
            m = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
            ink = (m > 127).astype(np.uint8) if m.mean() < 127 else (m <= 127).astype(np.uint8)   # ink is the minority
            h, w = ink.shape
            rect = rects[0]
            # join only the pieces of one glyph (a few pixels at 300 dpi); letters of printed words stay separate objects
            grow = max(3, int(round(w / 400)))
            reach = cv2.dilate(ink, np.ones((3, 3), np.uint8), iterations=grow)
            n, lab, st, cen = cv2.connectedComponentsWithStats(reach, connectivity=8)
            rect = rects[0]
            _, _, rst, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
            sizes = np.maximum(rst[1:, 2], rst[1:, 3])
            typical = float(np.median(sizes[sizes >= 8])) if (sizes >= 8).any() else 0.0   # one printed glyph of this scan
            drop = np.zeros(n, bool)
            for i in range(1, n):
                x0, y0, bwid, bhei = st[i, 0] + grow, st[i, 1] + grow, st[i, 2] - 2 * grow, st[i, 3] - 2 * grow
                big = max(bwid, bhei)
                # a watermark glyph is larger than the document's own letters but is still one glyph, not a line or a word
                if big > 0.04 * max(w, h) or big < 1.4 * typical:
                    continue
                cx = (x0 + bwid / 2) * bw / w
                cy = (y0 + bhei / 2) * bh / h
                d = -cx * np.sin(t) + cy * np.cos(t)
                if abs(d - (lo + hi) / 2) > 0.8 * (hi - lo) / 2:
                    continue
                px0 = rect.x0 + x0 / w * rect.width
                px1 = rect.x0 + (x0 + bwid) / w * rect.width
                py0 = rect.y0 + y0 / h * rect.height
                py1 = rect.y0 + (y0 + bhei) / h * rect.height
                if any(wd[0] < px1 and wd[2] > px0 and wd[1] < py1 and wd[3] > py0 and len(wd[4].strip()) >= 2
                       for wd in words):
                    continue                                   # a real OCR word (2+ characters) reads it: printed text
                drop[i] = True
            if drop.any() and drop.sum() <= 12:
                # crumbs of the same glyph that were too small to judge alone: take those right beside a removed one
                ys, xs = np.where(drop[lab] & (ink > 0))
                if len(xs):
                    pad = max(40, int(0.02 * max(w, h)))
                    bx0, bx1, by0, by1 = xs.min() - pad, xs.max() + pad, ys.min() - pad, ys.max() + pad
                    for i in range(1, n):
                        if drop[i]:
                            continue
                        x0, y0, bwid, bhei = st[i, 0] + grow, st[i, 1] + grow, st[i, 2] - 2 * grow, st[i, 3] - 2 * grow
                        if max(bwid, bhei) >= 1.4 * typical or not (bx0 <= x0 + bwid / 2 <= bx1 and by0 <= y0 + bhei / 2 <= by1):
                            continue
                        px0 = rect.x0 + x0 / w * rect.width
                        px1 = rect.x0 + (x0 + bwid) / w * rect.width
                        py0 = rect.y0 + y0 / h * rect.height
                        py1 = rect.y0 + (y0 + bhei) / h * rect.height
                        if any(wd[0] < px1 and wd[2] > px0 and wd[1] < py1 and wd[3] > py0 and len(wd[4].strip()) >= 2
                               for wd in words):
                            continue
                        cx = (x0 + bwid / 2) * bw / w
                        cy = (y0 + bhei / 2) * bh / h
                        if abs(-cx * np.sin(t) + cy * np.cos(t) - (lo + hi) / 2) <= (hi - lo) / 2 + 4:
                            drop[i] = True
            if not drop.any() or drop.sum() > 12:                       # nothing, or far too much: leave the layer alone
                continue
            ink[drop[lab] & (ink > 0)] = 0
            # write back as a raw 1-bit stencil (bit 0 = painted, the PDF default; a test compares the render), without the JBIG2 filter
            bits = np.packbits((ink == 0).astype(np.uint8), axis=1)
            doc.xref_set_key(mx, "Filter", "null")
            doc.xref_set_key(mx, "DecodeParms", "null")
            doc.update_stream(mx, bits.tobytes(), compress=False)
            rows.append({"page": page.number + 1, "kind": "text-mask",
                         "detail": f"{int(drop.sum())} watermark mark(s) removed from the scan's text layer"})
        except Exception:  # noqa: BLE001
            log.exception("text-mask watermark removal failed on page %s", page.number + 1)
    return rows


def _drop_ocr_words(page, removed, rect) -> list[dict]:
    """Delete OCR words that only covered the removed watermark. Ink is judged on the page as it now renders
    (all image layers together), so printed words are never deleted."""
    h, w = removed.shape
    sx, sy = w / rect.width, h / rect.height
    dpi = 150
    pm = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    gray = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width)
    k = dpi / 72
    n = 0
    for x0, y0, x1, y1, word, *_ in page.get_text("words"):
        a, b = int((x0 - rect.x0) * sx), int((y0 - rect.y0) * sy)
        c, d = int(np.ceil((x1 - rect.x0) * sx)), int(np.ceil((y1 - rect.y0) * sy))
        a, b, c, d = max(0, a), max(0, b), min(w, c), min(h, d)
        if c <= a or d <= b:
            continue
        cov = removed[b:d, a:c].mean()
        g = gray[int(y0 * k):int(np.ceil(y1 * k)), int(x0 * k):int(np.ceil(x1 * k))]
        ink = (g < 140).mean() if g.size else 1.0
        if cov >= 0.03 and ink < 0.005:
            page.add_redact_annot(pymupdf.Rect(x0, y0, x1, y1), fill=False)
            n += 1
    if n:
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        return [{"page": page.number + 1, "kind": "ocr-text", "detail": f"{n} OCR word(s) of the watermark removed"}]
    return []


# --------------------------------------------------------------------------- public entry
def remove_watermarks(src_path, dst_path) -> list[dict]:
    """Write a watermark-free working copy to dst_path. Returns [] (and writes nothing) if none found."""
    doc = pymupdf.open(src_path)
    if doc.needs_pass:
        return []
    rows: list[dict] = []
    forms: dict[int, str] = {}
    notes: list = []
    for page in doc:
        try:
            rows += remove_annotations(page)
            rows += clean_digital_page(doc, page, forms, notes)
            rows += clean_scanned_page(doc, page)
        except Exception:  # noqa: BLE001 - a page we cannot parse stays as it was
            log.exception("watermark removal failed on page %s", page.number + 1)
    _apply_form_edits(doc, notes)
    if not rows:
        doc.close()
        return []
    doc.save(dst_path, garbage=4, deflate=True, clean=True)
    doc.close()
    return rows


def summarize(rows: list[dict]) -> str:
    pages = sorted({r["page"] for r in rows})
    texts = sorted({r["detail"] for r in rows if r["kind"] in ("text", "tagged", "form") and r["detail"]})
    what = ", ".join(sorted({r["kind"] for r in rows}))
    s = f"Watermark removed on {len(pages)} page(s) ({what})"
    if texts:
        s += ": " + "; ".join(t[:40] for t in texts[:3])
    return s + ". The original file is unchanged."


def enabled_for(source_lang: str, target_lang: str) -> bool:
    """Watermark removal runs for every language except Italian and Dutch (those jobs are left untouched).
    WATERMARK_LANGS=pl,fr limits it to the listed languages; WATERMARK_LANGS=all also covers it and nl."""
    import os
    raw = os.environ.get("WATERMARK_LANGS", "").strip()
    if not raw:                                   # default: everything except Italian and Dutch
        return not ({source_lang, target_lang} & {"it", "nl"})
    langs = {x.strip() for x in raw.split(",") if x.strip()}
    return "all" in langs or source_lang in langs or target_lang in langs
