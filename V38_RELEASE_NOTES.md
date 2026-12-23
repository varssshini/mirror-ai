# V38 - Figures stay exactly as in the original, in every language

The user confirmed on 2026-12-23: follow the rulebook sheet for every language; other rules come later as a separate
prompt per language.

**What changed:** amounts, percentages, areas and other numbers are copied exactly (digits, separators, decimals,
currency sign and its position): $12,500.00 stays $12,500.00 in Swedish; 650.000 TL and 350,00 zł stay as written in
English. `engine/exact_figures.py` (new) hides every figure before the number rules of nl, pl, sv and tr can rewrite it.
fr, it, de and the others already kept figures. The mandatory prompt (rule 3) says the same and cancels the number,
currency and unit rewriting of the language prompts. The language files are unchanged.

**Dates** keep each language's format (the sheet allows an agreed format). Dutch numeric dates are now kept as written,
because only the separator was swapped (06/12/2026 became 06-12-2026, which reads as 6 December).

**Tests:** 4 new tests in `test_v37_mandatory_rules`. Expectations with rewritten figures were updated in test_pipeline,
test_v13, test_v17, test_v27, test_v31; goldens nl_digital and en_digital were re-recorded on purpose. The nl_scan and
it_scan goldens need Tesseract and still show the old state. The earlier failures listed in V37 are unchanged.

**Honest limits**
- An English reader may misread 650.000 TL or 1.234,56: the source notation is kept on purpose.
- Tax and currency words outside the figure (kronor, tkr, VAT) are still translated.
- No real AI translation was run yet.
