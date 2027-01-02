"""Local planner: turns a brief into three different openings and an editable shot plan. No text service needed."""
from __future__ import annotations

import re
import uuid
from typing import Any

WORDS_PER_SECOND = 3.1  # measured on the local voices at normal speed
CHANNELS = {
    "instagram_reels": {"label": "Instagram Reels", "aspect": "9:16"},
    "tiktok": {"label": "TikTok", "aspect": "9:16"},
    "youtube_shorts": {"label": "YouTube Shorts", "aspect": "9:16"},
    "instagram_feed": {"label": "Instagram feed", "aspect": "4:5"},
    "linkedin": {"label": "LinkedIn", "aspect": "1:1"},
    "youtube": {"label": "YouTube", "aspect": "16:9"},
}


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def sentence(s: str) -> str:
    s = " ".join(s.split())
    return s if not s or s[-1] in ".?!" else s + "."


def read_seconds(text: str) -> float:
    return round(len(text.split()) / WORDS_PER_SECOND + 0.18 * len(re.findall(r"[.?!,]", text)), 1)


def _emphasis(line: str) -> list[str]:
    words = [re.sub(r"\W", "", w) for w in line.split()]
    return [max(words, key=len)] if words else []


def words(line: str, tone: str) -> dict[str, Any]:
    return {"type": "kinetic", "tone": tone, "emphasis": _emphasis(line)}


def turn_shot(hook: dict[str, Any]) -> dict[str, Any]:
    return shot("Turn", hook["turn"], words(hook["turn"], "light" if hook["scene"].get("tone") == "dark" else "dark"), 2.0)


# An instruction to the viewer, at the start of a sentence or joined to one. "Free to start" is an offer, not an ask.
ASK = re.compile(r"(?:^|[.!?,;:]\s+|\b(?:and|then)\s+)(?:tap|try|start|get|join|see|tell|open|visit|book|download|sign up|check|find|ask|write|"
                 r"send|watch|learn|paste|run|scan|go to|swipe|order|buy|call|comment|follow|save|share)\b", re.I)


def main_message(brief: dict[str, Any], kit: dict[str, Any]) -> str:
    """The one thing people should remember. It is said right after the opening, in every ad."""
    return sentence(brief.get("message") or brief.get("promise") or kit.get("message") or kit.get("promise") or "")


def hooks(brief: dict[str, Any], kit: dict[str, Any]) -> list[dict[str, Any]]:
    """Three openings that differ in argument, picture and pace, not only in wording."""
    name = kit["name"]
    pain = sentence(brief.get("pain") or kit.get("pain") or f"{name} starts with the part that slows you down")
    facts = brief.get("facts") or kit.get("facts") or []
    first = facts[0]["say"] if facts else sentence(brief.get("promise") or kit.get("promise") or f"Here is {name}")
    asset = brief.get("asset_id")
    written = kit.get("openings") or {}
    who = (brief.get("audience") or kit.get("audience") or "you").strip().rstrip(".")
    demo = sentence(written.get("demo") or first)
    human = sentence(written.get("human") or f"Made for {who[0].lower() + who[1:] if who else 'you'}")
    demo_scene = {"type": "screen", "asset": asset} if asset else words(demo, "light")
    # What the usual answer gets wrong, then what is true. Someone who typed their own problem gets their own words.
    own = brief.get("assumes") or (kit.get("assumes") if brief.get("pain") in (None, "", kit.get("pain")) else "")
    turn = (brief.get("reality") or kit.get("reality") or "") if own else ""
    opening = ({"id": "h_tension", "angle": "What everyone assumes", "line": sentence(own), "turn": sentence(turn), "pace": "Fast, then a turn",
                "why": "Says what the usual answer gets wrong, then what is true.", "scene": words(own, "dark")} if own else
               {"id": "h_tension", "angle": "Name the problem", "line": pain, "pace": "Fast, type on screen",
                "why": "Opens on something the viewer already feels.", "scene": words(pain, "dark")})
    return [
        opening,
        {"id": "h_demo", "angle": "Show it first", "line": demo, "pace": "Medium, action from the first frame",
         "why": "Starts with the product doing something, before any explanation.", "scene": demo_scene},
        {"id": "h_human", "angle": "Speak to the person", "line": human, "pace": "Calm, one thought at a time",
         "why": "Leads with recognition instead of a problem.", "scene": words(human, "light")},
    ]


def shot(purpose: str, line: str, scene: dict[str, Any], hold: float = 1.6, **kw: Any) -> dict[str, Any]:
    return {"id": new_id("shot"), "purpose": purpose, "line": line, "scene": scene, "hold": hold, "locked": False,
            "enter": "cut", "leave": "cut", **kw}


def crop_for(aspect: str) -> list[float]:
    """Where to crop tall footage in a shorter frame. Faces sit in the upper third, and captions near the bottom."""
    return [0.5, 0.33 if aspect == "16:9" else 0.21]


def _fact_scene(fact: dict[str, Any], asset: str | None, clip: str | None, used: set[str]) -> dict[str, Any]:
    show = fact.get("show")
    label = fact.get("label", "")
    if show == "screen" and asset:
        return {"type": "screen", "asset": asset, "label": label}
    if show == "stir" and clip:
        return {"type": "footage", "asset": clip, "label": label}
    if show in {"squat", "stir", "walk", "carry"}:
        return {"type": "character", "action": show, "label": label}
    if asset and "screen" not in used:
        return {"type": "screen", "asset": asset, "label": label}
    return words(fact["say"], "light" if "dark" in used else "dark")


