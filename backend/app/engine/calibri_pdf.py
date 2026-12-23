"""Two repairs so that Calibri text in the PDF reads back (search, copy and paste) exactly as written (V43).

* Calibri joins "ti", "tt", "ft" and others into single glyphs that have no usable character code ("notice" would be
  read as "noƟce"). The editor's text engine cannot be told to stop, so it is given the font without its GSUB table.
* Calibri draws a space and a no-break space (a hyphen and U+2010) with one glyph each, and the PDF records the rarer
  character. The character map is put right after drawing."""
from __future__ import annotations

import re
import struct
from functools import lru_cache
from pathlib import Path

SAME_GLYPH = {"\u00a0": " ", "\u2010": "-", "\u00ad": "-", "\u2219": "\u00b7"}


@lru_cache(maxsize=8)
def without_ligatures(path: str) -> bytes:
    """The TrueType file with the GSUB entry taken out of its table directory (table offsets stay as they are)."""
    data = bytearray(Path(path).read_bytes())
    count = struct.unpack(">H", data[4:6])[0]
    records = [bytes(data[12 + 16 * i:28 + 16 * i]) for i in range(count)]
    kept = [r for r in records if r[:4] != b"GSUB"]
    selector = len(kept).bit_length() - 1
    data[4:12] = struct.pack(">HHHH", len(kept), 16 << selector, selector, 16 * len(kept) - (16 << selector))
    data[12:12 + 16 * count] = b"".join(kept).ljust(16 * count, b"\0")
    return bytes(data)


def _mapping(cmap: str) -> dict[int, str]:
    # MuPDF writes a character beyond U+FFFF as its bare code number (5 digits), not as a UTF-16 pair
    text = lambda h: chr(int(h, 16)) if len(h) % 4 else bytes.fromhex(h).decode("utf-16-be", "replace")
    out: dict[int, str] = {}
    for block in re.findall(r"beginbfchar(.*?)endbfchar", cmap, re.S):
        for code, value in re.findall(r"<(\w+)>\s*<(\w+)>", block):
            out[int(code, 16)] = text(value)
    for block in re.findall(r"beginbfrange(.*?)endbfrange", cmap, re.S):
        for low, high, value, many in re.findall(r"<(\w+)>\s*<(\w+)>\s*(?:<(\w+)>|\[(.*?)\])", block, re.S):
            codes = range(int(low, 16), int(high, 16) + 1)
            if many:
                out.update(zip(codes, map(text, re.findall(r"<(\w+)>", many))))
            else:
                first = text(value)
                out.update((c, first[:-1] + chr(ord(first[-1]) + k)) for k, c in enumerate(codes))
    return out


def _cmap(mapping: dict[int, str]) -> bytes:
    items = [f"<{c:04x}> <{v.encode('utf-16-be').hex()}>" for c, v in sorted(mapping.items())]
    blocks = "".join(f"{len(part)} beginbfchar\n" + "\n".join(part) + "\nendbfchar\n"
                     for part in (items[i:i + 100] for i in range(0, len(items), 100)))
    return ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
            "/CIDSystemInfo <</Registry(Adobe)/Ordering(UCS)/Supplement 0>> def\n"
            "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <FFFF>\n"
            f"endcodespacerange\n{blocks}endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n").encode()


def font_xrefs(doc) -> set[int]:
    return {f[0] for i in range(len(doc)) for f in doc.get_page_fonts(i, full=True)}


def fix_text_layer(doc, skip: set[int]) -> None:
    """Correct the character map of the Calibri fonts drawn by us (skip: the fonts the page already had)."""
    for i in range(len(doc)):
        for font in doc.get_page_fonts(i, full=True):
            xref, name = font[0], font[3]
            if xref in skip or not re.search(r"Calibri|Carlito", name):
                continue
            skip = skip | {xref}
            kind, value = doc.xref_get_key(xref, "ToUnicode")
            if kind != "xref":
                continue
            stream = int(value.split()[0])
            mapping = _mapping(doc.xref_stream(stream).decode("latin-1"))
            fixed = {c: "".join(SAME_GLYPH.get(ch, ch) for ch in v) for c, v in mapping.items()}
            if fixed != mapping:
                doc.update_stream(stream, _cmap(fixed))
