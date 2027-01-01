"""Platform presets. Every limit names the official page it came from and the day it was checked."""
from __future__ import annotations

import copy
import json
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

FRESH_DAYS = 90
OFFICIAL = ("facebook.com", "instagram.com", "tiktok.com", "google.com", "youtube.com", "microsoft.com", "linkedin.com", "x.com")
DATA = json.loads((Path(__file__).parent / "presets.json").read_text(encoding="utf-8"))
LISTS = {"video_codecs", "audio_codecs"}
RATIO = {"9:16": 9 / 16, "1:1": 1.0, "4:5": 4 / 5, "16:9": 16 / 9}


def official(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == d or host.endswith("." + d) for d in OFFICIAL)


def resolve(preset_id: str, today: date, updates: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    """One preset with any founder re-checks applied, and a plain flag on every limit that is getting old."""
    if preset_id not in DATA["presets"]:
        raise KeyError("unknown platform preset")
    raw = copy.deepcopy(DATA["presets"][preset_id])
    limits = {}
    for name, (value, source) in raw["limits"].items():
        src = DATA["sources"][source]
        limits[name] = {"value": value, "source": src["url"], "title": src["title"], "checked": src["checked"]}
    for name, up in (updates or {}).items():
        limits[name] = {"value": up["value"], "source": up["source"], "title": "Checked again by you", "checked": up["checked"]}
        raw["unknown"].pop(name, None)
    for item in limits.values():
        item["stale"] = (today - date.fromisoformat(item["checked"])).days > FRESH_DAYS
    return {**raw, "id": preset_id, "limits": limits, "checked": min(x["checked"] for x in limits.values()),
            "stale": any(x["stale"] for x in limits.values())}


def length(text: str, how: str | None = None) -> int:
    text = unicodedata.normalize("NFC", text)
    if how == "utf16":
        return len(text.encode("utf-16-le")) // 2
    if how == "x":
        return sum(1 if ord(c) < 0x1100 else 2 for c in text)
    return len(text)


def limit(preset: dict[str, Any], name: str) -> Any:
    return preset["limits"].get(name, {}).get("value")


def finding(level: str, field: str, text: str, source: str = "") -> dict[str, str]:
    return {"level": level, "field": field, "text": text, "source": source}


def check_copy(preset: dict[str, Any], *, text: str, title: str, hashtags: list[str], alt: str) -> list[dict[str, str]]:
    out = []

    def over(name: str, n: int, label: str, field: str) -> None:
        cap = limit(preset, name)
        if cap is not None and n > cap:
            out.append(finding("block", field, f"{label}: {n}, and {preset['label']} allows {cap}.", preset["limits"][name]["source"]))

    over("caption_max", length(text, preset.get("count")), "Caption length with hashtags", "caption")
    over("hashtags_max", sum(1 for w in text.split() if w.startswith("#") and len(w) > 1), "Hashtags", "hashtags")
    over("mentions_max", sum(1 for w in text.split() if w.startswith("@") and len(w) > 1), "Mentions", "caption")
    over("alt_max", len(alt), "Alt text length", "alt_text")
    if preset.get("title"):
        over("title_max", len(title), "Title length", "title")
        if not title.strip():
            out.append(finding("block", "title", f"{preset['label']} needs a title."))
    if not alt.strip():
        out.append(finding("warn", "alt_text", "Add alt text, so people who cannot see the video know what it shows."))
    if len(set(h.lower() for h in hashtags)) != len(hashtags):
        out.append(finding("warn", "hashtags", "A hashtag is repeated."))
    if "caption_max" in preset["unknown"]:
        out.append(finding("warn", "caption", preset["unknown"]["caption_max"]))
    return out


def check_media(preset: dict[str, Any], media: dict[str, Any], aspect: str) -> list[dict[str, str]]:
    """Compare a probed file with the preset. ``media`` holds width, height, duration, fps, bytes and codecs."""
    out = []
    if aspect not in preset["aspects"]:
        out.append(finding("block", "asset", f"This export is {aspect}. {preset['label']} needs {' or '.join(preset['aspects'])}. Export that shape first."))
    if preset["kind"] != "video":
        return out
    for name, key, unit in (("duration", "duration", "seconds"), ("bytes", "bytes", "bytes"), ("fps", "fps", "frames a second"), ("width", "width", "pixels wide")):
        lo, hi, got = limit(preset, name + "_min"), limit(preset, name + "_max"), media[key]
        if lo is not None and got < lo:
            out.append(finding("block", "asset", f"The video is {got:g} {unit}. The minimum is {lo:g}.", preset["limits"][name + "_min"]["source"]))
        if hi is not None and got > hi:
            out.append(finding("block", "asset", f"The video is {got:g} {unit}. The maximum is {hi:g}.", preset["limits"][name + "_max"]["source"]))
    for name, key in (("video_codecs", "video_codec"), ("audio_codecs", "audio_codec")):
        allowed = limit(preset, name)
        if allowed and media[key] and media[key] not in allowed:
            out.append(finding("block", "asset", f"The file uses {media[key]}. {preset['label']} accepts {', '.join(allowed)}.", preset["limits"][name]["source"]))
    return out


def safe_zone(preset: dict[str, Any], aspect: str) -> dict[str, Any] | None:
    """The area to keep text inside, as fractions of the frame, for drawing over a preview."""
    z = limit(preset, "safe_zone")
    if not z or aspect != "9:16":
        return None
    return {"x": z["side"], "y": z["top"], "w": round(1 - 2 * z["side"], 4), "h": round(1 - z["top"] - z["bottom"], 4), "source": preset["limits"]["safe_zone"]["source"]}
