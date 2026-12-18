"""Dutch-specific rules; deliberately independent of Italian."""
import re
GLOSSARY = {}
SINGLE_WORDS = {}
PROMPT_RULES = '''Translate Netherlands Dutch into formal professional British English. Use British spelling and date conventions. Interpret compounds by meaning (arbeidsongeschiktheidsverzekering = disability insurance), subordinate verb-final clauses, separable verbs, er, modal particles toch/maar/even/wel/eens/hoor, and diminutives in context. Reorder naturally; supply grammatical articles and subjects without adding facts. False friends: eventueel = possibly, actueel = current, sympathiek = likeable, gift = poison or gift depending on context, map = folder, kans = chance. Preserve Dutch institution and place names unless glossary provides an equivalent; preserve IJ, personal and company names, brands, URLs, identifiers, units and currency. Preserve all legal obligations, conditions, exceptions, permissions and defined terms. Never summarise or invent. Copy protected tokens exactly once. Preserve source bold/italic emphasis on corresponding translated words, legal clause numbers, paragraph breaks, and printed labels. Use idiomatic legal English: klimaatsysteem = climate control system; luchtbehandelingsinstallatie = air-handling system; aandachtspunten = matters requiring attention; in goed overleg = in mutual consultation; alsnog in de gelegenheid = be given a further opportunity when context supports it; paraaf verhuurder = Landlord’s initials; paraaf huurder = Tenant’s initials. Do not invent or reinterpret clause numbering.'''
TO_DUTCH = '''Translate into formal Netherlands Dutch (nl-NL), using u when addressing the reader. Use official Woordenlijst spelling, correct compounds (projectmanagementsoftware), hyphens (e-mail, pdf-bestand, ICT-afdeling), diacritics (financiën, coördinatie, ruïne), plurals and apostrophes (auto's, foto's, films, hotels), sentence-case headings unless official names require otherwise, lowercase days/months, capitalise Nederlands/Engels and IJ (IJsselmeer). Use natural verb-second main clauses, subordinate verb placement and separable verbs. Use contextual equivalents rather than literal false friends: possibly = mogelijk/eventueel, current = huidig/actueel, likeable = sympathiek. Retain established loanwords, consistent quotations and abbreviations (bijv., o.a., m.b.t., t.a.v.). Use Dutch dates and number conventions, but copy protected tokens exactly once. Preserve names, brands, URLs, identifiers, units, currencies, legal meaning, obligations, exceptions, defined terms and all information. Prefer active voice only where legally equivalent. User glossary overrides defaults.'''
def prepare(src, dst): return ''
def clean(text): return text
def direction(src,tgt): return (src,tgt) in [('nl','en'),('en','nl')]

MONTHS = ['januari','februari','maart','april','mei','juni','juli','augustus','september','oktober','november','december']
EN_MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December']
# Protect structured identifiers before interpreting locale-specific numbers.
REFERENCE = r'\b(?:articles?|artikelen?|artikel|clauses?|sections?|paragrafen?|paragraaf|version|versie|ref(?:erence)?|referentie|account|rekening|registration|registratie|serial|serienummer|postcode|postal code|product|model)\s*(?:(?:number|no\.?|nummer|nr\.?)\s*)?[:#]?\s*'
REF_VALUE = r'[A-Za-z0-9./-]*\d[A-Za-z0-9./-]*'
NUMBER = r'\d+(?:[.,/:-]\d+)*'
PREFIX = r'(?:[€$£]|(?:EUR|USD|GBP)(?!\w))\s*'
SUFFIX = r'(?:%|[€$£]|(?:EUR|USD|GBP|kg|mg|g|km|cm|mm|m²|m³|m2|m3|m|ml|cl|l|kWh|kW|MW|°C|°F|mph|km/h|h|ha)(?![\w/]))'
# Keep signed amounts, units, currency, percentages, and their original spacing together.
AMOUNT = rf'(?:{PREFIX})?[−+\-]?{NUMBER}(?:\s*{SUFFIX})?'
RX = re.compile('|'.join([
    r'https?://\S+|www\.\S+', r'[\w.+-]+@[\w.-]+\.[A-Za-z]+',
    r'\{\{[^{}\n]+\}\}|\$\{[^{}\n]+\}|\{[A-Za-z_][\w.-]*\}|%[sd]|⟦\d+⟧',
    r'\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?\b',
    r'\b\d{4}\s?[A-Z]{2}\b', REFERENCE+REF_VALUE,
    r'\+\d[\d ()-]{6,}\d', r'\b0\d{1,4}[- ]\d{6,8}\b', r'\b\d{2,4}[- ]\d{3,4}[- ]\d{3,4}\b',
    r'\b\d{1,2}\s+(?:'+ '|'.join(MONTHS+EN_MONTHS)+r')\s+\d{4}\b',
    r'\b[A-Za-z]+[-/]?\d[\w./-]*',
    r'\b\d+[A-Za-z][\w./-]*',
    rf'\({AMOUNT}\)', AMOUNT, r'_{2,}|\.{4,}|[☐☑☒□■✓✔]'
]),re.I)
REF_RX = re.compile(r'('+REFERENCE+r')('+REF_VALUE+r')$',re.I)

