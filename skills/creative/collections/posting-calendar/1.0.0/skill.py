"""Posting calendar: real local times, real clock changes, drafts only."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field
from skills.creative.common import PLATFORMS, Strict


class Piece(Strict):
    name: str = Field(min_length=1, max_length=120)
    channel: str


class Input(Strict):
    pieces: list[Piece] = Field(min_length=1, max_length=200)
    first_day: date
    weekdays: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(min_length=1)
    times: list[time] = Field(min_length=1, max_length=6)
    zone: str
    skip: list[date] = []


class Slot(Strict):
    name: str
    channel: str
    local: str
    utc: str
    state: Literal["draft, needs your approval"]


class Output(Strict):
    slots: list[Slot]
    zone: str
    notes: list[str]


def run(inp: Input, ctx) -> dict:
    try:
        zone = ZoneInfo(inp.zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"{inp.zone} is not a known time zone. Use a name like America/New_York.") from None
    for p in inp.pieces:
        if p.channel not in PLATFORMS["platforms"]:
            raise ValueError(f"There is no channel called {p.channel}.")
    days = {"mon tue wed thu fri sat sun".split().index(d) for d in inp.weekdays}
    queues: dict[str, list[str]] = {}
    for p in inp.pieces:
        queues.setdefault(p.channel, []).append(p.name)
    slots, notes, day = [], [], inp.first_day
    while any(queues.values()) and (day - inp.first_day).days < 730:
        if day.weekday() in days and day not in inp.skip:
            for at in sorted(set(inp.times)):
                local = datetime.combine(day, at.replace(tzinfo=None), zone)
                utc = local.astimezone(timezone.utc)
                if utc.astimezone(zone).replace(tzinfo=None) != local.replace(tzinfo=None):
                    notes.append(f"{day} {at:%H:%M} does not exist in {inp.zone} because the clocks change. It was skipped.")
                    continue
                for channel, names in queues.items():
                    if names:
                        slots.append({"name": names.pop(0), "channel": channel, "local": local.isoformat(timespec="minutes"),
                                      "utc": utc.isoformat(timespec="minutes"), "state": "draft, needs your approval"})
        day += timedelta(days=1)
    if any(queues.values()):
        notes.append("Some pieces did not fit inside two years.")
    return {"slots": slots, "zone": inp.zone, "notes": notes}
