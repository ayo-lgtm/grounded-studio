"""Grounded Studio — Creative Production Platform FastAPI Server.

Zero external URLs, zero CDN assets, zero cloud leaks inside apps/.
Connects directly to grounded.creative engines and persists state locally.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from grounded.net import post_json
from grounded.creative import (
    active_tts_engine,
    BudgetLedger,
    BudgetPolicy,
    CAMERA_MOVES,
    GenerationMode,
    GenerationRequest,
    ModelRegistry,
    ModelRouter,
    NODE_TYPES,
    PLATFORM_SPECS,
    PRODUCTION_STAGES,
    ProductionOrchestrator,
    TimelineClip,
    TimelineProject,
    WorkflowState,
    build_ad_campaign,
    default_anime_duo_bible,
    default_production_template,
    inspect_video_quality,
    plan_short_form_pack,
    plan_shots_from_prompt,
    transcode_webm_preview,
)

WEB_DIR = Path(__file__).resolve().parent / "web"
WORK_DIR = Path(os.environ.get("GROUNDED_CREATIVE_WORKDIR", "/tmp/grounded-creative-studio"))
WORK_DIR.mkdir(parents=True, exist_ok=True)


class RouteIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    task: str = "text-to-video"
    mode: str = "balanced"
    duration_sec: float = Field(default=6.0, ge=1.0, le=300.0)
    aspect_ratio: str = "16:9"
    budget_usd: float = Field(default=2.0, ge=0.0)
    commercial: bool = True
    acknowledge_conditional_licenses: bool = False
    preferred_model_id: str | None = None
    has_byok_key: bool = False


class ProduceIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    duration_sec: float = Field(default=4.0, ge=2.0, le=30.0)
    aspect_ratio: str = "16:9"
    budget_usd: float = Field(default=2.0, ge=0.0)
    mode: str = "balanced"
    render_media: bool = True
    byok_connection_id: str | None = None


class EditInstructionIn(BaseModel):
    instruction: str = Field(min_length=1, max_length=500)


class SplitIn(BaseModel):
    clip_id: str
    at_offset_sec: float = Field(gt=0.1)


class ReorderIn(BaseModel):
    ordered_ids: list[str]


class CharacterIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    identity_description: str = Field(min_length=1, max_length=500)
    hairstyle: str = ""
    clothing: str = ""
    accent: str = "#8fd3b6"


class AdIn(BaseModel):
    brand_key: str = "heft"
    duration_sec: int = 15
    variants: int = 3


class ShortIn(BaseModel):
    topic: str = Field(min_length=1, max_length=200)
    platform: str = "youtube_shorts"
    hook: str = ""


class SuspendIn(BaseModel):
    suspended: bool


def create_app(work_dir: Path | None = None, studio_dir: Path | None = None) -> FastAPI:
    """With ``studio_dir`` the working studio is served at / and the earlier Director's Room moves to /directors-room."""
    out_root = work_dir or WORK_DIR
    out_root.mkdir(parents=True, exist_ok=True)
    registry = ModelRegistry()
    router = ModelRouter(registry)
    ledger = BudgetLedger(out_root / "budget.db", BudgetPolicy())
    orchestrator = ProductionOrchestrator(out_root / "runs.db", registry=registry, ledger=ledger)
    bible = default_anime_duo_bible()
    workflow = default_production_template()
    timeline = TimelineProject("Grounded Studio Active Edit", aspect="16:9", fps=24)
    timeline.add_clip(TimelineClip("sc_01", "video", "shot_01.mp4", 0.0, 3.0, label="Establishing Skybridge"))
    timeline.add_clip(TimelineClip("sc_02", "video", "shot_02.mp4", 3.0, 3.0, label="Dash Clash & Impact"))
    timeline.add_clip(TimelineClip("sc_03", "video", "shot_03.mp4", 6.0, 3.0, label="Recovery & Payoff"))
    timeline.add_clip(TimelineClip("au_01", "audio", "voice.wav", 0.0, 9.0, label="Narration Track"))
    timeline.add_clip(TimelineClip("sb_01", "subtitle", "captions.ass", 0.0, 9.0, label="Word-Synced Captions"))

    from contextlib import asynccontextmanager

    studio = store = runner = gate = None
    if studio_dir is not None:
        from .providers_api import Gateway
        from .studio_api import build

        gate = Gateway()
        studio, store, runner = build(studio_dir, gate)

    @asynccontextmanager
    async def lifespan(_app):
        yield
        if runner and store:
            gate.stop()
            runner.close()
            store.close()
        orchestrator.conn.close()
        ledger.conn.close()

    app = FastAPI(title="Grounded Studio Creative Workspace", version="1.0.0", docs_url=None, redoc_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def security_headers(request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'self'",
        )
        return resp

    if studio is not None:
        app.include_router(studio)

        @app.get("/")
        def home_ui():
            return FileResponse(WEB_DIR / "studio" / "index.html", media_type="text/html", headers={"Cache-Control": "no-cache"})

        @app.get("/studio/{name}")
        def studio_file(name: str):
            kinds = {"app.js": "text/javascript", "app.providers.js": "text/javascript", "app.skills.js": "text/javascript", "app.campaigns.js": "text/javascript", "app.brands.js": "text/javascript", "app.css": "text/css", "Archivo.ttf": "font/ttf", "AtkinsonNext.ttf": "font/ttf"}
            if name not in kinds:
                raise HTTPException(404, "not found")
            folder = WEB_DIR / "studio" if name.startswith("app.") else Path(__file__).resolve().parents[1] / "engine/grounded/production/fonts"
            return FileResponse(folder / name, media_type=kinds[name], headers={"Cache-Control": "no-cache"})

    @app.get("/" if studio is None else "/directors-room")
    def studio_ui():
        return HTMLResponse((WEB_DIR / "index.html").read_text(encoding="utf-8"))

    @app.get("/landing")
    def landing_ui():
        return HTMLResponse((WEB_DIR / "landing.html").read_text(encoding="utf-8"))

    @app.get("/api/creative/overview")
    def overview() -> dict[str, Any]:
        return {
            "platform": "Grounded Studio",
            "region_target": "us-east-2",
            "gpu_quota_case": "4 on-demand G/VT vCPUs granted; GPU worker not built, GPU budget not approved",
            "tts_engine": active_tts_engine(),
            "model_summary": registry.summary(),
            "budget_summary": ledger.summary(),
            "stage_count": len(PRODUCTION_STAGES),
            "camera_moves": list(CAMERA_MOVES),
            "node_types": list(NODE_TYPES),
            "platforms": list(PLATFORM_SPECS.keys()),
            "runs": orchestrator.list_runs()[:10],
        }

    @app.get("/api/creative/models")
    def models() -> dict[str, Any]:
        return {"models": registry.models, "summary": registry.summary()}

    @app.post("/api/creative/route")
    def route_request(body: RouteIn) -> dict[str, Any]:
        try:
            mode = GenerationMode(body.mode)
        except ValueError as exc:
            raise HTTPException(400, f"unknown mode: {body.mode}") from exc
        req = GenerationRequest(
            prompt=body.prompt,
            task=body.task,
            mode=mode,
            duration_sec=body.duration_sec,
            aspect_ratio=body.aspect_ratio,
            budget_usd=body.budget_usd,
            commercial=body.commercial,
            acknowledge_conditional_licenses=body.acknowledge_conditional_licenses,
            preferred_model_id=body.preferred_model_id,
        )
        has_byok = body.has_byok_key or bool(os.environ.get("GROUNDED_BYOK_GATEWAY_URL", "").strip())
        try:
            dec = router.route(req, has_byok_key=has_byok)
        except (ValueError, PermissionError) as exc:
            raise HTTPException(400, str(exc)) from exc
        shots = plan_shots_from_prompt(body.prompt, duration_sec=body.duration_sec, model_id=dec.selected_model_id)
        return {"decision": dec.to_dict(), "shots": [s.to_dict() for s in shots]}

    @app.post("/api/creative/produce")
    def produce(body: ProduceIn) -> dict[str, Any]:
        try:
            mode = GenerationMode(body.mode)
            if mode == GenerationMode.BYOK:
                gateway_url = os.environ.get("GROUNDED_BYOK_GATEWAY_URL", "").strip().rstrip("/")
                if not gateway_url:
                    raise HTTPException(
                        400,
                        "BYOK mode requires GROUNDED_BYOK_GATEWAY_URL configured to the local isolated services/byok_gateway/ service.",
                    )
                conn_id = (body.byok_connection_id or os.environ.get("GROUNDED_BYOK_CONNECTION_ID", "")).strip()
                if not conn_id:
                    raise HTTPException(
                        400,
                        "BYOK mode requires byok_connection_id (or GROUNDED_BYOK_CONNECTION_ID).",
                    )
                dur = max(4.0, min(30.0, float(body.duration_sec)))
                est_cost = round(dur * 0.08, 4)
                if est_cost > body.budget_usd:
                    raise HTTPException(
                        400,
                        f"Estimated BYOK cost ${est_cost:.2f} for {dur:.0f}s exceeds budget cap ${body.budget_usd:.2f}.",
                    )
                run_id = f"run_{uuid.uuid4().hex[:12]}"
                idem = f"byok_{run_id}"
                export_dir = out_root / "exports"
                export_dir.mkdir(parents=True, exist_ok=True)
                ledger.reserve(
                    idempotency_key=idem,
                    project_id="creative-byok",
                    user_id="founder",
                    model_id="muse-video-2.0",
                    amount_usd=est_cost,
                )
                try:
                    gw_resp = post_json(
                        f"{gateway_url}/generate",
                        {
                            "connection_id": conn_id,
                            "prompt": body.prompt,
                            "task": "text-to-video",
                            "duration_sec": dur,
                            "ratio": body.aspect_ratio,
                            "estimated_cost_usd": est_cost,
                            "output_dir": str(export_dir),
                        },
                        headers={"X-Tenant-Id": "founder"},
                        timeout=320.0,
                        label="byok_gateway",
                    )
                except Exception as exc:
                    ledger.commit(idem, 0.0, status="failed", error=str(exc))
                    raise
                actual_cost = float(gw_resp.get("cost_usd", est_cost))
                ledger.commit(idem, actual_cost, status="completed")
                gw_result = gw_resp.get("result") or {}
                out_path_str = gw_result.get("output_path")
                qa: dict[str, Any] | None = None
                if out_path_str and Path(out_path_str).is_file():
                    mp4_path = Path(out_path_str)
                    webm_path = mp4_path.with_name(f"{mp4_path.stem}_preview.webm")
                    if not webm_path.is_file():
                        transcode_webm_preview(mp4_path, webm_path)
                    qa = inspect_video_quality(
                        mp4_path,
                        expect_animation=True,
                        expect_audio=False,
                        tier="balanced",
                        cost_usd=actual_cost,
                    )
                now = time.time()
                ctx = {
                    "prompt": body.prompt,
                    "mode": "byok",
                    "provider": gw_resp.get("provider", "meta-muse"),
                    "billing_attribution": gw_resp.get("billing_attribution", "user_byok"),
                    "duration_sec": dur,
                    "aspect_ratio": body.aspect_ratio,
                    "result": gw_result,
                }
                orchestrator.conn.execute(
                    "INSERT INTO runs (run_id, prompt, state, budget_usd, actual_cost_usd, context_json, output_path, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        run_id,
                        body.prompt,
                        WorkflowState.COMPLETED.value,
                        body.budget_usd,
                        actual_cost,
                        json.dumps(ctx),
                        out_path_str,
                        now,
                        now,
                    ),
                )
                orchestrator.conn.commit()
                result: dict[str, Any] = {
                    "run_id": run_id,
                    "state": WorkflowState.COMPLETED.value,
                    "actual_cost_usd": actual_cost,
                    "stages_completed": ["byok_route", "byok_generate", "qa_review"],
                    "qa": qa,
                    "output_path": out_path_str,
                    "provider": gw_resp.get("provider", "meta-muse"),
                    "billing_attribution": gw_resp.get("billing_attribution", "user_byok"),
                }
                if out_path_str:
                    result["download_url"] = f"/api/creative/runs/{run_id}/media"
                    result["preview_url"] = f"/api/creative/runs/{run_id}/media?format=webm"
                return result

            result = orchestrator.run_autonomous(
                body.prompt,
                out_root / "exports",
                budget_usd=body.budget_usd,
                duration_sec=body.duration_sec,
                aspect_ratio=body.aspect_ratio,
                mode=mode,
                bible=bible,
                render_media=body.render_media,
            )
            if result.get("output_path"):
                result["download_url"] = f"/api/creative/runs/{result['run_id']}/media"
                result["preview_url"] = f"/api/creative/runs/{result['run_id']}/media?format=webm"
            return result
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/creative/runs")
    def list_runs() -> dict[str, Any]:
        return {"runs": orchestrator.list_runs()}

    @app.get("/api/creative/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        run = orchestrator.get_run(run_id)
        if not run:
            raise HTTPException(404, "run not found")
        return run

    @app.get("/api/creative/runs/{run_id}/media")
    def get_run_media(run_id: str, format: str = "mp4"):
        run = orchestrator.get_run(run_id)
        if not run or not run.get("output_path"):
            raise HTTPException(404, "rendered media not found")
        mp4_path = Path(run["output_path"])
        if not mp4_path.is_file():
            raise HTTPException(404, "media file missing on disk")
        if format.lower() == "webm":
            if mp4_path.name.endswith("_master.mp4"):
                webm_path = mp4_path.with_name(mp4_path.name.replace("_master.mp4", "_preview.webm"))
            else:
                webm_path = mp4_path.with_name(f"{mp4_path.stem}_preview.webm")
            if not webm_path.is_file():
                transcode_webm_preview(mp4_path, webm_path)
            return FileResponse(webm_path, media_type="video/webm", filename=f"{run_id}.webm")
        return FileResponse(mp4_path, media_type="video/mp4", filename=f"{run_id}.mp4")

    @app.get("/api/creative/characters")
    def list_characters() -> dict[str, Any]:
        return bible.snapshot()

    @app.post("/api/creative/characters")
    def add_character(body: CharacterIn) -> dict[str, Any]:
        c = bible.create_character(
            body.name,
            body.identity_description,
            hairstyle=body.hairstyle,
            clothing=body.clothing,
            rig={
                "skin": "#e6be9a",
                "hair": "#1e293b",
                "outfit_primary": "#1f2937",
                "outfit_secondary": "#0f172a",
                "accent": body.accent,
                "scarf": body.accent,
            },
        )
        return c.to_dict()

    @app.get("/api/creative/timeline")
    def get_timeline() -> dict[str, Any]:
        return timeline.export_json()

    @app.post("/api/creative/timeline/edit")
    def edit_timeline(body: EditInstructionIn) -> dict[str, Any]:
        plan = timeline.apply_edit_instruction(body.instruction)
        return {"plan": plan, "timeline": timeline.export_json()}

    @app.post("/api/creative/timeline/split")
    def split_timeline(body: SplitIn) -> dict[str, Any]:
        try:
            left, right = timeline.split_clip(body.clip_id, body.at_offset_sec)
            return {"left": left.to_dict(), "right": right.to_dict(), "timeline": timeline.export_json()}
        except (KeyError, ValueError, PermissionError) as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/creative/timeline/reorder")
    def reorder_timeline(body: ReorderIn) -> dict[str, Any]:
        try:
            timeline.reorder_video(body.ordered_ids)
            return {"timeline": timeline.export_json()}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/creative/timeline/undo")
    def undo_timeline() -> dict[str, Any]:
        return {"undone": timeline.undo(), "timeline": timeline.export_json()}

    @app.post("/api/creative/timeline/redo")
    def redo_timeline() -> dict[str, Any]:
        return {"redone": timeline.redo(), "timeline": timeline.export_json()}

    @app.get("/api/creative/workflow")
    def get_workflow() -> dict[str, Any]:
        return workflow.to_dict()

    @app.post("/api/creative/workflow/run")
    def run_workflow() -> dict[str, Any]:
        return {"execution": workflow.execute(), "workflow": workflow.to_dict()}

    @app.post("/api/creative/ads/plan")
    def ad_plan(body: AdIn) -> dict[str, Any]:
        return build_ad_campaign(body.brand_key, duration_sec=body.duration_sec, variants=body.variants)

    @app.post("/api/creative/shorts/plan")
    def short_plan(body: ShortIn) -> dict[str, Any]:
        return plan_short_form_pack(body.topic, body.platform, hook=body.hook)

    @app.post("/api/creative/finops/suspend")
    def toggle_suspend(body: SuspendIn) -> dict[str, Any]:
        ledger.set_emergency_suspend(body.suspended)
        return ledger.summary()

    @app.get("/api/creative/budget")
    def budget_status() -> dict[str, Any]:
        return ledger.summary()

    return app


app = create_app()
