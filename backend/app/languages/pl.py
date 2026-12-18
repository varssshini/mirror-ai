"""Polish <-> English rules. Independent of Italian and Dutch (those files are not touched).

PROMPT_RULES  : Polish -> English (certified legal translator rules supplied by the client)
TO_POLISH     : English -> Polish (pl-PL)
protect()     : deterministic handling of dates, amounts, areas, identifiers (never left to the model)
validate()    : deterministic check of a translated segment
fix_ocr()     : the OCR repairs that the rules call "always" (zt = zł, ztotych = złotych)
clean()       : quotation marks, American spelling for English output
"""
from __future__ import annotations

import re
from datetime import date

GLOSSARY: dict = {}        # the term list lives in the prompt; sending it twice would only cost tokens
SINGLE_WORDS: dict = {}


WARNINGS: list = []          # messages for the job report (reset on every prepare)


def prepare(src, dst):
    """Fresh Polish OCR for scanned pages whose text layer is damaged. Never blocks a job: if Tesseract is
    missing the existing text layer is used and the reason is reported."""
    import os
    WARNINGS.clear()
    if os.environ.get("MIRROR_PL_REREAD") != "1":
        return ""                       # default: the text layer of the file is translated, as in V11
    from ..engine import pl_ocr
    try:
        return pl_ocr.reread(src, dst)
    except pl_ocr.OcrUnavailable as e:
        WARNINGS.append(str(e))
    except Exception as e:  # noqa: BLE001
        WARNINGS.append(f"Polish OCR could not run ({e}); the existing text layer is used.")
    return ""


def direction(src, tgt):
    return (src, tgt) in (("pl", "en"), ("en", "pl"))


