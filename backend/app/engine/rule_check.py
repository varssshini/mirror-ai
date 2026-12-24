"""Checks a finished translation against the client's mandatory rules (languages/common_rules.py), for every language.

These are word-pattern checks, not a second translator. They look for the mistakes that change a contract: a lost
"not", "shall" turned into "may", an altered company name, a locked term not used, missing or repeated text.
translate.py asks the AI once more when something is found; what remains is flagged for the reviewer. A finding never
changes or blocks a translation. A language without patterns simply skips the wording checks."""
from __future__ import annotations

import re
from collections import Counter

from .protect import TAG, TOKEN

_I = re.IGNORECASE


def _w(words: str):
    return re.compile(rf"(?<!\w)(?:{words})(?!\w)", _I)


# Clear negations in a source text. Fixed phrases such as "not later than" are often translated without a negation.
NEG_SOURCE = {
    "en": _w(r"(?<!whether or )(?:not|cannot|never)(?!\s+(?:later|less|more|fewer|only|exceed\w*|limited|to exceed|applicable))"),
    "fr": _w(r"(?:ne\s+|n['’])\S+(?:\s+\S+){0,2}?\s+(?:pas|jamais|aucun|aucune)"),
    "de": _w(r"(?:nicht|kein|keine|keinen|keiner|keinem|niemals)(?!\s+(?:später|weniger|mehr|nur|länger))"),
    "nl": _w(r"(?:niet|geen|nooit)(?!\s+(?:later|minder|meer|alleen|langer))"),
    "sv": _w(r"(?:inte|ej|icke|aldrig)(?!\s+(?:senare|mindre|mer|bara|endast))"),
    "it": _w(r"non(?!\s+(?:oltre|meno|più|solo|superiore|inferiore))"),
    "es": _w(r"(?:no|nunca)(?!\s+(?:más|menos|solo|sólo|superior|inferior))"),
    "pl": _w(r"(?:nie|nigdy)(?!\s+(?:później|mniej|więcej|tylko|dłużej|wcześniej))"),
    "tr": _w(r"değil(?:dir)?|(?!taşınmaz|ay[rn]\w*lmaz)\w{2,}m[ae]z(?:lar|ler)?"),  # not "real estate", "integral"
    "ru": _w(r"(?:не|нельзя|никогда)(?!\s+(?:позднее|позже|ранее|раньше|менее|более|меньше|больше|только|чаще|реже|выше|ниже|"
             r"превыша\w+|свыше|считая|урегулирован\w+))"),
    "ar": _w(r"[وف]?(?:لا|لن|ليس|ليست|يحظر|يُحظر)(?!\s+(?:تقل|يقل|تتجاوز|يتجاوز|تزيد|يزيد|سيما|يتجزأ|غير))"),
}
# Anything that can carry a negative, a prohibition or a restriction in a target text (wide on purpose).
NEG_TARGET = {
    "en": re.compile(r"\b(?:not|no|non|never|none|nor|neither|nothing|cannot|without|unless|except|only|until|before|"
                     r"prohibit\w*|forbid\w*|forbidden|exclu\w*|fail\w*|refus\w*|waive\w*|lack\w*|absen\w*|free|"
                     r"un\w{4,}|in(?:valid|effective|applicable|admissible|sufficient|complete)\w*)\b|n['’]t\b", _I),
    "fr": re.compile(r"\b(?:ne|pas|non|ni|jamais|aucune?|sans|sauf|interdi\w*|défaut|exclu\w*|nul\w*|in\w{4,})\b|\bn['’]", _I),
    "de": re.compile(r"\b(?:nicht\w*|kein\w*|nie\w*|ohne|weder|noch|außer|un\w{4,}|verboten|untersagt|ausgeschlossen)\b", _I),
    "nl": re.compile(r"\b(?:niet\w*|geen|nooit|zonder|noch|behalve|tenzij|verboden|uitgesloten|on\w{4,})\b", _I),
    "sv": re.compile(r"\b(?:inte|ej|icke\w*|aldrig|ingen|inget|inga|utan|varken|såvida|förbjud\w*|o\w{5,})\b", _I),
    "it": re.compile(r"\b(?:non|nessun\w*|senza|né|mai|salvo|vietat\w*|esclus\w*|in\w{4,})\b", _I),
    "es": re.compile(r"\b(?:no|ning\w*|sin|ni|nunca|jamás|salvo|prohib\w*|exclu\w*|in\w{4,})\b", _I),
    "pl": re.compile(r"\b(?:nie\w*|bez|ani|żad\w*|nigdy|zakaz\w*|zabron\w*|brak\w*|wyłącz\w*)\b", _I),
    "tr": re.compile(r"değil|yok|hiç|yasak|hariç|(?<!taşın)m[ae]z|m[ae]d[ıi]|m[ae]m[ae]|m[ae]y[ıiae]|m[ae]ks[ıi]z|\w{3}s[ıiuü]z", _I),
    "ru": re.compile(r"\b(?:не\w*|нет|нельзя|ни|ничего|никак\w*|никогда|никто|без|кроме|исключ\w*|запре\w*|отсутств\w*|отказ\w*|освобожд\w*)\b", _I),
    "ar": re.compile(r"(?<!\w)[وفبل]?(?:لا|لن|لم|ليس\w*|غير|دون|بدون|عدم|ما لم|إلا|باستثناء|سوى|حتى|قبل|يحظر|حظر|ممنوع|يمتنع|يمنع|باطل\w*|لاغ\w*)(?!\w)"),
}
MUST = {
    "en": _w(r"shall|must|is required to|are required to|is obliged to|undertakes? to"),
    "fr": _w(r"doit|doivent|devra|devront|est tenue?|sont tenue?s|s['’]engage(?:nt)? à"),
    "de": _w(r"muss|müssen|verpflichtet"),
    "nl": _w(r"moet|moeten|dient|dienen|verplicht"),
    "sv": _w(r"ska|skall|måste"),
    "it": _w(r"deve|devono|dovrà|dovranno|è tenut[oa]|si obbliga"),
    "es": _w(r"debe|deben|deberá|deberán|se obliga"),
    "pl": _w(r"musi|muszą|zobowiązan\w+|obowiązan\w+"),
    "tr": re.compile(r"\b(?:zorunda\w*|zorunlu\w*|yükümlü\w*|mecbur\w*|taahhüt eder\w*)", _I),
    "ar": _w(r"[وف]?(?:يجب|يلتزم|تلتزم|يلتزمان|يتعين|يتعهد|تتعهد|ملزم\w*)"),
    "ru": _w(r"обязан[аоы]?|обязу[ею]тся|долж(?:ен|на|но|ны)"),
}
MAY = {
    "en": re.compile(r"\b(?:may|can)\b"),                       # case matters: "May" is a month
    "fr": _w(r"peut|peuvent|pourra|pourront"),
    "de": _w(r"darf|dürfen|kann|können"),
    "nl": _w(r"mag|mogen|kan|kunnen"),
    "sv": _w(r"får|kan"),
    "it": _w(r"può|possono|potrà|potranno"),
    "es": _w(r"puede|pueden|podrá|podrán"),
    "pl": _w(r"może|mogą|można"),
    "tr": re.compile(r"\w[ae]bil(?:ir|ecek)", _I),
    "ar": _w(r"[وف]?(?:يجوز|يحق|يمكن)"),
    "ru": _w(r"вправе|может|могут|можно|имеет право|имеют право"),
}
_FORMS = (r"GmbH(?: & Co\. KG)?|LLC|L\.L\.C\.|LLP|L\.P\.|Inc\.?|Corp\.?|Corporation|Ltd\. Şti\.|Ltd\.?|Limited|PLC|plc|"
          r"AG|KG|AB|B\.V\.|BV|N\.V\.|NV|S\.A\.S\.|SAS|S\.A\.R\.L\.|SARL|SA|S\.A\.|S\.p\.A\.|S\.r\.l\.|"
          r"Sp\. z o\.o\.|A\.Ş\.|inc\.|ltée|Pty Ltd")
