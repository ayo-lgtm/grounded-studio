"""Optional isolated FastAPI BYOK Gateway service (separate from confidential briefing API)."""
from __future__ import annotations

import asyncio
import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .providers import SUPPORTED_PROVIDERS, get_adapter
from .routes import add_v1
from .center import ProviderCenter
from .vault import ByokError, ByokVault, SpendLimitError, TenantAccessError, open_vault

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
UNEXPECTED = "The provider call failed."


class AddConnectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    provider: str
    api_key: str = Field(min_length=8, max_length=512)
    models: list[str] = Field(default_factory=list)
    monthly_limit_usd: float = Field(default=25.0, ge=0.0)
    preferred: bool = False
    restrict_to_own: bool = False


class TestIn(BaseModel):
    base_url_override: str | None = None


class GenerateIn(BaseModel):
    connection_id: str
    prompt: str = Field(min_length=1, max_length=4000)
    task: str = "text-to-image"
    estimated_cost_usd: float = Field(default=0.05, ge=0.0)
    base_url_override: str | None = None
    duration_sec: float = Field(default=6.0, ge=4.0, le=30.0)
    ratio: str = "16:9"
    model: str | None = None
    reference_images: list[dict[str, Any]] | None = None
    reference_videos: list[dict[str, Any]] | None = None
    reference_audios: list[dict[str, Any]] | None = None
    previous_video: str | None = None
    output_dir: str | None = None
    poll_interval_sec: float = Field(default=5.0, ge=0.01, le=30.0)


def _override(provider: str, url: str | None) -> str | None:
    """Only the loopback test may name an address. Otherwise a request could send a key anywhere."""
    if url and provider != "loopback-test":
        raise ByokError("The address of a provider cannot be changed.")
    return url


def guard_request(request: Request) -> JSONResponse | None:
    """Answer only this computer, or a caller holding the gateway token. Other websites are refused.

    Signed provider callbacks are the one exception. Their signature is checked before anything else.
    """
    if request.method == "POST" and request.url.path.startswith("/v1/callbacks/"):
        return None
    token = os.environ.get("BYOK_GATEWAY_TOKEN", "").strip()
    given = request.headers.get("x-gateway-token", "")
    if token and not hmac.compare_digest(given.encode(), token.encode()):
        return JSONResponse({"detail": "The gateway token is missing or wrong."}, 401)
    host = request.headers.get("host", "")
    if not token and urlsplit(f"//{host}").hostname not in LOCAL_HOSTS:
        return JSONResponse({"detail": "The gateway only answers on this computer."}, 403)
    origin = request.headers.get("origin")
    if (origin and urlsplit(origin).netloc != host) or \
            request.headers.get("sec-fetch-site", "same-origin") not in {"same-origin", "none"}:
        return JSONResponse({"detail": "Requests from other sites are refused."}, 403)
    return None


def create_local_app() -> FastAPI:
    """The real thing: saved connections, the app's spending record, and work picked up after a restart."""
    home = Path(os.environ.get("BYOK_DATA_DIR") or Path.home() / ".grounded-studio" / "gateway")
    vault = open_vault(home)
    try:
        from .spending import AppGuard
        guard = AppGuard(os.environ.get("BYOK_SPEND_DB") or home / "spend.db")
    except ModuleNotFoundError:
        guard = None  # the center then refuses real paid work
    center = ProviderCenter(vault, home / "results", guard=guard,
                            callback_base=os.environ.get("BYOK_PUBLIC_CALLBACK_URL", ""))
    return create_app(vault, center=center)


