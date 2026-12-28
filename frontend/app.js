import { attachDutch } from "./dutch-editor.js?v=35";   // ?v=35: one-time new address, so no browser keeps the V32 editor
// Mirror AI — front end (vanilla JS, no build step)
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const main = $("#main");

const state = {
  config: null,
  provider: localStorage.getItem("calque.provider") || "anthropic",
  pollTimer: null,
  listTimer: null,
};

// ------------------------------------------------------------------ utils
async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  let data = null;
  try { data = await res.json(); } catch { /* non-JSON */ }
  if (!res.ok) throw new Error((data && data.detail) || `Request failed (${res.status})`);
  return data;
}
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const richText = (s) => esc(s).replace(/&lt;(\/?)(b|i|sup|sub)&gt;/g, (_, sl, t) => `<${sl}${({ b: "strong", i: "em" })[t] || t}>`);

// Superscript / subscript buttons of the plain editor: put <sup>…</sup> or <sub>…</sub> around the selected characters,
// take it off again, or switch from one to the other (never one inside the other).
function toggleScript(ta, tag) {
  let a = ta.selectionStart, b = ta.selectionEnd;
  const v = ta.value;
  let picked = v.slice(a, b), had = "";
  const whole = picked.match(/^<(sup|sub)>([^<>]*)<\/\1>$/);
  const before = v.slice(0, a).match(/<(sup|sub)>$/);
  if (whole) [, had, picked] = whole;
  else if (before && v.slice(b).startsWith(`</${before[1]}>`)) { had = before[1]; a -= had.length + 2; b += had.length + 3; }
  if (!picked || /[<>]/.test(picked)) { toast("Select the characters in the text box first.", true); return; }
  ta.setRangeText(had === tag ? picked : `<${tag}>${picked}</${tag}>`, a, b, "select");
  ta.focus();
  ta.dispatchEvent(new Event("input"));
}
const langName = (code) => state.config?.languages.find((l) => l.code === code)?.name || code;
const provider = (id) => state.config?.providers.find((p) => p.id === id);
function toast(msg, bad = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("bad", bad);
  t.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("show"), 3800);
}
function ago(ts) {
  const s = Date.now() / 1000 - ts;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString();
}
const STATE_LABEL = { done: "Ready", error: "Failed", running: "Working", queued: "Queued" };
function stopTimers() { clearTimeout(state.pollTimer); clearTimeout(state.listTimer); }

