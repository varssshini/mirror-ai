# Mirror AI V61 - no black window while the app runs

Starting and stopping only. Translation, languages and the pages of the app are not touched.

- start.bat shows its window only while it prepares and starts the app, then the window closes by itself. The app runs on in
  the background and the browser opens as before.
- New: stop.bat stops the app. A translation still running is stopped too, as it was when the window was closed.
- Starting again while the app runs opens the browser instead of starting a second app.
- If the app cannot start, the window stays open and shows why. What the app prints goes to storage/server.log.
- Tesseract, which the app starts for scans, opens no window either.

## Tests
- tests/test_v61_no_window.py: start, second start, stop and a failed start, in a copy of the app.
- The real start.bat and stop.bat in a copy: the window closed after about 5 seconds, the app answered, stop.bat ended it.
- The translation tests were not run again: no file under backend/ or frontend/ changed.

## Limits
- The window is still seen for a few seconds at the start, and for some minutes at the very first start (installation).
- The app started with an older version still has its window. Close that window once, then start again.
