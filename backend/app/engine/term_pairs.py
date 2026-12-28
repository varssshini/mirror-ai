"""One pair of party names in the whole English translation (French source).

The pair is Lessor / Lessee or Landlord / Tenant, never a mix. Which one:
1. the job setting "Party terms" when the user chose one;
2. otherwise the first party word on page 1: before translation from the French word and the glossary
   (bailleur -> Lessor gives Lessor / Lessee), after translation from the first party word of the English page 1.

Before translation the chosen words go into the glossary lock (bailleur, locateur, locataire, preneur, Bailleur
Original), so the model uses them from the start; the prompt text is not changed. After translation every block is
checked: a word of the other pair is replaced, keeping its case (Tenant / TENANT), plural and possessive (Tenant's,
Tenants'), also inside defined terms (Original Lessor). Never touched: sub-tenant, Subtenant, Sublessee and other
words that contain these words, protected names, and lower-case uses ("other tenants of the building"), which may
not mean the party: those are flagged, not changed.
"""
from __future__ import annotations

import re

PAIRS = {"lessor": ("Lessor", "Lessee"), "landlord": ("Landlord", "Tenant")}
SETTING = {"lessor": "lessor", "lessor / lessee": "lessor", "landlord": "landlord", "landlord / tenant": "landlord"}
_OTHER = {"lessor": {"landlord": "lessor", "tenant": "lessee"}, "landlord": {"lessor": "landlord", "lessee": "tenant"}}
_SIDE = {"lessor": ("lessor", 0), "lessee": ("lessor", 1), "landlord": ("landlord", 0), "tenant": ("landlord", 1)}
_EN = re.compile(r"(?<![\w-])(lessor|lessee|landlord|tenant)(?=s?(?![\w-]))", re.I)
_FR = re.compile(r"(?<![\w-])(bailleur|locateur|locataire|preneur)s?(?![\w-])", re.I)
TAG = re.compile(r"</?(?:b|i|sup|sub)>")


def enabled(src: str, tgt: str) -> bool:
    return src == "fr" and tgt == "en"


def chosen(setting: str | None) -> str | None:
    return SETTING.get((setting or "").strip().lower())


def from_source(model, glossary: dict) -> str | None:
    """The pair the glossary gives to the first French party word on page 1."""
    low = {k.casefold(): v for k, v in glossary.items()}
    for pm in model.pages[:1]:
        for p in pm.paragraphs:
            m = _FR.search(TAG.sub("", p.source))
            if m:
                tr = low.get(m.group(1).casefold(), "")
                w = _EN.search(tr)
                if w:
                    return _SIDE[w.group(1).lower()][0]
    return None


def glossary_terms(pair: str) -> dict:
    a, b = PAIRS[pair]
    return {"bailleur": a, "locateur": a, "locataire": b, "preneur": b,
            "bailleur original": f"Original {a}", "locataire original": f"Original {b}"}


def _case(model: str, word: str) -> str:
    if model.isupper():
        return word.upper()
    if model[:1].isupper():
        return word[:1].upper() + word[1:]
    return word


def swap(text: str, pair: str, keep: tuple = ()) -> tuple[str, int, list[str]]:
    """Replace the other pair's words. Returns (text, replacements, lower-case words left for review)."""
    table = _OTHER[pair]
    blocked = []
    for name in keep:
        for m in re.finditer(re.escape(name), text):
            blocked.append(m.span())
    n = 0
    unsure: list[str] = []

    def repl(m):
        nonlocal n
        w = m.group(1)
        new = table.get(w.lower())
        if not new or any(s <= m.start() < e for s, e in blocked):
            return w
        if w.islower():
            unsure.append(w)
            return w
        n += 1
        return _case(w, new)

    return _EN.sub(repl, text), n, unsure


def first_translated(model) -> str | None:
    for pm in model.pages[:1]:
        for p in pm.paragraphs:
            m = _EN.search(TAG.sub("", p.target or "")) if p.translate else None
            while m and m.group(1).islower():
                m = _EN.search(TAG.sub("", p.target), m.end())
            if m:
                return _SIDE[m.group(1).lower()][0]
    return None


def counts(model) -> dict:
    c = {"Lessor": 0, "Lessee": 0, "Landlord": 0, "Tenant": 0}
    for p in model.paragraphs():
        for m in _EN.finditer(TAG.sub("", p.target or "")):
            if not m.group(1).islower():
                c[m.group(1).capitalize()] += 1
    return c


def unify(model, user_pair: str | None, planned: str | None, names: dict) -> list[dict]:
    """Make every English block use one pair. names: {paragraph id: [protected names]} - never changed."""
    pair = user_pair or first_translated(model) or planned
    if not pair:
        return []
    before = counts(model)
    total, pages, unsure_pages = 0, [], {}
    for pm in model.pages:
        for p in pm.paragraphs:
            if not p.target:
                continue
            new, n, unsure = swap(p.target, pair, tuple(names.get(p.id, ())))
            if n:
                p.target = new
                total += n
                if pm.number + 1 not in pages:
                    pages.append(pm.number + 1)
            if unsure:
                p.flags = p.flags + [f"Party term in lower case left as written ({', '.join(sorted(set(unsure)))}); "
                                     f"this document uses {' / '.join(PAIRS[pair])}"]
                unsure_pages.setdefault(pm.number + 1, set()).update(unsure)
    how = "your setting" if user_pair else "page 1"
    found = ", ".join(f"{k} {v}" for k, v in before.items() if v)
    msg = (f"Party terms: chosen pair {' / '.join(PAIRS[pair])} (from {how}), {total} replacement(s)"
           + (f" on pages {', '.join(map(str, pages))}" if pages else "") + (f". Before: {found}." if found else "."))
    out = [{"type": "party_terms", "message": msg, "pages": pages}]
    for page, words in sorted(unsure_pages.items()):
        out.append({"type": "party_terms_review", "page": page,
                    "message": f"Page {page}: party word in lower case not changed ({', '.join(sorted(words))}); check it."})
    return out
