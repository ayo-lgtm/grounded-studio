"""SQLite-backed FinOps Budget Enforcer, Idempotency Guard & GPU Lifecycle Watchdog."""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class BudgetError(RuntimeError):
    pass


class DuplicateJobError(BudgetError):
    pass


class EmergencySuspendedError(BudgetError):
    pass


@dataclass
class BudgetPolicy:
    max_per_job_usd: float = 5.0
    max_per_project_usd: float = 25.0
    max_daily_usd: float = 50.0
    max_monthly_usd: float = 200.0
    max_retries: int = 2
    max_concurrent_workers: int = 1
    max_job_duration_sec: int = 900
    gpu_idle_shutdown_sec: int = 600


class BudgetLedger:
    """Durable atomic budget ledger; never silently exceeds caps or drops failed-job costs."""

    def __init__(self, db_path: Path | str = ":memory:", policy: BudgetPolicy | None = None):
        self.db_path = str(db_path)
        self.policy = policy or BudgetPolicy()
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS ledger (
              idempotency_key TEXT PRIMARY KEY,
              project_id TEXT NOT NULL,
              user_id TEXT NOT NULL,
              model_id TEXT NOT NULL,
              status TEXT NOT NULL,
              reserved_usd REAL NOT NULL,
              actual_usd REAL NOT NULL DEFAULT 0.0,
              retries INT NOT NULL DEFAULT 0,
              started_at REAL NOT NULL,
              updated_at REAL NOT NULL,
              error TEXT
            );
            CREATE TABLE IF NOT EXISTS flags (
              key TEXT PRIMARY KEY,
              value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS gpu_workers (
              worker_id TEXT PRIMARY KEY,
              instance_type TEXT NOT NULL,
              state TEXT NOT NULL,
              started_at REAL NOT NULL,
              last_active_at REAL NOT NULL
            );
            """
        )
        self.conn.commit()

    def set_emergency_suspend(self, suspended: bool) -> None:
        self.conn.execute(
            "INSERT INTO flags (key, value) VALUES ('emergency_suspend', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ("1" if suspended else "0",),
        )
        self.conn.commit()

    def is_suspended(self) -> bool:
        row = self.conn.execute("SELECT value FROM flags WHERE key='emergency_suspend'").fetchone()
        return bool(row and row["value"] == "1")

    def _sum_spend(self, where: str, params: tuple[Any, ...]) -> float:
        row = self.conn.execute(
            f"SELECT COALESCE(SUM(CASE WHEN status='reserved' THEN reserved_usd ELSE actual_usd END), 0.0) AS total "
            f"FROM ledger WHERE {where}",
            params,
        ).fetchone()
        return float(row["total"]) if row else 0.0

    def reserve(
        self,
        *,
        idempotency_key: str,
        project_id: str,
        user_id: str,
        model_id: str,
        amount_usd: float,
    ) -> dict[str, Any]:
        if self.is_suspended():
            raise EmergencySuspendedError("Emergency generation suspension is active")
        if amount_usd < 0:
            raise BudgetError("negative reservation refused")
        existing = self.conn.execute(
            "SELECT * FROM ledger WHERE idempotency_key=?", (idempotency_key,)
        ).fetchone()
        if existing:
            raise DuplicateJobError(f"Duplicate idempotency_key: {idempotency_key}")
        if amount_usd > self.policy.max_per_job_usd:
            raise BudgetError(
                f"Job estimate ${amount_usd:.4f} exceeds per-job cap ${self.policy.max_per_job_usd:.2f}"
            )
        proj_spend = self._sum_spend("project_id=?", (project_id,))
        if proj_spend + amount_usd > self.policy.max_per_project_usd:
            raise BudgetError(
                f"Project spend ${proj_spend + amount_usd:.4f} exceeds cap ${self.policy.max_per_project_usd:.2f}"
            )
        now = time.time()
        day_spend = self._sum_spend("started_at >= ?", (now - 86400,))
        if day_spend + amount_usd > self.policy.max_daily_usd:
            raise BudgetError(f"Daily spend cap ${self.policy.max_daily_usd:.2f} reached")
        month_spend = self._sum_spend("started_at >= ?", (now - 30 * 86400,))
        if month_spend + amount_usd > self.policy.max_monthly_usd:
            raise BudgetError(f"Monthly spend cap ${self.policy.max_monthly_usd:.2f} reached")
        self.conn.execute(
            "INSERT INTO ledger (idempotency_key, project_id, user_id, model_id, status, reserved_usd, started_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'reserved', ?, ?, ?)",
            (idempotency_key, project_id, user_id, model_id, round(amount_usd, 6), now, now),
        )
        self.conn.commit()
        return {"idempotency_key": idempotency_key, "status": "reserved", "reserved_usd": round(amount_usd, 6)}

    def commit(self, idempotency_key: str, actual_usd: float, *, status: str = "completed", error: str | None = None) -> None:
        """Finalize charge. Failed jobs still record their actual incurred spend."""
        self.conn.execute(
            "UPDATE ledger SET status=?, actual_usd=?, error=?, updated_at=? WHERE idempotency_key=?",
            (status, round(max(0.0, actual_usd), 6), error, time.time(), idempotency_key),
        )
        self.conn.commit()

    def record_retry(self, idempotency_key: str, extra_cost_usd: float = 0.0) -> int:
        row = self.conn.execute("SELECT retries, actual_usd FROM ledger WHERE idempotency_key=?", (idempotency_key,)).fetchone()
        if not row:
            raise BudgetError(f"Unknown job: {idempotency_key}")
        new_retries = int(row["retries"]) + 1
        if new_retries > self.policy.max_retries:
            raise BudgetError(f"Retry cap ({self.policy.max_retries}) reached for {idempotency_key}")
        self.conn.execute(
            "UPDATE ledger SET retries=?, actual_usd=?, updated_at=? WHERE idempotency_key=?",
            (new_retries, round(float(row["actual_usd"]) + max(0.0, extra_cost_usd), 6), time.time(), idempotency_key),
        )
        self.conn.commit()
        return new_retries

    def cancel(self, idempotency_key: str, incurred_usd: float = 0.0) -> None:
        self.commit(idempotency_key, incurred_usd, status="cancelled", error="cancelled_by_user")

    def register_worker(self, worker_id: str, instance_type: str, now: float | None = None) -> None:
        active = self.conn.execute("SELECT COUNT(*) AS c FROM gpu_workers WHERE state='running'").fetchone()["c"]
        if active >= self.policy.max_concurrent_workers:
            raise BudgetError(f"Max concurrent GPU workers ({self.policy.max_concurrent_workers}) reached")
        ts = now if now is not None else time.time()
        self.conn.execute(
            "INSERT INTO gpu_workers (worker_id, instance_type, state, started_at, last_active_at) "
            "VALUES (?, ?, 'running', ?, ?) ON CONFLICT(worker_id) DO UPDATE SET state='running', last_active_at=excluded.last_active_at",
            (worker_id, instance_type, ts, ts),
        )
        self.conn.commit()

    def sweep_idle_workers(self, now: float | None = None) -> list[str]:
        ts = now if now is not None else time.time()
        rows = self.conn.execute(
            "SELECT worker_id FROM gpu_workers WHERE state='running' AND (? - last_active_at) >= ?",
            (ts, self.policy.gpu_idle_shutdown_sec),
        ).fetchall()
        terminated = [r["worker_id"] for r in rows]
        for wid in terminated:
            self.conn.execute("UPDATE gpu_workers SET state='terminated' WHERE worker_id=?", (wid,))
        if terminated:
            self.conn.commit()
        return terminated

    def detect_stalled_jobs(self, now: float | None = None) -> list[str]:
        ts = now if now is not None else time.time()
        rows = self.conn.execute(
            "SELECT idempotency_key FROM ledger WHERE status='reserved' AND (? - started_at) > ?",
            (ts, self.policy.max_job_duration_sec),
        ).fetchall()
        return [r["idempotency_key"] for r in rows]

    def summary(self) -> dict[str, Any]:
        rows = self.conn.execute("SELECT status, COUNT(*) AS c, COALESCE(SUM(actual_usd), 0.0) AS s FROM ledger GROUP BY status").fetchall()
        by_status = {r["status"]: {"count": r["c"], "actual_usd": round(float(r["s"]), 6)} for r in rows}
        total_actual = self._sum_spend("status != 'reserved'", ())
        total_reserved = self._sum_spend("status = 'reserved'", ())
        running_workers = self.conn.execute("SELECT COUNT(*) AS c FROM gpu_workers WHERE state='running'").fetchone()["c"]
        return {
            "emergency_suspend": self.is_suspended(),
            "total_actual_usd": round(total_actual, 6),
            "total_reserved_usd": round(total_reserved, 6),
            "running_gpu_workers": running_workers,
            "by_status": by_status,
        }
