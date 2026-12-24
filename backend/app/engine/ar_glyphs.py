"""The true letter of a drawn shape (Arabic source only).

A PDF stores, beside every shape it draws, the letter a program should read there. Some programs (Word 2010 among them)
store wrong Arabic letters and even wrong digits: the page shows 25,700.50 and the stored text says 45.022,52. The shape
itself is right. When the font of the PDF is also installed on this computer, the number of the shape leads to the true
letter. Nothing is assumed: a shape counts only when its outline is the same in the PDF and in the installed font."""
from __future__ import annotations

import os
import re
import struct
import unicodedata
from functools import lru_cache
from pathlib import Path

import pymupdf


# Arabic first: some shapes are shared with Persian letters. The joined forms come first because they also say whether
# the letter goes on to the next one (ar_text.py).
_CODES = [*range(0xFE80, 0xFEFD), *range(0x621, 0x66D), *range(0xFE70, 0xFE80), *range(0x600, 0x700), *range(0xFB50, 0xFDFE)]


_SIGNS = [*range(0x21, 0x7F), *range(0xA1, 0x100), *range(0x2010, 0x2040)]      # used only where the PDF stores a blank


def _joined_forms() -> dict[tuple[str, str], str]:
    """(letter, "medi") -> the character for that joined form."""
    out = {}
    for code in [*range(0xFE80, 0xFEFD), *range(0xFB50, 0xFC00)]:
        form, *letter = unicodedata.decomposition(chr(code)).split() or [""]
        if len(letter) == 1:
            out[(chr(int(letter[0], 16)), form.strip("<>")[:4])] = chr(code)
    return out


def plain_name(name: str) -> str:
    """One spelling for "ABCDEF+ArialMT", "Arial Regular" and "Arial"."""
    name = re.sub(r"^[A-Z]{6}\+", "", name)
    name = re.sub(r"PSMT|PS(?=-|$)|MT(?=-|,|$)|\(.*?\)|Regular", "", name)
    return re.sub(r"[^a-z0-9]", "", name.lower())


@lru_cache(maxsize=1)
def _installed() -> dict[str, str]:
    """font name -> file, from the Windows list of fonts."""
    try:
        import winreg
    except ImportError:
        return {}
    out: dict[str, str] = {}
    folder = os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts")
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    name, file, _ = winreg.EnumValue(key, i)
                    if str(file).lower().endswith(".ttf"):
                        out.setdefault(plain_name(name), file if os.path.isabs(file) else os.path.join(folder, file))
        except OSError:
            continue
    return out


