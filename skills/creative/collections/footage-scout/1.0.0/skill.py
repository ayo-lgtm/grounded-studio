"""Footage scout: measures the real file, then offers the start point with the most usable movement."""
from __future__ import annotations

import re

import numpy as np
from skills.creative.common import Change, Doc, Strict, TimedShot, timeline

FPS, W, H = 4, 48, 48


class Input(Strict):
    doc: Doc
    shot: str
    timeline: list[TimedShot] = []


class Window(Strict):
    start: float
    end: float
    movement: float


class Output(Strict):
    clip_seconds: float
    needs_seconds: float
    cuts: list[float]
    black: list[float]
    frozen: list[float]
    windows: list[Window]
    note: str
    changes: list[Change]


def run(inp: Input, ctx) -> dict:
    times, _ = timeline(inp.doc, inp.timeline)
    hit = [(s, t) for s, t in zip(inp.doc["shots"], times) if s["id"] == inp.shot and s["scene"].get("asset")]
    if not hit:
        raise ValueError("Choose a scene that uses footage or a recording.")
    shot, t = hit[0]
    sc = shot["scene"]
    clip = ctx.media(sc["asset"])["probe"]["duration"]
    if clip > 1800:
        raise ValueError("Trim the clip to 30 minutes or less first.")
    need = t.duration * sc.get("speed", 1)
    raw, _ = ctx.ffmpeg(sc["asset"], "-an", "-vf", f"fps={FPS},scale={W}:{H},format=gray", "-f", "rawvideo")
    _, log = ctx.ffmpeg(sc["asset"], "-an", "-vf", "scale=320:-2,blackdetect=d=0.2:pix_th=0.05,freezedetect=n=-60dB:d=1,scdet=t=12", "-f", "null")
    frames = np.frombuffer(raw, np.uint8).reshape(-1, H, W).astype(np.float32)
    move = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2)) if len(frames) > 1 else np.zeros(1)
    cuts = [round(float(x), 1) for x in re.findall(r"lavfi\.scd\.time: ([\d.]+)", log)]
    black = [round(float(x), 1) for x in re.findall(r"black_start:([\d.]+)", log)]
    spans = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", log)]
    frozen = [round(float(x), 1) for x in re.findall(r"freeze_start: ([\d.]+)", log)]
    windows = []
    for i in range(int(max(0, clip - need) * 2) + 1):
        a = i / 2
        part = move[int(a * FPS):max(int(a * FPS) + 1, int((a + need) * FPS))]
        if not len(part) or any(a < e and s < a + need for s, e in spans):
            continue
        broken = sum(a + 0.3 < c < a + need - 0.3 for c in cuts) + sum(a <= f < a + need for f in frozen)
        windows.append({"start": a, "end": round(min(clip, a + need), 2), "movement": round(float(part.mean()) / (1 + broken), 1)})
    windows.sort(key=lambda w: (-w["movement"], w["start"]))
    top, changes = [], []
    for w in windows:
        if all(abs(w["start"] - o["start"]) >= 1 for o in top) and len(top) < 3:
            top.append(w)
    short = clip < need - 0.1
    note = "The clip is shorter than the scene, so its last frame will hold." if short else "No clean part is long enough." if not top else ""
    if top and not short and not shot["locked"] and top[0]["start"] != sc.get("trim_in", 0):
        changes.append(Change(shot=shot["id"], path="scene.trim_in", value=top[0]["start"], why="The part with the most clean movement"))
    return {"clip_seconds": round(clip, 2), "needs_seconds": round(need, 2), "cuts": cuts, "black": black, "frozen": frozen, "windows": top, "note": note, "changes": changes}
