"""Brand kits. Every fact a planner may say carries its source and the date it was checked.

Names, colours and the Popmiles mark come from the founder's own product
repositories. Popmiles was called Heft and CaughtFirst was called TrueTag.
"""
from __future__ import annotations

import copy
import re
from typing import Any

CHECKED = "2027-01-01"

KITS: dict[str, dict[str, Any]] = {
    "popmiles": {
        "id": "popmiles", "name": "Popmiles", "font": "archivo",
        "palette": {"ink": "#15191c", "paper": "#f6f7f8", "muted": "#545c62", "accent": "#c4261b"},
        "tagline": "Your pace. Your promise.",
        "descriptor": "Workouts and meals that fit the day you have",
        "message": "Popmiles gives you a personal workout plan from whatever you have.",
        "promise": "Popmiles plans workouts around your equipment and your time",
        "logo": {"width": 12, "strokes": [
            {"color": "#22282c", "ops": [["M", 21.5, 89], ["L", 21.5, 45.5], ["A", 50, 45.5, 28.5, 180, 270]]},
            {"color": "#c4261b", "ops": [["M", 38.5, 89], ["L", 38.5, 45.5], ["A", 50, 45.5, 11.5, 180, 270]]}]},
        "pronounce": {"Popmiles": "Pop miles"},
        "facts": [
            {"id": "equipment", "say": "It only plans lifts you can do, with the equipment and the time you have.", "label": "Use what you have",
             "show": "screen", "source": "Popmiles public FAQ: Do I need a gym?"},
            {"id": "progress", "say": "Hit every rep, and the weight goes up next time. That's the rule, in writing.", "label": "A rule you can read",
             "show": "kinetic", "source": "Popmiles public FAQ: How does Popmiles pick my weights?"},
            {"id": "meals", "say": "And it suggests meals from the kitchens you cook in.", "label": "Meals you choose",
             "show": "stir", "source": "Popmiles public FAQ: Are the meals medical or diet advice?"},
        ],
        "offer": "Free to start",
        "disclaimer": "Meal ideas only. Not medical or diet advice.",
        "pain": "You don't need a gym membership to start. You need a plan.",
        "openings": {"demo": "No gym. No equipment. You still get a workout.", "human": "That workout wasn't made for you. This one is."},
        "audience": "People who train around work and family",
        "banned": ["AI-powered", "crush", "unlock", "journey", "no excuses", "cheat", "lazy", "earn miles", "#1", "best app", "guaranteed", "AI coach", "App Store", "Google Play"],
        "voice_note": "Calm, plain and on your side. No exclamation marks, no guilt.",
    },
    "lexura": {
        "id": "lexura", "name": "Lexura", "font": "atkinson",
        "palette": {"ink": "#12172b", "paper": "#f7f8fb", "muted": "#555c70", "accent": "#0f37ff"},
        "tagline": "Keep a record. Know where you stand.", "descriptor": "Keep a record. Know where you stand.",
        "promise": "Lexura helps you write down what happened and keep it in order",
        "logo": {"width": 9, "strokes": [
            {"color": "#12172b", "ops": [["M", 25, 22], ["L", 25, 78], ["L", 78, 78]]},
            {"color": "#12172b", "ops": [["M", 53, 28], ["L", 64, 28]]},
            {"color": "#12172b", "ops": [["M", 53, 50], ["L", 73, 50]]}]},
        "pronounce": {"Lexura": "Lex ura"},
        "facts": [
            {"id": "story", "say": "Say what happened, in your own words.", "label": "Your words", "show": "screen", "source": "Lexura public home page, 2027-01-01"},
            {"id": "gaps", "say": "Every part is marked solid, missing or unknown. So you can see the gaps.", "label": "Gaps are shown", "show": "screen", "source": "Lexura public home page, 2027-01-01"},
            {"id": "handover", "say": "Then print it, share it, or hand it to a lawyer.", "label": "Yours to hand over", "show": "screen", "source": "Lexura public home page, 2027-01-01"},
        ],
        "offer": "Tell Lexura what happened", "disclaimer": "Not a law firm. Not legal advice.",
        "assumes": "They'll remember it their way.", "reality": "Write it down your way, while you still can.",
        "openings": {"demo": "This is what happened, in order, with the gaps marked.", "human": "It's two in the morning, and you're still going over it."},
        "pain": "Something went wrong. What should you write down?", "audience": "People facing a legal problem on their own",
        "banned": ["guaranteed", "win your case", "replace your lawyer", "legal advice you can trust"],
        "voice_note": "Calm and plain. Never say whether someone has a case, will win, or should act by a date.",
    },
    "caughtfirst": {
        "id": "caughtfirst", "name": "CaughtFirst", "font": "archivo",
        "palette": {"ink": "#14181f", "paper": "#f5f6f8", "muted": "#555d69", "accent": "#1c6b4a"},
        "tagline": "", "descriptor": "Launch checks for software built with AI",
        "promise": "CaughtFirst checks your code or live site before you launch", "logo": None,
        "pronounce": {"CaughtFirst": "Caught First"},
        "facts": [
            {"id": "evidence", "say": "Every problem comes with its evidence. Not a score.", "label": "Evidence, not a score", "show": "kinetic",
             "source": "CaughtFirst product vision"},
            {"id": "gaps", "say": "And it tells you what it didn't check.", "label": "Gaps stay visible", "show": "kinetic",
             "source": "CaughtFirst product vision"},
        ],
        "offer": "Start with a free check", "disclaimer": "Finds common launch risks in the scope it shows. Not a certification.",
        "assumes": "Your app works when you're signed in.", "reality": "Has anyone tried it signed out?",
        "openings": {"demo": "This page opens for anyone. It shouldn't.", "human": "You built it in a weekend. Now real people are about to use it."},
        "pain": "You built it with AI. Do you know what is unfinished?", "audience": "Founders who build with AI",
        "banned": ["certified", "compliant", "secure", "finds everything", "barcode", "guaranteed", "most accurate"],
        "voice_note": "Plain words. Never claim certification or complete coverage.",
    },
}