class _Outlines:
    """The first bytes of every glyph of a TrueType font: number of contours and the box it fills."""

    def __init__(self, data: bytes):
        count = struct.unpack(">H", data[4:6])[0]
        tables = {data[12 + 16 * i:16 + 16 * i]: struct.unpack(">II", data[20 + 16 * i:28 + 16 * i]) for i in range(count)}
        self.data, self.glyf = data, tables[b"glyf"][0]
        start, length = tables[b"loca"]
        if struct.unpack(">h", data[tables[b"head"][0] + 50:tables[b"head"][0] + 52])[0]:
            self.loca = struct.unpack(f">{length // 4}I", data[start:start + length // 4 * 4])
        else:
            self.loca = [2 * v for v in struct.unpack(f">{length // 2}H", data[start:start + length // 2 * 2])]

    def box(self, gid: int) -> bytes | None:
        if not 0 <= gid < len(self.loca) - 1 or self.loca[gid] == self.loca[gid + 1]:
            return None
        return self.data[self.glyf + self.loca[gid]:self.glyf + self.loca[gid] + 10]


def _substitutes(data: bytes):
    """The font's own list of joined shapes (GSUB): yields (feature, shapes before, shape after)."""
    u16 = lambda at: struct.unpack_from(">H", data, at)[0]  # noqa: E731
    u32 = lambda at: struct.unpack_from(">I", data, at)[0]  # noqa: E731
    count = u16(4)
    gsub = next((u32(20 + 16 * i) for i in range(count) if data[12 + 16 * i:16 + 16 * i] == b"GSUB"), None)
    if gsub is None:
        return
    features, lookups = gsub + u16(gsub + 6), gsub + u16(gsub + 8)
    wanted: dict[int, str] = {}
    for i in range(u16(features)):
        tag = data[features + 2 + 6 * i:features + 6 + 6 * i].decode("latin-1")
        at = features + u16(features + 6 + 6 * i)
        if tag in ("init", "medi", "fina", "isol", "rlig", "liga"):
            for k in range(u16(at + 2)):
                wanted.setdefault(u16(at + 4 + 2 * k), tag)

    def covered(at):
        if u16(at) == 1:
            return [u16(at + 4 + 2 * i) for i in range(u16(at + 2))]
        return [g for i in range(u16(at + 2)) for g in range(u16(at + 4 + 6 * i), u16(at + 6 + 6 * i) + 1)]

    for index, tag in wanted.items():
        look = lookups + u16(lookups + 2 + 2 * index)
        for k in range(u16(look + 4)):
            kind, sub = u16(look), look + u16(look + 6 + 2 * k)
            if kind == 7:
                kind, sub = u16(sub + 2), sub + u32(sub + 4)
            if kind not in (1, 4):
                continue
            first = covered(sub + u16(sub + 2))
            if kind == 1:
                for i, g in enumerate(first):
                    yield tag, (g,), (g + u16(sub + 4)) & 0xFFFF if u16(sub) == 1 else u16(sub + 6 + 2 * i)
                continue
            for i, g in enumerate(first):
                group = sub + u16(sub + 6 + 2 * i)
                for j in range(u16(group)):
                    lig = group + u16(group + 2 + 2 * j)
                    yield tag, (g, *(u16(lig + 4 + 2 * n) for n in range(u16(lig + 2) - 1))), u16(lig)


def _add_joined(letters: dict[int, str], data: bytes) -> None:
    """Shapes that have no character number of their own. A shape used for two different letters is left out."""
    forms, rules = _joined_forms(), list(_substitutes(data))
    base = lambda c: unicodedata.normalize("NFKC", c)  # noqa: E731
    for _ in range(3):
        found: dict[int, set] = {}
        for tag, before, after in rules:
            if after not in letters and all(g in letters for g in before):
                text = "".join(base(letters[g]) for g in before)
                found.setdefault(after, set()).add(forms.get((text, tag), text))
        if not found:
            break
        for gid, texts in found.items():
            if len({base(t) for t in texts}) == 1:
                letters[gid] = max(texts, key=lambda t: unicodedata.decomposition(t[0]).startswith(("<initial>", "<medial>")))


@lru_cache(maxsize=32)
def _font_file(path: str):
    """-> (shape number -> letters, shape number -> sign, outlines) of an installed font."""
    font = pymupdf.Font(fontfile=path)
    letters: dict[int, str] = {}
    for code in _CODES:
        gid = font.has_glyph(code)
        if gid:
            letters.setdefault(gid, chr(code))
    data = Path(path).read_bytes()
    try:
        _add_joined(letters, data)
    except (struct.error, IndexError):
        pass                                             # an unusual table: only the shapes found so far
    signs = {gid: chr(code) for code in reversed(_SIGNS) if (gid := font.has_glyph(code)) and gid not in letters}
    return letters, signs, _Outlines(data)


def table(doc, page) -> tuple[dict[str, dict[int, str]], dict[str, dict[int, str]], dict[str, list]]:
    """By plain font name: {shape number -> true letters}, {shape number -> sign}, only shapes proved to be the same;
    and the outlines of every such font in the PDF, for visible()."""
    out: dict[str, dict[int, str]] = {}
    signs: dict[str, dict[int, str]] = {}
    drawn: dict[str, list] = {}
    for xref, ext, kind, name, *_ in page.get_fonts(full=True):
        if ext != "ttf":
            continue
        try:
            inside = _Outlines(doc.extract_font(xref)[3])
            drawn.setdefault(plain_name(name), []).append(inside)
            path = _installed().get(plain_name(name))
            if kind != "Type0" or not path:
                continue
            letters, marks, own = _font_file(path)
        except Exception:  # noqa: BLE001 - an unusual font file: the stored text is used, as for any other font
            continue
        for found, target in ((letters, out), (marks, signs)):
            target.setdefault(plain_name(name), {}).update(
                {g: c for g, c in found.items() if own.box(g) and inside.box(g) == own.box(g)})
    return out, signs, drawn


def visible(fonts: list, gid: int) -> bool:
    """Is something drawn for this shape? Several fonts of a page can share a name: then all that have the shape must agree."""
    has = [f for f in fonts if 0 <= gid < len(f.loca) - 1]
    return bool(has) and all(f.box(gid) for f in has)
