"""Arabic only: repairs the text layer of a digital PDF before it is read. The pages look exactly the same.

prepare()      works on a copy; the upload is never written. The copy is used only if every check passes:
  markers      /Span <</ActualText ..>> BDC becomes /Span BMC, /ReversedChars BMC becomes /Span BMC
  letter tables (ToUnicode) presentation forms -> ordinary letters, no leading blanks, ligatures in reading order
  checks       letters equal to pypdf's, same pixels, still "digital", ligatures equal to the drawn shapes
Scans are left to ar_scan.py."""
from __future__ import annotations

import io
import json
import logging
import re
import unicodedata
from collections import Counter
from pathlib import Path

import pymupdf

from . import ar_glyphs, ar_text
from .analyze import classify_page
from ..languages.ar import western

NAME, NOTE = "textfix.pdf", "textfix.json"
_LETTERS = re.compile("[\u0621-\u064a\u066e-\u06d3\u06fa-\u06ff\ufb50-\ufdff\ufe70-\ufefc]")


# ---------------------------------------------------------------- markers
_TOKEN = re.compile(rb"%[^\r\n]*|\((?:[^()\\]|\\.)*\)|<<|>>|<[0-9A-Fa-f\s]*>|/[^\s()<>\[\]{}/%]*|[\[\]{}()]|[^\s()<>\[\]{}/%]+", re.S)
_INLINE_END = re.compile(rb"\sEI(?=\s|$)")


def _string_end(data: bytes, at: int) -> int:
    """End of a (string) that may hold brackets of its own."""
    depth = 0
    while at < len(data):
        c = data[at]
        if c == 0x5c:
            at += 1
        elif c == 0x28:
            depth += 1
        elif c == 0x29:
            depth -= 1
            if not depth:
                return at + 1
        at += 1
    return len(data)


def _tokens(data: bytes):
    at = 0
    while m := _TOKEN.search(data, at):
        start, at = m.span()
        if data[start:start + 1] == b"(":
            at = _string_end(data, start)
        yield data[start:at], start, at
        if data[start:at] == b"ID":                      # picture data inside the page: not text
            end = _INLINE_END.search(data, at)
            at = end.end() if end else len(data)


def strip_markers(data: bytes) -> tuple[bytes, int]:
    """A content stream without /ActualText and /ReversedChars; both ways of writing the text, <FEFF..> and (..).
    A mark that also ties the text to the document structure (/MCID) only loses its /ActualText."""
    if b"/ActualText" not in data and b"/ReversedChars" not in data:
        return data, 0
    cuts: list[tuple[int, int, bytes]] = []              # (from, to, what is written instead)
    depth, start, tag, keys, value = 0, 0, None, [], None
    before = (b"", 0)                                    # the token before
    closed = None                                        # a property list that has just ended
    for token, a, b in _tokens(data):
        if token.startswith(b"%"):
            continue
        if closed and token == b"BDC":
            tag_at, names, text = closed
            if text and names <= {b"/ActualText", b"/Lang"}:
                cuts.append((tag_at, b, b"/Span BMC"))
            elif text:
                cuts.append((*text, b""))
        closed = None
        if token == b"<<":
            depth += 1
            if depth == 1:
                start, tag, keys, value = a, before, [], None
        elif token == b">>":
            depth = max(0, depth - 1)
            if not depth and tag and tag[0].startswith(b"/"):
                closed = (tag[1], set(keys), value)
        elif depth == 1:
            if before[0] == b"/ActualText":
                value = (before[1], b)
            elif token.startswith(b"/") and (not keys or before[0] != keys[-1]):
                keys.append(token)
        elif token == b"/ReversedChars":
            cuts.append((a, b, b"/Span"))
        before = (token, a)
    out, last = [], 0
    for a, b, new in cuts:
        out += [data[last:a], new]
        last = b
    return b"".join(out) + data[last:], len(cuts)


