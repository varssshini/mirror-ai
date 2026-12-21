# V32 - Document fixes for Swedish, French and Turkish (Part B)

Gated on sv / fr / tr (`doc_fixes.enabled`). Dutch, Italian and Polish never reach the new code. No byte-locked file,
prompt, batching, segment limit, context or retry logic was changed. New code is in `engine/doc_fixes.py` and
`engine/stamps.py`; `pipeline.py` only calls it.

* B1 sentence groups (`all_or_nothing`): blocks that continue each other (next starts in lower case, or the line has
  no closing punctuation and the next starts at the same left edge) are translated as a whole or kept as a whole in
  the original language; a mixed group is kept, flagged, and its translation stays in the editor. The sv/fr/tr gate
  of sv_layout.prepare / shrink_to_fit already included tr (V27).
* B2 stamps (`stamps.py`): coloured ink regions with a ring or rectangle outline, and black round/oval stamps, go to
  `pm.protected`: not translated, not erased, pixels copied back from the original. Blocks that only touch a stamp
  stay in the original and are reported. NOT covered: freehand signatures (the existing handwriting remover still
  decides, as the French and Polish locks require) and black rectangular stamps (cannot be told from table cells).
* B3 print artifacts (`print_artifacts`): in the top/bottom 7 % band, lines with a URL (imap://, http, www), a
  date+time, a page counter (1/13) or a file name, and everything on the same row, are left untouched.
* B4 erase margin (`erase_margin`): the scan cleaner gets line boxes 4 px wider left and right (at 300 dpi) on a copy
  of the model; layout and typesetting keep the original boxes.
* B5 repeated text (`unify_repeats`): text on >= 40 % of pages, read differently by OCR, gets one form (the most
  frequent after removing spaces/punctuation, its cleanest spelling; without any repeat: the cleanest form whose words
  most copies share, only if most copies carry the same digits). Page counters never qualify. Prompt and batching
  unchanged; identical text is translated once by the existing de-duplication.
* B6 IBAN (`repair_ibans`): S->5, O->0, I/l->1 in digit positions, mod-97 check; failures are flagged and left.
* B7 warnings (`review_warnings`): every block kept in the original and every repaired or doubtful number is in the
  job's warning list with its page.

Checked on the stored Istanbul job (16 scanned pages) with a stand-in translator: see the report in the conversation.
Tests: `test_v32_doc_fixes` (17). Full suite: same 7 known failures as before, none new.
