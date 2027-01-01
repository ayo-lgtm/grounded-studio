"""Check downloaded video before anyone uses it, and make the practice clip."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from .contract import Fault, FaultCode

SIZES = {"16:9": "640x360", "9:16": "360x640", "1:1": "480x480"}


def inspect_video(path: Path) -> dict[str, Any]:
    """Raise unless this is a playable MP4. Says how deeply it was checked."""
    with path.open("rb") as f:
        head = f.read(12)
    if head[4:8] != b"ftyp":
        raise Fault(FaultCode.CORRUPT_MEDIA, "The provider's file is not a video.")
    probe = shutil.which("ffprobe")
    if not probe:
        return {"checked": "file header only; ffprobe is not installed"}
    try:
        out = subprocess.run([probe, "-v", "error", "-protocol_whitelist", "file", "-f", "mov", "-show_entries",
                              "format=duration:stream=codec_type,codec_name,width,height", "-of", "json", str(path)],
                             capture_output=True, timeout=60, check=True).stdout
        info = json.loads(out)
        video = next(s for s in info["streams"] if s["codec_type"] == "video")
        seconds = float(info["format"]["duration"])
        if seconds <= 0:
            raise ValueError
    except (subprocess.SubprocessError, ValueError, KeyError, StopIteration):
        raise Fault(FaultCode.CORRUPT_MEDIA, "The provider's video is damaged.") from None
    return {"checked": "ffprobe", "seconds": round(seconds, 3), "width": video.get("width"),
            "height": video.get("height"), "codec": video.get("codec_name"),
            "has_sound": any(s["codec_type"] == "audio" for s in info["streams"])}


@lru_cache(maxsize=8)
def practice_clip(seconds: int, ratio: str) -> bytes:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise Fault(FaultCode.UNSUPPORTED_OPERATION, "Practice clips need FFmpeg. Run python studio.py --check.")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "clip.mp4"
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                        f"testsrc2=size={SIZES.get(ratio, '640x360')}:rate=24:duration={int(seconds)}",
                        "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-metadata",
                        "title=SIMULATED practice clip", "-movflags", "+faststart", str(out)],
                       check=True, timeout=120, capture_output=True)
        return out.read_bytes()
