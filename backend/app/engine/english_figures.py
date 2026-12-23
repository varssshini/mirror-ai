"""V42: in an ENGLISH translation every currency amount and area measurement is written the English way, whatever
the source language is (user rules, 2026-12-23).

    28,00 $ -> $28.00      € 1.250,00 -> €1,250.00    1 250,00 zł -> PLN 1,250.00
    204.800,00 TL -> TRY 204,800.00    78 518 kr -> SEK 78,518    41 853 pi² -> 41,853 sq. ft.

Only separators, the position of the symbol and the names of currencies and units change: the digits never do and
nothing is converted. Only a number that carries a currency or an area unit (or is a whole table cell of its own) is
touched, so clause numbers, dates, IDs, IBANs, phone numbers and postal codes stay as they are.
This runs on the finished English text, after translation, so it works the same for every source language.
For every other target language figures stay exactly as in the source (V38, exact_figures.py)."""
from __future__ import annotations

import re

_SP = "[ \u00a0\u202f]"
_NUM = rf"(?:\d{{1,3}}(?:(?:{_SP}|[.,'’])\d{{3}})+(?:[.,]\d{{1,2}})?(?!\d)|\d+(?:[.,]\d+)?)"
_DASH = r"(?:[.,]\s?[-–—‐‑\u00ad]{1,2})?"                     # "650.000,-TL": no decimals
_STRONG = rf"(?:\d{{1,3}}(?:(?:{_SP}|\.)\d{{3}})+(?:,\d{{1,2}})?|\d+,\d{{2}})"   # safe as the first end of a range

# written currency -> (what goes in front of the number, is it a code (needs a space), key for a warning)
_NAMES = [
    (r"CA\$|C\$|\$\s?CAD?\b|\$\s?CDN\b", "CA$", False, None),
    (r"US\$|\$\s?USD?\b", "US$", False, None),
    (r"USD|U\.S\.\s?dollars?|US\s+dollars?", "USD", True, None),
    (r"CAD|Canadian\s+dollars?|dollars?\s+canadiens?", "CAD", True, None),
    (r"\$|(?i:dollars?)", "$", False, "$"),
    (r"€|(?i:euros?)(?!\w)", "€", False, None),
    (r"EUR", "EUR", True, None),
    (r"£|(?i:pounds?\s+sterling)", "£", False, None),
    (r"GBP", "GBP", True, None),
    (r"₺|TL|TRY|(?i:Turkish\s+(?:liras?|lire))", "TRY", True, None),
    (r"SEK|(?i:(?:Swedish\s+)?(?:kronor|krona))", "SEK", True, None),
    (r"PLN|(?i:(?:Polish\s+)?(?:zlotys|zloty|złotych|złote|złoty))", "PLN", True, None),
    (r"z[łl]", "PLN", True, "zł"),
    (r"CHF|(?i:Swiss\s+francs?)", "CHF", True, None),
    (r"NOK", "NOK", True, None),
    (r"DKK", "DKK", True, None),
    (r"kr", "kr", True, "kr"),
]
_CUR = "(?:" + "|".join(f"(?:{rx})" for rx, *_ in _NAMES) + r")(?![^\W\d_])"
_CUR_BEFORE = r"(?:CA\$|C\$|US\$|[$€£₺]|(?<![^\W\d_])(?:USD|EUR|GBP|SEK|PLN|TRY|CHF|CAD|NOK|DKK|TL|kr(?=\s?\d)))"
_MULT = r"(?:millions?|milliards?|billions?|thousand|bn|mn|M(?![^\W\d_])|k(?![^\W\d_r])|k(?=€)|M(?=[€$£]|kr|SEK)|t(?=kr))"
_MONEY = re.compile(
    rf"(?<![\w.,/])(?:(?P<first>{_STRONG})(?P<join>\s*(?:to|and|or|[-–])\s*))?"
    rf"(?P<sign>[-−])?(?P<num>{_NUM}){_DASH}(?:\s*(?P<mult>{_MULT}))?[\s\u00a0\u202f\u00ad-]*(?P<cur>{_CUR})(?!\d)"
    rf"(?:\.(?=\s+[a-z]))?"
    rf"|(?P<sign2>[-−])?(?P<cur2>{_CUR_BEFORE}){_SP}*(?P<num2>{_NUM}){_DASH}(?:\s*(?P<mult2>{_MULT}))?")

