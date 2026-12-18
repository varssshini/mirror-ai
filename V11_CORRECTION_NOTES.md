# Mirror AI V11 - correction round (Dutch)

Scope: Dutch-English only. Italian, translation prompts, segment limits, batching, context and retry code are byte-identical to the uploaded V11 (see V11_CORRECTION_TEST_RESULTS.txt).

## What changed
| # | Requirement | Change | Files |
|---|---|---|---|
| 3 | Handwriting removal, any ink colour | New colour-agnostic detector for scanned pages: ink minus printed OCR words, rules, protected letterhead and coloured fills, grouped into marks and classified by pen geometry (thin/uniform/winding strokes) or chromatic pen ink. Stamps, closed outlines, logos, straight rules are kept. OCR that merely misread initials ("Ag", "LL") is retired as a deleted, restorable block and never translated. Digital pages: ink annotations, freehand vector scribbles and small signature images in signing zones are removed. Uncertain marks are kept and reported. | engine/handwriting.py (new), dutch_scan.form_ink, layout_regions.refine, clean.make_clean, pipeline |
| 4 | Text inside images/diagrams | Digital pages: pictures are OCR'd, the words become normal translatable blocks, their pixels are inpainted under the words only, and the translation is typeset in place. Without Tesseract+nld the page is left unchanged and a review note says so. | engine/image_text.py (new), clean.make_clean, pipeline, layout_regions |
| 5 | Delete / Restore Block | A deleted block leaves no visible content in the preview. Dedicated **Restore block** button, plus a **Deleted blocks (n)** list (show location / Restore). Restore returns the previous text, formatting, position and size. Undo/Redo cover both. Deleted state is saved with the draft and survives History / restart. | frontend/dutch-editor.js, styles.css |

Requirements 1, 2, 6 and 7 already existed in V11 (layout lock, letterhead protection, draft saving, export with warning acceptance) and were left as they are.

## Verification status - read this
Run and passing in the build sandbox: synthetic handwriting tests, picture-OCR/erase tests with real Tesseract, and real-Chromium editor tests (delete, undo/redo, restore, reopen from saved draft).

NOT run: anything that needs PyMuPDF (the sandbox could not install it): the existing 31 V11 tests, the end-to-end runs on samples/*.pdf, PDF export, and digital-page paths in handwriting.clean_digital_page and image_text.add_image_paragraphs/erase_image_text. These are written defensively (failures are logged and the page is left as before) but are unverified. Run `python -m unittest discover tests` on your machine before relying on them, and check the sample PDFs by eye.

Known limits: black handwriting that overlaps printed words is not separated; a handwritten mark that is classed "uncertain" is kept and listed in the review notes; the stroke thresholds were tuned on synthetic scans, not real Dutch scans.
