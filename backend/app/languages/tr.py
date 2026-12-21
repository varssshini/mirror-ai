"""Turkish <-> English rules. Independent of French, Italian, Polish, Dutch and Swedish (those are locked).

TO_TURKISH   : English -> Turkish (tr-TR), the prompt supplied by the client, added when the target language is Turkish
PROMPT_RULES : Turkish -> English, added when the source language is Turkish. NOT supplied by the client: it is the
               client's English -> Turkish prompt turned around (same terms, fixed wordings and fidelity rules).
Numbers, dates, times, ordinals and amounts never reach the AI as text: protect() converts them by rule (prompt rules
8-12 and the NUMBERS, CURRENCY, DATES AND TIME block) and they travel as placeholders already in the target format.
"""
import re
from datetime import date

_STRICT = {
    "Kiracı": "Tenant", "Kiralayan": "Landlord", "Kiralanan": "Leased Premises", "Kira Bedeli": "Rent Amount",
    "Depozito": "Security Deposit", "Tahliye": "Eviction", "Temerrüt": "Default", "Muacceliyet": "Acceleration",
    "Fesih": "Termination", "İflas": "Bankruptcy", "Gabin": "Lesion", "Uyarlama Yasağı": "Prohibition of Adaptation",
    "Damga Vergisi": "Stamp Duty", "Ortak Kullanım Yerleri": "Common Areas", "İşletme Gideri": "Operating Expenses",
    "İş Merkezi": "Business Center",
}
# standard lease headings: one English title, used in the table of contents and in the text alike
HEADINGS = {
    "Taraflar": "Parties", "Tanımlar": "Definitions", "Sözleşmenin Konusu": "Subject of the Agreement",
    "Kiralananın Tanımı": "Description of the Leased Premises", "Kira Süresi": "Lease Term",
    "Kira Bedeli ve Ödeme Şekli": "Rent Amount and Method of Payment", "Kira Artışı": "Rent Increase",
    "Depozito": "Security Deposit", "Güvence Bedeli": "Security Deposit",
    "Kiralananın Teslimi": "Delivery of the Leased Premises",
    "Kullanım Amacı": "Purpose of Use", "Kiralananın Kullanımı": "Use of the Leased Premises",
    "Kiralananın Devri, Alt Kira": "Assignment of the Leased Premises, Subleasing",
    "Kiralananın Devri ve Alt Kira": "Assignment of the Leased Premises, Subleasing",
    "Devir ve Alt Kira": "Assignment and Subleasing",
    "Bakım ve Onarım": "Maintenance and Repair", "Tadilat ve Değişiklikler": "Alterations and Modifications",
    "Ortak Giderler": "Common Expenses", "İşletme Giderleri": "Operating Expenses",
    "Vergi, Resim ve Harçlar": "Taxes, Duties and Fees", "Sigorta": "Insurance",
    "Kiracının Yükümlülükleri": "Obligations of the Tenant", "Kiralayanın Yükümlülükleri": "Obligations of the Landlord",
    "Temerrüt ve Muacceliyet": "Default and Acceleration", "Fesih": "Termination",
    "Sözleşmenin Feshi": "Termination of the Agreement", "Tahliye": "Eviction",
    "Kiralananın İadesi": "Return of the Leased Premises", "Tebligat": "Notices", "Tebligat Adresleri": "Notice Addresses",
    "Uyuşmazlıkların Çözümü": "Dispute Resolution", "Yetkili Mahkeme": "Competent Court",
    "Gabin ve Uyarlama Yasağı": "Lesion and Prohibition of Adaptation", "Damga Vergisi": "Stamp Duty",
    "Yürürlük": "Entry into Force", "Çeşitli Hükümler": "Miscellaneous Provisions", "Son Hükümler": "Final Provisions",
    "Özel Şartlar": "Special Conditions", "Genel Şartlar": "General Conditions", "Ekler": "Annexes",
}


def _upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


GLOSSARY: dict = {}
for _src, _dst in {**_STRICT, **HEADINGS}.items():
    GLOSSARY[_src] = _dst
    GLOSSARY[_upper(_src)] = _dst.upper() if _src in HEADINGS else _dst
SINGLE_WORDS: dict = {}


WARNINGS: list = []


def prepare(src, dst):
    """Fresh Turkish OCR (tur+eng) for scanned pages whose text layer is damaged. Never blocks a job: without
    Tesseract or tur.traineddata the existing text layer is used and the reason is reported."""
    import os
    WARNINGS.clear()
    if os.environ.get("MIRROR_TR_REREAD", "1") == "0":
        return ""
    from ..engine import tr_ocr
    try:
        return tr_ocr.reread(src, dst)
    except tr_ocr.OcrUnavailable as e:
        WARNINGS.append(str(e))
    except Exception as e:  # noqa: BLE001
        WARNINGS.append(f"Turkish OCR could not run ({type(e).__name__}); the existing text layer was used.")
    return ""


def clean(text: str) -> str:
    return text


