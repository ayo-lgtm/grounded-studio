"""Professional Advertising Production Studio (6s/15s/30s/60s campaigns, no fabricated claims)."""
from __future__ import annotations

from typing import Any


AD_TEMPLATES: dict[int, list[dict[str, Any]]] = {
    6: [
        {"beat": "hook", "duration_sec": 2.0, "purpose": "Immediate visual hook + brand mark"},
        {"beat": "proof", "duration_sec": 2.5, "purpose": "Product hero visual + single verified benefit"},
        {"beat": "cta", "duration_sec": 1.5, "purpose": "Clear call to action"},
    ],
    15: [
        {"beat": "hook", "duration_sec": 3.0, "purpose": "Problem/curiosity opening"},
        {"beat": "product_reveal", "duration_sec": 3.5, "purpose": "Preserve real logo, shape, packaging"},
        {"beat": "demo", "duration_sec": 5.5, "purpose": "Show actual verified features"},
        {"beat": "cta", "duration_sec": 3.0, "purpose": "Actionable close + brand lockup"},
    ],
    30: [
        {"beat": "hook", "duration_sec": 4.0, "purpose": "Visual surprise / target audience tension"},
        {"beat": "story", "duration_sec": 6.0, "purpose": "Context before product"},
        {"beat": "reveal", "duration_sec": 5.0, "purpose": "Product introduction"},
        {"beat": "demo_1", "duration_sec": 5.0, "purpose": "Core workflow demonstration"},
        {"beat": "demo_2", "duration_sec": 5.0, "purpose": "Secondary verified capability"},
        {"beat": "cta", "duration_sec": 5.0, "purpose": "Offer / next step"},
    ],
    60: [
        {"beat": "hook", "duration_sec": 5.0, "purpose": "Cold open"},
        {"beat": "problem", "duration_sec": 10.0, "purpose": "Relatable friction"},
        {"beat": "reveal", "duration_sec": 8.0, "purpose": "Hero product reveal"},
        {"beat": "deep_demo", "duration_sec": 22.0, "purpose": "Step-by-step product walkthrough"},
        {"beat": "proof_summary", "duration_sec": 8.0, "purpose": "Verified outcomes only (no fabricated testimonials)"},
        {"beat": "cta", "duration_sec": 7.0, "purpose": "Clear CTA + disclaimer"},
    ],
}

FIRST_PARTY_BRANDS: dict[str, dict[str, Any]] = {
    "heft": {
        "brand": "HEFT",
        "headline": "Train smarter. Log every rep.",
        "subheadline": "Structured workouts, clear progression, real results.",
        "features": ["Progressive overload tracking", "Clean session logging", "Built for daily lifters", "Fast mobile flow"],
        "cta": "Start training with HEFT",
        "accent_hex": "#a3e635",
        "bg_hex": "#0c110f",
    },
    "lexura": {
        "brand": "Lexura",
        "headline": "Clarity for modern legal work.",
        "subheadline": "Organize matters, review faster, keep work grounded.",
        "features": ["Structured legal workflows", "Clear matter timelines", "Source-linked summaries", "Built for review discipline"],
        "cta": "Explore Lexura",
        "accent_hex": "#38bdf8",
        "bg_hex": "#0a1020",
    },
    "grounded-studio": {
        "brand": "Grounded Studio",
        "headline": "Private AI creative production.",
        "subheadline": "Own your pipeline, your characters, and your budget.",
        "features": ["Self-hosted AWS workers", "Transparent per-shot costs", "Character & scene continuity", "Zero mandatory SaaS lock-in"],
        "cta": "Launch Grounded Studio",
        "accent_hex": "#6cf0c2",
        "bg_hex": "#0d1016",
    },
}


def build_ad_campaign(
    brand_key: str,
    *,
    duration_sec: int = 15,
    variants: int = 3,
    custom_brief: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate structured ad brief & A/B CTA variants using authorized materials only."""
    dur = duration_sec if duration_sec in AD_TEMPLATES else 15
    base = dict(custom_brief or FIRST_PARTY_BRANDS.get(brand_key.lower()) or FIRST_PARTY_BRANDS["grounded-studio"])
    ctas = [
        base["cta"],
        f"See {base['brand']} in action",
        f"Try {base['brand']} today",
    ][: max(1, min(3, variants))]
    return {
        "brand": base["brand"],
        "duration_sec": dur,
        "beats": AD_TEMPLATES[dur],
        "headline": base["headline"],
        "subheadline": base["subheadline"],
        "features": base["features"],
        "accent_hex": base.get("accent_hex", "#6cf0c2"),
        "bg_hex": base.get("bg_hex", "#0b0f17"),
        "cta_variants": ctas,
        "voiceover_script": f"{base['brand']}. {base['headline']} {base['subheadline']} {', '.join(base['features'][:3])}. {base['cta']}.",
        "compliance_note": "Uses authorized brand copy only; no fabricated metrics, testimonials, or unverified endorsements.",
    }
