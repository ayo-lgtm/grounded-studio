"""The demonstration projects, built with the same planner, document and store the studio uses.

    python -m grounded.production.demos --data data/studio [--lexura clarity.mp4 counsel.mp4]

Each call adds only the projects that are missing. Nothing is rendered or sent anywhere here.
"""
from __future__ import annotations

import argparse
import copy
import tempfile
from pathlib import Path
from typing import Any

import skia

from . import brands, document, gfx as g, planner, samples
from .store import Store

shot = planner.shot


def _project(name: str, kit: dict[str, Any], shots: list[dict[str, Any]], *, aspect: str = "9:16", mood: str = "steady", seed: int = 7,
             duration: float = 30, cta: str = "") -> dict[str, Any]:
    brief = {"product": kit["name"], "audience": kit.get("audience", ""), "pain": shots[0]["line"], "promise": kit.get("promise") or kit["name"],
             "cta": cta, "channel": "instagram_reels" if aspect == "9:16" else "youtube", "duration": duration, "budget_usd": 0, "facts": []}
    opening = {"id": "h_first", "angle": "As written", "line": shots[0]["line"], "scene": dict(shots[0]["scene"])}
    doc = {"schema": 1, "kind": "ad", "name": name, "workspace": "creative", "brief": brief, "brand": kit, "hooks": [opening], "hook_id": "h_first",
           "shots": shots, "voice": {"on": True, "id": "auto", "rate": 0}, "music": {"mood": mood, "db": -7, "seed": seed}, "captions": {"on": True},
           "format": {"aspect": aspect, "fps": 30}, "motion_kind": "Procedural animation and supplied footage. No generative video."}
    return document.clean(doc)


def lexura(clarity: str, counsel: str) -> dict[str, Any]:
    kit, src = brands.get("lexura"), "Lexura public sample file (fictional people), recorded 2027-01-01"

    def page(asset: str, line: str, label: str, at: float, hold: float) -> dict[str, Any]:
        return shot("Show", line, {"type": "screen", "asset": asset, "label": label, "trim_in": at}, hold, source=src)
    doc = _project("Lexura walkthrough", kit, [
        shot("Hook", kit["pain"], {"type": "kinetic", "tone": "dark", "emphasis": ["write"]}, 2.2, leave="wipe"),
        shot("Introduce", planner.sentence(kit["promise"]), {"type": "reveal", "text": kit["descriptor"]}, 2.6, enter="wipe"),
        page(clarity, "Tell it what happened, in your own words.", "Start with your words", 0, 3.2),
        page(clarity, "The money and the dates go in one place. This is a sample file, with made-up people.", "The money", 3.3, 4.6),
        page(clarity, "What happened is put in order, and each fact shows where it came from.", "What happened", 8.0, 4.6),
        page(clarity, "And what is still missing is marked, so you can see the gaps.", "Gaps are shown", 13.8, 4.2),
        page(counsel, "Then share it with a lawyer, or a legal aid office.", "For the lawyer", 0.2, 4.0),
        shot("Call to action", "Lexura. Keep a record. Know where you stand.",
             {"type": "endcard", "headline": kit["tagline"], "cta": kit["offer"], "disclaimer": kit["disclaimer"]}, 3.6, enter="wipe"),
    ], mood="warm", seed=11, duration=36, cta=kit["offer"])
    doc["captions"]["y"] = 0.8  # clear of the part of the screen being talked about
    return doc


def caughtfirst(screen: str) -> dict[str, Any]:
    kit = brands.get("caughtfirst")

    def page(line: str, label: str, at: float, hold: float) -> dict[str, Any]:
        return shot("Show", line, {"type": "screen", "asset": screen, "label": label, "trim_in": at}, hold,
                    source="Concept screen. CaughtFirst product vision: evidence, visible gaps, recheck after a fix")
    doc = _project("CaughtFirst explainer", kit, [
        shot("Hook", kit["pain"], {"type": "kinetic", "tone": "dark", "emphasis": ["unfinished"]}, 2.4, leave="wipe"),
        shot("Introduce", planner.sentence(kit["promise"]), {"type": "reveal", "text": kit["descriptor"]}, 2.6, enter="wipe"),
        page("Here, the orders page opens for someone who never signed in. You see the evidence, not a score.", "See the evidence", 0, 5.4),
        page("Payments were not checked. It says so, and it says why.", "Not checked", 6.0, 4.0),
        page("You fix the page. It runs the same check again, and shows the new result.", "Fix it and recheck", 10.0, 5.0),
        shot("Limit", "One fix, checked. The gaps are still listed.", {"type": "kinetic", "tone": "light", "emphasis": ["gaps"]}, 2.6),
        shot("Call to action", "CaughtFirst. Start with a free check.",
             {"type": "endcard", "headline": "Know before you launch", "cta": kit["offer"], "disclaimer": kit["disclaimer"]}, 3.4, enter="wipe"),
    ], mood="focused", seed=21, duration=32, cta=kit["offer"])
    doc["captions"]["y"] = 0.8  # the finding and its evidence sit where captions would normally go
    return document.clean(doc)


