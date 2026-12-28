"""Background job queue with on-disk persistence (storage/jobs/<id>/job.json)."""
from __future__ import annotations

import json
import logging
import re
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import config
from .engine import pipeline
from .engine.budget import BudgetGate, Stopped
from .engine.translate import Settings, _friendly

log = logging.getLogger("jobs")


@dataclass
class Job:
    id: str
    filename: str
    created: float
    source_lang: str
    target_lang: str
    provider: str
    model: str
    outputs: list[str]
    glossary_text: str = ""
    use_default_glossary: bool = True
    effort: str = "medium"
    status: str = "queued"          # queued | running | done | error
    stage: str = "queued"
    progress: float = 0.0
    message: str = "Waiting to start"
    error: str = ""
    files: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    pages: int = 0
    updated: float = 0.0
    edited: int = 0
    log_dir: str = ""
    budget: dict = field(default_factory=dict)
    usage: dict = field(default_factory=dict)
    building: list = field(default_factory=list)   # files still being brought up to date after an edit (V45)

    @property
    def dir(self) -> Path:
        return config.JOBS_DIR / self.id

    def public(self) -> dict:
        d = asdict(self)
        d.pop("glossary_text", None)
        return d


_DAILY_EVENTS = ("JOB ", "DONE", "WARNING", "FAILED", "STOPPED", "BUDGET", "EDIT", "ADD ")


def daily_log(job: "Job", text: str) -> None:
    """One line per event in LOG/daily/YYYY-MM-DD.log (a new file every day), each with date and time.
    Progress ('STAGE ...') lines stay in the per-job log only."""
    if not text.startswith(_DAILY_EVENTS):
        return
    now = datetime.now()
    first = text.splitlines()[0]
    if text.startswith("JOB "):      # JOB <id> + file / languages / provider / model on one line
        info = {k.strip(): v.strip() for k, _, v in (ln.partition(":") for ln in text.splitlines()[1:8]) if v}
        first = (f"{first} | {info.get('file', '')} | {info.get('languages', '')} | "
                 f"{info.get('provider', '')} {info.get('model', '')}").strip()
    else:
        first = f"JOB {job.id} | {job.filename} | {first}"
    try:
        folder = config.LOGS_DIR / "daily"
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / f"{now.strftime('%Y-%m-%d')}.log", "a", encoding="utf-8") as f:
            f.write(f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] {first}\n")
    except OSError:
        log.exception("could not write daily log")