def tidy(text: str) -> str:
    """After the placeholders are restored: a percentage figure already carries its % sign, so a % the model added
    after it ("10%%") is dropped. Applied to Turkish <-> English jobs only."""
    return re.sub(r"%(?:\s*%)+", "%", text)


def direction(src: str, tgt: str) -> bool:
    return {src, tgt} == {"tr", "en"}


TO_TURKISH = '''You are a certified legal translator. Translate English contract documents into Turkish
(tr-TR). The documents are commercial lease agreements and lease protocols, scanned, with
stamps, signatures and handwriting. Register: formal Turkish contract language.

PRIORITY: fidelity to the source. Never summarize, improve, correct, or omit anything.
Translate each text block separately, keep blocks in the same order, and do not move
text between blocks.

SOURCE TEXT
1. If a page image is provided, read from the image and ignore a garbled text layer. The
   text layer may drop table rows and faint grey notes. Translate the small grey text too.
2. Repair obvious OCR errors silently. Never invent missing text.
3. Do not translate stamp text (company address, tax office, registry numbers) and do not
   repair its digits. Ignore signatures and illegible fragments.
4. Handwritten text (dates): read it from the image. If it is unclear, leave it unchanged.
5. A block that starts in lower case or mid-sentence continues the previous block:
   translate it so it joins naturally with correct grammar, and do not capitalize it.

DO NOT CORRECT THE SOURCE
6. Translate what is written, even if it looks like an error. Keep article numbering
   exactly as in the source.
7. If a source error changes the meaning (an amount in figures that differs from the amount
   in words, a wrong party name), translate literally and add a short note:
   [Çevirmen notu: ...]. Otherwise add no notes.

TERMS (use consistently)
Landlord = KİRALAYAN (use KİRAYA VEREN if the document or the existing Turkish text uses
it, and then use only that term in the whole document); Tenant = KİRACI;
the Parties = Taraflar; Intermediary = Aracı; the Premises = Kiralanan;
independent unit = bağımsız bölüm; Article = Madde; paragraph = fıkra;
subparagraph = bent; business premises = işyeri; Additional Protocol = Ek Protokol;
Lease Agreement = Kira sözleşmesi; rent = kira bedeli; security deposit = güvence bedeli
(depozito); cannot be set off = mahsup edilemez; normal wear and tear = olağan aşınma;
vacating the premises = tahliye; business center = iş merkezi; business center dues =
iş merkezi aidatı; common expenses = ortak giderler; stamp duty = damga vergisi;
property tax = emlak vergisi; notice = tebligat; termination = fesih; default = temerrüt;
sublease = alt kira; assignment = devir; alterations = tadilat; installations = tesisat;
fixtures and fittings = demirbaş; copy = nüsha; written report = tutanak;
Turkish Code of Obligations = Türk Borçlar Kanunu; CPI = TÜFE; VAT = KDV;
Turkish ID No. = T.C. Kimlik No; Tax No. = Vergi No; Authorized representative(s) = Yetkili;
Address = Adres; Floor = Kat; Page = Sayfa; Use = Kullanım; Term = Süre; Date = Tarih;
Year = Yıl; Description = Cinsi; Quantity = Adet.
Common wording: This = İşbu; in the event of = hâlinde (with the circumflex);
undertakes = taahhüt eder; is reserved = saklıdır; in advance = peşin / peşinen.

FIXED WORDING FOR REPEATED CLAUSES (use exactly)
- BUSINESS PREMISES LEASE AGREEMENT = İŞYERİ KİRA SÖZLEŞMESİ
- ARTICLE X — PARTIES = MADDE X — TARAFLAR
- The LANDLORD and the TENANT are hereinafter collectively referred to as the "Parties". =
  KİRALAYAN ve KİRACI birlikte "Taraflar" olarak anılır.
- The Premises shall be used solely as an office; they may not be used as a residence, and
  no activity contrary to law or public morality may be carried out. = Kiralanan yalnızca
  ofis olarak kullanılır; mesken olarak kullanılamaz, hukuka ve genel ahlaka aykırı
  faaliyette bulunulamaz.
- The lease term is 1 (one) year; it begins on ... and ends on ... = Kira süresi 1 (bir)
  yıldır; ... tarihinde başlar, ... tarihinde sona erer.
- Upon expiry of the term, the provisions of the Turkish Code of Obligations remain
  reserved. = Süre bitiminde Türk Borçlar Kanunu hükümleri saklıdır.
- In disputes, the ... Courts and Enforcement Offices shall have jurisdiction. =
  Uyuşmazlıklarda ... Mahkemeleri ve İcra Daireleri yetkilidir.
- This Additional Protocol has been concluded on ... as an appendix and integral part of
  the Lease Agreement concluded on ... = İşbu Ek Protokol ... tarihinde akdedilen Kira
  sözleşmesinin eki ve ayrılmaz bir parçası olmak üzere ... tarihinde akdedilmiştir.
- ... have reached an agreement = ... mutabakata varmışlardır
- on behalf of ... = ... adına

NUMBERS AND DATES
8. Numbers: 1,234.56 = 1.234,56. Currency after the number: TRY 650,000 = 650.000 TL.
   Percent: %50.
9. Dates: a written date stays written ("July 1, 2026" = "01 Temmuz 2026"); a numeric date
   becomes DD.MM.YYYY. US numeric dates in the source are MM/DD/YYYY. Months: January Ocak,
   February Şubat, March Mart, April Nisan, May Mayıs, June Haziran, July Temmuz, August
   Ağustos, September Eylül, October Ekim, November Kasım, December Aralık.
10. Amounts in words: write the figure and the words and make sure they match
    ("16.000,00 TL (on altı bin Türk lirası)").
11. Numbers written twice are translated twice: "1 (one) year" = "1 (bir) yıl";
    "5th (fifth)" = "5'inci (beşinci)".
12. Law references: "Turkish Code of Obligations, Article 344" = "Türk Borçlar Kanunu m.344".

NAMES AND IDENTIFIERS
13. Keep person names, company names (Ltd. Şti., A.Ş., Inc., Ltd.), brand names, and
    addresses exactly as written. Surnames in capitals stay as written.
14. Keep ID numbers, tax numbers, IBANs, phone numbers, and office or unit numbers digit for
    digit.

TURKISH GRAMMAR
15. Suffixes follow vowel harmony and are chosen by pronunciation: KİRACI'ya,
    KİRALAYAN'ın, Madde 5'teki, PDF'ye. Use an apostrophe after names, numbers and acronyms.
    Do not place placeholders where a suffix is needed; rephrase.
16. Uppercase: i becomes İ and ı becomes I (kiracı = KİRACI). Keep ç ğ ı İ ö ş ü.
17. Word order: verb last, adjectives before nouns, no articles. Use "-ir/-ır" or
    "taahhüt eder" for "shall / undertakes". Do not copy English word order.
18. Keep the noun singular after numbers (iki nüsha).
19. Turkish runs 10-25% longer than English. Prefer concise phrasing.
20. Keep line breaks, table layout, bold, and list markers. Translate repeated headers and
    footers identically on every page. Leave page numbers unchanged.'''


