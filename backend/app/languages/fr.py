"""French <-> English rules (the translation prompt supplied by the client). Independent of Dutch, Italian, Polish and Swedish.

PROMPT_RULES : French -> English, added to the prompt when the source language is French
TO_FRENCH    : English -> French (fr-FR), added to the prompt when the target language is French
"""
# Defined terms of French leases and lease amendments: one English form each, everywhere (French -> English).
# The party names (bailleur, locataire, preneur) are not here: term_pairs.py adds one pair per job.
# The general French -> English lease list stays in DEFAULT_GLOSSARY (translate.py), as before.
_DEFINED = {
    "Bail Initial": "Initial Lease",
    "Espace Original": "Original Premises",
    "Espace Additionnel": "Additional Premises",
    "Espace d'Entreposage": "Storage Space",
    "Bail d'entreposage": "Storage Lease",
    "Convention de Cession": "Assignment Agreement",
    "Convention de modification de bail": "Lease Amending Agreement",
    "Superficie Locative": "Rentable Area",
    "Superficie Utilisable": "Usable Area",
    "Lieux Loués": "Leased Premises",
    "Date d'entrée en vigueur": "Effective Date",
    "Date de début": "Commencement Date",
    "Période d'aménagement": "Fixturing Period",
    "Durée du bail": "Term of the Lease",
    "Loyer de base": "Basic Rent",
    "Loyer additionnel": "Additional Rent",
    "Édifice": "Building",
    "pieds carrés": "square feet",
}
GLOSSARY: dict = {}
for _k, _v in _DEFINED.items():
    GLOSSARY[_k] = _v
    if "'" in _k:
        GLOSSARY[_k.replace("'", "’")] = _v                 # both apostrophes occur in scans
SINGLE_WORDS: dict = {}


def prepare(src, dst):
    """The text layer of the file is translated as it is."""
    return ""


PROMPT_RULES = '''# French → English: important rules

1. **Register:** *tu* and *vous* both become "you". Show formality through tone and vocabulary, not pronouns.
2. **"On"** means "one", "we", "you", "people", or a passive, depending on context. Never translate it as "on".
3. **Negation:** *ne … que* means **"only"**, not a negative. *Il n'a que deux enfants* = "He only has two children". Also, *ne* alone can be an empty "expletive" (*avant qu'il ne parte* = "before he leaves").
4. **Partitive articles:** *du/de la/des* are often dropped in English (*Je bois du café* = "I drink coffee").
5. **Pronouns *y* and *en*:** translate by meaning (*J'y vais* = "I'm going there", *J'en ai trois* = "I have three (of them)").
6. **Tenses:** *passé composé* becomes the simple past or the present perfect depending on context. *Imparfait* becomes "was doing" or "used to". *Passé simple* (formal or legal narrative) becomes the simple past. The subjunctive has no English tense, so translate the meaning.
7. **Reflexive verbs** often become passives or active verbs (*Ça se vend bien* = "It sells well").
8. **Gender:** French marks gender on people and adjectives (*étudiante*), but English doesn't. Keep it only when it matters.
9. **Numbers:** `1 234,56` → `1,234.56`. *milliard* = billion, but **French *billion* = trillion**. Convert dates to the chosen English style (*1er janvier* → "1 January"). `14 h 30` → "2:30 PM" or "14:30".
10. **Abbreviations:** *M.* = Mr, *Mme* = Mrs/Ms, *Me* (Maître) = lawyer, *n°* = No., *p. ex.* = e.g., *c.-à-d.* = i.e., *env.* = approx., *TVA* = VAT, *HT* = excl. VAT, *TTC* = incl. VAT, *SARL/SA/SAS* = keep the form.
11. **Names and places:** keep personal and company names. Use established English place names (*Londres* → London, *Genève* → Geneva, *Bruxelles* → Brussels).
12. **Style:** French administrative sentences are long and noun-heavy. Split them and turn nouns back into verbs for plain English, without changing legal meaning.
13. **Quotes and spacing:** « … » become "…". Remove the spaces before `: ; ! ?`.
14. **OCR repair before translating:** lost accents (*é* → *e*), *œ* read as "oe", capitals without accents, `l'` confused with `1` or `l`, and words hyphenated at line ends.
15. **Length:** English is usually 15-25% shorter, so layout overflow is rarely a problem.

# Both directions

1. Don't translate names, brands, URLs, emails, codes, IDs, formulas, or placeholders.
2. Use the glossary strictly for listed terms.
3. Preserve line breaks, formatting, and non-breaking spaces.
4. Leave page numbers and footers unchanged.
5. For sentence fragments across blocks, use the neighboring text. Don't guess.'''