def convert(value,src):
    from datetime import date
    m=re.fullmatch(r'(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})',value)
    if m:
        a,b,c=m.groups(); months=MONTHS if src=='nl' else EN_MONTHS; target=EN_MONTHS if src=='nl' else MONTHS
        if b.casefold() in [x.casefold() for x in months]:
            idx=[x.casefold() for x in months].index(b.casefold())
            try: date(int(c),idx+1,int(a))
            except ValueError: return value
            return f'{a} {target[idx]} {c}'
    # Explicit day/month/year. ISO year-first dates are left untouched.
    m=re.fullmatch(r'(\d{1,2})([/\-])(\d{1,2})\2(\d{4})',value)
    if m:
        a,sep,b,c=m.groups()
        try: date(int(c),int(b),int(a))
        except ValueError: return value
        return ('/' if src=='nl' else '-').join((a,b,c))
    if value.startswith('(') and value.endswith(')'):
        return '('+convert(value[1:-1],src)+')'
    wrapped=re.fullmatch(rf'((?:{PREFIX})?[−+\-]?)({NUMBER})((?:\s*{SUFFIX})?)',value,re.I)
    if wrapped and (wrapped[1] or wrapped[3]):
        return wrapped[1]+convert(wrapped[2],src)+wrapped[3]
    group,decimal=('.',',') if src=='nl' else (',','.')
    g,d=map(re.escape,(group,decimal))
    # Single three-digit groups may be clause numbers, versions or thousands.
    if re.fullmatch(r'\d{1,3}[.,]\d{3}',value): return value
    if re.fullmatch(rf'(?:\d{{1,3}}(?:{g}\d{{3}})+|\d+){d}\d+',value) or re.fullmatch(rf'\d{{1,3}}(?:{g}\d{{3}}){{2,}}',value):
        return value.translate(str.maketrans('.,',',.'))
    return value

def find_exact(terms,text):
    return {a:b for a,b in terms.items() if a and re.search(r'(?<!\w)'+re.escape(a)+r'(?!\w)',text,re.I)}

def protect(text,src,glossary=None):
    values=[]; flags=[]
    terms=sorted((k for k in (glossary or {}) if k),key=len,reverse=True)
    term_rx=re.compile(r'(?<!\w)(?:'+'|'.join(map(re.escape,terms))+r')(?!\w)',re.I) if terms else None
    pattern=re.compile(RX.pattern+('|' + term_rx.pattern if term_rx else ''),re.I)
    lookup={k.casefold():v for k,v in (glossary or {}).items()}
    def token(v):
        values.append(v); return f'⟦{len(values)}⟧'
    def sub(m):
        v=m.group(); proposed=lookup.get(v.casefold())
        if proposed is not None:
            # Numerical integrity takes precedence over a conflicting word-list entry.
            if re.findall(NUMBER,v)!=re.findall(NUMBER,proposed):
                flags.append('Glossary contains conflicting numeric data: '+v)
                return token(v)
            return token(proposed)
        ref=REF_RX.fullmatch(v)
        if ref: return ref[1]+token(ref[2])  # translate the label; preserve its identifier
        out=convert(v,src)
        if re.fullmatch(r'\d{1,2}\.\d{1,2}',v) and not text[:m.start()].strip() and re.match(r'\s+[A-Za-zÀ-ÿ]',text[m.end():]):
            out=v; flags.append('Possible clause number preserved: '+v)
        if re.search(r'(?<!\d)\d{1,3}[.,]\d{3}(?![\d.,])',v) and out==v:
            flags.append('Ambiguous numeric format preserved: '+v)
        return token(out)
    return pattern.sub(sub,text),values,flags

def validate(protected,target):
    from ..engine.protect import check,TOKEN
    issues=check(protected,target)
    if re.search(r'\d',TOKEN.sub('',target)): issues.append('Unprotected digits introduced')
    return issues