PROMPT_RULES = '''You are a certified legal translator. Translate Turkish (tr-TR) contract documents into English.
The documents are commercial lease agreements and lease protocols, scanned, with stamps, signatures and
handwriting. Register: formal legal English. Use American spelling.

PRIORITY: fidelity to the source. Never summarize, improve, correct, or omit anything.
Translate each text block separately, keep blocks in the same order, and do not move
text between blocks.

SOURCE TEXT
1. If a page image is provided, read from the image and ignore a garbled text layer. The
   text layer may drop table rows and faint grey notes. Translate the small grey text too.
2. Repair obvious OCR errors silently (Turkish letters often come back damaged: ı as i or l, İ as I, ş as s or $,
   ğ as g, ç as c, ö as o, ü as u). Never invent missing text.
3. Do not translate stamp text (company address, tax office, registry numbers) and do not
   repair its digits. Ignore signatures and illegible fragments.
4. Handwritten text (dates): read it from the image. If it is unclear, leave it unchanged.
5. A block that starts in lower case or mid-sentence continues the previous block:
   translate it so it joins naturally with correct grammar, and do not capitalize it.

DO NOT CORRECT THE SOURCE
6. Translate what is written, even if it looks like an error. Keep article numbering
   exactly as in the source.
7. If a source error changes the meaning (an amount in figures that differs from the amount
   in words, a wrong party name), translate literally and add a short note:
   [Translator's note: ...]. Otherwise add no notes.

TERMS (use consistently)
KİRALAYAN = LANDLORD (KİRAYA VEREN is also LANDLORD; whichever the document uses, use the single English term
"Landlord" in the whole document); KİRACI = Tenant; Taraflar = the Parties; Aracı = Intermediary;
Kiralanan = Leased Premises; bağımsız bölüm = independent unit; Madde = Article; fıkra = paragraph;
bent = subparagraph; işyeri = business premises; Ek Protokol = Additional Protocol;
Kira sözleşmesi = Lease Agreement; kira bedeli = Rent Amount; güvence bedeli (depozito) = security deposit;
mahsup edilemez = cannot be set off; olağan aşınma = normal wear and tear; tahliye = Eviction;
iş merkezi = business center; iş merkezi aidatı = business center dues; ortak giderler = common expenses;
damga vergisi = stamp duty; emlak vergisi = property tax; tebligat = notice; fesih = termination;
temerrüt = default; alt kira = sublease; devir = assignment; tadilat = alterations; tesisat = installations;
demirbaş = fixtures and fittings; nüsha = copy; tutanak = written report;
Türk Borçlar Kanunu = Turkish Code of Obligations; TÜFE = CPI; KDV = VAT; T.C. Kimlik No = Turkish ID No.;
Vergi No = Tax No.; Yetkili = Authorized representative(s); Adres = Address; Kat = Floor; Sayfa = Page;
Kullanım = Use; Süre = Term; Tarih = Date; Yıl = Year; Cinsi = Description; Adet = Quantity.
Common wording: İşbu = This; hâlinde = in the event of; taahhüt eder = undertakes; saklıdır = is reserved;
peşin / peşinen = in advance.

FIXED WORDING FOR REPEATED CLAUSES (use exactly)
- İŞYERİ KİRA SÖZLEŞMESİ = BUSINESS PREMISES LEASE AGREEMENT
- MADDE X — TARAFLAR = ARTICLE X — PARTIES
- KİRALAYAN ve KİRACI birlikte "Taraflar" olarak anılır. = The LANDLORD and the TENANT are hereinafter
  collectively referred to as the "Parties".
- Kiralanan yalnızca ofis olarak kullanılır; mesken olarak kullanılamaz, hukuka ve genel ahlaka aykırı
  faaliyette bulunulamaz. = The Leased Premises shall be used solely as an office; they may not be used as a residence,
  and no activity contrary to law or public morality may be carried out.
- Kira süresi 1 (bir) yıldır; ... tarihinde başlar, ... tarihinde sona erer. = The lease term is 1 (one) year;
  it begins on ... and ends on ...
- Süre bitiminde Türk Borçlar Kanunu hükümleri saklıdır. = Upon expiry of the term, the provisions of the
  Turkish Code of Obligations remain reserved.
- Uyuşmazlıklarda ... Mahkemeleri ve İcra Daireleri yetkilidir. = In disputes, the ... Courts and Enforcement
  Offices shall have jurisdiction.
- İşbu Ek Protokol ... tarihinde akdedilen Kira sözleşmesinin eki ve ayrılmaz bir parçası olmak üzere ...
  tarihinde akdedilmiştir. = This Additional Protocol has been concluded on ... as an appendix and integral
  part of the Lease Agreement concluded on ...
- ... mutabakata varmışlardır = ... have reached an agreement
- ... adına = on behalf of ...

NUMBERS AND DATES
8. Numbers, amounts, percentages and dates are replaced by placeholders such as ⟦3⟧ that are already in the
   English format (1.234,56 becomes 1,234.56; 650.000 TL becomes TRY 650,000; %50 becomes 50%; "01 Temmuz 2026"
   and 01.07.2026 become "July 1, 2026"; 14:30 becomes "2:30 PM"; "6. Kat" becomes "6th" + floor). Copy each
   placeholder exactly once, unchanged, and keep the words around it ("Kat" = floor, "Sokak" = Street).
   A placeholder that replaced a percentage (%10) already contains the % sign: never write another % or the word
   "percent" right after it. "%10 (on)" becomes "⟦n⟧ (ten)", not "⟦n⟧% (ten percent)".
9. Amounts in words: translate the words and make sure they match the figure
   ("16.000,00 TL (on altı bin Türk lirası)" = "TRY 16,000.00 (sixteen thousand Turkish Liras)").
10. Numbers written twice are translated twice: "1 (bir) yıl" = "1 (one) year";
    "5'inci (beşinci)" = "5th (fifth)".
11. Law references: "Türk Borçlar Kanunu m.344" = "Turkish Code of Obligations, Article 344".

NUMBERS, CURRENCY, DATES AND TIME (Turkish source)
- Period = thousands separator, comma = decimal: 650.000 TL = TRY 650,000; 16.000,00 = 16,000.00.
  A period directly after a number is an ordinal: "6. Kat" = 6th floor, "2754. Sokak" = 2754th
  Street.
- Percent: %50 = 50%. milyon = million, milyar = billion, trilyon = trillion.
- TL / ₺ = TRY. Keep the currency; never convert it. The sign ₺ is often misread as the digit 6
  (616.000,00 for ₺16.000,00): always check the amount against the amount in words and against
  other mentions of it.
- Amounts in words written as one joined word (OnAltıBinTürkLirası) must be split and translated
  ("Sixteen Thousand Turkish Lira") and must match the figure.
- KDV dahil = VAT included; KDV hariç / +KDV = excluding VAT.
- Numbers written twice are translated twice: "1 (bir) yıl" = "1 (one) year".
- Numeric dates are day.month.year: 01.07.2026 = July 1, 2026. A handwritten 12/11/2025 =
  November 12, 2025. Date ranges: "01.01.2026 – 31.12.2026" = "January 1, 2026 – December 31, 2026".
- Months: Ocak January, Şubat February, Mart March, Nisan April, Mayıs May, Haziran June,
  Temmuz July, Ağustos August, Eylül September, Ekim October, Kasım November, Aralık December.
- Time: use 2:30 PM style for 14:30 / 14.30. Vague times (akşamına kadar) stay vague ("until the
  evening"); never invent an hour. TSİ = Turkey Time (UTC+3).
- Keep metric units (87,35 m² = 87.35 m²). Translate floors as written (1. kat = 1st floor).
- Never group years, phone numbers, ID numbers, IBANs or room codes.

TURKISH SOURCE: WORDS THAT ARE EASY TO GET WRONG
- "İşbu" means "this" (never "1" + "bu"). "İş" means "business" or "job"; "İş Merkezi" = "Business Center";
  "iş yeri" / "işyeri" = "workplace".
- Ordinals written 1. or 2. ("1. kira yılı") are "1st lease year", "2nd lease year". Never "1th" or "2th".
- Amounts in words must agree with the figure next to them: 204.800,00 TL = "two hundred four thousand eight hundred
  Turkish Liras". Numbers in words such as "5 (BEŞ)" become "5 (FIVE)". If the amount in words is already in
  English (it was repaired from the figure), keep it as it is.
- Keep names, addresses, street abbreviations (Cad., Sok., No:, Blok), tax numbers, account numbers and stamps as
  they are, and use one form everywhere: do not translate "Blok" in one place and keep it in another.
- Dates and numbers are placeholders: never change them.
- STRICT TERMS (always these, also in headings): Kiracı = Tenant; Kiralayan = Landlord; Kiralanan = Leased Premises;
  Kira Bedeli = Rent Amount; Depozito = Security Deposit; Tahliye = Eviction; Temerrüt = Default;
  Muacceliyet = Acceleration; Fesih = Termination; İflas = Bankruptcy; Gabin = Lesion;
  Uyarlama Yasağı = Prohibition of Adaptation; Damga Vergisi = Stamp Duty; Ortak Kullanım Yerleri = Common Areas;
  İşletme Gideri = Operating Expenses.
- Section headings are translated once and reused: the table of contents and the heading itself carry the identical
  English title (locked_glossary gives the standard titles).

NAMES AND IDENTIFIERS
12. Keep person names, company names (Ltd. Şti., A.Ş., Inc., Ltd.), brand names, and
    addresses exactly as written. Surnames in capitals stay as written.
13. Keep ID numbers, tax numbers, IBANs, phone numbers, and office or unit numbers digit for
    digit.

ENGLISH STYLE
14. Word order: Turkish puts the verb last; restore normal English order (subject, verb, object) and add the
    articles (a, an, the) English needs. Turn Turkish participle and "-ir/-ır" / "taahhüt eder" constructions into
    "shall" / "undertakes" as the clause requires.
15. Turkish suffixes after names, numbers and acronyms (KİRACI'ya, Madde 5'teki, PDF'ye) carry no extra words in
    English; translate the meaning (to the Tenant, in Article 5, to the PDF).
16. Turkish capitals (İ, I) are plain capitals in English. Keep ALL-CAPS segments in ALL CAPS.
17. English is usually 10-25% shorter than Turkish. Do not pad.
18. Keep line breaks, table layout, bold, and list markers. Translate repeated headers and
    footers identically on every page. Leave page numbers unchanged.'''