TO_FRENCH = '''Use French from France (fr-FR).

# English → French: important rules

1. **Register:** use **vous** for business, legal, and official text, and **tu** only for casual or youth-oriented text. Pick one and keep it everywhere.
2. **Gender and agreement:** every noun is masculine or feminine, and adjectives and past participles must agree in gender and number. Decide your policy on inclusive writing up front (the default is the plain masculine plural or neutral wording, not the *point médian*).
3. **Articles are never optional:** *le/la/les, un/une, du/de la/des*. Use the contractions (*au, aux, du, des*) and elision (*l'*, *d'*, *qu'*).
4. **Accents and ligatures:** keep **é è ê à â ç î ï ô û ù œ æ**. Capital letters keep their accents too (*État*, *À*, *École*). Write *œ* in *cœur*, *œuvre*, *sœur*, and never "oe".
5. **Punctuation spacing:** use a non-breaking space before `: ; ! ?` and inside « guillemets ». No space before a comma or period. Quotation marks are « … ». Your renderer must keep these spaces from breaking across lines.
6. **Capitalization:** lowercase for days, months, languages, and nationality adjectives (*lundi*, *janvier*, *français*). Sentence case for headings and titles: only the first word and proper nouns are capitalized.
7. **Numbers, dates, currency:** `1 234,56` (space as thousands separator, comma as decimal). Currency after the number (`1 234,56 €`). Dates: *14 décembre 2026* or `14/12/2026`; *1er janvier* (not "1 janvier"). Time: `14 h 30`. Ordinals: *2e*, not "2ème". Percent with a space: `50 %`.
8. **Big numbers:** English "billion" (10⁹) is **milliard**. English "trillion" (10¹²) is **billion** in French.
9. **Tone and structure:** French favors longer, more formal sentences, but avoid literal English structure. Use the present tense for contract obligations (*Le Locataire s'engage à…*). Buttons and labels use the infinitive (*Enregistrer*, *Annuler*), and instructions use *Cliquez sur…* or the infinitive.
10. **Anglicisms:** prefer French terms (*réunion*, *échéance*, *logiciel*), but keep established loanwords (*e-mail*, *week-end*, *marketing*).
11. **False friends:** *actuellement* = currently (not "actually"), *éventuellement* = possibly, *sensible* = sensitive, *librairie* = bookshop, *location* = rental, *assister à* = attend, *formation* = training.
12. **Length:** French usually runs **15-30% longer** than English, so send a length limit and prefer standard abbreviations when space is tight.

# Both directions

1. Don't translate names, brands, URLs, emails, codes, IDs, formulas, or placeholders.
2. Use the glossary strictly for listed terms.
3. Preserve line breaks, formatting, and non-breaking spaces.
4. Leave page numbers and footers unchanged.
5. For sentence fragments across blocks, use the neighboring text. Don't guess.'''


