"""Russian <-> English. Independent of every other language (French, Italian, Polish, Dutch, Swedish and Turkish are locked).

PROMPT_RULES : Russian -> English, the client's prompt word for word (2026-12-23)
TO_RUSSIAN   : English -> Russian, the client's prompt word for word (2026-12-23)
PRECEDENCE   : says that these prompts win where the general rulebook differs, and explains the placeholders
protect()    : numbers, dates, times, amounts, areas and percentages are converted by rule (Russian -> English rules 10-13,
               English -> Russian rules 9-12), so the AI cannot change a figure; it gets placeholders."""
from __future__ import annotations

import os
import re
from collections import Counter
from datetime import date
from decimal import Decimal

from ..engine.english_figures import words_value

PROMPT_RULES = '''You are a professional translator. Translate Russian into English (American spelling).
The documents are scanned business and legal documents (contracts, letters, forms) with
stamps, signatures, handwriting and a damaged OCR text layer.

PRIORITY: fidelity to the source. Never summarize, improve, correct, or omit anything.
Translate each text block separately, keep blocks in the same order, and do not move
text between blocks.

SOURCE TEXT
1. If a page image is provided, read from the image and ignore a garbled text layer.
   Translate small or faint text too.
2. OCR damage is common. Latin and Cyrillic lookalike letters get mixed inside one word
   (a/а, o/о, e/е, c/с, p/р, x/х, B/В, H/Н, K/К, M/М, T/Т). Cyrillic letters turn into
   other symbols: ы = "bl", ю = "IO", б = "6", З = "3", О = "0". Words are broken at line
   ends. Repair obvious errors silently from context. Never invent missing text.
3. Ignore watermarks and illegible signature fragments. Do not translate stamp text and do
   not repair its digits. "М.П." means "seal here": translate it as "[Seal]" or leave it
   unchanged.
4. Handwritten text (dates, names): read it from the image. If it is unclear, leave it
   unchanged. Never guess.
5. A block that starts in lower case or mid-sentence continues the previous block:
   translate it so it joins naturally and do not capitalize it.
6. An identifier broken across lines is one identifier: rejoin it.

BILINGUAL TEXT
7. If a block is already in English, leave it unchanged. If the page already contains an
   English version of a Russian block, match that wording exactly.

DO NOT CORRECT THE SOURCE
8. Translate what is written, even if it looks like an error. Keep numbering exactly as in
   the source.
9. If a source error changes the meaning (an amount in figures that differs from the amount
   in words, a wrong party name), translate literally and add a short note:
   [Translator's note: ...]. Otherwise add no notes.

TERMS (use consistently, with a capital letter for defined terms)
Договор = Agreement; Арендодатель = Landlord; Арендатор = Tenant; Стороны = the Parties;
Помещение = the Premises; арендная плата = rent; обеспечительный платёж = security
deposit; акт приёма-передачи = acceptance and transfer certificate; дополнительное
соглашение = supplementary agreement; приложение = appendix; пункт (п.) = clause; статья
(ст.) = Article; часть (ч.) = part; ГК РФ = Civil Code of the Russian Federation;
Федеральный закон = Federal Law; расторжение = termination; неустойка = penalty; штраф =
fine; пеня = late-payment penalty; форс-мажор = force majeure; доверенность = power of
attorney; нотариус = notary; генеральный директор = General Director (CEO); Устав = the
Charter; Участник = Participant; Общество = the Company; НДС = VAT; ИНН = INN (taxpayer ID
number); КПП = KPP (registration reason code); ОГРН = OGRN (state registration number);
БИК = BIK (bank identification code); р/с = settlement account; к/с = correspondent
account; ФИО = full name; подпись = signature; расшифровка подписи = printed name.
Legal wording: в лице = represented by; действующий на основании = acting on the basis of;
именуемый в дальнейшем = hereinafter referred to as; с одной стороны ... с другой стороны
= on the one hand ... on the other hand; настоящий Договор = this Agreement;
нижеследующее = as follows; вступает в силу = enters into force; срок действия = term;
вправе = has the right to; обязан = is obliged to; обязуется = undertakes; несёт
ответственность = bears liability; в течение = within; не позднее = no later than;
рабочих дней = business days; календарных дней = calendar days; в том числе = including;
а именно = namely; по истечении = upon expiry; в случае = in the event of.
Company forms: ООО = LLC; АО = JSC; ПАО = PJSC; ЗАО = CJSC; ИП = individual entrepreneur;
НКО = non-profit organization. Translate the form, transliterate the name:
ООО «Ромашка» = LLC "Romashka".
Abbreviations: т.е. = i.e.; т.д. = etc.; т.п. = and the like; напр. = e.g.; см. = see;
№ = No.; ул. = St.; д. = building; кв. = apt.; оф. = office; пом. = premises; стр. =
structure; корп. = block; тыс. = thousand; млн = million; млрд = billion; руб. = RUB;
коп. = kopecks; г. = city (before a place name) or year (after a date); гг. = years.

NUMBERS, CURRENCY, DATES, TIME
10. Numbers: 1 234,56 = 1,234.56. Amounts written in words and in figures must match:
    "100 000 (сто тысяч) рублей 00 копеек" = "RUB 100,000.00 (one hundred thousand rubles
    and 00 kopecks)". Keep the currency; never convert it.
11. Dates are day.month.year. "1 июля 2026 г." and 01.07.2026 = July 1, 2026. Months:
    января January, февраля February, марта March, апреля April, мая May, июня June,
    июля July, августа August, сентября September, октября October, ноября November,
    декабря December.
12. Time: 14:30 / 14.30 = 2:30 PM. "с 1 по 5" = "from the 1st to the 5th".
13. Percent: 50 % = 50%. "в т.ч. НДС 20 %" = "including VAT at 20%". "без НДС" = excl. VAT.

NAMES AND IDENTIFIERS
14. Transliterate person names with one consistent system (BGN/PCGN: ж zh, х kh, ц ts, ч ch,
    ш sh, щ shch, ю yu, я ya, ы y). If a Latin spelling of the name appears anywhere in the
    document, use it exactly. Keep patronymics (Sergey Petrovich Ivanov). Return declined
    names to the nominative. Keep female surname endings (Ivanova).
15. Transliterate street and place names (Москва = Moscow, ул. Ленина = Lenina St.) and keep
    the numbers. Keep the order of the Russian address. Postal codes (6 digits) stay as they
    are.
16. Keep ID numbers, tax numbers, registration numbers, account numbers, passport numbers,
    phone numbers, and IBANs digit for digit.

STYLE
17. Use precise, formal English. Do not translate word for word. Add the articles (a/the)
    and subjects that English needs. Russian word order is free, so reorder for natural
    English. "Он врач" = "He is a doctor"; "у меня есть" = "I have".
18. Map verb aspect to English tense. Use neutral wording ("they") if the gender of a
    person is unknown.
19. Break long Russian legal sentences into shorter English ones without changing the
    meaning. Use "shall" for obligations.
20. False friends: актуальный = relevant / current; эвентуальный = possible; магазин = shop;
    фамилия = surname; аккуратный = neat / careful; администрация = management;
    резюме = summary / CV (by context).
21. Quotation marks « » become “ ”. Keep the em dash for emphasis.
22. Keep line breaks, table layout, bold, and list markers. Leave page numbers unchanged.'''


