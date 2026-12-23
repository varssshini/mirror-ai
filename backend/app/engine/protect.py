"""Stage 2 - protect what the AI must never change.

Blanks (____), dot leaders (.....), check boxes, numbers, amounts, dates, e-mail
addresses and URLs are swapped for tokens like ⟦3⟧ before translation and put
back afterwards. That keeps every placeholder in place and makes it impossible
for the model to alter an amount or an article number."""
from __future__ import annotations

import re

TOKEN = re.compile(r"⟦(\d+)⟧")
TAG = re.compile(r"</?(?:b|i|sup|sub)>")

_PATTERNS = [
    r"_{2,}(?:\s*[/.\-]\s*_{2,})*",                       # blanks: ______ or __/__/____
    r"\.{4,}|…{2,}|(?:\. ){3,}\.",                          # dot leaders
    r"[☐☑☒□■▢◻◼✓✔✗✘]",                                      # check boxes
    r"[�-]+",                              # glyphs with no Unicode value: keep as is
    r"[\w.+-]+@[\w-]+\.[\w.-]+",                            # e-mails
    r"(?:https?://|www\.)\S+",                              # URLs
    r"\d{1,3}(?:[   ]\d{3})+(?:[.,]\d+)?",            # 1 150,00 / 12 500
    r"[A-Z]{1,4}[-/]?\d[\w\-/.]*",                          # references: BH-2027-0142, T3, N12
    r"\d[\d\-/.,:]*\d|\d",                                  # 89-462, 1989, 05/02/2027, 68,50, 14
]
_ORDINAL = re.compile(r"^\d+(?:er|re|e|ère|ème|eme|nd|nde|è|°|º|ª|st|th|rd)$", re.I)
_RX = re.compile("|".join(f"(?:{p})" for p in _PATTERNS))


def _ocr_noise(text: str, s: int, e: int) -> bool:
    """A lone digit that is really a misread letter: 'r3gles', or '4' for 'à' in 'enlève 4 ses frais'."""
    if e - s != 1:
        return False
    before, after = text[max(0, s - 1):s], text[e:e + 1]
    if before.isalpha() and after.isalpha():
        return True
    return bool(re.search(r"[^\W\d_]{2,} $", text[max(0, s - 20):s]) and re.match(r" [^\W\d_]", text[e:e + 2])
                and text[e + 1:e + 2].islower())


def protect(text: str, ocr: bool = False) -> tuple[str, list[str]]:
    """Return text with tokens and the list of protected strings (index = token number).
    ocr=True (scanned pages): lone digits that look like misread letters are left in the
    text for the model to read in context."""
    values: list[str] = []
    out, pos = [], 0
    for m in _RX.finditer(text):
        s, e = m.span()
        val = m.group(0)
        if ocr and val.isdigit() and _ocr_noise(text, s, e):
            continue
        # don't protect ordinals like "1er" / "2e" (they need translating to 1st / 2nd)
        tail = re.match(r"(?:<sup>)?([^\W\d_]+)", text[e:])          # 1er, also 1<sup>er</sup>
        if tail and _ORDINAL.match(val + tail.group(1)):
            continue
        if re.fullmatch(r"[A-Z]{1,4}", val):
            continue
        out.append(text[pos:s])
        out.append(f"⟦{len(values) + 1}⟧")
        values.append(val)
        pos = e
    out.append(text[pos:])
    return "".join(out), values


def restore(text: str, values: list[str]) -> str:
    return TOKEN.sub(lambda m: values[int(m.group(1)) - 1] if 0 < int(m.group(1)) <= len(values) else m.group(0), text)


def check(source_protected: str, target: str) -> list[str]:
    """Problems with a translated segment (empty list = OK)."""
    problems = []
    src_tokens = sorted(TOKEN.findall(source_protected))
    tgt_tokens = sorted(TOKEN.findall(target))
    if src_tokens != tgt_tokens:
        missing = set(src_tokens) - set(tgt_tokens)
        extra = set(tgt_tokens) - set(src_tokens)
        if missing:
            problems.append("missing placeholders " + ", ".join(f"⟦{t}⟧" for t in sorted(missing)))
        if extra or len(tgt_tokens) != len(src_tokens):
            problems.append("placeholders duplicated or invented")
    if not target.strip():
        problems.append("empty translation")
    if not tags_balanced(target):
        problems.append("broken bold/italic tags")
    return problems


def tags_balanced(text: str) -> bool:
    stack = []
    for t in TAG.findall(text):
        name = t.strip("</>")
        if t.startswith("</"):
            if not stack or stack[-1] != name:
                return False
            stack.pop()
        else:
            stack.append(name)
    return not stack


def needs_translation(protected_text: str) -> bool:
    plain = TAG.sub("", TOKEN.sub("", protected_text))
    return bool(re.search(r"[^\W\d_]{2,}", plain))