PROMPT_RULES = '''You are a certified legal translator. Translate Polish contract documents into English.
The documents are scanned lease agreements and amendments (Aneks do Umowy najmu) with
stamps, signatures, watermarks and a damaged OCR text layer.

PRIORITY: fidelity to the source. Never summarize, improve, correct, or omit anything.
Translate each text block separately, keep blocks in the same order, and do not move
text between blocks.

SOURCE TEXT
1. If a page image is provided, read from the image and ignore the garbled text layer.
2. OCR damage is common: Polish letters turn into q, g, ^, ?, 6, t, i, f, O
   (nast^puje = następuje, S^dowego = Sądowego, Spotka = Spółka, G6rze = Górze,
   wysokosO = wysokość). "zt" always means "zł" and "ztotych" means "złotych".
   Repair obvious OCR errors silently. Never invent text that is missing or unreadable.
3. Ignore watermarks ("Confidential ..."), signatures and illegible stamp fragments.
   Keep legible stamp details (company name, address, NIP, REGON, KRS, phone, fax)
   unchanged. Translate only stamp labels, e.g. PREZES ZARZĄDU -> PRESIDENT OF THE
   MANAGEMENT BOARD.
4. A block that starts in lower case or mid-sentence continues the previous block:
   translate it so it joins naturally and do not capitalize it.

DO NOT CORRECT THE SOURCE
5. Translate what is written, even if it looks like an error. Keep clause numbering
   (I, II, III...) exactly as in the source, including gaps. Keep repeated words
   ("z dnia z dnia") only if translating them stays natural.
6. If a source error changes the meaning (an amount in figures that differs from the
   amount in words, a wrong party name, a missing unit), translate literally and add a
   short note: [Translator's note: ...]. Otherwise add no notes.

TERMS (use these consistently, always capitalized, for every grammatical form)
Wynajmujący = Landlord; Najemca = Tenant; Umowa = the Agreement; Aneks = this Amendment;
Okres Najmu = Lease Period; strony = the parties; Spółka Jawna = general partnership;
Sp. z o.o. = Sp. z o.o. (limited liability company); Wspólnik = Partner;
Prezes Zarządu = President of the Management Board; kapitał zakładowy = share capital;
czynsz najmu = rent; opłata za najem = rental fee; podlicznik = sub-meter;
protokół ze stanu liczników = meter reading report; zryczałtowana wysokość = lump sum;
netto = net; powierzchnie biurowe = office areas; powierzchnie komunikacyjne =
circulation areas; pomieszczenia = premises; załącznik = appendix; egzemplarz = copy;
na czas oznaczony = for a fixed term; na czas nieoznaczony = for an indefinite term;
okres wypowiedzenia = notice period; na wyłączność = for exclusive use;
agregat wody lodowej = chilled water unit; urządzenia wentylacyjne = ventilation
equipment; temperatura nawiewu = supply air temperature; wiata = shelter;
stojak na rowery = bicycle rack; maszty na flagi = flagpoles;
podwieszany sufit = suspended ceiling; klatka schodowa = staircase.
Floors: parter = ground floor; pierwsze piętro = first floor; drugie piętro = second floor.

FIXED WORDING FOR REPEATED CLAUSES (use exactly)
- Aneks nr X do Umowy najmu nieruchomości = Amendment No. X to the Real Estate Lease
  Agreement
- zawarty w Zielonej Górze, dnia ... = concluded in Zielona Góra on ...
- pomiędzy: Wynajmującym ... a Najemcą = between: the Landlord ... and the Tenant
- wpisanym do Krajowego Rejestru Sądowego prowadzonego przez Sąd Rejonowy w Zielonej
  Górze, VIII Wydział Gospodarczy Krajowego Rejestru Sądowego pod nr KRS ... = entered in
  the National Court Register kept by the District Court in Zielona Góra, 8th Commercial
  Division of the National Court Register, under KRS no. ...
- reprezentowanym przez = represented by
- na podstawie wpisu do KRS = on the basis of the entry in the KRS
- adres do korespondencji = correspondence address; jw. = as above
- zwana dalej „Najemcą" = hereinafter the "Tenant"
- Poczynając od dnia ... strony uzgadniają co następuje = With effect from ..., the
  parties agree as follows
- Pozostałe warunki umowy pozostają bez zmian = All other terms of the Agreement remain
  unchanged.
- Aneks sporządzono w dwóch jednobrzmiących egzemplarzach po jednym egzemplarzu dla
  każdej ze stron = This Amendment has been drawn up in two identical copies, one copy
  for each of the parties.
- Czynsz najmu zostanie naliczony proporcjonalnie do zwiększonych powierzchni na
  dotychczasowych warunkach = The rent will be calculated in proportion to the increased
  areas on the existing terms.
- Wszystkie wymienione kwoty są kwotami netto = All amounts stated are net amounts.
- Koszty dostarczenia wody i odprowadzania ścieków strony ustalają w zryczałtowanej
  wysokości ... miesięcznie = The parties set the costs of water supply and sewage
  disposal at a lump sum of ... per month.
- Zmianie ulega § 3 ust. 1, który otrzymuje następujące brzmienie = Section 3(1) is
  amended and shall read as follows

NUMBERS AND DATES
7. Dates are day.month.year. Write them as "1 August 2014". Drop the "r." after years.
8. Decimal commas become points: 87,35 m2 = 87.35 m²; 210,105 m2 = 210.105 m² (a decimal,
   not a thousand). Amounts: "350,00 zł (trzysta pięćdziesiąt złotych)" = "PLN 350.00
   (three hundred and fifty zlotys)". Translate both the figure and the words. Use the
   amount-in-words and surrounding pages to resolve ambiguous separators
   (50,000,00 = 50.000,00 = PLN 50,000.00).
9. Room and area codes such as (2.10, 2.11, 2.12, 2.13) are identifiers. Never change
   them. Keep temperatures as written (32 °C).
10. "ok." = approx.; "nr" = No.; § stays §; ust. = paragraph; pkt = item. Roman
    numerals before a noun are ordinals (VIII Wydział = 8th Division); clause numbers
    stay Roman.

NAMES AND IDENTIFIERS
11. Return declined names to the base form: Zdzisława Kuligowskiego = Zdzisław Kuligowski;
    Armana Sztachelskiego = Arman Sztachelski. Never translate surnames.
12. Keep company names, street addresses, postal codes, and all identifiers (NIP, REGON,
    KRS, PKD, phone, fax, email) digit for digit as written. Gloss the acronyms in full the
    first time only: KRS (National Court Register), NIP (Tax Identification Number),
    REGON (National Business Registry Number), PKD (Polish Classification of Activities).
    Repair an email or number only if the clean version appears elsewhere in the document.

STYLE
13. Use precise, formal legal English. Use "shall" for obligations, "will" for future
    facts, and present tense for declarations. Do not translate word for word.
14. Quotation marks „…" become "…". Quoted contract wording stays in quotation marks.
15. Keep line breaks, list markers (I., a., b.) and formatting exactly as in the source.
    Leave page numbers unchanged.

OUTPUT LANGUAGE: American English (en-US) spelling and vocabulary (center, organization,
license, meter). Where these rules give a specific wording or date format, the rules win.
Where these rules differ from the general instructions above, these rules win. Dates, amounts
and areas that appear as ⟦n⟧ tokens are already converted: copy the tokens, do not rewrite them.
Amounts written in words are not tokens: translate them, and make them match the figure.'''

