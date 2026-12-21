"""Turkish source only: repair typical OCR damage BEFORE the text is protected and sent to the model.

Nothing here is a guess that stays hidden: every repair and every doubtful word becomes a warning with its page.
Rules (general, not tied to one document):
  * word start `1$ I$ l$ I; 1;` is `İş` (1$ Merkezi -> İş Merkezi);
  * inside a word `$ }` (and `j` between vowels or before a consonant) are `ş`, `6 b` are `ö`, `0` is `ö` or `o`;
    a word is changed only when exactly one reading is a known Turkish word (word list in tr_words.py);
    otherwise it is left as it is and reported (so are words with other damage marks such as ^ ? §);
  * a lone `8` directly before Blok / Block is the letter B;
  * `BE5` is `BEŞ`;
  * an amount in words is read (also joined and garbled: İKİYÜZDÖRTBİNSEKİZYÜZ), compared with the figure next to it,
    and rewritten in English from the FIGURE (the figure wins); an unreadable one is only reported.
"""
from __future__ import annotations

import re

from . import tr_words

_DAMAGE = "$}^?§\\|~`"
_LETTERS = "A-Za-zÇĞİÖŞÜçğıöşüÂâÎîÛû"
_WORD = re.compile(rf"[{_LETTERS}0-9$}}^?§\\|~`]+")
_TAG = re.compile(r"(</?[bi]>)")


def tr_lower(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def tr_upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


# ---------------------------------------------------------------- one word
_OPTIONS = {"j": "ş", "6": "ö", "b": "ö", "0": "öo", "$": "ş", "}": "ş"}
_VOWELS = set("aeıioöuüâîû")
_MUST_CHANGE = set("$}^?§\\|~`")


def _restore_case(original: str, fixed: str) -> str:
    letters = [c for c in original if c.isalpha()]
    if letters and all(c == c.upper() for c in letters):
        return tr_upper(fixed)
    if original[:1].isupper() or original[:1] in "İI":
        return tr_upper(fixed[:1]) + fixed[1:]
    return fixed


def _slot(word: str, i: int) -> bool:
    c = word[i]
    if c not in _OPTIONS:
        return False
    if c == "j":                     # ş only between vowels or before a consonant
        prev, nxt = word[i - 1:i], word[i + 1:i + 2]
        return bool(nxt) and ((prev in _VOWELS and nxt in _VOWELS) or (nxt.isalpha() and nxt not in _VOWELS))
    return 0 < i or c in "$}"


def repair_word(word: str):
    """-> (repaired word, state) with state in 'ok' (unchanged, fine), 'fixed', 'unsure' (damaged, left as it is)."""
    low = tr_lower(word)
    if not re.search(rf"[{_LETTERS}]", word) or tr_words.known(low):
        return word, "ok"
    damaged = any(c in _MUST_CHANGE for c in low) or bool(re.search(rf"[{_LETTERS}][0-9]|[0-9][{_LETTERS}]", low))
    slots = [i for i in range(len(low)) if _slot(low, i)]
    found = set()

    def walk(k, cur):
        if k == len(slots):
            if cur != low and tr_words.known(cur):
                found.add(cur)
            return
        pos = slots[k]
        ch = low[pos]
        for alt in ([] if ch in _MUST_CHANGE else [ch]) + list(_OPTIONS[ch]):
            walk(k + 1, cur[:pos] + alt + cur[pos + 1:])

    if 0 < len(slots) <= 6:
        walk(0, low)
    if len(found) == 1:
        return _restore_case(word, found.pop()), "fixed"
    return word, "unsure" if damaged else "ok"


# ---------------------------------------------------------------- a piece of text without tags
_IS = re.compile(rf"(?<![\w$])[1Il|][$;§](?=[a-zçğıöşü]|\s+[A-ZÇĞİÖŞÜ])")
_BLOK = re.compile(r"(?<![\d.,/])8(?=\s?(?:Blok|Block|BLOK|BLOCK)\b)")
_BES = re.compile(r"\bBE5\b")


def _repair_plain(text: str, fixes: list, unsure: list) -> str:
    def is_(m):
        tail = text[m.end():m.end() + 12]
        word = re.match(rf"\s*([{_LETTERS}]+)", tail)
        out = "İŞ" if word and word.group(1).isupper() and len(word.group(1)) > 1 else "İş"
        fixes.append((m.group(), out))
        return out

    text = _IS.sub(is_, text)

    def blok(m):
        fixes.append(("8 Blok", "B Blok"))
        return "B"

    text = _BLOK.sub(blok, text)

    def bes(m):
        fixes.append(("BE5", "BEŞ"))
        return "BEŞ"

    text = _BES.sub(bes, text)

    def word(m):
        w = m.group()
        fixed, state = repair_word(w)
        if state == "fixed" and fixed != w:
            fixes.append((w, fixed))
        elif state == "unsure":
            unsure.append(w)
        return fixed

    return _WORD.sub(word, text)


def repair_text(text: str):
    """-> (text, [(before, after)], [unsure words])"""
    fixes: list = []
    unsure: list = []
    parts = _TAG.split(text)
    out = [p if _TAG.fullmatch(p) else _repair_plain(p, fixes, unsure) for p in parts]
    return "".join(out), fixes, unsure


# ---------------------------------------------------------------- amounts in words
_FOLD = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "İ": "i", "I": "i", "ö": "o", "ş": "s", "ü": "u",
                       "Ç": "c", "Ğ": "g", "Ö": "o", "Ş": "s", "Ü": "u", "â": "a", "î": "i", "û": "u"})
