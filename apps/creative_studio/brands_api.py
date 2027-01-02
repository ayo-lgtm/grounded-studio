"""Brand kits a person saves. The three built-in brands stay as shipped; saving one of them makes the person's own copy."""
from __future__ import annotations

import json
import time
import uuid
from typing import Annotated, Any, Callable

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from grounded.production import brands, document
from grounded.production import gfx as g
from grounded.production.store import Conflict, Store

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, StringConstraints(max_length=40)] = ""
    say: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    show: Annotated[str, StringConstraints(pattern=r"^(screen|squat|walk|stir|carry|kinetic)$")] = "kinetic"
    source: Text = ""


class KitIn(BaseModel):
    kit: dict[str, Any]
    base: int = Field(default=0, ge=0)


def checked(raw: dict[str, Any], kit_id: str) -> dict[str, Any]:
    facts = []
    for n, f in enumerate(raw.get("facts") or [], 1):
        fact = Fact.model_validate(f)
        if not fact.source:
            raise ValueError(f"Say where fact {n} is shown to be true. Without that, the studio cannot use it.")
        facts.append({**fact.model_dump(), "id": fact.id or f"fact{n}", "label": fact.label or fact.say[:60]})
    kit = document.Brand.model_validate({**raw, "id": kit_id, "facts": facts, "banned": [b.strip() for b in raw.get("banned") or [] if b.strip()]}).model_dump()
    pal = kit["palette"]
    for a, b, what in (("ink", "paper", "Dark and light"), ("muted", "paper", "Quiet text and light")):
        if g.contrast(pal[a], pal[b]) < 4.5:
            raise ValueError(f"{what} are too close to read. Make one darker or the other lighter.")
    if g.contrast(pal["accent"], "#ffffff") < 3:
        raise ValueError("White button text would be hard to read on the accent colour. Choose a darker accent.")
    if not brands.logo_shows(kit["logo"], pal["paper"]):
        raise ValueError("The logo would disappear on the light colour. Use a darker version of it.")
    for field in ("tagline", "descriptor", "promise", "offer", "pain", *(f["say"] for f in facts)):
        words = kit.get(field, field)
        for p in brands.claim_problems(words, kit):
            if "do-not-say" in p:
                raise ValueError(f"{p}, but this kit uses it: {words}")
    return kit


def every(store: Store) -> list[dict[str, Any]]:
    """Built-in brands first, then saved ones. This is the only list the create forms use."""
    saved = store.all("SELECT id,kit,revision FROM brand_kits WHERE archived=0 ORDER BY created")
    return [brands.get(b) | {"builtin": True} for b in brands.KITS] + [json.loads(r["kit"]) | {"builtin": False, "revision": r["revision"]} for r in saved]


def resolve(store: Store, brand_id: str, name: str, accent: str) -> dict[str, Any]:
    if brand_id == "custom":
        return brands.custom(name, accent)
    if brand_id in brands.KITS:
        return brands.get(brand_id)
    row = store.one("SELECT kit FROM brand_kits WHERE id=? AND archived=0", brand_id)
    if row is None:
        raise KeyError("That brand is not saved in this studio.")
    return json.loads(row["kit"])


def brands_router(store: Store, guard: Callable[..., Any]) -> APIRouter:
    api = APIRouter()

    def row(bid: str) -> dict[str, Any]:
        r = store.one("SELECT * FROM brand_kits WHERE id=?", bid)
        if r is None:
            raise KeyError("That brand is not saved in this studio.")
        return r

    @api.get("/brands")
    def listing() -> dict[str, Any]:
        gone = store.all("SELECT id,kit FROM brand_kits WHERE archived=1 ORDER BY updated DESC")
        return {"brands": every(store), "archived": [{"id": r["id"], "name": json.loads(r["kit"])["name"]} for r in gone]}

    @api.post("/brands", status_code=201)
    def create(body: KitIn) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            bid, now = "b_" + uuid.uuid4().hex[:12], time.time()
            kit = checked(body.kit, bid)
            with store.tx() as db:
                db.execute("INSERT INTO brand_kits VALUES(?,?,1,?,?,0)", (bid, json.dumps(kit), now, now))
            return kit
        return guard(go)

    @api.post("/brands/logo")
    async def logo(request: Request) -> dict[str, Any]:
        data = b""
        async for part in request.stream():
            data += part
            if len(data) > 10_000_000:
                break
        return guard(lambda: brands.picture_logo(data))

    @api.put("/brands/{bid}")
    def update(bid: str, body: KitIn) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            if bid in brands.KITS:
                raise ValueError("This brand came with the studio. Save your own copy to change it.")
            row(bid)
            kit = checked(body.kit, bid)
            with store.tx() as db:
                if not db.execute("UPDATE brand_kits SET kit=?,revision=revision+1,updated=? WHERE id=? AND revision=?", (json.dumps(kit), time.time(), bid, body.base)).rowcount:
                    raise Conflict("This brand changed in another window. Open it again to see the newer version.")
            return kit
        return guard(go)

    @api.post("/brands/{bid}/archive")
    def archive(bid: str, on: bool = True) -> dict[str, bool]:
        def go() -> dict[str, bool]:
            row(bid)
            with store.tx() as db:
                db.execute("UPDATE brand_kits SET archived=?,updated=? WHERE id=?", (int(on), time.time(), bid))
            return {"archived": on}
        return guard(go)

    return api
