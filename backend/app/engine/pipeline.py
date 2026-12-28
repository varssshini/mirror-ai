"""Glue: analyse -> clean -> protect -> translate -> typeset -> export."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable, Optional

import pymupdf

from .analyze import analyze, classify_page
from .clean import make_clean
from .docx_export import export_docx
from .model import DocModel
from .protect import needs_translation, protect, restore
from .. import languages
from . import exact_figures
from .translate import DEFAULT_GLOSSARY, Settings, translate_segments
from .typeset import render_pdf, render_review

ProgressFn = Callable[[str, float, str], None]  # stage, percent (0-100), message


def parse_glossary(text: str) -> dict[str, str]:
    """One entry per line: 'source = target' (also accepts '=>', ';', tab or ',')."""
    out = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for sep in ("=>", "=", "\t", ";", ","):
            if sep in line:
                a, b = line.split(sep, 1)
                if a.strip() and b.strip():
                    out[a.strip()] = b.strip()
                break
    return out


def save_model(model: DocModel, path: Path) -> None:
    path.write_text(json.dumps(model.to_json(), ensure_ascii=False), encoding="utf-8")


def load_model(path: Path) -> DocModel:
    return DocModel.from_json(json.loads(path.read_text(encoding="utf-8")))


EXTRA_FILES = {"docx": "translated.docx", "review": "review.pdf"}


def render_extra(kind: str, model: DocModel, source: Path, stage: Path, backgrounds: Path, title: str) -> str:
    """Word or side-by-side PDF, made from stage/clean.pdf and stage/translated.pdf (V45). -> file name in stage"""
    name = EXTRA_FILES[kind]
    if kind == "review":
        render_review(str(source), str(stage / "translated.pdf"), str(stage / name))
    else:
        export_docx(model, str(stage / "clean.pdf"), str(stage / name), title=title, cached=backgrounds, fresh=stage / "bg")
    return name


def render_outputs(job_dir: Path, model: DocModel, outputs: list[str], title: str,
                   progress: Optional[ProgressFn] = None) -> dict:
    out_dir = job_dir / "out"
    out_dir.mkdir(exist_ok=True)
    clean = str(job_dir / "clean.pdf")
    files = {}
    if progress:
        progress("render", 90, "Typesetting the translated PDF")
    pdf_path = out_dir / "translated.pdf"
    from .house_style import reflow_model
    reflow_model(model)                                  # V43: fixed type sizes, so text below a longer block moves
    render_pdf(model, clean, str(pdf_path))
    files["pdf"] = pdf_path.name
    if "review" in outputs:
        if progress:
            progress("render", 94, "Building the side-by-side review PDF")
        render_review(str(_source(job_dir)), str(pdf_path), str(out_dir / "review.pdf"))
        files["review"] = "review.pdf"
    if "docx" in outputs:
        if progress:
            progress("render", 97, "Building the Word document")
        export_docx(model, clean, str(out_dir / "translated.docx"), title=title)
        files["docx"] = "translated.docx"
    save_model(model, job_dir / "model.json")
    return files


def _source(job_dir: Path) -> Path:
    reread = job_dir / "reread.pdf"
    if reread.exists():
        return reread
    nowm = job_dir / "nowm.pdf"          # the working copy without watermarks
    if nowm.exists():
        return nowm
    from .ar_textfix import path_of      # Arabic: the copy with the repaired text layer, if there is one
    return path_of(job_dir)


def run(job_dir: Path, settings: Settings, outputs: list[str], use_default_glossary: bool,
        title: str, progress: ProgressFn) -> dict:
    t0 = time.time()
    src = job_dir / "input.pdf"
    text_warnings: list = []
    if settings.source_lang == "ar":                     # Arabic only: repair the text layer on a copy, if it needs it
        from . import ar_textfix
        note = ar_textfix.prepare(job_dir)
        src = ar_textfix.path_of(job_dir)
        text_warnings = [{"type": "text_repair", "message": note["warning"]}] if note["warning"] else []
    doc = pymupdf.open(src)
    if not doc.needs_pass:  # an Italian document is handled as Italian, whatever was picked
        found = languages.detect(" ".join(p.get_text() for p in doc))
        if found != "auto":
            settings.source_lang = found
    from . import ar_inplace
    if ar_inplace.applies(doc, settings):                # digital Arabic -> English: the pages stay, only the Arabic is replaced
        result = ar_inplace.run(job_dir, settings, outputs, use_default_glossary, title, progress)
        return {**result, "warnings": text_warnings + result["warnings"]}
    wm_rows: list = []
    from . import watermark
    arabic_scan = settings.source_lang == "ar" and not doc.needs_pass and any(classify_page(p) != "digital" for p in doc)
    if not doc.needs_pass and not arabic_scan and watermark.enabled_for(settings.source_lang, settings.target_lang):
        # (on an Arabic scan the shaded rows of the payment table were taken for a watermark and smudged)
        progress("analyze", 1, "Removing watermarks from the working copy")
        try:
            wm_rows = watermark.remove_watermarks(src, job_dir / "nowm.pdf")  # the uploaded file is never modified
        except Exception:  # noqa: BLE001  - a watermark problem must never stop a translation
            wm_rows = []
        if wm_rows:
            src = job_dir / "nowm.pdf"
            doc = pymupdf.open(src)
    note = ""
    prep_warnings: list = []
    profile = languages.get(settings.source_lang)  # per-language fixes, e.g. languages/it.py
    if profile and not doc.needs_pass:
        progress("analyze", 1, "Reading the scanned pages again")
        note = profile.prepare(src, job_dir / "reread.pdf")
        prep_warnings = list(getattr(profile, "WARNINGS", []))
        if note:
            src = job_dir / "reread.pdf"  # the output must be built from the cleaned pages
            doc = pymupdf.open(src)
    if doc.needs_pass:
        raise ValueError("This PDF is password-protected. Remove the password and upload it again.")
    if doc.page_count == 0:
        raise ValueError("This PDF has no pages.")

    progress("analyze", 2, f"Reading layout of {doc.page_count} page(s)")
    # raised / lowered glyphs (m², CO₂, footnote marks, ordinals) become <sup>/<sub> in every language (V39)
    model = analyze(doc, lambda i, n: progress("analyze", 2 + 18 * i / n, f"Reading layout: page {i} of {n}"),
                    **({"arabic": True} if settings.source_lang == "ar" else {}))
    model.source_lang, model.target_lang = settings.source_lang, settings.target_lang
    warnings = text_warnings
    if "ar" in (settings.source_lang, settings.target_lang) and settings.provider != "none":
        from .ar_layout import join_clauses
        join_clauses(model)
    from ..languages import nl
    from ..languages.features import advanced
    if advanced(settings.source_lang, settings.target_lang) and settings.provider != "none":
        import copy
        from .layout_lock import header_regions, exclude_header, lock
        original = {pm.number: copy.deepcopy(pm.paragraphs) for pm in model.pages}
        headers, header_notes = header_regions(doc, model)
        for pm in model.pages:
            if pm.number in headers:
                pm.protected = [headers[pm.number]]
                exclude_header(pm)
        warnings.extend({"type":"layout_review", "message":n} for n in header_notes)
        from . import doc_fixes
        stamp_areas = {}
        if doc_fixes.enabled(settings.source_lang, settings.target_lang) or settings.source_lang == "ru":   # Swedish / French / Turkish / from Russian
            from . import stamps
            stamp_notes, stamp_areas = stamps.protect(doc, model)
            warnings.extend(stamp_notes)
        from .layout_regions import refine
        if settings.source_lang == "ru":                 # Russian only: the shared step reads scans as Dutch / English
            from .ru_layout import refine as refine_russian
            refine = lambda doc, model, source, progress: refine_russian(doc, model, progress)  # noqa: E731
        for message in refine(doc, model, settings.source_lang,
                              lambda i,n: progress("analyze", 19, f"Refining visual layout: page {i} of {n}")):
            warnings.append({"type": "scan_review", "message": message})
        if settings.source_lang != "ru":                 # Russian: ru_layout has already joined the lines, numbers included
            lock(doc, model, original)
        from .image_text import add_image_paragraphs
        for message in [] if settings.source_lang == "ru" else add_image_paragraphs(doc, model, settings.source_lang,
                                            lambda i,n: progress("analyze", 19, f"Reading text inside images: {i} of {n}")):
            warnings.append({"type": "scan_review", "message": message})
        if stamp_areas:                                  # blocks the later steps may have added inside a stamp
            warnings.extend(stamps.drop_text(model, stamp_areas))
        for pm in model.pages:
            if pm.kind != "scanned": continue
            valid=[]
            for p in pm.paragraphs:
                x,y,r,b=p.bbox
                if (x<-.75 or y<-.75 or r>pm.width+.75 or b>pm.height+.75) and len(p.source.strip())<=2:
                    warnings.append({"type":"scan_review","message":f"Page {pm.number+1}: out-of-page OCR noise {p.id} excluded; original artwork retained."})
                    continue
                valid.append(p)
            pm.paragraphs=valid
        if {"sv", "fr", "tr"} & {settings.source_lang, settings.target_lang} or settings.target_lang == "ru":   # Swedish / French / Turkish / into Russian: lines -> paragraphs, descender room (from Russian: ru_layout)
            from .sv_layout import prepare as sv_prepare
            warnings.extend({"type": "scan_review", "message": m} for m in sv_prepare(model))
    if note:
        warnings.append({"type": "language", "message": note})
    warnings.extend({"type": "ocr", "message": m} for m in prep_warnings)
    if wm_rows:
        warnings.append({"type": "watermark", "message": watermark.summarize(wm_rows)})
    image_pages = [pm.number + 1 for pm in model.pages if pm.kind == "image_only"]
    if settings.source_lang == "ar" and any(pm.kind != "digital" for pm in model.pages):
        from . import ar_scan
        if image_pages and not ar_scan.find() and len(image_pages) == len(model.pages):
            raise ValueError(ar_scan.MISSING)
        if image_pages:
            warnings.append({"type": "no_text", "pages": image_pages,
                             "message": f"Page(s) {', '.join(map(str, image_pages))}: no Arabic text was found on the scan "
                                        "(empty, or drawings only). These pages are copied unchanged and are NOT translated."})
        read = [pm.number + 1 for pm in model.pages if pm.kind == "scanned"]
        if read:
            warnings.append({"type": "ocr", "message": f"Arabic text recognition: page(s) {', '.join(map(str, read))} were read from "
                             "the scan. Compare names, amounts and dates in running text with the original."})
    elif image_pages:
        warnings.append({"type": "no_text", "pages": image_pages,
                         "message": f"Page(s) {', '.join(map(str, image_pages))} have no text layer. "
                                    "Run OCR on them first; they are copied unchanged."})
    if all(pm.kind == "image_only" for pm in model.pages):
        raise ValueError("No selectable text found. This PDF is a scan without an OCR layer: run OCR first, "
                         "then upload the searchable PDF.")

    if not any(True for _ in model.paragraphs()):
        raise ValueError("No readable text found in this PDF. If it is a scan, its OCR layer is empty: "
                         "run OCR again, then upload the searchable PDF.")
    model.retype_all = settings.provider == "none"

    from . import doc_fixes
    fixes = doc_fixes.enabled(settings.source_lang, settings.target_lang) and settings.provider != "none"
    if fixes:                                            # Swedish / French / Turkish only (Part B)
        if settings.source_lang == "tr":                 # Turkish OCR repair, before protection (Part A)
            from .tr_repair import repair_model
            warnings.extend(repair_model(model))
        warnings.extend(doc_fixes.print_artifacts(model))
        warnings.extend(doc_fixes.repair_ibans(model))
        warnings.extend(doc_fixes.unify_repeats(model))

    if settings.target_lang == "en" and settings.source_lang != "en" and settings.provider != "none":
        from . import english_figures
        english_figures.prepare(model)                  # V42
    # ---- translation, de-duplicated (headers/footers repeat on every page)
    paras = [p for p in model.paragraphs() if p.translate]
    scanned_ids = {p.id for pm in model.pages if pm.kind == "scanned" for p in pm.paragraphs}
    settings.ocr = bool(scanned_ids)
    from ..languages import nl
    dutch = advanced(settings.source_lang, settings.target_lang)        # the advanced toolset (any enabled language)
    adv_translation = dutch and settings.provider != "none"
    dutch_translation = nl.direction(settings.source_lang, settings.target_lang) and settings.provider != "none"  # Dutch number rules
    from ..languages import pl
    polish_translation = pl.direction(settings.source_lang, settings.target_lang) and settings.provider != "none"
    from ..languages import sv as swedish
    swedish_translation = swedish.direction(settings.source_lang, settings.target_lang) and settings.provider != "none"
    from ..languages import tr as turkish
    turkish_translation = turkish.direction(settings.source_lang, settings.target_lang) and settings.provider != "none"
    from ..languages import ru as russian
    russian_translation = russian.direction(settings.source_lang, settings.target_lang) and settings.provider != "none"
    from ..languages import ar as arabic
    arabic_translation = arabic.direction(settings.source_lang, settings.target_lang) and settings.provider != "none"
    if settings.source_lang == "ar":
        from .ar_text import unreadable
        bad = unreadable(model)
        if bad:
            warnings.append({"type": "ocr_uncertain", "pages": bad, "message": f"Page(s) {', '.join(map(str, bad))}: the PDF "
                             "stores wrong letters for its font. Compare these pages with the original."})
    if adv_translation:
        # Pen marks that OCR misread as text are retired as deleted blocks: never translated or typeset.
        paras = [p for p in model.paragraphs() if not (p.rich and p.rich.get("deleted"))]
    numeric_flags = {}
    protected_map: dict[str, tuple[str, list[str]]] = {}
    unique: dict[str, str] = {}
    for p in paras:
        if dutch_translation:
            ptext, values, numeric_flags[p.id] = exact_figures.protect(nl, p.source, settings.source_lang, settings.glossary)
            p.translate = True
        elif polish_translation:
            # dates, amounts and areas are converted by rule (rules 6-9); anything unexpected falls back to V11 protection
            try:
                if settings.source_lang == "pl" and p.id in scanned_ids:
                    p.source = pl.fix_ocr(p.source)      # "zt" is always "zł"
                ptext, values, pl_flags = exact_figures.protect(pl, p.source, settings.source_lang, settings.glossary)
                numeric_flags[p.id] = pl_flags
            except Exception:  # noqa: BLE001
                ptext, values = protect(p.source, ocr=p.id in scanned_ids)
        elif swedish_translation:
            # Swedish <-> American English: dates, times, amounts and numbers are converted by rule (sv.py)
            try:
                ptext, values, sv_flags = exact_figures.protect(swedish, p.source, settings.source_lang, settings.glossary)
                numeric_flags[p.id] = sv_flags
            except Exception:  # noqa: BLE001
                ptext, values = protect(p.source, ocr=p.id in scanned_ids)
        elif turkish_translation:
            # Turkish <-> English: dates, amounts, percentages and numbers are converted by rule (tr.py)
            try:
                ptext, values, tr_flags = exact_figures.protect(turkish, p.source, settings.source_lang, settings.glossary)
                numeric_flags[p.id] = tr_flags
            except Exception:  # noqa: BLE001
                ptext, values = protect(p.source, ocr=p.id in scanned_ids)
        elif russian_translation:
            # Russian <-> English: dates, times, amounts, areas and numbers are converted by rule (ru.py)
            ptext, values, numeric_flags[p.id] = russian.protect(p.source, settings.source_lang, settings.glossary)
        elif arabic_translation:
            # Arabic <-> English: dates, times, amounts, areas and percentages are written by rule (ar.py)
            ptext, values, notes = arabic.protect(p.source, settings.source_lang)
            numeric_flags[p.id] = p.flags + notes
        else:
            ptext, values = protect(p.source, ocr=p.id in scanned_ids)
        protected_map[p.id] = (ptext, values)
        if (polish_translation or swedish_translation or turkish_translation or russian_translation or arabic_translation) and not needs_translation(ptext):
            if values:                                   # a block that is only a date or an amount: converted, not translated
                p.target = restore(ptext, values)
                p.flags = p.flags + numeric_flags.get(p.id, [])
                p.translate = True
            else:
                p.translate = False
            continue
        if dutch_translation and not needs_translation(ptext):
            p.target = restore(ptext, values)
            p.flags = p.flags + numeric_flags[p.id]
            p.translate = True
            continue
        if not needs_translation(ptext):
            p.translate = False
            continue
        unique.setdefault(ptext, f"s{len(unique)}")
    segments = [{"id": sid, "text": t} for t, sid in unique.items()]
    total_chars = sum(len(s["text"]) for s in segments)
    glossary = {}
    if use_default_glossary:
        glossary.update(DEFAULT_GLOSSARY.get((settings.source_lang, settings.target_lang), {}))
    if profile:
        glossary.update(profile.GLOSSARY if settings.target_lang == "en" else {})
    if arabic_translation and settings.target_lang == "ar":
        glossary.update(arabic.TO_ARABIC_GLOSSARY)
    glossary.update(settings.glossary or {})
    settings.glossary = glossary
    if settings.provider == "local":                     # translation models work better with the real figures
        settings.token_values = {unique[t]: v for t, v in protected_map.values() if t in unique}

    label = "Checking layout (no AI)" if settings.provider == "none" else f"Translating with {settings.model}"
    progress("translate", 20, f"{label}: {len(segments)} segments")
    results, problems = translate_segments(
        segments, settings,
        lambda d, n: progress("translate", 20 + 60 * d / max(n, 1), f"{label}: {d} of {n} segments"))

    flagged = 0
    for p in paras:
        if not p.translate:
            continue
        ptext, values = protected_map[p.id]
        if ptext not in unique:
            flagged += bool(p.flags)
            continue
        sid = unique[ptext]
        tr = results.get(sid)
        if profile and tr:
            tr = profile.clean(tr)
        p.target = restore(tr, values) if tr is not None else None
        if turkish_translation and p.target:
            p.target = turkish.tidy(p.target)            # "10%%" -> "10%" (the figure already carries its % sign)
        if russian_translation and p.target:
            p.target = russian.tidy(p.target, settings.target_lang)
        if arabic_translation and p.target:
            p.target = arabic.tidy(p.target, settings.target_lang)
        if polish_translation and tr and settings.target_lang == "pl":
            tr = pl.clean_polish(tr)
            p.target = restore(tr, values)
        p.flags = (p.flags if adv_translation else []) + problems.get(sid, []) + numeric_flags.get(p.id, [])
        if swedish_translation and tr is not None:
            p.flags = p.flags + [f"Check: {m}" for m in swedish.validate(ptext, tr) if m not in problems.get(sid, [])]
        if turkish_translation and tr is not None:
            p.flags = p.flags + [f"Check: {m}" for m in turkish.validate(ptext, tr) if m not in problems.get(sid, [])]
        if russian_translation and tr is not None:
            p.flags = p.flags + [f"Check: {m}" for m in russian.validate(ptext, tr, settings.source_lang) if m not in problems.get(sid, [])]
        if arabic_translation and tr is not None:
            p.flags = p.flags + [f"Check: {m}" for m in arabic.validate(ptext, tr, settings.source_lang) if m not in problems.get(sid, [])]
        if polish_translation and tr is not None:
            # advisory only: the translation is kept, the reviewer is told what to look at
            p.flags = p.flags + [f"Check: {m}" for m in pl.validate(ptext, tr) if m not in problems.get(sid, [])]
        if dutch_translation and (tr is None or nl.validate(ptext, tr)):
            p.target = p.source
            p.flags = p.flags + ["Invalid translation: source retained for numerical safety"]
        if p.flags:
            flagged += 1

    if profile and settings.target_lang == "en":  # one-letter words are otherwise skipped
        for p in model.paragraphs():
            word = profile.SINGLE_WORDS.get(p.source.strip())
            if word:
                p.translate, p.target, p.flags = True, word, []

    if settings.target_lang == "en" and settings.source_lang != "en" and settings.provider != "none":
        from . import english_figures                    # V42: money and areas the English way, before the layout is fitted
        warnings.extend(english_figures.apply(model, settings.source_lang))
        if settings.provider == "local":
            from .local_llm import one_currency
            for p in model.paragraphs():
                p.target = one_currency(p.target) if p.target else p.target
        flagged = sum(bool(p.flags) for p in model.paragraphs())
    if settings.provider != "none":
        from . import ordinals                           # V46: 1st, 2nd, 3rd - the AI cannot see the number it writes "th" after
        ordinals.apply(model, settings.target_lang, settings.source_lang)
    from . import house_style                            # V43: Calibri, 12 pt headers, 11 pt text, every language
    house = settings.provider != "none" and house_style.available()
    if adv_translation and not house and {"sv", "fr", "tr"} & {settings.source_lang, settings.target_lang}:
        from .sv_layout import shrink_to_fit            # Swedish / French / Turkish only: slightly smaller type before giving up on a block
        shrink_to_fit(model)
    if adv_translation:
        from .layout_regions import completeness
        from .tr_layout import preflight                 # blocks grow to fit before they are ever deferred
        for message in ([] if house else preflight(model))+completeness(model):     # house sizes are never deferred
            warnings.append({"type":"layout_review","message":message})
        if fixes:                                        # never half original, half translated; list what stays behind
            warnings.extend(doc_fixes.all_or_nothing(model))
            warnings.extend(doc_fixes.review_warnings(model, warnings))
        flagged = sum(bool(p.flags) for p in model.paragraphs())
    # cleaning comes after translation: on scans only the paragraphs whose words change are erased
    progress("clean", 80, "Removing the original text, keeping lines, tables and images")
    make_clean(str(src), doc_fixes.erase_margin(model) if fixes else model, str(job_dir / "clean.pdf"),
               lambda i, n: progress("clean", 80 + 10 * i / n, f"Cleaning page {i} of {n}"))
    if arabic_translation:                               # the text starts at the other margin
        from . import ar_layout
        ar_layout.swap_sides(model)
    if arabic_translation and settings.target_lang == "ar":
        ar_layout.apply(model)
    elif house:
        house_style.apply(model)                         # after cleaning, which needs the source's own sizes
        if arabic_translation and arabic_scan:
            ar_layout.settle(model)
    elif settings.provider != "none":
        warnings.append({"type": "layout_review", "message": "Calibri is not installed on this computer: the "
                         "translation was set in the source's own fonts and sizes."})
    files = render_outputs(job_dir, model, outputs, title, progress)
    if dutch:
        save_model(model, job_dir / "initial_model.json")
        if any(pm.kind == "scanned" for pm in model.pages) or any(p.fit.get("layout_deferred") for p in model.paragraphs()):
            import copy
            editor_model = copy.deepcopy(model)
            editor_model.retype_all = True
            make_clean(str(src), editor_model, str(job_dir / "editor.pdf"))
        else:
            make_clean(str(src), doc_fixes.erase_margin(model) if fixes else model, str(job_dir / "editor.pdf"))
    overflow = sum(1 for p in model.paragraphs() if p.fit.get("overflow"))
    shrunk = sum(1 for p in model.paragraphs() if p.fit.get("scale", 1) < 0.9)
    if flagged:
        warnings.append({"type": "flagged", "count": flagged,
                         "message": f"{flagged} segment(s) need a look (missing placeholder or failed translation)."})
    ruled = [(pm.number + 1, p) for pm in model.pages for p in pm.paragraphs
             if any(f.startswith(("Rule check:", "Unclear source,", "Local model:")) for f in p.flags)]
    if ruled:
        warnings.append({"type": "rule_check", "count": len(ruled), "pages": sorted({n for n, _ in ruled}),
                         "message": f"Mandatory translation rules: {len(ruled)} segment(s) must be checked by a person "
                                    f"(page {', '.join(map(str, sorted({n for n, _ in ruled})))}). The reason is shown "
                                    "on each flagged segment."})
    if overflow:
        warnings.append({"type": "overflow", "count": overflow,
                         "message": f"{overflow} segment(s) exceed their allocated area. Review the layout before downloading." if dutch else (f"{overflow} segment(s) do not fit their area at the fixed 11 / 12 pt size. Check them before downloading." if house else f"{overflow} segment(s) were too long for their box even at 60 % size.")})
    return {
        "files": files,
        "warnings": warnings,
        "stats": {
            "pages": len(model.pages),
            "scanned_pages": sum(1 for pm in model.pages if pm.kind == "scanned"),
            "paragraphs": sum(len(pm.paragraphs) for pm in model.pages),
            "segments": len(segments),
            "characters": total_chars,
            "flagged": flagged,
            "shrunk": shrunk,
            "overflow": overflow,
            "seconds": round(time.time() - t0, 1),
        },
    }
