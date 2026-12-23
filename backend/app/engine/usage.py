"""Credit usage log: tokens and estimated cost of the API calls made for one document.

Writes <log folder>/credit_usage.txt (one document, call by call) and adds one row per run to
LOG/credit_usage_all.csv. Prices come from pricing.json in the project folder."""
from __future__ import annotations

import csv
import json
import logging
import os
import re
import threading
from datetime import datetime
from pathlib import Path

log = logging.getLogger("usage")
PRICING_FILE = Path(__file__).resolve().parents[3] / "pricing.json"
_csv_lock = threading.Lock()


def _prices() -> dict:
    try:
        return json.loads(PRICING_FILE.read_text(encoding="utf-8")).get("models", {})
    except (OSError, ValueError, AttributeError):
        log.warning("could not read %s - costs will show as unknown", PRICING_FILE)
        return {}


def _int(v) -> int:
    return v if isinstance(v, int) else 0


class UsageLog:
    def __init__(self, folder: str, provider: str, model: str, document: str):
        self.dir = Path(folder) if folder else None
        self.provider, self.model, self.document = provider, model, document
        self.prices = _prices()
        self.calls: list[dict] = []
        self.cached_segments = 0
        self.lock = threading.Lock()
        self.on_update = None  # lets the app show the figures on screen

    def _cost(self, model: str, tin: int, tout: int, read: int, write: int):
        if self.provider in ("none", "local"):
            return 0.0
        # exact name, or the same name without a date suffix (never a loose prefix match)
        p = self.prices.get(model) or self.prices.get(re.sub(r"-(\d{8}|\d{4}-\d{2}-\d{2})$", "", model))
        if not p:
            return None
        return (tin * p["input"] + tout * p["output"] + read * p.get("cache_read", p["input"])
                + write * p.get("cache_write", p["input"])) / 1_000_000

    def add(self, n: int, meta: dict, error: str = "") -> None:
        meta = meta or {}
        model = str(meta.get("model used") or self.model).removeprefix("models/")
        reported = isinstance(meta.get("tokens in"), int)
        tin, tout = _int(meta.get("tokens in")), _int(meta.get("tokens out"))
        read, write = _int(meta.get("cache read")), _int(meta.get("cache write"))
        cost = self._cost(model, tin, tout, read, write) if reported or self.provider in ("none", "local") else None
        with self.lock:
            self.calls.append({"n": n, "model": model, "in": tin + read + write, "out": tout,
                               "cost": cost, "reported": reported, "error": error,
                               # unpriced model: count it at a high rate so the spending limit still works
                               "guard": cost if cost is not None else (tin * 4 + tout * 20) / 1_000_000})
            self._write_report("running")
            self._publish()

    def guard_usd(self) -> float:
        with self.lock:
            return sum(c["guard"] for c in self.calls)

    def _publish(self) -> None:
        if self.on_update:
            tin, tout, cost, unknown = self._totals()
            self.on_update({"tokens": tin + tout, "inr": round(cost * float(os.getenv("USD_INR", "93")), 2),
                            "not_priced": unknown})

    def _totals(self):
        tin = sum(c["in"] for c in self.calls)
        tout = sum(c["out"] for c in self.calls)
        known = sum(c["cost"] for c in self.calls if c["cost"] is not None)
        unknown = sum(1 for c in self.calls if c["cost"] is None and self.provider != "none")
        return tin, tout, known, unknown

    def _write_report(self, state: str) -> None:
        if not self.dir:
            return
        tin, tout, cost, unknown = self._totals()
        lines = [
            "CREDIT USAGE - ONE DOCUMENT",
            f"document        : {self.document}",
            f"updated         : {datetime.now():%Y-%m-%d %H:%M:%S}  ({state})",
            f"provider        : {self.provider}",
            f"model selected  : {self.model}",
            "",
            f"API calls       : {len(self.calls) if self.provider != 'none' else 0}",
            f"input tokens    : {tin:,}",
            f"output tokens   : {tout:,}",
            f"total tokens    : {tin + tout:,}",
            f"ESTIMATED COST  : USD {cost:.6f}" + (f"  (INCOMPLETE: {unknown} call(s) not priced)" if unknown else ""),
            f"COST IN RUPEES  : Rs {cost * float(os.getenv('USD_INR', '93')):.2f}",
            f"reused segments : {self.cached_segments} (from earlier translations, no charge)",
            "",
            f"{'call':<6}{'model':<30}{'input':>10}{'output':>10}{'cost USD':>13}  status",
        ]
        for c in sorted(self.calls, key=lambda c: c["n"]):
            price = "unknown" if c["cost"] is None else f"{c['cost']:.6f}"
            status = "ok" if not c["error"] else "ERROR: " + c["error"].splitlines()[0][:80]
            if not c["reported"] and self.provider != "none":
                status += " (no token count returned)"
            lines.append(f"{c['n']:<6}{c['model']:<30}{c['in']:>10,}{c['out']:>10,}{price:>13}  {status}")
        lines += ["", "Cost is estimated from the token counts and the prices in pricing.json.",
                  "Your provider's billing page is the final figure."]
        try:
            (self.dir / "credit_usage.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError:
            log.exception("could not write credit_usage.txt")

    def finish(self) -> None:
        """Final report, plus one row in the all-documents CSV."""
        if not self.dir:
            return
        with self.lock:
            self._write_report("finished")
            self._publish()
            tin, tout, cost, unknown = self._totals()
        path = self.dir.parent / "credit_usage_all.csv"
        try:
            with _csv_lock:
                new = not path.exists()
                with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
                    w = csv.writer(f)
                    if new:
                        w.writerow(["date", "document", "provider", "model", "api_calls", "input_tokens",
                                    "output_tokens", "estimated_cost_usd", "calls_not_priced",
                                    "reused_segments", "log_folder"])
                    name = "'" + self.document if self.document.startswith(("=", "+", "-", "@")) else self.document
                    w.writerow([f"{datetime.now():%Y-%m-%d %H:%M:%S}", name, self.provider, self.model,
                                len(self.calls) if self.provider != "none" else 0, tin, tout, f"{cost:.6f}",
                                unknown, self.cached_segments, self.dir.name])
        except OSError:
            log.exception("could not update %s (is it open in Excel?)", path)