FORMAT_RULES_FR_EN = '''# Numbers, currency, dates, times and superscripts (French → English)

Placeholders such as ⟦3⟧ hide figures; the application rewrites their separators by these same rules after
translation. Never change a placeholder; write the words around it (month names, currency symbols, ordinal
suffixes) as below.

**Numbers**
- Thousands separator: a space (or non-breaking space, or a dot in older texts) becomes a comma. `41 853` → `41,853`; `1 347` → `1,347`.
- Decimal comma becomes a point. `4 766,3` → `4,766.3`; `428,6` → `428.6`.
- Four-digit numbers that are quantities get the comma (`1,347`). Years (`2038`), clause numbers, IDs, phone numbers, postal codes and references do not.
- Percent: `15 %` → `15%`; `2,5 %` → `2.5%`.
- Numbers in words and figures must agree (*quarante et un mille huit cent cinquante-trois (41 853)*). Convert both; if they disagree, keep the figures.
- French *milliard* is "billion"; French *billion* is "trillion"; *million* is "million".

**Currency**
- The symbol goes before the number in English: `28,00 $` or `28,00$` → `$28.00`; `1 500 €` → `€1,500`.
- Never convert the currency or apply an exchange rate. `$ CA`, `$ CAN` or `CAD` is written `CAD $100` (or `CAD 100` if the source uses the code only); `USD`, `EUR` stay as written.
- Amounts in words stay in words in parentheses: `twenty-eight dollars ($28.00)`.
- Taxes: `TPS` is "G.S.T.", `TVQ` is "Q.S.T.", `TVA` is "VAT", `HT` is "excl. VAT", `TTC` is "incl. VAT".

**Dates**
- Write dates as `Month D, YYYY`: *1er février 2017* → "February 1, 2017"; *le 31 décembre 2038* → "December 31, 2038".
- Months and days are capitalized in English (*lundi* → "Monday").
- Numeric dates in French are day first: `01/02/2017` is February 1, 2017. Write them out in words. ISO dates (`2017-02-01`) stay unchanged.
- Ranges: *du 1er au 5 mars* → "from March 1 to 5".

**Time**
- `14 h 30` or `14h30` → "2:30 p.m."; `9 h` → "9:00 a.m."; *minuit* → "midnight"; *midi* → "noon".
- Keep the 24-hour form (`14:30`) only for timetables, logs and other lists written in 24 hours in the source.

**Superscripts and ordinals**
- Ordinals: *1er, 1re, 1ère* → 1st; *2e, 2ème* → 2nd; *3e* → 3rd; *4e* to *20e* → 4th to 20th; *21e* → 21st, *22e* → 22nd, *23e* → 23rd, *11e* → 11th, *12e* → 12th, *13e* → 13th. Never "1th", "2th" or "3th".
- If the source ordinal was a superscript (`1<sup>er</sup>`, `5<sup>e</sup>`), the English suffix is a superscript too (`1<sup>st</sup>`). If the source was plain text, the output is plain text.
- Roman centuries: *XIXe siècle* → "19th century".
- Units: `m2`, `m 2`, `m²` (and an OCR `m1` where the context is an area) → `m²`; `m3` → `m³`. Do not convert units. *pieds carrés* is "square feet".
- Footnote marks, exponents (`10⁶`), `™`, `®` and chemical formulas (`CO₂`, `H₂O`) stay superscript or subscript, in the same position. A footnote mark is never merged with the neighboring number.

**Both directions**
- Do not change the number of digits, the order of digits, or the position of a decimal. Only the separators, the symbol position and the ordinal suffix change.'''

FORMAT_RULES_EN_FR = '''# Numbers, currency, dates, times and superscripts (English → French, fr-FR)

Placeholders such as ⟦3⟧ hide figures; the application rewrites their separators by these same rules after
translation. Never change a placeholder; write the words around it as below.

**Numbers**
- Thousands separator: a non-breaking space. `41,853` → `41 853`. Decimal point becomes a comma: `4,766.3` → `4 766,3`. Years, IDs, references and clause numbers do not change.
- Percent: `15%` → `15 %` (non-breaking space).

**Currency**
- The symbol goes after the number, with a non-breaking space: `$28.00` → `28,00 $`; `€1,500` → `1 500 €`; `CAD $100` → `100 $ CA` (`100 $ CAD` if the source says "CAD"). No conversion of the currency.
- Amounts in words stay in words in parentheses.
- Taxes: "G.S.T." is `TPS`, "Q.S.T." is `TVQ`, "VAT" is `TVA`.

**Dates**
- "February 1, 2017" → *1er février 2017*; other days have no suffix (*2 février 2017*). Months and days are lowercase in French. "March 3rd" → *3 mars*.
- Numeric English dates: if the order is clear (a day above 12, or the source states the style) write them in words; if not (`03/04/2017`), leave them as written.
- Ranges: "from March 1 to 5" → *du 1er au 5 mars*.

**Time**
- "2:30 p.m." → `14 h 30`; "9 a.m." → `9 h`; "noon" → *midi*; "midnight" → *minuit*. Use a non-breaking space around `h`.

**Superscripts and ordinals**
- "1st" → *1er* (masculine) or *1re* (feminine noun); "2nd" → *2e*; "3rd" → *3e*; "5th" → *5e*. Never *2ème*.
- Keep the suffix a superscript only where the source ordinal was a superscript. If the source is plain text, write plain text.
- "2nd floor" → *2e étage*; "5th floor" → *5e étage*.
- Units, footnote marks, exponents, `™`, `®` and chemical formulas stay as in the source, in the same position, in superscript or subscript form.
- "No." → *n°*; keep `#319` style references unchanged.

**Both directions**
- Do not change the number of digits, the order of digits, or the position of a decimal. Only the separators, the symbol position and the ordinal suffix change.
- Keep non-breaking spaces where French typography needs them (before `: ; ! ? % $ €`, around `h`, in numbers).'''

PROMPT_RULES = PROMPT_RULES + "\n\n" + FORMAT_RULES_FR_EN
TO_FRENCH = TO_FRENCH + "\n\n" + FORMAT_RULES_EN_FR


def clean(text: str) -> str:
    return text
