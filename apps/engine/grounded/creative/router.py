"""Intelligent Model & Cost Router with natural-language budget solving."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .model_registry import ModelRegistry
from .models import CostBreakdown, GenerationMode, GenerationRequest


@dataclass
class RoutingDecision:
    selected_model_id: str
    selected_model_name: str
    provider_type: str
    deployment_status: str
    mode: str
    estimated_cost: CostBreakdown
    quality_score_est: int
    license_note: str
    fallbacks: list[str] = field(default_factory=list)
    disclosures: list[str] = field(default_factory=list)
    budget_approved: bool = True
    adjusted_resolution: str | None = None
    adjusted_duration_sec: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected_model_id": self.selected_model_id,
            "selected_model_name": self.selected_model_name,
            "provider_type": self.provider_type,
            "deployment_status": self.deployment_status,
            "mode": self.mode,
            "estimated_cost": self.estimated_cost.to_dict(),
            "quality_score_est": self.quality_score_est,
            "license_note": self.license_note,
            "fallbacks": self.fallbacks,
            "disclosures": self.disclosures,
            "budget_approved": self.budget_approved,
            "adjusted_resolution": self.adjusted_resolution,
            "adjusted_duration_sec": self.adjusted_duration_sec,
        }


def parse_budget_from_prompt(prompt: str, default_usd: float = 2.0) -> float:
    """Extract dollar budget from natural-language request (e.g. 'best video for $2')."""
    m = re.search(r"\$\s*(\d+(?:\.\d{1,2})?)", prompt or "")
    if m:
        return max(0.0, float(m.group(1)))
    m2 = re.search(r"\b(\d+(?:\.\d{1,2})?)\s*(?:usd|dollars?)\b", prompt or "", re.I)
    if m2:
        return max(0.0, float(m2.group(1)))
    return default_usd


def estimate_cost(
    model: dict[str, Any],
    *,
    duration_sec: float,
    mode: GenerationMode,
    expected_retries: float = 0.2,
    include_gpu_startup: bool = True,
) -> CostBreakdown:
    clips = max(1.0, duration_sec / 5.0)
    tier_key = mode.value if mode.value in ("draft", "economy", "balanced", "professional", "cinematic") else "balanced"
    clip_costs = model.get("est_cost_usd_per_5s_clip") or {}
    base_inference = clip_costs.get(tier_key)
    if base_inference is None:
        base_inference = clip_costs.get("balanced") or clip_costs.get("draft") or model.get("est_cost_usd_per_image", {}).get("balanced", 0.002)
    inference = float(base_inference) * clips
    provider = model.get("provider_type", "")
    is_gpu = provider == "self-hosted-comfyui"
    is_byok = provider == "byok-isolated-gateway"
    startup = 0.015 if (is_gpu and include_gpu_startup) else 0.0
    idle = 0.010 if is_gpu else 0.0
    compute = 0.001 * clips if provider == "self-hosted-cpu" else 0.0
    rendering = 0.002 * max(1.0, duration_sec / 15.0)
    storage = 0.0005 * max(1.0, duration_sec / 10.0)
    transfer = 0.0005 * max(1.0, duration_sec / 10.0)
    external = inference if is_byok else 0.0
    core_inf = 0.0 if is_byok else inference
    retries = (core_inf + external + compute) * expected_retries
    return CostBreakdown(
        compute_usd=round(compute, 6),
        inference_usd=round(core_inf, 6),
        storage_usd=round(storage, 6),
        rendering_usd=round(rendering, 6),
        data_transfer_usd=round(transfer, 6),
        external_api_usd=round(external, 6),
        retries_usd=round(retries, 6),
        idle_overhead_usd=round(idle, 6),
        startup_overhead_usd=round(startup, 6),
    )


class ModelRouter:
    def __init__(self, registry: ModelRegistry | None = None):
        self.registry = registry or ModelRegistry()

    def route(
        self,
        req: GenerationRequest,
        *,
        available_vram_gb: int = 0,
        has_byok_key: bool = False,
        gpu_live: bool = False,
    ) -> RoutingDecision:
        disclosures: list[str] = []
        allowed_providers: set[str] | None = None
        if req.mode == GenerationMode.SELF_HOSTED_ONLY:
            allowed_providers = {"self-hosted-cpu", "self-hosted-local", "self-hosted-comfyui", "self-hosted-cpu-or-gpu"}
        elif req.mode == GenerationMode.BYOK:
            if not has_byok_key:
                disclosures.append("BYOK mode requested but no active user API key configured; falling back to self-hosted options.")
                allowed_providers = {"self-hosted-cpu", "self-hosted-local", "self-hosted-comfyui"}
            else:
                allowed_providers = {"byok-isolated-gateway"}
        elif not (req.allow_byok and has_byok_key):
            allowed_providers = {"self-hosted-cpu", "self-hosted-local", "self-hosted-comfyui", "self-hosted-cpu-or-gpu", "aws-private-bedrock"}

        if req.mode == GenerationMode.CUSTOM and req.preferred_model_id:
            custom = self.registry.get(req.preferred_model_id)
            if not custom:
                raise ValueError(f"Unknown custom model: {req.preferred_model_id}")
            ok, note = self.registry.check_commercial_allowed(custom["id"])
            if req.commercial and not ok:
                raise PermissionError(f"Model {custom['id']} blocked for commercial use: {note}")
            if req.commercial and custom.get("commercial_use") == "conditional" and not req.acknowledge_conditional_licenses:
                raise PermissionError(
                    f"Model {custom['id']} has conditional commercial terms ({custom['license']}); "
                    "pass acknowledge_conditional_licenses=True to opt in."
                )
            cost = estimate_cost(custom, duration_sec=req.duration_sec, mode=req.mode)
            if custom["provider_type"] == "self-hosted-comfyui" and not gpu_live:
                disclosures.append(f"{custom['id']} requires live GPU worker (AWS Case 179820197800523 pending).")
            return RoutingDecision(
                selected_model_id=custom["id"],
                selected_model_name=custom["name"],
                provider_type=custom["provider_type"],
                deployment_status=custom["deployment_status"],
                mode=req.mode.value,
                estimated_cost=cost,
                quality_score_est=int(custom.get("quality_tier", 75)),
                license_note=note,
                fallbacks=list(custom.get("fallbacks", [])),
                disclosures=disclosures,
                budget_approved=cost.total_usd <= req.budget_usd,
            )

        candidates = self.registry.query(
            capability=req.task,
            commercial_only=req.commercial,
            allow_conditional=req.acknowledge_conditional_licenses if req.commercial else True,
            provider_types=allowed_providers,
        )
        if not candidates:
            # Fallback to articulated 2D animator if task has no exact match under constraints
            fb = self.registry.get("procedural-2d-animator")
            assert fb is not None
            candidates = [fb]
            disclosures.append(f"No model matched task={req.task!r} under current constraints; using procedural-2d-animator.")

        ranked: list[tuple[dict[str, Any], CostBreakdown, str, bool]] = []
        for m in candidates:
            vram_needed = m.get("hardware", {}).get("min_vram_gb", 0)
            is_runnable_now = (
                m["deployment_status"] == "verified-live-local"
                or (m["provider_type"] == "byok-isolated-gateway" and has_byok_key)
                or (m["provider_type"] == "self-hosted-comfyui" and gpu_live and available_vram_gb >= vram_needed)
            )
            cost = estimate_cost(m, duration_sec=req.duration_sec, mode=req.mode)
            _, note = self.registry.check_commercial_allowed(m["id"])
            ranked.append((m, cost, note, is_runnable_now))

        # Prefer runnable models when GPU is not live unless user explicitly asked for capacity planning
        runnable = [r for r in ranked if r[3]]
        pool = runnable if runnable else ranked

        affordable = [r for r in pool if r[1].total_usd <= req.budget_usd]
        adjusted_duration = None
        adjusted_res = None
        if affordable:
            chosen_pool = affordable
            budget_approved = True
        else:
            # Disclose constraint; choose lowest-cost option and compute feasible duration
            chosen_pool = sorted(pool, key=lambda r: r[1].total_usd)[:1]
            budget_approved = False
            per_sec = max(0.001, chosen_pool[0][1].total_usd / max(1.0, req.duration_sec))
            adjusted_duration = round(max(0.0, req.budget_usd / per_sec), 1)
            adjusted_res = "480p"
            disclosures.append(
                f"Requested {req.duration_sec}s exceeds ${req.budget_usd:.2f} budget; "
                f"max feasible duration at lowest cost is ~{adjusted_duration}s ({adjusted_res})."
            )

        if req.mode in (GenerationMode.DRAFT, GenerationMode.ECONOMY):
            best = min(chosen_pool, key=lambda r: (r[1].total_usd, -r[0].get("quality_tier", 0)))
        else:
            best = max(chosen_pool, key=lambda r: (r[0].get("quality_tier", 0), -r[1].total_usd))

        m, cost, note, is_runnable = best
        if not is_runnable and m["provider_type"] == "self-hosted-comfyui":
            disclosures.append(
                f"{m['id']} is workflow-ready but awaiting AWS GPU quota approval (Case 179820197800523); "
                f"use procedural-2d-animator for immediate local execution."
            )
        if m.get("commercial_use") == "conditional":
            disclosures.append(f"Conditional license on {m['id']}: review terms before commercial resale.")
        if m["id"] == "procedural-2d-animator":
            disclosures.append("Running Grounded Studio articulated 2D animator on CPU (not photorealistic diffusion video).")

        return RoutingDecision(
            selected_model_id=m["id"],
            selected_model_name=m["name"],
            provider_type=m["provider_type"],
            deployment_status=m["deployment_status"],
            mode=req.mode.value,
            estimated_cost=cost,
            quality_score_est=int(m.get("quality_tier", 72)),
            license_note=note,
            fallbacks=list(m.get("fallbacks", [])),
            disclosures=disclosures,
            budget_approved=budget_approved,
            adjusted_resolution=adjusted_res,
            adjusted_duration_sec=adjusted_duration,
        )
