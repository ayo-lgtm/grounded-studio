"""Pieces several skills share. A change here must keep every released skill's sample output the same."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Any

from grounded.production import document, planner
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from .library import Change

__all__ = ["Change", "Doc", "Strict", "Word", "TimedShot", "PLATFORMS", "timeline", "sentences", "numbers", "stamp", "opening"]

PLATFORMS: dict[str, Any] = json.loads((Path(__file__).parent / "shared" / "platforms.json").read_text(encoding="utf-8"))
Doc = Annotated[dict[str, Any], AfterValidator(document.clean)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Word(Strict):
    word: str = Field(max_length=200)
    start: float = Field(ge=0, le=36000)
    end: float = Field(ge=0, le=36000)


class TimedShot(BaseModel):
    """One row of pipeline.preflight()["shots"]. Extra keys from there are ignored."""
    id: str
    start: float
    duration: float
    words: list[Word] = []
    timing: str = "estimated"


def timeline(doc: dict[str, Any], given: list[TimedShot]) -> tuple[list[TimedShot], str]:
    """Measured times when the studio has them, otherwise reading-time estimates, and which one it was."""
    if given:
        if [t.id for t in given] != [s["id"] for s in doc["shots"]]:
            raise ValueError("The timing belongs to a different version of this project.")
        return given, "measured" if all(t.timing == "exact" for t in given if t.words) else "estimated"
    out, at = [], 0.0
    for s in doc["shots"]:
        words, spoken = s["line"].split(), planner.read_seconds(s["line"])
        dur = round(max(s["hold"], spoken + 0.5 if words else 0), 3)
        step = spoken / max(1, len(words))
        out.append(TimedShot(id=s["id"], start=round(at, 3), duration=dur, words=[
            Word(word=w, start=round(0.16 + i * step, 3), end=round(0.16 + (i + 1) * step, 3)) for i, w in enumerate(words)]))
        at += dur
    return out, "estimated"


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.?!])\s+", text.strip()) if s]


def numbers(text: str) -> list[str]:
    """Numbers as written, without thousands separators, so 1,200 and 1200 match."""
    return [n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)]


def stamp(seconds: float, sep: str) -> str:
    ms = round(seconds * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}{sep}{ms % 1000:03}"


def opening(doc: dict[str, Any]) -> str:
    """What the video actually opens with. The saved opening can be older than the edited first shot."""
    return doc["shots"][0]["line"]
