"""Prepare the narration: safe spelling-out rules become the pronunciation list; names are questions."""
from __future__ import annotations

import re

from grounded.production import planner
from skills.creative.common import Change, Doc, Strict, TimedShot

ALPHABET = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "ay bee see dee ee eff gee aitch eye jay kay ell em en oh pee cue ar ess tee you vee double-you ex why zee".split()))
AS_WORDS = {"NASA", "SAAS", "FAQ", "OK", "NATO", "ASAP", "GIF", "PIN", "SIM", "RAM"}
UNITS = {"kg": "kilograms", "km": "kilometres", "cm": "centimetres", "mm": "millimetres", "lb": "pounds", "lbs": "pounds", "hr": "hour", "hrs": "hours", "mins": "minutes", "min": "minutes", "vs": "versus", "w/": "with"}


class Input(Strict):
    doc: Doc
    timeline: list[TimedShot] = []


class Line(Strict):
    shot: str
    seconds: float
    words_per_second: float
    pace: str


class Output(Strict):
    say: dict[str, str]
    ask: list[str]
    lines: list[Line]
    changes: list[Change]


def run(inp: Input, ctx) -> dict:
    doc = inp.doc
    table = dict(doc["brand"].get("pronounce", {}))
    have = {k.lower() for k in table}
    measured = {t.id: t for t in inp.timeline}
    say, ask, lines = {}, [], []
    for s in doc["shots"]:
        for i, raw in enumerate(s["line"].split()):
            w = re.sub(r"^\W+|[^\w/]+$", "", raw)
            if not w or w.lower() in have or w in say:
                continue
            if w.lower() in UNITS:
                say[w] = UNITS[w.lower()]
            elif re.fullmatch(r"(?:www\.)?[a-z0-9-]+\.(?:com|ai|app|io|co|org|net)", w, re.I):
                say[w] = re.sub(r"^www\.", "", w).replace("-", " dash ").replace(".", " dot ")
            elif re.fullmatch(r"[A-Z]{2,5}", w) and w not in AS_WORDS:
                say[w] = " ".join(ALPHABET[c] for c in w)
            elif re.search(r"[a-z][A-Z]", w) or (i and w[0].isupper() and not re.search(r"[.?!]$", s["line"].split()[i - 1]) and w[1:].islower() and len(w) > 3):
                if w not in ask:
                    ask.append(w)
        if s["line"]:
            n = len(s["line"].split())
            m = measured.get(s["id"])
            secs = m.words[-1].end - m.words[0].start if m and m.words else planner.read_seconds(s["line"])
            rate = round(n / max(0.1, secs), 2)
            lines.append({"shot": s["id"], "seconds": round(secs, 2), "words_per_second": rate, "pace": "too fast to follow" if rate > 3.6 else "slow" if rate < 1.6 else "comfortable"})
    changes = [Change(path="brand.pronounce", value={**table, **say}, why="So the voice says: " + ", ".join(say))] if say and len(table) + len(say) <= 60 else []
    return {"say": say, "ask": ask, "lines": lines, "changes": changes}