_WILD = set("^?$}§\\|~`")
_NUMS = {"sifir": 0, "bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9,
         "on": 10, "yirmi": 20, "otuz": 30, "kirk": 40, "elli": 50, "altmis": 60, "yetmis": 70, "seksen": 80,
         "doksan": 90, "yuz": 100, "bin": 1000, "milyon": 10 ** 6, "milyar": 10 ** 9}
_TAILS = ["turklirasi", "turklira", "lirasi", "lira", "tl"]
_HEADS = ["yalnizca", "yalniz"]


def _fold(s: str) -> str:
    s = s.translate(_FOLD).lower()
    return "".join(c for c in s if c.isalnum() or c in _WILD)


def _lev(a: str, b: str) -> float:
    """Edit distance; a damage mark in `a` stands for any one letter at half the price."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            sub = 0 if ca == cb else (.5 if ca in _WILD else 1)
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + sub))
        prev = cur
    return prev[-1]


def _combine(seq: list[str]):
    total = cur = 0
    for w in seq:
        v = _NUMS[w]
        if w in ("bin", "milyon", "milyar"):
            total += (cur or 1) * v
            cur = 0
        elif w == "yuz":
            cur = (cur or 1) * 100
        else:
            cur += v
    return total + cur


def read_words(words: str):
    """Turkish amount in words, clean or damaged -> (integer, cost) or None. cost 0 = every word exact."""
    s = _fold(re.split(r"kuru[sş]|kurus", words, flags=re.I)[0])
    if not s:
        return None
    INF = 99
    n = len(s)
    best = [(INF, None)] * (n + 1)
    # optional head word (yalnızca)
    starts = {0: (0, [])}
    for h in _HEADS:
        if len(s) > len(h) and _lev(s[:len(h)], h) <= 1:
            starts.setdefault(len(h), (_lev(s[:len(h)], h), []))
    for st, (c0, seq0) in starts.items():
        best[st] = min(best[st], (c0, seq0), key=lambda t: t[0])
    for pos in range(n):
        cost, seq = best[pos]
        if cost >= INF:
            continue
        for w in _NUMS:
            for end in range(pos + max(1, len(w) - 1), min(n, pos + len(w) + 1) + 1):
                c = _lev(s[pos:end], w)
                if c <= (0 if len(w) <= 2 else 1.01 if len(w) <= 4 else 1.51) and cost + c < best[end][0]:
                    best[end] = (cost + c, seq + [w])
    result = None
    for pos in range(1, n + 1):
        cost, seq = best[pos]
        if cost >= INF or not seq:
            continue
        rest = s[pos:]
        tail = 0.0 if not rest else min(_lev(rest, t) for t in _TAILS)
        if rest and tail > max(1.5, len(rest) / 4):
            continue
        total = cost + tail
        if result is None or total < result[0]:
            result = (total, seq)
    if result is None or result[0] > max(2.0, len(s) / 6):
        return None
    return _combine(result[1]), result[0]


_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def english_words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return _ONES[n // 100] + " hundred" + (" " + english_words(n % 100) if n % 100 else "")
    for size, name in ((10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")):
        if n >= size:
            return english_words(n // size) + " " + name + (" " + english_words(n % size) if n % size else "")
    return str(n)


_FIG = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?"
_AMOUNT = re.compile(rf"(?P<head>(?:(?P<a>{_FIG})\s*(?:TL|₺|TRY)|(?:TL|₺|TRY)\s*(?P<b>{_FIG}))\s*\(\s*)"
                     rf"(?P<w>[^()\n]{{3,160}}?)(?P<tail>\s*\))", re.I)


def repair_amounts(text: str):
    """-> (text, notes). Words that parse are rewritten in English from the figure whenever they were damaged or
    disagree with it; exact matches are left to the model. Words that cannot be read are only reported."""
    notes: list = []

    def sub(m):
        raw = m.group("a") or m.group("b")
        ip, _, dec = raw.partition(",")
        figure = int(ip.replace(".", ""))
        got = read_words(m.group("w"))
        if got is None:
            notes.append(f"amount in words could not be read, check it against {raw}: {m.group('w').strip()}")
            return m.group()
        value, cost = got
        if value == figure and cost == 0:
            return m.group()
        text_en = english_words(figure).capitalize() + " Turkish Liras"
        if dec and dec.strip("0"):
            text_en += f" and {english_words(int(dec[:2].ljust(2, '0')))} kuruş"
        if value != figure:
            notes.append(f"amount in words ({m.group('w').strip()} = {value:,}) differs from the figure {raw}; "
                         f"the figure was used (the sign ₺ is often misread as 6)")
        else:
            notes.append(f"damaged amount in words rewritten from the figure {raw}: {m.group('w').strip()}")
        return m.group("head") + text_en + m.group("tail")

    return _AMOUNT.sub(sub, text), notes


# ---------------------------------------------------------------- a whole model
def repair_model(model, max_listed: int = 6) -> list[dict]:
    """Repair the source text of the scanned pages in place. -> job warnings (one per page and kind)."""
    warnings: list[dict] = []
    for pm in model.pages:
        if pm.kind != "scanned":
            continue
        fixed_pairs, unsure_words, amount_notes = [], [], []
        for p in pm.paragraphs:
            if p.rich and p.rich.get("deleted"):
                continue
            text, fixes, unsure = repair_text(p.source)
            text, notes = repair_amounts(text)
            if text != p.source:
                p.source = text
            for f in fixes:
                fixed_pairs.append(f)
            unsure_words.extend(unsure)
            for note in notes:
                amount_notes.append(note)
                p.flags = p.flags + [f"Number in words: {note}"]
        page = pm.number + 1
        if fixed_pairs:
            shown = "; ".join(f"{a} -> {b}" for a, b in fixed_pairs[:max_listed])
            more = f" (+{len(fixed_pairs) - max_listed} more)" if len(fixed_pairs) > max_listed else ""
            warnings.append({"type": "ocr_repair", "page": page,
                             "message": f"Page {page}: {len(fixed_pairs)} damaged OCR word(s) repaired: {shown}{more}."})
        if unsure_words:
            shown = ", ".join(dict.fromkeys(unsure_words[:max_listed * 2]))
            warnings.append({"type": "ocr_uncertain", "page": page,
                             "message": f"Page {page}: {len(unsure_words)} unclear OCR word(s) left as they are, "
                                        f"please check: {shown}."})
        for note in amount_notes:
            warnings.append({"type": "amount_repair", "page": page, "message": f"Page {page}: {note}."})
    return warnings
