"""Which language pairs get the ADVANCED toolset: handwriting removal, letterhead (header) protection, the layout lock
and layout planner, the rich editor with Delete/Restore Block, Save My Progress drafts, and export with layout warnings.

These were built for Dutch <-> English. A language is switched on by adding its code to ADVANCED. Nothing else is needed:
the gates in jobs.py, main.py, pipeline.py, typeset.py, clean.py and editor_draft.py all ask advanced().

Language-specific translation rules (numbers, dates, prompts) stay in each language's own file (nl.py, pl.py, ...).
Italian is deliberately NOT listed: Italian keeps its locked behaviour.
"""

import copy

ADVANCED = {"nl", "pl", "sv", "fr", "tr", "ru"}


def editor_page(model, pm):
    """The page as the editor's rules should see it. They read every protected area as a letterhead: no block may touch it
    or lie above its lower edge. A round stamp at the foot of a page then pushed all text down below the stamp (V49).
    For Russian only a real letterhead (a full-width band from the top edge) counts; stamps and floor plans are still
    kept as in the original when the page is cleaned. Other languages: the page as it is."""
    if "ru" not in (model.source_lang, model.target_lang) or not pm.protected:
        return pm
    page = copy.copy(pm)
    page.protected = [r for r in pm.protected if r[0] <= 0 and r[1] <= 0 and r[2] >= pm.width - 1 and r[3] < 0.3 * pm.height]
    return page


def advanced(src: str, tgt: str) -> bool:
    """True for a job between English and one of the ADVANCED languages (either direction)."""
    return (src == "en" and tgt in ADVANCED) or (tgt == "en" and src in ADVANCED)
