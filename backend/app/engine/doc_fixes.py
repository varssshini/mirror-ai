"""Document-level fixes for Swedish, French and Turkish jobs (Part B). Called from pipeline.py for those languages
only; Dutch, Italian and Polish never reach this file.

  print_artifacts  browser print header / footer (file name, imap:// or http address, date and time, 1/13) is not
                   content: left exactly as it is (not translated, not erased)
  unify_repeats    text repeated on most pages (footer sentence, agreement number) read the same way everywhere:
                   OCR variants are matched fuzzily, the most frequent form wins and is translated once
  repair_ibans     IBANs with letters in digit positions (S->5, O->0, I/l->1), checked with mod 97
  all_or_nothing   a sentence that runs over several blocks is never half original, half translated
  erase_margin     scan cleaning gets a slightly wider erase box (pixels) so no first or last letter is left
  review_warnings  every block kept in the original language and every repaired or doubtful number, with its page
"""
from __future__ import annotations

import copy
import difflib
import re
from collections import Counter, defaultdict

import pymupdf

LANGS = {"sv", "fr", "tr"}


def enabled(src: str, tgt: str) -> bool:
    return bool(LANGS & {src, tgt})


def _plain(text: str) -> str:
    return re.sub(r"</?[bi]>", "", text or "").strip()


def _keep(p, reason: str):
    """Keep a block in the original language: not translated, not erased, not retyped."""
    p.translate = False
    p.fit = {**(p.fit or {}), "layout_deferred": True, "kept": True, "reason": reason}


# ---------------------------------------------------------------- B3 print header / footer
_URL = re.compile(r"\b(?:imap|https?|file|ftp)://|\bwww\.|about:blank", re.I)
_STAMP_TIME = re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4},?\s+\d{1,2}[:.]\d{2}\b")
_COUNTER = re.compile(r"^\s*(?:\d{1,3}\s*/\s*\d{1,3}|(?:page|sayfa|sida|page)\s*\d{1,3}\s*(?:/|of|av|sur|/)\s*\d{1,3})\s*$", re.I)
_FILE = re.compile(r"\.(?:pdf|docx?|html?|eml|msg)\b", re.I)
BAND = 0.07


def print_artifacts(model) -> list[dict]:
    """Blocks in the top/bottom band of a page that are a browser print header or footer. -> warnings"""
    warnings = []
    for pm in model.pages:
        band = BAND * pm.height
        edge = [p for p in pm.paragraphs if p.bbox[3] <= band or p.bbox[1] >= pm.height - band]
        anchors = [p for p in edge if _URL.search(_plain(p.source)) or _STAMP_TIME.search(_plain(p.source))
                   or _COUNTER.match(_plain(p.source)) or _FILE.search(_plain(p.source))]
        if not anchors:
            continue
        rows = [(a.bbox[1], a.bbox[3]) for a in anchors]
        hit = []
        for p in edge:
            y0, y1 = p.bbox[1], p.bbox[3]
            if p in anchors or any(min(y1, b) - max(y0, a) > 0.4 * min(y1 - y0, b - a) for a, b in rows):
                if p.translate or not p.fit.get("kept"):
                    _keep(p, "print header/footer")
                    hit.append(p)
        if hit:
            warnings.append({"type": "print_artifact", "page": pm.number + 1,
                             "message": f"Page {pm.number + 1}: browser print header/footer left as it is: "
                                        + " | ".join(_plain(p.source)[:60] for p in hit)})
    return warnings


# ---------------------------------------------------------------- B5 repeated text
_FOLD = str.maketrans("çğıöşüÇĞİÖŞÜåäÅÄéèêÉÈ", "cgiosucgiosuaaaaeeeee")


def _key(text: str) -> str:
    return re.sub(r"[^0-9a-z]+", "", _plain(text).translate(_FOLD).lower())


