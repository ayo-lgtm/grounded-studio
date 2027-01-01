"""The /v1 web interface to the Provider Center. See README.md for the order of calls."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import FastAPI, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, SecretStr

from .center import ProviderCenter
from .contract import Fault, FaultCode

HTTP = {
    FaultCode.NOT_FOUND: 404, FaultCode.CONFLICT: 409, FaultCode.BUDGET: 402, FaultCode.INSUFFICIENT_CREDIT: 402,
    FaultCode.PRIVATE_MATERIAL: 403, FaultCode.PERMISSION_DENIED: 403, FaultCode.RATE_LIMITED: 429,
    FaultCode.TIMEOUT: 504, FaultCode.VENDOR_OUTAGE: 502, FaultCode.BAD_RESPONSE: 502, FaultCode.ASSET_EXPIRED: 410,
}


class ConnectIn(BaseModel):
    provider: str = Field(max_length=40)
    name: str = Field(default="", max_length=80)
    api_key: SecretStr = SecretStr("")
    config: dict[str, str] = Field(default_factory=dict)


class KeyIn(BaseModel):
    api_key: SecretStr


class EnabledIn(BaseModel):
    enabled: bool


class BudgetIn(BaseModel):
    monthly_usd: float = Field(ge=0, le=10_000, allow_inf_nan=False)
    daily_usd: float = Field(ge=0, le=10_000, allow_inf_nan=False)


class LimitsIn(BaseModel):
    per_job: float = Field(ge=0, le=10_000, allow_inf_nan=False)
    per_project: float = Field(ge=0, le=10_000, allow_inf_nan=False)
    daily: float = Field(ge=0, le=10_000, allow_inf_nan=False)
    monthly: float = Field(ge=0, le=10_000, allow_inf_nan=False)
    concurrent: int = Field(default=1, ge=1, le=3)
    attempts: int = Field(default=2, ge=1, le=3)


class DefaultIn(BaseModel):
    workspace: str = "creative"
    connection_id: str | None = None
    model: str = Field(default="", max_length=200)


class ImageIn(BaseModel):
    asset_id: str = Field(max_length=80)
    name: str = Field(default="image", max_length=120)
    workspace: str
    rights: str
    approved: bool
    role: Literal["first", "last"] = "first"
    data_b64: str = Field(max_length=23_000_000)


class ShotIn(BaseModel):
    model: str = Field(max_length=200)
    prompt: str = Field(min_length=1, max_length=5000)
    duration: int = Field(ge=1, le=60)
    ratio: str = Field(max_length=10)
    resolution: str = Field(default="", max_length=10)
    audio: bool = False
    seed: int | None = Field(default=None, ge=0, le=4294967295)
    images: list[ImageIn] = Field(default_factory=list, max_length=2)


class EstimateIn(BaseModel):
    connection_id: str
    workspace: str
    shot: ShotIn


class JobIn(EstimateIn):
    estimate_id: str
    approved_max_usd: float = Field(ge=0, le=10_000, allow_inf_nan=False)
    idempotency_key: str = Field(min_length=8, max_length=100)
    project: str = Field(default="", max_length=80)
    retry_of: str | None = None


class CostIn(BaseModel):
    usd: float = Field(ge=0, le=10_000, allow_inf_nan=False)


class StopIn(BaseModel):
    stopped: bool


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(max_length=60_000)


class TextIn(BaseModel):
    connection_id: str
    workspace: str
    nonconfidential: bool
    model: str = Field(min_length=1, max_length=200)
    messages: list[Message] = Field(min_length=1, max_length=40)
    max_tokens: int = Field(default=1500, ge=1, le=16_000)
    approved_max_usd: float = Field(ge=0, le=1000, allow_inf_nan=False)
    project: str = Field(default="", max_length=80)


def add_v1(app: FastAPI, center: ProviderCenter) -> None:
    who = Header("founder", alias="X-Tenant-Id", min_length=1, max_length=80)

    @app.exception_handler(Fault)
    async def fault(_: Request, exc: Fault) -> JSONResponse:
        return JSONResponse({"problem": exc.to_dict()}, HTTP.get(exc.code, 400))

    @app.get("/v1/catalog")
    def catalog() -> dict[str, Any]:
        return center.catalog()

    @app.get("/v1/connections")
    def connections(t: str = who) -> dict[str, Any]:
        return {"connections": center.connections(t), "paid_work_available": center.guard is not None,
                "stopped": center.vault.setting(t, "paused") == "1"}

    @app.post("/v1/connections", status_code=201)
    def connect(body: ConnectIn, t: str = who) -> dict[str, Any]:
        return center.connect(t, body.provider, body.name, body.api_key.get_secret_value(), body.config)

    @app.post("/v1/connections/{cid}/check")
    def check(cid: str, t: str = who) -> dict[str, Any]:
        return center.check(t, cid)

    @app.post("/v1/connections/{cid}/contract-test")
    def contract_test(cid: str, t: str = who) -> dict[str, Any]:
        return center.contract_test(t, cid)

    @app.put("/v1/connections/{cid}/key")
    def rotate(cid: str, body: KeyIn, t: str = who) -> dict[str, Any]:
        return center.rotate(t, cid, body.api_key.get_secret_value())

    @app.put("/v1/connections/{cid}/enabled")
    def enabled(cid: str, body: EnabledIn, t: str = who) -> dict[str, Any]:
        return center.set_enabled(t, cid, body.enabled)

    @app.put("/v1/connections/{cid}/budget")
    def budget(cid: str, body: BudgetIn, t: str = who) -> dict[str, Any]:
        return center.approve_budget(t, cid, body.monthly_usd, body.daily_usd)

    @app.delete("/v1/connections/{cid}")
    def disconnect(cid: str, abandon_jobs: bool = False, t: str = who) -> dict[str, Any]:
        center.disconnect(t, cid, abandon_jobs=abandon_jobs)
        return {"disconnected": True}

    @app.get("/v1/defaults")
    def defaults(workspace: str = "creative", t: str = who) -> dict[str, Any]:
        return {"defaults": center.defaults(t, workspace)}

    @app.put("/v1/defaults/{slot}")
    def set_default(slot: str, body: DefaultIn, t: str = who) -> dict[str, Any]:
        return {"defaults": center.set_default(t, body.workspace, slot, body.connection_id, body.model)}

    @app.get("/v1/limits")
    def limits() -> dict[str, Any]:
        return center.limits()

    @app.put("/v1/limits")
    def set_limits(body: LimitsIn, t: str = who) -> dict[str, Any]:
        return center.set_limits(t, body.model_dump())

    @app.post("/v1/stop")
    def stop(body: StopIn, t: str = who) -> dict[str, Any]:
        return center.stop_all(t, body.stopped)

    @app.post("/v1/estimates")
    def estimate(body: EstimateIn, t: str = who) -> dict[str, Any]:
        return center.estimate(t, body.connection_id, body.workspace, body.shot.model_dump())

    @app.post("/v1/jobs", status_code=202)
    def submit(body: JobIn, t: str = who) -> dict[str, Any]:
        return center.submit(t, body.connection_id, body.workspace, body.shot.model_dump(),
                             estimate_id=body.estimate_id, approved_max_usd=body.approved_max_usd,
                             idempotency_key=body.idempotency_key, project=body.project, retry_of=body.retry_of)

    @app.get("/v1/jobs")
    def jobs(limit: int = 50, t: str = who) -> dict[str, Any]:
        return {"jobs": center.jobs(t, limit)}

    @app.get("/v1/jobs/{jid}")
    def job(jid: str, t: str = who) -> dict[str, Any]:
        return center.refresh(t, jid)

    @app.post("/v1/jobs/{jid}/cancel")
    def cancel(jid: str, t: str = who) -> dict[str, Any]:
        return center.cancel(t, jid)

    @app.post("/v1/jobs/{jid}/look-up")
    def look_up(jid: str, t: str = who) -> dict[str, Any]:
        return center.look_up(t, jid)

    @app.put("/v1/jobs/{jid}/cost")
    def cost(jid: str, body: CostIn, t: str = who) -> dict[str, Any]:
        return center.correct_cost(t, jid, body.usd)

    @app.delete("/v1/jobs/{jid}/provider-copy")
    def delete_copy(jid: str, t: str = who) -> dict[str, Any]:
        return center.delete_provider_copy(t, jid)

    @app.get("/v1/jobs/{jid}/video")
    def video(jid: str, t: str = who) -> FileResponse:
        path = center.asset(t, jid)
        return FileResponse(path, media_type="video/mp4", filename=path.name,
                            headers={"X-Content-Type-Options": "nosniff"})

    @app.post("/v1/text")
    def text(body: TextIn, t: str = who) -> dict[str, Any]:
        return center.write(t, body.connection_id, body.workspace, model=body.model,
                            messages=[m.model_dump() for m in body.messages], max_tokens=body.max_tokens,
                            approved_max_usd=body.approved_max_usd, nonconfidential=body.nonconfidential,
                            project=body.project)

    @app.post("/v1/callbacks/{provider}")
    async def callback(provider: str, request: Request) -> JSONResponse:
        body = b""
        async for part in request.stream():
            body += part
            if len(body) > 1_000_000:
                return JSONResponse({"detail": "Too large."}, 413)
        await run_in_threadpool(center.callback, provider, dict(request.headers), body)
        return JSONResponse({"received": True})
