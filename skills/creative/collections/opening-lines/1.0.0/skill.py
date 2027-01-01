"""Opening lines: every line is either the brief's own words or a checked fact in a new order."""
from __future__ import annotations

import re

from grounded.production import brands, planner
from pydantic import Field
from skills.creative.common import Change, Doc, Strict, numbers, sentences


class Input(Strict):
    doc: Doc
    most: int = Field(default=4, ge=1, le=6)


class Opening(Strict):
    id: str
    angle: str
    line: str
    seconds: float
    rests_on: str


class Output(Strict):
    openings: list[Opening]
    left_out: list[str]
    changes: list[Change]


def lead(s: str) -> str:
    """Drop a joining word that only made sense after another line."""
    s = re.sub(r"^(then|and|so|also|but)\s+", "", s, flags=re.I)
    return s[0].upper() + s[1:]


def run(inp: Input, ctx) -> dict:
    doc, brief, kit = inp.doc, inp.doc["brief"], inp.doc["brand"]
    facts = [f for f in (brief.get("facts") or kit.get("facts") or []) if f.get("say") and f.get("source")]
    name, options = kit["name"], []
    for i, f in enumerate(facts[:3]):
        parts = sentences(f["say"])
        show = {"type": "kinetic", "tone": "light" if i % 2 else "dark", "emphasis": [max(re.findall(r"\w+", parts[0]), key=len)]}
        if i == 0:
            options.append(("proof", "Start with proof", planner.sentence(parts[0]), f["source"], show))
        elif i == 1:
            options.append(("before", "Before you scroll", f"Before you scroll. {planner.sentence(lead(parts[0]))}", f["source"], show))
        else:
            options.append(("one", "One thing to know", f"One thing about {name}. {planner.sentence(lead(parts[0]))}", f["source"], show))
    offer = (brief.get("offer") or kit.get("offer") or "").strip()
    if offer:
        options.append(("offer", "Lead with the offer", f"{name}. {planner.sentence(offer)}", "Offer in the brief", {"type": "reveal", "text": offer}))
    pain = sentences(brief.get("pain") or kit.get("pain") or "")
    if len(pain) > 1:
        options.append(("short", "Shortest version", pain[0], "Problem in the brief", {"type": "kinetic", "tone": "dark", "emphasis": [max(re.findall(r"\w+", pain[0]), key=len)]}))
    have = {h["line"].lower() for h in doc["hooks"]}
    ids = {h["id"] for h in doc["hooks"]}
    made, left, hooks = [], [], []
    for key, angle, line, source, scene in options:
        problems = [] if numbers(line) and source.startswith("Offer") else brands.claim_problems(line, kit)
        if line.lower() in have or f"h_x{key}" in ids:
            left.append(f"{angle}: the project already has this opening")
        elif problems:
            left.append(f"{angle}: {problems[0]}")
        elif len(made) < inp.most and len(doc["hooks"]) + len(hooks) < 12:
            have.add(line.lower())
            made.append({"id": f"h_x{key}", "angle": angle, "line": line, "seconds": planner.read_seconds(line), "rests_on": source})
            hooks.append({"id": f"h_x{key}", "angle": angle, "line": line, "pace": "", "why": f"Rests on: {source}"[:160], "scene": scene})
    changes = [Change(path="hooks", value=doc["hooks"] + hooks, why=f"Adds {len(hooks)} openings to choose from")] if hooks else []
    return {"openings": made, "left_out": left, "changes": changes}
