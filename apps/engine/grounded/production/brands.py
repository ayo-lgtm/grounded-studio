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
        "promise": "Popmiles plans workouts around your equipment and your time",
        "logo": {"width": 12, "strokes": [
            {"color": "#22282c", "ops": [["M", 21.5, 89], ["L", 21.5, 45.5], ["A", 50, 45.5, 28.5, 180, 270]]},
            {"color": "#c4261b", "ops": [["M", 38.5, 89], ["L", 38.5, 45.5], ["A", 50, 45.5, 11.5, 180, 270]]}]},
        "pronounce": {"Popmiles": "Pop miles"},
        "facts": [
            {"id": "equipment", "say": "Tick what you have. A full rack, a chair, or a bag of rice.", "label": "Use what you have",
             "show": "screen", "source": "Popmiles public FAQ: Do I need a gym?"},
            {"id": "progress", "say": "Hit every rep, and the weight goes up next time.", "label": "A rule you can read",
             "show": "squat", "source": "Popmiles public FAQ: How does Popmiles pick my weights?"},
            {"id": "meals", "say": "Then get meal ideas from the kitchens you choose.", "label": "Meals you choose",
             "show": "stir", "source": "Popmiles public FAQ: Are the meals medical or diet advice?"},
        ],
        "offer": "Free to start",
        "disclaimer": "Meal ideas only. Not medical or diet advice.",
        "pain": "Your week changed. Your workout plan should change too.",
        "audience": "People who train around work and family",
        "banned": ["AI-powered", "crush", "unlock", "journey", "no excuses", "cheat", "lazy", "earn miles", "#1", "best app", "guaranteed"],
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
            {"id": "story", "say": "Tell it what happened, in your own words.", "label": "Your words", "show": "screen", "source": "Lexura public home page, 2027-01-01"},
            {"id": "gaps", "say": "Every section is marked solid, missing or unknown.", "label": "Gaps are shown", "show": "screen", "source": "Lexura public home page, 2027-01-01"},
            {"id": "handover", "say": "Print it, share it, or hand it to a lawyer.", "label": "Yours to hand over", "show": "screen", "source": "Lexura public home page, 2027-01-01"},
        ],
        "offer": "Tell Lexura what happened", "disclaimer": "Not a law firm. Not legal advice.",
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
            {"id": "evidence", "say": "Each finding shows its evidence.", "label": "Evidence, not a score", "show": "kinetic",
             "source": "CaughtFirst product vision"},
            {"id": "gaps", "say": "And it shows what was not checked.", "label": "Gaps stay visible", "show": "kinetic",
             "source": "CaughtFirst product vision"},
        ],
        "offer": "Start with a free check", "disclaimer": "Finds common launch risks in the scope it shows. Not a certification.",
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
    kit: dict[str, Any] = dict.fromkeys(("tagline", "descriptor", "promise", "offer", "disclaimer", "pain", "audience"), "")
    kit.update({"id": "custom", "name": name, "font": "archivo", "logo": None, "facts": [], "pronounce": {}, "banned": ["guaranteed"],
                "palette": {"ink": "#15191c", "paper": "#f6f7f8", "muted": "#545c62", "accent": accent.lower()}, "voice_note": ""})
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


def claim_problems(text: str, kit: dict[str, Any]) -> list[str]:
    """Words this brand may not use, and number claims that need evidence."""
    low = text.lower()
    found = [f"“{b}” is on {kit['name']}'s do-not-say list" for b in kit.get("banned", [])
             if re.search(rf"(?<!\w){re.escape(b.lower())}(?!\w)", low)]
    if re.search(r"\d+\s?%|\b\d+x\b", low):
        found.append("A number claim needs a source before you publish it")
    return found
