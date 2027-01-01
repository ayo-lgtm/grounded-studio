"""Shot direction: pose times come from the studio's own rig, so the card matches what is drawn."""
from __future__ import annotations

from skills.creative.common import Change, Doc, Strict, TimedShot, timeline

# Seconds from the start of the shot, read off grounded.production.character (squat, walk, stir).
SQUAT = ((0.35, "Anticipation: a breath and a small rise"), (0.63, "Starts down"), (1.45, "Lowest point, weight held, effort in the face"),
         (1.64, "Drives up"), (2.24, "Passes standing height"), (2.65, "Settles and smiles"))
STIR = ((0.0, "Hand circles the pot, body follows"), (1.7, "Leans in"), (2.2, "Pleased look"), (3.3, "Back to stirring"))
CAMERA = {"kinetic": "Still frame; the type moves as the words are said", "character": "Slow push in with a slight drift", "screen": "Device rises into place, then follows the taps",
          "footage": "As filmed, cropped around the focus point", "reveal": "Still frame; the mark draws itself", "endcard": "Still frame; held long enough to read"}


class Input(Strict):
    doc: Doc
    timeline: list[TimedShot] = []


class Pose(Strict):
    at: float
    pose: str


class Card(Strict):
    number: int
    shot: str
    purpose: str
    seconds: float
    says: str
    shows: str
    camera: str
    poses: list[Pose]
    cut_in: str
    cut_out: str
    sound: str
    keep_the_same: list[str]


class Note(Strict):
    shot: str
    what: str


class Output(Strict):
    timing: str
    cards: list[Card]
    notes: list[Note]
    changes: list[Change]


def poses(action: str, seconds: float) -> list[tuple[float, str]]:
    if action == "squat":
        out, lap = [], 0.0
        while lap < seconds:
            out += [(round(lap + (t if not lap or t != 0.35 else 0.35), 2), p) for t, p in SQUAT if lap + t < seconds]
            lap += 2.3
        return list(dict(sorted(out, reverse=True)).items())[::-1]
    if action == "walk":
        return [(round(i * 0.52, 2), ("Left" if i % 2 else "Right") + " foot lands, weight moves over it") for i in range(int(seconds / 0.52) + 1)]
    return [(t, p) for t, p in STIR if t < seconds]


def run(inp: Input, ctx) -> dict:
    doc, cards, notes, changes = inp.doc, [], [], []
    times, how = timeline(doc, inp.timeline)
    people = [s["id"] for s in doc["shots"] if s["scene"]["type"] == "character"]
    before = None
    for i, (s, t) in enumerate(zip(doc["shots"], times), 1):
        sc = s["scene"]
        action = sc.get("action", "squat") if sc["type"] == "character" else ""
        shows = {"kinetic": "The line as large type", "character": f"The presenter: {action}", "screen": "The product recording in a device", "footage": "Your clip, full frame",
                 "reveal": f"{doc['brand']['name']} logo and description", "endcard": "Headline, button and disclaimer"}[sc["type"]]
        same = ["Brand colours and type"]
        if action and len(people) > 1:
            same += ["Same face, hair, clothes and proportions in every scene with the presenter", "Same direction of light"]
        if sc.get("asset"):
            same.append("Same recording and the same crop if it appears again")
        cards.append({"number": i, "shot": s["id"], "purpose": s["purpose"], "seconds": round(t.duration, 2), "says": s["line"], "shows": shows, "camera": CAMERA[sc["type"]],
                      "poses": [{"at": a, "pose": p} for a, p in poses(action, t.duration)] if action else [], "cut_in": s["enter"], "cut_out": s["leave"],
                      "sound": "Sweep on the wipe" if s["enter"] == "wipe" else "Soft landing" if sc["type"] in {"reveal", "endcard"} else "Music and voice", "keep_the_same": same})
        if action == "squat":
            into = (t.duration - 0.35) % 2.3
            if t.duration < 2.65 or 0.6 < into < 1.9:
                laps = max(1, round((t.duration - 0.35) / 2.3 + 0.35))
                want = round(0.4 + laps * 2.3, 2)
                notes.append({"shot": s["id"], "what": "The scene cuts away in the middle of the squat."})
                if not s["locked"] and want > t.duration:
                    changes.append(Change(shot=s["id"], path="hold", value=want, why="Lets the movement finish"))
        look = (sc["type"], sc.get("action"), sc.get("asset"), sc.get("trim_in"), sc.get("tone"))
        if look == before:
            notes.append({"shot": s["id"], "what": "Looks the same as the scene before it, so the cut will read as a jump."})
        before = look
    return {"timing": how, "cards": cards, "notes": notes, "changes": changes}
