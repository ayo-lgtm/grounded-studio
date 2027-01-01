"""Inspect a finished file the way a player would: streams, decode, freezes, black, loudness, clipping."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from .sound import loudness


def inspect(path: Path, *, width: int, height: int, duration: float, audio: bool) -> dict[str, Any]:
    raw = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
                                    capture_output=True, text=True, check=True, timeout=30).stdout)
    v = next((s for s in raw["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in raw["streams"] if s["codec_type"] == "audio"), None)
    checks: list[dict[str, Any]] = []

    def check(name: str, ok: bool, detail: str, *, blocking: bool = True) -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail, "blocking": blocking})

    check("Video format", v and v["codec_name"] == "h264" and v["pix_fmt"] == "yuv420p", f"{v and v['codec_name']} {v and v['pix_fmt']}")
    check("Size", v and (v["width"], v["height"]) == (width, height), f"{v and v['width']}x{v and v['height']}")
    vd = float(v.get("duration", 0)) if v else 0
    check("Length", abs(vd - duration) < 0.1, f"{vd:.2f}s, planned {duration:.2f}s")
    if audio:
        ad = float(a.get("duration", 0)) if a else 0
        check("Audio format", a and a["codec_name"] == "aac", a["codec_name"] if a else "missing")
        check("Audio matches picture length", abs(ad - vd) < 0.12, f"{abs(ad - vd) * 1000:.0f} ms apart")
    err = subprocess.run(["ffmpeg", "-nostdin", "-nostats", "-xerror", "-i", str(path), "-vf",
                          "blackdetect=d=0.3:pix_th=0.03:pic_th=0.995,freezedetect=n=-62dB:d=1.2", *(["-af", "silencedetect=n=-45dB:d=1.5"] if a else []),
                          "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    check("Decodes from start to end", err.returncode == 0, "every frame decoded" if err.returncode == 0 else "decode error")
    black = re.findall(r"black_start:([\d.]+)", err.stderr)
    freeze = re.findall(r"freeze_start: ([\d.]+)", err.stderr)
    silence = re.findall(r"silence_start: ([\d.]+)", err.stderr)
    first = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", "1", "-vf", "scale=64:64,format=gray", "-f", "rawvideo", "-"],
                           capture_output=True, timeout=30).stdout
    check("First frame has a picture", bool(first) and max(first) - min(first) > 24, "feeds use it as the cover", blocking=False)
    check("No black gaps", not black, "none" if not black else "at " + ", ".join(black))
    check("No frozen pictures", not freeze, "none" if not freeze else "at " + ", ".join(freeze), blocking=False)
    if audio and a:
        check("No dead air", not silence, "none" if not silence else "at " + ", ".join(silence), blocking=False)
        lv = loudness(path)
        check("Loudness", -16 <= float(lv["input_i"]) <= -12.5, f"{float(lv['input_i']):.1f} LUFS")
        check("No clipping", float(lv["input_tp"]) <= -0.5, f"{float(lv['input_tp']):.1f} dBTP peak")
    return {"ok": all(c["ok"] for c in checks if c["blocking"]), "checks": checks, "duration": round(vd, 3),
            "size_bytes": Path(path).stat().st_size,
            "note": "Automated checks only. A person still needs to watch it at normal speed with sound."}
