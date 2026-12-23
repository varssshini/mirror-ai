# V37 - The client's mandatory translation rules, for every language

Source: `Translation check.xlsx` (2026-12-23): terminology, names, dates and numbers, legal meaning, grammar,
completeness, structure, consistency across documents, accuracy. General change on purpose: ALL languages.

**What is new**
1. `languages/common_rules.py` (new): the rulebook, added last to the prompt of every language pair, both directions,
   with priority over the other instructions. New languages get it automatically. No language file was changed for it.
2. `engine/rule_check.py` (new): checks every translated segment for a lost negation, shall/must turned into may/can,
   a company name not copied exactly, a locked term not used (into English), missing text, a repeated sentence.
   A finding is sent back to the AI once with the reason. What remains is flagged; the translation is kept.
   Negation and shall/may checks exist for en, fr, de, nl, sv, it, es, pl, tr. The other checks run for all languages
   (the length check skips zh, ja, ko, th).
3. Unclear source text: the AI returns `review_notes`; they appear as "Unclear source, please check" flags.
4. Terms chosen on earlier pages are stored, so a resumed or repeated job of the same file keeps them.
5. The job result shows one "Mandatory translation rules" warning with the number of segments and their pages.

**Checked:** new `test_v37_mandatory_rules` (10). The checker was run over real earlier translations in LOG
(1,913 segments, no AI cost). It found real rule breaks, e.g. "Behaviour Interactif Inc." written "Interactive".
`test_v27` now checks that the rulebook ends every prompt and that the language part before it is unchanged.
Failures that existed before V37 and are not caused by it: `test_lock_fr` (fr.py hash) and `test_v27` (fr prompt), from
French work in progress that is not part of this commit; `test_lock_nl_it` (nl_scan, it_scan), `test_v13` (4 watermark
tests), `test_v14_polish_advanced`.

**Honest limits**
- No real AI translation was run with the new rules yet.
- The checks are word patterns: they miss some errors and raise some false alarms. They do not replace a reviewer.
- Separators follow the target language ($12,500.00 is 12 500,00 USD in Swedish); value and decimals never change.
- Main lease and amendments are separate jobs. Give both the same word list to force the same terms.
- Stamps and handwriting that the layout step keeps as pictures or removes do not reach the AI; the rules cannot act
  on them. Behaviour there is unchanged.
- The prompt changed, so earlier cached translations are not reused: re-translating an old file is paid again.
