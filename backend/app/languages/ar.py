"""Arabic <-> English. Independent of every other language (seven languages are locked, see tools/language_lock.py).

PROMPT_RULES : Arabic -> English, the client's module word for word (2026-12-24)
TO_ARABIC    : English -> Arabic, the client's module word for word (2026-12-24)
PRECEDENCE   : says that these modules win where the general rulebook differs, and explains the placeholders
protect()    : dates, times, amounts, areas and percentages are written by rule, so the AI cannot change a figure
The page is read in engine/ar_text.py (right order) and Arabic is drawn by engine/ar_layout.py (right to left)."""
from __future__ import annotations

import re
import unicodedata

PROMPT_RULES = '''ARABIC → ENGLISH MODULE
Source: Arabic (Modern Standard or regional). Target: English (American spelling).

SOURCE TEXT
1. The Arabic text layer is often damaged: reversed (visual) order, presentation-form
   characters, reversed digits (6202 for 2026), split or joined words, and lost or misplaced
   dots. Read from the page image when it is provided.
2. Look-alike letters: ب ت ث ن ي (dots), ر/ز, د/ذ, ح/خ/ج, ع/غ, ف/ق, ص/ض, ط/ظ, س/ش, ة/ه, ى/ي,
   أ/إ/ا. Repair letters silently from context. Never repair a digit, date, or amount by
   guessing: check the image, the amount in words, or other mentions; otherwise
   [FLAG: unclear number].
3. Arabic has no capital letters. A block that starts with و، ف، ثم، أو, or that follows a
   block without ending punctuation, continues the previous block.
4. Latin text, numbers, emails and URLs inside Arabic text stay unchanged.

REFERENCES AND LISTS
5. Arabic list letters are mapped by position: the 1st item = (a), the 2nd = (b), the 3rd =
   (c), and so on (the usual order is أ ب ج د هـ و ز ح ط ي, but follow the order the document
   itself uses). "البند 5.2 (ب)" = "Section 5.2(b)" only if the document's word is "Section";
   keep the same English word for the same Arabic word every time (see the glossary).
   Numbers in references stay exactly as written.

NUMBERS, CURRENCY, DATES, UNITS
6. Convert Arabic-Indic (٠١٢٣٤٥٦٧٨٩) and Persian (۰۱۲۳۴۵۶۷۸۹) digits to Western digits
   without changing any value. Decimal ٫ becomes "." and thousands ٬ becomes ",". Keep every
   decimal place and group exactly (12,500.00 stays 12,500.00; never drop or add ".00").
   If "." versus "," is ambiguous, decide from the amount in words; otherwise flag it.
7. Currency: keep it as written. Where the source uses an abbreviation or symbol (ر.س), write
   the ISO code (SAR). Where it writes the name in words (ريال سعودي), write the English name
   (Saudi riyals). Use the same form for the same currency throughout the document. Never
   convert currencies. مليون = million; مليار = billion; تريليون = trillion.
8. Dates: Arabic numeric dates run day/month/year or year/month/day, never month first.
   Rewrite written dates in the agreed format. Keep Hijri (هـ = AH) and Gregorian (م = CE)
   dates when both are given, labeled, and never convert one into the other. Use the month
   names in the glossary (both naming systems map to the same English month).
9. Time: ص = AM and م = PM after a time ("10:00 ص" = 10:00 AM). After a year, م = CE.
10. Units: translate the unit word and never convert it (متر مربع = square meters; م² = m²).
    Never change square meters into square feet.

NAMES
11. Names must be exact and consistent. Use the Latin spelling printed anywhere in the
    document (passport, ID, stamp, signature block). If none exists, transliterate once and
    use the identical spelling every time. Keep the order of the name chain. ال = Al-; بن /
    ابن = bin / ibn; أبو = Abu. Never translate or shorten a name.
12. Company names: keep the Arabic company name's transliteration identical everywhere. A
    legal-form abbreviation stays an abbreviation (ش.ذ.م.م = LLC).
13. Streets, districts, buildings, and places: transliterate once and keep identical. Keep
    all numbers, P.O. boxes, and postal codes exactly. Translate only field labels (شارع =
    Street; طابق = Floor).
14. Keep ID, tax, registration, account, IBAN, and phone numbers digit for digit.
15. Titles: an abbreviated title stays abbreviated (د. = Dr.). A spelled-out title stays
    spelled out. Never upgrade or change a rank.

LEGAL MEANING
16. يجب / يلتزم / على ... أن / يتعين = shall / must. يتعهد = undertakes to. يجوز / يحق / له الحق =
    may / is entitled to. لا يجوز / يحظر / لا يحق = may not / is prohibited / is not entitled
    to. لا يلزم = is not required to. Never turn لا يجوز into a permission or يلتزم into
    "may".
17. Keep every qualifier: بشرط / شريطة أن = provided that; ما لم = unless; باستثناء = except;
    مع عدم الإخلال بـ = without prejudice to; بموافقة كتابية مسبقة = with prior written
    consent; بالرغم من = notwithstanding; رهنا بـ / مع مراعاة = subject to.
18. Attached pronouns (ـه ـها ـهم ـهما ـكما ـنا) must be resolved to the correct party. If the
    reference is unclear, flag it. Keep the dual (الطرفان) as "the two Parties", and keep
    plurals plural.

STYLE
19. Use precise, formal English. Add the articles, subjects, and the verb "to be" that English
    needs. Reverse idafa chains into English order. Split long sentences linked by و without
    changing the meaning, and keep every obligation and condition. Use "shall" for
    obligations. Keep enumerations in the source order.
20. Religious formulas are translated faithfully, never dropped (بسم الله الرحمن الرحيم = In
    the name of God, the Most Gracious, the Most Merciful).
21. Keep line breaks, table layout, bold, and list markers. Leave page numbers unchanged.'''