// ------------------------------------------------------------------ router
function leaveChoice(){
  return new Promise(resolve=>{
    const d=document.createElement('dialog');d.className='rich-scope-dialog';
    d.innerHTML='<form method="dialog"><h3>You have unsaved changes</h3><p>Save your progress before leaving this document?</p><div><button value="save">Save and Continue</button><button value="discard">Continue Without Saving</button><button value="cancel">Cancel</button></div></form>';
    document.body.append(d);d.returnValue='cancel';d.addEventListener('close',()=>{const result=d.returnValue;d.remove();resolve(result);},{once:true});d.showModal();
  });
}
async function route() {
  const requested=location.hash||'#/';
  if(state.activeView?.richEditor && requested!==state.activeHash){
    const editor=state.activeView.richEditor;
    if(editor.isBusy()){location.hash=state.activeHash;return;}
    if(editor.isDirty()){
      if(state.routePending)return;state.routePending=true;
      try{const choice=await leaveChoice();
      if(choice==='save'){if(!await editor.persist()){location.hash=state.activeHash;return;}}
      else if(choice!=='discard'){location.hash=state.activeHash;return;}
      }finally{state.routePending=false;}
    }
  }
  if(requested===state.activeHash&&state.activeView)return;
  state.activeView=null;state.activeHash=requested;
  stopTimers();
  if ($("#settings").open) $("#settings").close();
  if (!state.config) state.config = await api("/api/config");
  const hash = location.hash || "#/";
  $$(".navlink").forEach((a) => a.classList.remove("active"));
  const job = hash.match(/^#\/job\/([\w-]+)/);
  if (job) return renderJob(job[1]);
  if (hash.startsWith("#/history")) { $('[data-nav="history"]').classList.add("active"); return renderHistory(); }
  $('[data-nav="desk"]').classList.add("active");
  renderDesk();
}
window.addEventListener("hashchange", route);
window.addEventListener("beforeunload",e=>{if(state.activeView?.richEditor?.isDirty()){e.preventDefault();e.returnValue="";}});

// ------------------------------------------------------------------ desk (new translation)
function renderDesk() {
  main.replaceChildren($("#tpl-desk").content.cloneNode(true));
  document.title = "Mirror AI — translate PDFs, keep the layout";
  const form = $("#job-form");
  const src = $("#src"), tgt = $("#tgt");
  for (const l of state.config.languages) {
    src.add(new Option(l.code === "auto" ? "Detect automatically" : l.name, l.code));
    if (l.code !== "auto") tgt.add(new Option(l.name, l.code));
  }
  src.value = localStorage.getItem("calque.src") || "fr";
  tgt.value = localStorage.getItem("calque.tgt") || "en";
  $("[data-max]").textContent = state.config.max_upload_mb;
  $("#swap").addEventListener("click", () => {
    if (src.value === "auto") return toast("Pick a source language before swapping.");
    [src.value, tgt.value] = [tgt.value, src.value];
    syncGlossaryHint();
  });
  const syncGlossaryHint = () => {
    const box = $("#default-glossary").closest(".check");
    box.hidden = !(src.value === "fr" && tgt.value === "en");
  };
  src.addEventListener("change", syncGlossaryHint);
  tgt.addEventListener("change", syncGlossaryHint);
  syncGlossaryHint();

  // outputs memory
  const savedOuts = JSON.parse(localStorage.getItem("calque.outs") || "null");
  if (savedOuts) $$('input[name="out"]:not(:disabled)').forEach((c) => (c.checked = savedOuts.includes(c.value)));

  buildEngines();

  // file handling
  const drop = $("#drop"), input = $("#file");
  let file = null;
  const setFile = (f) => {
    if (f && !/\.pdf$/i.test(f.name) && f.type !== "application/pdf") {
      toast("That isn't a PDF. Choose a .pdf file.", true);
      return;
    }
    if (f && f.size > state.config.max_upload_mb * 1024 * 1024) {
      toast(`That file is over ${state.config.max_upload_mb} MB.`, true);
      return;
    }
    file = f || null;
    drop.classList.toggle("has-file", !!file);
    $("#drop-title").textContent = file ? file.name : "Drop a PDF here";
    $("#drop-sub").innerHTML = file ? `${(file.size / 1048576).toFixed(file.size > 1048576 ? 1 : 2)} MB · ready` : `or click to choose a file · up to ${state.config.max_upload_mb} MB`;
    $("#file-clear").hidden = !file;
    $("#form-msg").textContent = "";
  };
  input.addEventListener("change", () => setFile(input.files[0]));
  $("#file-clear").addEventListener("click", (e) => { e.preventDefault(); input.value = ""; setFile(null); });
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => setFile(e.dataTransfer.files[0]));

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("#form-msg");
    msg.textContent = "";
    if (!file) { msg.textContent = "Add a PDF first."; return; }
    const p = provider(state.provider);
    if (!p.configured) { msg.textContent = `Add your ${p.label} key first.`; openSettings(p.id); return; }
    if (src.value === tgt.value) { msg.textContent = "Pick two different languages."; return; }
    const outs = $$('input[name="out"]:checked').map((c) => c.value);
    const fd = new FormData();
    fd.append("file", file);
    fd.append("source_lang", src.value);
    fd.append("target_lang", tgt.value);
    fd.append("provider", state.provider);
    fd.append("model", $("#model").value.trim());
    fd.append("outputs", outs.join(","));
    fd.append("glossary", $("#glossary").value);
    if ($("#glossary-file").files[0]) fd.append("glossary_file", $("#glossary-file").files[0]);
    fd.append("use_default_glossary", $("#default-glossary").checked ? "true" : "false");
    fd.append("effort", $("#effort").value);
    localStorage.setItem("calque.src", src.value);
    localStorage.setItem("calque.tgt", tgt.value);
    localStorage.setItem("calque.outs", JSON.stringify(outs));
    const btn = $("#submit");
    btn.disabled = true;
    btn.textContent = "Uploading…";
    try {
      const job = await api("/api/jobs", { method: "POST", body: fd });
      location.hash = `#/job/${job.id}`;
    } catch (err) {
      msg.textContent = err.message;
      btn.disabled = false;
      btn.textContent = "Translate document";
    }
  });

  loadRecent();
}

function buildEngines() {
  const list = $("#engine-list");
  if (!list) return;
  list.replaceChildren();
  for (const p of state.config.providers) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "engine";
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", String(p.id === state.provider));
    b.dataset.id = p.id;
    b.innerHTML = `<b>${esc(p.label)}</b><small>${esc(p.vendor)}</small><i class="dot ${p.configured ? "ready" : ""}" title="${p.configured ? "Ready" : "No key yet"}"></i>`;
    b.addEventListener("click", () => selectEngine(p.id));
    list.append(b);
  }
  selectEngine(state.provider, true);
}

async function selectEngine(id, initial = false) {
  if (!provider(id)) id = "anthropic";
  state.provider = id;
  localStorage.setItem("calque.provider", id);
  $$(".engine").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.id === id)));
  const p = provider(id);
  const model = $("#model");
  model.disabled = id === "none";
  model.value = id === "none" ? "No AI used" : p.model || "";
  $("#effort-field").hidden = id !== "anthropic";
  const note = $("#engine-note");
  if (id === "none") note.textContent = "Redraws the original text in place. Use it to check that the layout comes back right before you pay for a translation.";
  else if (!p.configured) note.innerHTML = `No ${esc(p.label)} key on this computer yet. <button type="button" data-open-settings="${id}">Add key</button>`;
  else if (id === "local") note.textContent = `Looking for the model server at ${p.base_url}…`;
  else note.textContent = `Key ${p.key_masked} is ready.`;
  note.querySelector("[data-open-settings]")?.addEventListener("click", () => openSettings(id));
  const dl = $("#model-options");
  dl.replaceChildren(...p.suggested.map((m) => new Option(m, m)));
  if (id !== "none" && p.configured) {
    try {
      const r = await api(`/api/providers/${id}/models`);
      if (state.provider !== id) return;
      dl.replaceChildren(...r.models.map((m) => new Option(m, m)));
      if (r.error) note.textContent = r.error;
      if (id === "local") {
        if (r.live) note.textContent = `Connected to ${p.base_url}: ${r.models.length} model(s) ready. The document is sent only to this address.`;
        else note.innerHTML = `${esc(r.error || "No model found.")} <button type="button" data-open-settings="local">Set up</button>`;
        note.querySelector("[data-open-settings]")?.addEventListener("click", () => openSettings("local"));
        if (r.live && !model.value) model.value = p.suggested.find((m) => r.models.includes(m)) || r.models[0];
      }
      if (r.live && model.value && !r.models.includes(model.value)) {
        const pick = p.suggested.find((m) => r.models.includes(m)) || r.models[0];
        if (pick) model.value = pick;
      }
    } catch { /* suggestions stay */ }
  }
}

