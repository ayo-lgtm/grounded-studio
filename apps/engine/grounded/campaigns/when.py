"""Local times for the calendar. Clock changes are refused or asked about, never guessed."""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        try:
            ZoneInfo("Europe/London")
        except ZoneInfoNotFoundError:
            raise ValueError("This computer has no time zone list. Run: python -m pip install tzdata") from None
        raise ValueError(f"“{name}” is not a time zone. Use a name like Europe/London.") from None


def to_utc(local: str, tz: str, which: str | None = None) -> datetime:
    """Turn a wall-clock time into UTC. ``which`` is 'earlier' or 'later' for an hour that happens twice."""
    z = zone(tz)
    try:
        wall = datetime.fromisoformat(local)
    except ValueError:
        raise ValueError("Give the time like 2027-01-05T09:00.") from None
    if wall.tzinfo:
        raise ValueError("Give the local time without an offset, and the time zone separately.")
    first, second = wall.replace(tzinfo=z, fold=0), wall.replace(tzinfo=z, fold=1)
    utc = first.astimezone(timezone.utc)
    if utc.astimezone(z).replace(tzinfo=None) != wall:
        raise ValueError(f"{local} does not exist in {tz}, because the clocks go forward then. Pick another time.")
    if first.utcoffset() != second.utcoffset():
        if which not in {"earlier", "later"}:
            raise ValueError(f"{local} happens twice in {tz}, because the clocks go back. Choose earlier or later.")
        return (first if which == "earlier" else second).astimezone(timezone.utc)
    return utc


def show(at: datetime, tz: str) -> str:
    local = at.astimezone(zone(tz))
    return f"{local:%a} {local.day} {local:%b %Y, %H:%M} ({tz})"
