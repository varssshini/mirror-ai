"""A lone 1 (or I / l) that is really a letter must not travel as a number token (French, Swedish, Turkish).

OCR reads the French elided article l’ as 1’ (1’autorité, 1’Espace). protect.py then turns the 1 into a number
token, the model never sees the word, and the output reads "I/We have 1 the authority" or "Space 1380".
The check runs on every protected segment: a token whose value is a single 1 / I / l, standing alone (no digit,
letter or decimal before it) and followed directly by an apostrophe and a letter, is put back as plain text so the
model reads the word. French sources are repaired before this (fr_repair.py turns 1’ into l’).

Turkish writes case endings after numbers with an apostrophe (1'inci, 5'te, 2026'da): those stay numbers.
"""
from __future__ import annotations

import re

LANGS = {"fr", "sv", "tr"}

_TOKEN = re.compile(r"⟦(\d+)⟧")
# Turkish suffixes written after a figure: 1'de, 1'den, 1'e, 1'i, 1'in, 1'inci, 1'lik, 1'ler ...
_TR_SUFFIX = re.compile(r"(?:d|t)?(?:a|e|ı|i|u|ü)(?:n|nci|ncı|ncu|ncü|ndan|nden|ndaki|ndeki|da|de|ta|te|dan|den|tan|ten)?$"
                        r"|(?:i|ı|u|ü)nci$|(?:l[ıiuü]k|ler|lar|l[ıiuü])$", re.I)


def enabled(src: str, tgt: str) -> bool:
    return bool(LANGS & {src, tgt}) and not ({"nl", "it", "pl"} & {src, tgt})


def letter_ones(ptext: str, values: list[str], lang: str) -> tuple[str, int]:
    """Return the segment with such tokens written out again, and how many were put back."""
    count = 0

    def repl(m):
        nonlocal count
        k = int(m.group(1))
        if not 0 < k <= len(values) or values[k - 1] not in ("1", "I", "l"):
            return m.group(0)
        before = ptext[max(0, m.start() - 1):m.start()]
        after = ptext[m.end():m.end() + 30]
        if before and (before.isalnum() or before in ".,⟧"):
            return m.group(0)
        word = re.match(r"[’']([^\W\d_]+)", after)
        if not word:
            return m.group(0)
        if lang == "tr" and _TR_SUFFIX.match(word.group(1)):
            return m.group(0)
        count += 1
        return values[k - 1]

    return _TOKEN.sub(repl, ptext), count