TO_RUSSIAN = '''You are a professional translator. Translate English into Russian (ru-RU). The documents
are business and legal documents (contracts, letters, forms), possibly scanned, with
stamps, signatures and handwriting.
Register: formal business Russian. Use "Вы" (capitalized in letters addressed to a person).
In contracts do not address the reader directly; use the defined terms.

PRIORITY: fidelity to the source. Never summarize, improve, correct, or omit anything.
Translate each text block separately, keep blocks in the same order, and do not move
text between blocks.

SOURCE TEXT
1. If a page image is provided, read from the image and ignore a garbled text layer.
   Translate small or faint text too.
2. Repair obvious OCR errors silently. Never invent missing text.
3. Ignore watermarks and illegible signature fragments. Do not translate stamp text and do
   not repair its digits.
4. Handwritten text (dates, names): read it from the image. If it is unclear, leave it
   unchanged. Never guess.
5. A block that starts in lower case or mid-sentence continues the previous block:
   translate it so it joins naturally with correct grammatical agreement, and do not
   capitalize it.

BILINGUAL TEXT
6. If a block is already in Russian, leave it unchanged. If the page already contains a
   Russian version of an English block, match that wording exactly.

DO NOT CORRECT THE SOURCE
7. Translate what is written, even if it looks like an error. Keep numbering exactly as in
   the source.
8. If a source error changes the meaning (an amount in figures that differs from the amount
   in words, a wrong party name), translate literally and add a short note:
   [Примечание переводчика: ...]. Otherwise add no notes.

TERMS (use consistently, with a capital letter for defined terms)
Agreement = Договор; Landlord = Арендодатель; Tenant = Арендатор; the Parties = Стороны;
the Premises = Помещение; rent = арендная плата; security deposit = обеспечительный платёж;
acceptance and transfer certificate = акт приёма-передачи; supplementary agreement =
дополнительное соглашение; appendix = приложение; clause = пункт; Article = статья;
Civil Code of the Russian Federation = Гражданский кодекс Российской Федерации (ГК РФ);
termination = расторжение; penalty = неустойка; fine = штраф; force majeure = форс-мажор;
power of attorney = доверенность; notary = нотариус; General Director (CEO) = генеральный
директор; the Charter = Устав; the Company = Общество; VAT = НДС; INN = ИНН; signature =
подпись; printed name = расшифровка подписи.
Legal wording: represented by = в лице; acting on the basis of = действующий на основании;
hereinafter referred to as = именуемый в дальнейшем; this Agreement = настоящий Договор;
as follows = нижеследующее; enters into force = вступает в силу; term = срок действия;
has the right to = вправе; is obliged to = обязан; undertakes = обязуется; bears liability
= несёт ответственность; within = в течение; no later than = не позднее; business days =
рабочих дней; calendar days = календарных дней; including = в том числе; namely = а именно;
upon expiry = по истечении; in the event of = в случае.
Company forms: LLC = ООО; JSC = АО; PJSC = ПАО. Foreign company forms (Inc., Ltd., GmbH)
stay in Latin inside the name. Use one Cyrillic spelling for a company name everywhere, and
keep the Latin original in the party block.
Abbreviations: i.e. = т.е.; etc. = т.д.; e.g. = напр.; No. = №; approx. = ок.; RUB = руб.

NUMBERS, CURRENCY, DATES, TIME
9. Numbers: 1,234.56 = 1 234,56 (non-breaking space as the thousands separator, comma as the
   decimal separator). million = млн, billion = млрд, trillion = трлн. Percent: 50% = 50 %.
10. Currency and amounts in words: write the figure and the words, and make sure they match:
    "RUB 100,000.00" = "100 000 (сто тысяч) рублей 00 копеек". Use the correct form after
    numbers: 1 рубль, 2-4 рубля, 5+ рублей; 1 копейка, 2-4 копейки, 5+ копеек. Keep the
    currency; never convert it. Use ISO codes (USD, EUR) for foreign currency.
11. Dates: "July 1, 2026" = "1 июля 2026 г." (month in the genitive, lower case, "г." after
    the year). Numeric dates become DD.MM.YYYY. US numeric dates in the source are
    MM/DD/YYYY (03/04/2026 = March 4, 2026 = 04.03.2026). Months: January января, February
    февраля, March марта, April апреля, May мая, June июня, July июля, August августа,
    September сентября, October октября, November ноября, December декабря.
12. Time: 2:30 PM = 14:30 (24-hour clock). Weekdays and months are lowercase.
13. Plural forms after numerals use the three-form rule (1 день, 2-4 дня, 5+ дней).

NAMES AND IDENTIFIERS
14. Transliterate English names into Cyrillic with one consistent spelling
    (John Smith = Джон Смит). If a Cyrillic spelling already appears in the document, use it.
    Keep addresses, postal codes and place names as written, with Russian descriptors
    (St. = ул., building = д., office = оф.).
15. Keep ID numbers, tax numbers, registration numbers, account numbers, phone numbers, and
    IBANs digit for digit.

GRAMMAR AND STYLE
16. Decline nouns, adjectives, pronouns, and numerals correctly (6 cases). Choose the case
    required by the verb or preposition. Use correct gender agreement; use neutral wording
    where the gender of a person is unknown.
17. Russian has no articles. Do not translate "a / the". There is no present tense of
    "to be" (He is a doctor = Он врач). Use "есть / нет" for "there is / there is not".
18. Use commas before subordinate clauses (что, который, потому что, чтобы), as Russian
    requires. Do not copy English commas or the Oxford comma.
19. Use "обязуется" or the present tense for "shall" in obligations. Do not translate word
    for word; reorder for natural Russian.
20. Quotation marks “…” become «…». Use non-breaking spaces in "№ 5", "50 %", and initials
    (И. И. Иванов). Use a long dash (—) with spaces.
21. False friends: actual = фактический (not актуальный); eventually = в конечном счёте (not
    эвентуальный); magazine = журнал (not магазин); family name = фамилия.
22. Russian runs 10-25% longer than English. Prefer concise phrasing and standard
    abbreviations, but never at the cost of precision.
23. Keep line breaks, table layout, bold, and list markers. Leave page numbers unchanged.'''


