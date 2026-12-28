"""French OCR repair, run on French source text before the numbers are protected (French source only).

1. Elided article read as a digit or another letter: 1’Espace, I’Espace, l Espace, FEspace, LEspace -> l’Espace,
   only when the next word starts with a vowel or h and is a French word (the word list, or a word the document
   itself spells that way).
2. Lost accents: autorite -> autorité, necessaire -> nécessaire, presentes -> présentes, when exactly one accented
   word matches. Two matches (designe: désigne or désigné) -> nothing is changed, the block is flagged.
3. OCR forms of raised ordinals: "5 e étage" -> "5e étage", "1 er" -> "1er", "9 e Amendement" -> "9e Amendement".

Nothing is guessed: every change and every doubt is returned so it can be listed with its page.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

from .fr_words import ACCENTED

TAG = re.compile(r"</?(?:b|i|sup|sub)>")
_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
_VOWEL_START = re.compile(r"^[aeiouyhàâäéèêëîïôöùûüœæAEIOUYHÀÂÄÉÈÊËÎÏÔÖÙÛÜŒÆ]")
_ENGLISH_AFTER_I = {"m", "ve", "ll", "d", "s", "re"}


def strip_accents(w: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", w) if unicodedata.category(c) != "Mn")


def _same_case(model: str, word: str) -> str:
    if model.isupper():
        return word.upper()
    if model[:1].isupper():
        return word[:1].upper() + word[1:]
    return word


class Lexicon:
    """French words known to be right: the built-in list plus the document's own clean words."""

    def __init__(self, texts):
        words = Counter()
        for t in texts:
            words.update(w for w in _WORD.findall(TAG.sub("", t)))
        self.doc = {w.lower() for w, n in words.items() if n >= 2 and len(w) >= 2}
        self.accented: dict[str, set[str]] = {}
        for w in ACCENTED | {w.lower() for w in words if strip_accents(w) != w and len(w) >= 3}:
            self.accented.setdefault(strip_accents(w).lower(), set()).add(w.lower())

    def known(self, w: str) -> bool:
        lw = w.lower()
        return lw in self.doc or lw in ACCENTED

    def accent_options(self, w: str) -> set[str]:
        return {o for o in self.accented.get(strip_accents(w).lower(), set()) if o != w.lower()}


def _apostrophe(texts) -> str:
    joined = " ".join(texts)
    return "’" if joined.count("’") >= joined.count("'") else "'"


def _elision(text: str, lex: Lexicon, apos: str, fixes: list, unsure: list) -> str:
    def word_ok(w: str) -> bool:
        if not _VOWEL_START.match(w):
            return False
        if lex.known(w):
            return True
        opts = lex.accent_options(w)
        return len(opts) == 1

    def repl(m):
        lead, mark, word = m.group(1), m.group(2), m.group(3)
        if mark and lead in "lL":                        # already right
            return m.group(0)
        if mark and lead == "I" and word.lower() in _ENGLISH_AFTER_I:   # English I'm / I've
            return m.group(0)
        if not mark:
            # FEspace / LEspace: only a capitalised word glued to the letter, and the glued form is not a word itself
            if not word[:1].isupper() or word[1:2].isupper() or lex.known(lead + word):
                return m.group(0)
        if not word_ok(word):
            if mark and (lex.known(word) or lex.accent_options(word)):
                unsure.append(m.group(0))
            return m.group(0)
        before = text[:m.start()].rstrip()
        art = ("L" if before == "" or before.endswith((".", "!", "?")) else "l") + apos
        new = art + word
        fixes.append(f"{m.group(0)} -> {new}")
        return new

    pattern = re.compile(r"(?<![\w’'])([1IlFL])([’'])?(?=[^\W\d_])([^\W\d_]+)")
    return pattern.sub(repl, text)


# unaccented words that are right as they are, although an accented twin exists (cote/côte, marche/marché)
VALID_PLAIN = {"cote", "cotes", "tache", "taches", "mais", "pecher", "peche", "foret", "forets", "sale", "sales",
               "interne", "internes", "notre", "votre", "entre", "entree"}


