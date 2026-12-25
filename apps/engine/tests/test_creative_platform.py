"""Comprehensive unit tests for apps/engine/grounded/creative/."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from grounded.creative import (
    BudgetError,
    BudgetLedger,
    BudgetPolicy,
    DuplicateJobError,
    EmergencySuspendedError,
    GenerationMode,
    GenerationRequest,
    ModelRegistry,
    ModelRouter,
    PRODUCTION_STAGES,
    ProductionOrchestrator,
    TimelineClip,
    TimelineProject,
    VisualWorkflow,
    build_ad_campaign,
    default_anime_duo_bible,
    default_production_template,
    detect_false_animation,
    normalize_engagement_score,
    parse_budget_from_prompt,
    plan_shots_from_prompt,
    render_anime_action_sequence,
)


class CreativePlatformTests(unittest.TestCase):
    def test_registry_valid_and_blocks_non_commercial_flux_dev(self):
        reg = ModelRegistry()
        summary = reg.summary()
        self.assertGreaterEqual(summary["total"], 20)
        self.assertGreaterEqual(summary["blocked_commercial"], 1)
        ok, note = reg.check_commercial_allowed("flux.1-dev")
        self.assertFalse(ok)
        self.assertIn("BLOCKED", note)
        ok2, _ = reg.check_commercial_allowed("wan2.2-ti2v-5b")
        self.assertTrue(ok2)

    def test_router_budget_parser_and_modes(self):
        self.assertEqual(parse_budget_from_prompt("Generate the best possible video for $2"), 2.0)
        router = ModelRouter()
        req = GenerationRequest(prompt="short promo", duration_sec=5.0, budget_usd=2.0, mode=GenerationMode.BALANCED)
        dec = router.route(req)
        self.assertTrue(dec.budget_approved)
        self.assertEqual(dec.selected_model_id, "procedural-2d-animator")
        # Tight budget disclosure
        tight = GenerationRequest(prompt="long movie", duration_sec=60.0, budget_usd=0.005, mode=GenerationMode.PROFESSIONAL)
        dec_tight = router.route(tight)
        self.assertFalse(dec_tight.budget_approved)
        self.assertTrue(any("exceeds" in d for d in dec_tight.disclosures))
        # Custom non-commercial blocked
        with self.assertRaises(PermissionError):
            router.route(GenerationRequest(prompt="ad", mode=GenerationMode.CUSTOM, preferred_model_id="flux.1-dev", commercial=True))

    def test_budget_ledger_enforces_caps_idempotency_retries_and_kill_switch(self):
        ledger = BudgetLedger(":memory:", BudgetPolicy(max_per_job_usd=2.0, max_per_project_usd=3.0, max_retries=2, gpu_idle_shutdown_sec=600))
        ledger.reserve(idempotency_key="k1", project_id="p1", user_id="u1", model_id="m1", amount_usd=1.5)
        with self.assertRaises(DuplicateJobError):
            ledger.reserve(idempotency_key="k1", project_id="p1", user_id="u1", model_id="m1", amount_usd=1.5)
        ledger.commit("k1", 1.2, status="failed", error="oom")
        self.assertAlmostEqual(ledger.summary()["total_actual_usd"], 1.2)
        with self.assertRaises(BudgetError):
            ledger.reserve(idempotency_key="k2", project_id="p1", user_id="u1", model_id="m1", amount_usd=2.5)
        self.assertEqual(ledger.record_retry("k1", 0.1), 1)
        self.assertEqual(ledger.record_retry("k1", 0.1), 2)
        with self.assertRaises(BudgetError):
            ledger.record_retry("k1", 0.1)
        ledger.register_worker("gpu-1", "g6.xlarge", now=100.0)
        self.assertEqual(ledger.sweep_idle_workers(now=800.0), ["gpu-1"])
        ledger.set_emergency_suspend(True)
        with self.assertRaises(EmergencySuspendedError):
            ledger.reserve(idempotency_key="k3", project_id="p1", user_id="u1", model_id="m1", amount_usd=0.1)

    def test_character_bible_and_continuity(self):
        bible = default_anime_duo_bible()
        shots = plan_shots_from_prompt("anime rooftop fight duel", duration_sec=6.0, characters=["kaze", "sora_r"])
        res = bible.validate_continuity(shots)
        self.assertTrue(res["passed"])
        bible.update_character("kaze", clothing="winter coat")
        self.assertEqual(bible.characters["kaze"].version, 2)
        self.assertEqual(len(bible.characters["kaze"].history), 1)
        bible.update_character("kaze", voice_profile="cloned:person1", voice_consent_verified=False)
        with self.assertRaises(PermissionError):
            bible.require_voice_consent("kaze")

    def test_timeline_localized_edit_and_undo_redo(self):
        proj = TimelineProject("Demo")
        c1 = proj.add_clip(TimelineClip("c1", "video", "a.mp4", 0, 4))
        c2 = proj.add_clip(TimelineClip("c2", "video", "b.mp4", 4, 4))
        c3 = proj.add_clip(TimelineClip("c3", "video", "c.mp4", 8, 4))
        plan = proj.apply_edit_instruction("Replace the third scene and make the opening three seconds more dramatic")
        self.assertFalse(plan["regenerates_entire_project"])
        self.assertIn("c3", plan["affected_ids"])
        self.assertIn("c1", plan["affected_ids"])
        self.assertIn("c2", plan["preserved_unaffected_ids"])
        self.assertTrue(proj.undo())
        self.assertEqual(proj.tracks["video"][0].color_grade, "neutral")
        self.assertTrue(proj.redo())
        self.assertEqual(proj.tracks["video"][0].color_grade, "high_contrast_cinematic")
        left, right = proj.split_clip("c2", 1.5)
        self.assertAlmostEqual(left.duration_sec + right.duration_sec, 4.0)

    def test_workflows_and_ads_and_shorts(self):
        wf = default_production_template()
        res = wf.execute()
        self.assertEqual(len(res["completed_nodes"]), len(wf.nodes))
        dup = wf.duplicate("Copy")
        self.assertEqual(len(dup.nodes), len(wf.nodes))
        cyc = VisualWorkflow("bad")
        a = cyc.add_node("user_input", "A")
        b = cyc.add_node("render", "B")
        cyc.connect(a.node_id, b.node_id)
        cyc.connect(b.node_id, a.node_id)
        with self.assertRaises(ValueError):
            cyc.topological_order()
        ad = build_ad_campaign("heft", duration_sec=15, variants=3)
        self.assertEqual(ad["brand"], "HEFT")
        self.assertEqual(len(ad["cta_variants"]), 3)
        norm = normalize_engagement_score(views=10000, likes=500, comments=80, hours_since_publish=10, follower_count=2000)
        self.assertEqual(norm["view_velocity_per_hr"], 1000.0)

    def test_orchestrator_35_stages_dry(self):
        orch = ProductionOrchestrator()
        with tempfile.TemporaryDirectory() as tmp:
            res = orch.run_autonomous("Create a 6 second anime duel", Path(tmp), render_media=False)
            self.assertEqual(res["state"], "completed")
            self.assertEqual(res["stages_completed"], len(PRODUCTION_STAGES))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires ffmpeg")
    def test_false_animation_detector_distinguishes_static_from_real_motion(self):
        bible = default_anime_duo_bible()
        chars = list(bible.characters.values())
        with tempfile.TemporaryDirectory() as tmp:
            static_mp4 = Path(tmp) / "static.mp4"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=navy:s=320x180:d=2:r=24", str(static_mp4)], check=True)
            self.assertFalse(detect_false_animation(static_mp4)["is_genuine_animation"])
            anim_mp4 = Path(tmp) / "anim.mp4"
            render_anime_action_sequence(anim_mp4, chars[0], chars[1], duration_sec=2.0, width=480, height=270, fps=24)
            self.assertTrue(detect_false_animation(anim_mp4)["is_genuine_animation"])

    def test_conditional_license_blocked_by_default_and_allowed_on_ack(self):
        router = ModelRouter()
        with self.assertRaises(PermissionError):
            router.route(
                GenerationRequest(
                    prompt="ad",
                    mode=GenerationMode.CUSTOM,
                    preferred_model_id="ltx-video-2b",
                    commercial=True,
                    acknowledge_conditional_licenses=False,
                )
            )
        dec = router.route(
            GenerationRequest(
                prompt="ad",
                mode=GenerationMode.CUSTOM,
                preferred_model_id="ltx-video-2b",
                commercial=True,
                acknowledge_conditional_licenses=True,
            )
        )
        self.assertEqual(dec.selected_model_id, "ltx-video-2b")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires ffmpeg")
    def test_tts_engine_and_webm_preview(self):
        from grounded.creative import active_tts_engine, transcode_webm_preview
        self.assertIn(active_tts_engine(), {"kokoro", "piper", "espeak-ng", "fallback-tone"})
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.mp4"
            dst = Path(tmp) / "preview.webm"
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:d=1:r=24",
                 "-f", "lavfi", "-i", "sine=d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(src)],
                check=True,
            )
            transcode_webm_preview(src, dst)
            self.assertTrue(dst.is_file())
            self.assertGreater(dst.stat().st_size, 500)

    @unittest.skipUnless(shutil.which("blender") and shutil.which("ffmpeg"), "requires blender and ffmpeg")
    def test_real_blender_3d_render(self):
        import os
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            blend = Path(tmp) / "cube.blend"
            script = Path(tmp) / "make.py"
            script.write_text(
                "import bpy, math\n"
                "bpy.ops.wm.read_factory_settings(use_empty=True)\n"
                "s = bpy.context.scene\n"
                "s.render.engine = 'BLENDER_WORKBENCH'\n"
                "s.render.resolution_x, s.render.resolution_y, s.render.fps = 320, 180, 24\n"
                "s.frame_start, s.frame_end = 1, 4\n"
                "cd = bpy.data.cameras.new('C'); c = bpy.data.objects.new('C', cd)\n"
                "c.location = (5, -5, 4); c.rotation_euler = (math.radians(60), 0, math.radians(45))\n"
                "s.collection.objects.link(c); s.camera = c\n"
                "bpy.ops.mesh.primitive_cube_add(size=1.5)\n"
                "obj = bpy.context.active_object\n"
                "obj.rotation_euler = (0, 0, 0); obj.keyframe_insert('rotation_euler', frame=1)\n"
                "obj.rotation_euler = (0, 0, 1.0); obj.keyframe_insert('rotation_euler', frame=4)\n"
                f"bpy.ops.wm.save_as_mainfile(filepath={str(blend)!r})\n",
                encoding="utf-8",
            )
            subprocess.run(["blender", "--background", "--python", str(script)], check=True, timeout=60, stdout=subprocess.DEVNULL)
            out = Path(tmp) / "blender_out.mp4"
            subprocess.run(
                [sys.executable, "-m", "grounded.creative_blender", str(blend), "--start", "1", "--end", "4", "--fps", "24", "--output", str(out)],
                env=dict(os.environ, GROUNDED_CREATIVE_ENABLED="1"),
                check=True,
                timeout=60,
            )
            self.assertTrue(out.is_file())
            self.assertGreater(out.stat().st_size, 1000)
