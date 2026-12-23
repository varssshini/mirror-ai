"""V46: ordinal numbers get the right ending (1st, 2nd, 3rd, 4th, 11th, 21st) in every translation.

The AI often sees a placeholder instead of the number, so it cannot know the ending and writes "1th" or "13nd". This
runs on the finished text, when the number is back. Only the ending changes, never the digits. A raised ending stays
raised. English endings are corrected whatever the target language is; French and Dutch have their own wrong forms."""
from __future__ import annotations

import re

_NUM = r"(?<![\w.,/])(?P<num>\d{1,3}(?:,\d{3})+|\d+)"
_GAP = r"(?P<gap>(?:</(?:b|i)>)?(?:<(?:b|i)>)?<sup>|(?:</(?:b|i)>)?(?:<(?:b|i)>)?)"
_ENGLISH = re.compile(rf"{_NUM}{_GAP}(?P<end>st|nd|rd|th)(?![^\W_])", re.I)
_SPACED = re.compile(r"(?<![\w.,/])(\d+)[ \u00a0\u202f]+(?=(?:<sup>)?(?:nd|rd|th)(?![\w.]))")           # "2 nd" -> "2nd"
_UK_POSTCODE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s$")                              # "SW1A 5ND" is not an ordinal

# "the 13. month": the source's ordinal point left in English. Only after such a word, so a list number is never touched
_POINT = re.compile(r"\b(?P<lead>(?:the|each|every|of|in|on|from|for|until|this)\s+(?:<b>|<i>)?)(?P<num>\d{1,3})\."
                    r"(?P<gap>(?:</b>|</i>)?\s+)(?=(?:lease |rental |rent |contract |calendar |business |working )?"
                    r"(?:floor|storey|story|year|month|quarter|week|day|instal?lment|amendment|extension|renewal)\b)", re.I)

_FEMININE = (r"(?:année|page|partie|tranche|phase|période|clause|annexe|semaine|échéance|mensualité|ligne|catégorie|"
             r"classe|option|modification|prolongation|reconduction|fois|rue|avenue)")
_FRENCH = re.compile(rf"(?<![\w.,/])1(?P<sup><sup>)?(?:i?ème|i?eme|e)(?P<close></sup>)?(?=\s+(?:(?P<fem>{_FEMININE}\b)|[^\W\d_]))", re.I)
_DUTCH = re.compile(r"(?<![\w.,/])(?P<num>\d+)(?P<gap>(?:<sup>)?)(?P<end>ste|de)(?![^\W_])")


def english(n: int) -> str:
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def dutch(n: int) -> str:
    last = n % 100
    return "ste" if last in (0, 1, 8) and n or last >= 20 else "de"


def fix(text: str, tgt: str, src: str = "") -> str:
    """The same text with correct ordinal endings. Running it twice changes nothing."""
    if not text or not re.search(r"\d", text):
        return text

    def ending(m):
        num, end = m.group("num"), m.group("end")
        if end.isupper() and (len(num) == 4 or _UK_POSTCODE.search(text[:m.start()])):     # postal codes: 1012TH, SW1A 5ND
            return m.group()
        right = english(int(num.replace(",", "")))
        return num + m.group("gap") + (end if end.lower() == right else right.upper() if end.isupper() else right)

    if tgt == "en":
        text = _SPACED.sub(r"\1", text)
        text = _POINT.sub(lambda m: m.group("lead") + m.group("num") + english(int(m.group("num"))) + m.group("gap"), text)
    text = _ENGLISH.sub(ending, text)
    if tgt == "fr":
        text = _FRENCH.sub(lambda m: "1" + (m.group("sup") or "") + ("re" if m.group("fem") else "er") + (m.group("close") or ""), text)
    elif tgt == "nl":
        text = _DUTCH.sub(lambda m: m.group("num") + m.group("gap") + dutch(int(m.group("num"))), text)
    return text


def apply(model, tgt: str, src: str) -> None:
    for p in model.paragraphs():
        if p.translate and p.target and not (p.fit.get("layout_deferred") or p.fit.get("kept")):
            p.target = fix(p.target, tgt, src)