async function loadRecent() {
  const ol = $("#recent");
  if (!ol) return;
  try {
    const jobs = await api("/api/jobs");
    renderLedger(ol, jobs.slice(0, 8), false);
    if (jobs.some((j) => j.status === "running" || j.status === "queued")) state.listTimer = setTimeout(loadRecent, 2500);
  } catch (e) { ol.innerHTML = `<li class="empty">${esc(e.message)}</li>`; }
}

function renderLedger(ol, jobs, wide) {
  if (!jobs.length) {
    ol.innerHTML = `<li class="empty">${wide ? "Nothing translated yet. Start on the New translation page." : "Your translations will be listed here."}</li>`;
    return;
  }
  ol.replaceChildren(...jobs.map((j) => {
    const li = document.createElement("li");
    const meta = `${langName(j.source_lang) === "Auto-detect" ? "Auto" : langName(j.source_lang)} → ${langName(j.target_lang)} · ${j.pages || "?"} p · ${ago(j.created)}${usedText(j)}`;
    li.innerHTML = `<a class="entry" href="#/job/${j.id}">
        <span class="entry-name">${esc(j.filename)}</span>
        <span class="entry-meta">${esc(meta)}</span>
        <span class="entry-state ${j.status}">${STATE_LABEL[j.status] || j.status}${j.status === "running" ? ` ${Math.round(j.progress)}%` : ""}</span>
        ${wide ? `<span class="entry-actions">${j.files?.pdf ? `<button class="icon-btn" data-dl="${j.id}" title="Download PDF" aria-label="Download PDF">⤓</button>` : ""}<button class="icon-btn" data-del="${j.id}" title="Delete" aria-label="Delete ${esc(j.filename)}">✕</button></span>` : ""}
      </a>`;
    return li;
  }));
  if (wide) {
    $$("[data-del]", ol).forEach((b) => b.addEventListener("click", async (e) => {
      e.preventDefault();
      if (!confirm("Delete this translation and its files?")) return;
      await api(`/api/jobs/${b.dataset.del}`, { method: "DELETE" });
      toast("Translation deleted");
      renderHistory();
    }));
    $$("[data-dl]", ol).forEach((b) => b.addEventListener("click", (e) => { e.preventDefault(); const j=jobs.find(x=>x.id===b.dataset.dl); if(j&&(j.source_lang==='nl'&&j.target_lang==='en'||j.source_lang==='en'&&j.target_lang==='nl')){location.hash=`#/job/${j.id}`;return;} location.href = `/api/jobs/${b.dataset.dl}/download/pdf`; }));
  }
}

// ------------------------------------------------------------------ history
async function renderHistory() {
  main.replaceChildren($("#tpl-history").content.cloneNode(true));
  document.title = "History — Mirror AI";
  const ol = $("#history-list");
  const jobs = await api("/api/jobs");
  renderLedger(ol, jobs, true);
  if (jobs.some((j) => j.status === "running" || j.status === "queued")) state.listTimer = setTimeout(renderHistory, 3000);
}

// ------------------------------------------------------------------ job view
const STAGES = ["analyze", "translate", "clean", "render"];

async function renderJob(id) {
  main.replaceChildren($("#tpl-job").content.cloneNode(true));
  const view = { id, job: null, segments: [], page: 0, pages: 1, edits: new Map(), mode: "both", version: 0 };
  state.activeView=view;
  setupViewer(view);
  const tick = async () => {
    try {
      const job = await api(`/api/jobs/${id}`);
      if(state.activeView!==view)return;
      const wasDone = view.job?.status === "done" && view.job?.updated === job.updated;
      view.job = job;
      paintJobHeader(view);
      paintRun(view);
      if (job.status === "done" && !wasDone && state.activeView===view) await loadResult(view);
      if (job.status === "running" || job.status === "queued") state.pollTimer = setTimeout(tick, 900);
    } catch (e) {
      main.innerHTML = `<section class="history"><h1 class="page-title">Not found</h1><p>${esc(e.message)}</p><p><a href="#/">Start a new translation</a></p></section>`;
    }
  };
  tick();
}

function usedText(j) {
  const u = j.usage;
  if (!u || u.tokens === undefined) return "";
  return ` · Used ≈ ₹${u.inr.toFixed(2)} (${u.tokens.toLocaleString("en-IN")} tokens)${u.not_priced ? ", incomplete" : ""}`;
}

