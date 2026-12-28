"""Doc Translation Studio - FastAPI backend.

Run from the project root:
    .venv/Scripts/python -m uvicorn app.main:app --app-dir backend --port 8000
then open http://localhost:8000
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional

import pymupdf

from .engine.glossary import read_file
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config
from .engine import pipeline
from .engine.protect import tags_balanced
from .engine.translate import LANGUAGES, list_models
from .jobs import get_store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = FastAPI(title="Doc Translation Studio", version="1.0.0")

OUTPUT_CHOICES = {"pdf", "docx", "review"}


def _job_or_404(job_id: str):
    job = get_store().get(job_id)
    if not job:
        raise HTTPException(404, "This translation no longer exists.")
    return job


# ------------------------------------------------------------------ meta & settings
@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/config")
def get_config():
    return {
        "languages": [{"code": k, "name": v} for k, v in LANGUAGES.items()],
        "providers": [config.provider_public(p) for p in config.PROVIDERS],
        "max_upload_mb": config.MAX_UPLOAD_MB,
    }


class ProviderSettings(BaseModel):
    api_key: Optional[str] = None
    model: Optional[str] = None
    base_url: Optional[str] = None


@app.put("/api/providers/{provider}")
def save_provider(provider: str, body: ProviderSettings):
    if provider not in config.PROVIDER_BY_ID or provider == "none":
        raise HTTPException(404, "Unknown provider")
    if body.api_key is not None and body.api_key and not re.fullmatch(r"[\x21-\x7e]{8,300}", body.api_key.strip()):
        raise HTTPException(400, "That doesn't look like an API key. Paste the key without spaces.")
    if body.base_url and not re.match(r"^https?://", body.base_url.strip()):
        raise HTTPException(400, "The base URL must start with http:// or https://")
    config.save_provider_settings(provider, body.api_key, body.model, body.base_url)
    return config.provider_public(config.PROVIDER_BY_ID[provider])


@app.get("/api/providers/{provider}/models")
def provider_models(provider: str):
    if provider not in config.PROVIDER_BY_ID:
        raise HTTPException(404, "Unknown provider")
    p = config.PROVIDER_BY_ID[provider]
    if provider == "none":
        return {"models": ["layout-check"], "live": False}
    if not config.configured(provider):
        return {"models": p["suggested"], "live": False}
    try:
        models = list_models(provider, config.api_key(provider), config.base_url(provider))
        return {"models": models or p["suggested"], "live": bool(models)}
    except Exception as e:  # noqa: BLE001
        from .engine.translate import _friendly
        return {"models": p["suggested"], "live": False, "error": _friendly(e)}


# ------------------------------------------------------------------ jobs
@app.post("/api/jobs")
async def create_job(
    file: UploadFile = File(...),
    source_lang: str = Form("auto"),
    target_lang: str = Form("en"),
    provider: str = Form("anthropic"),
    model: str = Form(""),
    outputs: str = Form("pdf,docx,review"),
    glossary: str = Form(""),
    glossary_file: Optional[UploadFile] = File(None),
    use_default_glossary: bool = Form(True),
    effort: str = Form("medium"),
):
    data = await file.read()
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"The file is larger than {config.MAX_UPLOAD_MB} MB.")
    if not data[:1024].lstrip().startswith(b"%PDF"):
        raise HTTPException(400, "This file isn't a PDF. Upload a .pdf file.")
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
        if doc.needs_pass:
            raise HTTPException(400, "This PDF is password-protected. Remove the password and upload it again.")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400, "This PDF can't be opened. It may be damaged.")
    if provider not in config.PROVIDER_BY_ID:
        raise HTTPException(400, "Unknown AI provider.")
    if not config.configured(provider):
        raise HTTPException(400, f"Add your {config.PROVIDER_BY_ID[provider]['label']} API key in Settings first.")
    if target_lang not in LANGUAGES or target_lang == "auto" or source_lang not in LANGUAGES:
        raise HTTPException(400, "Choose a valid language.")
    outs = [o for o in outputs.split(",") if o in OUTPUT_CHOICES] or ["pdf"]
    if "pdf" not in outs:
        outs.insert(0, "pdf")
    model = model.strip() or config.default_model(provider)
    if not model:
        raise HTTPException(400, "Choose a model.")
    if provider == "local":
        from .engine.local_llm import unsupported
        problem = unsupported(model, source_lang, target_lang)
        if problem:
            raise HTTPException(400, problem)
    file_terms = ""
    if glossary_file and glossary_file.filename:
        raw = await glossary_file.read()
        try:
            if len(raw) > 5 * 1024 * 1024:
                raise ValueError("The word list must be under 5 MB.")
            pairs = read_file(raw, glossary_file.filename)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "Could not read the word list file.")
        if not pairs:
            raise HTTPException(400, "No word pairs found. Use two columns, or one 'source = translation' per line.")
        file_terms = "".join(f"{a} => {b}\n" for a, b in pairs)
    job = get_store().create(
        data, Path(file.filename or "document.pdf").name, source_lang=source_lang, target_lang=target_lang,
        provider=provider, model=model, outputs=outs, glossary_text=file_terms + glossary[:20000],  # typed terms win
        use_default_glossary=use_default_glossary, effort=effort if effort in ("low", "medium", "high") else "medium",
    )
    job.pages = doc.page_count
    return job.public()


@app.get("/api/jobs")
def list_jobs():
    """For the list and its refresh every few seconds: without the warnings, which only the page of one job shows."""
    return [{k: v for k, v in j.public().items() if k != "warnings"} for j in get_store().list()]


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    return _job_or_404(job_id).public()


@app.post("/api/jobs/{job_id}/budget/{action}")
def budget_decision(job_id: str, action: str):
    if action not in ("continue", "pause", "stop"):
        raise HTTPException(404, "Unknown choice")
    if not get_store().decide(job_id, action):
        raise HTTPException(409, "This translation is not waiting for a decision.")
    return {"ok": True}


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str):
    if not get_store().delete(job_id):
        raise HTTPException(404, "This translation no longer exists.")
    return {"deleted": job_id}


DOWNLOAD_NAMES = {"pdf": ("out/translated.pdf", "application/pdf", ".pdf"),
                  "docx": ("out/translated.docx",
                           "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
                  "review": ("out/review.pdf", "application/pdf", "_side-by-side.pdf"),
                  "report": ("out/qa_report.html", "text/html", "_qa-report.html"),
                  "original": ("input.pdf", "application/pdf", ".pdf")}


@app.get("/api/jobs/{job_id}/download/{kind}")
def download(job_id: str, kind: str, inline: bool = False):
    job = _job_or_404(job_id)
    if kind not in DOWNLOAD_NAMES:
        raise HTTPException(404, "Unknown file")
    rel, mime, suffix = DOWNLOAD_NAMES[kind]
    path = job.dir / rel
    if not path.exists():
        raise HTTPException(404, "This file hasn't been generated for this translation.")
    if kind != "original" and (job.status == "running" or kind in job.building):
        raise HTTPException(409, "Your changes are being put into this file. Try again in a few seconds.")
    if kind != "original" and (job.dir / "model.json").exists():
        from .languages.features import advanced as direction
        model = pipeline.load_model(job.dir / "model.json")
        if direction(model.source_lang, model.target_lang):
            from .engine.editor_draft import read
            draft = read(job.dir, model)
            if draft and draft.get("pending_export", False):
                raise HTTPException(409, "Saved edits have not been exported. Open this job in History and apply changes before downloading.")
    stem = Path(job.filename).stem
    name = f"{stem}{suffix}" if kind == "original" else f"{stem}_{job.target_lang}{suffix}"
    return FileResponse(path, media_type=mime, filename=name,
                        content_disposition_type="inline" if inline else "attachment")


@app.get("/api/jobs/{job_id}/pages/{kind}/{n}.jpg")
def page_preview(job_id: str, kind: str, n: int, w: int = 900):
    job = _job_or_404(job_id)
    src = job.dir / ("input.pdf" if kind == "original" else "editor.pdf" if kind == "editor" else "out/translated.pdf")
    if kind not in ("original", "translated", "editor") or not src.exists():
        raise HTTPException(404, "Preview not available")
    w = max(200, min(w, 2000))
    cache = job.dir / "previews" / f"{kind}-{n}-{w}.jpg"
    if not cache.exists():
        with pymupdf.open(src) as doc:                   # closed at once: Windows cannot replace a file that is open
            if not 0 <= n < doc.page_count:
                raise HTTPException(404, "No such page")
            page = doc[n]
            zoom = w / page.rect.width
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        cache.parent.mkdir(exist_ok=True)
        cache.write_bytes(pix.tobytes("jpeg", jpg_quality=86))
    return FileResponse(cache, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})


@app.get("/api/jobs/{job_id}/segments")
def segments(job_id: str):
    job = _job_or_404(job_id)
    path = job.dir / "model.json"
    if not path.exists():
        raise HTTPException(409, "Segments are available once the translation has finished.")
    model = pipeline.load_model(path)
    out = []
    from .languages.features import advanced, editor_page
    dutch = advanced(model.source_lang, model.target_lang)
    initial_path = job.dir / "initial_model.json"
    originals = {p.id:p for p in pipeline.load_model(initial_path).paragraphs()} if dutch and initial_path.exists() else {}
    for pm in model.pages:
        for p in pm.paragraphs:
            out.append({
                "id": p.id, "page": pm.number, "bbox": p.bbox, "page_size": [pm.width, pm.height],
                "source": p.source, "target": p.target if p.translate else None, "translate": p.translate,
                "flags": p.flags, "fit": p.fit, "edited": p.edited, "cell": p.cell is not None,
                "rich": p.rich, "size": p.size, "family": p.family, "color": p.color, "bold": p.bold, "italic": p.italic,
                "align": p.align, "avail": p.avail, "pitch": p.pitch,
                "dutch": dutch, "added": p.id.startswith("added-"),
                **({"protected": editor_page(model, pm).protected} if dutch else {}),
                **({"initial_segment": {"target": old.target if old.translate else None, "source": old.source,
                    "bbox": old.bbox, "page_size": [pm.width, pm.height], "fit": old.fit,
                    "size": old.size, "family": old.family, "align": old.align, "color": old.color, "pitch": old.pitch,
                    "bold": old.bold, "italic": old.italic}} if (old := originals.get(p.id)) is not None else {}),
            })
    return out


@app.get("/api/jobs/{job_id}/draft")
def get_draft(job_id: str):
    from .engine.editor_draft import read
    job = _job_or_404(job_id)
    try:
        return read(job.dir, pipeline.load_model(job.dir / "model.json"))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.put("/api/jobs/{job_id}/draft")
def save_draft(job_id: str, body: dict):
    from .engine.editor_draft import write
    job = _job_or_404(job_id)
    try:
        result = write(job.dir, pipeline.load_model(job.dir / "model.json"), body)
        return {"saved_at": result["saved_at"]}
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc


class Edit(BaseModel):
    id: str
    target: str
    rich: Optional[dict] = None
    reset: bool = False
    accept_warnings: bool = False


class EditBody(BaseModel):
    edits: list[Edit]


class AddBlock(BaseModel):
    page: int
    x: float = 0.1          # where the new block's top-left corner goes, as a fraction of the page width
    y: float = 0.1          # ... and of the page height
    text: str = "New text"


@app.post("/api/jobs/{job_id}/segments")
def add_segment(job_id: str, body: AddBlock):
    """Add a new text block to a page. It appears as a regular segment; apply the edits to render it."""
    job = _job_or_404(job_id)
    if job.status == "running":
        raise HTTPException(409, "This translation is still running. Add blocks once it has finished.")
    if not (job.dir / "model.json").exists():
        raise HTTPException(409, "Nothing to edit yet.")
    try:
        new_id = get_store().add_block(job, body.page, body.x, body.y, body.text)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return next(s for s in segments(job_id) if s["id"] == new_id)


@app.patch("/api/jobs/{job_id}/segments")
def edit_segments(job_id: str, body: EditBody):
    job = _job_or_404(job_id)
    if job.status == "running":
        raise HTTPException(409, "This translation is still running. Edit it once it has finished.")
    if not (job.dir / "model.json").exists():
        raise HTTPException(409, "Nothing to edit yet.")
    for e in body.edits:
        if e.rich is None and not e.reset and not tags_balanced(e.target):
            raise HTTPException(400, f"Segment {e.id}: every <b>, <i>, <sup> or <sub> needs a matching closing tag.")
    try:
        return get_store().rerender(job, [e.model_dump() for e in body.edits]).public()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.exception_handler(HTTPException)
async def http_error(_, exc: HTTPException):
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


# ------------------------------------------------------------------ frontend
if config.FRONTEND_DIR.exists():
    from .static_nocache import NoCacheStaticFiles      # V35: browsers re-check the page files on every load
    app.mount("/", NoCacheStaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
