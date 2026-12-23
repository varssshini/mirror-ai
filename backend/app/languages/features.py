"""Which language pairs get the ADVANCED toolset: handwriting removal, letterhead (header) protection, the layout lock
and layout planner, the rich editor with Delete/Restore Block, Save My Progress drafts, and export with layout warnings.

These were built for Dutch <-> English. A language is switched on by adding its code to ADVANCED. Nothing else is needed:
the gates in jobs.py, main.py, pipeline.py, typeset.py, clean.py and editor_draft.py all ask advanced().

Language-specific translation rules (numbers, dates, prompts) stay in each language's own file (nl.py, pl.py, ...).
Italian is deliberately NOT listed: Italian keeps its locked behaviour.
"""

ADVANCED = {"nl", "pl", "sv", "fr", "tr", "ru"}


def advanced(src: str, tgt: str) -> bool:
    """True for a job between English and one of the ADVANCED languages (either direction)."""
    return (src == "en" and tgt in ADVANCED) or (tgt == "en" and src in ADVANCED)