function paintJobHeader(view) {
  const j = view.job;
  document.title = `${j.filename} — Mirror AI`;
  $("#job-name").textContent = j.filename;
  const p = provider(j.provider);
  const engine = j.provider === "none" ? "Layout check, no AI" : `${p?.label || j.provider} · ${j.model}`;
  $("#job-meta").textContent = `${j.source_lang === "auto" ? "Detected language" : langName(j.source_lang)} → ${langName(j.target_lang)} · ${engine}${usedText(j)}`;
  const dl = $("#downloads");
  const items = [["pdf", "PDF"], ["docx", "Word"], ["review", "Side-by-side PDF"], ["report", "QA report"]]
    .filter(([k]) => (k === "report" ? j.files?.report : j.outputs.includes(k)));
  dl.innerHTML = items.map(([k, label]) => {
    const ready = j.status !== "error" && j.files?.[k];
    const wanted = view.wanted?.has(k), late = j.building?.includes(k) || (j.status === "running" && j.files?.[k]);
    const note = wanted ? ": starts when ready…" : late ? " (updating…)" : "";
    return `<a class="btn-ghost" ${ready ? `href="/api/jobs/${j.id}/download/${k}"` : 'aria-disabled="true"'}>⤓ ${label}${note}</a>`;
  }).join("") + `<a class="btn-ghost" href="/api/jobs/${j.id}/download/original">Original</a>`;
}

// ---- downloads during "Apply changes": the click is kept and the download starts with the new file (V45)
const stale = (j, kind) => j.status === "running" || !!j.building?.includes(kind);

async function fileReady(view, kind) {
  view.wanted ??= new Set();
  view.wanted.add(kind);
  paintJobHeader(view);
  try {
    while (state.activeView === view) {
      const j = await api(`/api/jobs/${view.job.id}`);
      view.job = { ...view.job, status: j.status, building: j.building, files: j.files };
      if (!view.sent && !stale(j, kind)) {              // sent: the plain editor is applying, perhaps with more queued
        if (!j.files?.[kind]) throw new Error("This file could not be updated. Apply the changes again.");
        return true;
      }
      await new Promise((r) => setTimeout(r, 400));
    }
    return false;
  } finally {
    view.wanted.delete(kind);
    if (state.activeView === view) paintJobHeader(view);
  }
}

/** Keeps the labels right while Word and the side-by-side PDF are finished in the background. */
function watchBuilding(view) {
  clearTimeout(view.buildTimer);
  if (state.activeView !== view) return;
  paintJobHeader(view);
  if (!view.job.building?.length) return;
  view.buildTimer = setTimeout(async () => {
    try {
      const j = await api(`/api/jobs/${view.job.id}`);
      if (j.status !== "running") { view.job = j; paintNotices(view); }
    } catch { /* tried again */ }
    watchBuilding(view);
  }, 900);
}

async function plainDownload(view, e) {
  const link = e.target.closest('a[href*="/download/"]');
  const kind = link?.getAttribute("href").split("/").pop();
  if (!link || kind === "original" || view.richEditor) return;       // the rich editor has its own handler
  e.preventDefault();
  if (view.wanted?.has(kind)) return;
  const href = link.href;
  try { if (await fileReady(view, kind)) location.href = href; } catch (err) { toast(err.message, true); }
}

function paintRun(view) {
  const j = view.job;
  const run = $("#run");
  const active = j.status === "running" || j.status === "queued";
  run.hidden = j.status === "done";
  run.classList.toggle("failed", j.status === "error");
  const idx = j.status === "done" ? 4 : STAGES.indexOf(j.stage);
  $$("#steps li").forEach((li, i) => {
    li.classList.toggle("past", i < idx || j.status === "done");
    li.classList.toggle("now", active && i === idx);
  });
  $("#meter-fill").style.width = `${j.status === "error" ? 100 : j.progress}%`;
  $("#meter").setAttribute("aria-valuenow", String(Math.round(j.progress)));
  $("#meter-fill").style.background = j.status === "error" ? "var(--danger)" : "";
  $("#run-msg").textContent = j.status === "error" ? `${j.error || "Something went wrong."}` : j.message;
}

function paintNotices(view) {
  const j = view.job;
  const s = j.stats || {};
  const notices = $("#notices");
  const parts = [];
  const open = $("details", notices)?.open ?? true;
  const list = (j.warnings || []).map((w) => `<div class="notice">${esc(w.message)}${w.type === "flagged" && !view.richEditor ? " Turn on <b>Needs a look only</b> to find them." : ""}</div>`);
  if (list.length) parts.push(`<details class="warnings" ${open ? "open" : ""}><summary>Warnings (${list.length})</summary><div class="warning-list">${list.join("")}</div></details>`);
  parts.push(`<p class="stats"><span><b>${s.pages ?? "–"}</b> pages${s.scanned_pages ? ` (${s.scanned_pages} scanned)` : ""}</span><span><b>${s.segments ?? "–"}</b> text segments</span><span><b>${(s.characters ?? 0).toLocaleString()}</b> characters</span><span><b>${s.shrunk ?? 0}</b> set slightly smaller to fit</span><span>done in <b>${s.seconds ?? "–"} s</b></span>${j.edited ? `<span><b>${j.edited}</b> edited by you</span>` : ""}</p>`);
  if (j.log_dir) parts.push(`<p class="stats">AI request and response log: <code>${esc(j.log_dir)}</code></p>`);
  const live = $("#rich-warnings", notices);          // the editor's own live warning stays in this area
  notices.innerHTML = parts.join("");
  if (live) notices.prepend(live);
}

async function loadResult(view, keepEdits = false) {
  const j = view.job, s = j.stats || {};
  const notices = $("#notices");
  paintNotices(view);
  try {
    view.segments = await api(`/api/jobs/${j.id}/segments`);
  } catch { view.segments = []; }
  if (view.segments.some(s=>s.dutch)) {
    try{view.draft=await api(`/api/jobs/${j.id}/draft`);}catch(e){notices.insertAdjacentHTML('beforeend',`<div class="notice">Saved progress could not be loaded. Reload before editing: ${esc(e.message)}</div>`);return;}
    if(state.activeView!==view)return;
    attachDutch(view, {$,$$,esc,api,toast,showPage,richText,fileReady,watchBuilding,paintNotices});
  }
  view.pages = s.pages || j.pages || 1;
  view.version = j.updated;
  if (!keepEdits) view.edits.clear();
  if(view.richEditor) view.richEditor.counts(); else updateEditCount(view);
  $("#proof").hidden = false;
  showPage(view, Math.min(view.page, view.pages - 1));
  watchBuilding(view);
}

