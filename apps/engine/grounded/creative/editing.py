"""Multi-Track Timeline Editor & Localized Natural-Language Edit Planner.

Preserves unaffected clips whenever possible; never regenerates an entire project
for a localized scene edit. Supports undo/redo history and deterministic export.
"""
from __future__ import annotations

import copy
import re
import subprocess
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any


@dataclass
class TimelineClip:
    clip_id: str
    track: str  # video | audio | image | text | subtitle | effects
    source_path: str
    start_sec: float = 0.0
    duration_sec: float = 5.0
    trim_in_sec: float = 0.0
    trim_out_sec: float | None = None
    speed: float = 1.0
    label: str = ""
    locked: bool = False
    visible: bool = True
    color_grade: str = "neutral"
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TimelineProject:
    def __init__(self, title: str, aspect: str = "16:9", fps: int = 24):
        self.project_id = f"proj_{uuid.uuid4().hex[:10]}"
        self.title = title
        self.aspect = aspect
        self.fps = fps
        self.tracks: dict[str, list[TimelineClip]] = {
            "video": [],
            "audio": [],
            "image": [],
            "text": [],
            "subtitle": [],
            "effects": [],
        }
        self._undo_stack: list[dict[str, Any]] = []
        self._redo_stack: list[dict[str, Any]] = []
        self.version = 1

    def _snapshot(self) -> dict[str, Any]:
        return {
            "aspect": self.aspect,
            "fps": self.fps,
            "tracks": {t: [c.to_dict() for c in clips] for t, clips in self.tracks.items()},
            "version": self.version,
        }

    def _restore(self, snap: dict[str, Any]) -> None:
        self.aspect = snap["aspect"]
        self.fps = snap["fps"]
        self.tracks = {t: [TimelineClip(**c) for c in clips] for t, clips in snap["tracks"].items()}
        self.version = snap["version"]

    def _checkpoint(self) -> None:
        self._undo_stack.append(self._snapshot())
        self._redo_stack.clear()
        self.version += 1

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        self._redo_stack.append(self._snapshot())
        self._restore(self._undo_stack.pop())
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        self._undo_stack.append(self._snapshot())
        self._restore(self._redo_stack.pop())
        return True

    def add_clip(self, clip: TimelineClip) -> TimelineClip:
        if clip.track not in self.tracks:
            raise ValueError(f"Unknown track: {clip.track}")
        self._checkpoint()
        self.tracks[clip.track].append(clip)
        return clip

    def trim_clip(self, clip_id: str, trim_in_sec: float, trim_out_sec: float) -> None:
        clip = self._find_clip(clip_id)
        if clip.locked:
            raise PermissionError(f"Clip {clip_id} is locked")
        if trim_in_sec < 0 or trim_out_sec <= trim_in_sec:
            raise ValueError("Invalid trim bounds")
        self._checkpoint()
        clip.trim_in_sec = trim_in_sec
        clip.trim_out_sec = trim_out_sec
        clip.duration_sec = round(trim_out_sec - trim_in_sec, 3)

    def split_clip(self, clip_id: str, at_offset_sec: float) -> tuple[TimelineClip, TimelineClip]:
        clip = self._find_clip(clip_id)
        if clip.locked:
            raise PermissionError(f"Clip {clip_id} is locked")
        if not 0.1 < at_offset_sec < clip.duration_sec - 0.1:
            raise ValueError("Split offset out of bounds")
        self._checkpoint()
        arr = self.tracks[clip.track]
        idx = arr.index(clip)
        right = TimelineClip(
            clip_id=f"clip_{uuid.uuid4().hex[:8]}",
            track=clip.track,
            source_path=clip.source_path,
            start_sec=round(clip.start_sec + at_offset_sec, 3),
            duration_sec=round(clip.duration_sec - at_offset_sec, 3),
            trim_in_sec=round(clip.trim_in_sec + at_offset_sec, 3),
            trim_out_sec=clip.trim_out_sec,
            speed=clip.speed,
            label=f"{clip.label} (part 2)",
            color_grade=clip.color_grade,
            meta=copy.deepcopy(clip.meta),
        )
        clip.duration_sec = round(at_offset_sec, 3)
        clip.trim_out_sec = round(clip.trim_in_sec + at_offset_sec, 3)
        arr.insert(idx + 1, right)
        return clip, right

    def reorder_video(self, ordered_ids: list[str]) -> None:
        by_id = {c.clip_id: c for c in self.tracks["video"]}
        if set(ordered_ids) != set(by_id.keys()):
            raise ValueError("Reorder must include every video clip ID")
        self._checkpoint()
        cursor = 0.0
        new_order: list[TimelineClip] = []
        for cid in ordered_ids:
            c = by_id[cid]
            c.start_sec = round(cursor, 3)
            cursor += c.duration_sec
            new_order.append(c)
        self.tracks["video"] = new_order

    def _find_clip(self, clip_id: str) -> TimelineClip:
        for clips in self.tracks.values():
            for c in clips:
                if c.clip_id == clip_id:
                    return c
        raise KeyError(f"Clip not found: {clip_id}")

    def total_duration(self) -> float:
        return round(sum(c.duration_sec / max(0.1, c.speed) for c in self.tracks["video"]), 3)

    def apply_edit_instruction(self, instruction: str) -> dict[str, Any]:
        """Plan a localized edit targeting ONLY affected scenes/tracks (no full rebuild)."""
        text = (instruction or "").strip().lower()
        affected: list[str] = []
        actions: list[str] = []
        video_clips = self.tracks["video"]

        self._checkpoint()
        # Convert aspect ratio
        if "vertical" in text or "9:16" in text:
            self.aspect = "9:16"
            actions.append("reframe_canvas:9:16")
            affected.append("canvas")
        elif "landscape" in text or "16:9" in text:
            self.aspect = "16:9"
            actions.append("reframe_canvas:16:9")
            affected.append("canvas")

        # Shorten to N seconds
        m_sec = re.search(r"shorten.*?\b(\d+)\s*s", text)
        if m_sec and video_clips:
            target = max(1.0, float(m_sec.group(1)))
            total = self.total_duration()
            if total > target:
                ratio = total / target
                for c in video_clips:
                    c.speed = round(min(2.5, c.speed * ratio), 2)
                actions.append(f"adjust_speed_ratio:{ratio:.2f}")
                affected.extend(c.clip_id for c in video_clips)

        # Replace specific scene number
        m_rep = re.search(r"replace.*?(first|second|third|fourth|1st|2nd|3rd|4th|\d+)", text)
        if m_rep and video_clips:
            word_map = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3}
            token = m_rep.group(1)
            idx = word_map.get(token, int(token) - 1 if token.isdigit() else 0)
            if 0 <= idx < len(video_clips):
                clip = video_clips[idx]
                clip.meta["needs_regenerate"] = True
                clip.meta["edit_instruction"] = instruction
                actions.append(f"mark_scene_regenerate:{idx+1}")
                affected.append(clip.clip_id)

        # Opening hook dramatic boost
        if ("opening" in text or "first three" in text) and video_clips:
            c0 = video_clips[0]
            c0.color_grade = "high_contrast_cinematic"
            c0.meta["edit_instruction"] = instruction
            actions.append("grade_opening:high_contrast_cinematic")
            affected.append(c0.clip_id)

        # Background / outfit consistency edit
        if "outfit" in text or "background" in text:
            target_id = video_clips[0].clip_id if video_clips else "global"
            actions.append("localized_inpaint_or_i2v_patch")
            affected.append(target_id)

        # Captions / narration pacing
        if "caption" in text or "subtitle" in text:
            actions.append("resync_subtitle_track")
            affected.append("subtitle")
        if "pacing" in text or "narration" in text:
            actions.append("retime_narration_track")
            affected.append("audio")

        unaffected = [c.clip_id for c in video_clips if c.clip_id not in affected]
        return {
            "instruction": instruction,
            "actions": actions or ["noted_for_manual_review"],
            "affected_ids": affected,
            "preserved_unaffected_ids": unaffected,
            "regenerates_entire_project": False,
        }

    def export_json(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "title": self.title,
            "aspect": self.aspect,
            "fps": self.fps,
            "version": self.version,
            "total_duration_sec": self.total_duration(),
            "tracks": {t: [c.to_dict() for c in clips] for t, clips in self.tracks.items()},
        }


def reframe_video(input_mp4: Path, output_mp4: Path, *, aspect: str = "9:16", grade: str = "neutral") -> Path:
    """Deterministic FFmpeg aspect reframe & color grade pass."""
    w, h = {"9:16": (720, 1280), "16:9": (1280, 720), "1:1": (720, 720)}.get(aspect, (1280, 720))
    vf = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    if grade == "high_contrast_cinematic":
        vf += ",eq=contrast=1.18:saturation=1.12:brightness=-0.02"
    elif grade == "warm_editorial":
        vf += ",eq=contrast=1.06:saturation=1.08,colorbalance=rs=0.04:bs=-0.04"
    subprocess.run(
        [
            "ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(input_mp4),
            "-vf", vf, "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", str(output_mp4),
        ],
        check=True,
        timeout=180,
    )
    return output_mp4