TO_POLISH = '''You are a certified legal translator. Translate English contract documents into Polish
(pl-PL). The documents are lease agreements and amendments (Aneks do Umowy najmu).
Register: formal legal Polish, as used in Polish commercial contracts.
The source English may be British, American, Australian, Canadian, Indian or any other variety:
keep the contractual meaning whatever the regional convention.

PRIORITY: fidelity to the source. Never summarize, improve, correct, or omit anything.
Translate each text block separately, keep blocks in the same order, and do not move
text between blocks.

SOURCE TEXT
1. Source text may contain OCR errors (broken words, wrong characters, missing spaces).
   Repair obvious errors silently. Never invent text that is missing or unreadable.
2. Ignore watermarks, signatures and illegible stamp fragments. Keep legible stamp
   details (company name, address, tax and registry numbers, phone, fax) unchanged.
   Translate only stamp labels, e.g. PRESIDENT OF THE MANAGEMENT BOARD -> PREZES ZARZĄDU.
3. A block that starts in lower case or mid-sentence continues the previous block:
   translate it so it joins naturally with correct grammatical agreement, and do not
   capitalize it.

DO NOT CORRECT THE SOURCE
4. Translate what is written, even if it looks like an error. Keep clause numbering
   (I, II, III... or 1, 2, 3...) exactly as in the source, including gaps.
5. If a source error changes the meaning (an amount in figures that differs from the
   amount in words, a wrong party name, a missing unit), translate literally and add a
   short note: [Uwaga tłumacza: ...]. Otherwise add no notes.

DEFINED TERMS (capitalize always; decline correctly in every case)
Landlord = Wynajmujący (Wynajmującego, Wynajmującemu, Wynajmującym)
Tenant = Najemca (Najemcy, Najemcy [dat.], Najemcę, Najemcą)
the Agreement = Umowa; this Amendment = Aneks; Lease Period = Okres Najmu;
the parties = strony; general partnership = spółka jawna; Partner = Wspólnik;
Sp. z o.o. stays Sp. z o.o.; President of the Management Board = Prezes Zarządu;
share capital = kapitał zakładowy; rent = czynsz najmu; rental fee = opłata za najem;
sub-meter = podlicznik; meter reading report = protokół ze stanu liczników;
lump sum = ryczałt / w zryczałtowanej wysokości; net = netto;
office areas = powierzchnie biurowe; circulation areas = powierzchnie komunikacyjne;
premises = pomieszczenia; appendix = załącznik; copy = egzemplarz;
for a fixed term = na czas oznaczony; for an indefinite term = na czas nieoznaczony;
notice period = okres wypowiedzenia; for exclusive use = na wyłączność;
chilled water unit = agregat wody lodowej; ventilation equipment = urządzenia
wentylacyjne; supply air temperature = temperatura nawiewu; shelter = wiata;
bicycle rack = stojak na rowery; flagpoles = maszty na flagi;
suspended ceiling = podwieszany sufit; staircase = klatka schodowa.
Floors (British numbering): ground floor = parter; first floor = pierwsze piętro;
second floor = drugie piętro.

FIXED WORDING FOR REPEATED CLAUSES (use exactly)
- Amendment No. X to the Real Estate Lease Agreement = Aneks nr X do Umowy najmu
  nieruchomości
- concluded in Zielona Góra on ... = zawarty w Zielonej Górze, dnia ...
- between: the Landlord ... and the Tenant = pomiędzy: Wynajmującym ... a Najemcą
- entered in the National Court Register kept by the District Court in Zielona Góra,
  8th Commercial Division of the National Court Register, under KRS no. ... = wpisanym
  do Krajowego Rejestru Sądowego prowadzonego przez Sąd Rejonowy w Zielonej Górze,
  VIII Wydział Gospodarczy Krajowego Rejestru Sądowego pod nr KRS ...
  (use "wpisaną" when the party is a feminine entity such as a spółka)
- represented by = reprezentowanym przez (reprezentowaną przez for a feminine entity)
- on the basis of the entry in the KRS = na podstawie wpisu do KRS
- correspondence address = adres do korespondencji; as above = jw.
- hereinafter the "Tenant" = zwana dalej „Najemcą"; hereinafter the "Landlord" =
  zwany dalej „Wynajmującym"
- With effect from ..., the parties agree as follows = Poczynając od dnia ... strony
  uzgadniają co następuje
- All other terms of the Agreement remain unchanged. = Pozostałe warunki umowy
  pozostają bez zmian.
- This Amendment has been drawn up in two identical copies, one copy for each of the
  parties. = Aneks sporządzono w dwóch jednobrzmiących egzemplarzach po jednym
  egzemplarzu dla każdej ze stron.
- The rent will be calculated in proportion to the increased areas on the existing
  terms. = Czynsz najmu zostanie naliczony proporcjonalnie do zwiększonych powierzchni
  na dotychczasowych warunkach.
- All amounts stated are net amounts. = Wszystkie wymienione kwoty są kwotami netto.
- The parties set the costs of water supply and sewage disposal at a lump sum of ...
  per month. = Koszty dostarczenia wody i odprowadzania ścieków strony ustalają
  w zryczałtowanej wysokości ... miesięcznie.
- Section 3(1) is amended and shall read as follows = Zmianie ulega § 3 ust. 1, który
  otrzymuje następujące brzmienie

NUMBERS AND DATES
6. Dates: "1 August 2014" = "1 sierpnia 2014 r." (month in the genitive, lowercase;
   "r." after the year). Numeric dates are written dd.mm.yyyy.
7. Decimal points become commas, thousands are separated by a space or a period:
   87.35 m² = 87,35 m²; PLN 1,430.00 = 1 430,00 zł. Write currency after the number
   (350,00 zł). Write amounts in words with correct Polish number and case:
   "PLN 350.00 (three hundred and fifty zlotys)" = "350,00 zł (słownie: trzysta
   pięćdziesiąt złotych)". Make sure the words match the figure in the source.
8. Room and area codes such as (2.10, 2.11, 2.12, 2.13) are identifiers. Never change
   them. Keep temperatures as written (32 °C).
9. "approx." = ok.; "No." = nr; "Section 3(1)" = § 3 ust. 1; "item" = pkt; "8th Division" =
   VIII Wydział. Clause numbers keep their form.

NAMES AND IDENTIFIERS
10. Keep company names, street addresses, postal codes, and all identifiers (NIP, REGON,
    KRS, PKD, phone, fax, email) digit for digit as written. Do not gloss Polish
    acronyms.
11. Decline personal names correctly in context (Arman Sztachelski -> Armana
    Sztachelskiego). Never translate surnames.

GRAMMAR AND STYLE
12. Decline all nouns, adjectives, and numerals correctly (7 cases). Use the correct
    plural forms (1 egzemplarz, 2-4 egzemplarze, 5+ egzemplarzy).
13. Keep every Polish diacritic (ą ć ę ł ń ó ś ź ż). Never replace them with plain
    letters.
14. Use the formal impersonal contract style: "Wynajmujący zobowiązuje się...",
    "Najemca wnioskuje, aby...". Render "shall" for obligations as the present tense of
    the verb or "zobowiązuje się"; render "will" as the future tense. Do not translate
    word for word.
15. Quotation marks "…" become „…". Quoted contract wording stays in quotation marks.
16. Polish runs 10-30% longer than English. Prefer concise legal phrasing and standard
    abbreviations (np., tj., m.in., ul., nr), but never at the cost of precision.
17. Keep line breaks, list markers (I., a., b.) and formatting exactly as in the source.
    Leave page numbers unchanged.

Where these rules differ from the general instructions above, these rules win. Dates, amounts
and areas that appear as ⟦n⟧ tokens are already converted: copy the tokens, do not rewrite them.
Amounts written in words are not tokens: translate them in the correct case, matching the figure.'''