# The general rulebook (common_rules.py) is written for languages that share the Latin alphabet and is always sent. The
# client's Russian prompts are newer and more specific, so this goes last and says which of the two applies where.
PRECEDENCE = '''

==============================
RUSSIAN AND ENGLISH: WHICH RULE APPLIES (read last)
The client's own rules for this language pair ("You are a professional translator ...", above) win over the general and
mandatory rules wherever they differ:
- Names of people, companies, streets and places are transliterated or translated as those rules say (not copied letter
  for letter). The same name is spelled the same way in the whole document.
- You receive the text only, no page image. Where those rules say "read it from the image", repair what is certain from
  the context; if it is not certain, leave it unchanged and report the segment in review_notes.
- A translator's note in brackets is allowed in the translation, but only in the case those rules name (their rule about a
  source error that changes the meaning). Report the segment in review_notes as well.
- Numbers: a placeholder such as ⟦3⟧ stands for a number, an amount with its currency, a percentage, an area with its unit,
  a date or a time that is ALREADY written the way those rules require, in the target language. Copy it exactly once, put
  it where the grammar needs it, and add no currency, % sign, unit, month or year word of your own to it.
'''
PRECEDENCE_TO_ENGLISH = '''- Rouble amounts (the client's newer instruction, 2026-12-23; it replaces rule 10 and any rule that puts the code first): figure,
  then the currency code, without ".00" and without repeating the amount in words:
  "25 700-00 (двадцать пять тысяч семьсот) рублей 00 копеек" = "25,700 RUB"; with kopecks "674,450.20 RUB".
  A placeholder for an amount is already complete: add no "RUB", "rubles" or "kopecks" to it. Words in brackets that are
  still in the text you receive stay, translated.
- "г." or "года" after a date placeholder is not translated ("⟦1⟧ г." = "⟦1⟧"). "г." before a place name is part of the
  place name in English ("г. Москва" = "Moscow").
- "⟦1⟧ (сто тысяч рублей ⟦2⟧ копеек)" = "⟦1⟧ (one hundred thousand rubles and ⟦2⟧ kopecks)".
- An ordinal ending directly after a placeholder is corrected afterwards: "на ⟦1⟧ этаже" = "on the ⟦1⟧th floor".
'''
PRECEDENCE_TO_RUSSIAN = '''- Small whole numbers stay visible as digits so that you can choose the right form ("5 business days" = "5 рабочих дней",
  "2 business days" = "2 рабочих дня"). Copy these digits exactly; never write them as words only and never add digits.
- An ordinal ("1st", "2nd") becomes a Russian ordinal with the ending the noun needs ("на 2-м этаже").
'''

_TERMS = {
    "Договор": "Agreement", "Арендодатель": "Landlord", "Арендатор": "Tenant", "Стороны": "the Parties",
    "Помещение": "the Premises", "арендная плата": "rent", "обеспечительный платёж": "security deposit",
    "акт приёма-передачи": "acceptance and transfer certificate", "дополнительное соглашение": "supplementary agreement",
    "неустойка": "penalty", "штраф": "fine", "пеня": "late-payment penalty", "доверенность": "power of attorney",
    "генеральный директор": "General Director", "рабочих дней": "business days", "календарных дней": "calendar days",
}
GLOSSARY: dict = {}
for _ru, _en in _TERMS.items():
    for _form in {_ru, _ru.replace("ё", "е")}:           # scans and most typists write е for ё
        GLOSSARY[_form] = _en