def _final_e(word: str, option: str) -> bool:
    """option differs only by a final é / és: 'taxe' (a tax) or 'taxé' (taxed), 'limite' or 'limité' - both are
    words. Not ambiguous: 'duree' (no French word ends in -ee) and long -ité nouns ('autorite', 'responsabilite')."""
    for end in ("é", "és"):
        if option.endswith(end) and strip_accents(option[:-len(end)]) == option[:-len(end)] \
                and word == option[:-len(end)] + strip_accents(end):
            if word.endswith(("ee", "ees")):
                return False
            if option.endswith(("ité", "ités")) and len(word) >= 8:
                return False
            return True
    return False


def _accents(text: str, lex: Lexicon, fixes: list, unsure: list) -> str:
    def repl(m):
        w = m.group(0)
        if len(w) < 4 or not w.islower() or w in ACCENTED or w in VALID_PLAIN or strip_accents(w) != w:
            return w
        opts = lex.accent_options(w)
        if any(_final_e(w, o) for o in opts):
            unsure.append(f"{w} ({' or '.join(sorted(opts | {w}))})")
            return w
        if len(opts) == 1:
            new = _same_case(w, opts.pop())
            fixes.append(f"{w} -> {new}")
            return new
        if len(opts) > 1:
            unsure.append(f"{w} ({' or '.join(sorted(opts))})")
        return w
    return _WORD.sub(repl, text)


_ORD_SPACE = re.compile(r"(?<![\w.,])(\d{1,3}) (er|re|ère|e|ème|eme|es|ers|res)(?=[\s»)\],;:.]|$)")


def _ordinals(text: str, fixes: list) -> str:
    def repl(m):
        new = m.group(1) + m.group(2)
        fixes.append(f"{m.group(0)} -> {new}")
        return new
    return _ORD_SPACE.sub(repl, text)


def _outside_tags(text: str, fn) -> str:
    """Apply fn to the text between tags, keeping <b>/<i>/<sup>/<sub> where they are."""
    parts = re.split(r"(</?(?:b|i|sup|sub)>)", text)
    return "".join(p if TAG.fullmatch(p) else fn(p) for p in parts)


def repair_text(text: str, lex: Lexicon, apos: str = "’") -> tuple[str, list[str], list[str]]:
    fixes: list[str] = []
    unsure: list[str] = []
    text = _outside_tags(text, lambda t: _elision(t, lex, apos, fixes, unsure))
    text = _outside_tags(text, lambda t: _accents(t, lex, fixes, unsure))
    text = _outside_tags(text, lambda t: _ordinals(t, fixes))
    return text, fixes, unsure


def repair_model(model) -> list[dict]:
    """Repair every French source block (scanned and digital: a digital PDF made by OCR has the same errors).
    Returns job warnings, one per page with changes and one per page with doubts."""
    texts = [p.source for p in model.paragraphs()]
    lex = Lexicon(texts)
    apos = _apostrophe(texts)
    warnings = []
    for pm in model.pages:
        done, doubts = [], []
        for p in pm.paragraphs:
            if not p.translate or (p.rich and p.rich.get("deleted")):
                continue
            new, fixes, unsure = repair_text(p.source, lex, apos)
            if fixes:
                p.source = new
                done += fixes
            if unsure:
                doubts += unsure
                p.flags = p.flags + [f"OCR: unclear word(s), not changed: {', '.join(unsure)}"]
        if done:
            warnings.append({"type": "ocr_repair", "page": pm.number + 1,
                             "message": f"Page {pm.number + 1}: French OCR repaired ({len(done)}): {'; '.join(done[:12])}"
                                        + (" …" if len(done) > 12 else "")})
        if doubts:
            warnings.append({"type": "ocr_uncertain", "page": pm.number + 1,
                             "message": f"Page {pm.number + 1}: unclear OCR, left as written: {'; '.join(doubts[:12])}"
                                        + (" …" if len(doubts) > 12 else "")})
    return warnings