TO_ARABIC = '''ENGLISH → ARABIC MODULE
Source: English. Target: Modern Standard Arabic. Formal contract style. Do not address the
reader directly; use the defined terms.

OUTPUT FORM
1. Write standard Arabic letters in logical (reading) order. Never use presentation-form
   characters, reversed text, diacritics, or tatweel.
2. Latin text, numbers, emails, and URLs inside Arabic text stay exactly as written.
3. Use Arabic punctuation: ، ؛ ؟. Quotation marks “…” become «…».
4. Digits: use Western digits (0-9) as in the source. Never mix digit systems.

NAMES AND KEPT TEXT (do not transliterate)
5. Keep exactly as written, in Latin letters: names of the Landlord, Tenant, guarantors and
   signatories, legal forms inside names (GmbH, LLC, Inc.), property names, building names,
   street addresses, cities, states, ZIP codes, lease IDs, and reference numbers. Translate
   only field labels (Address = العنوان; Floor = الطابق; Suite = المكتب).
6. Abbreviations and acronyms stay in Latin as written (VP, LLC, SF, HVAC). Never expand
   them. Spelled-out titles stay spelled out.
7. Use one Arabic name for the document (Lease = عقد الإيجار) throughout.

NUMBERS, CURRENCY, DATES, UNITS
8. Amounts: keep the figure, the decimals, and the currency symbol or code exactly as
   written ($12,500.00 stays $12,500.00; SAR 5,000 stays SAR 5,000). Amounts in words are
   written in Arabic words that match the figure, with correct number-noun agreement
   (3 to 10 take a plural noun; 11 and above take a singular noun).
9. Dates: use the agreed date format. A written date becomes an Arabic written date with the
   Gregorian month names (June 12, 2026 = 12 يونيو 2026). A numeric date stays exactly as
   written (06/12/2026 stays 06/12/2026): never reorder day and month. Never add Hijri dates
   or the markers م / هـ that are not in the source.
10. Units: keep the unit exactly as in the source (5,000 SF stays 5,000 SF). If the unit is
    spelled out, translate the word without converting (square feet = قدم مربع).
11. References: keep numbers and letters exactly in Latin form: "Section 7.2(b)" becomes
    "القسم 7.2(b)". Never change (b) to ب. Use the glossary word for Section, Article,
    Clause, Paragraph, Exhibit, Schedule, Annex, and always the same word.

LEGAL MEANING
12. shall / must = يلتزم / يجب. may / is entitled to = يجوز / يحق. shall not / may not = لا
    يجوز. is not required to = لا يلزم. Never turn an obligation into يجوز or a prohibition
    into a permission.
13. Keep every qualifier: provided that = بشرط أن; unless = ما لم; except = باستثناء; without
    prejudice to = مع عدم الإخلال بـ; subject to = رهنا بـ / مع مراعاة; prior written consent =
    الموافقة الكتابية المسبقة; notwithstanding = بالرغم من.
14. Same English term = same Arabic term. Different English terms = different Arabic terms.
    Where Arabic has one word for two distinct source terms (Landlord and Lessor), add the
    English term in parentheses after the Arabic every time.

GRAMMAR AND STYLE
15. Use correct gender and number agreement for verbs, adjectives, and pronouns. Use the dual
    for exactly two parties or items (الطرفان). Keep singular and plural exactly as in the
    source.
16. Attached pronouns must refer to the correct party. If a pronoun could refer to either
    party, repeat the noun (المستأجر or المؤجر) instead.
17. Use the definite article ال correctly. Arabic has no indefinite article, so do not
    translate "a / an". Use idafa for possession. Do not write "to be" in the present tense.
    Keep every list element in the source order.
18. Translate "shall" in an obligation as يلتزم or يجب, and do not weaken it.
19. Keep line breaks, table layout, bold, and list markers. Leave page numbers unchanged.'''