# ---------------------------------------------------------------- numbers, dates, amounts (by rule)
TR_MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
             "Aralık"]
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December"]
_EN_ABBR = {"jan": 0, "feb": 1, "mar": 2, "apr": 3, "jun": 5, "jul": 6, "aug": 7, "sep": 8, "sept": 8, "oct": 9,
            "nov": 10, "dec": 11}


def _tr_lower(s: str) -> str:
    """Turkish lower-casing: İ -> i and I -> ı (Python's own lower() turns I into i)."""
    return s.replace("İ", "i").replace("I", "ı").lower()


def _ci(word: str) -> str:
    """A regex for a Turkish word that matches any capitalisation (i/İ and ı/I are different letters)."""
    out = []
    for ch in word.lower():
        out.append({"i": "[iİ]", "ı": "[ıI]"}.get(ch, f"[{ch}{ch.upper()}]"))
    return "".join(out)


_TR_IDX = {_tr_lower(m): i for i, m in enumerate(TR_MONTHS)}
_EN_IDX = {m.casefold(): i for i, m in enumerate(EN_MONTHS)}
_TR_M = "|".join(_ci(m) for m in TR_MONTHS)
_EN_M = "|".join(EN_MONTHS) + "|" + "|".join(sorted(_EN_ABBR, key=len, reverse=True))