def _junk(text: str) -> int:
    return len(re.findall(r"[\^?$}§\\|~`@#<>{}\[\]®©]", text)) + len(re.findall(r"[a-z][A-Z]|[A-Za-z]\d|\d[A-Za-z]", text))


def _clean_score(text: str):
    """Higher = cleaner OCR: fewer damage marks, more national letters kept (ş ğ ö å é ...)."""
    return (-_junk(text), sum(1 for c in text if ord(c) > 127 and c.isalpha()))


def unify_repeats(model, min_share: float = 0.4, ratio: float = 0.82) -> list[dict]:
    """Same text on most pages, read differently by OCR: every copy gets one form, so it is translated once and reads
    identically everywhere. Forms are compared without spaces and punctuation; the most frequent of those wins (it
    must occur at least twice and more often than any other), and its cleanest spelling is used. Page counters and
    other text that differs on every page never qualify. -> warnings"""
    pages = len(model.pages)
    if pages < 2:
        return []
    need = max(2, int(round(min_share * pages)))
    items = []
    for pm in model.pages:
        for p in pm.paragraphs:
            t = _plain(p.source)
            k = _key(t)
            if 3 <= len(k) <= 300 and not _COUNTER.match(t) and p.translate is not False:
                items.append((pm.number, p, t, k))
    def near(a: str, b: str) -> bool:
        if a == b:
            return True
        if min(len(a), len(b)) < 6 or abs(len(a) - len(b)) > 0.25 * max(len(a), len(b)):
            return False
        return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= ratio

    clusters: list[list] = []                    # an item joins a cluster when it is close to any of its members
    for it in items:
        home = [c for c in clusters if any(near(it[3], o[3]) for o in c)]
        if not home:
            clusters.append([it])
            continue
        merged = [it] + [o for c in home for o in c]
        clusters = [c for c in clusters if not any(c is h for h in home)] + [merged]
    warnings = []
    for c in clusters:
        if len({it[0] for it in c}) < need or len({it[2] for it in c}) == 1:
            continue
        keys = Counter(it[3] for it in c).most_common()
        if keys[0][1] >= 2 and (len(keys) == 1 or keys[1][1] < keys[0][1]):
            winners = [it for it in c if it[3] == keys[0][0]]
            best = max(winners, key=lambda it: _clean_score(it[2]))
        elif keys[0][1] == 1:
            # no form occurs twice (a long OCR'd footer sentence): the cleanest form that is closest to all others,
            # only when most copies carry the same digits (never page counters or numbered lines)
            digits = Counter(re.sub(r"\D", "", it[3]) for it in c).most_common(1)[0]
            if digits[1] * 2 <= len(c):
                continue
            pool = [it for it in c if re.sub(r"\D", "", it[3]) == digits[0]]
            words = Counter(w for it in c for w in set(it[2].lower().split()))

            def common(it):                      # words most copies agree on; an OCR slip occurs only once
                toks = it[2].lower().split()
                return sum(words[w] for w in toks) / max(len(toks), 1) - 0.5 * _junk(it[2])

            best = max(pool, key=lambda it: (common(it), _clean_score(it[2])[1]))
        else:
            continue
        changed = []
        for page, p, t, _ in c:
            if p.source != best[1].source:
                changed.append((page + 1, t))
                p.source = best[1].source
        if changed:
            shown = "; ".join(f"p.{pg}: {t[:40]}" for pg, t in changed[:6])
            warnings.append({"type": "repeat_unified", "pages": sorted({pg for pg, _ in changed}),
                             "message": f"Repeated text unified on {len(changed)} page(s) to \"{best[2][:80]}\" "
                                        f"(OCR variants: {shown})."})
    return warnings


# ---------------------------------------------------------------- B6 IBAN
_IBAN_LEN = {"TR": 26, "FR": 27, "SE": 24, "DE": 22, "NL": 18, "BE": 16, "IT": 27, "ES": 24, "GB": 22, "PL": 28,
             "AT": 20, "CH": 21, "LU": 20, "DK": 18, "NO": 15, "FI": 18, "IE": 22, "PT": 25}
