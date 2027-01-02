"""Render one shot to an MP4 segment. Runs as its own process so it can be cancelled and run in parallel.

    python -m grounded.production.segment job.json
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import skia

from . import gfx as g
from . import layers
from . import scenes

SIZES = {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350), "16:9": (1920, 1080)}


class Media:
    """Sequential decoder for the assets a shot uses. Files only: remote protocols are refused.

    ``scale`` is output pixels per scene unit. Frames are decoded at the size they are shown,
    because resampling in the decoder is far faster than in the drawing step.
    """

    def __init__(self, assets: dict[str, Any], fps: int, scale: float = 1.0):
        self.assets, self.fps, self.scale, self.open = assets, fps, scale, {}

    def is_concept(self, key: str) -> bool:
        return bool(self.assets[key].get("concept"))

    def aspect(self, key: str) -> float:
        return self.assets[key]["width"] / self.assets[key]["height"]

    def frame(self, key: str, t: float, width: float, height: float, focus: tuple[float, float] = (0.5, 0.5), closer: float = 1.0) -> skia.Image:
        """The picture at ``t``, cropped around ``focus`` to fill width x height scene units."""
        st = self.open.get(key)
        if st is None:
            w, h = (max(2, round(v * self.scale / 2) * 2) for v in (width, height))
            fx, fy = (min(1.0, max(0.0, float(v))) for v in focus)
            bw, bh = round(w * closer / 2) * 2, round(h * closer / 2) * 2
            crop = f"scale={bw}:{bh}:force_original_aspect_ratio=increase:flags=bicubic,crop={w}:{h}:min(max(iw*{fx:.4f}-ow/2\\,0)\\,iw-ow):min(max(ih*{fy:.4f}-oh/2\\,0)\\,ih-oh)"
            proc = subprocess.Popen(
                ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe", "-ss", f"{max(0.0, t):.3f}", "-i", self.assets[key]["path"],
                 "-an", "-vf", f"fps={self.fps},{crop}", "-f", "rawvideo", "-pix_fmt", "bgra", "-"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            st = self.open[key] = {"proc": proc, "w": w, "h": h, "t0": max(0.0, t), "n": -1, "img": None}
        want = int(round((t - st["t0"]) * self.fps))
        size = st["w"] * st["h"] * 4
        last = None
        while st["n"] < want:
            raw = st["proc"].stdout.read(size)
            if len(raw) < size:
                # Past the end: hold the last frame; the planner warns when a clip is too short.
                # A reader that failed looks the same from here, and would freeze the person mid-shot.
                if st["proc"].wait(timeout=30):
                    raise RuntimeError("The footage for this shot stopped being read partway.")
                break
            last, st["n"] = raw, st["n"] + 1
        if last is not None:
            st["img"] = skia.Image.fromarray(np.frombuffer(last, np.uint8).reshape(st["h"], st["w"], 4),
                                             colorType=skia.kBGRA_8888_ColorType, alphaType=skia.kOpaque_AlphaType)
        if st["img"] is None:
            raise RuntimeError("The footage for this shot could not be read.")
        return st["img"]

    def close(self) -> None:
        for st in self.open.values():
            st["proc"].kill()
            st["proc"].stdout.close()
            st["proc"].wait()


def draw_frame(c: skia.Canvas, job: dict[str, Any], t: float, media: Media) -> dict[str, float] | None:
    w, h = SIZES[job["aspect"]]
    f = scenes.Frame(c, w, h, t, job["duration"], job["brand"], job["words"], media)
    f.notice = job.get("notice", "")
    scenes.SCENES[job["scene"]["type"]](f, job["scene"])
    layers.draw(f, job.get("layers", []), scenes.draw_logo)
    scenes.draw_notice(f, job["scene"]["type"])
    box = None
    if job["captions"].get("on") and scenes.needs_captions(job["scene"], job["words"], job["brand"]):
        box = scenes.draw_captions(f, job["captions"])
    scenes.draw_transition(f, job.get("enter", "cut"), job.get("leave", "cut"))
    return box


def _settle(step: Callable[[], Any]) -> None:
    """Windows can hold a file that was just written for a moment, for example while it is scanned."""
    for wait in (0.1, 0.2, 0.4, 0.8, 1.6, 0):
        try:
            step()
            return
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


def render(job: dict[str, Any]) -> None:
    vw, vh = SIZES[job["aspect"]]
    k = 1.0 if job["quality"] == "final" else 0.5
    w, h = int(vw * k) // 2 * 2, int(vh * k) // 2 * 2
    fps = job["fps"]
    frames = job["frames"]
    out = Path(job["out"])
    part = out.with_suffix(f".{os.getpid()}.part.mp4")
    enc = (["-preset", "medium", "-crf", "18"] if job["quality"] == "final" else ["-preset", "veryfast", "-crf", "25"])
    surface, pixels = g.canvas(w, h)
    media = Media(job.get("assets", {}), fps, w / vw)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-nostdin", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
         "-an", "-c:v", "libx264", *enc, "-threads", "3", "-g", str(fps * 2), "-pix_fmt", "yuv420p", "-colorspace", "bt709",
         "-color_primaries", "bt709", "-color_trc", "bt709", "-vf", "scale=out_color_matrix=bt709:out_range=tv",
         "-video_track_timescale", "30000", str(part)],
        stdin=subprocess.PIPE)
    try:
        for i in range(frames):
            with surface as c:
                c.save()
                c.scale(w / vw, h / vh)
                draw_frame(c, job, i / fps, media)
                c.restore()
            proc.stdin.write(pixels.tobytes())
        proc.stdin.close()
        if proc.wait(timeout=120):
            raise RuntimeError("the encoder failed")
        _settle(lambda: part.replace(out))
    finally:
        media.close()
        if proc.poll() is None:
            proc.kill()
        try:
            _settle(lambda: part.unlink(missing_ok=True))
        except PermissionError:
            pass  # a stray part file is ignored and cleared by the next render


if __name__ == "__main__":
    render(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
