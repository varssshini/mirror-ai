"""French <-> English rules (the translation prompt supplied by the client). Independent of Dutch, Italian, Polish and Swedish.

PROMPT_RULES : French -> English, added to the prompt when the source language is French
TO_FRENCH    : English -> French (fr-FR), added to the prompt when the target language is French
"""
GLOSSARY: dict = {}        # the French -> English term list stays in DEFAULT_GLOSSARY (translate.py), as before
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


def clean(text: str) -> str:
    return text
