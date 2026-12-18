"""Spending limit per document: no new API call starts once the limit is reached, until the user decides."""
from __future__ import annotations

import os
import threading


class Stopped(BaseException):
    """The user chose Stop. BaseException, so the retry code does not swallow it."""


class BudgetGate:
    def __init__(self, on_change):
        self.step = float(os.getenv("BUDGET_INR", "100"))
        self.rate = float(os.getenv("USD_INR", "93"))
        self.limit = self.step
        self.spent = 0.0
        self.waiting = self.paused = self.stopped = False
        self.cond = threading.Condition()
        self.on_change = on_change

    def state(self) -> dict:
        return {"waiting": self.waiting, "paused": self.paused,
                "spent_inr": round(self.spent, 2), "limit_inr": round(self.limit, 2)}

    def check(self, usage) -> None:
        """Called before every API call. Blocks while a decision is needed."""
        with self.cond:
            while not self.stopped:
                self.spent = usage.guard_usd() * self.rate
                if self.spent < self.limit:
                    return
                if not self.waiting:
                    self.waiting = True
                    self.on_change(self.state())
                self.cond.wait()
            raise Stopped()

    def decide(self, action: str) -> None:
        with self.cond:
            if action == "continue":
                self.limit = self.spent + self.step
                self.waiting = self.paused = False
            elif action == "pause":
                self.paused = True
            elif action == "stop":
                self.stopped, self.waiting, self.paused = True, False, False
            self.on_change(self.state())
            self.cond.notify_all()
