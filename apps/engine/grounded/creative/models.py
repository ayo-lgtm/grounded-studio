"""Standardized data contracts and workflow states for Grounded Studio creative production."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any


class WorkflowState(str, Enum):
    DRAFT = "draft"
    PLANNING = "planning"
    AWAITING_INPUT = "awaiting_input"
    AWAITING_APPROVAL = "awaiting_approval"
    QUEUED = "queued"
    PREPARING_RESOURCES = "preparing_resources"
    GENERATING = "generating"
    REVIEWING = "reviewing"
    EDITING = "editing"
    RENDERING = "rendering"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"
    PAUSED = "paused"
    CANCELLED = "cancelled"


class GenerationMode(str, Enum):
    DRAFT = "draft"
    ECONOMY = "economy"
    BALANCED = "balanced"
    PROFESSIONAL = "professional"
    CINEMATIC = "cinematic"
    CUSTOM = "custom"
    BYOK = "byok"
    SELF_HOSTED_ONLY = "self_hosted_only"


PRODUCTION_STAGES: tuple[str, ...] = (
    "understand_request",
    "identify_audience",
    "determine_format",
    "determine_platform",
    "establish_budget",
    "establish_duration",
    "establish_aspect_ratio",
    "research_context",
    "develop_concept",
    "write_script",
    "develop_characters",
    "establish_visual_direction",
    "generate_storyboard",
    "create_shot_list",
    "plan_camera_movement",
    "plan_animation_choreography",
    "select_models",
    "estimate_cost",
    "generate_reference_assets",
    "generate_narration_timing",
    "generate_scenes",
    "evaluate_scene_quality",
    "regenerate_failed_segments",
    "assemble_video",
    "add_sound_effects",
    "add_music",
    "synchronize_dialogue",
    "generate_subtitles",
    "apply_color_correction",
    "final_creative_review",
    "render_video",
    "validate_exported_media",
    "deliver_project",
    "preserve_editable_files",
    "prepare_publishing_assets",
)

CAMERA_MOVES: tuple[str, ...] = (
    "static",
    "push_in",
    "pull_out",
    "dolly_left",
    "dolly_right",
    "tracking",
    "orbit",
    "crane_up",
    "crane_down",
    "aerial",
    "handheld",
    "first_person",
    "over_the_shoulder",
    "extreme_close_up",
    "wide_establishing",
    "slow_motion",
    "speed_ramp",
    "whip_pan",
    "rack_focus",
    "controlled_shake",
    "subject_follow",
)

ANIMATION_PRINCIPLES: tuple[str, ...] = (
    "squash_and_stretch",
    "anticipation",
    "staging",
    "pose_to_pose",
    "follow_through",
    "overlapping_action",
    "slow_in_slow_out",
    "arcs",
    "secondary_action",
    "timing",
    "exaggeration",
    "solid_drawing",
    "appeal",
)

SCORECARD_WEIGHTS: dict[str, int] = {
    "visual_quality": 15,
    "motion_and_animation_quality": 15,
    "character_and_object_consistency": 10,
    "cinematography": 10,
    "storytelling_and_pacing": 10,
    "audio_and_synchronization": 10,
    "editing_and_compositing": 10,
    "prompt_adherence": 5,
    "technical_export_quality": 5,
    "generation_reliability": 5,
    "cost_efficiency": 5,
}

QUALITY_TARGETS: dict[str, int] = {
    "draft": 70,
    "economy": 75,
    "balanced": 85,
    "professional": 90,
    "cinematic": 95,
}


@dataclass
class CostBreakdown:
    compute_usd: float = 0.0
    inference_usd: float = 0.0
    storage_usd: float = 0.0
    rendering_usd: float = 0.0
    data_transfer_usd: float = 0.0
    external_api_usd: float = 0.0
    retries_usd: float = 0.0
    idle_overhead_usd: float = 0.0
    startup_overhead_usd: float = 0.0

    @property
    def total_usd(self) -> float:
        return round(
            self.compute_usd
            + self.inference_usd
            + self.storage_usd
            + self.rendering_usd
            + self.data_transfer_usd
            + self.external_api_usd
            + self.retries_usd
            + self.idle_overhead_usd
            + self.startup_overhead_usd,
            6,
        )

    def to_dict(self) -> dict[str, float]:
        d = asdict(self)
        d["total_usd"] = self.total_usd
        return d


@dataclass
class GenerationRequest:
    prompt: str
    task: str = "text-to-video"
    mode: GenerationMode = GenerationMode.BALANCED
    duration_sec: float = 5.0
    aspect_ratio: str = "16:9"
    resolution: str = "720p"
    fps: int = 24
    budget_usd: float = 2.0
    commercial: bool = True
    acknowledge_conditional_licenses: bool = False
    seed: int = 42
    require_character_consistency: bool = False
    require_real_animation: bool = False
    allow_byok: bool = False
    preferred_model_id: str | None = None
    camera_move: str = "tracking"
    style: str = "anime"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ShotSpec:
    shot_id: str
    scene_index: int
    duration_sec: float
    description: str
    camera_move: str = "static"
    lens_mm: int = 35
    lighting: str = "natural key with soft fill"
    palette: list[str] = field(default_factory=list)
    characters: list[str] = field(default_factory=list)
    environment_id: str = "default"
    wardrobe: dict[str, str] = field(default_factory=dict)
    props: list[str] = field(default_factory=list)
    time_of_day: str = "day"
    narration: str = ""
    sfx_cues: list[str] = field(default_factory=list)
    choreography: dict[str, Any] | None = None
    principles: list[str] = field(default_factory=list)
    transition_in: str = "cut"
    seed: int = 42
    model_id: str = "procedural-2d-animator"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
