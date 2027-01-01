"""Ready-to-publish check: reads the studio's own export evidence and never assumes a missing fact is fine."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from skills.creative.common import PLATFORMS, Strict


class Input(Strict):
    evidence: dict[str, Any]
    rights: dict[str, Any]
    channel: str
    text: str = ""
    fps: float | None = None
    today: date


class Check(Strict):
    name: str
    state: Literal["pass", "fail", "unknown"]
    detail: str


class Output(Strict):
    fits: bool
    checks: list[Check]
    by_hand: list[str]
    source: str


def run(inp: Input, ctx) -> dict:
    rule = PLATFORMS["platforms"].get(inp.channel)
    if not rule:
        raise ValueError(f"There is no channel called {inp.channel}.")
    ev, checks = inp.evidence, []

    def check(name: str, ok: bool | None, detail: str) -> None:
        checks.append({"name": name, "state": "unknown" if ok is None else "pass" if ok else "fail", "detail": detail})

    qa = ev.get("qa") or {}
    check("File passed inspection", qa.get("ok") is True, "; ".join(c["name"] for c in qa.get("checks", []) if not c["ok"]) or ("all checks passed" if qa.get("ok") else "no inspection on record"))
    check("Full quality", ev.get("quality") == "final", str(ev.get("quality", "not recorded")))
    check("Shape", ev.get("aspect") == rule["aspect"], f"{ev.get('aspect')}, this channel uses {rule['aspect']}")
    secs, size = ev.get("duration"), qa.get("size_bytes")
    lim = rule["seconds"]
    check("Length", None if secs is None or not lim else lim[0] <= secs <= lim[1], f"{secs} seconds" + (f", allowed {lim[0]} to {lim[1]}" if lim else ", no limit stated by the platform's page"))
    top = rule["bytes_max"]
    check("File size", None if size is None or not top else size <= top, f"{(size or 0) / 1e6:.1f} MB" + (f", allowed {top / 1e6:.0f}" if top else ", no limit stated"))
    if rule["fps"] and inp.fps is not None:
        check("Frame rate", rule["fps"][0] <= inp.fps <= rule["fps"][1], f"{inp.fps:g} a second")
    if inp.text:
        n = len(inp.text.encode("utf-16-le")) // 2 if rule.get("caption_unit") == "utf16" else len(inp.text)
        check("Post text", None if not rule["caption_max"] else n <= rule["caption_max"], f"{n} characters" + (f" of {rule['caption_max']}" if rule["caption_max"] else ", no limit stated"))
    items = inp.rights.get("items")
    missing = [i["item"] for i in items or [] if not i.get("rights")]
    check("Rights recorded", bool(items) and not missing, "missing for " + ", ".join(missing) if missing else f"{len(items or [])} items recorded")
    age = (inp.today - date.fromisoformat(PLATFORMS["verified_on"])).days
    check("Platform rules are recent", age <= PLATFORMS["stale_after_days"], f"checked {age} days ago")
    concept = [i["item"] for i in items or [] if i.get("concept")]
    by_hand = ["Watch it once at normal speed with sound.", f"Check the cover and text inside {rule['label']} before posting."]
    by_hand += [f"{c} is a concept. Do not present it as the real product." for c in concept]
    by_hand += [f"Confirm the terms: {i['item']}. {i['rights']}." for i in items or [] if "confirm" in str(i.get("rights", "")).lower() or "check the licence" in str(i.get("rights", "")).lower()]
    by_hand.append("Approve the exact file, text, account and time. Nothing has been published.")
    return {"fits": not any(c["state"] == "fail" for c in checks), "checks": checks, "by_hand": by_hand, "source": rule["source"]}
