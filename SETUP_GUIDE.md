# Mirror AI: setup guide

Mirror AI translates searchable PDFs, such as French leases, while keeping the original layout.
It produces a PDF, a Word file and a side-by-side review PDF.
It runs on your own computer, and you use it in your web browser.

## 1. What you need

| Requirement | Notes |
|---|---|
| Windows 10 or 11 | `start.bat` is for Windows. For macOS or Linux, see step 4. |
| Python 3.10 or newer (3.11 recommended) | Get it from https://www.python.org/downloads/. During installation, tick **"Add python.exe to PATH"**. |
| Internet connection | Needed the first time, to install the Python packages, and later for AI translation. |
| An AI API key (optional) | Claude, ChatGPT, Gemini or any OpenAI-compatible server. The **Layout check** mode works without a key. |

To check Python, open Command Prompt and run:
```
python --version
```

## 2. What is in this folder

```
Mirror_AI/
├── start.bat                  Double-click to install (first time) and run
├── stop.bat                   Double-click to stop the app
├── requirements.txt           Python packages that start.bat installs
├── .env.example               Template for API keys (copy it to .env)
├── README.md                  How the engine works, and the API
├── SETUP_GUIDE.md             This file
├── Mirror_AI_Knowledge_Document.docx   Full project explanation
├── backend/app/               Python FastAPI server
│   ├── main.py                Web server and API routes
│   ├── config.py              Settings, providers and keys (.env)
│   ├── jobs.py                Job queue, progress and edit/re-render
│   └── engine/                The translation pipeline
│       ├── analyze.py         Reads the layout (paragraphs, tables, fonts)
│       ├── protect.py         Protects numbers, dates and blanks from the AI
│       ├── translate.py       AI calls, validation, glossary and cache
│       ├── clean.py           Removes the original text from the page
│       ├── typeset.py         Writes the translation back into the same boxes
│       ├── docx_export.py     Word export
│       ├── model.py           Document data model
│       └── pipeline.py        Runs the steps in order
├── frontend/                  Web UI (index.html, app.js, styles.css)
├── samples/                   Two test leases (digital and scanned)
└── tools/make_samples.py      Regenerates the sample PDFs
```

These folders are created automatically on the first run, so they are not included:
- `.venv/` holds the installed Python packages.
- `storage/` holds uploaded jobs and the translation cache.
- `LOG/` holds run logs.
- `.env` holds your own API keys.

## 3. Install and run (Windows)

1. Unzip the folder anywhere, for example to your Desktop.
2. Double-click **`start.bat`**.
   - The first run creates `.venv` and installs the packages. This takes a few minutes.
   - Your browser then opens **http://localhost:8000**.
   - The black window closes by itself once the app runs. The app keeps running in the background.
   - Starting again while it runs just opens the browser.
   - To stop the app, double-click **`stop.bat`**. Shutting down Windows stops it too.
3. Later runs start in a few seconds.

If the browser opens before the server is ready, wait a moment and refresh the page.

## 4. Manual install (any OS)

Run these commands from inside the `Mirror_AI` folder.

**Windows:**
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --port 8000
```

**macOS or Linux:**
```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --app-dir backend --port 8000
```

Then open http://localhost:8000.

## 5. Add an AI key

You can add a key in either of two ways.

- **In the app (easiest):** click **AI keys**, choose a provider, paste your key and save. The key is stored in `.env`.
- **By hand:** copy `.env.example` to `.env` and fill in the provider you use, for example:
  ```
  GEMINI_API_KEY=your-key-here
  GEMINI_MODEL=gemini-flash-latest
  ```
  Restart the app after editing `.env`.

Where to get keys:
- Claude: https://console.anthropic.com
- OpenAI: https://platform.openai.com/api-keys
- Gemini: https://aistudio.google.com/apikey

## 6. First test (free)

1. In the app, choose **Layout check** as the provider. It makes no AI call and costs nothing.
2. Upload `samples/bail_habitation_digital.pdf`, then try `bail_habitation_scanned.pdf`.
3. Check that the output pages look like the originals.
4. Then choose an AI provider and translate for real.

**Scanned PDFs must already have an OCR text layer**, for example from ocrmypdf, Adobe Acrobat or iLovePDF.
A page without any text is reported and copied unchanged.

## 7. Troubleshooting

| Problem | Fix |
|---|---|
| "Setup failed. Make sure Python 3.10+ is installed" | Install Python with "Add to PATH" ticked, then delete the `.venv` folder and run `start.bat` again. |
| Port 8000 already in use | The app takes the next free port by itself. To get 8000 back, run `stop.bat`, close the other app and start again. |
| The app does not start | The window stays open and shows why. The same text is in `storage/server.log`. |
| Package install fails | Run `.venv\Scripts\python -m pip install --upgrade pip`, then `.venv\Scripts\pip install -r requirements.txt`. |
| "No readable text found" | The PDF has no OCR layer. Run OCR on it first. |
| Provider shows "no key" | Add the key under **AI keys**, or in `.env`, then run `stop.bat` and `start.bat`. |
| Want a clean start | Run `stop.bat`, then delete `storage/` and `LOG/`. They are recreated on the next run. |

## 8. Notes

- AI translation costs money per document on your own API account. Translations are cached, so running the same text again is free.
- Check translations of legal documents with a qualified person. The side-by-side review PDF is made for that.
- PyMuPDF is licensed AGPL-3.0. It is fine for internal use. For a public hosted service, check the license.