# ---------------------------------------------------------------- numbers, dates, identifiers
PL_MONTHS = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia",
             "września", "października", "listopada", "grudnia"]
PL_NOMINATIVE = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień",
                 "wrzesień", "październik", "listopad", "grudzień"]
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
             "October", "November", "December"]
_PL_ALL = PL_MONTHS + PL_NOMINATIVE
_PL_IDX = {m.casefold(): i % 12 for i, m in enumerate(_PL_ALL)}
_EN_IDX = {m.casefold(): i for i, m in enumerate(EN_MONTHS)}

GROUPED = r"\d{1,3}(?:[  .,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?"
CUR = r"(?:zł|zl|PLN|EUR|USD|GBP|€|£|\$)"
AREA = r"(?:m²|m³|m2|m3|cm²|km²|ha)"
_DATE_PL = rf"\d{{1,2}}\s+(?:{'|'.join(_PL_ALL)})\s+\d{{4}}(?:\s*r\.?)?"
_DATE_PL_NUM = r"\d{1,2}[./-]\d{1,2}[./-]\d{4}(?:\s*r\.?)?"
_EN_M = "|".join(EN_MONTHS)
_DATE_EN_DMY = rf"\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_EN_M})\s*,?\s+\d{{4}}"
_DATE_EN_MDY = rf"(?:{_EN_M})\s+\d{{1,2}}(?:st|nd|rd|th)?\s*,?\s+\d{{4}}"

