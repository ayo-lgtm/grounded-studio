"""Translation pack: lines out with limits, lines back in only when they pass."""
from __future__ import annotations

from grounded.production import planner
from pydantic import Field
from skills.creative.common import Change, Doc, Strict, TimedShot, numbers, timeline


class Input(Strict):
    doc: Doc
    language: str = Field(min_length=2, max_length=40)
    translations: dict[str, str] = {}
    timeline: list[TimedShot] = []


class Row(Strict):
    shot: str
    purpose: str
    line: str
    seconds: float
    words_at_most: int
    keep_exactly: list[str]


class Problem(Strict):
    shot: str
    why: str


class Output(Strict):
    language: str
    rows: list[Row]
    accepted: int
    problems: list[Problem]
    changes: list[Change]


def run(inp: Input, ctx) -> dict:
    times, _ = timeline(inp.doc, inp.timeline)
    name, rows, problems, changes = inp.doc["brand"]["name"], [], [], []
    known = {s["id"] for s in inp.doc["shots"]}
    problems += [{"shot": k, "why": "no such scene"} for k in inp.translations if k not in known]
    for s, t in zip(inp.doc["shots"], times):
        if not s["line"]:
            continue
        keep = ([name] if name.lower() in s["line"].lower() else []) + numbers(s["line"])
        # a line may run up to 20 percent longer than the original scene before it needs cutting
        room = t.duration * 1.2
        rows.append({"shot": s["id"], "purpose": s["purpose"], "line": s["line"], "seconds": round(t.duration, 2),
                     "words_at_most": int(room * planner.WORDS_PER_SECOND), "keep_exactly": keep})
        new = " ".join(inp.translations.get(s["id"], "").split())
        if not new:
            if inp.translations:
                problems.append({"shot": s["id"], "why": "not translated yet"})
            continue
        why = ("this scene is locked" if s["locked"] else
               f"it must keep {name}" if name in keep and name.lower() not in new.lower() else
               "its numbers are different" if sorted(numbers(new)) != sorted(numbers(s["line"])) else
               "it is longer than 400 characters" if len(new) > 400 else
               f"it takes about {planner.read_seconds(new)} seconds and the scene has room for {room:.1f}" if planner.read_seconds(new) > room else "")
        if why:
            problems.append({"shot": s["id"], "why": why})
        elif new != s["line"]:
            changes.append(Change(shot=s["id"], path="line", value=new, why=f"{inp.language} line"))
    return {"language": inp.language, "rows": rows, "accepted": len(changes), "problems": problems, "changes": changes}
