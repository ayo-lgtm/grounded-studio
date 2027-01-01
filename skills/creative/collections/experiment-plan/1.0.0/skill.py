"""Plan a fair test: one variable, named up front, with the size of test it needs."""
from __future__ import annotations

import math
from typing import Literal

from pydantic import Field
from skills.creative.common import Change, Doc, Strict, opening


class Input(Strict):
    doc: Doc
    vary: Literal["opening", "call to action", "length", "captions"]
    options: list[str] = Field(default=[], max_length=4)
    usual_rate: float = Field(default=0.01, gt=0, lt=0.5, description="The share of viewers who act today")
    smallest_lift: float = Field(default=0.3, ge=0.05, le=2, description="0.3 means you care about a 30 percent change or more")


class Version(Strict):
    name: str
    differs_by: str
    edits: list[Change]


class Output(Strict):
    question: str
    held_the_same: list[str]
    versions: list[Version]
    views_each: int
    decide_by: str
    stop_rule: str


def run(inp: Input, ctx) -> dict:
    doc, shots = inp.doc, inp.doc["shots"]
    versions = [{"name": "A", "differs_by": "As it is now", "edits": []}]
    if inp.vary == "opening":
        picks = [h for h in doc["hooks"] if h["id"] in inp.options or not inp.options and h["line"] != opening(doc)][:3]
        changes = [(h["angle"], [Change(shot=shots[0]["id"], path="line", value=h["line"], why="The one change"),
                                 Change(shot=shots[0]["id"], path="scene", value=h["scene"], why="The picture belongs to this opening")]) for h in picks]
    elif inp.vary == "call to action":
        if any(len(o) > 40 for o in inp.options):
            raise ValueError("A button can hold 40 characters.")
        changes = [(o, [Change(shot=shots[-1]["id"], path="scene.cta", value=o, why="The one change")]) for o in inp.options]
    elif inp.vary == "length":
        longest = [s for s in shots[1:-1] if s["purpose"] == "Show"]
        if len(longest) < 2:
            raise ValueError("The ad needs at least two middle scenes to test a shorter cut.")
        cut = longest[-1]
        changes = [(f"Without “{cut['line']}”", [Change(shot=cut["id"], path="line", value="", why="The one change"), Change(shot=cut["id"], path="hold", value=0.5, why="The scene becomes a half-second beat")])]
    else:
        changes = [("Captions off" if doc["captions"]["on"] else "Captions on", [Change(path="captions.on", value=not doc["captions"]["on"], why="The one change")])]
    if not changes:
        raise ValueError("Give at least one other version to test.")
    versions += [{"name": "BCDE"[i], "differs_by": d, "edits": e} for i, (d, e) in enumerate(changes)]
    p1, p2 = inp.usual_rate, min(0.99, inp.usual_rate * (1 + inp.smallest_lift))
    mid = (p1 + p2) / 2  # two-sided 5 percent error, 80 percent power
    n = ((1.96 * math.sqrt(2 * mid * (1 - mid)) + 0.8416 * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) / (p2 - p1)) ** 2
    same = [x for x in ("opening", "script after the opening", "voice", "music", "call to action", "captions", "audience", "budget", "start time") if x != inp.vary]
    return {"question": f"Does a different {inp.vary} change how many people act?", "held_the_same": same, "versions": versions, "views_each": math.ceil(n / 100) * 100,
            "decide_by": "Clicks or sign-ups for each view, chosen now and not after looking", "stop_rule": "Read the result once, when every version has that many views."}
