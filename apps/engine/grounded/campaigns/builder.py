"""Turns a campaign into an angle matrix, three openings, a long and a short cut, covers, copy and a shot list."""
from __future__ import annotations

from typing import Any

from grounded.production import planner

from . import presets

LONG, SHORT = 25, 12
FORMATS = {
    "product_demo": {"label": "Product demo", "control": "h_demo"},
    "creator_style": {"label": "Original creator-style ad", "control": "h_human"},
    "faceless_explainer": {"label": "Faceless explainer", "control": "h_tension"},
    "animated_launch": {"label": "Animated launch", "control": "h_tension"},
    "tutorial": {"label": "Tutorial", "control": "h_demo"},
    "promotion": {"label": "Promotion", "control": "h_offer"},
    "testimonial": {"label": "Testimonial", "control": "h_voice"},
}


def brief(c: dict[str, Any], channel: str, seconds: int) -> dict[str, Any]:
    facts = [{k: p[k] for k in ("say", "label", "source", "show") if p.get(k)} for p in c["proof"]]
    out = {"product": c["product"] or c["brand"]["name"], "audience": c["audience"], "pain": c["pain"], "promise": c["promise"], "offer": c["offer"],
           "cta": c["cta"], "channel": channel, "duration": seconds, "asset_id": c["asset_id"], "clip_id": c["clip_id"],
           "facts": facts[:1] if seconds <= SHORT else facts}
    return {k: v for k, v in out.items() if v not in (None, "")}


def openings(c: dict[str, Any]) -> list[dict[str, Any]]:
    """Exactly three openings. Promotions and testimonials lead with their own, using only recorded words."""
    found = planner.hooks(brief(c, "instagram_reels", LONG), c["brand"])
    own = None
    if c["format"] == "promotion":
        line = planner.sentence(c["offer"])
        own = {"id": "h_offer", "angle": "Lead with the offer", "line": line, "pace": "Fast, type on screen", "why": "Puts the offer first.",
               "scene": {"type": "kinetic", "tone": "dark", "emphasis": []}}
    elif c["format"] == "testimonial" and c["testimonials"]:
        t = c["testimonials"][0]
        own = {"id": "h_voice", "angle": "A real customer's words", "line": planner.sentence(t["quote"]), "pace": "Calm, type on screen",
               "why": "Uses a quote with recorded permission.", "scene": {"type": "kinetic", "tone": "dark", "label": t["person"][:160], "emphasis": []}}
    if own:
        found = [own, *found[:2]]
    if c["format"] == "faceless_explainer":
        for h in found:
            if h["scene"]["type"] == "character":
                h["scene"] = {"type": "kinetic", "tone": "light", "emphasis": []}
    return found


def angles(c: dict[str, Any]) -> list[dict[str, Any]]:
    """Every argument the campaign could make, and why any of them cannot be used yet."""
    first = c["proof"][0] if c["proof"] else None
    who = c["testimonials"][0] if c["testimonials"] else None
    rows = [
        ("problem", "Name the problem", c["pain"] or c["brand"].get("pain", ""), "Describe the problem your customer has."),
        ("demo", "Show it working", first["say"] if first else "", "Add one checked fact about the product."),
        ("person", "Speak to the person", f"This is for {c['audience']}." if c["audience"] else "", "Say who this is for."),
        ("proof", "Lead with evidence", first["say"] if first else "", "Add proof with a source."),
        ("offer", "Lead with the offer", c["offer"], "Add an offer."),
        ("customer", "A customer's own words", who["quote"] if who else "", "Record a real customer's permission first."),
    ]
    out = []
    for key, name, line, missing in rows:
        source = {"demo": first, "proof": first}.get(key)
        out.append({"id": key, "angle": name, "audience": c["audience"], "line": line, "ready": bool(line), "missing": "" if line else missing,
                    "source": source["source"] if source else (who["evidence"] if key == "customer" and who else "")})
    return out


