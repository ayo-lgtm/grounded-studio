"""Sound cue sheet: the cues match what the studio mixes, so the sheet and the file agree."""
from __future__ import annotations

from skills.creative.common import Change, Doc, Strict, TimedShot, timeline


class Input(Strict):
    doc: Doc
    timeline: list[TimedShot] = []


class Cue(Strict):
    at: float
    until: float
    sound: str
    why: str


class Output(Strict):
    cues: list[Cue]
    voice_share: float
    mood: str
    music_db: float
    why: str
    changes: list[Change]


def run(inp: Input, ctx) -> dict:
    doc = inp.doc
    times, _ = timeline(doc, inp.timeline)
    total, cues, spoken = times[-1].start + times[-1].duration, [], 0.0
    for s, t in zip(doc["shots"], times):
        if s["enter"] == "wipe":
            cues.append({"at": round(max(0, t.start - 0.17), 2), "until": round(t.start + 0.3, 2), "sound": "Sweep", "why": "Covers the wipe"})
        if s["scene"]["type"] in {"reveal", "endcard"}:
            cues.append({"at": round(t.start + 0.1, 2), "until": round(t.start + 0.6, 2), "sound": "Soft landing", "why": f"{s['purpose']} arrives"})
        if t.words and doc["voice"]["on"]:
            a, b = t.start + t.words[0].start, t.start + t.words[-1].end
            spoken += b - a
            cues.append({"at": round(a, 2), "until": round(b, 2), "sound": "Voice, music dips under it", "why": s["line"][:80]})
    cues.sort(key=lambda c: c["at"])
    share = round(spoken / total, 2)
    action = {s["scene"].get("action") for s in doc["shots"] if s["scene"]["type"] == "character"}
    screens = sum(s["scene"]["type"] == "screen" for s in doc["shots"])
    mood, why = (("focused", "Mostly screen recordings, so a steady pulse helps") if screens * 2 > len(doc["shots"]) else
                 ("warm", "A person in the kitchen or street leads, so keep it gentle") if action & {"walk", "stir"} and "squat" not in action else
                 ("steady", "Mixed scenes, so an even beat ties them together"))
    now = doc["music"]
    level = min(now["db"], -9) if share > 0.75 else now["db"]
    changes = []
    if now["mood"]:  # an empty mood means the person turned music off
        if now["mood"] != mood:
            changes.append(Change(path="music.mood", value=mood, why=why))
        if level != now["db"]:
            changes.append(Change(path="music.db", value=level, why=f"Someone is talking {share:.0%} of the time"))
    return {"cues": cues, "voice_share": share, "mood": mood, "music_db": level, "why": why, "changes": changes}