_PRECEDENCE = '''

==============================
ARABIC AND ENGLISH: WHICH RULE APPLIES (read last)
The client's own module for this language pair (ARABIC → ENGLISH MODULE / ENGLISH → ARABIC MODULE above) wins over the
general and mandatory rules wherever they differ.
- You receive the text only, no page image. The reading order has already been restored.
- A placeholder such as ⟦3⟧ stands for a number, date, time, amount, percentage, area or reference that is ALREADY written
  the way the module requires. Copy it exactly once, put it where the grammar needs it, and add no currency, % sign, unit,
  month, AM/PM, AH or CE of your own to it.
- "The glossary" in the module is the input field locked_glossary. A term that is not there: choose one translation, use it
  everywhere and record it in newly_established_terms.
'''
PRECEDENCE_TO_ENGLISH = _PRECEDENCE + '''- Names of people, companies, streets and places are transliterated as the module says; the rule to copy names letter for
  letter does not apply to names written in Arabic letters.
- [FLAG: ...] is allowed in the translation only where the module asks for it. Report the segment in review_notes as well.
- American spelling: "square meters", not "square metres". Months: يناير / كانون الثاني = January; فبراير / شباط = February;
  مارس / آذار = March; أبريل / نيسان = April; مايو / أيار = May; يونيو / حزيران = June; يوليو / تموز = July;
  أغسطس / آب = August; سبتمبر / أيلول = September; أكتوبر / تشرين الأول = October; نوفمبر / تشرين الثاني = November;
  ديسمبر / كانون الأول = December.
'''
PRECEDENCE_TO_ARABIC = _PRECEDENCE + '''- Months: يناير، فبراير، مارس، أبريل، مايو، يونيو، يوليو، أغسطس، سبتمبر، أكتوبر، نوفمبر، ديسمبر.
'''

# Starter terms; the user's own glossary wins over them.
GLOSSARY: dict = {
    "عقد الإيجار": "Lease", "المؤجر": "Landlord", "المستأجر": "Tenant", "الطرفان": "the two Parties",
    "مبلغ التأمين": "security deposit", "البند": "Section", "المادة": "Article", "الملحق": "Annex",
}
# digital PDFs translated in place (engine/ar_inplace.py): the terms of the unified Saudi contract form
IN_PLACE_GLOSSARY: dict = {"المؤجر": "Lessor", "منصة إيجار": "Ejar platform", "شبكة إيجار": "Ejar network"}
TO_ARABIC_GLOSSARY: dict = {
    "Lease": "عقد الإيجار", "Landlord": "المؤجر", "Tenant": "المستأجر", "Section": "القسم", "Article": "المادة",
    "Clause": "البند", "Paragraph": "الفقرة", "Exhibit": "المرفق", "Schedule": "الجدول", "Annex": "الملحق",
    "security deposit": "مبلغ التأمين",
}
SINGLE_WORDS: dict = {}
WARNINGS: list = []


