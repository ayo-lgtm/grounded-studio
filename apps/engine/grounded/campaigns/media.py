"""Reads finished exports: technical facts, file fingerprints, cover frames and carousel slides. Local files only."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from grounded.production.store import file_hash

LOCAL = ["-protocol_whitelist", "file,pipe"]
# the burned-in caption box, as drawn by production/scenes.py: default centre and half height on a tall frame
CAPTION_Y, CAPTION_HALF = 0.775, 0.055


def export(store: Any, export_id: str) -> dict[str, Any]:
    """One export with its manifest, refused if its files are gone or it came from private material."""
    row = store.one("SELECT * FROM exports WHERE id=?", export_id)
    if not row:
        raise KeyError("That export no longer exists. Choose another.")
    folder = store.root / "exports" / row["dir"]
    video, manifest = folder / "video.mp4", folder / "project.json"
    if not video.is_file() or not manifest.is_file():
        raise KeyError("The files for that export are missing. Export it again.")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if data["document"].get("workspace") != "creative":
        raise PermissionError("Private briefing material cannot be used in a campaign.")
    store.check_boundary(data["document"])
    return {**row, "folder": folder, "video": video, "manifest": data, "sha256": file_hash(video)}


def probe(path: Path) -> dict[str, Any]:
    out = subprocess.run(["ffprobe", "-v", "error", *LOCAL, "-show_format", "-show_streams", "-of", "json", str(path)],
                         capture_output=True, text=True, encoding="utf-8", timeout=60)
    data = json.loads(out.stdout or "{}")
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if out.returncode or not v:
        raise ValueError("The exported video could not be read. Export it again.")
    top, _, bottom = (v.get("avg_frame_rate") or "0/1").partition("/")
    return {"width": int(v["width"]), "height": int(v["height"]), "duration": float(data["format"]["duration"]), "bytes": path.stat().st_size,
            "fps": round(float(top) / (float(bottom or 1) or 1), 3), "video_codec": v["codec_name"], "audio_codec": a["codec_name"] if a else ""}


def still(video: Path, at: float, dest: Path, shape: float | None = None) -> Path:
    """Save one frame as a JPEG, cropped from the middle to ``shape`` (width over height) when given."""
    crop = [] if shape is None else ["-vf", f"crop='min(iw,ih*{shape})':'min(ih,iw/{shape})',scale=trunc(iw/2)*2:trunc(ih/2)*2"]
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", *LOCAL, "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", *crop,
                    "-pix_fmt", "yuvj420p", "-q:v", "2", str(dest)], check=True, timeout=60)
    if not dest.is_file():
        raise ValueError("There is no picture at that time. Choose an earlier cover time.")
    return dest


def first_frame_spread(video: Path) -> float:
    """How much the first frame varies in brightness, 0 to 127. Near zero means a blank opening picture."""
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", *LOCAL, "-i", str(video), "-frames:v", "1", "-vf", "scale=90:90", "-pix_fmt", "gray",
                          "-f", "rawvideo", "-"], capture_output=True, timeout=60).stdout
    if not raw:
        return 0.0
    mean = sum(raw) / len(raw)
    return (sum((b - mean) ** 2 for b in raw) / len(raw)) ** 0.5


def slides(ex: dict[str, Any]) -> list[float]:
    """One time per shot, just before it ends, when all its words are on screen and no wipe has started."""
    shots = ex["manifest"]["document"]["shots"]
    return [round(s["start"] + max(s["duration"] * 0.5, s["duration"] - (0.45 if shot["leave"] == "wipe" else 0.12)), 3)
            for s, shot in zip(ex["manifest"]["evidence"]["segments"], shots)]


def cover(ex: dict[str, Any], chosen: float | None) -> float:
    """The chosen cover time, or the moment the opening line is complete."""
    return slides(ex)[0] if chosen is None else chosen
