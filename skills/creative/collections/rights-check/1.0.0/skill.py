"""Rights check: one row per thing used, with the next step for anything unsettled."""
from __future__ import annotations

from typing import Literal

from skills.creative.common import Doc, Strict


class Input(Strict):
    doc: Doc
    voice_rights: str = ""
    use: Literal["organic post", "paid ad"] = "organic post"


class Item(Strict):
    item: str
    kind: str
    rights: str
    state: Literal["settled", "needs you", "blocked"]
    next_step: str


class Output(Strict):
    ready: bool
    items: list[Item]


def run(inp: Input, ctx) -> dict:
    doc, items = inp.doc, []
    for aid in dict.fromkeys(s["scene"]["asset"] for s in doc["shots"] if s["scene"].get("asset")):
        a = ctx.media(aid)
        state, step = "settled", ""
        if a["rights"] not in {"own", "licensed", "synthetic"}:
            state, step = "blocked", "Say what rights you have, or replace it."
        elif a["rights"] == "licensed" and not a["rights_note"].strip():
            state, step = "needs you", "Record which licence, and that it covers " + inp.use + "s."
        elif a["concept"]:
            state, step = "needs you", "This is a concept. Keep its label on screen and do not call it the live product."
        items.append({"item": a["name"], "kind": "Footage", "rights": a["rights"], "state": state, "next_step": step})
    if doc["voice"]["on"]:
        v = inp.voice_rights
        unsure = not v or any(w in v.lower() for w in ("confirm", "check"))
        items.append({"item": "Narration voice", "kind": "Voice", "rights": v or "not recorded", "state": "needs you" if unsure else "settled",
                      "next_step": f"Confirm the voice's terms allow a {inp.use}." if unsure else ""})
    if doc["music"]["mood"]:
        items.append({"item": "Music", "kind": "Music", "rights": "Made by this studio", "state": "settled", "next_step": ""})
    items.append({"item": {"archivo": "Archivo", "atkinson": "Atkinson Hyperlegible Next"}[doc["brand"]["font"]], "kind": "Font", "rights": "SIL Open Font License 1.1", "state": "settled", "next_step": ""})
    return {"ready": all(i["state"] == "settled" for i in items), "items": items}
