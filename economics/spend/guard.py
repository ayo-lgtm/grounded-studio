"""The spending cap. Nothing paid may start without a reservation from here.

Paid work is off until the owner sets limits above zero. A reservation holds the
most a job can cost, so jobs running at once can never add up to more than the cap.

    reserved -> sending -> sent -> settled        the normal path
    reserved -> released | expired                never sent, costs nothing
    sending | sent -> unknown                     we lost track, full amount stays held
    sending | sent | unknown -> settled|released  after asking the provider

The cap covers what this app sends. It cannot see charges made outside the app.
"""
from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .estimate import fingerprint

HELD = ("reserved", "sending", "sent", "unknown")
RUNNING = ("reserved", "sending", "sent")
LIMITS = ("per_job", "per_project", "daily", "monthly", "concurrent", "attempts")


class SpendError(RuntimeError):
    """Base class. The message is safe to show to the person."""


class NotApproved(SpendError):
    pass


class OverLimit(SpendError):
    pass


class Stopped(SpendError):
    pass


class Conflict(SpendError):
    pass


SCHEMA = """
CREATE TABLE IF NOT EXISTS limits (
  workspace TEXT PRIMARY KEY, per_job INT NOT NULL, per_project INT NOT NULL, daily INT NOT NULL,
  monthly INT NOT NULL, concurrent INT NOT NULL, attempts INT NOT NULL,
  set_by TEXT NOT NULL, set_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS stop (id INT PRIMARY KEY CHECK (id = 1), reason TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (
  key TEXT PRIMARY KEY, workspace TEXT NOT NULL, project TEXT NOT NULL, provider TEXT NOT NULL,
  model TEXT NOT NULL, quote TEXT NOT NULL, state TEXT NOT NULL,
  held INT NOT NULL CHECK (held >= 0), actual INT CHECK (actual >= 0), provider_job TEXT,
  retry_of TEXT REFERENCES jobs(key), attempt INT NOT NULL, note TEXT,
  created REAL NOT NULL, changed REAL NOT NULL, settled REAL, accepted_ms INT,
  UNIQUE (provider, provider_job));
CREATE INDEX IF NOT EXISTS jobs_workspace ON jobs (workspace, state);
CREATE TABLE IF NOT EXISTS log (
  n INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, key TEXT, event TEXT NOT NULL, amount INT, note TEXT);
"""


def _amount(value, name="amount") -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a whole number of zero or more")
    return value