# areas: written form -> English form (None = already fine, only the number is rewritten)
_UNITS = [
    (r"pi(?:²|2(?!\d)|<sup>2</sup>)|p²|pi\.?\s?ca\.?(?!\w)|(?<![\w.])p\.\s?c\.(?!\w)", "sq. ft."),
    (r"(?i:pieds?\s+carrés?)", "square feet"),
    (r"(?i:mètres?\s+carrés?|metrekare|metry?\s+kwadratow(?:e|ych)|vierkante\s+meters?|kvadratmeter|metri\s+quadr(?:ati|i))", "square metres"),
    (r"kvm(?!\w)|mkw\.?(?!\w)|m\.?\s?kw\.(?!\w)|mq(?!\w)", "sq. m"),
    (r"m(?:²|2(?!\d)|<sup>2</sup>)|SF(?!\w)|sq\.?\s?(?:ft|m)\.?(?!\w)|sqm(?!\w)|(?i:square\s+(?:feet|foot|met(?:re|er)s?))", None),
]
_UNIT = "(?:" + "|".join(f"(?:{rx})" for rx, _ in _UNITS) + ")"
_AREA = re.compile(rf"(?<![\w.,/])(?P<num>{_NUM})(?P<gap>{_SP}*)(?P<unit>(?<![^\W\d_]){_UNIT})")
_AFTER_UNIT = re.compile(rf"(?P<head>(?<![^\W\d_]){_UNIT}\s*\)?\s*:\s*)(?P<num>{_NUM})(?![\d/-])")
_FRENCH_UNIT = [(re.compile(rf"(?<![^\W\d_])(?:{rx})"), new) for rx, new in _UNITS if new]
_CELL = re.compile(rf"(?:\d{{1,3}}(?:(?:{_SP}|\.)\d{{3}})+(?:,\d{{1,2}})?|\d+,\d{{2}})")
_TAGS = re.compile(r"</?(?:b|i)>")


def number(raw: str) -> str:
    """The same digits with a comma for thousands and a point for decimals. Running it twice changes nothing."""
    s = re.sub(rf"{_SP}|['’]", "", raw)
    seps = [c for c in s if c in ".,"]
    dec = ""
    if seps:
        head, _, tail = s.rpartition(seps[-1])
        # one kind of separator before exactly three digits is a thousands mark: 1.250 / 1,250 / 1.250.000
        thousands = len(tail) == 3 and len(set(seps)) == 1 and head != "0"
        if not thousands:
            s, dec = head, tail
    digits = re.sub(r"[.,]", "", s)
    if len(digits) > 3 and not digits.startswith("0"):
        parts = []
        while len(digits) > 3:
            digits, parts = digits[:-3], [digits[-3:]] + parts
        digits = ",".join([digits] + parts)
    return digits + ("." + dec if dec else "")


def _currency(written: str, src: str) -> tuple[str, bool, str | None]:
    for rx, out, code, warn in _NAMES:
        if re.fullmatch(rx, written):
            if out == "kr" and src == "sv":
                return "SEK", True, "kr"
            return out, code, warn
    return written, True, None


def _mult(word: str | None) -> str:
    if not word:
        return ""
    if word in ("k", "M"):
        return word
    return {"millions": " million", "million": " million", "mn": " million", "M": "M", "t": " thousand",
            "milliard": " billion", "milliards": " billion", "billions": " billion", "bn": " billion"}.get(word, " " + word)


def convert(text: str, src: str) -> tuple[str, set[str]]:
    """-> (text with English currency and area notation, bare symbols that had to be interpreted or kept)."""
    ambiguous: set[str] = set()
    if not text or not re.search(r"\d|pi|carré", text):
        return text, ambiguous

    # units first: "pi<sup>2</sup>" becomes "sq. ft." before anything reads its "2" as a number
    def area(m):
        return number(m.group("num")) + (m.group("gap") or " ") + m.group("unit")

    text = _AREA.sub(area, text)
    for rx, new in _FRENCH_UNIT:
        text = rx.sub(new, text)
    text = re.sub(r"(\d)(sq\. |square )", r"\1 \2", text)
    text = text.replace("sq. ft..", "sq. ft.")               # "pi²." at the end of a sentence
    text = _AFTER_UNIT.sub(lambda m: m.group("head") + number(m.group("num")), text)

    def money(m):
        first = m.group("num") is not None
        cur = m.group("cur") if first else m.group("cur2")
        out, code, warn = _currency(cur, src)
        if warn:
            ambiguous.add(warn)

        def one(num, sign="", mult=None):
            tail = " million" if code and mult == "M" else _mult(mult)
            return f"{sign}{out}{' ' if code else ''}{number(num)}{tail}"

        if first:
            value = one(m.group("num"), m.group("sign") or "", m.group("mult"))
            return one(m.group("first")) + m.group("join") + value if m.group("first") else value
        return one(m.group("num2"), m.group("sign2") or "", m.group("mult2"))

    return _MONEY.sub(money, text), ambiguous