def _strip_file(doc) -> int:
    done, streams = 0, set()
    for page in doc:
        streams |= set(page.get_contents()) | {x[0] for x in page.get_xobjects()}
    for x in streams:
        data, n = strip_markers(doc.xref_stream(x) or b"")
        if n:
            doc.update_stream(x, data)
            done += n
    for x in range(1, doc.xref_length()):                # property lists kept outside the stream; the structure tree
        if doc.xref_get_key(x, "ActualText")[0] == "string":
            doc.xref_set_key(x, "ActualText", "null")
            done += 1
        kind, props = doc.xref_get_key(x, "Resources/Properties") if "/Resources" in doc.xref_object(x) else ("null", "")
        if kind == "dict" and "/ActualText" in props:
            for name in re.findall(r"/([^\s/<>\[\]()]+)\s*<<", props):
                if doc.xref_get_key(x, f"Resources/Properties/{name}/ActualText")[0] == "string":
                    doc.xref_set_key(x, f"Resources/Properties/{name}/ActualText", "null")
                    done += 1
    return done


# ---------------------------------------------------------------- letter tables
_HEX = r"<([0-9A-Fa-f\s]*)>"
_RANGE = re.compile(rf"{_HEX}\s*{_HEX}\s*(?:{_HEX}|\[(.*?)\])", re.S)


def _value(h: str) -> str:
    h = re.sub(r"\s", "", h)
    return chr(int(h, 16)) if h and len(h) % 4 else bytes.fromhex(h).decode("utf-16-be", "replace")


def parse(cmap: str) -> tuple[dict[int, str], int] | None:
    """-> ({code: text}, bytes per code); None: a table of a kind that is left alone."""
    space = re.search(r"begincodespacerange(.*?)endcodespacerange", cmap, re.S)
    widths = {len(re.sub(r"\s", "", h)) for h in re.findall(_HEX, space.group(1))} if space else set()
    if len(widths) != 1 or widths & {0} or "usecmap" in cmap:
        return None
    out: dict[int, str] = {}
    for block in re.findall(r"beginbfchar(.*?)endbfchar", cmap, re.S):
        for code, value in re.findall(rf"{_HEX}\s*{_HEX}", block):
            out[int(re.sub(r"\s", "", code), 16)] = _value(value)
    for block in re.findall(r"beginbfrange(.*?)endbfrange", cmap, re.S):
        for low, high, value, many in _RANGE.findall(block):
            codes = range(int(re.sub(r"\s", "", low), 16), int(re.sub(r"\s", "", high), 16) + 1)
            if many:
                out.update(zip(codes, map(_value, re.findall(_HEX, many))))
            elif first := _value(value):
                out.update((c, first[:-1] + chr(ord(first[-1]) + k)) for k, c in enumerate(codes))
    return out, widths.pop() // 2


def write(table: dict[int, str], width: int) -> bytes:
    rows = [f"<{c:0{2 * width}x}> <{v.encode('utf-16-be', 'surrogatepass').hex()}>" for c, v in sorted(table.items())]
    blocks = "".join(f"{len(part)} beginbfchar\n" + "\n".join(part) + "\nendbfchar\n"
                     for part in (rows[i:i + 100] for i in range(0, len(rows), 100)))
    return ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
            "/CIDSystemInfo <</Registry(Adobe)/Ordering(UCS)/Supplement 0>> def\n"
            "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n"
            f"<{'00' * width}> <{'FF' * width}>\nendcodespacerange\n{blocks}"
            "endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n").encode()


_ALONE = set("اأإآٱدذرزوؤةىءڈڑژ")                         # letters that never join the next one
_WORDS = {"الله", "لله", "محمد", "ريال", "صلى", "صلعم", "عليه", "وسلم", "رسول", "اكبر"}      # shapes that hold a whole word


def _joins(units: list[tuple[str, str]]) -> bool:
    """Can these letters stand in one shape in this order? Every letter but the last joins the next one."""
    for k, (letter, form) in enumerate(units):
        if k < len(units) - 1 and (letter in _ALONE or form in ("final", "isolated")):
            return False
        if k and (letter == "ء" or form in ("initial", "isolated")):
            return False
    return True


def order_of(value: str) -> str:
    """A ligature in the letter table: "read" (reading order), "drawn" (left to right), "?" (both possible), "" (no matter)."""
    units = []
    for c in value.strip():
        if unicodedata.category(c) == "Mn" or c in "\u0640\u0674":      # marks, tatweel, high hamza: they join nothing
            continue
        text = unicodedata.normalize("NFKC", c)
        letters = [x for x in text if _LETTERS.match(x)]
        if len(letters) != 1:
            return "" if len(letters) == 0 or len(value.strip()) == 1 else "?"
        form = re.match(r"<(\w+)>", unicodedata.decomposition(c))
        units.append((letters[0], form.group(1) if form else ""))
    if len(units) < 2:
        return ""
    word = "".join(u[0] for u in units)
    if word in _WORDS or word[::-1] in _WORDS:
        return "read" if word in _WORDS else "drawn"
    read, drawn = _joins(units), _joins(units[::-1])
    return "?" if read == drawn else "read" if read else "drawn"


