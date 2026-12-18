"""V21: right-click menu in the editor (Add block here, Edit / Delete block, Move, Resize).

Optional browser test: needs `pip install playwright`, Chrome (set CHROME_PATH if it is not in the usual place) and the
app running on http://localhost:8000 (start.bat). It creates a Layout-check job (no AI, no credits) and deletes it."""
import io, json, os, time, unittest, urllib.request, uuid

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

B = "http://localhost:8000"
CHROME = os.environ.get("CHROME_PATH", r"C:\Program Files\Google\Chrome\Application\chrome.exe")


def up():
    try:
        urllib.request.urlopen(B + "/api/health", timeout=2)
        return True
    except Exception:
        return False


def call(method, path, body=None, headers=None):
    req = urllib.request.Request(B + path, data=body, method=method, headers=headers or {})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def make_job():
    import pymupdf
    d = pymupdf.open()
    page = d.new_page(width=595, height=842)
    for i, t in enumerate(["AVTAL OM HYRA", "Hyresgästen betalar hyra varje månad.", "Hyresvärden ansvarar för underhåll."]):
        page.insert_text((60, 100 + 50 * i), t, fontsize=12, fontname="helv")
    pdf = d.tobytes()
    b = uuid.uuid4().hex
    out = io.BytesIO()
    for k, v in {"source_lang": "sv", "target_lang": "en", "provider": "none", "model": "", "outputs": "pdf,docx"}.items():
        out.write(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    out.write(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="t.pdf"\r\nContent-Type: application/pdf\r\n\r\n'.encode())
    out.write(pdf)
    out.write(f'\r\n--{b}--\r\n'.encode())
    jid = call("POST", "/api/jobs", out.getvalue(), {"Content-Type": f"multipart/form-data; boundary={b}"})["id"]
    for _ in range(90):
        if call("GET", f"/api/jobs/{jid}")["status"] == "done":
            return jid
        time.sleep(1)
    raise RuntimeError("job did not finish")


@unittest.skipUnless(sync_playwright and os.path.exists(CHROME) and up(),
                     "Optional: needs Playwright, Chrome and the app on localhost:8000")
class ContextMenu(unittest.TestCase):
    def test_right_click_menu(self):
        jid = make_job()
        try:
            with sync_playwright() as p:
                br = p.chromium.launch(executable_path=CHROME, headless=True)
                pg = br.new_page(viewport={"width": 1500, "height": 1000})
                errors = []
                pg.on("pageerror", lambda e: errors.append(str(e)))
                pg.goto(f"{B}/#/job/{jid}")
                pg.wait_for_selector(".rich-block", timeout=30000)
                menu_items = lambda: pg.locator(".rich-context-menu button").all_inner_texts()
                item = lambda text: pg.locator(".rich-context-menu button", has_text=text)

                n0 = pg.locator(".rich-block").count()
                self.assertGreaterEqual(n0, 3)

                # right-click on a block
                first = pg.locator(".rich-block").nth(1)
                first_id = first.get_attribute("data-id")
                first.click(button="right")
                items = menu_items()
                for want in ["Edit block", "Delete block", "Move block", "Resize block", "Add block here"]:
                    self.assertTrue(any(x.startswith(want) for x in items), f"{want} missing: {items}")
                for gone in ("Copy format", "Apply format"):                  # V22: format options removed from the page
                    self.assertNotIn(gone, items)
                for removed in ("#rich-family", "#rich-size", "#rich-spacing", "#rich-painter", "#rich-paste"):
                    self.assertEqual(pg.locator(removed).count(), 0, removed + " should be gone from the page")
                for removed in ("[data-align]", '[data-cmd="insertUnorderedList"]'):      # V24: alignment and list removed
                    self.assertEqual(pg.locator(removed).count(), 0, removed + " should be gone from the page")
                for shown in ('[data-cmd="bold"]', '[data-cmd="italic"]', '[data-cmd="underline"]', "#rich-color"):
                    self.assertTrue(pg.locator(shown).is_visible(), shown + " should stay")

                # Delete block
                item("Delete block").click()
                blk = pg.locator(f'.rich-block[data-id="{first_id}"]')
                self.assertTrue(blk.evaluate("e=>e.classList.contains('deleted')"))
                self.assertEqual(pg.locator(".rich-context-menu").count(), 0)

                # the menu's Deleted blocks entry opens the list; Restore brings the block back
                layer = pg.locator('[data-kind="translated"] .boxes')
                box = layer.bounding_box()
                layer.click(button="right", position={"x": box["width"] * 0.9, "y": box["height"] * 0.95})
                self.assertIn("Deleted blocks (1)", menu_items())
                item("Deleted blocks").click()
                pg.locator("#deleted-panel .deleted-restore").first.click()
                self.assertFalse(blk.evaluate("e=>e.classList.contains('deleted')"))

                # right-click on the empty page: Add block here, but nothing that needs a block
                layer.click(button="right", position={"x": box["width"] * 0.15, "y": box["height"] * 0.85})
                items = menu_items()
                self.assertIn("Add block here", items)
                self.assertNotIn("Delete block", items)
                item("Add block here").click()
                pg.wait_for_function("n => document.querySelectorAll('.rich-block').length > n", arg=n0, timeout=10000)
                added = pg.locator('.rich-block[data-id^="added-"]')
                self.assertEqual(added.count(), 1)
                geo = added.first.evaluate("e=>({l:parseFloat(e.style.left),t:parseFloat(e.style.top)})")
                self.assertTrue(abs(geo["l"] - 15) < 6 and abs(geo["t"] - 85) < 6, geo)   # where I right-clicked

                # Edit block puts the cursor in the block; Escape closes the menu
                added.first.click(button="right")
                item("Edit block").click()
                self.assertTrue(pg.evaluate("()=>document.activeElement?.classList.contains('rich-block')"))
                first.click(button="right")
                pg.keyboard.press("Escape")
                self.assertEqual(pg.locator(".rich-context-menu").count(), 0)
                self.assertEqual(errors, [])
                br.close()
        finally:
            call("DELETE", f"/api/jobs/{jid}")


if __name__ == "__main__":
    unittest.main()