_IBAN = re.compile(r"\b(?P<cc>" + "|".join(_IBAN_LEN) + r")(?P<body>[0-9OoSIl]{2}(?:[ ]?[0-9OSIl]{1,4}){3,8})(?![0-9A-Za-z])")
_TO_DIGIT = str.maketrans({"O": "0", "o": "0", "S": "5", "s": "5", "I": "1", "l": "1"})


def iban_ok(iban: str) -> bool:
    s = iban.replace(" ", "").upper()
    if len(s) != _IBAN_LEN.get(s[:2], -1) or not s[2:].isalnum():
        return False
    num = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(num) % 97 == 1


def _fix_iban(cc: str, body: str):
    """-> (repaired IBAN or None, changed?). Letters are turned into digits only where the country's IBAN has digits
    (TR, FR before the key, SE, DE, PL, ... are all-digit after the country code except the national letters)."""
    compact = body.replace(" ", "")
    if len(cc + compact) != _IBAN_LEN[cc]:
        return None, False
    fixed = compact.translate(_TO_DIGIT) if cc in {"TR", "SE", "DE", "PL", "BE", "DK", "NO", "FI", "AT", "CH"} \
        else compact[:2].translate(_TO_DIGIT) + compact[2:]
    cand = cc + fixed
    if iban_ok(cand):
        return " ".join(cand[i:i + 4] for i in range(0, len(cand), 4)), fixed != compact
    return None, fixed != compact


def repair_ibans(model) -> list[dict]:
    warnings = []
    for pm in model.pages:
        for p in pm.paragraphs:
            def sub(m):
                cc, body = m.group("cc"), m.group("body")
                groups = body.split(" ")
                while len(cc + "".join(groups)) > _IBAN_LEN[cc] and len(groups) > 1:   # a number after the IBAN
                    groups.pop()
                rest = m.group()[len(cc) + len(" ".join(groups)):]
                body = " ".join(groups)
                good, changed = _fix_iban(cc, body)
                if good:
                    good += rest
                if good and changed:
                    warnings.append({"type": "number_repair", "page": pm.number + 1,
                                     "message": f"Page {pm.number + 1}, {p.id}: IBAN repaired after OCR "
                                                f"({m.group()} -> {good}); mod-97 check passed."})
                    p.flags = p.flags + [f"IBAN repaired after OCR: {m.group()} -> {good}"]
                    return good
                if good is None and (changed or not iban_ok(m.group())):
                    warnings.append({"type": "number_review", "page": pm.number + 1,
                                     "message": f"Page {pm.number + 1}, {p.id}: IBAN does not pass the mod-97 check, "
                                                f"left as written: {m.group()}"})
                    p.flags = p.flags + [f"IBAN does not pass the check, left as written: {m.group()}"]
                return m.group()
            p.source = _IBAN.sub(sub, p.source)
    return warnings


# ---------------------------------------------------------------- B1 sentence groups
_END = re.compile(r"[.:;!?)\"»”]\s*$")


def _starts_lower(text: str) -> bool:
    t = _plain(text).lstrip("\"'“«(-– ")
    return bool(t) and t[0].isalpha() and t[0] == t[0].lower() and t[0] not in "İI"


def _continues(a, b) -> bool:
    ax0, ay0, ax1, ay1 = a.bbox
    bx0, by0, bx1, by1 = b.bbox
    size = max(a.size or 10, b.size or 10)
    if not (-2 <= by0 - ay1 <= 1.6 * size):
        return False
    if min(ax1, bx1) - max(ax0, bx0) < 0.4 * min(ax1 - ax0, bx1 - bx0):
        return False
    return _starts_lower(b.source) or (not _END.search(_plain(a.source)) and abs(ax0 - bx0) < 3 and _plain(b.source)[:1].isalpha())