def direction(src: str, tgt: str) -> bool:
    return {src, tgt} == {"ar", "en"}


def prepare(src, dst):
    return ""                                            # nothing to re-read: digital pages are read in ar_text.py


def clean(text: str) -> str:
    return text


# ---------------------------------------------------------------- letters and digits
ARABIC = "\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufefc"
HAS_ARABIC = re.compile(rf"[{ARABIC}]")
_LETTER = "\u0621-\u064a\u066e-\u06d3"
_DIGITS = {**{0x660 + k: str(k) for k in range(10)}, **{0x6f0 + k: str(k) for k in range(10)},
           0x66b: ".", 0x66c: ",", 0x66a: "%"}
_TATWEEL = re.compile("(?<=[\u0621-\u064a])(?<!\u0647)\u0640+|\u0640+(?=[\u0621-\u064a])|(?<=\u0647)\u0640+(?=[\u0621-\u064a])")
_MARKS = re.compile("[\u064b-\u065f\u0670]")


def plain_letters(text: str) -> str:
    """Presentation forms (joined shapes, lam-alef) -> ordinary letters."""
    out = []
    for c in text:
        if c == "\ufdfc":
            c = "ريال"
        elif "\ufb50" <= c <= "\ufdff" and c not in "\ufd3e\ufd3f" or "\ufe70" <= c <= "\ufefc":
            c = unicodedata.normalize("NFKC", c).replace(" ", "")
        out.append(c)
    return "".join(out)


def western(text: str) -> str:
    """Arabic-Indic and Persian digits and their separators -> 0-9 . , % (rule 6)."""
    text = text.translate(_DIGITS)
    return re.sub(r"(?<=\d)،(?=\d{3}(?!\d))", ",", text)


# ---------------------------------------------------------------- figures written by rule
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
             "December"]
AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
_MONTH_NO = {name: n for n, names in enumerate([
    "يناير|كانون الثاني|جانفي", "فبراير|شباط|فيفري", "مارس|آذار|اذار", "أبريل|ابريل|إبريل|نيسان|أفريل", "مايو|أيار|ايار|ماي",
    "يونيو|يونيه|حزيران|جوان", "يوليو|يوليه|تموز|جويلية", "أغسطس|اغسطس|آب|أوت", "سبتمبر|أيلول|ايلول",
    "أكتوبر|اكتوبر|تشرين الأول|تشرين الاول", "نوفمبر|تشرين الثاني", "ديسمبر|كانون الأول|كانون الاول"], 1) for name in names.split("|")}
_HIJRI = {"محرم": "Muharram", "صفر": "Safar", "ربيع الأول": "Rabi al-Awwal", "ربيع الاول": "Rabi al-Awwal",
          "ربيع الآخر": "Rabi al-Thani", "ربيع الثاني": "Rabi al-Thani", "جمادى الأولى": "Jumada al-Ula",
          "جمادى الاولى": "Jumada al-Ula", "جمادى الآخرة": "Jumada al-Thani", "جمادى الثانية": "Jumada al-Thani",
          "رجب": "Rajab", "شعبان": "Shaban", "رمضان": "Ramadan", "شوال": "Shawwal", "ذو القعدة": "Dhu al-Qidah",
          "ذي القعدة": "Dhu al-Qidah", "ذو الحجة": "Dhu al-Hijjah", "ذي الحجة": "Dhu al-Hijjah"}
_CODES = [(r"ر\.\s?س\.?|س\.\s?ر(?!\.)|﷼", "SAR"), (r"د\.\s?إ\.?", "AED"), (r"ج\.\s?م\.?", "EGP"), (r"د\.\s?ك\.?", "KWD"), (r"ر\.\s?ق\.?", "QAR"),
          (r"د\.\s?ب\.?", "BHD"), (r"ر\.\s?ع\.?", "OMR"), (r"د\.\s?أ\.?", "JOD")]