def short_film() -> dict[str, Any]:
    """One prop and one person carried through four connected shots."""
    kit = brands.custom("Grounded Studio", "#b8401f")
    return _project("One bag of rice (animated short)", kit, [
        shot("Scene 1", "Tola bought one bag of rice.", {"type": "character", "action": "carry"}, 4.2),
        shot("Scene 2", "First, it was the gym.", {"type": "character", "action": "squat"}, 5.2),
        shot("Scene 3", "Then, it was dinner.", {"type": "character", "action": "stir"}, 4.6),
        shot("Scene 4", "And tomorrow, it is leg day again.", {"type": "character", "action": "walk"}, 3.8, leave="fade"),
        shot("Title", "One bag of rice.", {"type": "endcard", "headline": "One bag of rice", "disclaimer": "An original animated short."}, 3.0, enter="fade"),
    ], mood="playful", seed=33, duration=21)


LSC = "Legal Services Corporation, The Justice Gap, 2022 (2021 survey)"
LSC_URLS = "https://justicegap.lsc.gov/resource/executive-summary/ and section-4-seeking-and-receiving-legal-help, read 2027-01-01"


def briefing() -> dict[str, Any]:
    kit = brands.custom("The Justice Gap", "#1f5f8b")
    kit["descriptor"] = "What a 2021 survey found in the United States"

    def bars(line: str, label: str, rows: list[tuple[str, float]], hold: float) -> dict[str, Any]:
        return shot("Evidence", line, {"type": "chart", "label": label, "bars": [{"label": a, "value": b} for a, b in rows], "unit": "%", "text": LSC},
                    hold, source=LSC_URLS)
    return _project("The justice gap (data briefing)", kit, [
        shot("Question", "When people with low incomes face a serious legal problem, do they get help?", {"type": "kinetic", "tone": "dark", "emphasis": ["help"]}, 3.0),
        shot("Introduce", "Here is what a national survey found in 2021.", {"type": "reveal", "text": kit["descriptor"]}, 2.8),
        bars("Three in four low-income households had at least one civil legal problem in a year.", "Most households had a problem",
             [("Low-income households with a civil legal problem that year", 74)], 5.0),
        bars("For serious problems, they looked for legal help only a quarter of the time. For ninety-two percent, they got no help, or not enough.",
             "Serious problems: little help", [("Got no legal help, or not enough", 92), ("Looked for legal help", 25)], 7.0),
        bars("Of the people who did not look for help, nearly half pointed to the cost.", "Nearly half named cost",
             [("Of those who did not seek help, named cost", 46)], 5.0),
        shot("Limits", "This is a survey of more than five thousand adults. It shows what people reported, not what caused it.",
             {"type": "kinetic", "tone": "light", "emphasis": ["reported"]}, 4.0),
        shot("Close", "Read the full report. The Justice Gap.",
             {"type": "endcard", "headline": "Read the full report", "cta": "justicegap.lsc.gov", "disclaimer": "Figures: " + LSC}, 3.6),
    ], aspect="16:9", mood="focused", seed=5, duration=40)


# ---- a labelled concept screen: one finding, two things not checked, then the same check after a fix ----

INK, PAPER, MUTED, LINE, BAD, GOOD = "#14181f", "#f5f6f8", "#555d69", "#dfe3e8", "#b3261e", "#1c6b4a"


