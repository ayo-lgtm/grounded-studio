"""Grounded Studio — Creative Production Platform FastAPI Server.

Zero external URLs, zero CDN assets, zero cloud leaks inside apps/.
Connects directly to grounded.creative engines and persists state locally.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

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
    build_ad_campaign,
    default_anime_duo_bible,
    default_production_template,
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


class ProduceIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    duration_sec: float = Field(default=4.0, ge=2.0, le=30.0)
    aspect_ratio: str = "16:9"
    budget_usd: float = Field(default=2.0, ge=0.0)
    mode: str = "balanced"
    render_media: bool = True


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


def create_app(work_dir: Path | None = None) -> FastAPI:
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

    app = FastAPI(title="Grounded Studio Creative Workspace", version="1.0.0", docs_url=None, redoc_url=None)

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

    @app.get("/")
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
            "gpu_quota_case": "179820197800523 (pending 4 G/VT vCPUs)",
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
        try:
            dec = router.route(req)
        except (ValueError, PermissionError) as exc:
            raise HTTPException(400, str(exc)) from exc
        shots = plan_shots_from_prompt(body.prompt, duration_sec=body.duration_sec, model_id=dec.selected_model_id)
        return {"decision": dec.to_dict(), "shots": [s.to_dict() for s in shots]}

    @app.post("/api/creative/produce")
    def produce(body: ProduceIn) -> dict[str, Any]:
        try:
            mode = GenerationMode(body.mode)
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
            webm_path = mp4_path.with_name(mp4_path.name.replace("_master.mp4", "_preview.webm"))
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