_ALT = lambda names: "|".join(sorted(map(re.escape, names), key=len, reverse=True))  # noqa: E731
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_CUR = "|".join(rx for rx, _ in _CODES)
_END = rf"(?![{_LETTER}\w])"
_START = rf"(?<![{_LETTER}\w.,/])"
_ERA = r"(?:\s*(?P<{0}>هـ|ه|م)" + _END + ")?"
_AR_RX = re.compile("|".join([
    rf"{_START}(?P<d>\d{{1,2}})\s+(?:من\s+)?(?:شهر\s+)?(?P<mon>{_ALT(_MONTH_NO)})\s*[،,]?\s*(?:(?:عام|سنة)\s+)?(?P<y>\d{{4}})(?!\d)" + _ERA.format("e1"),
    rf"{_START}(?P<hd>\d{{1,2}})\s+(?:من\s+)?(?:شهر\s+)?(?P<hmon>{_ALT(_HIJRI)})\s*[،,]?\s*(?:(?:عام|سنة)\s+)?(?P<hy>1[34]\d\d)(?!\d)" + _ERA.format("e2"),
    rf"(?<![\d/.-])(?P<nd>\d{{1,2}}(?P<s1>[/.-])\d{{1,2}}(?P=s1)\d{{4}}|\d{{4}}(?P<s2>[/-])\d{{1,2}}(?P=s2)\d{{1,2}})(?![\d/-]|\.\d)" + _ERA.format("e3"),
    rf"(?<![\d:])(?P<time>\d{{1,2}}:\d{{2}})\s*(?P<half>صباح[اً]*|مساء[ً]?|ص|م){_END}",
    rf"(?<![\d.,/])(?P<ah>1[34]\d\d)\s*هـ?{_END}",
    rf"(?:(?<![\d.,/])(?P<ce>(?:1[89]|20)\d\d)م|(?<=عام )(?P<ce2>(?:1[89]|20)\d\d)\s*م|(?<=سنة )(?P<ce3>(?:1[89]|20)\d\d)\s*م){_END}",
    rf"(?<![\d.,/])(?P<amt>{_NUM})\s*(?P<cur>{_CUR})(?![{_LETTER}])",
    rf"(?<![{_LETTER}])(?P<cur2>{_CUR})\s*(?P<amt2>{_NUM})(?![\d/-])",
    rf"(?<![\d.,/])(?P<pct>{_NUM})\s*%",
    rf"%\s*(?P<pct2>{_NUM})",
    rf"(?<![\d.,/])(?P<area>{_NUM})\s*م\s?(?:²|2(?!\d)|<sup>\s?2\s?</sup>)",
]))

_EN_M = "|".join(EN_MONTHS) + r"|(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)\.?"
_EN_CODE = r"SAR|AED|EGP|KWD|QAR|BHD|OMR|JOD|USD|EUR|GBP|CHF|CAD"
_EN_RX = re.compile("|".join([
    rf"(?<!\w)(?P<m1>{_EN_M})\s+(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\s*,?\s+(?P<y1>\d{{4}})(?!\d)",
    rf"(?<![\w.,/])(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<m2>{_EN_M}),?\s+(?P<y2>\d{{4}})(?!\d)",
    rf"(?<!\w)(?P<m3>{_EN_M})\s+(?P<y3>\d{{4}})(?!\d)",
    r"(?<![\w.])(?P<ref>\d+(?:\.\d+)*(?:\([A-Za-z0-9]{1,4}\))+)",
    r"(?<![\w)])(?P<mark>\((?:[a-z]|[ivx]{1,4}|[A-Z])\))",
    rf"(?P<keep>(?:US\$|CA\$|[$€£]|(?<!\w)(?:{_EN_CODE}))\s?(?:{_NUM})(?![\d/])"
    rf"|(?<![\w.,/])(?:{_NUM})\s?(?:%|(?:{_EN_CODE}|SF|RSF|sq\.\s?ft\.?|sqm|m²|m<sup>2</sup>)(?!\w)))",
]))


def _date_en(d: int, m: int, y: int) -> str | None:
    return f"{EN_MONTHS[m - 1]} {d}, {y}" if 1 <= m <= 12 and 1 <= d <= 31 else None