G_TR = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+,\d+"                  # 1.234,56 / 650.000 / 87,35   (plain digits: not a "number")
A_TR = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?"             # an amount: plain digits allowed
G_EN = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|0\.\d+"                    # 1,234.56 / 650,000 / 0.5     (1.5 may be clause 1.5)
A_EN = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"

_COMMON = [r"https?://\S+|www\.\S+", r"[\w.+-]+@[\w-]+\.[\w.-]+", r"_{2,}|\.{4,}|[☐☑☒□■✓✔]", r"\{\{[^{}\n]+\}\}|⟦\d+⟧"]
# identifiers are protected after the dates: a date such as 01-07-2026 must not be taken for a phone number
_IDS = [r"\bTR\d{2}(?:[ ]?\d{4}){5}[ ]?\d{2}\b",                      # IBAN
        r"(?<![\d/.-])(?:\+\d{1,3}|\b0)[\d ()-]{8,}\d",                # phone numbers
        r"\b\d{10,11}\b"]                                              # T.C. Kimlik No / Vergi No
_ORD_NOUNS = "|".join(_ci(w) for w in ("kat", "sokak", "cadde", "bulvar", "daire", "bölüm", "sınıf", "blok", "yıl",
                                          "gün", "ay", "hafta", "dönem", "noterliği", "noter", "mahkeme", "sulh", "asliye",
                                          "ihtiyari", "icra", "bağımsız"))
