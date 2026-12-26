"""Optional isolated FastAPI BYOK Gateway service (separate from confidential briefing API)."""
from __future__ import annotations

import os
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .providers import SUPPORTED_PROVIDERS, get_adapter
from .vault import ByokError, ByokVault, SpendLimitError, TenantAccessError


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


def create_app(vault: ByokVault | None = None, *, auto_bootstrap_env: bool = True) -> FastAPI:
    store = vault or ByokVault(":memory:")
    if auto_bootstrap_env:
        env_muse_key = os.environ.get("MODEL_API_KEY", "").strip()
        if len(env_muse_key) >= 8:
            existing = store.list_connections("founder")
            if not any(c["name"] == "Meta Muse 2 (Env)" and c["provider"] == "meta-muse" for c in existing):
                limit = float(os.environ.get("MUSE_MONTHLY_LIMIT_USD", "10.0"))
                store.add_connection(
                    tenant_id="founder",
                    name="Meta Muse 2 (Env)",
                    provider="meta-muse",
                    api_key=env_muse_key,
                    models=["muse-video-2.0", "muse-image-2.0"],
                    monthly_limit_usd=max(0.0, limit),
                    preferred=True,
                )
    app = FastAPI(title="Grounded Studio Isolated BYOK Gateway", version="1.0.0")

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
            override = body.base_url_override if body else None
            return adapter.test_connectivity(secret, base_url_override=override)
        except TenantAccessError as exc:
            raise HTTPException(403, str(exc)) from exc
        except SpendLimitError as exc:
            raise HTTPException(402, str(exc)) from exc
        except ByokError as exc:
            raise HTTPException(404, str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, str(exc)) from exc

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
            provider, secret = store.get_secret_for_execution(tenant, body.connection_id, body.estimated_cost_usd)
            adapter = get_adapter(provider)
            res = adapter.generate(
                secret,
                body.prompt,
                task=body.task,
                base_url_override=body.base_url_override,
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
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(502, str(exc)) from exc

    @app.get("/audit")
    def audit(x_tenant_id: str = Header(..., alias="X-Tenant-Id")) -> dict[str, Any]:
        return {"events": store.get_audit_log(_tenant(x_tenant_id))}

    return app


app = create_app()