SINGLE_WORDS: dict = {}
WARNINGS: list = []


def direction(src: str, tgt: str) -> bool:
    return {src, tgt} == {"ru", "en"}


def prepare(src, dst):
    """Reads scanned pages again when their text layer is not usable Russian (engine/ru_ocr.py)."""
    WARNINGS.clear()
    if os.environ.get("MIRROR_RU_REREAD", "1") == "0":
        return ""
    from ..engine import ru_ocr
    return ru_ocr.reread(src, dst, WARNINGS)


def clean(text: str) -> str:
    return text


# ---------------------------------------------------------------- numbers
_SP = "[ \u00a0\u202f]"
NB = "\u00a0"
RU_MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября",
             "декабря"]
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
             "December"]
_EN_M = "|".join(EN_MONTHS) + "|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec"

_COMMON = [
    r"_{2,}(?:\s*[/.\-]\s*_{2,})*", r"\.{4,}|…{2,}|(?:\. ){3,}\.", r"[☐☑☒□■▢◻◼✓✔✗✘]", r"[\ue000-\uf8ff\ufffd]+",
    r"[\w.+-]+@[\w-]+\.[\w.-]+", r"(?:https?://|www\.)\S+",
    r"(?-i:\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?\b)",                 # IBAN
    r"(?<!\d)\d{2}:\d{2}:\d{6,7}:\d+(?:[-:/]\d+)*",                                             # cadastral number
    r"(?<![\w.,/-])(?:\+\d{1,3}[\s(-]*\d{3,5}\)?|8[\s-]*\(\d{3,5}\))[\d\s-]{4,}\d",           # phone
]
_LABEL = (r"(?P<label>(?<!\w)(?:ИНН(?:\s*/\s*КПП)?|КПП|ОГРН(?:ИП)?|БИК|ОКПО|ОКВЭД|[рРкК]/[сС](?:ч[её]т)?|(?:расч[её]тн\w+|корр\w*\.?)\s+сч[её]т\w*|"
          r"паспорт\w*|сери[яи]|INN|KPP|OGRN|BIK|(?:passport|account|registration|tax)\s+(?:no\.?|number))\s*:?\s*(?:№|No\.?)?\s*)"
          rf"(?P<id>\d(?:[\d/-]|{_SP}(?=\d))*\d|\d)")
_REF_RU = r"(?P<ref>(?<!\w)(?:п{1,2}|пункт\w*|подпункт\w*|ст|стать\w+|ч|част\w+|раздел\w*|приложени\w+|№)\.?\s*№?\s*)(?P<refno>\d+(?:[.,/-]\d+)*)"
_REF_EN = r"(?P<ref>(?<!\w)(?:clauses?|sections?|articles?|paragraphs?|parts?|appendix|exhibit|schedule|annex|No|Nos)\.?\s*)(?P<refno>\d+(?:[.,/-]\d+)*)"

_N_RU = rf"\d{{1,3}}(?:{_SP}\d{{3}})+(?:[,.]\d{{1,2}})?(?!\d)|\d{{1,3}}(?:\.\d{{3}})+(?:,\d{{1,2}})?(?!\d)|\d+(?:[,.]\d+)?"
_N_DASH = rf"(?:\d{{1,3}}(?:[ \u00a0\u202f.]\d{{3}})+|\d{{4,}})\s?[-–—]\s?\d{{2}}(?!\d)|\d{{1,3}}\s?[-–—]\s?00(?!\d)"
_N_EN = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?(?!\d)|\d+(?:\.\d+)?"
_CUR_RU = (r"руб(?:л[а-я]+|\.(?!\s*$|\s+(?-i:[А-ЯЁ]))|(?![а-я]))|₽|RUB|RUR|доллар\w*(?:\s+США)?|долл\.?(?:\s+США)?|USD|US\$|\$|евро|EUR|€|"
           r"юан\w+|CNY|фунт\w*\s+стерлингов|GBP|£")
_MULT_RU = r"тыс(?:яч[аи]?|\.)?|млн\.?|миллион\w*|млрд\.?|миллиард\w*"
_CENT = r"коп(?:е[а-я]+|\.(?!\s*$|\s+(?-i:[А-ЯЁ]))|(?![а-я]))|цент\w*"
_CUR_EN = r"RUB|RUR|₽|USD|US\$|\$|EUR|€|GBP|£|CNY"
_CUR_EN_WORD = r"(?:Russian\s+)?ro?ubles?|(?:U\.?S\.?\s+)?dollars?|euros?|RUB|RUR|₽|USD|EUR|€|GBP|CNY"
_MULT_EN = r"thousand|million|billion|trillion"

