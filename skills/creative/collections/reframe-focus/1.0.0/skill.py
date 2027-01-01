"""Keep the subject in frame: one steady crop centre per scene, measured from the footage."""
from __future__ import annotations

from typing import Literal

import numpy as np
from skills.creative.common import Change, Doc, Strict, TimedShot, timeline

SHAPES = {"9:16": 9 / 16, "1:1": 1.0, "4:5": 0.8, "16:9": 16 / 9}
N = 64


class Input(Strict):
    doc: Doc
    aspect: Literal["9:16", "1:1", "4:5", "16:9"]
    timeline: list[TimedShot] = []


class Crop(Strict):
    shot: str
    kept: float
    focus: tuple[float, float]
    inside: float
    note: str


class Output(Strict):
    crops: list[Crop]
    changes: list[Change]


def run(inp: Input, ctx) -> dict:
    times, _ = timeline(inp.doc, inp.timeline)
    crops, changes = [], []
    for s, t in zip(inp.doc["shots"], times):
        sc = s["scene"]
        if sc["type"] != "footage":
            continue
        probe = ctx.media(sc["asset"])["probe"]
        have, want = probe["width"] / probe["height"], SHAPES[inp.aspect]
        kw, kh = min(1.0, want / have), min(1.0, have / want)
        start = min(sc.get("trim_in", 0), max(0, probe["duration"] - 0.5))
        raw, _ = ctx.ffmpeg(sc["asset"], "-an", "-ss", f"{start:.3f}", "-t", f"{max(1.0, t.duration * sc.get('speed', 1)):.3f}",
                            "-vf", f"fps=6,scale={N}:{N},format=gray", "-f", "rawvideo")
        frames = np.frombuffer(raw, np.uint8).reshape(-1, N, N).astype(np.float32)
        heat = np.abs(np.diff(frames, axis=0)).mean(axis=0) if len(frames) > 1 else np.zeros((N, N))
        heat = np.where(heat > max(2.0, float(np.percentile(heat, 75))), heat, 0)
        old = tuple(sc.get("focus", (0.5, 0.5)))

        def best(line: np.ndarray, keep: float, now: float) -> tuple[float, float]:
            n = max(1, round(keep * N))
            if n >= N or not line.sum():
                return now, 1.0
            sums = np.convolve(line, np.ones(n), "valid") / line.sum()
            good = np.flatnonzero(sums >= sums.max() - 0.01)
            i = int(good[len(good) // 2])
            return round((i + n / 2) / N, 2), float(sums[i])

        x, ix = best(heat.sum(axis=0), kw, old[0])
        y, iy = best(heat.sum(axis=1), kh, old[1])
        inside = round(ix * iy, 2)
        note = "Nothing is lost in this shape." if kw > 0.98 and kh > 0.98 else "No clear movement to follow." if not heat.sum() else \
            "The movement is wider than this shape, so part of it is cut off." if inside < 0.7 else ""
        move = inside >= 0.5 and max(abs(x - old[0]), abs(y - old[1])) > 0.03 and "Nothing" not in note
        crops.append({"shot": s["id"], "kept": round(kw * kh, 2), "focus": (x, y) if move else old, "inside": inside, "note": note})
        if move and not s["locked"]:
            changes.append(Change(shot=s["id"], path="scene.focus", value=[x, y], why=f"Keeps {inside:.0%} of the movement in a {inp.aspect} frame"))
    return {"crops": crops, "changes": changes}
