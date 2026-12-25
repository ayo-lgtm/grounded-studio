"""Cinematographer & Professional Animation Director.

Translates natural-language prompts into technically actionable shot lists,
camera trajectories, lighting palettes, 12-principle animation notes, and
structured pose-to-pose action choreography.
"""
from __future__ import annotations

from typing import Any

from .models import ANIMATION_PRINCIPLES, CAMERA_MOVES, ShotSpec


def camera_capability_check(move: str, model_id: str) -> dict[str, Any]:
    """Honestly disclose whether a model supports reliable camera trajectory control."""
    valid = move in CAMERA_MOVES
    if not valid:
        return {"supported": False, "reason": f"Unknown camera move '{move}'", "route_to": "procedural-2d-animator"}
    if model_id == "procedural-2d-animator":
        return {"supported": True, "precision": "deterministic-2d-parallax", "note": "Exact frame-accurate camera transform."}
    if model_id.startswith("wan2.2") or model_id.startswith("ltx"):
        exact = move in {"static", "push_in", "pull_out", "dolly_left", "dolly_right", "tracking", "orbit", "aerial", "handheld", "wide_establishing", "extreme_close_up"}
        return {
            "supported": True,
            "precision": "prompt-conditioned" if exact else "approximate-prompt-conditioned",
            "note": "Video diffusion follows camera prompts probabilistically; verify motion on draft before final render.",
        }
    return {"supported": True, "precision": "provider-dependent", "note": "Verify vendor camera control flags."}


def build_action_choreography(
    attacker: str = "kaze",
    defender: str = "sora_r",
    environment: str = "neo_rooftop",
) -> dict[str, Any]:
    """Structured anime combat choreography respecting anticipation, impact, recoil, and continuity."""
    return {
        "environment": environment,
        "initial_positions": {attacker: "left_third", defender: "right_third"},
        "exit_positions": {attacker: "center_left", defender: "center_right"},
        "movement_direction": "left_to_right_clash",
        "beats": [
            {"phase": "anticipation", "t_start": 0.0, "t_end": 0.65, "action": "Low crouch, weight coil, scarf snaps back"},
            {"phase": "dash_attack", "t_start": 0.65, "t_end": 1.15, "action": "High-speed forward dash with speed lines"},
            {"phase": "defense_guard", "t_start": 1.0, "t_end": 1.25, "action": "Defender raises gauntlet cross-guard"},
            {"phase": "impact_frame", "t_start": 1.25, "t_end": 1.38, "action": "2-frame stark contrast flash, shockwave ring, sparks"},
            {"phase": "recoil_and_debris", "t_start": 1.38, "t_end": 2.15, "action": "Knockback skid, dust plumes, flying concrete chips"},
            {"phase": "recovery_pose", "t_start": 2.15, "t_end": 3.0, "action": "Skid halt, breathing settle, follow-through scarf wave"},
        ],
        "environmental_response": ["concrete dust cloud", "radial spark burst", "ground crack decal"],
        "camera_response": "micro-shake on impact_frame, 20% push-in on recovery",
        "principles": list(ANIMATION_PRINCIPLES),
    }


def plan_shots_from_prompt(
    prompt: str,
    *,
    duration_sec: float = 12.0,
    style: str = "anime",
    characters: list[str] | None = None,
    environment_id: str = "neo_rooftop",
    model_id: str = "procedural-2d-animator",
    seed: int = 42,
) -> list[ShotSpec]:
    """Decompose a creative brief into a coherent multi-shot plan with continuity metadata."""
    chars = characters or []
    is_action = any(k in prompt.lower() for k in ("fight", "action", "battle", "clash", "anime", "duel", "sword", "dash"))
    shot_count = max(2, min(6, int(round(duration_sec / 3.0))))
    per_shot = round(duration_sec / shot_count, 2)
    shots: list[ShotSpec] = []

    if is_action:
        archetypes = [
            ("wide_establishing", 24, "stormlit amber rim vs deep cobalt sky", "Establishing tension across the skybridge"),
            ("push_in", 50, "high-contrast teal/crimson key", "Anticipation crouch and windup"),
            ("tracking", 35, "dynamic back-rim with spark accents", "Dash clash and defensive block"),
            ("extreme_close_up", 85, "stark impact flash + debris", "Impact frame and shockwave recoil"),
            ("orbit", 35, "warm dusk bounce with drifting dust", "Skid recovery and follow-through stare"),
            ("pull_out", 28, "wide cool horizon", "Final beat and dramatic aftermath"),
        ]
    else:
        archetypes = [
            ("wide_establishing", 24, "golden key with soft fill", "Opening hook and world setup"),
            ("push_in", 50, "clean editorial key light", "Subject focus and core message"),
            ("tracking", 35, "balanced directional lighting", "Movement sequence and escalation"),
            ("dolly_right", 50, "warm highlight gradient", "Visual payoff and detail reveal"),
            ("pull_out", 28, "clean twilight wrap", "Resolution and closing frame"),
            ("static", 35, "high-contrast studio sweep", "End card and call to action"),
        ]

    for i in range(shot_count):
        move, lens, lighting, beat_desc = archetypes[i % len(archetypes)]
        choreo = (
            build_action_choreography(chars[0] if chars else "kaze", chars[1] if len(chars) > 1 else "sora_r", environment_id)
            if is_action
            else None
        )
        shots.append(
            ShotSpec(
                shot_id=f"shot_{i+1:02d}",
                scene_index=i,
                duration_sec=per_shot,
                description=f"{beat_desc} — {prompt[:90]}",
                camera_move=move,
                lens_mm=lens,
                lighting=lighting,
                palette=["#0b1020", "#22d3ee", "#f97316"] if style == "anime" else ["#0f172a", "#38bdf8", "#a3e635"],
                characters=list(chars),
                environment_id=environment_id,
                time_of_day="dusk" if is_action else "day",
                choreography=choreo,
                principles=["anticipation", "timing", "arcs", "follow_through", "secondary_action", "exaggeration"],
                transition_in="cut" if i == 0 else ("flash" if (is_action and i == 3) else "crossfade"),
                seed=seed + i * 7,
                model_id=model_id,
            )
        )
    return shots