def job_log(job: "Job", text: str) -> None:
    """Append a timestamped line to LOG/<job>/00_job.txt, and key events to the daily log."""
    if not job.log_dir:
        return
    try:
        Path(job.log_dir).mkdir(parents=True, exist_ok=True)
        with open(Path(job.log_dir) / "00_job.txt", "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
    except OSError:
        log.exception("could not write job log")
    daily_log(job, text)


def swap(new: Path, old: Path) -> None:
    """Replace a file; Windows refuses for a moment while somebody is still downloading the old one."""
    for left in range(40, -1, -1):
        try:
            new.replace(old)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(0.25)


class JobStore:
    def __init__(self):
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()
        self.gates: dict[str, BudgetGate] = {}
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="job")
        self.edit_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="edit")   # edits never wait for a translation
        self.extra_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="extra")  # Word and side-by-side
        self.version: dict[str, int] = {}                  # counts the edits of a job; older exports are dropped
        self.commit = threading.Lock()
        self._load()

    def _load(self):
        for d in sorted(config.JOBS_DIR.glob("*/job.json")):
            try:
                data = json.loads(d.read_text(encoding="utf-8"))
                job = Job(**{k: v for k, v in data.items() if k in Job.__dataclass_fields__})
                if job.status in ("queued", "running"):
                    job.budget = {}
                    if job.stage == "render" and (job.dir / "out/translated.pdf").exists() and ((job.dir / "editor_draft.json.gz").exists() or (job.dir / "editor_draft.json").exists()):
                        job.status, job.stage, job.error, job.message = "done", "done", "", "Export interrupted; reopen saved draft"
                    else:
                        job.status, job.error, job.message = "error", "The server restarted while this job was running.", "Interrupted"
                self.jobs[job.id] = job
                if job.building:                            # stopped before Word was up to date: finish it now
                    self.extra_pool.submit(self._build_extras, job, 0)
            except Exception:  # noqa: BLE001
                log.exception("could not load %s", d)

    def save(self, job: Job):
        if job.id not in self.jobs:  # deleted while running
            return
        job.updated = time.time()
        job.dir.mkdir(parents=True, exist_ok=True)
        tmp = job.dir / "job.json.tmp"
        tmp.write_text(json.dumps(asdict(job), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(job.dir / "job.json")

    def list(self) -> list[Job]:
        return sorted(self.jobs.values(), key=lambda j: j.created, reverse=True)

    def get(self, job_id: str) -> Optional[Job]:
        return self.jobs.get(job_id)

    def create(self, pdf_bytes: bytes, filename: str, **kw) -> Job:
        job = Job(id=uuid.uuid4().hex[:12], filename=filename, created=time.time(), **kw)
        job.dir.mkdir(parents=True, exist_ok=True)
        (job.dir / "input.pdf").write_bytes(pdf_bytes)
        with self.lock:
            self.jobs[job.id] = job
        self.save(job)
        self.pool.submit(self._run, job)
        return job

    def decide(self, job_id: str, action: str) -> bool:
        gate = self.gates.get(job_id)
        if not gate or not gate.waiting:
            return False
        gate.decide(action)
        job_log(self.jobs[job_id], f"BUDGET {action.upper()} at about Rs {gate.spent:.2f}")
        return True

    def delete(self, job_id: str) -> bool:
        job = self.jobs.pop(job_id, None)
        if not job:
            return False
        if job_id in self.gates:
            self.gates[job_id].decide("stop")
        shutil.rmtree(job.dir, ignore_errors=True)
        return True

    def _progress(self, job: Job):
        last = [0.0]

        last_stage = [""]

        def cb(stage: str, pct: float, msg: str):
            if stage != last_stage[0]:
                last_stage[0] = stage
                job_log(job, f"STAGE {stage}: {msg}")
            job.stage, job.progress, job.message = stage, round(min(pct, 99.5), 1), msg
            now = time.time()
            if now - last[0] > 0.7:
                last[0] = now
                self.save(job)
        return cb

    def _run(self, job: Job):
        job.status, job.stage, job.message = "running", "analyze", "Starting"
        stem = re.sub(r"[^\w.-]+", "_", Path(job.filename).stem)[:40]
        job.log_dir = str(config.LOGS_DIR / f"{datetime.now().strftime('%Y-%m-%d_%H%M%S')}_{stem}_{job.id}")
        self.save(job)
        job_log(job, "\n".join([
            f"JOB {job.id}", f"file        : {job.filename}",
            f"languages   : {job.source_lang} -> {job.target_lang}",
            f"provider    : {job.provider}", f"model       : {job.model}",
            f"effort      : {job.effort}" if job.provider == "anthropic" else "effort      : n/a",
            f"outputs     : {', '.join(job.outputs)}",
            f"lease terms : {'on' if job.use_default_glossary else 'off'}",
            "own glossary:", job.glossary_text.strip() or "  (none)", "-" * 60]))
        def changed(state: dict):
            job.budget = state
            self.save(job)

        def used(totals: dict):
            job.usage = totals
            self.save(job)

        try:
            gate = self.gates[job.id] = BudgetGate(changed)
            settings = Settings(
                on_usage=used, gate=gate, concurrency=1,  # one call at a time, so the limit cannot be overshot by parallel calls
                provider=job.provider, model=job.model, api_key=config.api_key(job.provider),
                base_url=config.base_url(job.provider), source_lang=job.source_lang, target_lang=job.target_lang,
                glossary=pipeline.parse_glossary(job.glossary_text), effort=job.effort, log_dir=job.log_dir,
                document=job.filename,
                cache_file=str(config.STORAGE / "translation_cache.json"),
            )
            title = Path(job.filename).stem
            result = pipeline.run(job.dir, settings, job.outputs, job.use_default_glossary, title, self._progress(job))
            job.files, job.warnings, job.stats = result["files"], result["warnings"], result["stats"]
            job.pages = job.stats.get("pages", 0)
            job.status, job.stage, job.progress = "done", "done", 100.0
            job.message = "Translation ready"
            job_log(job, "DONE " + json.dumps(job.stats, ensure_ascii=False))
            for w in job.warnings:
                job_log(job, "WARNING " + w.get("message", ""))
        except Stopped:
            job.status, job.stage = "error", "error"
            job.error = "Stopped by you at the spending limit."
            job.message = "Stopped"
            job_log(job, "STOPPED at spending limit")
        except Exception as e:  # noqa: BLE001
            log.error("job %s failed: %s\n%s", job.id, e, traceback.format_exc())
            job.status, job.stage = "error", "error"
            job.error = str(e) if isinstance(e, ValueError) else _friendly(e, job.model)
            job.message = "Translation failed"
            job_log(job, f"FAILED {job.error}\n{traceback.format_exc()}")
        self.gates.pop(job.id, None)
        job.budget = {}
        self.save(job)

    def add_block(self, job: Job, page: int, fx: float, fy: float, text: str) -> str:
        """Add a new text block to a finished job's model (no re-render: that happens when the edits are applied)."""
        from .engine.add_block import make_block
        model_path = job.dir / "model.json"
        with self.lock:
            model = pipeline.load_model(model_path)
            initial_path = job.dir / "initial_model.json"
            if not initial_path.exists():
                pipeline.save_model(model, initial_path)      # keep the untouched model for "Reset document"
            block = make_block(model, page, fx, fy, text)
            pipeline.save_model(model, model_path)
        job_log(job, f"ADD {block.id} page {page + 1}: {text}")
        return block.id

    def _build_extras(self, job: Job, version: int) -> None:
        """Word and side-by-side PDF from the committed model. Dropped as soon as a newer edit is applied."""
        import tempfile
        current = lambda: job.id in self.jobs and self.version.get(job.id, 0) == version  # noqa: E731
        try:
            with tempfile.TemporaryDirectory(prefix="extras-", dir=job.dir, ignore_cleanup_errors=True) as temp:
                stage = Path(temp)
                with self.commit:
                    if not current():
                        return
                    model = pipeline.load_model(job.dir / "model.json")
                    shutil.copy2(job.dir / "clean.pdf", stage / "clean.pdf")
                    shutil.copy2(job.dir / "out/translated.pdf", stage / "translated.pdf")
                (job.dir / "bg").mkdir(exist_ok=True)
                (stage / "bg").mkdir()
                for kind in list(job.building):
                    if not current():
                        return
                    try:
                        name = pipeline.render_extra(kind, model, pipeline._source(job.dir), stage, job.dir / "bg",
                                                     Path(job.filename).stem)
                    except Exception:  # noqa: BLE001
                        log.exception("could not update %s", kind)
                        name = ""
                    with self.commit:
                        if not current():
                            return
                        if name:
                            swap(stage / name, job.dir / "out" / name)
                            for f in (stage / "bg").iterdir():
                                f.replace(job.dir / "bg" / f.name)
                        else:                               # never hand out a file without the latest edits
                            job.files.pop(kind, None)
                            job.warnings.append({"type": "export", "message": f"The {'Word' if kind == 'docx' else 'side-by-side'}"
                                                 " file could not be updated with your last changes. Apply again to retry."})
                        job.building = [k for k in job.building if k != kind]
                        self.save(job)
        except Exception:  # noqa: BLE001
            if job.id in self.jobs:
                log.exception("extra exports failed")
                if current():
                    for kind in job.building:
                        job.files.pop(kind, None)
                    job.building = []
                    self.save(job)

    def rerender(self, job: Job, edits: list[dict]) -> Job:
        model_path = job.dir / "model.json"
        model = pipeline.load_model(model_path)
        by_id = {p.id: p for p in model.paragraphs()}
        kind_of = {p.id: pm.kind for pm in model.pages for p in pm.paragraphs}
        changed = 0
        scan_edit = False
        from .engine.rich_editor import validate_edit, plain
        from .languages.features import advanced as direction, editor_page
        dutch = direction(model.source_lang, model.target_lang)
        pages = {p.id: editor_page(model, pm) for pm in model.pages for p in pm.paragraphs}
        if not dutch and any(e.get("rich") is not None or e.get("reset") for e in edits):
            raise ValueError("Rich editing is available only for Dutch-English jobs")
        initial_path = job.dir / "initial_model.json"
        if dutch and not initial_path.exists():
            pipeline.save_model(model, initial_path)
        initial = {p.id:p for p in pipeline.load_model(initial_path).paragraphs()} if initial_path.exists() else {}
        for e in edits:
            p = by_id.get(e.get("id"))
            if not p or not isinstance(e.get("target"), str):
                continue
            if dutch and e.get("reset"):
                old = initial.get(p.id)
                if old:
                    p.__dict__.update(old.__dict__)
                    scan_edit = True
                    changed += 1
                continue
            if dutch and e.get("rich") is not None:
                from .engine.edit_unchanged import unchanged      # V36: an old cached editor re-sends untouched blocks
                if unchanged(e, p, pages[p.id]):
                    continue
            if dutch and p.fit.get("layout_deferred"):
                scan_edit = True
            if e.get("rich") is not None:
                if not dutch: raise ValueError("Rich editing is available only for Dutch-English jobs")
                p.rich = validate_edit(e,p,pages[p.id])
                e["target"] = "" if p.rich["deleted"] else plain(p.rich["html"])
                # Check fit before starting the background export, preserving last good output.
                from .engine.rich_editor import draw
                import pymupdf
                with pymupdf.open() as check_doc:
                    check_page = check_doc.new_page(width=pages[p.id].width,height=pages[p.id].height)
                    draw(check_page,p)
            job_log(job, f"EDIT {p.id}\n   before: {p.target}\n   after : {e['target']}")
            p.target = e["target"]
            p.translate = True
            p.edited = True
            p.flags = []
            changed += 1
            scan_edit = scan_edit or kind_of.get(p.id) == "scanned"
        job.error = ""
        from .engine import editor_draft
        draft_stamp = editor_draft.saved_at(job.dir, model) if dutch else None
        with self.commit:
            version = self.version[job.id] = self.version.get(job.id, 0) + 1
        job.status, job.stage, job.progress, job.message = "running", "render", 90.0, "Applying your edits"
        self.save(job)

        recleaned: list[int] = []

        def reclean(target: Path) -> None:
            """clean.pdf after an edit: only pages where the text to erase changed are cleaned again (V41)."""
            from .engine.clean import unchanged_pages
            reuse = unchanged_pages(pipeline.load_model(model_path), model)   # model_path still holds the old state
            recleaned.extend(set(range(len(model.pages))) - set(reuse))
            pipeline.make_clean(str(pipeline._source(job.dir)), model, str(target),
                                previous=str(job.dir / "clean.pdf"), reuse=reuse)

        def work():
            try:
                # Render to staging files first; a failed export must not overwrite
                # the last good PDF, editable model or independently saved draft.
                import tempfile
                with tempfile.TemporaryDirectory(prefix="render-", dir=job.dir) as temp:
                    stage = Path(temp)
                    if scan_edit:
                        reclean(stage / "clean.pdf")
                    else:
                        shutil.copy2(job.dir / "clean.pdf", stage / "clean.pdf")
                    pipeline.render_outputs(stage, model, ["pdf"], Path(job.filename).stem, self._progress(job))
                    from .engine import ar_inplace
                    checked = ar_inplace.verify(job.dir, stage, model) if ar_inplace.owns(model) else None
                    with self.commit:
                        (job.dir / "out").mkdir(exist_ok=True)
                        swap(stage / "out/translated.pdf", job.dir / "out/translated.pdf")
                        if checked:
                            swap(stage / "out" / ar_inplace.REPORT, job.dir / "out" / ar_inplace.REPORT)
                        (stage / "clean.pdf").replace(job.dir / "clean.pdf")
                        (stage / "model.json").replace(model_path)
                        for n in recleaned:
                            (job.dir / "bg" / f"{n}.jpg").unlink(missing_ok=True)
                        job.files = {**job.files, "pdf": "translated.pdf"}
                        job.building = [k for k in ("docx", "review") if k in job.outputs]
                        job.files.update({k: pipeline.EXTRA_FILES[k] for k in job.building})
                if dutch:
                    editor_draft.mark_exported(job.dir, model, draft_stamp)
                for f in (job.dir / "previews").glob("translated-*"):       # before "done", or an old picture is shown
                    f.unlink(missing_ok=True)
                job.edited = sum(1 for p in model.paragraphs() if p.edited)
                flagged = sum(1 for p in model.paragraphs() if p.flags)
                job.stats["flagged"] = flagged
                job.stats["overflow"] = sum(1 for p in model.paragraphs() if p.fit.get("overflow"))
                job.warnings = [w for w in job.warnings if w.get("type") not in ("flagged", "overflow", "export")]
                if dutch and job.stats["overflow"]:
                    job.warnings.append({"type":"overflow","count":job.stats["overflow"],"message":f"{job.stats['overflow']} segment(s) exceed their allocated area."})
                if checked:
                    job.warnings = [w for w in job.warnings if w.get("type") != "qa"] + ar_inplace.warnings_of(model, checked)
                elif flagged:
                    job.warnings.append({"type": "flagged", "count": flagged,
                                         "message": f"{flagged} segment(s) need a look (missing placeholder or failed translation)."})
                job.status, job.stage, job.progress, job.message = "done", "done", 100.0, f"Saved {changed} edit(s)"
            except Exception as e:  # noqa: BLE001
                log.exception("rerender failed")
                if (job.dir / "out/translated.pdf").exists():
                    job.status, job.stage, job.error, job.message = "done", "done", str(e), "Export failed; saved draft and previous PDF retained"
                else:
                    job.status, job.stage, job.error, job.message = "error", "error", _friendly(e), "Could not apply edits"
            self.save(job)
            if job.building:                                # also after a failure: finish what this edit interrupted
                self.extra_pool.submit(self._build_extras, job, version)
        self.edit_pool.submit(work)
        return job


store: Optional[JobStore] = None


def get_store() -> JobStore:
    global store
    if store is None:
        store = JobStore()
    return store