class SpendGuard:
    def __init__(self, path: Path | str, *, clock=time.time):
        self.path, self.clock = str(path), clock
        if self.path == ":memory:":
            raise ValueError("the spending record must be a file, so a restart cannot erase it")
        with self._open() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def _open(self):
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def _write(self):
        """Take the write lock before reading, so two requests cannot both see the same room left."""
        with self._open() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")

    def _log(self, db, event, key=None, amount=None, note=None):
        db.execute("INSERT INTO log (at, key, event, amount, note) VALUES (?,?,?,?,?)",
                   (self.clock(), key, event, amount, note))

    # Owner controls

    def set_limits(self, workspace: str, *, set_by: str, per_job: int, per_project: int, daily: int,
                   monthly: int, concurrent: int = 1, attempts: int = 2) -> None:
        """Money in millionths of a dollar. Call only for an explicit choice by the owner."""
        values = [_amount(v, n) for n, v in zip(LIMITS, (per_job, per_project, daily, monthly, concurrent, attempts))]
        with self._write() as db:
            db.execute("INSERT OR REPLACE INTO limits VALUES (?,?,?,?,?,?,?,?,?)",
                       (workspace, *values, set_by, self.clock()))
            self._log(db, "limits set", amount=monthly, note=f"{workspace} by {set_by}")

    def emergency_stop(self, reason: str) -> None:
        """Blocks every new reservation and every send. Jobs already sent must be canceled at the provider."""
        with self._write() as db:
            self._stop(db, reason)

    def _stop(self, db, reason):
        db.execute("INSERT OR IGNORE INTO stop VALUES (1, ?, ?)", (reason, self.clock()))
        self._log(db, "stopped", note=reason)

    def resume(self, by: str) -> None:
        with self._write() as db:
            db.execute("DELETE FROM stop")
            self._log(db, "resumed", note=by)

    # Job steps

    def reserve(self, key: str, *, workspace: str, project: str, quote: dict, approved: str,
                retry_of: str | None = None) -> dict:
        """Hold the quote's maximum. approved is the fingerprint of the quote the person said yes to.

        The same key with the same quote returns the first reservation, so a double click is safe.
        Check created before sending: only the caller that gets True may go on to start().
        """
        if quote.get("fingerprint") != fingerprint(quote) or approved != quote["fingerprint"]:
            raise NotApproved("The price or settings changed after approval. Please approve the new estimate.")
        if quote["unknown"] or quote["maximum"] is None:
            raise NotApproved("Part of this cost is unknown, so it cannot be approved yet.")
        amount = _amount(quote["maximum"])
        with self._write() as db:
            old = db.execute("SELECT * FROM jobs WHERE key=?", (key,)).fetchone()
            if old:
                if (old["workspace"], old["project"], old["quote"], old["retry_of"]) != (workspace, project, approved, retry_of):
                    raise Conflict("This job number was already used for something else.")
                return {**dict(old), "created": False, "created_at": old["created"]}
            self._check_running(db)
            limits = self._limits(db, workspace)
            attempt = self._attempt(db, retry_of, workspace, project, limits)
            used = self._used(db, workspace)
            checks = ((amount, limits["per_job"], "one job"),
                      (self._project_used(db, workspace, project) + amount, limits["per_project"], "this project"),
                      (used["day"] + amount, limits["daily"], "today"),
                      (used["month"] + amount, limits["monthly"], "this month"))
            for total, cap, name in checks:
                if cap == 0 or total > cap:
                    raise OverLimit(f"This would go past the limit for {name}." if cap else
                                    "Paid work is off. The owner has not approved a budget.")
            if used["running"] >= limits["concurrent"]:
                raise OverLimit("Another paid job is still running.")
            now = self.clock()
            db.execute("INSERT INTO jobs (key, workspace, project, provider, model, quote, state, held, retry_of, attempt, created, changed)"
                       " VALUES (?,?,?,?,?,?,'reserved',?,?,?,?,?)",
                       (key, workspace, project, quote["provider"], quote["model"], approved, amount, retry_of, attempt, now, now))
            self._log(db, "reserved", key, amount)
            row = self._job(db, key)
        return {**dict(row), "created": True, "created_at": row["created"]}

    def start(self, key: str) -> None:
        """Call just before the network request. Succeeds once per reservation."""
        with self._write() as db:
            self._check_running(db)
            self._move(db, key, ("reserved",), "sending")

    def sent(self, key: str, provider_job: str) -> None:
        """Save the provider's job number as soon as it is returned."""
        if not provider_job:
            raise ValueError("the provider's job number is required")
        with self._write() as db:
            try:
                self._move(db, key, ("sending", "unknown"), "sent", provider_job=provider_job)
            except sqlite3.IntegrityError:
                raise Conflict("That provider job number belongs to another job.") from None

    def lost_track(self, key: str, note: str) -> None:
        """A timeout or unclear answer. The money stays held until the provider confirms."""
        with self._write() as db:
            self._move(db, key, ("sending", "sent"), "unknown", note=note)

    def settle(self, key: str, actual: int) -> dict:
        """Record the real charge, including for failed work. Repeating the same charge changes nothing."""
        _amount(actual, "actual")
        with self._write() as db:
            job = self._job(db, key)
            if job["state"] == "settled":
                if job["actual"] != actual:
                    raise Conflict("This job was already settled with a different charge.")
                return dict(job)
            self._move(db, key, ("sending", "sent", "unknown"), "settled", actual=actual, settled=self.clock())
            self._log(db, "charged", key, actual)
            if actual > job["held"]:
                self._stop(db, "A provider charged more than the approved amount.")
            return dict(self._job(db, key))

    def release(self, key: str, *, provider_confirmed_no_charge: bool = False, note: str | None = None) -> None:
        """Give the money back. A job that may have been sent needs the provider's confirmation."""
        with self._write() as db:
            states = HELD if provider_confirmed_no_charge else ("reserved",)
            self._move(db, key, states, "released", note=note)

    def sweep(self, *, unsent_after: float = 900, unfinished_after: float = 3600) -> dict:
        """Run at startup and every few minutes. Returns jobs to look up at the provider."""
        now = self.clock()
        with self._write() as db:
            expired = [r["key"] for r in db.execute(
                "SELECT key FROM jobs WHERE state='reserved' AND changed < ?", (now - unsent_after,))]
            for key in expired:
                self._move(db, key, ("reserved",), "expired")
            late = [r["key"] for r in db.execute(
                "SELECT key FROM jobs WHERE state IN ('sending','sent') AND changed < ?", (now - unfinished_after,))]
            for key in late:
                self._move(db, key, ("sending", "sent"), "unknown", note="No result in time")
            ask = [dict(r) for r in db.execute(
                "SELECT key, provider, provider_job, held FROM jobs WHERE state='unknown' ORDER BY created")]
        return {"expired": expired, "ask_provider": ask}

    def accept(self, key: str, finished_seconds: float) -> None:
        """Mark a paid clip as kept, so cost per accepted clip includes the ones thrown away."""
        ms = round(finished_seconds * 1000)
        if ms <= 0:
            raise ValueError("finished_seconds must be above zero")
        with self._write() as db:
            if self._job(db, key)["state"] != "settled":
                raise Conflict("Only a settled job can be accepted.")
            db.execute("UPDATE jobs SET accepted_ms=? WHERE key=?", (ms, key))
            self._log(db, "accepted", key)

    # Reading

    def status(self, workspace: str) -> dict:
        with self._open() as db:
            limits, used = self._limits(db, workspace), self._used(db, workspace)
            stop = db.execute("SELECT reason FROM stop").fetchone()
            waiting = db.execute("SELECT COUNT(*) FROM jobs WHERE workspace=? AND state='unknown'", (workspace,)).fetchone()[0]
        left = min(max(0, limits["daily"] - used["day"]), max(0, limits["monthly"] - used["month"]))
        enabled = all(limits[k] > 0 for k in LIMITS)
        return {"paid_work": "stopped" if stop else "on" if enabled else "off", "stop_reason": stop["reason"] if stop else None,
                "limits": limits, "used_today": used["day"], "used_this_month": used["month"], "held_now": used["held"],
                "left": 0 if stop or not enabled else left, "waiting_on_provider": waiting}

    def report(self, workspace: str, project: str | None = None) -> dict:
        """Totals only. No prompts, file names or account details."""
        where, args = "workspace=?", [workspace]
        if project is not None:
            where, args = where + " AND project=?", [workspace, project]
        with self._open() as db:
            r = db.execute(f"SELECT COUNT(*) jobs, COALESCE(SUM(actual),0) spent, COUNT(accepted_ms) kept,"
                           f" COALESCE(SUM(accepted_ms),0) ms FROM jobs WHERE {where} AND state='settled'", args).fetchone()
            held = db.execute(f"SELECT COALESCE(SUM(held),0) FROM jobs WHERE {where} AND state IN {HELD}", args).fetchone()[0]
        return {"paid_jobs": r["jobs"], "accepted": r["kept"], "spent": r["spent"], "still_held": held,
                "per_accepted_clip": -(-r["spent"] // r["kept"]) if r["kept"] else None,
                "per_finished_minute": -(-r["spent"] * 60000 // r["ms"]) if r["ms"] else None}

    # Internals

    def _job(self, db, key):
        row = db.execute("SELECT * FROM jobs WHERE key=?", (key,)).fetchone()
        if not row:
            raise Conflict("There is no such job.")
        return row

    def _move(self, db, key, allowed, state, **fields):
        job = self._job(db, key)
        if job["state"] not in allowed:
            raise Conflict(f"This job is already {job['state']}.")
        fields = {"state": state, "changed": self.clock(), **{k: v for k, v in fields.items() if v is not None}}
        db.execute(f"UPDATE jobs SET {', '.join(k + '=?' for k in fields)} WHERE key=?", (*fields.values(), key))
        self._log(db, state, key, note=fields.get("note"))

    def _check_running(self, db):
        stop = db.execute("SELECT reason FROM stop").fetchone()
        if stop:
            raise Stopped(f"Paid work is stopped: {stop['reason']}")

    def _limits(self, db, workspace):
        row = db.execute("SELECT * FROM limits WHERE workspace=?", (workspace,)).fetchone()
        return {k: row[k] if row else 0 for k in LIMITS}

    def _attempt(self, db, retry_of, workspace, project, limits):
        if retry_of is None:
            return 1
        parent = self._job(db, retry_of)
        if (parent["workspace"], parent["project"]) != (workspace, project):
            raise Conflict("There is no such job.")
        if parent["state"] in HELD:
            raise Conflict("The last try has not been settled with the provider yet.")
        if db.execute("SELECT 1 FROM jobs WHERE retry_of=?", (retry_of,)).fetchone():
            raise Conflict("That try was already retried.")
        if parent["attempt"] + 1 > limits["attempts"]:
            raise OverLimit("This shot has used all of its tries.")
        return parent["attempt"] + 1

    def _used(self, db, workspace):
        """Held money always counts now. Settled money counts on the UTC day and month it settled, like the AWS bill."""
        now = datetime.fromtimestamp(self.clock(), timezone.utc)
        day = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
        r = db.execute(
            f"SELECT COALESCE(SUM(CASE WHEN state IN {HELD} THEN held END),0) held,"
            f" COALESCE(SUM(CASE WHEN state='settled' AND settled>=? THEN actual END),0) day,"
            f" COALESCE(SUM(CASE WHEN state='settled' AND settled>=? THEN actual END),0) month,"
            f" COALESCE(SUM(state IN {RUNNING}),0) running FROM jobs WHERE workspace=?", (day, month, workspace)).fetchone()
        return {"held": r["held"], "day": r["held"] + r["day"], "month": r["held"] + r["month"], "running": r["running"]}

    def _project_used(self, db, workspace, project):
        return db.execute(f"SELECT COALESCE(SUM(CASE WHEN state='settled' THEN actual WHEN state IN {HELD} THEN held END),0)"
                          " FROM jobs WHERE workspace=? AND project=?", (workspace, project)).fetchone()[0]