_RX_SRC = {
    "pl": re.compile("|".join([
        r"https?://\S+|www\.\S+", r"[\w.+-]+@[\w-]+\.[\w.-]+",
        r"_{2,}|\.{4,}|[☐☑☒□■✓✔]", r"\{\{[^{}\n]+\}\}|⟦\d+⟧",
        f"(?P<d1>{_DATE_PL})", f"(?P<d2>{_DATE_PL_NUM})",
        f"(?P<ca>{GROUPED})\\s*(?P<cb>{CUR})(?![\\w])",
        f"(?P<cc>{CUR})\\s*(?P<cd>{GROUPED})",
        f"(?P<ua>{GROUPED})\\s*(?P<ub>{AREA})(?![\\w])",
        r"\b\d{2}-\d{3}\b", r"\+?\d[\d ()-]{6,}\d",
        r"\b[A-Za-z]+[-/]?\d[\w./-]*", r"\b\d+[A-Za-z][\w./-]*",
        r"\d+(?:[.,/:-]\d+)*",
    ]), re.I),
    "en": re.compile("|".join([
        r"https?://\S+|www\.\S+", r"[\w.+-]+@[\w-]+\.[\w.-]+",
        r"_{2,}|\.{4,}|[☐☑☒□■✓✔]", r"\{\{[^{}\n]+\}\}|⟦\d+⟧",
        f"(?P<d1>{_DATE_EN_DMY})", f"(?P<d3>{_DATE_EN_MDY})", f"(?P<d2>{_DATE_PL_NUM})",
        f"(?P<ca>{GROUPED})\\s*(?P<cb>{CUR})(?![\\w])",
        f"(?P<cc>{CUR})\\s*(?P<cd>{GROUPED})",
        f"(?P<ua>{GROUPED})\\s*(?P<ub>{AREA})(?![\\w])",
        r"\b\d{2}-\d{3}\b", r"\+?\d[\d ()-]{6,}\d",
        r"\b\d+(?:st|nd|rd|th)\b",          # ordinals: the rules turn "8th Division" into "VIII Wydział"
        r"\b[A-Za-z]+[-/]?\d[\w./-]*", r"\b\d+[A-Za-z][\w./-]*",
        r"\d+(?:[.,/:-]\d+)*",
    ]), re.I),
}


