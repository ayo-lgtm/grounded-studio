"""Short-Form Content Studio (YouTube Shorts, TikTok, Reels, X, LinkedIn).

No virality guarantees; normalizes engagement metrics fairly against audience & age.
"""
from __future__ import annotations

from typing import Any


PLATFORM_SPECS: dict[str, dict[str, Any]] = {
    "youtube_shorts": {"aspect": "9:16", "max_sec": 60, "caption_safe_bottom_pct": 18, "title_limit": 100},
    "tiktok": {"aspect": "9:16", "max_sec": 180, "caption_safe_bottom_pct": 22, "title_limit": 150},
    "instagram_reels": {"aspect": "9:16", "max_sec": 90, "caption_safe_bottom_pct": 20, "title_limit": 125},
    "facebook_reels": {"aspect": "9:16", "max_sec": 90, "caption_safe_bottom_pct": 20, "title_limit": 125},
    "x_video": {"aspect": "16:9", "max_sec": 140, "caption_safe_bottom_pct": 12, "title_limit": 240},
    "linkedin_video": {"aspect": "16:9", "max_sec": 300, "caption_safe_bottom_pct": 12, "title_limit": 200},
}


def normalize_engagement_score(
    *,
    views: int,
    likes: int,
    comments: int,
    hours_since_publish: float,
    follower_count: int,
) -> dict[str, float]:
    """Normalize engagement metrics by content age and baseline audience size."""
    age = max(1.0, hours_since_publish)
    base_aud = max(100, follower_count)
    velocity_per_hr = views / age
    audience_reach_ratio = views / base_aud
    engagement_rate = (likes + 2.0 * comments) / max(1, views)
    return {
        "view_velocity_per_hr": round(velocity_per_hr, 2),
        "audience_reach_ratio": round(audience_reach_ratio, 3),
        "weighted_engagement_rate": round(engagement_rate, 4),
    }


def plan_short_form_pack(topic: str, platform: str = "youtube_shorts", *, hook: str = "") -> dict[str, Any]:
    spec = PLATFORM_SPECS.get(platform, PLATFORM_SPECS["youtube_shorts"])
    lead = hook or f"Most teams waste hours on {topic} — here is the faster way."
    return {
        "platform": platform,
        "spec": spec,
        "structure": [
            {"beat": "hook", "t": "0-2s", "goal": "Immediate visual contrast + curiosity", "line": lead},
            {"beat": "escalation", "t": "2-12s", "goal": "Show stakes and concrete steps"},
            {"beat": "payoff", "t": "12-22s", "goal": "Deliver tangible outcome"},
            {"beat": "loop_close", "t": "22-25s", "goal": "Bridge final line cleanly back to opening"},
        ],
        "publishing_pack": {
            "title": topic[: spec["title_limit"]],
            "description": f"{lead}\n\nProduced with Grounded Studio.",
            "hashtags": ["#GroundedStudio", "#CreativeAI", "#VideoProduction"],
            "requires_human_publish_approval": True,
        },
        "disclaimer": "Retention structure follows common editing patterns; viral performance is never guaranteed.",
    }
