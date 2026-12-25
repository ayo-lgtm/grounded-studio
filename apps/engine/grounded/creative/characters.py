"""Persistent Character Bible, Asset Identity Store & Shot-to-Shot Continuity Validator."""
from __future__ import annotations

import copy
import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Any

from .models import ShotSpec


@dataclass
class CharacterProfile:
    character_id: str
    name: str
    identity_description: str
    personality: str = ""
    proportions: str = "athletic 7.5 heads tall"
    facial_characteristics: str = ""
    hairstyle: str = ""
    clothing: str = ""
    color_palette: list[str] = field(default_factory=list)
    accessories: list[str] = field(default_factory=list)
    voice_profile: str = "en_us_neutral"
    voice_consent_verified: bool = False
    expression_refs: dict[str, str] = field(default_factory=dict)
    views: dict[str, str] = field(
        default_factory=lambda: {"front": "", "side": "", "back": "", "three_quarter": ""}
    )
    movement_style: str = "balanced"
    reference_images: list[str] = field(default_factory=list)
    approved_adapters: list[str] = field(default_factory=list)
    version: int = 1
    history: list[dict[str, Any]] = field(default_factory=list)
    # Visual rig colors for procedural 2D animator
    rig: dict[str, str] = field(
        default_factory=lambda: {
            "skin": "#e8c4a0",
            "hair": "#1f2430",
            "outfit_primary": "#2f6df6",
            "outfit_secondary": "#101726",
            "accent": "#6cf0c2",
            "scarf": "#6cf0c2",
        }
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ContinuityIssue:
    severity: str  # error | warning
    shot_id: str
    category: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CharacterBible:
    """Versioned store for characters, environments, vehicles, products, props, and brands."""

    def __init__(self) -> None:
        self.characters: dict[str, CharacterProfile] = {}
        self.environments: dict[str, dict[str, Any]] = {}
        self.products: dict[str, dict[str, Any]] = {}
        self.props: dict[str, dict[str, Any]] = {}
        self.vehicles: dict[str, dict[str, Any]] = {}
        self.brand_assets: dict[str, dict[str, Any]] = {}

    def add_character(self, profile: CharacterProfile) -> CharacterProfile:
        self.characters[profile.character_id] = profile
        return profile

    def update_character(self, character_id: str, **updates: Any) -> CharacterProfile:
        if character_id not in self.characters:
            raise KeyError(f"Unknown character: {character_id}")
        current = self.characters[character_id]
        snapshot = copy.deepcopy(current.to_dict())
        snapshot.pop("history", None)
        current.history.append({"version": current.version, "saved_at": time.time(), "snapshot": snapshot})
        for key, value in updates.items():
            if hasattr(current, key) and key not in ("character_id", "version", "history"):
                setattr(current, key, value)
        current.version += 1
        return current

    def create_character(self, name: str, identity_description: str, **kwargs: Any) -> CharacterProfile:
        cid = kwargs.pop("character_id", f"char_{uuid.uuid4().hex[:8]}")
        prof = CharacterProfile(character_id=cid, name=name, identity_description=identity_description, **kwargs)
        return self.add_character(prof)

    def require_voice_consent(self, character_id: str) -> None:
        prof = self.characters.get(character_id)
        if prof and prof.voice_profile.startswith("cloned:") and not prof.voice_consent_verified:
            raise PermissionError(f"Cloned voice for {prof.name} lacks verified authorization/consent")

    def register_asset(self, kind: str, asset_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        store = {
            "environment": self.environments,
            "product": self.products,
            "prop": self.props,
            "vehicle": self.vehicles,
            "brand": self.brand_assets,
        }.get(kind)
        if store is None:
            raise ValueError(f"Unknown bible asset kind: {kind}")
        entry = {"id": asset_id, "kind": kind, "updated_at": time.time(), **payload}
        store[asset_id] = entry
        return entry

    def validate_continuity(self, shots: list[ShotSpec]) -> dict[str, Any]:
        """Validate character identity, wardrobe, lighting, time-of-day, and spatial logic."""
        issues: list[ContinuityIssue] = []
        last_wardrobe: dict[str, str] = {}
        last_pos: dict[str, str] = {}
        prev_time: str | None = None
        prev_env: str | None = None

        for shot in shots:
            for cid in shot.characters:
                if cid not in self.characters:
                    issues.append(ContinuityIssue("error", shot.shot_id, "identity", f"Character '{cid}' missing from bible"))
                    continue
                expected_w = shot.wardrobe.get(cid) or self.characters[cid].clothing
                if cid in last_wardrobe and expected_w and expected_w != last_wardrobe[cid]:
                    if not (shot.choreography or {}).get("wardrobe_change_allowed"):
                        issues.append(
                            ContinuityIssue(
                                "warning",
                                shot.shot_id,
                                "wardrobe",
                                f"{cid} wardrobe changed from '{last_wardrobe[cid]}' to '{expected_w}' without story flag",
                            )
                        )
                last_wardrobe[cid] = expected_w

                # Check teleportation using choreography initial/exit positions
                if shot.choreography:
                    init_pos = (shot.choreography.get("initial_positions") or {}).get(cid)
                    exit_pos = (shot.choreography.get("exit_positions") or {}).get(cid)
                    if init_pos and cid in last_pos and prev_env == shot.environment_id:
                        if init_pos == "far_right" and last_pos[cid] == "far_left":
                            issues.append(
                                ContinuityIssue(
                                    "warning",
                                    shot.shot_id,
                                    "spatial",
                                    f"{cid} jumped from far_left to far_right in same environment without transition",
                                )
                            )
                    if exit_pos:
                        last_pos[cid] = exit_pos

            if prev_env == shot.environment_id and prev_time and shot.time_of_day != prev_time:
                issues.append(
                    ContinuityIssue(
                        "warning",
                        shot.shot_id,
                        "lighting",
                        f"Time of day jumped from '{prev_time}' to '{shot.time_of_day}' in environment '{shot.environment_id}'",
                    )
                )
            prev_time = shot.time_of_day
            prev_env = shot.environment_id

        errors = sum(1 for i in issues if i.severity == "error")
        return {
            "passed": errors == 0,
            "error_count": errors,
            "warning_count": len(issues) - errors,
            "issues": [i.to_dict() for i in issues],
        }

    def snapshot(self) -> dict[str, Any]:
        return {
            "characters": {k: v.to_dict() for k, v in self.characters.items()},
            "environments": self.environments,
            "products": self.products,
            "props": self.props,
            "vehicles": self.vehicles,
            "brand_assets": self.brand_assets,
        }


def default_anime_duo_bible() -> CharacterBible:
    """Create two original reusable characters for Grounded Studio benchmarks."""
    bible = CharacterBible()
    bible.create_character(
        character_id="kaze",
        name="Kaze",
        identity_description="Agile rooftop courier with electric teal scarf, dark cropped jacket, sharp amber eyes",
        personality="Focused, calm under pressure, kinetic",
        hairstyle="spiky dark navy hair swept back",
        clothing="matte charcoal tech jacket with teal seam trim",
        color_palette=["#141824", "#22d3ee", "#f59e0b"],
        accessories=["glowing teal scarf", "twin baton"],
        rig={
            "skin": "#ecc7a3",
            "hair": "#141a2b",
            "outfit_primary": "#1f2937",
            "outfit_secondary": "#0f172a",
            "accent": "#22d3ee",
            "scarf": "#22d3ee",
        },
    )
    bible.create_character(
        character_id="sora_r",
        name="Ren",
        identity_description="Heavy armored striker with crimson shoulder plate, silver hair, gauntlets",
        personality="Relentless, disciplined, grounded stance",
        hairstyle="short swept silver hair",
        clothing="obsidian guard armor with crimson pauldrons",
        color_palette=["#18181b", "#ef4444", "#e2e8f0"],
        accessories=["crimson pauldron", "kinetic gauntlets"],
        rig={
            "skin": "#d6a482",
            "hair": "#dce3ee",
            "outfit_primary": "#27272a",
            "outfit_secondary": "#111216",
            "accent": "#ef4444",
            "scarf": "#ef4444",
        },
    )
    bible.register_asset(
        "environment",
        "neo_rooftop",
        {"name": "Stormlit Skybridge", "time_of_day": "dusk", "palette": ["#0b1020", "#1b2845", "#f97316"]},
    )
    return bible