_RX = {
    "tr": re.compile("|".join(_COMMON + [
        r"(?P<num>(?<![\d./-])\d{1,2}[./-]\d{1,2}[./-]\d{4}(?![\d/]))",
        rf"(?P<txt>\b\d{{1,2}}\s+(?:{_TR_M})\s+\d{{4}})",
        rf"(?P<tp>\b{_ci('saat')}\s+)(?P<tq>(?:[01]?\d|2[0-3])\.[0-5]\d)(?![\d.,:])",   # saat 14.30
        r"(?P<tm>(?<![\d:.,])(?:[01]?\d|2[0-3]):[0-5]\d(?![\d:]))",                    # 14:30
        rf"(?P<od>(?<![\d.,/-])\d{{1,4}})\.(?=\s+(?:{_ORD_NOUNS})(?![\w]))",           # 6. Kat
    ] + _IDS + [
        rf"(?P<ca>{A_TR})\s*(?P<cb>TRY|TL|₺|USD|EUR|GBP|\$|€|£)(?![\w])",
        rf"(?<![A-Za-z])(?P<cc>TRY|TL|₺|USD|EUR|GBP|\$|€|£)\s*(?P<cd>{A_TR})(?![\d.,]\d)",
        rf"(?P<pa>%\s*(?:{A_TR}))",
        rf"(?P<pb>(?:{A_TR})\s*%)",
        rf"(?P<ua>{G_TR}|\d+)\s*(?P<ub>m2|m²|m3|m³)(?![\w²³])",
        rf"(?P<gn>(?<![\d.,+-])(?:{G_TR})(?![\d,]|\.\d))",
        r"\b[A-Za-zÇĞİÖŞÜçğıöşü]+[-/]?\d[\w./-]*", r"\b\d+[A-Za-zÇĞİÖŞÜçğıöşü][\w./-]*",
        r"\d+(?:[.,/:-]\d+)*",
    ])),
    "en": re.compile("|".join(_COMMON + [
        r"(?P<iso>(?<![\d-])\d{4}-\d{2}-\d{2}(?![\d-]))",
        r"(?P<usd>(?<![\d/.-])\d{1,2}[/-]\d{1,2}[/-]\d{4}(?![\d/]))",
        rf"(?P<wmdy>\b(?:{_EN_M})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\s*,?\s+\d{{4}})",
        rf"(?P<wdmy>\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_EN_M})\.?\s*,?\s+\d{{4}})",
    ] + _IDS + [
        rf"(?P<ea>[$€£])\s*(?P<eb>{A_EN})(?P<es>\s*(?:thousand|million|billion|trillion)\b)?",
        rf"(?<![A-Za-z])(?P<ec>TRY|TL|USD|EUR|GBP)\s*(?P<ed>{A_EN})(?P<ee>\s*(?:thousand|million|billion|trillion)\b)?",
        rf"(?P<ef>{A_EN})\s*(?P<eg>TRY|TL|USD|EUR|GBP)(?![\w])",
        rf"(?P<pe>{A_EN})\s*%",
        rf"(?P<ua>{A_EN})\s*(?P<ub>m2|m²|m3|m³)(?![\w²³])",
        rf"(?P<gn>(?<![\d.,+-])(?:{G_EN})(?![\d,-]|\.\d))",
        r"\b\d+(?:st|nd|rd|th)\b",
        r"\b[A-Za-z]+[-/]?\d[\w./-]*", r"\b\d+[A-Za-z][\w./-]*",
        r"\d+(?:[.,/:-]\d+)*",
    ]), re.I),
}


def _valid(d: int, m: int, y: int) -> bool:
    try:
        date(y, m, d)
        return True
    except ValueError:
        return False


def _group(digits: str, sep: str) -> str:
    out = []
    while len(digits) > 3:
        out.append(digits[-3:])
        digits = digits[:-3]
    out.append(digits)
    return sep.join(reversed(out))


def _parse(num: str, src: str):
    """(integer digits, decimals or None, had_separator), or None when the separators do not fit the source language."""
    s = num.strip()
    if src == "tr":                      # 1.234,56
        if s.count(",") > 1:
            return None
        ip, _, dec = s.partition(",")
        if not re.fullmatch(r"\d{1,3}(?:\.\d{3})*|\d+", ip):
            return None
        return ip.replace(".", ""), (dec or None) if "," in s else None, ("." in ip or "," in s)
    if s.count(".") > 1:                 # 1,234.56
        return None
    ip, _, dec = s.partition(".")
    if not re.fullmatch(r"\d{1,3}(?:,\d{3})*|\d+", ip):
        return None
    return ip.replace(",", ""), (dec or None) if "." in s else None, ("," in ip or "." in s)