def _parse(num: str, src: str):
    """(integer digits, decimals or None) or None when the separators are ambiguous."""
    s = num.replace(" ", " ").strip()
    if src == "pl":
        if s.count(",") > 1:
            return None
        if "," in s:
            a, b = s.split(",")
            if not re.fullmatch(r"\d{1,3}(?:[ .]\d{3})*|\d+", a):
                return None
            return re.sub(r"[ .]", "", a), b
        if re.fullmatch(r"\d{1,3}(?: \d{3})+", s):
            return s.replace(" ", ""), None
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
            return None                        # 1.430 : thousands or decimals? let the words decide
        if "." in s and s.count(".") == 1:
            a, b = s.split(".")
            return a, b
        return (s, None) if s.isdigit() else None
    # English source
    if s.count(".") > 1:
        return None
    if "." in s:
        a, b = s.split(".")
        if not re.fullmatch(r"\d{1,3}(?:[, ]\d{3})*|\d+", a):
            return None
        return re.sub(r"[, ]", "", a), b
    if re.fullmatch(r"\d{1,3}(?:[, ]\d{3})+", s):
        return re.sub(r"[, ]", "", s), None
    if "," in s:
        return None                            # 350,00 in an English text: ambiguous
    return (s, None) if s.isdigit() else None


def _group(digits: str, sep: str) -> str:
    if len(digits) < 4:
        return digits
    out = []
    while digits:
        out.append(digits[-3:]); digits = digits[:-3]
    return sep.join(reversed(out))


def _fmt(parsed, target: str) -> str:
    ip, dec = parsed
    if target == "en":
        return _group(ip, ",") + ("." + dec if dec is not None else "")
    return _group(ip, " ") + ("," + dec if dec is not None else "")


_UNIT = {"m2": "m²", "m3": "m³", "cm2": "cm²", "km2": "km²"}
_CUR_TO_EN = {"zł": "PLN", "zl": "PLN"}


def _date_valid(d, m, y):
    try:
        date(y, m, d); return True
    except ValueError:
        return False


