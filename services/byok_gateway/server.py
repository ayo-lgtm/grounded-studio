"""Optional isolated FastAPI BYOK Gateway service (separate from confidential briefing API)."""
from __future__ import annotations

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


class GenerateIn(BaseModel):
    connection_id: str
    prompt: str = Field(min_length=1, max_length=4000)
    task: str = "text-to-image"
    estimated_cost_usd: float = Field(default=0.05, ge=0.0)
    base_url_override: str | None = None


def create_app(vault: ByokVault | None = None) -> FastAPI:
    store = vault or ByokVault(":memory:")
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
            res = adapter.generate(secret, body.prompt, task=body.task, base_url_override=body.base_url_override)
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
