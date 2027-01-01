"""Follow the taps: one zoom per tap, with room to ease in and out."""
from __future__ import annotations

from pydantic import Field
from skills.creative.common import Change, Doc, Strict, TimedShot, timeline

EASE = 0.45  # the renderer takes this long to move in, and again to move out


class Tap(Strict):
    at: float = Field(ge=0, le=36000, description="Seconds into the recording")
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class Input(Strict):
    doc: Doc
    shot: str
    taps: list[Tap] = Field(min_length=1, max_length=200)
    scale: float = Field(default=1.6, ge=1.1, le=3)
    timeline: list[TimedShot] = []


class Zoom(Strict):
    at: float
    hold: float
    scale: float
    x: float
    y: float


class Output(Strict):
    zooms: list[Zoom]
    skipped: list[str]
    changes: list[Change]


def run(inp: Input, ctx) -> dict:
    times, _ = timeline(inp.doc, inp.timeline)
    found = [(s, t) for s, t in zip(inp.doc["shots"], times) if s["id"] == inp.shot]
    if not found or found[0][0]["scene"]["type"] != "screen":
        raise ValueError("Choose a screen recording scene.")
    shot, t = found[0]
    sc = shot["scene"]
    length = ctx.media(sc["asset"])["probe"]["duration"]
    zooms, skipped, free = [], [], 0.55  # the device is still arriving before this
    for tap in sorted(inp.taps, key=lambda k: k.at):
        if tap.at > length:
            raise ValueError(f"The tap at {tap.at:g} seconds is after the recording ends.")
        at = (tap.at - sc.get("trim_in", 0)) / sc.get("speed", 1)
        start = max(free, at - EASE)
        room = t.duration - EASE - start
        if at < 0 or at > t.duration:
            skipped.append(f"{tap.at:g}s: outside this scene")
        elif start > at + 0.15:
            skipped.append(f"{tap.at:g}s: too close to the tap before it")
        elif room < 0.9:
            skipped.append(f"{tap.at:g}s: too near the end to read")
        elif len(zooms) == 12:
            skipped.append(f"{tap.at:g}s: a scene can hold 12 zooms")
        else:
            hold = round(min(1.4, room), 2)
            zooms.append({"at": round(start, 2), "hold": hold, "scale": inp.scale, "x": tap.x, "y": tap.y})
            free = start + hold + EASE
    changes = [Change(shot=shot["id"], path="scene.zooms", value=zooms, why=f"Follows {len(zooms)} taps")] if zooms and not shot["locked"] else []
    return {"zooms": zooms, "skipped": skipped, "changes": changes}
