"""Chapters from a recording: boundaries are measured; names are left blank on purpose."""
from __future__ import annotations

import numpy as np
from pydantic import Field
from skills.creative.common import Strict

N, FPS = 72, 2


class Input(Strict):
    asset: str = Field(pattern=r"^ast_[a-z0-9]{1,40}$")
    shortest: float = Field(default=2, ge=1, le=120)
    most: int = Field(default=12, ge=1, le=40)


class Chapter(Strict):
    number: int
    start: float
    end: float
    change: float
    still: str
    name: str
    cite: str


class Output(Strict):
    seconds: float
    chapters: list[Chapter]
    source_sha256: str
    to_do: str


def run(inp: Input, ctx) -> dict:
    a = ctx.media(inp.asset)
    secs = a["probe"]["duration"]
    if secs > 7200:
        raise ValueError("Split recordings longer than two hours first.")
    raw, _ = ctx.ffmpeg(inp.asset, "-an", "-vf", f"fps={FPS},scale={N}:{N},format=gray", "-f", "rawvideo", timeout=600)
    f = np.frombuffer(raw, np.uint8).reshape(-1, N, N).astype(np.int16)
    # share of the picture that is different one second later: a new page moves a lot, a cursor moves little
    changed = (np.abs(f[FPS:] - f[:-FPS]) > 18).mean(axis=(1, 2)) if len(f) > FPS else np.zeros(0)
    picks: list[tuple[int, float]] = []
    for i in np.argsort(-changed, kind="stable"):
        t = (int(i) + FPS) / FPS
        if changed[i] < 0.12 or len(picks) >= inp.most - 1:
            break
        if t >= inp.shortest and secs - t >= inp.shortest and all(abs(t - p / FPS) >= inp.shortest for p, _ in picks):
            picks.append((int(i) + FPS, float(changed[i])))
    marks = [(0.0, 0.0)] + sorted((p / FPS, c) for p, c in picks)
    out = []
    for n, (start, c) in enumerate(marks, 1):
        end = marks[n][0] if n < len(marks) else secs
        at = min(start + 0.6, (start + end) / 2)
        png, _ = ctx.ffmpeg(inp.asset, "-ss", f"{at:.2f}", "-frames:v", "1", "-vf", "scale=-2:min(720\\,ih)", "-c:v", "png", "-f", "image2pipe")
        out.append({"number": n, "start": round(start, 2), "end": round(end, 2), "change": round(c, 2), "still": ctx.write(f"chapter-{n}.png", png), "name": "",
                    "cite": f"{a['name']} {int(start // 60)}:{start % 60:04.1f}"})
    return {"seconds": round(secs, 2), "chapters": out, "source_sha256": a["sha256"], "to_do": "Name each chapter after what its still shows."}