def _plain(value: str, turn: bool) -> str:
    """One entry in ordinary letters. Only Arabic entries: "m2" or "fi" signs of a Latin font keep their form."""
    if not _LETTERS.search(value):
        return value
    text = unicodedata.normalize("NFKC", value)
    text = text.lstrip() or text
    return text[::-1] if turn else text


def _letters(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text) if _LETTERS.match(c))


def _drawn_shapes(doc) -> tuple[set, dict]:
    """-> ({(font, shape)} that occur in the document, {(font, shape): its true letters where the shape could be proved})"""
    used, truth = set(), {}
    for page in doc:
        for span in page.get_texttrace():
            used |= {(ar_glyphs.plain_name(span["font"]), c[1]) for c in span["chars"] if c[1] >= 0}
        for name, shapes in ar_glyphs.table(doc, page)[0].items():
            truth.update({(name, g): _letters(t) for g, t in shapes.items()})
    return used, truth


def _direct(doc, font: int) -> bool:
    """Is a character code of this font also the number of the shape?"""
    if doc.xref_get_key(font, "Encoding") != ("name", "/Identity-H"):
        return False
    kids = re.search(r"(\d+) 0 R", doc.xref_get_key(font, "DescendantFonts")[1])
    return bool(kids) and doc.xref_get_key(int(kids.group(1)), "CIDToGIDMap") in (("name", "/Identity"), ("null", "null"))


def _repair_tables(doc) -> tuple[int, list[str]]:
    """-> (tables changed, ligatures whose order is not certain)"""
    used, truth = _drawn_shapes(doc)
    done, unsure, seen = 0, [], set()
    fonts = {f[0]: ar_glyphs.plain_name(f[3]) for page in doc for f in page.get_fonts(full=True)}
    for font, name in fonts.items():
        kind, ref = doc.xref_get_key(font, "ToUnicode")
        if kind != "xref" or (stream := int(ref.split()[0])) in seen:
            continue
        seen.add(stream)
        got = parse((doc.xref_stream(stream) or b"").decode("latin-1"))
        if not got:
            continue
        table, width = got
        direct = _direct(doc, font)
        orders = {c: order_of(v) for c, v in table.items() if len(v.strip()) > 1 and _LETTERS.search(v)}
        votes = Counter(o for o in orders.values() if o in ("read", "drawn"))
        new = {}
        for c, v in table.items():
            order, real = orders.get(c, ""), truth.get((name, c)) if direct else None
            if order and real and Counter(real) == Counter(_letters(v)) and real != real[::-1]:
                order = "read" if _letters(v) == real else "drawn" if _letters(v)[::-1] == real else "?"
            elif order == "?" and len(votes) == 1:       # one program writes all its ligatures the same way
                order = next(iter(votes))
            if order == "?" and _letters(v) != _letters(v)[::-1] and (not direct or (name, c) in used):
                unsure.append(_letters(v))
            new[c] = _plain(v, order == "drawn")
        if new != table:
            doc.update_stream(stream, write(new, width))
            done += 1
    return done, unsure


# ---------------------------------------------------------------- checks
def _bag(text: str) -> Counter:
    """Letters and digits without their order; Persian and Arabic spellings of one letter count as the same."""
    text = unicodedata.normalize("NFKC", text).translate({0x6cc: 0x64a, 0x649: 0x64a, 0x6be: 0x647, 0x6c1: 0x647, 0x6a9: 0x643})
    return Counter(c for c in western(ar_text.plain_letters(text)) if _LETTERS.match(c) or c.isdigit())


