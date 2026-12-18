# Mirror AI V13

V13 is built on the **V11 you sent (Mirror_AI_V11_CORRECTED)**, whose translation you confirmed works well.
V12's translation changes were taken out of the translation path; what V12 added on top is re-attached in a way that
cannot degrade it.

## What changed compared with V11

| Area | V13 |
|---|---|
| Translation path | **Identical to V11** (same protection of numbers, same validation, same layout engine, same prompt). |
| Polish rules | Your PL→EN and EN→PL rules are added to the prompt. Dates, amounts and areas are converted by rule (87,35 m² → 87.35 m², 350,00 zł → PLN 350.00). A converted-value problem falls back to V11's own protection. |
| Super- and subscripts | NEW. See below. |
| Watermark removal | NEW in the application. Runs on every job **except Italian and Dutch**. The uploaded file is never modified. See below. |

## Why V12 translated worse, and what was done about it

V12 had four changes that could hurt a translation, all on the Polish path. In V13:

1. **Strict validation that swapped a translation back to the Polish source** when the digit check failed (for example "8th Division", or a number written in words). Now the check is advisory: the translation is kept and the segment is flagged "Check: …".
2. **Re-reading scans with new OCR and replacing the text layer.** Now off by default (set `MIRROR_PL_REREAD=1` to enable). The text layer of your file is translated, as in V11.
3. **A new collision planner for placing translated text.** Now off by default (`MIRROR_PL_LAYOUT=1` to enable). V11 layout is used.
4. **Prompt caching and a different validator hook in `translate.py`.** Removed; V11's validator is used.

I could not run a live AI translation here (no API access), so this was verified with an offline provider and by comparing the code paths with V11, not by comparing real model output.

## Super- and subscripts

* Raised or lowered glyphs that are also smaller than the text around them (m², CO₂, H₂O, footnote marks, 10th) are read from the PDF as `<sup>…</sup>` / `<sub>…</sub>`.
  Text on the same baseline is never treated as a script, so small print and captions are not affected.
* The model is told to keep the tags on the same word or number (this line is not added to Italian or Dutch prompts).
* The PDF output draws them at 62 % of the text size, raised 36 % (superscript) or lowered 14 % (subscript). Width is measured with the smaller size, so line breaks are correct.
* The Word export writes real superscript and subscript runs.
* `87,35 m<sup>2</sup>` is recognised as an area by the Polish rules.
* Italian and Dutch jobs do not get tags (the switch is off for them).
* Limit: on **scanned** pages the OCR layer has no raised glyphs, so `m2` read from a scan stays `m2` except in Polish, where the area rule fixes the unit. In the basic editor the tags show as text (`m<sup>2</sup>`).

## Watermark removal in the application

Runs automatically before analysis; the cleaned working copy is used for the translated output. A message in the job report says what was removed.

* Digital PDFs: watermark text, images and shared overlays are deleted from the page content.
* Scanned PDFs: histogram-tone watermarks, and thin slanted line-of-text watermarks (like "Confidential 30-Apr-2018 …") are lightened away; OCR words that only read the watermark are removed.
* Layered scans (MRC): a watermark glyph that the scanner stored in the 1-bit text layer is removed only if it lies on the watermark line, stands alone, is larger than the document's own letters, and no OCR word of two or more characters reads it.
* `WATERMARK_LANGS=pl,fr` limits it to listed languages; `WATERMARK_LANGS=all` also includes Italian and Dutch.
* Known limit: watermark strokes that touch printed letters cannot be separated from them without damaging the text, and remain (on your sample page: two small spots near "nr" and "nej:b").

## Not changed
Italian and Dutch files are byte-identical to V11. The editor, handwriting removal and layout lock are untouched. API limits stay at 40 segments / 5,000 characters / 3 contexts.

## Not done / not verified
* No live AI translation (no API access in this environment).
* `start.bat` has not been run on Windows. Tesseract for Windows cannot be bundled; the optional Polish re-read needs it.
* Handwriting removal and the advanced editor are still Dutch-only.
