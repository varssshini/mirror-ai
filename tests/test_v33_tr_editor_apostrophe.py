"""V33: in a Turkish job, restoring "Save My Progress" must not turn untouched blocks into edits.

The server stores an apostrophe as &#x27;, the browser writes &#39;. Before V33 every block holding an apostrophe looked
edited after a reload and was re-sent on "Apply changes"; a 1 pt wide stray mark (block p8-28 of the Istanbul lease)
then failed with "cannot fit on this page without losing text". V33 fixed Turkish; V34 every editor language (asked).

Runs the real frontend/dutch-editor.js in headless Chrome or Edge (set CHROME_PATH to choose one)."""
import json, os, pathlib, re, shutil, subprocess, sys, tempfile, unittest
import html as htmllib

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
CANDIDATES = [os.environ.get("CHROME_PATH", ""), r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "/usr/bin/chromium", "/usr/bin/google-chrome"]
BROWSER = next((c for c in CANDIDATES if c and os.path.exists(c)), None)


def segment(i, source, target, box):
    fit = {"box": box, "size": 10, "spacing": 1.15, "indent": 0}
    return {"id": f"s{i}", "page": 0, "bbox": box, "page_size": [600, 845], "source": source, "target": target,
            "size": 10, "family": "serif", "color": 0, "align": "left", "flags": [], "protected": [], "fit": fit}


def server_rich(box, html):
    """A draft block as the server's sanitizer returns it after "Save My Progress" (apostrophe as &#x27;)."""
    return {"html": html, "box": box, "size": 10, "spacing": 1.15, "indent": 0, "family": "serif", "align": "left",
            "color": 0, "bold": False, "italic": False, "deleted": False}


def run_editor(source_lang, target_lang):
    """Open a saved draft whose blocks are all untouched, click Apply changes, return the ids sent to the server."""
    normal, tiny = [60, 100, 540, 130], [59.05, 818.78, 60.03, 828.43]
    segs = [segment(0, "Kiracı'nın depozitosu", "The Tenant's deposit", normal), segment(1, "'", None, tiny)]
    draft = {"current": [["s0", server_rich(normal, "The Tenant&#x27;s deposit")], ["s1", server_rich(tiny, "&#x27;")]],
             "undo": [], "redo": [], "pending_export": True}
    job = {"id": "t", "source_lang": source_lang, "target_lang": target_lang, "files": {"pdf": "translated.pdf"}}
    page_html = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
    proof = page_html.split('<div class="proof" id="proof" hidden>')[1].split("</section>")[0]
    helpers = "\n".join(l for l in (ROOT / "frontend/app.js").read_text(encoding="utf-8").splitlines()
                        if l.startswith(("const esc =", "const richText =")))
    editor = (ROOT / "frontend/dutch-editor.js").read_text(encoding="utf-8").replace("export function", "function", 1)
    data = json.dumps({"segments": segs, "job": job, "draft": draft}).replace("</", "<\\/")
    script = f"""const DATA={data};
{helpers}
{editor}
const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>[...r.querySelectorAll(s)];
const sent={{patch:null}}, errors=[]; window.onerror=m=>errors.push(String(m)); window.confirm=()=>true;
const view={{segments:DATA.segments,page:0,pages:1,job:DATA.job,draft:DATA.draft}};
const showPage=(v,n)=>{{v.page=n;for(const f of $$('.sheet-frame')){{f.style.height='845px';f.style.width='600px';}}v.richEditor.paint();}};
const api=async(path,opts)=>{{if(opts?.method==='PATCH'){{sent.patch=JSON.parse(opts.body).edits;return {{}};}}
  if(opts?.method==='PUT')return {{}}; if(path.endsWith('/segments'))return DATA.segments; return {{...DATA.job,status:'done'}};}};
try{{attachDutch(view,{{$,$$,esc,api,toast:(m,bad)=>{{if(bad)errors.push(m);}},showPage,richText}});showPage(view,0);}}catch(e){{errors.push(e.message);}}
(async()=>{{await new Promise(r=>setTimeout(r,200));$('#save-edits').click();await new Promise(r=>setTimeout(r,1500));
  $('#result').textContent=JSON.stringify({{sent:(sent.patch||[]).map(e=>e.id),errors}});}})();"""
    doc = (f'<!DOCTYPE html><html><head><meta charset="utf-8"></head><body><div class="proof" id="proof">{proof}'
           f'<pre id="result">pending</pre><script>{script}</script></body></html>')
    tmp = pathlib.Path(tempfile.mkdtemp())
    try:
        (tmp / "editor.html").write_text(doc, encoding="utf-8")
        out = subprocess.run([BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", "--no-sandbox",
                              f"--user-data-dir={tmp / 'profile'}", "--virtual-time-budget=6000", "--dump-dom",
                              (tmp / "editor.html").as_uri()], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=90).stdout
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    match = re.search(r'<pre id="result">([^<]*)', out)
    if not match or match.group(1) == "pending":
        raise AssertionError("the editor did not finish in the browser: " + out[-500:])
    return json.loads(htmllib.unescape(match.group(1)))


@unittest.skipUnless(BROWSER, "Chrome, Edge or Chromium not found (set CHROME_PATH)")
class TurkishEditorApostrophe(unittest.TestCase):
    def test_turkish_draft_sends_no_untouched_blocks(self):
        for pair in (("tr", "en"), ("en", "tr")):
            result = run_editor(*pair)
            self.assertFalse(result["errors"], result["errors"])
            self.assertEqual(result["sent"], [], f"{pair}: untouched blocks were re-sent as edits")

    def test_every_editor_language_sends_no_untouched_blocks(self):
        """V34: the user asked for the fix in all languages (V33 had it for Turkish only and kept the others as in V32)."""
        from app.languages.features import ADVANCED
        self.assertEqual(ADVANCED, {"nl", "pl", "sv", "fr", "tr", "ru"}, "editor languages changed: update this test")
        for code in sorted(ADVANCED):
            for pair in ((code, "en"), ("en", code)):
                result = run_editor(*pair)
                self.assertFalse(result["errors"], result["errors"])
                self.assertEqual(result["sent"], [], f"{pair}: untouched blocks were re-sent as edits")


if __name__ == "__main__":
    unittest.main(verbosity=2)
