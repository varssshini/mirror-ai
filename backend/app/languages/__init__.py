"""One file per source language (it.py = Italian). A language without a file behaves as before."""
import importlib
import importlib.util


def detect(text: str) -> str:
    """For Auto-detect: only recognises languages that have their own file."""
    it = get("it")
    return "it" if it.looks_like(text) else "auto"


def get(code: str):
    name = f"{__name__}.{code}"
    return importlib.import_module(name) if code.isalpha() and importlib.util.find_spec(name) else None