def get(brand_id: str) -> dict[str, Any]:
    if brand_id not in KITS:
        raise KeyError(f"unknown brand {brand_id}")
    return copy.deepcopy(KITS[brand_id])


def custom(name: str, accent: str = "#2456a6") -> dict[str, Any]:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        raise ValueError("accent must be a colour like #2456a6")
    # Built from nothing, never from another brand: a new brand must not inherit someone else's logo, facts or offer.
    kit: dict[str, Any] = dict.fromkeys(("tagline", "descriptor", "message", "promise", "offer", "disclaimer", "pain", "assumes", "reality", "audience"), "")
    kit.update({"id": "custom", "name": name, "font": "archivo", "logo": None, "facts": [], "pronounce": {}, "banned": ["guaranteed"],
                "palette": {"ink": "#15191c", "paper": "#f6f7f8", "muted": "#545c62", "accent": accent.lower()}, "voice_note": "", "openings": {}})
    return kit


def picture_logo(data: bytes) -> dict[str, str]:
    """Redraw an uploaded logo as a small PNG. Only the picture survives: no location, author or other hidden details."""
    import base64
    import io

    from PIL import Image
    if not 0 < len(data) <= 10_000_000:
        raise ValueError("Use a logo file under 10 MB.")
    try:
        im = Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP"))
        if im.width * im.height > 40_000_000:
            raise ValueError("That logo is too large. Use one under 40 megapixels.")
        im = im.convert("RGBA")
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("That file is not a PNG, JPEG or WebP picture.") from e
    box = im.getchannel("A").getbbox()
    if box is None:
        raise ValueError("That picture is empty.")
    im = im.crop(box)
    im.thumbnail((480, 480))
    clean = Image.new("RGBA", im.size)
    clean.paste(im)
    out = io.BytesIO()
    clean.save(out, "PNG", optimize=True)
    if out.tell() > 290_000:
        out = io.BytesIO()
        clean.quantize(128, method=Image.Quantize.FASTOCTREE).save(out, "PNG", optimize=True)
    return {"png": base64.b64encode(out.getvalue()).decode()}


def logo_shows(logo: dict[str, Any] | None, paper: str) -> bool:
    """Whether enough of a picture logo differs from the light colour it sits on."""
    if not logo or "png" not in logo:
        return True
    import base64
    import io

    import numpy as np
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(base64.b64decode(logo["png"])), formats=("PNG",))
        if max(im.size) > 480:
            raise ValueError("unsupported logo")
        im = im.convert("RGBA").resize((48, 48))
    except ValueError:
        raise
    except Exception as e:
        raise ValueError("unsupported logo") from e
    back = tuple(int(paper[i:i + 2], 16) for i in (1, 3, 5))
    px = np.asarray(im).astype(int)
    return int(((px[..., 3] > 60) & (abs(px[..., :3] - back).max(axis=-1) > 48)).sum()) >= 0.04 * 48 * 48


VAGUE = ("seamless", "seamlessly", "empower", "elevate", "revolutionary", "game-changer", "game changer", "cutting-edge", "next-level", "supercharge",
         "solution", "solutions", "leverage", "effortless", "effortlessly", "all-in-one", "take control", "say goodbye", "look no further", "transform")


def opening_problems(text: str, kit: dict[str, Any]) -> list[str]:
    """Reasons a viewer would scroll past this first line."""
    low, words = text.lower().strip(), text.split()
    out = []
    if len(words) > 16:
        out.append(f"This opening is {len(words)} words. Under 16 is easier to follow.")
    if kit.get("name") and low.startswith(kit["name"].lower()):
        out.append("This opens with your name. Open with the viewer's day, then say who you are.")
    if re.match(r"(are you tired of|do you struggle|introducing|meet |this is for |welcome to|in today's)", low):
        out.append("Many ads open this way. Try one real thing from your customer's day.")
    return out


def vague_words(text: str) -> list[str]:
    return [f"“{w}” could be said about anything. Say what happens instead." for w in VAGUE if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text.lower())]


def claim_problems(text: str, kit: dict[str, Any]) -> list[str]:
    """Words this brand may not use, and number claims that need evidence."""
    low = text.lower()
    found = [f"“{b}” is on {kit['name']}'s do-not-say list" for b in kit.get("banned", [])
             if re.search(rf"(?<!\w){re.escape(b.lower())}(?!\w)", low)]
    if re.search(r"\d+\s?%|\b\d+x\b", low):
        found.append("A number claim needs a source before you publish it")
    return found
