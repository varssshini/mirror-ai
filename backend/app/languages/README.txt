RULE: each source language has its own file here (it.py = Italian).
- To work on a new language, add a new file (e.g. de.py). Do not edit another language's file.
- Do not change shared code in engine/ for one language's problem.
- A language file provides: PROMPT_RULES, GLOSSARY, prepare(src, dst), clean(text).
STATUS: it.py - OCR and layout tested without AI; translation not yet confirmed by the user.
