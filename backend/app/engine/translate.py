"""Stage 3 - translate paragraphs with an LLM.

Every paragraph is sent with an id; the model must return the same ids. Results
are validated (ids, placeholder tokens, bold/italic tags) and failures are retried
in smaller batches. Providers: Claude (Anthropic), OpenAI, Google Gemini, any
OpenAI-compatible endpoint (Ollama, Mistral, DeepSeek...), and an offline
"layout check" mode that returns the source text unchanged."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable, Optional

from .. import languages
from . import glossary as terms_list
from . import local_llm, rule_check
from .budget import Stopped
from .protect import check
from .usage import UsageLog
from ..languages.common_rules import ENGLISH_FIGURES_RULES, MANDATORY_RULES

log = logging.getLogger("translate")

LANGUAGES = {
    "auto": "Auto-detect", "en": "English", "fr": "French", "de": "German", "es": "Spanish", "it": "Italian",
    "pt": "Portuguese", "nl": "Dutch", "pl": "Polish", "ro": "Romanian", "sv": "Swedish", "da": "Danish",
    "no": "Norwegian", "fi": "Finnish", "cs": "Czech", "el": "Greek", "tr": "Turkish", "ru": "Russian",
    "uk": "Ukrainian", "ar": "Arabic", "he": "Hebrew", "hi": "Hindi", "ta": "Tamil", "te": "Telugu",
    "bn": "Bengali", "ur": "Urdu", "zh": "Chinese (Simplified)", "ja": "Japanese", "ko": "Korean",
    "vi": "Vietnamese", "th": "Thai", "id": "Indonesian", "ms": "Malay",
}

SCHEMA = {
    "type": "object",
    "properties": {
        "newly_established_terms": {
            "type": "array",
            "items": {"type": "object",
                      "properties": {"source": {"type": "string"}, "target": {"type": "string"}},
                      "required": ["source", "target"], "additionalProperties": False},
        },
        "translations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "string"}, "text": {"type": "string"}},
                "required": ["id", "text"],
                "additionalProperties": False,
            },
        },
        "review_notes": {                                 # unclear source text is reported, never guessed
            "type": "array",
            "items": {"type": "object",
                      "properties": {"id": {"type": "string"}, "issue": {"type": "string"}},
                      "required": ["id", "issue"], "additionalProperties": False},
        },
    },
    "required": ["translations", "newly_established_terms", "review_notes"],
    "additionalProperties": False,
}

# French real-estate / lease terms that are often mistranslated
DEFAULT_GLOSSARY = {
    ("fr", "en"): {
        "bailleur": "Lessor", "preneur": "Lessee", "locataire": "Tenant", "bail": "lease",
        "dépôt de garantie": "security deposit", "état des lieux": "inventory of fixtures",
        "charges récupérables": "recoverable service charges", "provision pour charges": "service charge advance",
        "clause résolutoire": "termination clause", "congé": "notice to vacate", "loyer hors charges": "rent excluding charges",
        "indice de référence des loyers (IRL)": "rent reference index (IRL)", "jouissance paisible": "quiet enjoyment",
        "commandement de payer": "formal demand for payment", "de plein droit": "automatically (de plein droit)",
        "tacite reconduction": "tacit renewal", "logement décent": "decent housing", "menues réparations": "minor repairs",
    }
}


def build_system_prompt(src: str, tgt: str, glossary: dict[str, str], domain: str, ocr: bool = False) -> str:
    src_name = "the source language (detect it)" if src == "auto" else LANGUAGES.get(src, src)
    tgt_name = LANGUAGES.get(tgt, tgt)
    lines = [
        f"You are a precision {domain} translation engine, including commercial leases. Translate each segment from {src_name} into {tgt_name}.",
        "Your highest priority is strictly consistent legal terminology across the entire multi-page document.",
        "MANDATORY GLOSSARY LOCK: the input field locked_glossary gives source -> target pairs (set by the user or "
        "established on earlier pages). Whenever a source term, or an inflected form of it, appears in a segment, you "
        "MUST use exactly that target term, never a synonym. Adapt only the surrounding grammar.",
        "SELF-CONSISTENCY: for a recurring legal role, defined entity or key lease term that is not in locked_glossary, "
        "choose the most accurate legal translation and record it in newly_established_terms.",
        "Preserve clause numbers, headings, bullets, dates, currency symbols and line breaks. Add no commentary or notes.",
        "The segments come from one document, in reading order: paragraphs, headings, table cells, headers and footers.",
        "The translation is typeset back into the exact same position on the page, so:",
        "- Translate faithfully and completely; do not add, explain, summarise or omit anything.",
        "- Keep it concise: aim for the same length as the source or shorter, never pad.",
        "- Tokens such as ⟦1⟧ stand for numbers, amounts, dates, blanks or check boxes. Copy every token exactly once, "
        "unchanged, in the grammatically right place. Never invent new tokens.",
        "- Keep <b>…</b> and <i>…</i> tags around the words that correspond to the tagged source words.",
        "- Keep list markers (a), b), 1., I., II., -) and punctuation style. Keep ALL-CAPS segments in ALL CAPS.",
        "- Keep proper names, street names, company names and city names as they are.",
        "- A segment may be a fragment (a table cell, the end of a sentence); translate it as a fragment.",
        "- If a segment is already in the target language or cannot be translated, return it unchanged.",
        "- Use formal legal register where the source is legal text, and use terms consistently across segments.",
        "Return JSON: {\"translations\": [{\"id\": ..., \"text\": ...}], \"newly_established_terms\": "
        "[{\"source\": ..., \"target\": ...}]} with exactly one translation per input id.",
    ]
    if not ({src, tgt} & {"it", "nl"}):   # Italian and Dutch prompts stay exactly as they were
        lines.append("- <sup>…</sup> and <sub>…</sub> mark superscript and subscript characters (m<sup>2</sup>, "
                     "CO<sub>2</sub>, footnote marks, ordinals). Keep them exactly, attached to the same word or number, "
                     "never turn them into plain digits and never move them to another word.")
    if ocr:
        lines.append("- The text was read by OCR from a scan and may contain recognition errors, e.g. a letter read as a "
                     "digit or symbol ('4' or '&' for 'à', 'r3gles' for 'règles'), missing apostrophes or accents. "
                     "Translate what the author clearly meant; do not reproduce such errors in the translation.")
    return "\n".join(lines)


@dataclass
class Settings:
    provider: str            # anthropic | openai | gemini | compatible | local | none
    model: str
    api_key: str = ""
    base_url: str = ""
    source_lang: str = "auto"
    target_lang: str = "en"
    glossary: Optional[dict] = None
    domain: str = "legal and real-estate"
    effort: str = "medium"   # Claude only
    concurrency: int = 4
    log_dir: str = ""        # if set, every request/response is written here as .txt
    cache_file: str = ""     # JSON file of earlier translations (reused instead of paying again)
    ocr: bool = False        # some pages are scans: tell the model to expect OCR errors
    document: str = ""       # file name shown in the credit usage log
    on_usage: Optional[Callable] = None  # receives the running token and cost totals
    token_values: Optional[dict] = None  # {segment id: protected figures}; used by local translation models only
    gate: Optional[object] = None  # BudgetGate: asks the user before spending past the limit


class TranslationError(RuntimeError):
    pass


class CallLog:
    """Writes each AI call as call_001_request.txt / call_001_response.txt (API keys are never logged)."""

    def __init__(self, folder: str, s: "Settings"):
        self.dir = Path(folder) if folder else None
        self.s = s
        self.n = 0
        self.lock = threading.Lock()
        self.usage = UsageLog(folder, s.provider, s.model, s.document)
        self.usage.on_update = s.on_usage
        if self.dir:
            self.dir.mkdir(parents=True, exist_ok=True)

    def next(self) -> int:
        with self.lock:
            self.n += 1
            return self.n

    def _write(self, name: str, text: str, mode: str = "w") -> None:
        if not self.dir:
            return
        with self.lock, open(self.dir / name, mode, encoding="utf-8") as f:
            f.write(text)

    def request(self, n: int, system: str, payload: dict, attempt: str) -> None:
        ids = ", ".join(seg["id"] for seg in payload.get("segments", []))
        self._write(f"call_{n:03d}_request.txt", "\n".join([
            f"CALL {n:03d} - REQUEST    ({attempt})",
            f"time       : {datetime.now().isoformat(timespec='seconds')}",
            f"provider   : {self.s.provider}",
            f"model      : {self.s.model}",
            f"endpoint   : {self.s.base_url or 'provider default'}",
            f"languages  : {self.s.source_lang} -> {self.s.target_lang}",
            f"segments   : {len(payload.get('segments', []))}  [{ids}]",
            "", "=" * 30 + " SYSTEM PROMPT " + "=" * 30, system,
            "", "=" * 30 + " USER MESSAGE (JSON) " + "=" * 30,
            json.dumps(payload, ensure_ascii=False, indent=2), "",
        ]))

    def response(self, n: int, seconds: float, raw: str, meta: dict, error: str = "") -> None:
        self.usage.add(n, meta, error)
        lines = [
            f"CALL {n:03d} - RESPONSE",
            f"time       : {datetime.now().isoformat(timespec='seconds')}",
            f"duration   : {seconds:.2f} s",
        ]
        for k, v in (meta or {}).items():
            lines.append(f"{k:<11}: {v}")
        if error:
            lines += ["", "=" * 30 + " ERROR " + "=" * 30, error]
        lines += ["", "=" * 30 + " RAW RESPONSE " + "=" * 30, raw or "(no content)"]
        try:
            pretty = json.dumps(json.loads(_strip_fence(raw)), ensure_ascii=False, indent=2)
            lines += ["", "=" * 30 + " PARSED JSON " + "=" * 30, pretty]
        except Exception:  # noqa: BLE001
            pass
        self._write(f"call_{n:03d}_response.txt", "\n".join(lines) + "\n")

    def validation(self, n: int, notes: list[str]) -> None:
        if notes:
            self._write(f"call_{n:03d}_response.txt",
                        "\n" + "=" * 30 + " VALIDATION " + "=" * 30 + "\n" + "\n".join(notes) + "\n", mode="a")


def _digest(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


class TranslationCache:
    """Small JSON store: key -> translated text. Shared by all jobs, safe across threads."""
    _lock = threading.Lock()

    def __init__(self, path: str):
        self.path = Path(path)
        self.data: dict[str, str] = {}
        self.dirty = False
        with self._lock:
            if self.path.exists():
                try:
                    self.data = json.loads(self.path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    self.data = {}

    def _k(self, key: str) -> str:
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    def get(self, key: str) -> Optional[str]:
        return self.data.get(self._k(key))

    def put(self, key: str, value: str) -> None:
        self.data[self._k(key)] = value
        self.dirty = True

    def save(self) -> None:
        if not self.dirty:
            return
        with self._lock:
            current = {}
            if self.path.exists():
                try:
                    current = json.loads(self.path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    current = {}
            current.update(self.data)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(current, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)


def _strip_fence(text: str) -> str:
    return re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())


def _parse_items(raw: str) -> list[dict]:
    data = json.loads(_strip_fence(raw) or "{}")
    return data["translations"] if isinstance(data, dict) else data


def _parse_notes(raw: str) -> dict[str, str]:
    """review_notes of a response as {segment id: issue}. Optional: an answer without them is fine."""
    try:
        rows = json.loads(_strip_fence(raw)).get("review_notes") or []
        return {str(r["id"]): " ".join(str(r["issue"]).split())[:300] for r in rows if r.get("id") and r.get("issue")}
    except Exception:  # noqa: BLE001 - never fail a translation over this
        return {}


def _remember(raw: str, glossary: dict, established: dict, lock, folder: str) -> None:
    try:
        new = json.loads(_strip_fence(raw)).get("newly_established_terms") or []
        with lock:
            known = {k.casefold() for k in (*glossary, *established)}
            for t in new:
                a, b = str(t.get("source", "")).strip(), str(t.get("target", "")).strip()
                if a and b and a.casefold() not in known:
                    established[a] = b
                    known.add(a.casefold())
            if folder and established:
                Path(folder, "terms_established.txt").write_text(
                    "".join(f"{k} = {v}\n" for k, v in established.items()), encoding="utf-8")
    except Exception:  # noqa: BLE001 - never fail a translation over this
        pass


# --------------------------------------------------------------------------- providers
class Provider:
    def __init__(self, s: Settings):
        self.s = s

    def call(self, system: str, payload: dict) -> tuple[str, dict]:
        """Returns (raw response text, metadata such as token usage)."""
        raise NotImplementedError


class EchoProvider(Provider):
    """No AI: returns the source - used to check layout reconstruction for free."""

    def call(self, system, payload):
        items = [{"id": seg["id"], "text": seg["text"]} for seg in payload["segments"]]
        return json.dumps({"translations": items}, ensure_ascii=False), {"note": "layout check - no AI called"}


class AnthropicProvider(Provider):
    def __init__(self, s):
        super().__init__(s)
        import anthropic
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=s.api_key or None, max_retries=3, timeout=300)
        self.use_fallbacks = s.model in {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2",
                                         "claude-fable-5-1", "claude-opus-5"}

    def call(self, system, payload):
        kwargs = dict(
            model=self.s.model,
            max_tokens=16000,
            system=system,
            messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
        )
        if self.s.effort and not self.s.model.startswith("claude-haiku-4"):
            kwargs["output_config"]["effort"] = self.s.effort
        if self.use_fallbacks:
            try:
                resp = self.client.beta.messages.create(betas=["server-side-fallback-2026-07-01"],
                                                        fallbacks="default", **kwargs)
            except self.anthropic.BadRequestError as e:
                if "fallback" not in str(e).lower():
                    raise
                self.use_fallbacks = False
                resp = self.client.messages.create(**kwargs)
        else:
            resp = self.client.messages.create(**kwargs)
        text = next((b.text for b in resp.content if b.type == "text"), "")
        meta = {"model used": resp.model, "stop reason": resp.stop_reason,
                "tokens in": resp.usage.input_tokens, "tokens out": resp.usage.output_tokens,
                "cache read": getattr(resp.usage, "cache_read_input_tokens", 0) or 0,
                "cache write": getattr(resp.usage, "cache_creation_input_tokens", 0) or 0}
        if resp.stop_reason == "refusal":
            raise TranslationError("Claude declined this batch (refusal).", text, meta)
        if resp.stop_reason == "max_tokens":
            raise TranslationError("response cut off (max_tokens)", text, meta)
        return text, meta


def gemini_reasoning(s: "Settings") -> str:
    """How much Gemini may 'think' before answering. Thinking tokens are billed as (expensive) output tokens.
    GEMINI_REASONING_EFFORT = minimal | low | medium | high sets it for every language; "off" sends nothing.
    Unset: "low" for languages that are not locked, nothing for Dutch and Italian (their behaviour stays as it was)."""
    if s.provider != "gemini":
        return ""
    import os
    raw = os.environ.get("GEMINI_REASONING_EFFORT", "").strip().lower()
    if raw:
        return "" if raw in ("off", "none", "default") else raw
    if {s.source_lang, s.target_lang} & {"nl", "it"}:
        return ""
    return "low"


class OpenAIProvider(Provider):
    def __init__(self, s):
        super().__init__(s)
        import openai
        self.client = openai.OpenAI(api_key=s.api_key or "none", base_url=s.base_url or None,
                                    max_retries=3, timeout=300)
        self.strict = s.provider in ("openai", "gemini")

    def call(self, system, payload):
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        if self.strict:
            fmt = {"type": "json_schema", "json_schema": {"name": "translations", "strict": True, "schema": SCHEMA}}
        else:
            fmt = {"type": "json_object"}
        kwargs = dict(model=self.s.model, messages=messages, response_format=fmt)
        effort = gemini_reasoning(self.s)
        if effort and not getattr(self, "_no_reasoning", False):
            kwargs["reasoning_effort"] = effort           # caps Gemini "thinking" tokens, which are billed as output
        try:
            resp = self.client.chat.completions.create(**kwargs)
        except Exception as e:  # noqa: BLE001
            msg = str(e).lower()
            if "reasoning_effort" in kwargs and ("reasoning" in msg or "thinking" in msg) and "400" in msg + str(getattr(e, "status_code", "")):
                self._no_reasoning = True                # this model does not accept the cap: continue exactly as before
                kwargs.pop("reasoning_effort")
                resp = self.client.chat.completions.create(**kwargs)
            else:
                raise
        choice = resp.choices[0]
        content = choice.message.content or ""
        u = resp.usage
        tin, tout = getattr(u, "prompt_tokens", None), getattr(u, "completion_tokens", None)
        cached = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
        if isinstance(tin, int):
            # billed output includes thinking tokens, which some APIs only show in the total
            tout = max(tout or 0, (getattr(u, "total_tokens", 0) or 0) - tin)
            tin -= cached
        meta = {"model used": resp.model, "finish reason": choice.finish_reason,
                "tokens in": "?" if tin is None else tin, "tokens out": "?" if tout is None else tout,
                "cache read": cached}
        if getattr(choice.message, "refusal", None):
            raise TranslationError(f"model refused: {choice.message.refusal}", content, meta)
        if choice.finish_reason == "length":
            raise TranslationError("response cut off (length)", content, meta)
        return content, meta


GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai/"


def make_provider(s: Settings) -> Provider:
    if s.provider == "none":
        return EchoProvider(s)
    if s.provider == "anthropic":
        return AnthropicProvider(s)
    if s.provider == "openai":
        return OpenAIProvider(s)
    if s.provider == "gemini":
        s.base_url = s.base_url or GEMINI_BASE
        return OpenAIProvider(s)
    if s.provider == "compatible":
        if not s.base_url:
            raise TranslationError("An OpenAI-compatible provider needs a base URL.")
        return OpenAIProvider(s)
    if s.provider == "local":
        s.base_url = s.base_url or local_llm.DEFAULT_URL
        if local_llm.family(s.model) == "generic":       # an ordinary chat model: the normal prompt with all the rules
            return OpenAIProvider(s)
        return local_llm.LocalProvider(s, LANGUAGES)
    raise TranslationError(f"Unknown provider {s.provider}")


# --------------------------------------------------------------------------- batching
def _batches(items: list[dict], max_chars=5000, max_items=40):
    cur, size = [], 0
    for it in items:
        n = len(it["text"])
        if cur and (size + n > max_chars or len(cur) >= max_items):
            yield cur
            cur, size = [], 0
        cur.append(it)
        size += n
    if cur:
        yield cur


def translate_segments(segments: list[dict], s: Settings,
                       progress: Optional[Callable[[int, int], None]] = None) -> tuple[dict, dict]:
    """segments: [{id, text}] in reading order (text already protected).
    Returns ({id: translated_text}, {id: [problems]})."""
    provider = make_provider(s)
    log = CallLog(s.log_dir, s)
    glossary = dict(s.glossary or {})
    system = build_system_prompt(s.source_lang, s.target_lang, glossary, s.domain, s.ocr)
    profile = languages.get(s.source_lang)
    if profile and s.target_lang == "en":
        system += "\n" + profile.PROMPT_RULES
    from ..languages import nl
    dutch = nl.direction(s.source_lang, s.target_lang)
    if s.source_lang == "en" and s.target_lang == "nl":
        system += "\n" + nl.TO_DUTCH
    if s.source_lang == "en" and s.target_lang == "pl":  # pl -> en arrives through the source-language profile above
        from ..languages import pl as polish_rules
        system += "\n" + polish_rules.TO_POLISH
    if s.source_lang == "en" and s.target_lang == "sv":  # sv -> en arrives through the source-language profile above
        from ..languages import sv as swedish_rules
        system += "\n" + swedish_rules.TO_SWEDISH
    if s.source_lang == "en" and s.target_lang == "fr":  # fr -> en arrives through the source-language profile above
        from ..languages import fr as french_rules
        system += "\n" + french_rules.TO_FRENCH
    if s.source_lang == "en" and s.target_lang == "tr":  # tr -> en arrives through the source-language profile above
        from ..languages import tr as turkish_rules
        system += "\n" + turkish_rules.TO_TURKISH
    from ..languages import ar
    arabic = ar.direction(s.source_lang, s.target_lang)
    if arabic and s.target_lang == "ar":                 # ar -> en arrives through the source-language profile above
        system += "\n" + ar.TO_ARABIC
    from ..languages import ru
    russian = ru.direction(s.source_lang, s.target_lang)
    if russian and s.target_lang == "ru":                # ru -> en arrives through the source-language profile above
        system += "\n" + ru.TO_RUSSIAN
    system += MANDATORY_RULES                            # the client's rulebook: every language, always last
    if s.target_lang == "en" and s.source_lang != "en":
        system += ENGLISH_FIGURES_RULES
    if russian:                                          # Russian only: the client's Russian prompts win over the rulebook
        system += ru.PRECEDENCE + (ru.PRECEDENCE_TO_RUSSIAN if s.target_lang == "ru" else ru.PRECEDENCE_TO_ENGLISH)
    if arabic:                                           # Arabic only: the client's Arabic modules win over the rulebook
        system += ar.PRECEDENCE_TO_ARABIC if s.target_lang == "ar" else ar.PRECEDENCE_TO_ENGLISH
    validator = nl.validate if dutch and s.provider != "none" else check
    if russian and s.target_lang == "ru" and s.provider != "none":
        validator = ru.check                             # small numbers are visible to the AI there: they are compared
    order = {seg["id"]: i for i, seg in enumerate(segments)}
    by_id = {seg["id"]: seg for seg in segments}
    results: dict[str, str] = {}
    problems: dict[str, list[str]] = {}

    # ---- cache: never pay twice for the same segment (same model, languages, prompt and glossary)
    cache = TranslationCache(s.cache_file) if s.cache_file and s.provider != "none" else None
    ckey = lambda text: f"{s.provider}|{s.model}|{s.source_lang}|{s.target_lang}|{_digest(system + json.dumps(glossary, sort_keys=True, ensure_ascii=False))}|{text}"  # noqa: E731
    todo = segments
    if cache:
        todo = []
        hits = []
        for seg in segments:
            t = cache.get(ckey(seg["text"]))
            if t is not None and not validator(seg["text"], t):
                results[seg["id"]] = t
                hits.append(seg["id"])
            else:
                todo.append(seg)
        if hits and log.dir:
            (log.dir / "cache_hits.txt").write_text(
                f"{len(hits)} segment(s) reused from earlier translations - no AI call, no cost:\n"
                + "\n".join(f"{i}: {by_id[i]['text']}  =>  {results[i]}" for i in hits) + "\n", encoding="utf-8")
    notes_key = lambda text: "REVIEW NOTE|" + ckey(text)  # noqa: E731
    review: dict[str, str] = {}                           # segment id -> what the AI could not read with certainty
    if cache:
        for sid in results:
            if cache.get(notes_key(by_id[sid]["text"])):
                review[sid] = cache.get(notes_key(by_id[sid]["text"]))
    # a local translation model ignores notes and has already tried every way itself: asking again would change nothing
    once = s.provider == "local" and local_llm.family(s.model) != "generic"
    batches = list(_batches(todo, max_items=6) if once else _batches(todo))      # local: small steps, saved after each
    done = len(segments) - len(todo)
    log.usage.cached_segments = done
    if progress and done:
        progress(done, len(segments))

    save_lock = threading.Lock()

    established: dict[str, str] = {}  # terms chosen by the model on earlier batches
    terms_key = ckey("ESTABLISHED TERMS|" + s.document)
    if cache and s.document:          # a resumed or repeated job keeps the terms of its first pages
        established.update(json.loads(cache.get(terms_key) or "{}"))

    def context_for(batch):
        i = order[batch[0]["id"]]
        return [segments[j]["text"][:300] for j in range(max(0, i - 3), i)]

    def run(batch, note=None):
        """One AI call. Returns ({id: text}, call number)."""
        payload = {"context_before": context_for(batch), "segments": [{"id": b["id"], "text": b["text"]} for b in batch]}
        if note:
            payload["note"] = note
        # send only the terms that occur here; the user's list wins over the model's own choices
        text = " ".join(b["text"] for b in batch)
        with save_lock:
            locked = nl.find_exact(established, text) if dutch else {**terms_list.find(established, text), **terms_list.find(glossary, text)}
        if locked:
            payload["locked_glossary"] = locked
        if s.gate:
            s.gate.check(log.usage)
        n = log.next()
        log.request(n, system, payload, "retry of one segment" if note else f"batch of {len(batch)}")
        t0 = time.time()
        try:
            raw, meta = provider.call(system, payload)
        except TranslationError as e:
            raw, meta = (e.args[1], e.args[2]) if len(e.args) >= 3 else ("", {})
            log.response(n, time.time() - t0, raw, meta, error=str(e.args[0]))
            raise TranslationError(str(e.args[0])) from None
        except Exception as e:  # noqa: BLE001
            log.response(n, time.time() - t0, "", {}, error=f"{type(e).__name__}: {e}")
            raise
        try:
            out = _parse_items(raw)
        except Exception as e:  # noqa: BLE001
            log.response(n, time.time() - t0, raw, meta, error=f"Response is not valid JSON: {e}")
            raise json.JSONDecodeError(str(e), raw or "", 0) from None
        log.response(n, time.time() - t0, raw, meta)
        _remember(raw, glossary, established, save_lock, s.log_dir)
        found = _parse_notes(raw)
        with save_lock:
            for b in batch:
                review.pop(b["id"], None)
                if b["id"] in found:
                    review[b["id"]] = found[b["id"]]
        return {str(o.get("id")): str(o.get("text", "")) for o in out if isinstance(o, dict)}, n

    def broken_rules(sid, text):
        """Mandatory rules this translation seems to break (engine/rule_check.py)."""
        if s.provider == "none":
            return []
        src_text = by_id[sid]["text"]
        locked = nl.find_exact(established, src_text) if dutch else {**established, **glossary}
        return rule_check.findings(src_text, text, s.source_lang, s.target_lang, locked)

    def handle(batch):
        n = 0
        try:
            got, n = run(batch)
        except TranslationError as e:
            if len(batch) == 1:
                return {}, {batch[0]["id"]: [str(e)]}
            got = {}
        except json.JSONDecodeError:
            got = {}
        good, bad, notes = {}, [], []
        for b in batch:
            t = got.get(b["id"])
            if t is None:
                bad.append(b)
                notes.append(f"{b['id']}: missing in response -> will retry")
                continue
            p = validator(b["text"], t)
            if p:
                bad.append(b)
                notes.append(f"{b['id']}: {'; '.join(p)} -> will retry")
            else:
                good[b["id"]] = t
        if n:
            log.validation(n, notes or ["all segments OK"])
        errs = {}
        if once:
            errs = {b["id"]: ["the local model could not translate this block without losing a figure or mark"] for b in bad}
            bad = []
        # retry failures one by one with an explicit reminder
        for b in bad:
            try:
                got2, n2 = run([b], note="Previous answer was invalid. Return exactly this id and copy every ⟦n⟧ token "
                                         "exactly once; keep <b>/<i> tags balanced.")
                t = got2.get(b["id"])
                p = validator(b["text"], t) if t is not None else ["no translation returned"]
                log.validation(n2, [f"{b['id']}: {'; '.join(p)}" if p else f"{b['id']}: OK"])
                if p:
                    errs[b["id"]] = p
                    if t:
                        good[b["id"]] = t
                else:
                    good[b["id"]] = t
            except Stopped:
                break
            except Exception as e:  # noqa: BLE001
                errs[b["id"]] = [f"translation failed: {e}"]
        # a translation that seems to break a mandatory rule is asked for once more, with the reason
        for b in batch:
            sid = b["id"]
            broken = broken_rules(sid, good[sid]) if sid in good and sid not in errs and not once else []
            if not broken:
                continue
            old_note = review.get(sid)
            try:
                got3, n3 = run([b], note="Your previous translation of this segment seems to break the MANDATORY "
                                         "TRANSLATION RULES: " + "; ".join(broken) + ". Compare it with the source and "
                                         "translate it again, complete and exact. If it was already correct, return it "
                                         "unchanged. Previous translation: " + good[sid])
                t = got3.get(sid)
                left = broken_rules(sid, t) if t and not validator(b["text"], t) else None
                if left is not None and len(left) < len(broken):
                    good[sid] = t
                elif old_note:
                    review[sid] = old_note
                log.validation(n3, [f"{sid}: rule check: {'; '.join(broken)} -> "
                                    + ("corrected" if left == [] else "still to be checked by a person")])
            except Stopped:
                break
            except Exception:  # noqa: BLE001 - the first translation is kept and flagged below
                pass
        if cache:  # save at once, so paid work survives a pause, stop or restart
            with save_lock:
                for sid, t in good.items():
                    if sid not in errs:
                        cache.put(ckey(by_id[sid]["text"]), t)
                        if review.get(sid) or cache.get(notes_key(by_id[sid]["text"])):
                            cache.put(notes_key(by_id[sid]["text"]), review.get(sid, ""))
                if s.document and established:
                    cache.put(terms_key, json.dumps(established, ensure_ascii=False))
                cache.save()
        return good, errs

    if s.provider == "none":
        workers = 1
    else:
        workers = max(1, min(s.concurrency, len(batches) or 1))
    fatal: list[Exception] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = [ex.submit(handle, b) for b in batches]
        for f, b in zip(futures, batches):
            try:
                good, errs = f.result()
            except Stopped:
                good, errs = {}, {}
            except Exception as e:  # noqa: BLE001 - surfaced to the job
                fatal.append(e)
                good, errs = {}, {x["id"]: [f"translation failed: {e}"] for x in b}
            results.update(good)
            problems.update(errs)
            done += len(b)
            if progress:
                progress(done, len(segments))
    log.usage.finish()
    if s.gate and s.gate.stopped:
        raise Stopped()
    if fatal and not results:
        raise TranslationError(_friendly(fatal[0], s.model))
    for sid in by_id:
        if sid not in results:
            problems.setdefault(sid, ["not translated"])
    for sid, text in results.items():                    # what a person must look at (shown as a flag in the editor)
        notes = [f"Rule check: {m}" for m in broken_rules(sid, text)]
        if review.get(sid):
            notes.append(review[sid] if review[sid].startswith("Local model:") else f"Unclear source, please check: {review[sid]}")
        if notes:
            problems[sid] = problems.get(sid, []) + notes
    return results, problems


def _friendly(e: Exception, model: str = "") -> str:
    if isinstance(e, (TranslationError, local_llm.LocalServerError)):
        return str(e)
    msg = str(e)
    name = type(e).__name__
    if "AuthenticationError" in name or "401" in msg:
        return "The API key was rejected. Check the key in Settings."
    if "PermissionDenied" in name or "403" in msg:
        return "This API key has no access to the selected model."
    if "NotFound" in name or "404" in msg:
        m = f"“{model}” " if model else "The selected model "
        return (f"{m}isn't available for this API key (it may be retired). "
                "Pick another model from the Model list and try again.")
    if "RateLimit" in name or "429" in msg:
        return "The provider rate-limited the requests or the account has no credit left. Try again later."
    if "Connection" in name or "Timeout" in name:
        return "Could not reach the AI provider. Check the internet connection or base URL."
    return f"{name}: {msg[:300]}"


def list_models(provider: str, api_key: str, base_url: str = "") -> list[str]:
    if provider == "anthropic":
        import anthropic
        c = anthropic.Anthropic(api_key=api_key or None, timeout=20)
        return [m.id for m in c.models.list(limit=100)]
    if provider == "local":
        found = local_llm.list_local_models(base_url, api_key)
        if not found:
            raise TranslationError("The local server is running but has no model yet. Settings lists the download commands.")
        return found
    if provider in ("openai", "gemini", "compatible"):
        import openai
        url = base_url or (GEMINI_BASE if provider == "gemini" else None)
        c = openai.OpenAI(api_key=api_key or "none", base_url=url, timeout=20)
        ids = [m.id.removeprefix("models/") for m in c.models.list()]
        if provider == "openai":
            ids = [i for i in ids if re.match(r"^(gpt|o\d|chatgpt)", i) and not re.search(
                r"audio|realtime|tts|transcribe|image|search|embedding|instruct", i)]
        if provider == "gemini":
            ids = [i for i in ids if i.startswith("gemini") and "embedding" not in i]
        return sorted(ids, reverse=True)
    return []
