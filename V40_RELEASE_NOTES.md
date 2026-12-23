# Mirror AI V40 - subscript button

## What is new

A **subscript** button beside the superscript button, for every language:

- advanced editor (Dutch, Polish, Swedish, French, Turkish): select characters in a block, click **x₂**; click again to undo;
- plain editor (other languages): select characters in the text box, click **x₂ Subscript**; it adds `<sub>…</sub>`.

Clicking the other button on raised or lowered text switches it over. Saving, PDF and Word already supported subscript (V39).

## Tests

211 unit tests: 6 failures and 1 error, the same ones as on V38 and V39. Headless Chrome, both editors: apply, undo,
switch from superscript, save and reload; lowered in the PDF and subscript in Word; no page errors. Fake translator only.