// ---- undo / redo of edited fields
const currentText = (view, s) => (view.edits.has(s.id) ? view.edits.get(s.id) : s.target ?? "");

function remember(view, s, after) {
  const before = currentText(view, s);
  const last = view.undo.at(-1);
  if (last && last.id === s.id && Date.now() - last.at < 1000 && !view.redo.length) Object.assign(last, { after, at: Date.now() });
  else view.undo.push({ id: s.id, before, after, at: Date.now() });
  view.redo = [];
  historyButtons(view);
}

function historyButtons(view) {
  $("#undo").disabled = !view.undo.length;
  $("#redo").disabled = !view.redo.length;
}

function step(view, from, to, key) {
  const h = from.pop();
  const s = h && view.segments.find((x) => x.id === h.id);
  if (!s) return;
  h.at = 0;
  to.push(h);
  if (h[key] === (s.target ?? "")) view.edits.delete(s.id); else view.edits.set(s.id, h[key]);
  if (s.page !== view.page) showPage(view, s.page); else paintSegments(view);
  updateEditCount(view);
  historyButtons(view);
  $(`#seg-list [data-id="${s.id}"] textarea`)?.focus();
}
const undo = (view) => step(view, view.undo, view.redo, "before");
const redo = (view) => step(view, view.redo, view.undo, "after");

// ---- zoom, full screen, synced scrolling
function setupZoom(view) {
  let zoom = 1, fitted = false;                        // fitted: "Fit page" stays on until another zoom is chosen
  const light = $("#light");
  const frames = $$(".sheet-scroll", light);
  const sheet = (box) => $(".sheet-frame", box);
  const visible = () => frames.filter((box) => box.clientWidth);
  const middle = (box = visible()[0]) => box && { box, x: box.clientWidth / 2, y: box.clientHeight / 2 };
  const under = (box, clientX, clientY) => {
    const r = box.getBoundingClientRect();
    return { box, x: clientX - r.left - box.clientLeft, y: clientY - r.top - box.clientTop };
  };
  // A spot of the page, in page widths: it stays the same however large the page is drawn.
  const spotAt = ({ box, x, y }) => {
    const w = sheet(box).getBoundingClientRect().width;
    return w ? { x: (box.scrollLeft + x) / w, y: (box.scrollTop + y) / w } : null;
  };
  const bring = (spot, { box, x, y }) => {             // the spot goes under the anchor, in both panes at once
    const w = sheet(box).getBoundingClientRect().width;
    const left = spot.x * w - x, top = spot.y * w - y;
    for (const b of visible()) { b.scrollLeft = left; b.scrollTop = top; }
  };
  let centre = null;                                   // what is in the middle now, for when the panes change size
  const sizes = new Map();
  const size = (box) => `${box.clientWidth}x${box.clientHeight}`;
  const note = () => {
    for (const box of frames) sizes.set(box, size(box));
    const at = middle();
    if (at) centre = spotAt(at) ?? centre;
  };
  const pageZoom = () => {                             // the zoom at which the whole page is visible
    const box = visible()[0], img = box && $("img", box);
    return img?.naturalWidth ? Math.min(1, (box.offsetHeight - 1) / ((box.offsetWidth * img.naturalHeight) / img.naturalWidth)) : 1;
  };
  // Every zoom goes through here. anchor: the point of a pane that must not move; spot: what belongs there.
  const setZoom = (z, anchor = middle(), spot = anchor && spotAt(anchor)) => {
    zoom = Math.min(4, Math.max(Math.min(0.5, pageZoom()), z));
    fitted = false;
    for (const box of frames) sheet(box).style.width = `${zoom * 100}%`;
    if (spot) bring(spot, anchor);
    $("#zoom-label").textContent = `${Math.round(zoom * 100)}%`;
    note();
  };
  const fitPage = () => { setZoom(pageZoom()); fitted = true; };
  view.zoom = { in: () => setZoom(zoom * 1.25), out: () => setZoom(zoom / 1.25), width: () => setZoom(1), page: fitPage };
  $("#zoom-in").addEventListener("click", view.zoom.in);
  $("#zoom-out").addEventListener("click", view.zoom.out);
  $("#zoom-fit").addEventListener("click", view.zoom.width);
  $("#zoom-page").addEventListener("click", view.zoom.page);
  // full screen, text panel, view and window size also change the size of the page: the middle stays the middle
  const observer = new ResizeObserver(() => {
    if (!light.isConnected) return observer.disconnect();
    if (!visible().length || frames.every((box) => sizes.get(box) === size(box))) return;
    if (fitted) fitPage();
    else if (centre) bring(centre, middle());
    note();
  });
  frames.forEach((box) => { observer.observe(box); $("img", box).addEventListener("load", () => fitted && fitPage()); });
  $("#full").addEventListener("click", () => {
    const on = $("#proof").classList.toggle("full");
    $("#full").textContent = on ? "Exit full screen" : "Full screen";
  });
  $("#hide-text").addEventListener("click", () => {
    const off = $("#proof").classList.toggle("no-text");
    $("#hide-text").textContent = view.richEditor ? (off ? "Show comparison" : "Hide comparison") : (off ? "Show text panel" : "Hide text panel");
  });
  light.addEventListener("wheel", (e) => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    const box = e.target.closest(".sheet-scroll");     // a pinch on a touchpad arrives here too
    setZoom(e.deltaY < 0 ? zoom * 1.1 : zoom / 1.1, box ? under(box, e.clientX, e.clientY) : middle());
  }, { passive: false });
  let pinch = null;                                    // two fingers on a touch screen
  const fingers = (box, [a, b]) => ({ apart: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY),
    at: under(box, (a.clientX + b.clientX) / 2, (a.clientY + b.clientY) / 2) });
  light.addEventListener("touchstart", (e) => {
    const box = e.target.closest(".sheet-scroll");
    pinch = null;
    if (e.touches.length !== 2 || !box) return;
    e.preventDefault();
    const f = fingers(box, e.touches);
    pinch = { box, apart: f.apart || 1, zoom, spot: spotAt(f.at) };
  }, { passive: false });
  light.addEventListener("touchmove", (e) => {
    if (!pinch || e.touches.length !== 2) return;
    e.preventDefault();
    const f = fingers(pinch.box, e.touches);
    setZoom((pinch.zoom * f.apart) / pinch.apart, f.at, pinch.spot);
  }, { passive: false });
  for (const box of frames) {
    box.addEventListener("scroll", () => {
      for (const other of frames) {
        if (other === box) continue;
        if (Math.abs(other.scrollTop - box.scrollTop) > 1) other.scrollTop = box.scrollTop;
        if (Math.abs(other.scrollLeft - box.scrollLeft) > 1) other.scrollLeft = box.scrollLeft;
      }
      if (frames.every((b) => sizes.get(b) === size(b))) note();   // not while a change of size is still being handled
    });
    box.addEventListener("pointerdown", (e) => {  // drag to move a zoomed page
      if (e.target.closest(".box") || e.pointerType !== "mouse") return;
      e.preventDefault();
      const x = e.clientX + box.scrollLeft, y = e.clientY + box.scrollTop;
      const move = (m) => { box.scrollLeft = x - m.clientX; box.scrollTop = y - m.clientY; };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", () => window.removeEventListener("pointermove", move), { once: true });
    });
  }
}