_RX = {
    "ru": re.compile("|".join(f"(?:{p})" for p in [
        *_COMMON, _LABEL,
        rf"(?P<dq>[«\"“„]?\s?(?P<dd>\d{{1,2}})\s?[»\"”“]?\s+(?P<dm>{'|'.join(RU_MONTHS)})\s+(?P<dy>\d{{4}}))(?!\d)",
        r"(?P<num>(?<![\d.])\d{1,2}\.\d{1,2}\.\d{4}(?!\d|\.\d))",
        r"(?<![\d:.,])(?P<th>[01]?\d|2[0-3]):(?P<tm>[0-5]\d)(?![\d:])(?:\s*(?:час(?:ов|а)?|ч\.?)(?!\w))?",
        r"(?<![\d:.,])(?P<uh>[01]?\d|2[0-3])\.(?P<um>[0-5]\d)(?:\s*(?:час(?:ов|а)?|ч\.?)(?!\w)|(?=\s+до\s+\d{1,2}\.\d{2}\s*ч))",
        r"(?P<tq>(?<!\w)[вк]\s+)(?P<vh>1\d|2[0-3])\.(?P<vm>[0-5]\d)(?![\d.]|\s*(?:%|руб|кв|м\b))",
        # "25 700-00 (...) рублей 00 копеек": kopecks after a dash; "| 580 550": a leading 1 the scan read as a stroke
        rf"(?:(?<!\w)(?P<al>[|Il!])\s?)?(?<![\w.,/-])(?P<an>{_N_DASH}|{_N_RU})(?:\s*\((?P<aw>[^()\d]{{3,160}}?(?:\d{{2}}\s*коп[а-я.]*\s*)?)\))?(?:\s*(?P<ax>{_MULT_RU}))?\s*(?P<ac>{_CUR_RU})(?![а-яё])"
        rf"(?:\s*,?\s*(?P<ak>\d{{2}})\s*(?:\([^()\d]{{3,40}}\)\s*)?(?:{_CENT}))?",
        rf"(?<![\w.,/-])(?P<pc>{_N_RU})\s*%",
        rf"(?<![\w.,/-])(?P<ar>{_N_RU})\s*(?P<au>кв\.?\s?м(?![а-яё])|м<sup>2</sup>|м[2²³](?!\w))",
        _REF_RU,
        r"(?<![\w.,/-])(?P<on>\d{1,4})-?(?P<oe>(?<=-)(?:ый|ий|ой|й|го|ого|его|му|ому|ему|м|ом|ем|ая|я|ую|ю|ое|ее|е|ые|ых|ым|ми|мя|ти|и|х))(?!\w)",
        r"[A-Z]{1,4}[-/]?\d[\w\-/.]*",
        rf"(?<![\w.,/-])(?P<gn>\d{{1,3}}(?:{_SP}\d{{3}})+(?:,\d+)?|\d+,\d+)(?![\w/-]|[.,]\d)",
        r"\d+(?:[-/.:]\d+)+", r"\d+",
    ]), re.I),
    "en": re.compile("|".join(f"(?:{p})" for p in [
        *_COMMON, _LABEL,
        rf"(?P<md>\b(?P<mm>{_EN_M})\.?\s+(?P<mdd>\d{{1,2}})(?:st|nd|rd|th)?\s*,?\s+(?P<my>\d{{4}}))(?!\d)",
        rf"(?P<dmx>(?<![\d.,])(?P<xd>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<xm>{_EN_M})\.?\s*,?\s+(?P<xy>\d{{4}}))(?!\d)",
        r"(?P<iso>(?<!\d)\d{4}-\d{2}-\d{2}(?!\d))", r"(?P<usd>(?<![\d/])\d{1,2}/\d{1,2}/\d{4}(?![\d/]))",
        r"(?<![\d:.,])(?P<th>\d{1,2})(?::(?P<tm>[0-5]\d))?\s*(?P<ap>[ap])\.?m(?!\w)(?:\.(?!\s*$|\s+(?-i:[A-Z])))?",
        rf"(?P<open>\()?(?:(?P<c1>{_CUR_EN})\s*(?P<n1>{_N_EN})(?:\s*(?P<x1>{_MULT_EN})\b)?(?:\s*\((?P<w1>[^()]{{3,160}})\))?"
        rf"|(?<![\w.,/-])(?P<n2>{_N_EN})(?:\s*\((?P<w2>[^()\d]{{3,160}})\))?(?:\s*(?P<x2>{_MULT_EN}))?\s*(?P<c2>{_CUR_EN_WORD})(?!\w)(?:\s*(?:and\s+)?(?P<k2>\d{{2}})\s*(?:kopecks?|cents?))?)",
        rf"(?<![\w.,/-])(?P<pc>{_N_EN})\s*%",
        rf"(?<![\w.,/-])(?P<ar>{_N_EN})\s*(?P<au>sq\.?\s?m\b(?:\.(?!\s*$|\s+(?-i:[A-Z])))?|sqm\b|m<sup>2</sup>|m[2²³](?!\w))",
        _REF_EN,
        r"(?P<vis>(?<![\w.,/:-])\d{1,3}(?:[-–]\d{1,3})?(?=\s*(?:\([^()\d]{2,40}\)\s*)?[A-Za-z]{2,})|(?<![\w.,/:-])\d{1,4}(?:st|nd|rd|th)\b)",
        r"[A-Z]{1,4}[-/]?\d[\w\-/.]*",
        r"(?<![\w.,/-])(?P<gn>\d{1,3}(?:,\d{3})+(?:\.\d+)?)(?![\w/-]|[.,]\d)",
        r"(?<![\w.,/-])(?P<dec>\d+\.\d+)(?=\s+(?:times?|hours?|years?|months?|days?|met(?:er|re)s?|square|per|kW|kg|km|cm|mm)\b)",
        r"\d+(?:[-/.:]\d+)+", r"\d+",
    ]), re.I),
}

# ---- numerals in words
_UNITS = {"нол": 0, "один": 1, "одн": 1, "два": 2, "две": 2, "двух": 2, "двум": 2, "три": 3, "трех": 3, "трем": 3, "четыр": 4,
          "пят": 5, "шест": 6, "сем": 7, "восем": 8, "восьм": 8, "девят": 9, "десят": 10}
_TEENS = {"одиннадцат": 11, "двенадцат": 12, "тринадцат": 13, "четырнадцат": 14, "пятнадцат": 15, "шестнадцат": 16,
          "семнадцат": 17, "восемнадцат": 18, "девятнадцат": 19}