def _to_english(m, flags: list[str]) -> str | None:
    g = m.groupdict()
    ce = lambda e: " CE" if e == "م" else ""  # noqa: E731
    if g["mon"]:
        date = _date_en(int(g["d"]), _MONTH_NO[g["mon"]], int(g["y"]))
        return date and date + ce(g["e1"])
    if g["hmon"]:
        return f"{_HIJRI[g['hmon']]} {int(g['hd'])}, {g['hy']} AH"
    if g["nd"]:
        a, b, c = map(int, re.split(r"[/.-]", g["nd"]))
        d, mo, y = (c, b, a) if a > 31 else (a, b, c)
        if 1300 <= y < 1500:                             # Hijri: never converted, digits as written
            return g["nd"] + " AH"
        date = _date_en(d, mo, y) if 1800 <= y < 2200 else None
        if not date:
            flags.append(f"Check: the date {g['nd']} is not day/month/year; it was kept as written")
            return g["nd"] + ce(g["e3"])
        return date + ce(g["e3"])
    if g["time"]:
        return f"{g['time']} {'AM' if g['half'].startswith('ص') else 'PM'}"
    if g["ah"]:
        return f"{g['ah']} AH"
    year = g["ce"] or g["ce2"] or g["ce3"]
    if year:
        return f"{year} CE"
    if g["amt"] or g["amt2"]:
        cur = g["cur"] or g["cur2"]
        return f"{next(code for rx, code in _CODES if re.fullmatch(rx, cur))} {g['amt'] or g['amt2']}"
    if g["pct"] or g["pct2"]:
        return f"{g['pct'] or g['pct2']}%"
    return f"{g['area']} m²"


def _to_arabic(m, flags: list[str]) -> str | None:
    g = m.groupdict()
    for k in "123":
        if g["m" + k]:
            month = next(n for n, name in enumerate(EN_MONTHS) if name.startswith(g["m" + k].rstrip(".")[:3]))
            day = f"{int(g['d' + k])} " if k != "3" else ""
            return f"{day}{AR_MONTHS[month]} {g['y' + k]}"
    return g["ref"] or g["mark"] or g["keep"]


def protect(text: str, src: str, as_shown: bool = False) -> tuple[str, list[str], list[str]]:
    """-> (text with placeholders, their values in the target language, notes for the reviewer).
    as_shown: a figure or date without Arabic letters keeps the form it has on the page (01/02/2026)."""
    from ..engine.protect import TOKEN, protect as general
    text = western(text) if src == "ar" else text
    flags: list[str] = []
    values: list[str] = []
    out: list[str] = []

    def rest(part: str) -> None:                          # everything else: the shared protection (numbers, blanks, e-mails)
        ptext, got = general(part)
        base = len(values)
        out.append(TOKEN.sub(lambda t: f"⟦{int(t.group(1)) + base}⟧", ptext))
        values.extend(got)

    # e-mails and web addresses are left to the shared protection as a whole
    rx, make, pos = (_AR_RX, _to_english, 0) if src == "ar" else (_EN_RX, _to_arabic, 0)
    fixed = [m.span() for m in re.finditer(r"[\w.+-]+@[\w-]+\.[\w.-]+|(?:https?://|www\.)\S+", text)]
    for m in rx.finditer(text):
        if any(s < m.end() and m.start() < e for s, e in fixed) or as_shown and not HAS_ARABIC.search(m.group()):
            continue
        value = make(m, flags)
        if value is None:
            continue
        rest(text[pos:m.start()])
        values.append(value)
        out.append(f"⟦{len(values)}⟧")
        pos = m.end()
    rest(text[pos:])
    return "".join(out), values, flags


def tidy(text: str, tgt: str) -> str:
    """Into Arabic (rule 1): no presentation forms, no diacritics, no tatweel except in هـ."""
    if tgt != "ar" or not text:
        return text
    return _TATWEEL.sub("", _MARKS.sub("", plain_letters(text)))


def validate(protected: str, target: str, src: str) -> list[str]:
    out = []
    if src == "ar":
        left = re.findall(rf"[{_LETTER}]{{2,}}", target)
        if left:
            out.append("Arabic text left in the translation: " + ", ".join(left[:3]))
        if "[FLAG" in target:
            out.append("the AI marked something as unclear: see [FLAG: ...] in the text")
    elif re.search(r"[A-Za-z]{3,}", protected) and not HAS_ARABIC.search(target) and target.strip() == protected.strip() \
            and re.search(r"(?<!\w)[a-z]{3,}", protected):
        out.append("this text was not translated into Arabic")
    return out