def _convert_date(kind: str, v: str, src: str):
    """-> (converted, flag or None)."""
    if src == "pl":
        m = re.fullmatch(rf"(\d{{1,2}})\s+({'|'.join(_PL_ALL)})\s+(\d{{4}})(?:\s*r\.?)?", v, re.I)
        if m:
            d, mo, y = int(m[1]), _PL_IDX[m[2].casefold()], int(m[3])
            if _date_valid(d, mo + 1, y):
                return f"{d} {EN_MONTHS[mo]} {y}", None
            return v, "Impossible date preserved: " + v
        m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?:\s*r\.?)?", v)
        if m and _date_valid(int(m[1]), int(m[2]), int(m[3])):
            return f"{int(m[1])} {EN_MONTHS[int(m[2]) - 1]} {m[3]}", None   # Polish numeric dates are dd.mm.yyyy
        return v, "Numeric date not converted: " + v
    # English source
    m = re.fullmatch(rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_EN_M})\s*,?\s+(\d{{4}})", v, re.I)
    if m:
        d, mo, y = int(m[1]), _EN_IDX[m[2].casefold()], int(m[3])
    else:
        m = re.fullmatch(rf"({_EN_M})\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*,?\s+(\d{{4}})", v, re.I)
        if m:
            d, mo, y = int(m[2]), _EN_IDX[m[1].casefold()], int(m[3])
        else:
            m = re.fullmatch(r"(\d{1,2})([./-])(\d{1,2})\2(\d{4})", v)
            if not m:
                return v, "Numeric date not converted: " + v
            a, sep, b, y = int(m[1]), m[2], int(m[3]), int(m[4])
            if sep == ".":
                return f"{a:02d}.{b:02d}.{y}", None
            if a > 12 >= b:
                d, mo = a, b - 1
            elif b > 12 >= a:
                d, mo = b, a - 1
            else:
                return v, "Ambiguous numeric date preserved (day/month order unknown): " + v
            if not _date_valid(d, mo + 1, y):
                return v, "Impossible date preserved: " + v
            return f"{d:02d}.{mo + 1:02d}.{y}", None
    if not _date_valid(d, mo + 1, y):
        return v, "Impossible date preserved: " + v
    return f"{d} {PL_MONTHS[mo]} {y} r.", None


def protect(text: str, src: str, glossary=None):
    """-> (text with ⟦n⟧ tokens, values, flags). Same contract as languages.nl.protect."""
    values: list[str] = []
    flags: list[str] = []
    target = "en" if src == "pl" else "pl"
    rx = _RX_SRC[src]
    # an area written with a real superscript (m<sup>2</sup>) is the same unit as "m2" / "m²"
    text = re.sub(r"\b(m|cm|km)\s*<sup>\s*([23])\s*</sup>", lambda m: m.group(1) + ("²" if m.group(2) == "2" else "³"), text)

    def token(v: str) -> str:
        values.append(v)
        return f"⟦{len(values)}⟧"

    def sub(m):
        v = m.group()
        g = m.groupdict()
        if g.get("d1") or g.get("d2") or g.get("d3"):
            out, flag = _convert_date(None, v, src)
            if flag:
                flags.append(flag)
            return token(out)
        if g.get("ca"):                         # 350,00 zł
            p = _parse(g["ca"], src)
            if p is None:
                flags.append("Ambiguous amount preserved; verify against the amount in words: " + v)
                return token(v)
            cur = g["cb"]
            if target == "en":
                cur = _CUR_TO_EN.get(cur.casefold(), cur.upper() if cur.isalpha() else cur)
                return token(f"{cur} {_fmt(p, 'en')}" if cur.isalpha() else f"{cur}{_fmt(p, 'en')}")
            cur = {"PLN": "zł", "ZL": "zł"}.get(cur.upper(), cur)
            return token(f"{_fmt(p, 'pl')} {cur}")
        if g.get("cc"):                         # PLN 1,430.00
            p = _parse(g["cd"], src)
            if p is None:
                flags.append("Ambiguous amount preserved; verify against the amount in words: " + v)
                return token(v)
            cur = g["cc"]
            if target == "en":
                cur = _CUR_TO_EN.get(cur.casefold(), cur)
                return token(f"{cur} {_fmt(p, 'en')}" if cur.isalpha() else f"{cur}{_fmt(p, 'en')}")
            cur = "zł" if cur.upper() == "PLN" else cur
            return token(f"{_fmt(p, 'pl')} {cur}")
        if g.get("ua"):                         # 87,35 m2
            p = _parse(g["ua"], src)
            unit = _UNIT.get(g["ub"].lower(), g["ub"])
            if p is None:
                flags.append("Ambiguous area figure preserved: " + v)
                return token(v)
            return token(f"{_fmt(p, target)} {unit}")
        if re.fullmatch(r"\d+(?:st|nd|rd|th)", v, re.I):
            return v                            # ordinal: the model renders it ("8th" -> "VIII")
        if re.fullmatch(r"\d+[.,]\d+", v) and not re.fullmatch(r"\d{1,2}\.\d{1,2}", v):
            flags.append("Decimal without unit preserved as written: " + v)
        return token(v)

    return rx.sub(sub, text), values, flags


