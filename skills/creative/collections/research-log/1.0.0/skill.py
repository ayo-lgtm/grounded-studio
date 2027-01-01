"""Research log: nothing enters without a link and a date, and guesses stay labelled as guesses."""
from __future__ import annotations

from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from skills.creative.common import Strict, numbers
from pydantic import Field


class Entry(Strict):
    kind: Literal["trend", "competitor", "number"]
    statement: str = Field(min_length=3, max_length=600)
    url: str = Field(default="", max_length=2000)
    seen_on: date | None = None
    basis: Literal["observed", "guess"] = "observed"


class Input(Strict):
    entries: list[Entry] = Field(min_length=1, max_length=500)
    today: date
    stale_after_days: int = Field(default=60, ge=1, le=730)


class Kept(Strict):
    kind: str
    statement: str
    basis: str
    site: str
    url: str
    seen_on: date | None
    age_days: int | None
    stale: bool


class Refused(Strict):
    statement: str
    why: str


class Output(Strict):
    kept: list[Kept]
    refused: list[Refused]
    summary: str


def run(inp: Input, ctx) -> dict:
    kept, refused, seen = [], [], set()
    for e in inp.entries:
        link = urlsplit(e.url.strip())
        ok = link.scheme in {"http", "https"} and "." in (link.hostname or "")
        key = (e.kind, " ".join(e.statement.lower().split()))
        why = ("already in the list" if key in seen else
               "the date is in the future" if e.seen_on and e.seen_on > inp.today else
               "a guess cannot carry a number" if e.basis == "guess" and numbers(e.statement) else
               "it needs a link" if e.basis == "observed" and not ok else
               "it needs the date you saw it" if e.basis == "observed" and not e.seen_on else "")
        if why:
            refused.append({"statement": e.statement, "why": why})
            continue
        seen.add(key)
        age = (inp.today - e.seen_on).days if e.seen_on else None
        kept.append({"kind": e.kind, "statement": e.statement, "basis": e.basis, "site": link.hostname if ok else "", "url": e.url.strip() if ok else "",
                     "seen_on": e.seen_on, "age_days": age, "stale": age is not None and age > inp.stale_after_days})
    kept.sort(key=lambda k: (k["basis"] == "guess", k["stale"], k["age_days"] or 0))
    n = sum(k["basis"] == "observed" and not k["stale"] for k in kept)
    return {"kept": kept, "refused": refused, "summary": f"{n} current, {sum(k['stale'] for k in kept)} old, {sum(k['basis'] == 'guess' for k in kept)} guesses, {len(refused)} refused."}