def project(c: dict[str, Any], variant: dict[str, Any], channel: str, aspect: str) -> dict[str, Any]:
    """A studio project for one variant, ready for the existing editor and renderer."""
    b = brief(c, channel, variant["seconds"])
    options = openings(c)
    chosen = next(h for h in options if h["id"] == variant["opening"])
    doc = planner.new_ad(f"{c['name'][:80]} {variant['id']}", b, c["brand"])
    doc.update(hooks=options, hook_id=chosen["id"], shots=planner.plan_shots(b, c["brand"], chosen), format={"aspect": aspect, "fps": 30})
    if c["format"] == "faceless_explainer":
        for s in doc["shots"]:
            if s["scene"]["type"] == "character":
                s["scene"] = {"type": "kinetic", "tone": "light", "label": s["scene"].get("label", ""), "emphasis": []}
    return doc


def shot_plan(doc: dict[str, Any]) -> list[dict[str, Any]]:
    out, at = [], 0.0
    for i, s in enumerate(doc["shots"], 1):
        secs = round(max(planner.read_seconds(s["line"]) + 0.5, s["hold"]), 1)
        out.append({"number": i, "purpose": s["purpose"], "starts": round(at, 1), "seconds": secs, "narration": s["line"], "picture": s["scene"]["type"],
                    "action": s["scene"].get("action", ""), "on_screen": s["scene"].get("label") or s["scene"].get("headline") or "", "source": s.get("source", "")})
        at += secs
    return out


def variants(c: dict[str, Any]) -> list[dict[str, Any]]:
    """A control plus versions that each change one thing, so a result can be traced to that change."""
    options = openings(c)
    control = next((h for h in options if h["id"] == FORMATS[c["format"]]["control"]), options[0])
    out = [{"id": "a-control", "control": True, "opening": control["id"], "cut": "long", "seconds": LONG, "changes": []}]
    for letter, h in zip("bc", (h for h in options if h["id"] != control["id"])):
        out.append({"id": f"{letter}-opening", "control": False, "opening": h["id"], "cut": "long", "seconds": LONG,
                    "changes": [{"variable": "opening", "from": control["angle"], "to": h["angle"]}]})
    out.append({"id": "d-short", "control": False, "opening": control["id"], "cut": "short", "seconds": SHORT,
                "changes": [{"variable": "length", "from": f"about {LONG} seconds", "to": f"about {SHORT} seconds"}]})
    return out


def plan(c: dict[str, Any]) -> dict[str, Any]:
    options = openings(c)
    made = []
    for v in variants(c):
        doc = project(c, v, "instagram_reels", "9:16")
        shots = shot_plan(doc)
        made.append({**v, "opening_line": doc["shots"][0]["line"], "shots": shots, "estimated_seconds": round(sum(s["seconds"] for s in shots), 1)})
    return {
        "angles": angles(c), "openings": options, "variants": made,
        "covers": [{"opening": h["id"], "line": h["line"], "words": len(h["line"].split()), "easy_to_read": len(h["line"].split()) <= 12} for h in options],
        "copy": {p: {h["id"]: copy_for(p, c, h["line"]) for h in options} for p in c["platforms"]},
        "note": "Drafted from your own words and checked facts. Seconds are estimates until the narration is recorded.",
    }


def copy_for(preset_id: str, c: dict[str, Any], opening: str) -> dict[str, Any]:
    """Platform copy. Supporting lines are dropped to fit; the offer and the disclaimer never are."""
    raw = presets.DATA["presets"][preset_id]
    cap = raw["limits"].get("caption_max", [None])[0]
    kit = c["brand"]
    tags = planner.copy_pack({"brand": kit, "brief": {}, "hooks": [{"id": "x", "line": ""}], "hook_id": "x", "shots": []})["hashtags"]
    facts = [planner.sentence(p["say"]) for p in c["proof"] if p["say"] not in opening]
    if raw.get("count") == "x":
        facts, tags = [], []
    close = planner.sentence(c["cta"] or c["offer"])
    while True:
        caption = "\n\n".join(x for x in (opening, "\n".join(facts), close, kit.get("disclaimer", "")) if x)
        if cap is None or not facts or presets.length(compose(caption, tags), raw.get("count")) <= cap:
            break
        facts.pop()
    return {"title": opening[:100] if raw.get("title") else "", "caption": caption, "hashtags": tags,
            "alt_text": f"Animated ad for {kit['name']}. It opens with the words: {opening}"}


def compose(caption: str, hashtags: list[str]) -> str:
    return "\n\n".join(x for x in (caption.strip(), " ".join(hashtags)) if x)