_TENS = {"двадцат": 20, "тридцат": 30, "сорок": 40, "пятьдесят": 50, "пятидесят": 50, "шестьдесят": 60, "шестидесят": 60,
         "семьдесят": 70, "семидесят": 70, "восемьдесят": 80, "восьмидесят": 80, "девяност": 90}
_HUNDREDS = {"двести": 200, "двухсот": 200, "триста": 300, "трехсот": 300, "четыреста": 400, "четырехсот": 400, "пятьсот": 500,
             "пятисот": 500, "шестьсот": 600, "шестисот": 600, "семьсот": 700, "семисот": 700, "восемьсот": 800,
             "восьмисот": 800, "девятьсот": 900, "девятисот": 900, "сто": 100, "ста": 100}
_ALL = sorted({**_TEENS, **_TENS, **_HUNDREDS, **_UNITS}.items(), key=lambda kv: -len(kv[0]))
_ENDING = re.compile(r"(?:ь|и|ью|а|о|у|ый|ого|ому|ой|е|ух|ех|ум|ем|ырех|е|х|м)?")


def words_to_int(words: str):
    """'сто двадцать пять тысяч' in any case -> 125000, or None when a word is not understood."""
    total = cur = 0
    seen = False
    for w in re.findall(r"[а-я]+", (words or "").lower().replace("ё", "е")):
        if w == "и":
            continue
        scale = 10**3 if w.startswith("тысяч") else 10**6 if w.startswith("миллион") else 10**9 if w.startswith("миллиард") else 0
        if scale:
            total, cur, seen = total + (cur or 1) * scale, 0, True
            continue
        for stem, n in _ALL:
            if w == stem or w.startswith(stem) and len(w) - len(stem) <= 3 and _ENDING.fullmatch(w[len(stem):]):
                cur, seen = cur + n, True
                break
        else:
            return None
    return total + cur if seen else None


def _plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(n) % 100
    return many if 11 <= n <= 19 else one if n % 10 == 1 else few if 2 <= n % 10 <= 4 else many


