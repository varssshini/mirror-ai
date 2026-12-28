"""One-click start: checks components, finds a Tesseract, picks a free port, starts the app, opens the browser.
Run by start.bat inside the project's virtual environment. Prints plain-language messages for anything missing.

V61: the app runs without a window. This program starts it in the background (--serve), waits until it answers and ends,
so the window of start.bat closes. stop.bat (--stop) ends the app. What the app prints goes to storage/server.log."""
import hashlib, importlib.util, json, os, pathlib, socket, subprocess, sys, threading, time, traceback, urllib.request, webbrowser

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATE = ROOT / "storage" / "server.json"             # the port of the running app
STOP = ROOT / "storage" / "server.stop"              # asks the running app to end
LOGFILE = ROOT / "storage" / "server.log"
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


def alive(port) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
            return json.load(r) == {"ok": True}
    except (OSError, ValueError):
        return False


def running():
    """The port of this folder's app when it is running, else None."""
    try:
        port = int(json.loads(STATE.read_text())["port"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return port if alive(port) else None


def serve(port: int):
    """The app itself, in the background."""
    sys.path.insert(0, str(ROOT / "backend"))
    import uvicorn
    # 0.0.0.0 = reachable from other computers on the network; set MIRROR_HOST=127.0.0.1 to use this computer only
    server = uvicorn.Server(uvicorn.Config("app.main:app", host=os.environ.get("MIRROR_HOST", "0.0.0.0"), port=port,
                                           log_level="warning", timeout_graceful_shutdown=3))

    def watch():
        while not STOP.exists():
            time.sleep(0.5)
        server.should_exit = True

    threading.Thread(target=watch, daemon=True).start()
    try:
        server.run()
    except Exception:  # noqa: BLE001
        traceback.print_exc()                            # os._exit below would swallow it
    finally:
        STATE.unlink(missing_ok=True)
        STOP.unlink(missing_ok=True)
        sys.stdout.flush()
        os._exit(0 if server.started else 1)             # a translation still running ends too, as when the window was closed


def start_hidden(port: int) -> subprocess.Popen:
    """CREATE_NO_WINDOW gives the app a console nobody sees; Tesseract, started by the app, shares it and opens no window."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
    with open(LOGFILE, "wb") as log:
        return subprocess.Popen([sys.executable, str(pathlib.Path(__file__).resolve()), "--serve", str(port)], cwd=ROOT, env=env,
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def stop():
    port = running()
    if port is None:
        print("Mirror AI is not running.")
        return
    STOP.touch()
    for _ in range(60):
        if not STATE.exists() and not alive(port):
            print("Mirror AI has stopped.")
            return
        time.sleep(0.5)
    fail("Mirror AI did not stop. Restart the computer, or end python.exe in the Task Manager.")


def show(url: str):
    if not os.environ.get("MIRROR_NO_BROWSER"):
        webbrowser.open(url)


def main():
    port = running()
    if port:
        print("Mirror AI is already running.")
        show(f"http://localhost:{port}")
        return
    check_python()
    check_components()
    check_ocr()
    port = free_port()
    url = f"http://localhost:{port}"
    print(f"\nMirror AI is starting at {url}  (this window closes by itself; stop.bat stops the app)")
    print(f"Other computers on the network open:  http://{lan_ip()}:{port}")
    if port != 8000:
        print(f"[warning] Port 8000 is in use, so port {port} is used. Close the program using 8000 and start again to get 8000.")
    STATE.parent.mkdir(exist_ok=True)
    STOP.unlink(missing_ok=True)
    app = start_hidden(port)
    for _ in range(240):
        if app.poll() is not None:
            break
        if alive(port):
            STATE.write_text(json.dumps({"port": port}))
            show(url)
            return
        time.sleep(0.5)
    app.kill()
    print("\n" + "\n".join(LOGFILE.read_text(encoding="utf-8", errors="replace").splitlines()[-15:]))
    fail(f"Mirror AI could not start. The messages above are also in {LOGFILE}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve"]:
        serve(int(sys.argv[2]))
    elif sys.argv[1:] == ["--stop"]:
        stop()
    else:
        main()