def caughtfirst_screen(c: skia.Canvas, t: float) -> None:
    f = lambda s, w=600: g.font("archivo", s, w)  # noqa: E731
    fixed = g.in_out(g.prog(t, 11.6, 0.5))
    c.clear(g.color(PAPER))
    g.text(c, "9:41", 52, 62, f(30, 700), g.fill(INK))
    g.text(c, "Sample shop app", 48, 176, f(58, 800), g.fill(INK))
    busy = 10.3 <= t < 11.6
    state = "Checking this page again..." if busy else "Checked again after your fix" if t >= 11.6 else "3 parts checked, 2 not checked"
    g.text(c, state, 48, 228, f(32, 600), g.fill(MUTED))
    if busy:
        c.drawRRect(g.rrect(48, 250, 684, 10, 5), g.fill(LINE))
        c.drawRRect(g.rrect(48, 250, 684 * g.in_out(g.prog(t, 10.3, 1.3)), 10, 5), g.fill(INK))

    def card(y: float, h: float, at: float) -> float:
        k = g.out_cubic(g.prog(t, at, 0.4))
        c.drawRRect(g.rrect(48, y + (1 - k) * 50, 684, h, 24), g.fill("#ffffff", k))
        return k

    def pill(text: str, x: float, y: float, colour: str, k: float) -> None:
        fnt = f(28, 800)
        c.drawRRect(g.rrect(x, y, fnt.measureText(text) + 40, 48, 24), g.fill(colour, k))
        g.text(c, text, x + 20, y + 34, fnt, g.fill("#ffffff", k))

    k = card(290, 440, 0.2)
    pill("Problem" if fixed < 0.5 else "Fixed", 82, 322, g.mix(BAD, GOOD, fixed), k)
    g.text(c, "Orders page", 82, 430, f(44, 800), g.fill(INK, k))
    g.text(c, "Opens without signing in" if fixed < 0.5 else "Now asks you to sign in", 82, 480, f(34, 600), g.fill(MUTED, k))
    e = g.out_cubic(g.prog(t, 1.2, 0.4))
    c.drawRRect(g.rrect(82, 512, 616, 186, 16), g.fill(PAPER, e))
    g.text(c, "Evidence", 110, 558, f(28, 800), g.fill(INK, e))
    g.text(c, "Visited /orders/118, signed out", 110, 606, f(30, 500), g.fill(INK, e))
    now = "Got 401, sign-in needed" if fixed >= 0.5 else "Got 200, and the page was shown"
    g.text(c, now, 110, 654, f(30, 800), g.fill(g.mix(BAD, GOOD, fixed), e))
    for i, (name, why) in enumerate((("Payments", "No test keys were given"), ("Mobile app", "Not connected"))):
        y = 760 + i * 210
        k = card(y, 190, 0.5 + i * 0.15)
        glow = g.in_out(g.prog(t, 6.4 + i * 0.5, 0.3)) * (1 - g.in_out(g.prog(t, 9.4, 0.3)))
        if glow > 0:
            c.drawRRect(g.rrect(48, y, 684, 190, 24), g.stroke(MUTED, 5, glow))
        pill("Not checked", 82, y + 26, MUTED, k)
        g.text(c, name, 82, y + 122, f(38, 800), g.fill(INK, k))
        g.text(c, why, 82, y + 164, f(30, 500), g.fill(MUTED, k))
    k = card(1180, 170, 0.8)
    pill("No problem found", 82, 1206, INK, k)
    g.text(c, "Sign-up form, Home page", 82, 1310, f(34, 700), g.fill(INK, k))
    press = 1 - 0.04 * g.clamp(1 - abs(t - 10.25) / 0.12)
    c.save()
    c.translate(390, 1456)
    c.scale(press, press)
    c.drawRRect(g.rrect(-342, -58, 684, 116, 28), g.fill(INK))
    g.text(c, "Check again", 0, 14, f(40, 700), g.fill(PAPER), "center")
    c.restore()


def build(store: Store, lexura_media: tuple[Path, Path] | None = None) -> dict[str, str]:
    have = {p["name"]: p["id"] for p in store.projects()}
    owned = {r["name"]: r["id"] for r in store.all("SELECT id,name FROM assets")}
    made: dict[str, str] = {}

    def media(name: str, path: Path, rights: str, note: str, concept: bool = False) -> str:
        return owned.get(name) or store.add_asset(path, name, rights, note, concept=concept)["id"]

    def add(key: str, doc: dict[str, Any]) -> None:
        made[key] = have.get(doc["name"]) or store.create(doc, "Demonstration project")["id"]

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        name = "CaughtFirst check (concept)"
        path = Path(tmp) / "check.mp4"
        if name not in owned:
            samples._encode(path, 780, 1600, 17.0, caughtfirst_screen)
        add("caughtfirst", caughtfirst(media(name, path, "synthetic", "Drawn for this demo. Not a picture of the live product.", True)))
    add("short", short_film())
    add("briefing", briefing())
    if lexura_media:
        note = "Recorded from Lexura's public sample page. The people and addresses in it are fictional."
        ids = [media(n, p, "own", note) for n, p in zip(("Lexura sample file", "Lexura sheet for the lawyer"), lexura_media)]
        add("lexura", lexura(*ids))
    sample = samples.install(store)
    brief = {"asset_id": sample["screen"], "clip_id": sample["clip"], "channel": "instagram_reels", "duration": 25}
    base = planner.new_ad("Popmiles for every screen: vertical", brief, brands.get("popmiles"))
    for key, aspect, title in (("vertical", "9:16", "vertical"), ("square", "1:1", "square"), ("wide", "16:9", "wide")):
        doc = copy.deepcopy(base)
        doc["name"] = f"Popmiles for every screen: {title}"
        doc["format"]["aspect"] = aspect
        for s in doc["shots"]:
            if s["scene"]["type"] == "footage":
                s["scene"]["focus"] = planner.crop_for(aspect)
        add(key, document.clean(doc))
    return made


if __name__ == "__main__":
    a = argparse.ArgumentParser(description="Add the demonstration projects to a studio folder.")
    a.add_argument("--data", required=True, type=Path)
    a.add_argument("--lexura", nargs=2, type=Path, metavar=("FILE", "SHEET"))
    args = a.parse_args()
    for demo, pid in build(Store(args.data), tuple(args.lexura) if args.lexura else None).items():
        print(f"{demo:12} {pid}")