def int_to_words(n: int) -> str:
    """125000 -> 'сто двадцать пять тысяч' (masculine, nominative: before 'рублей')."""
    ones = "ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать " \
           "пятнадцать шестнадцать семнадцать восемнадцать девятнадцать".split()
    tens = "_ _ двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто".split()
    hundreds = "_ сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот".split()

    def three(k, feminine=False):
        out = [hundreds[k // 100]] if k >= 100 else []
        k %= 100
        if k >= 20:
            out.append(tens[k // 10])
            k %= 10
        if k:
            out.append({1: "одна", 2: "две"}.get(k, ones[k]) if feminine else ones[k])
        return out

    if n == 0:
        return "ноль"
    parts = []
    for size, forms, fem in ((10**9, ("миллиард", "миллиарда", "миллиардов"), False),
                             (10**6, ("миллион", "миллиона", "миллионов"), False), (10**3, ("тысяча", "тысячи", "тысяч"), True)):
        k, n = divmod(n, size)
        if k:
            parts += three(k, fem) + [_plural(k, *forms)]
    return " ".join(parts + three(n))


def _group(digits: str, sep: str) -> str:
    return re.sub(r"(?<=\d)(?=(?:\d{3})+$)", sep, digits) if len(digits) > 3 else digits


def _split(raw: str, src: str) -> tuple[str, str]:
    """-> (whole digits, decimal digits)"""
    s = re.sub(_SP, "", raw)
    if src == "en":
        whole, _, dec = s.replace(",", "").partition(".")
        return whole, dec
    if "," in s:
        whole, _, dec = s.partition(",")
        return whole.replace(".", ""), dec
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        return s.replace(".", ""), ""
    whole, _, dec = s.partition(".")
    return whole, dec


def _fmt(raw: str, src: str) -> str:
    whole, dec = _split(raw, src)
    if src == "ru":
        return _group(whole, ",") + ("." + dec if dec else "")
    return _group(whole, NB) + ("," + dec if dec else "")


def _code(cur: str) -> str:
    c = cur.casefold()
    for start, code in (("ру", "RUB"), ("rub", "RUB"), ("rur", "RUB"), ("₽", "RUB"), ("roub", "RUB"), ("russian", "RUB"), ("дол", "USD"),
                        ("dol", "USD"), ("u", "USD"), ("$", "USD"), ("ев", "EUR"), ("eu", "EUR"), ("€", "EUR"), ("юан", "CNY"), ("cny", "CNY"),
                        ("фун", "GBP"), ("gbp", "GBP"), ("£", "GBP")):
        if c.startswith(start):
            return code
    return cur.upper()


NOTE_EN = "[Translator's note: the amount in figures and the amount in words do not match in the source.]"
NOTE_RU = "[Примечание переводчика: сумма цифрами и сумма прописью в оригинале не совпадают.]"
_FLAG = "Amount in figures ({}) does not match the amount in words ({}): translated as written, with a translator's note"
_ORD_CARDINAL = {"ти", "ми", "мя", "х", "и"}             # "5-ти", "3-х": a cardinal number, not an ordinal


def _date_en(d, m, y):
    return f"{EN_MONTHS[m - 1]} {d}, {y}"


def _date_ru(d, m, y):
    return f"{d}{NB}{RU_MONTHS[m - 1]} {y}{NB}г."


def _valid(d, m, y) -> bool:
    try:
        date(y, m, d)
        return True
    except ValueError:
        return False


def protect(text: str, src: str, glossary=None):
    """-> (text with ⟦n⟧ tokens, values already written the target language's way, flags for the reviewer)"""
    from ..engine.ordinals import english
    values: list[str] = []
    flags: list[str] = []
    alone = not re.search(r"[^\W\d_]{2,}", re.sub(rf"</?(?:b|i|sup|sub)>|{_CUR_EN_WORD}|{_CUR_EN}|kopecks?", "", text, flags=re.I))

    def token(v: str) -> str:
        values.append(v)
        return f"⟦{len(values)}⟧"

    def day(d, m, y, v, out):
        if _valid(d, m, y):
            return token(out(d, m, y))
        flags.append("Impossible date kept as written: " + v)
        return token(v)

    def clock(h, mi, half=None):
        h, mi = int(h), int(mi or 0)
        if src == "ru":
            return token(f"{h % 12 or 12}:{mi:02d} {'PM' if h >= 12 else 'AM'}")
        return token(f"{h % 12 + (12 if half == 'p' else 0)}:{mi:02d}")

    def from_russian(m):
        v, g = m.group(), m.groupdict()
        if g["dq"]:
            y = int(g["dy"])
            return day(int(g["dd"]), RU_MONTHS.index(g["dm"].lower()) + 1, y, v, _date_en)
        if g["num"]:
            return day(*map(int, v.split(".")), v, _date_en)
        for h, mi in (("th", "tm"), ("uh", "um")):
            if g[h]:
                return clock(g[h], g[mi])
        if g["vh"]:
            return g["tq"] + clock(g["vh"], g["vm"])
        if g["an"]:
            lead = v[:m.start("an") - m.start()]          # a stroke before the figure, "" as a rule
            whole, dec = _split(re.sub(r"\s?[-–—]\s?(?=\d{2}$)", ",", g["an"]), "ru")
            code, words = _code(g["ac"]), g["aw"]
            spoken = re.split(r"руб|доллар|евро|юан|фунт", words, flags=re.I)[0] if words else ""
            said = words_to_int(spoken)
            if words and said is None:                   # brackets with something else: only the figure is ours
                return lead + token(_group(whole, ",") + ("." + dec if dec else "")) + _RX["ru"].sub(from_russian, v[m.end("an") - m.start():])
            mult = (g["ax"] or "").lower()
            scale, factor = ("", 1) if not mult else (" thousand", 10**3) if mult.startswith("тыс") else \
                (" million", 10**6) if re.match("млн|милли(?!ард)", mult) else (" billion", 10**9)
            if lead and words and not mult and len(whole) % 3 == 0 and said == int("1" + whole):
                flags.append(f"The scan shows {lead.strip()} {g['an']}: read as 1 {g['an']}, as the amount in words says")
                whole, lead = "1" + whole, ""
            # kopecks may be written after the figure, after the currency and inside the brackets
            rest = words[len(spoken):] if words else ""
            inside = re.search(r"(\d{2})\s*(?:коп|цент)", rest, re.I)
            odd = not inside and re.search(r"коп|цент", rest, re.I)         # kopecks in words: keep the words
            seen = {c.ljust(2, "0") for c in ("" if mult else dec, g["ak"], inside and inside[1]) if c}
            cents = dec if mult else next((c.ljust(2, "0") for c in (g["ak"], dec, inside and inside[1]) if c), "")
            if not mult and cents == "00" and code == "RUB":
                cents = ""
            figure = f"{_group(whole, ',')}{'.' + cents if cents else ''}{scale}"
            out = lead + token(f"{figure} RUB" if code == "RUB" else f"{code} {figure}")
            value = Decimal(f"{whole}.{dec or 0}") * factor if mult else int(whole)
            wrong = len(seen) > 1 or bool(words) and said not in (value, int(whole))
            if words and (wrong or odd or code != "RUB"):                 # the words are left out only when they say the same as the figure
                inner = words.strip()
                if spoken == words:
                    unit = {"RUB": "рублей", "USD": "долларов США", "EUR": "евро", "CNY": "юаней", "GBP": "фунтов стерлингов"}[code]
                    inner += f" {unit}" + (f" {g['ak']} {'копеек' if code == 'RUB' else 'центов'}" if g["ak"] else "")
                out += " (" + re.sub(r"\d+", lambda k: token(k.group()), inner) + ")"
            if wrong:
                flags.append(_FLAG.format(g["an"], (words or v).strip()))
                out += " " + token(NOTE_EN)
            return out
        if g["pc"]:
            return token(_fmt(g["pc"], "ru") + "%")
        if g["ar"]:
            unit = "sq. m" if g["au"].lower().startswith("кв") else "m³" if "³" in g["au"] else "m²"
            return token(f"{_fmt(g['ar'], 'ru')} {unit}")
        if g["on"]:
            n = int(g["on"])
            if g["oe"].lower() == "х" and n >= 100:
                return token(f"{n}s")                    # 1990-х
            return token(str(n) if g["oe"].lower() in _ORD_CARDINAL else f"{n}{english(n)}")
        if g["gn"]:
            return token(_fmt(g["gn"], "ru"))
        return token(v)

    def from_english(m):
        v, g = m.group(), m.groupdict()
        if g["md"] or g["dmx"]:
            d, mo, y = (g["mdd"], g["mm"], g["my"]) if g["md"] else (g["xd"], g["xm"], g["xy"])
            month = [x[:3].lower() for x in EN_MONTHS].index(mo[:3].lower()) + 1
            return day(int(d), month, int(y), v, _date_ru)
        if g["iso"] or g["usd"]:
            if g["iso"]:
                y, mo, d = map(int, v.split("-"))
            else:
                mo, d, y = map(int, v.split("/"))         # American order: month / day / year
            return day(d, mo, y, v, lambda d, mo, y: f"{d:02d}.{mo:02d}.{y}")
        if g["th"]:
            if not 1 <= int(g["th"]) <= 12:
                return token(v)
            return clock(g["th"], g["tm"], g["ap"].lower())
        if g["c1"] or g["c2"]:
            raw, code = g["n1"] or g["n2"], _code(g["c1"] or g["c2"])
            whole, dec = _split(raw, "en")
            cents, words, mult = g["k2"] or dec, (g["w1"] or g["w2"] or "").strip(), g["x1"] or g["x2"]
            opening = g["open"] or ""
            scale = "" if not mult else NB + {"thousand": "тыс.", "million": "млн", "billion": "млрд", "trillion": "трлн"}[mult.lower()]
            figure = _group(whole, NB)
            said = words_value(re.split(r"ro?uble|dollar|euro", words, flags=re.I)[0].strip(" ,")) if words else None
            wrong = said is not None and said != int(whole) and not mult
            if code != "RUB" or mult or wrong or words and said is None or alone or opening or len(cents) not in (0, 2):
                unit = "руб." if code == "RUB" else code
                out = opening + token(f"{figure}{',' + cents if cents else ''}{scale}{NB}{unit}")
                if words:                                # the AI translates the words themselves
                    out += " (" + _RX["en"].sub(from_english, words) + ")"
                if wrong:
                    flags.append(_FLAG.format(raw, words))
                    out += " " + token(NOTE_RU)
                return out
            n = int(whole)
            out = f"{figure} ({int_to_words(n)}) {_plural(n, 'рубль', 'рубля', 'рублей')}"
            if cents:
                out += f" {cents} {_plural(int(cents), 'копейка', 'копейки', 'копеек')}"
            return token(out)
        if g["pc"]:
            return token(_fmt(g["pc"], "en") + NB + "%")
        if g["ar"]:
            unit = "кв. м" if g["au"].lower().startswith("sq") else "м³" if "³" in g["au"] else "м²"
            return token(f"{_fmt(g['ar'], 'en')}{NB}{unit}")
        if g["vis"]:
            return v                                     # the AI must see it to choose день / дня / дней
        if g["gn"] or g["dec"]:
            return token(_fmt(v, "en"))
        return token(v)

    def sub(m):
        if m.group("label"):
            return m.group("label") + token(m.group("id"))
        if m.group("ref"):
            return m.group("ref") + token(m.group("refno"))
        # a digit inside a Russian word is a misread letter ("6удет", "3аявление"): the AI repairs it
        if src == "ru" and re.fullmatch(r"[0346]", m.group()) and re.match(r"[а-яё]{2}", text[m.end():]) and m.string is text \
                and not re.search(r"\d$", text[:m.start()]):
            return m.group()
        return from_russian(m) if src == "ru" else from_english(m)

    return _RX[src].sub(sub, text), values, flags


_DIGITS = re.compile(r"\d+")


def check(protected: str, target: str) -> list[str]:
    """The placeholder check, and for the small numbers the AI can see (English -> Russian): the same numbers, no others."""
    from ..engine.protect import TAG, TOKEN, check as tokens
    issues = tokens(protected, target)
    s, t = (TAG.sub("", TOKEN.sub(" ", x or "")) for x in (protected, target))
    want = Counter(_DIGITS.findall(re.sub(r"\d+(?:st|nd|rd|th)\b", "", s, flags=re.I)))
    ordinals = Counter(_DIGITS.findall(" ".join(re.findall(r"\d+(?=st|nd|rd|th)", s, re.I))))
    got = Counter(_DIGITS.findall(t))
    if want - got:
        issues.append("number missing or changed: " + ", ".join(sorted((want - got).elements())))
    if got - want - ordinals:
        issues.append("number added: " + ", ".join(sorted((got - want - ordinals).elements())))
    return issues


def validate(protected: str, target: str, src: str) -> list[str]:
    """Advice for the reviewer after translation."""
    if src == "en":
        out = check(protected, target)
        left = re.findall(r"\b[A-Za-z]{3,}(?:\s+[a-z]{3,}){3,}", target)
        return out + (["English text left in the translation: " + left[0][:40]] if left else [])
    out = []
    left = re.findall(r"[А-Яа-яЁё]{2,}", target)
    if left:
        out.append("Russian text left in the translation: " + ", ".join(left[:3]))
    return out


def tidy(text: str, tgt: str) -> str:
    """Small typographic rules (21 and 20 of the prompts) and doubled units the AI may add to a finished figure."""
    text = re.sub(r"%(?:\s*%)+", "%", text)
    if tgt == "en":
        months = "|".join(EN_MONTHS)
        text = re.sub(r"\b(RUB|USD|EUR|CNY|GBP)\s+(?=\1\b)", "", text)
        text = re.sub(r"\bRUB (?=\d[\d,.]*(?: (?:thousand|million|billion))? RUB\b)", "", text)
        text = re.sub(r"(?<=\d RUB) (?:Russian )?ro?ubles?\b", "", text)
        text = re.sub(rf"\b((?:{months}) \d{{1,2}}, \d{{4}})(?:\s+(?:г\.|года|year\b))", r"\1", text)
        return text.replace("«", "“").replace("»", "”")
    text = re.sub(r"г\.\s*(?:г\.|года|год)", "г.", text)
    text = text.replace("г..", "г.").replace("руб..", "руб.")
    text = re.sub(r"“([^“”]*)”", r"«\1»", text)
    text = re.sub(r"№\s*(?=\d)", "№" + NB, text)
    text = re.sub(r"(?<=\d) ?%", NB + "%", text)
    return re.sub(r"\b([А-ЯЁ]\.) ?([А-ЯЁ]\.) ?(?=[А-ЯЁ][а-яё])", rf"\1{NB}\2{NB}", text)
