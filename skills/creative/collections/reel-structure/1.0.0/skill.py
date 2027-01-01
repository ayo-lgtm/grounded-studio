"""Reel structure: where each beat falls, and which beat is late, long or missing."""
from __future__ import annotations

from skills.creative.common import PLATFORMS, Change, Doc, Strict, TimedShot, timeline


class Input(Strict):
    doc: Doc
    timeline: list[TimedShot] = []


class Beat(Strict):
    shot: str
    purpose: str
    start: float
    end: float
    share: float


class Issue(Strict):
    shot: str
    at: float
    what: str


class Output(Strict):
    seconds: float
    timing: str
    beats: list[Beat]
    hook_done_at: float | None
    product_named_at: float | None
    cuts_per_10s: float
    issues: list[Issue]
    changes: list[Change]


def run(inp: Input, ctx) -> dict:
    doc = inp.doc
    times, how = timeline(doc, inp.timeline)
    total = times[-1].start + times[-1].duration
    first, last = doc["shots"][0], doc["shots"][-1]
    issues, changes, named = [], [], None
    name = doc["brand"]["name"].lower().split()[0]
    for s, t in zip(doc["shots"], times):
        hit = next((w.start for w in t.words if name in w.word.lower()), 0.0 if s["scene"]["type"] in {"reveal", "endcard"} else None)
        if named is None and hit is not None:
            named = round(t.start + hit, 2)
        if t.duration > 6:
            issues.append({"shot": s["id"], "at": round(t.start, 2), "what": f"Holds one picture for {t.duration:.1f} seconds. Split it or cut the line."})
        speech = t.words[-1].end if t.words else 0
        if t.words and t.duration - speech > 1.2:
            issues.append({"shot": s["id"], "at": round(t.start + speech, 2), "what": f"{t.duration - speech:.1f} quiet seconds after the line."})
            if not s["locked"]:
                changes.append(Change(shot=s["id"], path="hold", value=round(max(0.5, speech + 0.6), 2), why="Removes the quiet tail"))
    hook = round(times[0].words[-1].end, 2) if times[0].words else None
    if hook is None:
        issues.insert(0, {"shot": first["id"], "at": 0, "what": "The opening says nothing."})
    elif hook > 3.5:
        issues.insert(0, {"shot": first["id"], "at": 3.5, "what": f"The opening line ends at {hook:.1f} seconds. Aim for 3.5 or less."})
    if named is None or named > 8:
        issues.append({"shot": "", "at": 8, "what": f"{doc['brand']['name']} is not named in the first 8 seconds."})
    if last["scene"]["type"] != "endcard" or not last["scene"].get("cta"):
        issues.append({"shot": last["id"], "at": round(times[-1].start, 2), "what": "The ending does not ask for anything."})
    rule = PLATFORMS["platforms"].get(doc["brief"]["channel"], {}).get("seconds")
    if rule and not rule[0] <= total <= rule[1]:
        issues.append({"shot": "", "at": 0, "what": f"Runs {total:.0f} seconds. This channel takes {rule[0]} to {rule[1]}."})
    return {"seconds": round(total, 2), "timing": how, "hook_done_at": hook, "product_named_at": named, "cuts_per_10s": round((len(times) - 1) / total * 10, 1),
            "beats": [{"shot": s["id"], "purpose": s["purpose"], "start": round(t.start, 2), "end": round(t.start + t.duration, 2), "share": round(t.duration / total, 2)}
                      for s, t in zip(doc["shots"], times)], "issues": issues, "changes": changes}
