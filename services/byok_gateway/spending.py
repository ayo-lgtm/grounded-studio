"""Connects paid calls to the app-wide spending record in ``economics/spend``.

Without that record no real paid call is made. Each connection also has its own limits in the vault.
"""
from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .contract import Estimate, Fault, FaultCode

MAX_PRICE_AGE_DAYS = 90
WORKSPACE = "creative"


def is_current(est: Estimate, today: date | None = None) -> bool:
    today = today or date.today()
    return est.usd is not None and all(
        0 <= (today - date.fromisoformat(p.checked)).days <= MAX_PRICE_AGE_DAYS for p in est.prices)


class AppGuard:
    def __init__(self, path: Path | str):
        from economics.spend import estimate, guard  # the caller decides what a missing module means

        self._estimate, self._errors = estimate, guard
        self.guard = guard.SpendGuard(path)

    def quote(self, est: Estimate, provider: str, model: str) -> dict[str, Any]:
        book = {"max_age_days": MAX_PRICE_AGE_DAYS, "prices": {
            p.id: {"usd": p.usd, "unit": p.unit, "checked": p.checked, "source": p.source} for p in est.prices}}
        return self._estimate.quote([self._estimate.line(p.what, p.id, p.quantity) for p in est.prices],
                                    provider=provider, model=model, prices=book)

    def begin(self, key: str, project: str, quote: dict[str, Any], retry_of: str | None) -> None:
        """Hold the approved maximum and mark it as about to be sent."""
        try:
            if not self.guard.reserve(key, workspace=WORKSPACE, project=project, quote=quote,
                                      approved=quote["fingerprint"], retry_of=retry_of)["created"]:
                raise Fault(FaultCode.CONFLICT, "This request was already sent.")
            self.guard.start(key)
        except self._errors.SpendError as exc:
            raise Fault(FaultCode.BUDGET, str(exc)) from None

    def sent(self, key: str, provider_job: str) -> None:
        """The provider already has the job, so a bookkeeping error here must not look like a failed send."""
        try:
            self.guard.sent(key, provider_job)
        except (self._errors.SpendError, sqlite3.Error):
            pass  # the money is still held under this key, and settles the same way

    def finish(self, key: str, usd: float | None) -> None:
        """A real charge, or None to keep the full amount held until someone reads the bill."""
        if usd is not None:
            try:
                self.guard.settle(key, self._estimate.micros(usd))
            except self._errors.Conflict:
                if usd > 0:  # a real charge with no matching hold: nothing else is paid for until a person looks
                    self.guard.emergency_stop("A provider charge did not match the spending record.")
            return
        try:
            self.guard.lost_track(key, "The provider did not report a cost")
        except self._errors.Conflict:
            pass  # already waiting for an answer

    def nothing_charged(self, key: str) -> None:
        self.guard.release(key, provider_confirmed_no_charge=True)

    def sweep(self) -> None:
        self.guard.sweep()

    def status(self) -> dict[str, Any]:
        """The app-wide limits and what is used, in dollars."""
        s = self.guard.status(WORKSPACE)
        money = ("per_job", "per_project", "daily", "monthly")
        return {"paid_work": s["paid_work"], "stop_reason": s["stop_reason"],
                "limits": {k: v / 1e6 if k in money else v for k, v in s["limits"].items()},
                **{k: s[k] / 1e6 for k in ("used_today", "used_this_month", "held_now", "left")},
                "waiting_on_provider": s["waiting_on_provider"]}

    def set_limits(self, by: str, limits: dict[str, float]) -> dict[str, Any]:
        """Only for an explicit choice by the owner."""
        count = ("concurrent", "attempts")
        self.guard.set_limits(WORKSPACE, set_by=by, **{
            k: int(v) if k in count else self._estimate.micros(v) for k, v in limits.items()})
        return self.status()

    def stop(self, stopped: bool, by: str) -> None:
        self.guard.emergency_stop(f"Stopped by {by}") if stopped else self.guard.resume(by)


def check_entered_prices(config: dict[str, Any], names: tuple[str, ...]) -> None:
    """Prices a person typed in must be real numbers above zero, with the date they were read."""
    given = [n for n in names if n in config]
    if not given and "price_checked" not in config:
        return
    try:
        ok = len(given) == len(names) and all(0 < Decimal(config[n]) < 10_000 for n in names)
        date.fromisoformat(config["price_checked"])
    except (KeyError, ValueError, InvalidOperation):
        ok = False
    if not ok:
        raise Fault(FaultCode.INVALID_INPUT, "Enter the price as a number, with the date you read it.")


def price_total(prices: tuple[Any, ...]) -> float:
    return float(sum((Decimal(p.usd) * Decimal(p.quantity) for p in prices), Decimal(0)))