def plan_shots(brief: dict[str, Any], kit: dict[str, Any], hook: dict[str, Any]) -> list[dict[str, Any]]:
    asset, clip = brief.get("asset_id"), brief.get("clip_id")
    facts = list(brief.get("facts") or kit.get("facts") or [])
    target = float(brief.get("duration", 25))
    opening = dict(hook["scene"])
    shots = [shot("Hook", hook["line"], opening, 2.2, leave="cut" if hook.get("turn") else "wipe")]
    if hook.get("turn"):
        shots.append(turn_shot(hook) | {"leave": "wipe"})
    message = main_message(brief, kit) or sentence(kit["name"])
    # Show the product while saying it. Without a recording, the name and logo carry it.
    scene = {"type": "screen", "asset": asset, "label": ""} if asset else {"type": "reveal", "text": kit.get("descriptor", "")}
    shots.append(shot("Main message", message, scene, 2.6, enter="wipe"))
    offer = sentence(brief.get("cta") or kit.get("offer") or "")
    ask = offer if ASK.search(offer) else f"Try {kit['name']} today. {offer}".strip()
    close = " ".join(x for x in ("" if kit["name"] in ask else f"{kit['name']}.", sentence(kit.get("tagline") or ""), ask) if x and x != ".")
    budget = target - read_seconds(close) - 1.6 - sum(read_seconds(s["line"]) + 0.5 for s in shots)
    used: set[str] = set()
    for fact in facts:
        cost = read_seconds(fact["say"]) + 0.5
        if budget < cost - 4 and any(s["purpose"] == "Show" for s in shots):
            break
        budget -= cost
        scene = _fact_scene(fact, asset, clip, used)
        used.update({scene["type"], scene.get("tone", "")})
        shots.append(shot("Show", sentence(fact["say"]), scene, 2.2, source=fact.get("source", "")))
    shots[-1]["leave"] = "wipe"
    shots.append(shot("Call to action", close, {
        "type": "endcard", "headline": kit.get("tagline") or kit["name"], "cta": brief.get("cta") or kit.get("offer") or "See how it works",
        "disclaimer": kit.get("disclaimer", "")}, 3.2, enter="wipe"))
    return shots


def set_hook(doc: dict[str, Any], hook_id: str) -> None:
    """Swap the opening, and the reply that belongs to it. Every other shot, and a reply someone has edited, stays as it is."""
    before = next((h for h in doc["hooks"] if h["id"] == doc["hook_id"]), {})
    hook = next((h for h in doc["hooks"] if h["id"] == hook_id), None)
    if hook is None:
        raise KeyError("unknown opening")
    doc["hook_id"] = hook_id
    shots = doc["shots"]
    shots[0].update({"line": hook["line"], "scene": dict(hook["scene"])})
    reply = shots[1] if len(shots) > 1 and shots[1]["purpose"] == "Turn" and not shots[1].get("locked") and shots[1]["line"] == before.get("turn") else None
    if reply and not hook.get("turn"):
        shots[0]["leave"] = reply["leave"]
        shots.remove(reply)
    elif hook.get("turn") and not any(s["purpose"] == "Turn" for s in shots):
        shots.insert(1, turn_shot(hook) | {"leave": shots[0].get("leave", "cut")})
        shots[0]["leave"] = "cut"


TAGS = {"popmiles": ["#homeworkout", "#strengthtraining", "#mealideas"], "caughtfirst": ["#buildinpublic", "#softwarelaunch"]}


def copy_pack(doc: dict[str, Any]) -> dict[str, Any]:
    kit, brief = doc["brand"], doc["brief"]
    # The words people will hear first, which may have been edited since the opening was chosen.
    first = doc["shots"][0]
    hook = first if first["purpose"] == "Hook" and first["line"] else next(h for h in doc["hooks"] if h["id"] == doc["hook_id"])
    facts = [s["line"] for s in doc["shots"] if s["purpose"] == "Show"]
    cta = brief.get("cta") or kit.get("offer") or ""
    body = "\n".join(facts)
    return {
        "headline": hook["line"],
        "caption": f"{hook['line']}\n\n{body}\n\n{sentence(cta)}\n\n{kit.get('disclaimer', '')}".strip(),
        "short": f"{hook['line']} {sentence(cta)}",
        "hashtags": list(TAGS.get(kit["id"], [])),
        "alt_text": f"Animated video ad for {kit['name']}. " + " ".join(s["purpose"] + ": " + s["line"] for s in doc["shots"]),
        "status": "Draft. Nothing has been published.",
    }


def new_ad(name: str, brief: dict[str, Any], kit: dict[str, Any]) -> dict[str, Any]:
    options = hooks(brief, kit)
    chosen = options[0]
    channel = CHANNELS[brief.get("channel", "instagram_reels")]
    shots = plan_shots(brief, kit, chosen)
    for s in shots:
        if s["scene"]["type"] == "footage":
            s["scene"]["focus"] = crop_for(channel["aspect"])
    return {
        "schema": 1, "kind": "ad", "name": name, "workspace": "creative", "brief": brief, "brand": kit, "hooks": options,
        "hook_id": chosen["id"], "shots": shots,
        "voice": {"on": True, "id": "auto", "rate": 0}, "music": {"mood": "steady", "db": -7, "seed": 7},
        "captions": {"on": True}, "format": {"aspect": channel["aspect"], "fps": 30},
        "motion_kind": "Procedural animation and supplied footage. No generative video.",
    }