def second_reading(data: bytes, pages: list[str]) -> list[dict]:
    """Letters and digits per page, compared with another PDF reader (pypdf). Order plays no part."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return []
    out = []
    reader = PdfReader(io.BytesIO(data))
    for n, mine in enumerate(pages):
        try:
            other = _bag(reader.pages[n].extract_text() or "")
        except Exception:  # noqa: BLE001 - the comparison is a check, not a step of the work
            out.append({"page": n + 1, "same": None, "missing": "", "extra": ""})
            continue
        own = _bag(mine)
        out.append({"page": n + 1, "same": own == other, "missing": "".join((other - own).elements()),
                    "extra": "".join((own - other).elements())})
    return out


def _same_picture(a, b) -> bool:
    x, y = (p.get_pixmap(matrix=pymupdf.Matrix(2, 2), alpha=False) for p in (a, b))
    return (x.width, x.height) == (y.width, y.height) and x.samples == y.samples


def failed(source, fixed, data: bytes) -> list[str]:
    """source, fixed: open documents; data: the bytes of fixed. -> why the copy must not be used"""
    out = []
    readings = second_reading(data, [p.get_text() for p in fixed])
    if not readings:
        out.append("pypdf is not installed, so the letters could not be compared")
    elif wrong := [r["page"] for r in readings if not r["same"]]:
        out.append(f"two PDF readers find different letters on page(s) {', '.join(map(str, wrong))}")
    if len(source) != len(fixed) or not all(_same_picture(a, b) for a, b in zip(source, fixed)):
        out.append("the pages would not look exactly the same")
    if [classify_page(p) for p in source] != [classify_page(p) for p in fixed]:
        out.append("the copy is no longer recognised as a PDF with real text")
    return out


def _read(doc) -> str:
    return "\n".join(line.text for page in doc for line in ar_text.lines_of(page, [])[0])


# ---------------------------------------------------------------- the step
def path_of(job_dir: Path) -> Path:
    """The file to work from."""
    fixed = job_dir / NAME
    return fixed if fixed.exists() else job_dir / "input.pdf"


def note_of(job_dir: Path) -> dict:
    try:
        return json.loads((job_dir / NOTE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def prepare(job_dir: Path) -> dict:
    """Writes job_dir/textfix.pdf if the upload has these defects and the repair passes every check.
    -> {"used", "markers", "tables", "reason", "warning"}"""
    source, target = job_dir / "input.pdf", job_dir / NAME
    target.unlink(missing_ok=True)                       # from an earlier run of the same job
    note = {"used": False, "markers": 0, "tables": 0, "reason": "", "warning": ""}
    try:
        _prepare(source, target, note)
    except Exception as e:  # noqa: BLE001 - this step must never stop a translation
        logging.getLogger(__name__).exception("Arabic text repair failed")
        target.unlink(missing_ok=True)
        note.update(used=False, reason=f"{type(e).__name__}: {e}", warning="it stopped with an error")
    if note["warning"]:
        note["warning"] = ("The hidden text of this Arabic PDF has defects, and the automatic repair was not used: " + note["warning"]
                           + ". The original file was translated. Compare names, figures and wording with it carefully.")
    (job_dir / NOTE).write_text(json.dumps(note, ensure_ascii=False), encoding="utf-8")
    return note


def _prepare(source: Path, target: Path, note: dict) -> None:
    with pymupdf.open("pdf", source.read_bytes()) as before:
        kinds = [] if before.needs_pass else [classify_page(p) for p in before]
        # empty pages and pictures without text ("image_only") have nothing to repair and do not stand in the way
        if "digital" not in kinds or "scanned" in kinds:
            note["reason"] = "not a PDF with real text on every page"
            return
        with pymupdf.open("pdf", source.read_bytes()) as work:
            note["markers"] = _strip_file(work)
            note["tables"], unsure = _repair_tables(work)
            if not note["markers"] and not note["tables"]:
                note["reason"] = "no defects found"
                return
            data = work.tobytes(garbage=0, deflate=True)
        with pymupdf.open("pdf", data) as after:
            why = failed(before, after, data)
            if unsure:
                why.append("the order of the letters in a joined shape is not certain (" + ", ".join(sorted(set(unsure))[:5]) + ")")
            if why:
                note["reason"] = note["warning"] = "; ".join(why)
                return
            old, new = _read(before), _read(after)
            if new != old and new.split() != old.split() and "".join(new.split()) == "".join(old.split()) and len(new.split()) > len(old.split()):
                note["reason"] = "the original is read equally well, with fewer stray spaces"
                return
    target.write_bytes(data)
    note["used"] = True