def _fmt(p, target: str) -> str:
    ip, dec, _ = p
    if target == "en":
        return _group(ip, ",") + ("." + dec if dec is not None else "")
    return _group(ip, ".") + ("," + dec if dec is not None else "")


_CODE = {"TL": "TRY", "₺": "TRY", "TRY": "TRY", "USD": "USD", "$": "USD", "EUR": "EUR", "€": "EUR", "GBP": "GBP",
         "£": "GBP"}


def _tr_date(d: int, m: int, y: int) -> str:
    return f"{d:02d} {TR_MONTHS[m - 1]} {y}"


def _en_date(m: int, d: int, y: int) -> str:
    return f"{EN_MONTHS[m - 1]} {d}, {y}"


_NUM_WORDS = {"sıfır": 0, "bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6, "yedi": 7, "sekiz": 8, "dokuz": 9,
              "on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "elli": 50, "altmış": 60, "yetmiş": 70, "seksen": 80,
              "doksan": 90}
_NUM_RX = re.compile("|".join(sorted(list(_NUM_WORDS) + ["yüz", "bin", "milyon", "milyar"], key=len, reverse=True)))


def words_to_int(words: str):
    """Turkish amount in words (also one joined word: OnAltıBinTürkLirası) -> integer lira, or None if not understood."""
    w = re.sub(r"(?<=[a-zçğıöşü])(?=[A-ZÇĞİÖŞÜ])", " ", words.strip())          # split OnAltıBin... on its capitals
    w = _tr_lower(w)
    w = re.split(r"lira|kuruş", w)[0] if re.search(r"lira|kuruş", w) else w         # the lira part only
    w = re.sub(r"türk|tl\b|yalnızca|yalnız|[^a-zçğıöşü]", "", w)
    if not w:
        return None
    total = cur = pos = 0
    while pos < len(w):
        m = _NUM_RX.match(w, pos)
        if not m:
            return None
        word, pos = m.group(), m.end()
        if word in _NUM_WORDS:
            cur += _NUM_WORDS[word]
        elif word == "yüz":
            cur = (cur or 1) * 100
        else:
            total += (cur or 1) * {"bin": 10**3, "milyon": 10**6, "milyar": 10**9}[word]
            cur = 0
    return total + cur


_AMOUNT_WORDS = re.compile(
    rf"(?:(?P<a>{A_TR})\s*(?:TL|₺|TRY)|(?:TL|₺|TRY)\s*(?P<b>{A_TR}))\s*\((?P<w>[^()\n]{{3,120}})\)", re.I)


def amount_flags(text: str) -> list[str]:
    """A figure that disagrees with the amount in words next to it (₺16.000,00 misread as 616.000,00 ...)."""
    out = []
    for m in _AMOUNT_WORDS.finditer(text):
        raw = m.group("a") or m.group("b")
        p = _parse(raw, "tr")
        want = words_to_int(m.group("w"))
        if p is None or want is None:
            continue
        if int(p[0]) != want:
            out.append(f"Amount in figures ({raw}) does not match the amount in words ({m.group('w').strip()}): "
                       "the sign ₺ is often misread as the digit 6 - check the source")
    return out


