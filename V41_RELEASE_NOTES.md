# Mirror AI V41 - faster "Apply changes" on scanned documents

## What was slow

After an edit on a scanned page, Apply erased the original text again from every page of the document
(about 5 seconds per scanned page).

## What is new

Only pages where the text to erase has changed are cleaned again. The others are copied, without re-encoding, from the
last cleaned file. Correcting an already translated block usually cleans no page at all. Applies to every language.

## Tests

On a copy of a 16-page scanned Turkish lease (15 scanned pages), through the real Apply code:

| edit | before | now | cleaned pages |
|---|---|---|---|
| correct a translated block | about 82 s | 6.0 s | 0 of 16 |
| edit a block that was still the scan's own text | about 82 s | 8.6 s | 1 of 16 |
| reset a block | about 82 s | 5.9 s | 0 of 16 |

("before" is the sum of the separately timed steps.) In all three cases the cleaned pages and the translated PDF were
pixel-identical (compared at 60 dpi) to the V40 method. 214 unit tests: 6 failures and 1 error, the same ones as on V38.

## Honest limits

- The remaining seconds are mostly building the Word file and the PDFs, which are still rebuilt in full.
- The first translation is not faster; only Apply changes.