_ORD = re.compile(r"\b\d{1,2}(?:st|nd|rd|th)\b")


def validate(protected: str, target: str) -> list[str]:
    from ..engine.protect import check, TOKEN
    issues = check(protected, target)
    rest = _ORD.sub("", TOKEN.sub("", target))      # "8th Division" is a legitimate rendering of "VIII Wydział"
    if re.search(r"\d", rest) and not re.search(r"\d", TOKEN.sub("", protected)):
        issues.append("Unprotected digits introduced")
    return issues


# ---------------------------------------------------------------- OCR and clean-up
_OCR = [
    (re.compile(r"\bz[tl]otych\b"), "złotych"),
    (re.compile(r"(?<=\d)\s*zt\b"), " zł"),
    (re.compile(r"\bztotych\b"), "złotych"),
    (re.compile(r"\bztoty\b"), "złoty"),
]


_SECTION = re.compile(r"(?m)^(\s*)[$S5](?=\s*\d{1,3}\.\s)")


def fix_ocr(text: str) -> str:
    """Only the repairs the rules call 'always' (zt = zł) and the section sign read as $ at the start of a clause.
    Everything else is left to the model, with the page in context."""
    for rx, rep in _OCR:
        text = rx.sub(rep, text)
    return _SECTION.sub(r"\1§", text) if re.match(r"\s*[$]", text) else text


_AMERICAN = {
    "organisation": "organization", "organisations": "organizations", "centre": "center", "centres": "centers",
    "metre": "meter", "metres": "meters", "licence": "license", "licences": "licenses", "neighbour": "neighbor",
    "favour": "favor", "colour": "color", "cheque": "check", "whilst": "while", "labour": "labor",
    "defence": "defense", "behaviour": "behavior", "programme": "program", "fulfil": "fulfill",
    "fulfilment": "fulfillment", "instalment": "installment", "judgement": "judgment", "authorise": "authorize",
    "authorised": "authorized", "authorisation": "authorization", "recognise": "recognize",
    "utilise": "utilize", "minimise": "minimize", "realise": "realize", "analyse": "analyze",
    "catalogue": "catalog", "enrol": "enroll", "grey": "gray", "tyre": "tire", "kerb": "curb",
}
_AM_RX = re.compile(r"\b(" + "|".join(sorted(_AMERICAN, key=len, reverse=True)) + r")\b", re.I)


def _american(m):
    w = m.group(1); r = _AMERICAN[w.lower()]
    return r.upper() if w.isupper() else r.capitalize() if w[0].isupper() else r


def clean(text: str) -> str:
    """Polish -> English output: straight quotes, American spelling."""
    text = text.replace("„", '"').replace("”", '"').replace("“", '"').replace("«", '"').replace("»", '"')
    return _AM_RX.sub(_american, text)


def clean_polish(text: str) -> str:
    """English -> Polish output: „…" quotation marks."""
    text = re.sub(r'"([^"\n]*)"', "„\\1”", text)
    return re.sub(r"“([^”\n]*)”", "„\\1”", text)
