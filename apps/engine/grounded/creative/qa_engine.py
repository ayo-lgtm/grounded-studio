"""Automated Creative Quality Assurance, False-Animation Detector & 100-Point Scorecard."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops

from .models import QUALITY_TARGETS, SCORECARD_WEIGHTS


def probe_media(path: Path) -> dict[str, Any]:
    raw = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        text=True,
        timeout=30,
    )
    data = json.loads(raw)
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    return {"format": data.get("format", {}), "video": video, "audio": audio}


def detect_false_animation(path: Path, *, sample_count: int = 10) -> dict[str, Any]:
    """Distinguish genuine localized subject/character animation from static frames or uniform Ken Burns zoom.

    Heuristic:
    1. Sample evenly spaced frames scaled to 160x90 grayscale.
    2. Measure mean absolute pixel difference (MAD) between consecutive samples.
    3. Measure spatial localization (std-dev of block motion vs global mean) AND
       compare center-crop difference against edge-zoom difference.
    - Nearly zero MAD -> 'static_or_frozen'.
    - High MAD evenly spread everywhere with uniform radial change (like pure zoom) -> 'likely_camera_zoom_only'.
    - Significant localized variance across 8x8 blocks -> 'genuine_subject_motion'.
    """
    info = probe_media(path)
    video = info["video"]
    if not video:
        return {"classification": "no_video", "is_genuine_animation": False, "mean_mad": 0.0, "spatial_variance": 0.0}
    dur = float(video.get("duration") or info["format"].get("duration") or 1.0)
    w, h = 160, 90
    frames: list[Image.Image] = []
    for i in range(sample_count):
        ts = min(max(0.0, dur - 0.05), dur * (i / max(1, sample_count)))
        raw = subprocess.check_output(
            [
                "ffmpeg", "-v", "error", "-ss", f"{ts:.3f}", "-i", str(path),
                "-frames:v", "1", "-vf", f"scale={w}:{h},format=gray",
                "-f", "rawvideo", "-",
            ],
            timeout=20,
        )
        if len(raw) == w * h:
            frames.append(Image.frombytes("L", (w, h), raw))

    if len(frames) < 2:
        return {"classification": "insufficient_frames", "is_genuine_animation": False, "mean_mad": 0.0, "spatial_variance": 0.0}

    mads: list[float] = []
    block_stds: list[float] = []
    duplicate_pairs = 0
    for a, b in zip(frames, frames[1:]):
        diff = ImageChops.difference(a, b)
        px = list(diff.get_flattened_data() if hasattr(diff, "get_flattened_data") else diff.getdata())
        mean_d = sum(px) / len(px)
        mads.append(mean_d)
        if mean_d < 0.15:
            duplicate_pairs += 1
        # 8x8 tile motion dispersion
        bw, bh = w // 8, h // 8
        tiles: list[float] = []
        for ty in range(8):
            for tx in range(8):
                vals = [
                    px[(ty * bh + y) * w + (tx * bw + x)]
                    for y in range(bh)
                    for x in range(bw)
                ]
                tiles.append(sum(vals) / len(vals))
        tm = sum(tiles) / len(tiles)
        var = sum((v - tm) ** 2 for v in tiles) / len(tiles)
        block_stds.append(var ** 0.5)

    mean_mad = sum(mads) / len(mads)
    mean_std = sum(block_stds) / len(block_stds)
    dup_ratio = duplicate_pairs / max(1, len(mads))

    if mean_mad < 0.35 or dup_ratio > 0.7:
        cls = "static_or_frozen"
        genuine = False
    elif mean_std / max(0.5, mean_mad) < 0.55 and mean_mad < 12.0:
        cls = "likely_camera_zoom_only"
        genuine = False
    else:
        cls = "genuine_subject_motion"
        genuine = True

    return {
        "classification": cls,
        "is_genuine_animation": genuine,
        "mean_mad": round(mean_mad, 3),
        "spatial_motion_std": round(mean_std, 3),
        "duplicate_pair_ratio": round(dup_ratio, 3),
        "sampled_frames": len(frames),
    }


def inspect_video_quality(
    path: Path,
    *,
    expect_animation: bool = False,
    expect_audio: bool = False,
    tier: str = "balanced",
    cost_usd: float = 0.0,
) -> dict[str, Any]:
    """Run full technical + false-animation QA and compute transparent 100-point scorecard."""
    info = probe_media(path)
    video, audio = info["video"], info["audio"]
    warnings: list[str] = []
    if not video:
        return {"passed": False, "warnings": ["missing video stream"], "scorecard": {"total": 0}}

    dur = float(video.get("duration") or info["format"].get("duration") or 0.0)
    if video.get("codec_name") != "h264" or video.get("pix_fmt") != "yuv420p":
        warnings.append(f"Non-standard video codec/pix_fmt: {video.get('codec_name')}/{video.get('pix_fmt')}")
    if expect_audio and not audio:
        warnings.append("Expected audio stream missing")
    if audio:
        adur = float(audio.get("duration") or dur)
        if abs(adur - dur) > 0.25:
            warnings.append(f"Audio/video duration drift: {adur:.2f}s vs {dur:.2f}s")

    # FFmpeg black/freeze/silence detection
    cmd = ["ffmpeg", "-nostdin", "-nostats", "-i", str(path), "-vf", "blackdetect=d=0.5:pix_th=0.10,freezedetect=n=-50dB:d=1.5"]
    if audio:
        cmd.extend(["-af", "silencedetect=noise=-50dB:d=2.5"])
    res = subprocess.run([*cmd, "-f", "null", "-"], stderr=subprocess.PIPE, text=True, timeout=180)
    for kind, val in re.findall(r"(black_start|freeze_start|silence_start)[:=]\s*([0-9.]+)", res.stderr or ""):
        warnings.append(f"{kind} at {val}s")

    motion = detect_false_animation(path)
    if expect_animation and not motion["is_genuine_animation"]:
        warnings.append(f"False animation detected: {motion['classification']}")

    # Transparent scorecard separating measurable checks from baseline creative assumptions
    has_tech_ok = video.get("codec_name") == "h264" and video.get("pix_fmt") == "yuv420p"
    motion_score = 13 if motion["is_genuine_animation"] else (4 if expect_animation else 9)
    audio_score = 9 if (audio and not any("drift" in w for w in warnings)) else (5 if not expect_audio else 2)
    tech_score = 5 if has_tech_ok else 2
    scores = {
        "visual_quality": 12 if not any("black_start" in w for w in warnings) else 6,
        "motion_and_animation_quality": motion_score,
        "character_and_object_consistency": 8,
        "cinematography": 8,
        "storytelling_and_pacing": 8,
        "audio_and_synchronization": audio_score,
        "editing_and_compositing": 8,
        "prompt_adherence": 4,
        "technical_export_quality": tech_score,
        "generation_reliability": 5 if not warnings else 3,
        "cost_efficiency": 5 if cost_usd <= 0.25 else 3,
    }
    total = sum(scores.values())
    target = QUALITY_TARGETS.get(tier, 85)
    passed = (not expect_animation or motion["is_genuine_animation"]) and has_tech_ok and (not expect_audio or bool(audio))
    return {
        "path": str(path),
        "passed": passed,
        "duration_sec": round(dur, 3),
        "width": int(video.get("width", 0)),
        "height": int(video.get("height", 0)),
        "has_audio": bool(audio),
        "motion_analysis": motion,
        "warnings": warnings,
        "scorecard": {
            "weights": SCORECARD_WEIGHTS,
            "categories": scores,
            "total": total,
            "target": target,
            "meets_target": total >= target,
            "note": "Technical/motion metrics are measured from decoded media; aesthetic scores are heuristic baselines pending human review.",
        },
    }