function setupViewer(view) {
  view.undo = [];
  view.redo = [];
  setupZoom(view);
  $("#undo").addEventListener("click", () => undo(view));
  $("#redo").addEventListener("click", () => redo(view));
  $("#prev").addEventListener("click", () => showPage(view, view.page - 1));
  $("#next").addEventListener("click", () => showPage(view, view.page + 1));
  if (state.keys) document.removeEventListener("keydown", state.keys);
  document.addEventListener("keydown", state.keys = (e) => {
    if (!document.body.contains($("#light"))) return;
    if (view.richEditor && (e.ctrlKey || e.metaKey) && ["z","y"].includes(e.key.toLowerCase())) return;
    const k = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && (k === "z" || k === "y")) {
      e.preventDefault();
      return k === "y" || e.shiftKey ? redo(view) : undo(view);
    }
    if (/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName)) return;
    const zoomKey = { "+": "in", "=": "in", "-": "out", "_": "out", "0": "width" }[e.key];
    if (zoomKey && (e.ctrlKey || e.metaKey) && !e.altKey) {         // the page, not the browser window
      if ($("#proof").hidden || document.activeElement?.isContentEditable || $("dialog[open]")) return;
      e.preventDefault();
      return view.zoom[zoomKey]();
    }
    if (e.key === "ArrowRight") showPage(view, view.page + 1);
    if (e.key === "ArrowLeft") showPage(view, view.page - 1);
  });
  $$(".view-modes .chip[data-view]").forEach((c) => c.addEventListener("click", () => {
    view.mode = c.dataset.view;
    $$(".view-modes .chip[data-view]").forEach((x) => x.classList.toggle("on", x === c));
    applyMode(view);
  }));
  $("#show-boxes").addEventListener("change", (e) => $("#light").classList.toggle("show-boxes", e.target.checked));
  $("#flagged-only").addEventListener("change", () => paintSegments(view));
  $("#save-edits").addEventListener("click", () => saveEdits(view));
  $("#downloads").addEventListener("click", (e) => plainDownload(view, e));
}

function applyMode(view) {
  const light = $("#light");
  light.classList.toggle("single", view.mode !== "both");
  $$(".sheet-view", light).forEach((f) => (f.hidden = view.mode !== "both" && f.dataset.kind !== view.mode));
}

function showPage(view, n) {
  view.richEditor?.finish();
  if (n < 0 || n >= view.pages) return;
  view.page = n;
  $("#page-label").textContent = `Page ${n + 1} of ${view.pages}`;
  $("#prev").disabled = n === 0;
  $("#next").disabled = n === view.pages - 1;
  const w = 2400;  // sharp enough when zoomed
  for (const fig of $$(".sheet-view")) {
    const img = $("img", fig);
    img.classList.add("loading");
    img.onload = () => img.classList.remove("loading");
    const kind = view.richEditor && fig.dataset.kind === "translated" ? "editor" : fig.dataset.kind;
    img.src = `/api/jobs/${view.job.id}/pages/${kind}/${n}.jpg?w=${w}&v=${view.version}`;
    paintBoxes(view, $(".boxes", fig));
  }
  applyMode(view);
  if(view.richEditor) view.richEditor.paint(); else paintSegments(view);
}

