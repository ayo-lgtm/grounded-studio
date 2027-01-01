"""Plain-language edits: small known requests become exact changes; everything else is handed back."""
from __future__ import annotations

import re

from grounded.production import planner
from pydantic import Field
from skills.creative.common import Change, Doc, Strict, sentences

WORDS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
ORDINALS = {w: i for i, w in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1)}


class Input(Strict):
    doc: Doc
    request: str = Field(min_length=2, max_length=1000)


class Choice(Strict):
    shot: str
    ask: str


class Output(Strict):
    understood: list[str]
    keep: list[str]
    choices: list[Choice]
    not_understood: list[str]
    changes: list[Change]


def _targets(part: str, shots: list[dict]) -> tuple[list[dict], str]:
    m = re.search(r"\b(?:scene|shot)s?\s+(\d+|" + "|".join(WORDS) + r")\b", part) or re.search(r"\b(" + "|".join(ORDINALS) + r")\s+(?:scene|shot)\b", part)
    if m:
        w = m.group(1)
        n = int(w) if w.isdigit() else WORDS.get(w) or ORDINALS[w]
        return ([shots[n - 1]] if 1 <= n <= len(shots) else []), f"scene {n}"
    if re.search(r"\b(opening|hook|intro|start)\b", part):
        return [shots[0]], "the opening"
    if re.search(r"\b(ending|end card|close|call to action|cta|last (?:scene|shot))\b", part):
        return [shots[-1]], "the ending"
    return shots, "every scene"


def run(inp: Input, ctx) -> dict:
    doc, shots = inp.doc, inp.doc["shots"]
    parts = [p.strip() for p in re.split(r"[,;.]|\band\b|\bthen\b|\bbut\b", inp.request.lower()) if p.strip()]
    keep = []
    for name, pattern in (("voice", r"voice|narration|narrator"), ("music", r"music|score"), ("captions", r"captions?|subtitles?")):
        if any(re.search(r"\b(keep|retain|same|don't change|do not change|leave)\b", p) and re.search(pattern, p) for p in parts):
            keep.append(name)
    done, choices, lost, changes = [], [], [], []

    def change(shot: str | None, path: str, value, why: str) -> None:
        changes[:] = [c for c in changes if (c.shot, c.path) != (shot, path)]
        changes.append(Change(shot=shot, path=path, value=value, why=why))

    for p in parts:
        where, label = _targets(p, shots)
        if re.search(r"\b(keep|retain|same|leave|don't change|do not change)\b", p):
            if not re.search(r"voice|narrat|music|score|caption|subtitle", p):
                lost.append(p)
        elif not where:
            choices.append(Choice(shot="", ask=f"There is no {label}. This project has {len(shots)} scenes."))
        elif re.search(r"\b(replace|swap|change)\b", p) and label != "every scene":
            choices.append(Choice(shot=where[0]["id"], ask=f"What should {label} show instead? It is a {where[0]['scene']['type']} scene that says: {where[0]['line']}"))
        elif re.search(r"\b(caption|subtitle)s?\b", p):
            if "captions" in keep:
                continue
            m = re.search(r"\b(off|remove|hide|no|on|show|bigger|larger|smaller|higher|up|lower|down)\b", p)
            if not m:
                lost.append(p)
                continue
            w, size, y = m.group(1), doc["captions"].get("size", 78), doc["captions"].get("y", 0.775)
            if w in {"off", "remove", "hide", "no", "on", "show"}:
                change(None, "captions.on", w in {"on", "show"}, "You asked")
            elif w in {"bigger", "larger", "smaller"}:
                change(None, "captions.size", max(36, min(120, round(size * (0.85 if w == "smaller" else 1.18)))), "You asked")
            else:
                change(None, "captions.y", round(max(0.15, min(0.9, y + (-0.06 if w in {"higher", "up"} else 0.06))), 3), "You asked")
            done.append(p)
        elif re.search(r"\b(music|score)\b", p):
            if "music" in keep:
                continue
            mood = re.search(r"\b(steady|warm|focused|playful)\b", p)
            if mood:
                change(None, "music.mood", mood.group(1), "You asked")
            elif re.search(r"\b(off|remove|no)\b", p):
                change(None, "music.mood", "", "You asked")
            elif re.search(r"\b(quieter|lower|softer|down)\b", p):
                change(None, "music.db", max(-30, doc["music"]["db"] - 4), "You asked")
            elif re.search(r"\b(louder|up|higher)\b", p):
                change(None, "music.db", min(0, doc["music"]["db"] + 4), "You asked")
            else:
                lost.append(p)
                continue
            done.append(p)
        elif re.search(r"\b(voice|narration|narrator|speak|talk)", p) and re.search(r"\b(faster|quicker|slower)\b", p):
            if "voice" not in keep:
                step = -1 if "slower" in p else 1
                change(None, "voice.rate", max(-5, min(5, doc["voice"]["rate"] + step)), "You asked for a different speaking speed")
                done.append(p)
        elif m := re.search(r"\b(faster|quicker|snappier|shorter|tighter|punchier|slower|longer|calmer)\b", p):
            slow = m.group(1) in {"slower", "longer", "calmer"}
            for s in where:
                if s["locked"]:
                    choices.append(Choice(shot=s["id"], ask=f"“{s['purpose']}” is locked. Unlock it to change its pace."))
                    continue
                said = sentences(s["line"])
                if slow:
                    change(s["id"], "hold", round(min(60, max(s["hold"], planner.read_seconds(s["line"]) + 0.5) + 0.8), 2), f"Gives {label} more room")
                    continue
                if label != "every scene" and len(said) > 1:
                    change(s["id"], "line", said[0], f"Keeps the first sentence, so {label} lands sooner")
                line = said[0] if label != "every scene" and said else s["line"]
                change(s["id"], "hold", round(max(0.5, min(s["hold"], planner.read_seconds(line) + 0.5 if line else s["hold"] * 0.7)), 2), f"Cuts as soon as the line in {label} is said")
            done.append(p)
        else:
            lost.append(p)
    return {"understood": done, "keep": keep, "choices": choices, "not_understood": lost, "changes": changes}
