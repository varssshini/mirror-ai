"""Glossary: read an uploaded term list, and find which terms occur in a piece of text."""
from __future__ import annotations

import csv
import io
import re

HEADERS = {"source", "source term", "term", "original"}


def read_file(data: bytes, name: str) -> list[tuple[str, str]]:
    """.docx (two-column table or 'source = target' lines), .xlsx (first two columns), .csv, .tsv, .txt."""
    ext = name.lower().rsplit(".", 1)[-1]
    rows: list[list[str]] = []
    lines: list[str] = []
    if ext == "docx":
        from docx import Document
        doc = Document(io.BytesIO(data))
        rows = [[c.text for c in r.cells] for t in doc.tables for r in t.rows]
        lines = [p.text for p in doc.paragraphs]
    elif ext == "xlsx":
        from openpyxl import load_workbook
        for sheet in load_workbook(io.BytesIO(data), read_only=True, data_only=True):
            rows += [["" if v is None else str(v) for v in r] for r in sheet.iter_rows(values_only=True)]
    elif ext in ("csv", "tsv", "txt"):
        text = data.decode("utf-8-sig", errors="replace")
        if ext == "txt":
            lines = text.splitlines()
        else:
            delim = "\t" if ext == "tsv" else (";" if text.split("\n")[0].count(";") > text.split("\n")[0].count(",") else ",")
            rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    else:
        raise ValueError("Use a .docx, .xlsx, .csv, .tsv or .txt file for the word list.")
    for line in lines:
        parts = re.split(r"\s*(?:=>|=|→|\t)\s*", line.strip(), maxsplit=1)
        if len(parts) == 2:
            rows.append(parts)
    pairs = []
    for r in rows:
        if len(r) >= 2:
            a, b = " ".join(r[0].split()), " ".join(r[1].split())
            if a and b and a.casefold() not in HEADERS:
                pairs.append((a, b))
    return pairs


def find(terms: dict[str, str], text: str) -> dict[str, str]:
    """Terms that may occur in the text, including plural and other endings (loose on purpose)."""
    low = " ".join(text.casefold().split())
    out = {}
    for src, tgt in terms.items():
        words = src.casefold().split()
        if words and all((w[:-2] if len(w) > 5 else w) in low for w in words):
            out[src] = tgt
    return out