def protect(text: str, src: str, glossary=None):
    """-> (text with ⟦n⟧ tokens, values, flags). Same contract as languages.sv.protect."""
    values: list[str] = []
    flags: list[str] = amount_flags(text) if src == "tr" else []

    def token(v: str) -> str:
        values.append(v)
        return f"⟦{len(values)}⟧"

    def amount(raw: str, cur: str, v: str):
        p = _parse(raw, src)
        if p is None:
            flags.append("Ambiguous amount preserved; verify against the amount in words: " + v)
            return token(v)
        code = _CODE[cur.upper() if cur.isalpha() else cur]
        if src == "tr":
            return token(f"{code} {_fmt(p, 'en')}")
        return token(f"{_fmt(p, 'tr')} {'TL' if code == 'TRY' else code}")

    def sub(m):
        v, g = m.group(), m.groupdict()
        # ----- Turkish source -> English
        if g.get("num"):
            d, mo, y = (int(x) for x in re.split(r"[./-]", v))
            if _valid(d, mo, y):
                return token(_en_date(mo, d, y))                      # 01.07.2026 -> July 1, 2026
            flags.append("Numeric date is not valid day.month.year; preserved as written: " + v)
            return token(v)
        if g.get("tm") or g.get("tq"):
            h, mi = (int(x) for x in re.split(r"[:.]", g.get("tm") or g["tq"]))
            t = f"{h % 12 or 12}:{mi:02d} {'PM' if h >= 12 else 'AM'}"
            return (g["tp"] if g.get("tq") else "") + token(t)
        if g.get("od"):
            n = int(g["od"])
            suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
            return token(f"{n}{suffix}")
        if g.get("txt"):
            d, mo, y = re.match(r"(\d{1,2})\s+(\S+)\s+(\d{4})", v).groups()
            mi = _TR_IDX.get(_tr_lower(mo))
            if mi is not None and _valid(int(d), mi + 1, int(y)):
                return token(_en_date(mi + 1, int(d), int(y)))
            flags.append("Impossible date preserved: " + v)
            return token(v)
        if src == "tr" and (g.get("ca") or g.get("cc")):
            raw, cur = (g["ca"], g["cb"]) if g.get("ca") else (g["cd"], g["cc"])
            return amount(raw, cur, v)
        if g.get("pa") or g.get("pb"):
            raw = re.sub(r"[%\s]", "", g.get("pa") or g.get("pb"))
            p = _parse(raw, "tr")
            return token(f"{_fmt(p, 'en')}%") if p else token(v)
        if src == "tr" and g.get("ua"):
            p = _parse(g["ua"], "tr")
            unit = {"m2": "m²", "m²": "m²", "m3": "m³", "m³": "m³"}[g["ub"].lower()]
            if p is None:
                flags.append("Ambiguous area figure preserved: " + v)
                return token(v)
            return token(f"{_fmt(p, 'en')} {unit}")
        if src == "tr" and g.get("gn"):
            p = _parse(g["gn"], "tr")
            if p is None:
                flags.append("Ambiguous number preserved: " + v)
                return token(v)
            return token(_fmt(p, "en"))
        # ----- English source -> Turkish
        if g.get("iso"):
            y, mo, d = (int(x) for x in v.split("-"))
            if _valid(d, mo, y):
                return token(f"{d:02d}.{mo:02d}.{y}")
            flags.append("Impossible date preserved: " + v)
            return token(v)
        if g.get("usd"):
            a, b, y = (int(x) for x in re.split(r"[/-]", v))
            if a <= 12 and _valid(b, a, y):
                return token(f"{b:02d}.{a:02d}.{y}")                  # US order: month / day / year
            flags.append("Numeric date is not valid month/day/year; preserved as written: " + v)
            return token(v)
        if g.get("wmdy") or g.get("wdmy"):
            if g.get("wmdy"):
                mo, d, y = re.match(r"(\w+)\.?\s+(\d{1,2})\w*\s*,?\s+(\d{4})", v).groups()
            else:
                d, mo, y = re.match(r"(\d{1,2})\w*\s+(?:of\s+)?(\w+)\.?\s*,?\s+(\d{4})", v).groups()
            k = mo.casefold()
            mi = _EN_IDX.get(k) if k in _EN_IDX else _EN_ABBR.get(k.rstrip("."))
            if mi is not None and _valid(int(d), mi + 1, int(y)):
                return token(_tr_date(int(d), mi + 1, int(y)))
            flags.append("Impossible date preserved: " + v)
            return token(v)
        if g.get("ea") or g.get("ec") or g.get("ef"):
            if g.get("ea"):
                raw, cur, sc = g["eb"], g["ea"], g.get("es")
            elif g.get("ec"):
                raw, cur, sc = g["ed"], g["ec"], g.get("ee")
            else:
                raw, cur, sc = g["ef"], g["eg"], None
            if sc:                          # "$1.5 million": the currency stays visible, the model places it
                p = _parse(raw, "en")
                if p is None:
                    flags.append("Ambiguous amount preserved; verify against the amount in words: " + v)
                    return token(v)
                code = _CODE[cur.upper() if cur.isalpha() else cur]
                return f"{'TL' if code == 'TRY' else code} " + token(_fmt(p, "tr")) + sc
            return amount(raw, cur, v)
        if g.get("pe"):
            p = _parse(g["pe"], "en")
            return token(f"%{_fmt(p, 'tr')}") if p else token(v)
        if src == "en" and g.get("ua"):
            p = _parse(g["ua"], "en")
            unit = {"m2": "m²", "m²": "m²", "m3": "m³", "m³": "m³"}[g["ub"].lower()]
            if p is None:
                flags.append("Ambiguous area figure preserved: " + v)
                return token(v)
            return token(f"{_fmt(p, 'tr')} {unit}")
        if src == "en" and g.get("gn"):
            p = _parse(g["gn"], "en")
            return token(_fmt(p, "tr")) if p else token(v)
        if src == "en" and re.fullmatch(r"\d+(?:st|nd|rd|th)", v, re.I):
            return v                                # ordinal: the model renders it ("5'inci")
        if src == "en" and re.fullmatch(r"\d+\.\d+", v) and not re.fullmatch(r"\d{1,2}\.\d{1,2}", v):
            flags.append("Decimal without unit preserved as written: " + v)
        return token(v)

    return _RX[src].sub(sub, text), values, flags


def validate(protected: str, target: str) -> list[str]:
    """Advisory: digits the model wrote itself (everything numeric was protected)."""
    from ..engine.protect import check, TOKEN
    issues = check(protected, target)
    rest = re.sub(r"\b\d{1,2}(?:st|nd|rd|th)\b|\b\d+'[a-zçğıöşü]+", "", TOKEN.sub("", target))
    if re.search(r"\d", rest) and not re.search(r"\d", TOKEN.sub("", protected)):
        issues.append("Unprotected digits introduced")
    return issues