def _kept(p) -> bool:
    return bool(p.fit.get("layout_deferred") or p.fit.get("kept")) or not p.target


def all_or_nothing(model) -> list[dict]:
    """A sentence group (blocks that continue each other) is either translated as a whole or kept as a whole in the
    original language. Mixed groups are kept, flagged, and their translation stays available in the editor."""
    warnings = []
    for pm in model.pages:
        ps = sorted([p for p in pm.paragraphs if (p.translate or p.fit.get("layout_deferred"))
                     and p.fit.get("reason") != "print header/footer"],
                    key=lambda p: (round(p.bbox[1], 1), p.bbox[0]))
        groups, used = [], set()
        for i, p in enumerate(ps):
            if id(p) in used:
                continue
            g = [p]
            used.add(id(p))
            cur = p
            for q in ps[i + 1:]:
                if id(q) not in used and _continues(cur, q):
                    g.append(q)
                    used.add(id(q))
                    cur = q
            if len(g) > 1:
                groups.append(g)
        for g in groups:
            states = {_kept(p) for p in g}
            if states != {True, False}:
                continue
            for p in g:
                p.fit = {"layout_deferred": True, "overflow": True, "size": p.size, "scale": 1, "box": list(p.bbox),
                         "lines": len(p.lines), "kept": True}
                msg = ("Sentence continues across blocks " + ", ".join(q.id for q in g) + "; one part could not be "
                       "placed, so the whole sentence stays in the original language (translation in the editor)")
                if msg not in p.flags:
                    p.flags = p.flags + [msg]
            warnings.append({"type": "kept_original", "page": pm.number + 1,
                             "message": f"Page {pm.number + 1}: sentence group " + ", ".join(q.id for q in g)
                                        + " kept in the original language as a whole: " + _plain(g[0].source)[:80]})
    return warnings


# ---------------------------------------------------------------- B4 erase margin
ERASE_PX = 4          # extra pixels left and right of every erased scan line (at the 300 dpi cleaning resolution)


def erase_margin(model, px: int = ERASE_PX, dpi: int = 300):
    """A copy of the model for the scan cleaner only: every line box of a scanned page is `px` pixels wider on the
    left and right, so the first and last letters of a line are erased too (K Rent Amount). The layout and the
    typesetting keep the original boxes."""
    out = copy.deepcopy(model)
    d = px * 72 / dpi
    for pm in out.pages:
        if pm.kind != "scanned":
            continue
        for p in pm.paragraphs:
            for ln in p.lines:
                x0, y0, x1, y1 = ln["bbox"]
                ln["bbox"] = [max(0, x0 - d), y0, min(pm.width, x1 + d), y1]
    return out


# ---------------------------------------------------------------- B7 warnings
_REVIEW = re.compile(r"original|unchanged|missing|ambiguous|impossible|not valid|does not|differs|repaired|IBAN|"
                     r"could not|unclear|amount in words|preserved", re.I)


def review_warnings(model, already: list[dict]) -> list[dict]:
    """One warning per block kept in the original language or carrying a number / OCR doubt, with its page,
    unless an earlier warning already names that block."""
    named = " ".join(w.get("message", "") for w in already)
    out = []
    for pm in model.pages:
        for p in pm.paragraphs:
            page = pm.number + 1
            if f"Page {page}, {p.id}:" in named:
                continue
            kept = bool(p.fit.get("layout_deferred") or p.fit.get("kept")) and p.fit.get("reason") != "print header/footer"
            notes = [f for f in p.flags if _REVIEW.search(f)]
            if kept and not any("original" in f.lower() for f in notes):
                notes.insert(0, "kept in the original language")
            for f in dict.fromkeys(notes):
                out.append({"type": "review", "page": page,
                            "message": f"Page {page}, {p.id}: {f[:200]}"})
    return out