def create_app(vault: ByokVault | None = None, *, auto_bootstrap_env: bool = True,
               center: ProviderCenter | None = None) -> FastAPI:
    store = vault or ByokVault(":memory:")
    center = center or ProviderCenter(store, Path.home() / ".grounded-studio" / "gateway" / "results")
    if auto_bootstrap_env:
        env_muse_key = os.environ.get("MODEL_API_KEY", "").strip()
        if len(env_muse_key) >= 8:
            existing = store.list_connections("founder")
            if not any(c["name"] == "Meta Muse 2 (Env)" and c["provider"] == "meta-muse" for c in existing):
                # Setting the limit is the owner's approval to spend. Without it the key is saved but unused.
                limit = float(os.environ.get("MUSE_MONTHLY_LIMIT_USD", "0") or 0)
                added = store.add_connection(
                    tenant_id="founder",
                    name="Meta Muse 2 (Env)",
                    provider="meta-muse",
                    api_key=env_muse_key,
                    models=["muse-video-2.0", "muse-image-2.0"],
                    monthly_limit_usd=max(0.0, limit),
                    preferred=True,
                )
                if limit > 0:
                    store.approve_budget("founder", added["connection_id"], limit, limit)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        from starlette.concurrency import run_in_threadpool
        await run_in_threadpool(center.resume)

        async def keep_looking() -> None:
            """Finish jobs nobody is watching, and release money held for jobs that were never sent."""
            while True:
                await asyncio.sleep(180)
                try:
                    await run_in_threadpool(center.resume)
                except Exception:  # noqa: BLE001 - try again next time
                    pass
        task = asyncio.create_task(keep_looking())
        yield
        task.cancel()

    app = FastAPI(title="Grounded Studio Isolated BYOK Gateway", version="1.1.0", lifespan=lifespan)

    @app.middleware("http")
    async def only_this_computer(request: Request, call_next: Any) -> Any:
        answer = guard_request(request) or await call_next(request)
        answer.headers["Cache-Control"] = "no-store"
        return answer

    @app.exception_handler(RequestValidationError)
    async def bad_input(_: Request, exc: RequestValidationError) -> JSONResponse:
        # The default answer repeats what was sent, which can be a key.
        return JSONResponse({"detail": [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]}, 422)

    add_v1(app, center)

    def _tenant(x_tenant_id: str = Header(..., alias="X-Tenant-Id")) -> str:
        t = x_tenant_id.strip()
        if not t:
            raise HTTPException(401, "missing tenant identity")
        return t

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "service": "byok-gateway", "isolated_from_briefings": True}

    @app.get("/providers")
    def providers() -> dict[str, Any]:
        return {"providers": SUPPORTED_PROVIDERS}

    @app.get("/connections")
    def list_conns(x_tenant_id: str = Header(..., alias="X-Tenant-Id")) -> dict[str, Any]:
        return {"connections": store.list_connections(_tenant(x_tenant_id))}

    @app.post("/connections")
    def add_conn(body: AddConnectionIn, x_tenant_id: str = Header(..., alias="X-Tenant-Id")) -> dict[str, Any]:
        if body.provider.lower() not in SUPPORTED_PROVIDERS:
            raise HTTPException(400, f"unsupported provider: {body.provider}")
        try:
            return store.add_connection(
                tenant_id=_tenant(x_tenant_id),
                name=body.name,
                provider=body.provider,
                api_key=body.api_key,
                models=body.models,
                monthly_limit_usd=body.monthly_limit_usd,
                preferred=body.preferred,
                restrict_to_own=body.restrict_to_own,
            )
        except ByokError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/connections/{conn_id}/test")
    def test_conn(
        conn_id: str,
        body: TestIn | None = None,
        x_tenant_id: str = Header(..., alias="X-Tenant-Id"),
    ) -> dict[str, Any]:
        tenant = _tenant(x_tenant_id)
        try:
            provider, secret = store.get_secret_for_execution(tenant, conn_id, 0.0)
            adapter = get_adapter(provider)
            override = _override(provider, body.base_url_override if body else None)
            return adapter.test_connectivity(secret, base_url_override=override)
        except TenantAccessError as exc:
            raise HTTPException(403, str(exc)) from exc
        except SpendLimitError as exc:
            raise HTTPException(402, str(exc)) from exc
        except ByokError as exc:
            raise HTTPException(404, str(exc)) from exc
        except Exception:  # noqa: BLE001
            raise HTTPException(502, UNEXPECTED) from None

    @app.post("/connections/{conn_id}/disable")
    def disable_conn(conn_id: str, x_tenant_id: str = Header(..., alias="X-Tenant-Id")) -> dict[str, Any]:
        try:
            return store.set_enabled(_tenant(x_tenant_id), conn_id, False)
        except TenantAccessError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ByokError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.delete("/connections/{conn_id}")
    def delete_conn(conn_id: str, x_tenant_id: str = Header(..., alias="X-Tenant-Id")) -> dict[str, Any]:
        try:
            store.revoke_and_delete(_tenant(x_tenant_id), conn_id)
            return {"deleted": True, "connection_id": conn_id}
        except TenantAccessError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ByokError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/generate")
    def generate(body: GenerateIn, x_tenant_id: str = Header(..., alias="X-Tenant-Id")) -> dict[str, Any]:
        tenant = _tenant(x_tenant_id)
        try:
            known = next((c for c in store.list_connections(tenant) if c["connection_id"] == body.connection_id), None)
            if known and known["provider"] != "loopback-test" and not known["paid_enabled"]:
                raise SpendLimitError("Paid work is off for this provider. Approve a budget first.")
            provider, secret = store.get_secret_for_execution(tenant, body.connection_id, body.estimated_cost_usd)
            adapter = get_adapter(provider)
            res = adapter.generate(
                secret,
                body.prompt,
                task=body.task,
                base_url_override=_override(provider, body.base_url_override),
                duration_sec=body.duration_sec,
                ratio=body.ratio,
                model=body.model,
                reference_images=body.reference_images,
                reference_videos=body.reference_videos,
                reference_audios=body.reference_audios,
                previous_video=body.previous_video,
                output_dir=body.output_dir,
                poll_interval_sec=body.poll_interval_sec,
            )
            updated = store.record_usage(tenant, body.connection_id, res.cost_usd, f"task={body.task}")
            return {
                "status": res.status,
                "provider": res.provider,
                "billing_attribution": res.billing_attribution,
                "cost_usd": res.cost_usd,
                "used_usd": updated["used_usd"],
                "result": res.payload,
            }
        except TenantAccessError as exc:
            raise HTTPException(403, str(exc)) from exc
        except SpendLimitError as exc:
            raise HTTPException(402, str(exc)) from exc
        except ByokError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception:  # noqa: BLE001
            raise HTTPException(502, UNEXPECTED) from None

    @app.get("/audit")
    def audit(x_tenant_id: str = Header(..., alias="X-Tenant-Id")) -> dict[str, Any]:
        return {"events": store.get_audit_log(_tenant(x_tenant_id))}

    return app


app = create_app()
