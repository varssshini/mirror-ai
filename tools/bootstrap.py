"""One-click start: checks components, finds a Tesseract, picks a free port, starts the app, opens the browser.
Run by start.bat inside the project's virtual environment. Prints plain-language messages for anything missing."""
import hashlib, importlib.util, os, pathlib, socket, subprocess, sys, threading, time, urllib.request, webbrowser

ROOT = pathlib.Path(__file__).resolve().parents[1]
NEEDED = {"fastapi": "fastapi", "uvicorn": "uvicorn", "multipart": "python-multipart", "pymupdf": "pymupdf",
          "cv2": "opencv-python-headless", "numpy": "numpy", "docx": "python-docx", "anthropic": "anthropic",
          "openai": "openai", "dotenv": "python-dotenv"}


def fail(msg: str, code: int = 1):
    print("\n[ERROR] " + msg)
    sys.exit(code)


def check_python():
    if sys.version_info < (3, 10):
        fail(f"Python 3.10 or newer is required (this is {sys.version.split()[0]}). Install it from python.org and tick 'Add python.exe to PATH'.")


def check_components():
    req = ROOT / "requirements.txt"
    stamp = pathlib.Path(sys.prefix) / "mirror_requirements.sha"
    digest = hashlib.sha256(req.read_bytes()).hexdigest()
    missing = [pkg for mod, pkg in NEEDED.items() if importlib.util.find_spec(mod) is None]
    if missing or not stamp.exists() or stamp.read_text().strip() != digest:
        print("Installing the required components (needed only the first time, about 2 minutes)...")
        rc = subprocess.call([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", str(req)])
        if rc:
            fail("The components could not be installed. Check the internet connection (or a proxy/firewall) and start again.")
        stamp.write_text(digest)


def check_ocr():
    sys.path.insert(0, str(ROOT / "backend"))
    data = [f for f in ("pol.traineddata", "eng.traineddata") if not (ROOT / "tessdata" / f).exists()]
    if data:
        print(f"[warning] Language data missing in the 'tessdata' folder: {', '.join(data)}. Polish OCR will not run.")
    try:
        from app.engine import pl_ocr
        exe, folder = pl_ocr.find_tesseract()
        print(f"OCR ready: {exe} (Polish + English data from {folder or 'the Tesseract installation'})")
    except Exception as e:  # noqa: BLE001
        print("[warning] " + str(e))
        print("          Digital PDFs and PDFs with a good text layer work without it.")


def free_port(start=8000):
    for port in range(start, start + 20):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    fail("No free port between 8000 and 8019. Close other programs and start again.")


def lan_ip():
    """The address other computers use to reach this one (no data is sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return "<this-computer's-IP>"


def open_when_ready(url):
    for _ in range(120):
        try:
            urllib.request.urlopen(url + "/api/health", timeout=1)
            webbrowser.open(url)
            return
        except Exception:  # noqa: BLE001
            time.sleep(0.5)


def main():
    check_python()
    check_components()
    check_ocr()
    port = free_port()
    url = f"http://localhost:{port}"
    print(f"\nMirror AI is starting at {url}  (close this window to stop it)")
    print(f"Other computers on the network open:  http://{lan_ip()}:{port}")
    if port != 8000:
        print(f"[warning] Port 8000 is in use, so port {port} is used. Close the program using 8000 and start again to get 8000.")
    print()
    sys.path.insert(0, str(ROOT / "backend"))
    threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
    import uvicorn
    # 0.0.0.0 = reachable from other computers on the network; set MIRROR_HOST=127.0.0.1 to use this computer only
    uvicorn.run("app.main:app", host=os.environ.get("MIRROR_HOST", "0.0.0.0"), port=port, log_level="warning")


if __name__ == "__main__":
    main()