function paintBoxes(view, layer) {
  if(view.richEditor && layer.closest(".sheet-view").dataset.kind === "translated") return;
  const segs = view.segments.filter((s) => s.page === view.page);
  layer.replaceChildren(...segs.map((s) => {
    const [pw, ph] = s.page_size;
    const [x0, y0, x1, y1] = s.bbox;
    const d = document.createElement("div");
    d.className = "box" + (s.flags?.length ? " flag" : "") + (s.edited ? " edited" : "");
    d.dataset.id = s.id;
    Object.assign(d.style, { left: `${(x0 / pw) * 100}%`, top: `${(y0 / ph) * 100}%`, width: `${((x1 - x0) / pw) * 100}%`, height: `${((y1 - y0) / ph) * 100}%` });
    d.title = s.flags?.length ? s.flags.join("; ") : "";
    d.addEventListener("mouseenter", () => hot(s.id, true));
    d.addEventListener("mouseleave", () => hot(s.id, false));
    d.addEventListener("click", () => {
      if(view.richEditor){view.richEditor.select(s);return;}
      const li = $(`.seg[data-id="${s.id}"]`);
      if (li) { li.scrollIntoView({ block: "center", behavior: "smooth" }); $("textarea", li)?.focus({ preventScroll: true }); }
    });
    return d;
  }));
}

function hot(id, on) {
  $$(`[data-id="${CSS.escape(id)}"]`).forEach((el) => el.classList.toggle("hot", on));
}

function paintSegments(view) {
  const list = $("#seg-list");
  if (!list) return;
  const flaggedOnly = $("#flagged-only").checked;
  const typing = list.contains(document.activeElement) && document.activeElement.matches("textarea") ? document.activeElement : null;
  const caret = typing && [typing.closest("li").dataset.id, typing.selectionStart, typing.selectionEnd, list.scrollTop];
  let segs = view.segments.filter((s) => (flaggedOnly ? s.flags?.length : s.page === view.page));
  if (!segs.length) {
    list.innerHTML = `<li class="seg-empty">${flaggedOnly ? "Nothing needs a look. Every segment came back complete." : "No text on this page."}</li>`;
    return;
  }
  list.replaceChildren(...segs.map((s) => {
    const li = document.createElement("li");
    li.className = "seg";
    li.dataset.id = s.id;
    const tags = [];
    if (flaggedOnly) tags.push(`<span class="tag">Page ${s.page + 1}</span>`);
    if (s.cell) tags.push('<span class="tag">Table cell</span>');
    if (s.flags?.length) tags.push(...s.flags.map((f) => `<span class="tag warn">${esc(f)}</span>`));
    if (s.fit?.scale && s.fit.scale < 0.9) tags.push(`<span class="tag">Set at ${Math.round(s.fit.scale * 100)}% size</span>`);
    if (s.edited) tags.push('<span class="tag ok">Edited</span>');
    const value = view.edits.has(s.id) ? view.edits.get(s.id) : s.target ?? "";
    li.innerHTML = `<p class="seg-src" dir="auto">${richText(s.source)}</p>
      ${s.translate ? `<textarea dir="auto" rows="${Math.min(8, Math.max(2, Math.ceil((value.length || 1) / 42)))}" aria-label="Translation of segment ${esc(s.id)}">${esc(value)}</textarea>
      <div class="seg-scripts"><button type="button" class="seg-sup" title="Superscript: select characters in the box, then click">x<sup>2</sup> Superscript</button>
      <button type="button" class="seg-sub" title="Subscript: select characters in the box, then click">x<sub>2</sub> Subscript</button></div>`
        : '<p class="seg-fixed">Kept as is (numbers, blanks or symbols only)</p>'}
      ${tags.length ? `<div class="seg-tags">${tags.join("")}</div>` : ""}`;
    li.classList.toggle("changed", view.edits.has(s.id));
    li.addEventListener("mouseenter", () => hot(s.id, true));
    li.addEventListener("mouseleave", () => hot(s.id, false));
    const ta = $("textarea", li);
    $(".seg-sup", li)?.addEventListener("click", () => toggleScript(ta, "sup"));
    $(".seg-sub", li)?.addEventListener("click", () => toggleScript(ta, "sub"));
    ta?.addEventListener("input", () => {
      remember(view, s, ta.value);
      if (ta.value === (s.target ?? "")) view.edits.delete(s.id); else view.edits.set(s.id, ta.value);
      li.classList.toggle("changed", view.edits.has(s.id));
      updateEditCount(view);
    });
    return li;
  }));
  const again = caret && $(`[data-id="${CSS.escape(caret[0])}"] textarea`, list);
  if (again) { again.focus({ preventScroll: true }); again.setSelectionRange(caret[1], caret[2]); list.scrollTop = caret[3]; }
}

function updateEditCount(view) {
  const n = view.edits.size;
  $("#edit-count").textContent = n ? `${n} unsaved change${n > 1 ? "s" : ""}` : "No changes";
  const more = view.sent && [...view.edits].some(([id, t]) => view.sent.get(id) !== t);
  $("#save-edits").disabled = view.sent ? !more || view.applyNext : !n;
  $("#save-edits").textContent = !view.sent ? "Apply changes" : view.applyNext ? "Applying, more to follow…" : more ? "Apply these next" : "Applying…";
}

