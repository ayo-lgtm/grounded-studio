"""Model registry loader, query engine, and commercial licensing guardrail."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

def _default_registry_path() -> Path:
    candidates = [
        Path(__file__).resolve().parents[4] / "ai" / "models" / "registry.json",
        Path(__file__).resolve().parents[2] / "ai" / "models" / "registry.json",
        Path("/app/ai/models/registry.json"),
    ]
    for path in candidates:
        if path.is_file():
            return path
    return candidates[0]


DEFAULT_REGISTRY_PATH = _default_registry_path()

REQUIRED_FIELDS = (
    "id",
    "name",
    "family",
    "version",
    "source",
    "license",
    "commercial_use",
    "capabilities",
    "hardware",
    "deployment_status",
    "provider_type",
)


class RegistryError(ValueError):
    pass


class ModelRegistry:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else DEFAULT_REGISTRY_PATH
        self._raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.models: list[dict[str, Any]] = list(self._raw.get("models", []))
        self._by_id: dict[str, dict[str, Any]] = {m["id"]: m for m in self.models}
        self.validate()

    def validate(self) -> list[str]:
        issues: list[str] = []
        seen: set[str] = set()
        for m in self.models:
            for field in REQUIRED_FIELDS:
                if field not in m:
                    issues.append(f"model {m.get('id', '?')} missing field {field}")
            mid = m.get("id", "")
            if mid in seen:
                issues.append(f"duplicate model id: {mid}")
            seen.add(mid)
            if m.get("commercial_use") not in (True, False, "conditional"):
                issues.append(f"model {mid} invalid commercial_use value: {m.get('commercial_use')!r}")
        for m in self.models:
            for fb in m.get("fallbacks", []):
                if fb not in seen:
                    issues.append(f"model {m['id']} references unknown fallback {fb}")
        if issues:
            raise RegistryError("; ".join(issues))
        return issues

    def get(self, model_id: str) -> dict[str, Any] | None:
        return self._by_id.get(model_id)

    def query(
        self,
        *,
        capability: str | None = None,
        commercial_only: bool = False,
        allow_conditional: bool = True,
        max_vram_gb: int | None = None,
        provider_types: set[str] | None = None,
        verified_live_only: bool = False,
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in self.models:
            if capability and capability not in m.get("capabilities", []):
                continue
            comm = m.get("commercial_use")
            if commercial_only:
                if comm is False:
                    continue
                if comm == "conditional" and not allow_conditional:
                    continue
            vram = m.get("hardware", {}).get("min_vram_gb", 0)
            if max_vram_gb is not None and vram > max_vram_gb:
                continue
            if provider_types is not None and m.get("provider_type") not in provider_types:
                continue
            if verified_live_only and m.get("deployment_status") != "verified-live-local":
                continue
            out.append(m)
        return out

    def check_commercial_allowed(self, model_id: str) -> tuple[bool, str]:
        m = self.get(model_id)
        if not m:
            return False, f"unknown model {model_id}"
        comm = m.get("commercial_use")
        if comm is True:
            return True, f"commercial use permitted ({m['license']})"
        if comm == "conditional":
            return True, f"conditional commercial use — review required ({m['license']})"
        return False, f"commercial use BLOCKED ({m['license']})"

    def summary(self) -> dict[str, Any]:
        return {
            "total": len(self.models),
            "commercial_ok": sum(1 for m in self.models if m["commercial_use"] is True),
            "conditional": sum(1 for m in self.models if m["commercial_use"] == "conditional"),
            "blocked_commercial": sum(1 for m in self.models if m["commercial_use"] is False),
            "verified_live_local": sum(1 for m in self.models if m["deployment_status"] == "verified-live-local"),
            "pending_gpu_quota": sum(1 for m in self.models if "pending-gpu-quota" in m["deployment_status"]),
        }
