"""Cut rhythm: a wipe marks a turn in the story; two in a row mark nothing."""
from __future__ import annotations

from skills.creative.common import Change, Doc, Strict, TimedShot, timeline


class Input(Strict):
    doc: Doc
    timeline: list[TimedShot] = []


class Join(Strict):
    after: str
    before: str
    at: float
    kind: str
    why: str


class Output(Strict):
    joins: list[Join]
    average_seconds: float
    note: str
    changes: list[Change]


def run(inp: Input, ctx) -> dict:
    shots = inp.doc["shots"]
    times, _ = timeline(inp.doc, inp.timeline)
    joins, changes, last = [], [], -9
    for i, (a, b) in enumerate(zip(shots, shots[1:])):
        turn = "the product appears" if b["scene"]["type"] == "reveal" else "the ad asks for something" if b["scene"]["type"] == "endcard" else ""
        kind = "wipe" if turn and i - last > 1 else "cut"
        why = turn or "same thought continues"
        if turn and kind == "cut":
            why = "a wipe just happened"
        if kind == "wipe":
            last = i
        joins.append({"after": a["id"], "before": b["id"], "at": round(times[i + 1].start, 2), "kind": kind, "why": why})
        # both sides must agree, or half a wipe is drawn
        if not a["locked"] and not b["locked"]:
            for shot, side in ((a, "leave"), (b, "enter")):
                if shot[side] != kind:
                    changes.append(Change(shot=shot["id"], path=side, value=kind, why=why))
    lengths = [t.duration for t in times]
    even = len(lengths) > 3 and max(lengths) - min(lengths) < 0.4
    return {"joins": joins, "average_seconds": round(sum(lengths) / len(lengths), 2), "note": "Every scene is the same length, which feels mechanical." if even else "", "changes": changes}