async function saveEdits(view) {
  if (view.sent) { view.applyNext = true; updateEditCount(view); return; }      // one at a time; the page stays usable
  const sent = view.sent = new Map(view.edits);
  updateEditCount(view);
  let ok = false;
  try {
    const edits = [...sent].map(([id, target]) => ({ id, target }));
    let job = await api(`/api/jobs/${view.job.id}/segments`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ edits }) });
    toast("Applying your changes. You can keep working.");
    for (;;) {
      if (state.activeView !== view) return;                                     // left the page: the server finishes it
      view.job = job;
      paintJobHeader(view);
      if (job.status !== "running") break;
      await new Promise((r) => setTimeout(r, 400));
      job = await api(`/api/jobs/${view.job.id}`);
    }
    if (job.status === "error" || job.error) throw new Error(job.error || "Could not apply the changes.");
    for (const [id, text] of sent) if (view.edits.get(id) === text) view.edits.delete(id);     // later typing is kept
    ok = true;
    await loadResult(view, true);
    toast("PDF updated");
  } catch (e) {
    toast(e.message, true);
  } finally {
    const next = view.applyNext && ok;
    view.sent = null;
    view.applyNext = false;
    if (state.activeView === view) { updateEditCount(view); if (next && view.edits.size) saveEdits(view); }
  }
}

// ------------------------------------------------------------------ settings
function openSettings(focusId) {
  const dlg = $("#settings");
  const wrap = $("#provider-forms");
  wrap.replaceChildren(...state.config.providers.filter((p) => p.id !== "none").map((p) => {
    const f = document.createElement("form");
    f.className = "prov";
    f.dataset.id = p.id;
    f.innerHTML = `
      <div class="prov-head"><h3>${esc(p.label)} <small>${esc(p.vendor)}</small></h3>
        <span class="prov-state ${p.configured ? "ok" : ""}">${p.configured ? (p.key_masked ? `Key ${esc(p.key_masked)}` : p.id === "local" ? "No key needed" : "Ready") : "Not set up"}</span></div>
      <div class="row">
        ${p.has_base_url ? `<div class="field"><label for="url-${p.id}">Base URL</label><input id="url-${p.id}" name="base_url" type="url" placeholder="http://localhost:11434/v1" value="${esc(p.base_url)}" /></div>` : ""}
        <div class="field"><label for="key-${p.id}">API key</label><input id="key-${p.id}" name="api_key" type="password" autocomplete="off" spellcheck="false" placeholder="${p.configured && p.key_masked ? "Paste a new key to replace" : esc(p.key_hint)}" /></div>
        <div class="field"><label for="model-${p.id}">Default model</label><input id="model-${p.id}" name="model" value="${esc(p.model)}" spellcheck="false" /></div>
        <button class="btn-primary small" type="submit">Save</button>
      </div>
      <div class="row" style="justify-content:space-between">
        ${p.key_url ? `<a class="prov-link" href="${esc(p.key_url)}" target="_blank" rel="noopener">Where do I get a key?</a>` : "<span></span>"}
        ${p.configured && p.key_masked ? `<button type="button" class="btn-plain prov-link" data-remove>Remove key</button>` : ""}
      </div>
      ${p.presets?.length ? `<details class="local-models"><summary>Translation models and how to get them</summary>
        <p>Install Ollama, run the command once while online, then pick the model on the start page. LM Studio, llama.cpp and vLLM also work: enter their address above. A model on another computer of your network works the same way, for example http://192.168.1.20:11434/v1.</p>
        <table><thead><tr><th>Model</th><th>Size</th><th>Command</th></tr></thead><tbody>${p.presets.map((m) => `<tr><td>${esc(m.label)}</td><td>${esc(m.size)}</td><td>${m.name.startsWith("madlad") ? "llama.cpp server, see the V44 notes" : `<code>ollama pull ${esc(m.name)}</code>`}</td></tr>`).join("")}</tbody></table></details>` : ""}`;
    const save = async (body) => {
      try {
        const updated = await api(`/api/providers/${p.id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
        Object.assign(p, updated);
        toast(updated.configured && p.id !== "local" ? `${p.label} is ready` : `${p.label} settings saved`);
        openSettings(p.id);
        buildEngines();
      } catch (e) { toast(e.message, true); }
    };
    f.addEventListener("submit", (e) => {
      e.preventDefault();
      const fd = new FormData(f);
      const body = { model: fd.get("model") };
      if (fd.get("api_key")) body.api_key = fd.get("api_key");
      if (p.has_base_url) body.base_url = fd.get("base_url");
      save(body);
    });
    $("[data-remove]", f)?.addEventListener("click", () => { if (confirm(`Remove the ${p.label} key from this computer?`)) save({ api_key: "" }); });
    return f;
  }));
  if (!dlg.open) dlg.showModal();
  if (focusId === "local") { $(".prov[data-id=local] details").open = true; $("#url-local").focus({ preventScroll: true }); $(".prov[data-id=local]").scrollIntoView(); }
  else if (focusId) $(`#key-${focusId}`)?.focus();
}
$("#open-settings").addEventListener("click", () => openSettings());

Object.keys(localStorage).filter((k) => k.startsWith("calque.model.")).forEach((k) => localStorage.removeItem(k));
route().catch((e) => { main.innerHTML = `<section class="history"><h1 class="page-title">Can't reach the server</h1><p>${esc(e.message)}</p><p>Start it with <code>start.bat</code> and reload this page.</p></section>`; });
