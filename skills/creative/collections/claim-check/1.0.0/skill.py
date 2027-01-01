"""Claim check: a wide net of wording that needs evidence or a person's decision."""
from __future__ import annotations

import re
from typing import Literal

from grounded.production import brands
from skills.creative.common import Doc, Strict

RULES = (
    ("promise", r"\b(guarantee[ds]?|always works|never fails?|100 ?%|risk[- ]free|instant(ly)? results?)\b", "Promises an outcome. Say what the product does instead."),
    ("best", r"\b(best|fastest|cheapest|leading|world[- ]class|only (app|tool|one)|no\.? ?1|number one)\b", "Compares with everyone else. It needs a dated source."),
    ("health", r"\b(cure[sd]?|treats?|heal(s|ing)?|lose weight|weight loss|burn(s|ing)? fat|anxiety|depression|diagnos\w+|pain[- ]free)\b", "Health claim. Have a qualified person review it."),
    ("legal", r"\b(win your case|legal advice|lawsuit|court[- ]ready|immigration status|legally binding)\b", "Legal claim. Have a lawyer review it."),
    ("security", r"\b(unhackable|fully secure|completely secure|bank[- ]level|military[- ]grade|hipaa|gdpr|soc ?2|certified|compliant)\b", "Security or compliance claim. It needs the actual report or certificate."),
    ("money", r"\b(make money|earn \$|passive income|double your|save thousands)\b", "Money claim. It needs typical results, not the best one."),
    ("testimonial", r"(\b(customers?|users?|people|everyone) (say|says|love|loves|trust)\b|[“\"][^”\"]{8,}[”\"]\s*[-–—]\s*[A-Z]|\bi (lost|made|saved|won)\b)", "Reads as an endorsement. You need the person's written permission and a real quote."),
    ("urgency", r"\b(last chance|only \d+ left|ends (today|tonight|soon)|hurry|before it'?s too late|limited time)\b", "Urgency must be true. Add the real end date or remove it."),
)


class Input(Strict):
    doc: Doc
    text: list[str] = []
    permissions_on_file: list[str] = []


class Finding(Strict):
    where: str
    kind: str
    words: str
    why: str
    level: Literal["block", "review"]
    source: str


class Output(Strict):
    clear: bool
    findings: list[Finding]
    sourced_lines: int
    unsourced_lines: int


def run(inp: Input, ctx) -> dict:
    doc, findings = inp.doc, []
    places = [(s["id"], t, s["source"]) for s in doc["shots"] for t in (s["line"], s["scene"].get("headline", ""), s["scene"].get("cta", ""), s["scene"].get("label", ""), s["scene"].get("text", "")) if t]
    places += [(h["id"], h["line"], "") for h in doc["hooks"] if h["id"] != doc["hook_id"]] + [(f"text {i}", t, "") for i, t in enumerate(inp.text, 1)]
    seen = set()
    for where, text, source in places:
        def add(kind: str, words: str, why: str, level: str) -> None:
            if (where, kind, words.lower()) not in seen:
                seen.add((where, kind, words.lower()))
                findings.append({"where": where, "kind": kind, "words": words, "why": why, "level": level, "source": source})
        for p in brands.claim_problems(text, doc["brand"]):
            if "do-not-say" in p:
                add("brand", p.split("”")[0].lstrip("“"), p, "block")
        for kind, pattern, why in RULES:
            for m in re.finditer(pattern, text, re.I):
                allowed = kind == "testimonial" and any(p and p.lower() in text.lower() for p in inp.permissions_on_file)
                if not allowed:
                    add(kind, m.group(0), why, "block" if kind == "testimonial" else "review")
        if m := re.search(r"\d[\d,.]*\s?(%|x\b|times\b|percent\b)", text, re.I):
            if not source:
                add("number", m.group(0), "A number claim needs a source.", "block")
    shown = [s for s in doc["shots"] if s["purpose"] == "Show" and s["line"]]
    return {"clear": not findings, "findings": findings, "sourced_lines": sum(bool(s["source"]) for s in shown), "unsourced_lines": sum(not s["source"] for s in shown)}
