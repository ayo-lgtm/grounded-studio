"""Caption check: the cues the studio burns in are judged for reading; the files get broadcast-style lines."""
from __future__ import annotations

from skills.creative.common import PLATFORMS, Change, Doc, Strict, TimedShot, Word, stamp, timeline

FASTEST = 3.0  # words a second: 180 words a minute, the top of the BBC range


class Input(Strict):
    doc: Doc
    timeline: list[TimedShot] = []


class Issue(Strict):
    at: float
    shot: str
    what: str


class Output(Strict):
    timing: str
    cues: int
    issues: list[Issue]
    srt: str
    vtt: str
    changes: list[Change]


def cues(words: list[Word], most: int = 12, chars: int = 64) -> list[list[Word]]:
    out: list[list[Word]] = []
    for w in words:
        cur = out[-1] if out else []
        if not cur or len(cur) >= most or sum(len(x.word) + 1 for x in cur) + len(w.word) > chars or w.start - cur[-1].end > 0.6 or cur[-1].word[-1:] in ".?!":
            out.append([w])
        else:
            cur.append(w)
    return out


def two_lines(text: str) -> str:
    if len(text) <= 32:
        return text
    words = text.split()
    splits = [(abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))) - (12 if words[i - 1][-1] in ",;:" else 0), i) for i in range(1, len(words))]
    i = min(splits)[1] if splits else len(words)
    return "\n".join(x for x in (" ".join(words[:i]), " ".join(words[i:])) if x)


def run(inp: Input, ctx) -> dict:
    doc = inp.doc
    times, how = timeline(doc, inp.timeline)
    issues, rows, changes, end = [], [], [], 0.0
    for s, t in zip(doc["shots"], times):
        if s["line"] and not t.words:
            issues.append({"at": round(t.start, 2), "shot": s["id"], "what": "This line has no word times."})
        for a, b in zip(t.words, t.words[1:]):
            if b.start < a.start or a.end < a.start:
                issues.append({"at": round(t.start + b.start, 2), "shot": s["id"], "what": f"The word “{b.word}” is out of order."})
                break
        for cue in cues(t.words):
            a, z = t.start + cue[0].start, t.start + cue[-1].end
            rate = len(cue) / max(0.1, z - a)
            if z > t.start + t.duration + 0.02:
                issues.append({"at": round(z, 2), "shot": s["id"], "what": "The caption runs past its scene."})
            if a < end - 0.01:
                issues.append({"at": round(a, 2), "shot": s["id"], "what": "Two captions overlap."})
            if len(cue) > 3 and rate > FASTEST + 0.6:
                issues.append({"at": round(a, 2), "shot": s["id"], "what": f"{rate:.1f} words a second. Aim for {FASTEST:g} or slower."})
            end = z
            rows.append([a, z, two_lines(" ".join(w.word for w in cue))])
    for a, b in zip(rows, rows[1:]):  # hold a caption into a short gap so it does not flicker
        a[1] = b[0] if 0 <= b[0] - a[1] < 0.4 else a[1]
    shape = doc["format"]["aspect"]
    rule = PLATFORMS["platforms"].get(doc["brief"]["channel"])
    y = doc["captions"].get("y", 0.775 if shape == "9:16" else 0.875)
    if doc["captions"]["on"] and rule and rule["aspect"] == shape:
        lo, hi = rule["safe_zone"]["top"] + 0.05, 1 - rule["safe_zone"]["bottom"] - 0.03
        if not lo <= y <= hi:
            want = round(min(max(y, lo), hi), 3)
            issues.append({"at": 0, "shot": "", "what": f"Captions sit where {rule['label']} may place its own buttons."})
            changes.append(Change(path="captions.y", value=want, why=f"Moves captions clear of {rule['label']} buttons"))
    srt = "\n".join(f"{i}\n{stamp(a, ',')} --> {stamp(b, ',')}\n{x}\n" for i, (a, b, x) in enumerate(rows, 1))
    vtt = "WEBVTT\n\n" + "\n".join(f"{stamp(a, '.')} --> {stamp(b, '.')}\n{x}\n" for a, b, x in rows)
    return {"timing": how, "cues": len(rows), "issues": issues, "srt": srt, "vtt": vtt, "changes": changes}