_COMPANY = re.compile(rf"(?<!\w)[A-ZÀ-ÞĀ-Ž][\w&'’.-]*,? (?:{_FORMS})(?![\w])")
_NO_SPACES = {"zh", "ja", "ko", "th"}
_SCRIPT = re.compile(r"<(sup|sub)>(.*?)</\1>", re.S)
_SUFFIX = r"st|nd|rd|th|er|re|ère|ème|eme|de|ste|e|º|ª|°|o|a|:a|:e"     # ordinal endings: they change with the language
_PLAIN_SUFFIX = re.compile(rf"(?:\d|⟧)(?:{_SUFFIX})(?![\w])", _I)


def _lost_scripts(source: str, target: str) -> bool:
    """A superscript / subscript of the source is missing or was flattened into normal text."""
    want, got = Counter(_SCRIPT.findall(source or "")), Counter(_SCRIPT.findall(target or ""))
    ordinals = 0
    for (kind, value), n in want.items():
        if re.fullmatch(_SUFFIX, value.strip(), _I):
            ordinals += n
        elif got[(kind, value)] < n:
            return True
    kept = sum(n for (_, value), n in got.items() if re.fullmatch(_SUFFIX, value.strip(), _I))
    # an ending may vanish ("1." in German or Turkish), but it must not stay behind as normal text
    return kept < ordinals and bool(_PLAIN_SUFFIX.search(TAG.sub("", _SCRIPT.sub("", target or ""))))


