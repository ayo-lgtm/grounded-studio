"""Tighten the script: a fixed list of padding, so the meaning and every number stay put."""
from __future__ import annotations

import re

from grounded.production import planner
from skills.creative.common import Change, Doc, Strict, numbers

PADDING = (("in order to", "to"), ("due to the fact that", "because"), ("at this point in time", "now"), ("a large number of", "many"), ("is able to", "can"),
           ("are able to", "can"), ("make sure that you", "make sure you"), ("the fact that", "that"), ("for the purpose of", "for"), ("in the event that", "if"),
           ("as a matter of fact", ""), ("basically", ""), ("actually", ""), ("really", ""), ("very", ""), ("simply", ""), ("literally", ""), ("quite", ""))


class Input(Strict):
    doc: Doc


class Line(Strict):
    shot: str
    before_seconds: float
    after_seconds: float
    words_per_second: float
    removed: list[str]


class Output(Strict):
    lines: list[Line]
    before_seconds: float
    after_seconds: float
    target_seconds: float
    changes: list[Change]


def tighten(text: str) -> tuple[str, list[str]]:
    removed = []
    for long, short in PADDING:
        pattern = re.compile(rf"(?<![\w-]){long}(?![\w-]),?\s*" if not short else rf"(?<![\w-]){long}(?![\w-])", re.I)
        new = pattern.sub(short, text)
        if new != text:
            removed.append(long)
            text = new
    text = re.sub(r"\s+([.,?!])", r"\1", " ".join(text.split()))
    return re.sub(r"(^|[.?!]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text), removed


def run(inp: Input, ctx) -> dict:
    lines, changes = [], []
    for s in inp.doc["shots"]:
        new, removed = tighten(s["line"]) if s["line"] and not s["locked"] else (s["line"], [])
        if not removed or not re.search(r"\w", new) or numbers(new) != numbers(s["line"]):
            new, removed = s["line"], []
        before, after = planner.read_seconds(s["line"]), planner.read_seconds(new)
        lines.append({"shot": s["id"], "before_seconds": before, "after_seconds": after, "removed": removed,
                      "words_per_second": round(len(new.split()) / max(after, s["hold"], 0.1), 2)})
        if removed:
            changes.append(Change(shot=s["id"], path="line", value=new, why="Removes: " + ", ".join(removed)))
    return {"lines": lines, "before_seconds": round(sum(x["before_seconds"] for x in lines), 1), "after_seconds": round(sum(x["after_seconds"] for x in lines), 1),
            "target_seconds": inp.doc["brief"]["duration"], "changes": changes}
