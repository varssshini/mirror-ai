"""Names are never translated (French source or target).

Runs on each segment after protect.py has replaced numbers by tokens (protect.py itself is unchanged): company
names, signer names and street addresses become one more token each, so the model cannot change them and they come
back exactly as written ("EXEMPLE INTERACTIF INC.", "1234-5678 Québec Inc.", "COMMANDITÉ EXEMPLE INC.",
"Jean Exemple", "Saint-Exemple, Montréal").

* Company: a run of capitalised words (or number tokens) ending in a legal form (Inc., Ltée, Ltd, L.P., S.E.C.,
  SENC, SA, SAS, SARL, Corp., LLC ...), and "SOCIÉTÉ EN COMMANDITE <NAME>". The run stops at a word in lower case and
  at words such as ET / ENTRE / AND / BETWEEN / PAR.
* Signer: the rest of the line after "Nom:" / "Name:" (up to "Titre:" / "Title:").
* Address: the street after a street number (with rue, boulevard, avenue ... or a Saint-/Sainte- name) and the
  city that follows it.
"""
from __future__ import annotations

import re

_TOKEN = re.compile(r"⟦(\d+)⟧")
_CAP = r"A-ZÀ-ÖØ-ÞŒ"
_WORD = re.compile(rf"⟦\d+⟧|[{_CAP}0-9][\w’'&.\-/]*")
_SUFFIX = re.compile(r"(?:INC|Inc|LTÉE|Ltée|LTEE|Ltee|LTD|Ltd|LIMITÉE|Limitée|LIMITED|Limited|CORP|Corp|CORPORATION|"
                     r"Corporation|LLC|LLP|L\.P|S\.E\.C|S\.E\.N\.C|SENC|S\.A\.S|SAS|S\.A\.R\.L|SARL|S\.A|SA|GMBH|GmbH|"
                     r"PLC|A\.Ş|AB)\.?(?![\w])")
_STOP = {"ET", "ENTRE", "AND", "BETWEEN", "PAR", "BY", "LE", "LA", "LES", "À", "AU", "AUX", "POUR", "AVEC", "WITH",
         "FOR", "THE", "CHEZ", "SUR", "DANS", "OR", "OU", "TO", "FROM", "/", "-"}
_LEAD_DROP = {"DE", "DU", "DES", "EN", "OF", "D’", "D'"}
_SOCIETE = re.compile(rf"(?:SOCIÉTÉ|Société|SOCIETE|Societe) (?:EN|en) (?:COMMANDITE|commandite|NOM COLLECTIF|nom collectif)"
                      rf"(?: (?:⟦\d+⟧|[{_CAP}0-9][{_CAP}0-9’'&.\-]*)){{1,6}}")
_SIGNER = re.compile(r"(?:(?<=^)|(?<=[\s>]))(?:Nom|NOM|Name|NAME)\s*:\s*(?P<n>[^\n<:]+?)\s*(?=(?:Titre|TITRE|Title|TITLE)\s*:|$|\n)")
_STREET_TYPE = (r"(?:rue|boulevard|boul\.|bd|avenue|av\.|chemin|ch\.|place|côte|route|rang|montée|allée|impasse|"
                r"promenade|Street|St\.|Road|Rd\.|Avenue|Ave\.|Boulevard|Blvd\.?|Drive|Dr\.|Lane|Way|Court)")
_STREET = re.compile(
    rf"(?P<s>{_STREET_TYPE} (?:de |du |des |de la |d’|d')?[{_CAP}][\w’'-]*(?:[ -][{_CAP}][\w’'-]*){{0,3}}"
    rf"|(?:Saint|Sainte|St|Ste|Notre-Dame)-[\w’'-]+(?: [{_CAP}][\w’'-]*){{0,2}})"
    rf"(?P<unit>,? (?:local|bureau|suite|unité|app\.|appartement) ?#?⟦\d+⟧)?"
    rf"(?:, (?P<c>[{_CAP}][\w’'-]+(?:[ -][{_CAP}][\w’'-]+){{0,2}})(?=[,.;)]|\s\(|\s+et\s|\s+and\s|$))?")
_MONTHS = {m.lower() for m in "janvier février fevrier mars avril mai juin juillet août aout septembre octobre novembre "
           "décembre decembre January February March April May June July August September October November December".split()}


def enabled(src: str, tgt: str) -> bool:
    return "fr" in (src, tgt) and not ({"nl", "it", "pl"} & {src, tgt})


def _resolve(text: str, values: list[str]) -> str:
    return _TOKEN.sub(lambda m: values[int(m.group(1)) - 1] if 0 < int(m.group(1)) <= len(values) else m.group(0), text)


def _company_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    for m in _SUFFIX.finditer(text):
        words = list(_WORD.finditer(text[:m.start()]))
        start = None
        pos = m.start()
        for w in reversed(words):
            gap = text[w.end():pos]
            if gap not in (" ",) or w.group(0).upper().strip(".,") in _STOP:
                break
            start, pos = w.start(), w.start()
        if start is None:
            continue
        # drop leading connector words (DE / EN / OF) that the walk took
        while True:
            first = _WORD.match(text, start)
            if first and first.group(0).upper() in _LEAD_DROP and text[first.end():first.end() + 1] == " ":
                start = first.end() + 1
            else:
                break
        if start < m.start():
            spans.append((start, m.end()))
    for m in _SOCIETE.finditer(text):
        spans.append(m.span())
    return spans


def _street_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    for m in re.finditer(r"⟦\d+⟧,? ", text):
        mm = _STREET.match(text, m.end())
        if not mm:
            continue
        name = mm.group("s")
        if name.split()[0].lower() in _MONTHS:
            continue
        spans.append(mm.span("s"))
        if mm.group("c") and mm.group("c").lower() not in _MONTHS:
            spans.append(mm.span("c"))
    return spans


def protect_names(ptext: str, values: list[str]) -> tuple[str, list[str], list[str]]:
    """Return (segment, values, names): each name found is one more token. Tags inside a name: left alone."""
    spans = _company_spans(ptext) + _street_spans(ptext)
    spans += [m.span("n") for m in _SIGNER.finditer(ptext) if m.group("n").strip()]
    spans = sorted(set(spans))
    keep: list[tuple[int, int]] = []
    for s, e in spans:                                   # longest first where they overlap
        if keep and s < keep[-1][1]:
            if e - s > keep[-1][1] - keep[-1][0]:
                keep[-1] = (s, e)
            continue
        keep.append((s, e))
    names: list[str] = []
    values = list(values)
    out, pos = [], 0
    for s, e in keep:
        piece = ptext[s:e]
        if "<" in piece or ">" in piece or not re.search(r"[^\W\d_]", _TOKEN.sub("", piece)):
            continue
        value = _resolve(piece, values)
        out.append(ptext[pos:s])
        values.append(value)
        out.append(f"⟦{len(values)}⟧")
        names.append(value)
        pos = e
    out.append(ptext[pos:])
    return "".join(out), values, names