def plain(text: str) -> str:
    return " ".join(TAG.sub("", text or "").split())


def _sentences(text: str) -> list[str]:
    return [s.strip().casefold() for s in re.split(r"(?<=[.;!?])\s+", text) if len(s.strip()) >= 40]


def _companies(source: str, src: str, tgt: str) -> list[str]:
    if source.isupper() or "ru" in (src, tgt):                    # Russian: names are written in the other alphabet
        return []
    bad = []
    for m in _COMPANY.finditer(source):
        name = m.group()
        if "pl" in (src, tgt):                                    # Polish declines names: check the legal form only
            name = re.search(rf"(?:{_FORMS})$", name).group()
        bad.append(name)
    return list(dict.fromkeys(bad))


def findings(source: str, target: str, src: str, tgt: str, locked: dict | None = None) -> list[str]:
    """What looks wrong in one translated segment (protected text on both sides). Empty list = nothing found."""
    s, t = plain(source), plain(target)
    if not t:
        return []
    out = []
    if _lost_scripts(source, target):
        out.append("superscript / subscript of the source is missing: keep every <sup>…</sup> and <sub>…</sub>")
    if s == t:                                                    # already in the target language, a name, a code
        return out
    lost = [n for n in _companies(s, src, tgt) if n not in t]
    if lost:
        out.append("company name not copied exactly: " + ", ".join(lost))
    if src in NEG_SOURCE and tgt in NEG_TARGET and NEG_SOURCE[src].search(s) and not NEG_TARGET[tgt].search(t):
        out.append("a negation or prohibition (not / no) of the source seems to be lost")
    if src in MUST and tgt in MUST and MUST[src].search(s) and not MAY[src].search(s) \
            and MAY[tgt].search(t) and not MUST[tgt].search(t) \
            and not (NEG_TARGET[tgt].search(t) and NEG_SOURCE[src].search(s)):      # "shall not" = "may not"
        out.append("a mandatory obligation (shall / must) seems to have become optional (may / can)")
    if tgt == "en":
        for term, want in {k.casefold(): v for k, v in (locked or {}).items()}.items():
            words = [w for w in re.findall(r"[^\W\d_]+", want.casefold()) if len(w) > 2]
            if len(term) >= 4 and words and re.search(rf"(?<!\w){re.escape(term)}(?!\w)", s, _I) \
                    and not any(w[:5] in t.casefold() for w in words):
                out.append(f"fixed term not used: {term} = {want}")
    if not ({src, tgt} & _NO_SPACES):
        a, b = len(TOKEN.sub("", s)), len(TOKEN.sub("", t))
        if a >= 120 and b < 0.45 * a:
            out.append("the translation is much shorter than the source; text may be left out")
    st, ss = _sentences(t), _sentences(s)
    if any(st.count(x) > 1 for x in st) and len(set(ss)) == len(ss):
        out.append("a sentence is repeated in the translation")
    return out
