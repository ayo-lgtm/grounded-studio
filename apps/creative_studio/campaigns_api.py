"""Campaign, post, calendar, approval, upload kit and results routes for the local studio.

Nothing here opens a network connection, posts, or spends. Approval is a person ticking each item on screen.
"""
from __future__ import annotations

from typing import Any, Callable, Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from grounded.campaigns import builder, kits
from grounded.campaigns.meta import Meta
from grounded.campaigns.results import MAX_BYTES, Results
from grounded.campaigns.service import NAMES, Campaigns
from grounded.production import brands, voice
from grounded.production.store import Store

CURRENCIES = ["USD", "GBP", "EUR", "CAD", "AUD", "NZD", "ZAR", "NGN"]


class CampaignIn(BaseModel):
    doc: dict[str, Any]
    brand_id: str = "popmiles"
    brand_name: str = Field(default="", max_length=60)
    accent: str = "#2456a6"


class DocIn(BaseModel):
    doc: dict[str, Any]
    base: int


class VariantIn(BaseModel):
    variant_id: str = Field(max_length=40)
    preset_id: str = Field(max_length=40)


class PostIn(VariantIn):
    export_id: str | None = Field(default=None, max_length=60)


class ApproveIn(BaseModel):
    fingerprint: str = Field(min_length=64, max_length=64)
    approver: str = Field(max_length=120)
    confirmed: list[str] = Field(max_length=20)


class ReasonIn(BaseModel):
    reason: str = Field(default="Withdrawn", max_length=300)


class PostedIn(BaseModel):
    url: str = Field(default="", max_length=2000)
    by: str = Field(min_length=1, max_length=120)


class KitIn(BaseModel):
    posts: list[str] = Field(min_length=1, max_length=60)


class LimitIn(BaseModel):
    value: float
    source: str = Field(max_length=2000)
    checked: str = Field(max_length=10)


