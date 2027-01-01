"""Totals about this studio for the owner's own records, such as FounderLoop. A file on this computer, never sent.

Counts, times and money only: no project names, words, file names, people or account details.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

VERSION = 1


def _read(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def collect(data: Path, spend: dict[str, Any] | None = None, now: float | None = None) -> dict[str, Any]:
    source = data / "studio.db"
    if not source.is_file():
        raise ValueError(f"There is no studio in {data}.")
    db = _read(source)
    try:
        finished = [json.loads(r["evidence"]) for r in db.execute("SELECT evidence FROM exports WHERE quality='final'")]
        jobs = {r["state"]: r["n"] for r in db.execute("SELECT state, COUNT(*) n FROM jobs WHERE quality='final' GROUP BY state")}
        count = lambda sql: db.execute(sql).fetchone()[0]  # noqa: E731
        # From making the project to its first full-quality file.
        first = sorted(r[0] for r in db.execute("SELECT MIN(e.created) - p.created FROM exports e JOIN projects p ON p.id = e.project_id"
                                                " WHERE e.quality='final' GROUP BY p.id"))
        shots = [s for e in finished for s in e.get("segments", [])]
        return {
            "version": VERSION, "product": "Grounded Studio", "made_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
            "note": "Totals only. Costs are for Grounded Studio alone and are kept apart from every other product.",
            "projects": count("SELECT COUNT(*) FROM projects WHERE archived=0"), "projects_archived": count("SELECT COUNT(*) FROM projects WHERE archived=1"),
            "full_quality_exports": len(finished), "exports_failed": jobs.get("failed", 0), "exports_canceled": jobs.get("canceled", 0),
            "finished_seconds": round(sum(e.get("duration", 0) for e in finished), 1),
            "working_seconds": round(sum(e.get("seconds", 0) for e in finished), 1),
            "shots_drawn": sum(not s.get("reused") for s in shots), "shots_reused": sum(bool(s.get("reused")) for s in shots),
            "median_seconds_to_first_export": round(first[len(first) // 2], 1) if first else None,
            "paid_providers": spend or {"paid_jobs": 0, "spent_usd": 0.0, "still_held_usd": 0.0, "known": False},
            "not_measured": ["electricity", "this computer", "AWS charges", "the owner's time", "whether a finished video was good enough to use"],
        }
    finally:
        db.close()


def write(data: Path, dest: Path, spend: dict[str, Any] | None = None) -> dict[str, Any]:
    if dest.exists():
        try:
            mine = json.loads(dest.read_text(encoding="utf-8")).get("product") == "Grounded Studio"
        except (ValueError, AttributeError, OSError):
            mine = False
        if not mine:
            raise ValueError(f"{dest} is something else, so it was left alone.")
    made = collect(data, spend)
    dest.write_text(json.dumps(made, indent=2) + "\n", encoding="utf-8")
    return made
