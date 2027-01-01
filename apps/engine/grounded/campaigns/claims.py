"""Claim review. Word checks that stop risky copy. They find candidates for a person to judge; they do not prove a claim is true."""
from __future__ import annotations

import re
from typing import Any

from grounded.production import brands

from .presets import finding

URGENCY = r"\b(last chance|hurry|act now|today only|ends (?:today|tonight|soon)|selling (?:out|fast)|almost gone|limited time|only \d+ (?:left|spots?|places?)|don'?t miss out)\b"
OUTCOME = r"\b(guarantee[ds]?|risk[- ]free|proven|clinically|scientifically|number one|best in the world|always works|never fails|instant results|cures?|100 ?%)(?!\w)"
PRAISE = r"\b(customers? (?:say|love)|users? (?:say|love)|people are saying|rated \d|\d(?:\.\d)? stars?|five[- ]star|reviews? say|thousands of (?:happy|people|users|customers))\b"
TOPICS = {
    "legal": r"\b(legal|lawyers?|attorneys?|court|lawsuit|immigration|contract law|visa)\b",
    "health": r"\b(medical|medicine|diagnos\w+|treat(?:s|ment)|heal(?:s|ing)?|injur\w+|lose weight|weight loss|burn fat|diet|calories|blood pressure|anxiety|depression|pain relief)\b",
    "security": r"\b(secure|security|hack\w*|vulnerabilit\w+|breach\w*|encrypt\w+|compliant|compliance|certified|privacy)\b",
}
BRAND_TOPICS = {"lexura": {"legal"}, "caughtfirst": {"security"}}


def numbers(text: str) -> set[str]:
    return {m.replace(",", "").replace(" ", "").lower() for m in re.findall(r"(?<![\w#])\d[\d,.]*\s?(?:%|x\b)", text, re.I)}


def topics(text: str, kit: dict[str, Any]) -> set[str]:
    low = text.lower().replace((kit.get("disclaimer") or "\0").lower(), " ")
    return {t for t, pat in TOPICS.items() if re.search(pat, low)} | BRAND_TOPICS.get(kit["id"], set())


def review(text: str, kit: dict[str, Any], campaign: dict[str, Any], signed: dict[str, Any]) -> list[dict[str, str]]:
    """Check everything a viewer will read or hear against the campaign's recorded proof, offer end date and permissions."""
    body = re.sub(re.escape(kit["disclaimer"]), " ", text, flags=re.I) if kit.get("disclaimer") else text
    out = [finding("block", "claims", p + ".") for p in brands.claim_problems(body, kit) if "do-not-say" in p]
    backed = set().union(*(numbers(p["say"]) for p in campaign["proof"])) if campaign["proof"] else set()
    for n in sorted(numbers(body) - backed):
        out.append(finding("block", "claims", f"“{n}” needs a source. Add it to this campaign's proof, with where it came from."))
    if m := re.search(URGENCY, body, re.I):
        if campaign.get("offer_ends"):
            out.append(finding("warn", "claims", f"“{m.group(0)}” is only fair if the offer really ends on {campaign['offer_ends']}."))
        else:
            out.append(finding("block", "claims", f"“{m.group(0)}” sounds urgent, but no end date is recorded for the offer."))
    if m := re.search(OUTCOME, body, re.I):
        out.append(finding("block", "claims", f"“{m.group(0)}” promises an outcome. Say what the product does instead."))
    if (m := re.search(PRAISE, body, re.I)) and not campaign["testimonials"]:
        out.append(finding("block", "claims", f"“{m.group(0)}” is a customer claim, and no permission is recorded."))
    if campaign["format"] == "testimonial" and not campaign["testimonials"]:
        out.append(finding("block", "claims", "A testimonial needs a real person's recorded permission."))
    for t in sorted(topics(body, kit)):
        if not (signed.get(t) or {}).get("by"):
            out.append(finding("block", "reviews", f"This touches on {t}. Someone must review the {t} wording and sign it off."))
    return out
