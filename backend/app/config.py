"""Paths, providers and API-key handling (keys live in the project's .env file)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv, set_key, unset_key

from .engine.local_llm import DEFAULT_URL, PRESETS

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"
STORAGE = Path(os.getenv("DOC_STORAGE", ROOT / "storage"))
JOBS_DIR = STORAGE / "jobs"
LOGS_DIR = Path(os.getenv("DOC_LOGS", ROOT / "LOG"))
FRONTEND_DIR = ROOT / "frontend"
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "100"))

JOBS_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)
if not ENV_FILE.exists():
    ENV_FILE.write_text("# API keys for Doc Translation Studio - keep this file private\n", encoding="utf-8")
load_dotenv(ENV_FILE, override=True)

PROVIDERS = [
    {
        "id": "anthropic", "label": "Claude", "vendor": "Anthropic", "key_env": "ANTHROPIC_API_KEY",
        "model_env": "ANTHROPIC_MODEL", "default_model": "claude-opus-5-5",
        "suggested": ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"],
        "key_hint": "sk-ant-…", "key_url": "https://platform.claude.com/settings/keys",
    },
    {
        "id": "openai", "label": "ChatGPT", "vendor": "OpenAI", "key_env": "OPENAI_API_KEY",
        "model_env": "OPENAI_MODEL", "default_model": "gpt-4.1-mini",
        "suggested": ["gpt-5", "gpt-5-mini", "gpt-4.1", "gpt-4.1-mini"],
        "key_hint": "sk-…", "key_url": "https://platform.openai.com/api-keys",
    },
    {
        "id": "gemini", "label": "Gemini", "vendor": "Google", "key_env": "GEMINI_API_KEY",
        "model_env": "GEMINI_MODEL", "default_model": "gemini-flash-latest",
        "suggested": ["gemini-flash-latest", "gemini-pro-latest", "gemini-3.5-flash", "gemini-3.1-pro-preview"],
        "key_hint": "AIza…", "key_url": "https://aistudio.google.com/apikey",
    },
    {
        "id": "compatible", "label": "Other API", "vendor": "Ollama, Mistral, DeepSeek…",
        "key_env": "COMPAT_API_KEY", "model_env": "COMPAT_MODEL", "base_url_env": "COMPAT_BASE_URL",
        "default_model": "", "suggested": [], "key_hint": "optional for local servers", "key_url": "",
    },
    {
        "id": "local", "label": "Local model", "vendor": "Offline",
        "key_env": "LOCAL_API_KEY", "model_env": "LOCAL_MODEL", "base_url_env": "LOCAL_BASE_URL",
        "default_model": "", "suggested": [p["name"] for p in PRESETS], "presets": PRESETS,
        "key_hint": "usually empty", "key_url": "",
    },
    {
        "id": "none", "label": "Layout check", "vendor": "No AI, free",
        "key_env": "", "model_env": "", "default_model": "layout-check", "suggested": [],
    },
]
PROVIDER_BY_ID = {p["id"]: p for p in PROVIDERS}


def reload_env() -> None:
    load_dotenv(ENV_FILE, override=True)


def api_key(provider: str) -> str:
    p = PROVIDER_BY_ID.get(provider, {})
    return os.getenv(p.get("key_env") or "_none_", "") if p.get("key_env") else ""


def base_url(provider: str) -> str:
    p = PROVIDER_BY_ID.get(provider, {})
    env = p.get("base_url_env")
    return (os.getenv(env, "") if env else "") or (DEFAULT_URL if provider == "local" else "")


def default_model(provider: str) -> str:
    p = PROVIDER_BY_ID.get(provider, {})
    return (os.getenv(p["model_env"], "") if p.get("model_env") else "") or p.get("default_model", "")


def configured(provider: str) -> bool:
    if provider in ("none", "local"):                    # no key; the server is checked when its models are listed
        return True
    if provider == "compatible":
        return bool(base_url(provider))
    return bool(api_key(provider))


def mask(key: str) -> str:
    if not key:
        return ""
    return key[:6] + "…" + key[-4:] if len(key) > 12 else "…" + key[-2:]


def save_provider_settings(provider: str, key: str | None, model: str | None, url: str | None) -> None:
    p = PROVIDER_BY_ID[provider]
    for env, val in ((p.get("key_env"), key), (p.get("model_env"), model), (p.get("base_url_env"), url)):
        if not env or val is None:
            continue
        val = val.strip()
        if val:
            set_key(str(ENV_FILE), env, val, quote_mode="never")
        else:
            unset_key(str(ENV_FILE), env)
            os.environ.pop(env, None)
    reload_env()


def provider_public(p: dict) -> dict:
    return {
        "id": p["id"], "label": p["label"], "vendor": p["vendor"], "configured": configured(p["id"]),
        "key_masked": mask(api_key(p["id"])), "model": default_model(p["id"]), "suggested": p["suggested"],
        "needs_key": bool(p.get("key_env")) and p["id"] not in ("compatible", "local"), "has_base_url": bool(p.get("base_url_env")),
        "base_url": base_url(p["id"]), "key_hint": p.get("key_hint", ""), "key_url": p.get("key_url", ""),
        "presets": p.get("presets", []),
    }
