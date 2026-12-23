"""Figures stay EXACTLY as in the original, in every language (client rulebook, "Dates and numbers", rules 3 and 4;
confirmed by the user on 2026-12-23): $12,500.00 stays $12,500.00, 650.000 TL stays 650.000 TL, 87,35 m2 stays 87,35 m2.

The languages with their own number rules (nl, pl, sv, tr) used to rewrite separators and currency. This step runs
before them: it hides every figure behind a placeholder those rules leave alone, and puts the original text into the
placeholder list afterwards. Dates written with a month name, times and ordinals still go to the language's own rules.
The other languages (fr, it, de, ...) already keep figures as written (protect.py)."""
from __future__ import annotations

import re

from ..languages import nl, pl, sv, tr

_SP = "[ \u00a0\u202f]"
_MONTHS = "|".join(sorted({*map(re.escape, nl.MONTHS + nl.EN_MONTHS + sv.SV_MONTHS), *pl._PL_ALL, *sv._EN_ABBR, "may"},
                          key=len, reverse=True)) + "|" + tr._TR_M
_NUM = rf"\d{{1,3}}(?:{_SP}\d{{3}})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*"
_CUR = r"[$€£₺]|(?:USD|EUR|GBP|SEK|PLN|TRY|CHF|CAD|NOK|DKK|TL|kr|z[łl])(?!\w)"
_NUMERIC_DATE = r"(?<!\d)\d{1,2}([./-])\d{1,2}\1\d{4}(?!\d)"

_SKIP = "|".join([                                                       # left to the language's own rules
    r"https?://\S+|www\.\S+", r"[\w.+-]+@[\w-]+\.[\w.-]+", r"⟦\d+⟧",
    r"(?-i:\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?\b)",      # IBAN: one piece
    r"(?<![\w.,/-])(?:\+\d{1,3}|0)[\d ()-]{6,}\d",                                  # phone numbers: one piece
    r"(?<!\d)\d{1,2}[./-]\d{1,2}[./-]\d{4}(?!\d)", r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)",
    r"(?<![\d-])(?:19|20)\d{6}(?![\d-])",
    rf"(?<!\d)\d{{1,2}}(?:st|nd|rd|th|:[ae])?\s+(?:of\s+)?(?:{_MONTHS})\.?\s*,?\s+\d{{4}}",
    rf"(?<!\w)(?:{_MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\s*,?\s+\d{{4}}",
    r"\b(?:kl\.?|saat)\s*\d{1,2}[.:]\d{2}(?!\d)", r"(?<!\d)\d{1,2}:\d{2}(?!\d)(?:\s*[ap]\.?m\b\.?)?",
    r"(?<![\d.,])\d{1,2}\s*[ap]\.?m\b\.?",
])
_FIGURE = "|".join([
    rf"(?:{_CUR})\s*[-−+]?(?:{_NUM})", rf"(?<![\w.,/-])(?:{_NUM})\s*(?:{_CUR})",        # amounts
    rf"%\s*(?:{_NUM})", rf"(?<![\w.,/-])(?:{_NUM})\s*%",                                   # percentages
    rf"(?<![\w.,/-])(?:{_NUM})\s*(?:[ck]?m[23²³])(?!\w)",                                  # areas, volumes
    rf"(?<![\w.,/:-])\d{{1,3}}(?:{_SP}\d{{3}})+(?:[.,]\d+)?(?![\w/:-]|[.,]\d)",             # 1 234,56
    r"(?<![\w.,/:-])\d+(?:[.,]\d+)+(?![\w/:-])",                                           # 1.234,56 / 5,000 / 7.2
    r"(?<![\w.,/:-])\d{4,}(?![\w/:-]|[.,]\d)",                                             # 5000, years, numbers
])
_RX = re.compile(rf"(?P<skip>{_SKIP})|(?P<fig>{_FIGURE})", re.I)
_MASK = re.compile(r"⟦(\d+)⟧")
_SUP_ORDINAL = re.compile(r"(\d+)<sup>(st|nd|rd|th|er|re|ère|ème|eme|e|:a|:e|º|ª)</sup>", re.I)


def protect(module, text: str, src: str, glossary=None):
    """module.protect(...) of nl / pl / sv / tr, with every figure kept exactly as written. Same return value."""
    if _MASK.search(text):                                               # placeholder signs in the document itself
        return module.protect(text, src, glossary)
    kept: list[str] = []

    def hide(v: str) -> str:
        kept.append(v)
        return f"⟦{len(kept)}⟧"

    def sub(m):
        if m.group("skip") is not None:
            # Dutch only swaps the separator of a numeric date, which would hide its day/month order: keep it as written
            return hide(m.group()) if module is nl and re.fullmatch(_NUMERIC_DATE, m.group()) else m.group()
        return hide(m.group())

    # A superscript ordinal (1<sup>st</sup>) is handled by the language's rules exactly like a plain "1st" (dates,
    # ordinals); where the ordinal stays in the text, its superscript is put back (V39)
    ordinals = [(m.group(1) + m.group(2), m.group()) for m in _SUP_ORDINAL.finditer(text)]
    ptext, values, flags = module.protect(_RX.sub(sub, _SUP_ORDINAL.sub(r"\1\2", text)), src, glossary)
    values = [_MASK.sub(lambda m: kept[int(m.group(1)) - 1], v) for v in values]
    for flat, raised in ordinals:
        rx = re.compile(rf"(?<![\w⟦]){re.escape(flat)}(?!\w)")
        if rx.search(ptext):
            ptext = rx.sub(lambda m: raised, ptext, count=1)
        else:                                                            # the number step hid it whole (Dutch)
            values = [raised if v == flat else v for v in values]
    if module is tr and src == "tr":                                     # figure against the amount in words
        flags = tr.amount_flags(text) + flags
    return ptext, values, flags