def campaigns_router(store: Store, guard: Callable[..., Any]) -> APIRouter:
    api = APIRouter()
    svc = Campaigns(store)
    res, link = Results(svc), Meta(svc)

    def finished(where: str = "", *args: Any) -> list[dict[str, Any]]:
        return store.all("SELECT e.id,e.project_id,p.name,e.aspect,e.created,c.campaign_id,c.variant_id FROM exports e JOIN projects p ON p.id=e.project_id "
                         f"LEFT JOIN cmp_projects c ON c.project_id=e.project_id WHERE e.quality='final' {where} ORDER BY e.created DESC LIMIT 200", *args)

    @api.get("/campaigns")
    def listing() -> dict[str, Any]:
        return {"campaigns": svc.campaigns(), "waiting": [{k: p[k] for k in ("id", "campaign_id", "shown_time")} | {"preset": p["doc"]["preset"]} for p in svc.queue()],
                "archived": store.all("SELECT id,name FROM cmp_campaigns WHERE archived=1 ORDER BY updated DESC")}

    @api.get("/campaigns/choices")
    def choices() -> dict[str, Any]:
        return {"presets": svc.presets(), "formats": {k: v["label"] for k, v in builder.FORMATS.items()}, "currencies": CURRENCIES, "names": NAMES}

    @api.post("/campaigns", status_code=201)
    def create(body: CampaignIn) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            kit = brands.custom(body.brand_name.strip() or "My brand", body.accent) if body.brand_id == "custom" else brands.get(body.brand_id)
            return svc.create({**body.doc, "brand": kit})
        return guard(go)

    @api.get("/campaigns/{cid}")
    def campaign(cid: str) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            c = svc.campaign(cid)
            posts = [svc.post(r["id"]) for r in store.all("SELECT id FROM cmp_posts WHERE campaign_id=? ORDER BY created", cid)]
            names = {p["id"]: p["name"] for p in store.all("SELECT id,name FROM projects WHERE archived=0")}
            return {**c, "plan": svc.plan(cid), "projects": [{**p, "name": names[p["project_id"]]} for p in c["projects"] if p["project_id"] in names],
                    "posts": [{k: p[k] for k in ("id", "state", "shown_time", "missed", "doc")} for p in posts], "exports": finished("AND c.campaign_id=?", cid)}
        return guard(go)

    @api.put("/campaigns/{cid}")
    def update(cid: str, body: DocIn) -> dict[str, Any]:
        return guard(lambda: svc.update(cid, {**body.doc, "brand": svc.campaign(cid)["doc"]["brand"]}, body.base))

    @api.post("/campaigns/{cid}/archive")
    def archive(cid: str, on: bool = True) -> dict[str, Any]:
        guard(svc.archive, cid, on)
        return {"archived": on}

    @api.post("/campaigns/{cid}/projects", status_code=201)
    def make_project(cid: str, body: VariantIn) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            made = svc.make_project(cid, body.variant_id, body.preset_id)
            if not voice.available():
                made["doc"]["voice"]["on"] = False
                store.save(made["id"], made["doc"], made["revision"], "No local voice was found")
            return {"id": made["id"]}
        return guard(go)

    # posts
    @api.post("/campaigns/{cid}/posts", status_code=201)
    def draft(cid: str, body: PostIn) -> dict[str, Any]:
        return guard(lambda: svc.draft(cid, body.preset_id, body.variant_id, **({"export_id": body.export_id} if body.export_id else {})))

    def sheet(pid: str) -> dict[str, Any]:
        p = svc.post(pid)
        c = svc.campaign(p["campaign_id"])
        return {**p, "check": svc.check(pid), "preset": svc.preset(p["doc"]["preset"]), "campaign": {"id": c["id"], "name": c["name"], "timezone": c["doc"]["timezone"], "currency": c["doc"]["budget"]["currency"]},
                "exports": finished(), "simulated": link.status(pid)}

    @api.get("/posts/{pid}")
    def post(pid: str) -> dict[str, Any]:
        return guard(sheet, pid)

    @api.put("/posts/{pid}")
    def edit(pid: str, body: DocIn) -> dict[str, Any]:
        def go() -> dict[str, Any]:
            svc.edit(pid, body.doc, body.base)
            return sheet(pid)
        return guard(go)

    @api.delete("/posts/{pid}")
    def remove(pid: str) -> dict[str, Any]:
        guard(svc.remove, pid)
        return {"deleted": True}

    @api.post("/posts/{pid}/ask")
    def ask(pid: str) -> dict[str, Any]:
        return guard(svc.ask, pid)

    @api.get("/posts/{pid}/review")
    def review(pid: str) -> dict[str, Any]:
        return guard(svc.review_sheet, pid)

    @api.post("/posts/{pid}/approve")
    def approve(pid: str, body: ApproveIn) -> dict[str, Any]:
        return guard(lambda: svc.approve(pid, fingerprint=body.fingerprint, approver=body.approver, confirmed=body.confirmed))

    @api.post("/posts/{pid}/withdraw")
    def withdraw(pid: str, body: ReasonIn) -> dict[str, Any]:
        return guard(svc.withdraw, pid, body.reason)

    @api.post("/posts/{pid}/posted")
    def posted(pid: str, body: PostedIn) -> dict[str, Any]:
        return guard(svc.mark_posted, pid, body.url.strip(), body.by.strip())

    @api.get("/calendar")
    def calendar(start: str, end: str, timezone: str, campaign: str | None = None) -> dict[str, Any]:
        return guard(svc.calendar, start, end, timezone, campaign)

    # kits
    @api.post("/kits", status_code=201)
    def kit(body: KitIn) -> dict[str, str]:
        return {"name": guard(kits.build, svc, body.posts).name}

    @api.get("/kits/{name}")
    def kit_file(name: str) -> FileResponse:
        path = next((p for p in (store.root / "kits").glob("*.zip") if p.name == name), None)
        if path is None:
            raise HTTPException(404, "That upload kit is gone. Make it again.")
        return FileResponse(path, media_type="application/zip", filename=name)

    @api.put("/presets/{preset_id}/{field}")
    def recheck(preset_id: str, field: str, body: LimitIn) -> dict[str, Any]:
        return guard(svc.recheck, preset_id, field, int(body.value) if body.value.is_integer() else body.value, body.source, body.checked)

    # results
    @api.get("/campaigns/{cid}/results")
    def results(cid: str) -> dict[str, Any]:
        return guard(lambda: {"summary": res.summary(cid), "next": res.recommend(cid)})

    @api.post("/campaigns/{cid}/results")
    async def import_results(cid: str, request: Request, platform: str, name: str = "results.csv", currency: Literal["", "USD", "GBP", "EUR", "CAD", "AUD", "NZD", "ZAR", "NGN"] = "", evidence: str = "") -> dict[str, Any]:
        data = bytearray()
        async for part in request.stream():
            data += part
            if len(data) > MAX_BYTES:
                raise HTTPException(413, "The file is larger than 10 MB.")
        return guard(lambda: res.import_csv(cid, bytes(data), name=name[:200], platform=platform, currency=currency, revenue_evidence=evidence))

    @api.get("/meta")
    def meta() -> dict[str, Any]:
        return link.readiness()

    return api
