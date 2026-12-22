"""V35: the web page's own files (index.html, app.js, dutch-editor.js, styles.css...) are sent with
"Cache-Control: no-cache". The browser then asks on every page load whether the file changed (a tiny "304 Not
Modified" answer when it did not), so a corrected editor reaches every computer after a normal reload.

Without it, a browser kept the V32 editor for hours after V34 was installed (it guesses how long a file stays valid),
and "Block p8-28 cannot fit on this page" came back although the fix was already on the server."""
from fastapi.staticfiles import StaticFiles


class NoCacheStaticFiles(StaticFiles):
    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response