# ---------------------------------------------------------------- amount in words against the figure
_UNIT_WORDS = {w: n for n, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen".split())}
_TENS = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_SCALES = {"thousand": 1000, "million": 10 ** 6, "billion": 10 ** 9}
_WORD = "(?:" + "|".join([*_UNIT_WORDS, *_TENS, *_SCALES, "hundred", "and"]) + ")"
_WORDS = re.compile(rf"(?<![\w-]){_WORD}(?:[\s-]+{_WORD})*(?![\w-])", re.I)
_FIGURE_AFTER = re.compile(r"[^()\d.;]{0,40}\(\s*[^()\d]{0,6}(\d[\d,]*(?:\.\d+)?)")
_FIGURE_BEFORE = re.compile(r"(\d[\d,]*(?:\.\d+)?)[^()\d.;]{0,30}\(\s*$")


def words_value(words: str) -> int | None:
    total = current = 0
    seen = False
    for w in re.split(r"[\s-]+", words.lower()):
        if w == "and" or not w:
            continue
        seen = True
        if w in _UNIT_WORDS:
            current += _UNIT_WORDS[w]
        elif w in _TENS:
            current += _TENS[w]
        elif w == "hundred":
            current = (current or 1) * 100
        elif w in _SCALES:
            total, current = total + (current or 1) * _SCALES[w], 0
    return total + current if seen else None


def disagreement(text: str) -> str | None:
    """'two hundred liras (TRY 300.00)': the figure is kept; say that words and figure differ."""
    plain = re.sub(r"<[^>]+>", "", text or "")
    for m in _WORDS.finditer(plain):
        value = words_value(m.group())
        if value is None or value < 100:                  # "thirty (30) days" style short numbers are left alone
            continue
        f = _FIGURE_AFTER.match(plain, m.end()) or _FIGURE_BEFORE.search(plain[:m.start()])
        if f and int(float(f.group(1).replace(",", ""))) != value:
            return f"Amount in words ({m.group().strip()}) does not agree with the figure ({f.group(1)}); the figure was kept"
    return None


# ---------------------------------------------------------------- before translation
def prepare(model) -> None:
    """A French "pi<sup>2</sup>" becomes "pi²" before translation: "sq. ft." has no raised 2, and the AI must not be
    asked to keep one (rule 10)."""
    for p in model.paragraphs():
        p.source = re.sub(r"(?<![^\W\d_])(pi|p)\s?<sup>\s?2\s?</sup>", "\\1²", p.source)


# ---------------------------------------------------------------- the whole document
def apply(model, src: str) -> list[dict]:
    """Rewrite the figures of an English translation in place. Returns the document warnings (with page numbers)."""
    bare: dict[str, set[int]] = {}
    disagree: set[int] = set()
    for pm in model.pages:
        for p in pm.paragraphs:
            if p.fit.get("layout_deferred") or p.fit.get("kept") or (p.rich and p.rich.get("deleted")):
                continue                                  # these keep the original pixels
            text = p.target if p.translate and p.target else p.source
            new, seen = convert(text, src)
            cell = _TAGS.sub("", new).strip()
            if _CELL.fullmatch(cell) and not cell.startswith("0"):        # a figure alone in a table cell
                new = new.replace(cell, number(cell))
            for symbol in seen:
                bare.setdefault(symbol, set()).add(pm.number + 1)
            if new != text:
                p.target, p.translate = new, True
            problem = disagreement(new)
            if problem:
                p.flags = p.flags + [f"Check: {problem}"]
            if problem or any("does not match the amount in words" in f for f in p.flags):
                disagree.add(pm.number + 1)

    def pages(ns):
        return ", ".join(map(str, sorted(ns)))

    said = {"$": "'$' does not say which dollar (U.S., Canadian, ...): kept as '$'",
            "zł": "'zł' was written as PLN",
            "kr": "'kr' does not say which krona or krone: written as SEK for a Swedish document, otherwise kept as 'kr'"}
    warnings = [{"type": "currency", "pages": sorted(ns), "message": f"Currency check: {said[s]} (page {pages(ns)})."}
                for s, ns in bare.items()]
    if disagree:
        warnings.append({"type": "currency", "pages": sorted(disagree),
                         "message": f"Amount in words and figures do not agree; the figures were kept (page {pages(disagree)})."})
    return warnings
