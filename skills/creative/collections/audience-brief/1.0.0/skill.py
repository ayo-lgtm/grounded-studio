"""Audience brief: every claim in it comes from the brief or a checked fact."""
from __future__ import annotations

from skills.creative.common import Doc, Strict


class Input(Strict):
    doc: Doc


class Proof(Strict):
    say: str
    source: str


class Angle(Strict):
    angle: str
    idea: str
    tests: str
    rests_on: str


class Output(Strict):
    product: str
    audience: str
    pain: str
    promise: str
    offer: str
    proof: list[Proof]
    angles: list[Angle]
    gaps: list[str]


def run(inp: Input, ctx) -> dict:
    brief, kit = inp.doc["brief"], inp.doc["brand"]
    pick = {k: (brief.get(k) or kit.get(k) or "").strip() for k in ("audience", "pain", "promise", "offer")}
    facts = [f for f in (brief.get("facts") or kit.get("facts") or []) if f.get("say")]
    proof = [{"say": f["say"], "source": f["source"]} for f in facts if f.get("source")]
    gaps = [{"audience": "Who is this for?", "pain": "What problem do they feel today?", "promise": "What does the product do for them?",
             "offer": "What do they get if they act now?"}[k] for k, v in pick.items() if not v]
    gaps += [f"Where does this come from? {f['say']}" for f in facts if not f.get("source")]
    if not proof:
        gaps.append("Add at least one fact with its source, so the ad can prove something.")
    angles = []
    if pick["pain"]:
        angles.append({"angle": "Name the problem", "idea": pick["pain"], "tests": "Whether the problem alone stops the scroll", "rests_on": "Brief"})
    if proof:
        angles.append({"angle": "Show it first", "idea": proof[0]["say"], "tests": "Whether seeing it work beats explaining it", "rests_on": proof[0]["source"]})
    if pick["audience"]:
        angles.append({"angle": "Speak to the person", "idea": f"For {pick['audience'][0].lower() + pick['audience'][1:].rstrip('.')}.",
                       "tests": "Whether being recognised beats a problem", "rests_on": "Brief"})
    if pick["offer"]:
        angles.append({"angle": "Lead with the offer", "idea": pick["offer"], "tests": "Whether price or access is the real barrier", "rests_on": "Brief"})
    return {"product": brief.get("product") or kit["name"], **pick, "proof": proof, "angles": angles, "gaps": gaps}
