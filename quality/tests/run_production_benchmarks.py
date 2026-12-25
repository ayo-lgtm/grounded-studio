"""Execute all 10 Grounded Studio Real-World Production Benchmarks and save verified evidence."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "engine"))
sys.path.insert(0, str(ROOT / "services"))

from byok_gateway.providers import get_adapter
from byok_gateway.vault import ByokError, ByokVault
from grounded.creative import (
    BudgetError,
    BudgetLedger,
    BudgetPolicy,
    DuplicateJobError,
    EmergencySuspendedError,
    GenerationMode,
    ProductionOrchestrator,
    build_ad_campaign,
    build_word_timings,
    default_anime_duo_bible,
    detect_false_animation,
    extract_synthetic_dance_track,
    generate_synthetic_product_image,
    inspect_video_quality,
    mix_and_master,
    render_anime_action_sequence,
    render_commercial_spot,
    render_data_chart_video,
    render_motion_transfer,
    synthesize_narration,
    synthesize_sfx_bed,
    write_subtitles,
)

SAMPLES = ROOT / "quality" / "generated-samples"
EVIDENCE = ROOT / "quality" / "evidence"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class _ByokLoopback(BaseHTTPRequestHandler):
    token = "sk-bench-loopback-2026"

    def _ok(self) -> bool:
        return self.headers.get("Authorization") == f"Bearer {self.token}"

    def do_GET(self):  # noqa: N802
        self.send_response(200 if (self.path == "/health" and self._ok()) else 401)
        self.end_headers()
        if self.path == "/health" and self._ok():
            self.wfile.write(b'{"ok":true}')

    def do_POST(self):  # noqa: N802
        if self.path == "/generate" and self._ok():
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"asset_id": "byok_test_asset_01", "cost_usd": 0.03, "task": body["task"]}).encode())
            return
        self.send_response(401)
        self.end_headers()

    def log_message(self, format, *args):  # noqa: A002
        pass


def main() -> None:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    bible = default_anime_duo_bible()
    char_a, char_b = list(bible.characters.values())[:2]
    results: dict[str, dict] = {}
    timings_sec: dict[str, float] = {}
    W, H, FPS = 960, 540, 24

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)

        # Test 01 — Original cinematic anime action
        t0 = time.monotonic()
        t01_raw = work / "t01_raw.mp4"
        t01_sfx = work / "t01_sfx.wav"
        t01_out = SAMPLES / "test01_anime_action.mp4"
        render_anime_action_sequence(t01_raw, char_a, char_b, duration_sec=4.0, width=W, height=H, fps=FPS)
        synthesize_sfx_bed(4.0, t01_sfx, cues=[{"kind": "whoosh", "t": 1.0}, {"kind": "impact", "t": 1.75}, {"kind": "stinger", "t": 3.1}], mood="action")
        mix_and_master(t01_raw, t01_out, sfx_wav=t01_sfx)
        qa01 = inspect_video_quality(t01_out, expect_animation=True, expect_audio=True, tier="balanced", cost_usd=0.002)
        timings_sec["test01_anime_action"] = round(time.monotonic() - t0, 2)
        results["test01_anime_action"] = {"artifact": str(t01_out.relative_to(ROOT)), "sha256": sha256_file(t01_out), "bytes": t01_out.stat().st_size, "elapsed_sec": timings_sec["test01_anime_action"], "qa": qa01, "engine": "procedural-2d-animator + procedural-sfx-synth + ffmpeg"}

        # Test 02 — HEFT commercial
        t0 = time.monotonic()
        heft = build_ad_campaign("heft", duration_sec=15)
        t02_raw = work / "t02_raw.mp4"
        t02_vox = work / "t02_vox.wav"
        t02_sfx = work / "t02_sfx.wav"
        t02_out = SAMPLES / "test02_heft_commercial.mp4"
        vdur = synthesize_narration(heft["voiceover_script"], t02_vox)
        dur02 = max(6.0, min(10.0, vdur + 0.8))
        render_commercial_spot(t02_raw, brand=heft["brand"], headline=heft["headline"], subheadline=heft["subheadline"], features=heft["features"], cta=heft["cta_variants"][0], accent_hex=heft["accent_hex"], bg_hex=heft["bg_hex"], duration_sec=dur02, width=W, height=H, fps=FPS)
        synthesize_sfx_bed(dur02, t02_sfx, cues=[{"kind": "whoosh", "t": 0.2}, {"kind": "stinger", "t": dur02 - 1.5}], mood="uplifting")
        subs02 = write_subtitles(build_word_timings(heft["voiceover_script"], vdur), work, stem="t02", width=W, height=H)
        mix_and_master(t02_raw, t02_out, voice_wav=t02_vox, sfx_wav=t02_sfx, subtitle_path=subs02["ass"])
        qa02 = inspect_video_quality(t02_out, expect_audio=True, tier="balanced", cost_usd=0.002)
        timings_sec["test02_heft_commercial"] = round(time.monotonic() - t0, 2)
        results["test02_heft_commercial"] = {"artifact": str(t02_out.relative_to(ROOT)), "sha256": sha256_file(t02_out), "bytes": t02_out.stat().st_size, "elapsed_sec": timings_sec["test02_heft_commercial"], "qa": qa02, "cta_variants": heft["cta_variants"]}

        # Test 03 — Lexura commercial
        t0 = time.monotonic()
        lex = build_ad_campaign("lexura", duration_sec=15)
        t03_raw = work / "t03_raw.mp4"
        t03_vox = work / "t03_vox.wav"
        t03_sfx = work / "t03_sfx.wav"
        t03_out = SAMPLES / "test03_lexura_commercial.mp4"
        vdur3 = synthesize_narration(lex["voiceover_script"], t03_vox)
        dur03 = max(6.0, min(10.0, vdur3 + 0.8))
        render_commercial_spot(t03_raw, brand=lex["brand"], headline=lex["headline"], subheadline=lex["subheadline"], features=lex["features"], cta=lex["cta_variants"][0], accent_hex=lex["accent_hex"], bg_hex=lex["bg_hex"], duration_sec=dur03, width=W, height=H, fps=FPS)
        synthesize_sfx_bed(dur03, t03_sfx, cues=[{"kind": "stinger", "t": dur03 - 1.5}], mood="corporate")
        subs03 = write_subtitles(build_word_timings(lex["voiceover_script"], vdur3), work, stem="t03", width=W, height=H)
        mix_and_master(t03_raw, t03_out, voice_wav=t03_vox, sfx_wav=t03_sfx, subtitle_path=subs03["ass"])
        qa03 = inspect_video_quality(t03_out, expect_audio=True, tier="balanced", cost_usd=0.002)
        timings_sec["test03_lexura_commercial"] = round(time.monotonic() - t0, 2)
        results["test03_lexura_commercial"] = {"artifact": str(t03_out.relative_to(ROOT)), "sha256": sha256_file(t03_out), "bytes": t03_out.stat().st_size, "elapsed_sec": timings_sec["test03_lexura_commercial"], "qa": qa03}

        # Test 04 — Animated storytelling (same consistent characters Kaze & Ren, narrated)
        t0 = time.monotonic()
        story_txt = "At dusk above the city, Kaze and Ren meet again on the skybridge. One clash decides who carries the message home."
        t04_raw = work / "t04_raw.mp4"
        t04_vox = work / "t04_vox.wav"
        t04_out = SAMPLES / "test04_animated_story.mp4"
        vdur4 = synthesize_narration(story_txt, t04_vox)
        dur04 = max(5.0, min(9.0, vdur4 + 0.6))
        render_anime_action_sequence(t04_raw, char_a, char_b, duration_sec=dur04, width=W, height=H, fps=FPS)
        subs04 = write_subtitles(build_word_timings(story_txt, vdur4), work, stem="t04", width=W, height=H)
        mix_and_master(t04_raw, t04_out, voice_wav=t04_vox, subtitle_path=subs04["ass"])
        qa04 = inspect_video_quality(t04_out, expect_animation=True, expect_audio=True, tier="balanced", cost_usd=0.002)
        timings_sec["test04_animated_story"] = round(time.monotonic() - t0, 2)
        results["test04_animated_story"] = {"artifact": str(t04_out.relative_to(ROOT)), "sha256": sha256_file(t04_out), "bytes": t04_out.stat().st_size, "elapsed_sec": timings_sec["test04_animated_story"], "qa": qa04, "characters": [char_a.name, char_b.name]}

        # Test 05 — Product advertisement from authorized synthetic product photo
        t0 = time.monotonic()
        prod_png = SAMPLES / "test05_product_source.png"
        generate_synthetic_product_image(prod_png, "VERDANT")
        t05_raw = work / "t05_raw.mp4"
        t05_sfx = work / "t05_sfx.wav"
        t05_out = SAMPLES / "test05_product_ad.mp4"
        render_commercial_spot(t05_raw, brand="Verdant", headline="Cold for 24 hours.", subheadline="Insulated steel. Minimal footprint.", features=["Double-wall vacuum steel", "Zero-condensation grip", "Leak-proof cap", "Recycled shell"], cta="Order Verdant", accent_hex="#34d399", bg_hex="#0c1514", duration_sec=6.0, width=W, height=H, fps=FPS, product_image=prod_png)
        synthesize_sfx_bed(6.0, t05_sfx, cues=[{"kind": "whoosh", "t": 1.6}, {"kind": "stinger", "t": 4.6}], mood="uplifting")
        mix_and_master(t05_raw, t05_out, sfx_wav=t05_sfx)
        qa05 = inspect_video_quality(t05_out, expect_audio=True, tier="balanced", cost_usd=0.002)
        timings_sec["test05_product_ad"] = round(time.monotonic() - t0, 2)
        results["test05_product_ad"] = {"artifact": str(t05_out.relative_to(ROOT)), "source_image": str(prod_png.relative_to(ROOT)), "sha256": sha256_file(t05_out), "bytes": t05_out.stat().st_size, "elapsed_sec": timings_sec["test05_product_ad"], "qa": qa05}

        # Test 06 — Document-to-video (deterministic grounded chart + narration + citations)
        t0 = time.monotonic()
        series = [("Q1", 124.5), ("Q2", 148.2), ("Q3", 171.8), ("Q4", 204.6)]
        citation = "Synthetic_FY26_Pack.xlsx · Summary!B2:E2"
        doc_script = "Quarterly revenue rose from 124.5 in Q1 to 204.6 in Q4. Source: Synthetic FY26 Pack workbook, Summary B2 to E2."
        t06_raw = work / "t06_raw.mp4"
        t06_vox = work / "t06_vox.wav"
        t06_out = SAMPLES / "test06_doc_to_video.mp4"
        vdur6 = synthesize_narration(doc_script, t06_vox)
        dur06 = max(5.0, min(9.0, vdur6 + 0.6))
        render_data_chart_video(t06_raw, title="FY26 Quarterly Revenue ($K)", subtitle="Deterministic chart from cited synthetic workbook", series=series, citation=citation, duration_sec=dur06, width=W, height=H, fps=FPS)
        subs06 = write_subtitles(build_word_timings(doc_script, vdur6), work, stem="t06", width=W, height=H)
        mix_and_master(t06_raw, t06_out, voice_wav=t06_vox, subtitle_path=subs06["ass"])
        qa06 = inspect_video_quality(t06_out, expect_audio=True, tier="balanced", cost_usd=0.001)
        timings_sec["test06_doc_to_video"] = round(time.monotonic() - t0, 2)
        results["test06_doc_to_video"] = {"artifact": str(t06_out.relative_to(ROOT)), "sha256": sha256_file(t06_out), "bytes": t06_out.stat().st_size, "elapsed_sec": timings_sec["test06_doc_to_video"], "citation": citation, "series": series, "qa": qa06}

        # Test 07 — Motion transfer (skeleton reference -> Kaze)
        t0 = time.monotonic()
        track = extract_synthetic_dance_track(frames=96, fps=FPS)
        t07_out = SAMPLES / "test07_motion_transfer.mp4"
        render_motion_transfer(t07_out, char_a, track, width=W, height=H, fps=FPS)
        qa07 = inspect_video_quality(t07_out, expect_animation=True, expect_audio=False, tier="balanced", cost_usd=0.001)
        timings_sec["test07_motion_transfer"] = round(time.monotonic() - t0, 2)
        results["test07_motion_transfer"] = {"artifact": str(t07_out.relative_to(ROOT)), "sha256": sha256_file(t07_out), "bytes": t07_out.stat().st_size, "elapsed_sec": timings_sec["test07_motion_transfer"], "qa": qa07}

        # Test 08 — BYOK end-to-end (connect -> validate -> generate -> attribute -> revoke -> fail)
        server = HTTPServer(("127.0.0.1", 0), _ByokLoopback)
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            vault = ByokVault(":memory:")
            conn = vault.add_connection(tenant_id="founder", name="Loopback Provider", provider="loopback-test", api_key=_ByokLoopback.token, monthly_limit_usd=5.0)
            cid = conn["connection_id"]
            prov, sec = vault.get_secret_for_execution("founder", cid, 0.05)
            adp = get_adapter(prov)
            url = f"http://127.0.0.1:{port}"
            ping = adp.test_connectivity(sec, base_url_override=url)
            gen = adp.generate(sec, "benchmark frame", base_url_override=url)
            after = vault.record_usage("founder", cid, gen.cost_usd)
            vault.revoke_and_delete("founder", cid)
            revoked_blocked = False
            try:
                vault.get_secret_for_execution("founder", cid, 0.01)
            except ByokError:
                revoked_blocked = True
            results["test08_byok_e2e"] = {
                "passed": ping["ok"] and gen.billing_attribution == "user_byok" and after["used_usd"] == 0.03 and revoked_blocked,
                "provider_tested": "loopback-test (live paid SaaS keys unavailable in devbox)",
                "connectivity": ping,
                "billing_attribution": gen.billing_attribution,
                "used_usd": after["used_usd"],
                "revoked_access_blocked": revoked_blocked,
                "raw_secret_in_audit": _ByokLoopback.token in json.dumps(vault.get_audit_log("founder")),
            }
        finally:
            server.shutdown()
            server.server_close()

        # Test 09 — Budget & FinOps enforcement
        ledger = BudgetLedger(":memory:", BudgetPolicy(max_per_job_usd=2.0, max_per_project_usd=3.0, max_retries=2, gpu_idle_shutdown_sec=600))
        checks = {}
        ledger.reserve(idempotency_key="job_a", project_id="p1", user_id="u1", model_id="m1", amount_usd=1.2)
        try:
            ledger.reserve(idempotency_key="job_a", project_id="p1", user_id="u1", model_id="m1", amount_usd=1.2)
            checks["duplicate_blocked"] = False
        except DuplicateJobError:
            checks["duplicate_blocked"] = True
        ledger.commit("job_a", 0.9, status="failed", error="oom")
        try:
            ledger.reserve(idempotency_key="job_b", project_id="p1", user_id="u1", model_id="m1", amount_usd=2.5)
            checks["over_budget_blocked"] = False
        except BudgetError:
            checks["over_budget_blocked"] = True
        ledger.record_retry("job_a", 0.05)
        ledger.record_retry("job_a", 0.05)
        try:
            ledger.record_retry("job_a", 0.05)
            checks["infinite_retry_blocked"] = False
        except BudgetError:
            checks["infinite_retry_blocked"] = True
        ledger.reserve(idempotency_key="job_cancel", project_id="p1", user_id="u1", model_id="m1", amount_usd=0.2)
        ledger.cancel("job_cancel", incurred_usd=0.02)
        checks["cancelled_recorded"] = ledger.summary()["by_status"]["cancelled"]["count"] == 1
        ledger.register_worker("gpu-w1", "g6.xlarge", now=0.0)
        checks["idle_gpu_terminated"] = ledger.sweep_idle_workers(now=650.0) == ["gpu-w1"]
        ledger.set_emergency_suspend(True)
        try:
            ledger.reserve(idempotency_key="job_sus", project_id="p1", user_id="u1", model_id="m1", amount_usd=0.05)
            checks["kill_switch_blocked"] = False
        except EmergencySuspendedError:
            checks["kill_switch_blocked"] = True
        results["test09_budget_enforcement"] = {"passed": all(checks.values()), "checks": checks, "summary": ledger.summary()}

        # Test 10 — End-to-end 35-stage autonomous production from single natural-language prompt
        t0 = time.monotonic()
        orch = ProductionOrchestrator(work / "orch.db")
        res10 = orch.run_autonomous(
            "Create a dramatic rooftop anime duel between Kaze and Ren for $2",
            SAMPLES / "test10_autonomous",
            duration_sec=4.0,
            aspect_ratio="16:9",
            mode=GenerationMode.BALANCED,
            render_media=True,
        )
        t10_mp4 = Path(res10["output_path"])
        timings_sec["test10_autonomous"] = round(time.monotonic() - t0, 2)
        results["test10_autonomous"] = {
            "run_id": res10["run_id"],
            "state": res10["state"],
            "stages_completed": res10["stages_completed"],
            "actual_cost_usd": res10["actual_cost_usd"],
            "elapsed_sec": timings_sec["test10_autonomous"],
            "artifact": str(t10_mp4.relative_to(ROOT)),
            "sha256": sha256_file(t10_mp4),
            "bytes": t10_mp4.stat().st_size,
            "qa": res10["qa"],
        }

    # False-animation negative control (static color video must FAIL genuine animation check)
    with tempfile.TemporaryDirectory() as tmp:
        import subprocess
        ctrl = Path(tmp) / "static_ctrl.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=black:s=320x180:d=2:r=24", str(ctrl)], check=True)
        neg = detect_false_animation(ctrl)
        results["qa_negative_control_static"] = {"rejected_correctly": not neg["is_genuine_animation"], "motion": neg}

    summary_path = EVIDENCE / "production_benchmarks_2026-12-25.json"
    summary_path.write_text(json.dumps({"generated_at": "2026-12-25", "timings_sec": timings_sec, "results": results}, indent=2), encoding="utf-8")
    print(f"Wrote {summary_path}")
    for k, v in results.items():
        qa_pass = v.get("qa", {}).get("passed")
        passed = v.get("passed", v.get("rejected_correctly", qa_pass))
        score = v.get("qa", {}).get("scorecard", {}).get("total")
        print(f"  {k}: passed={passed} score={score} elapsed={v.get('elapsed_sec', '-')}")


if __name__ == "__main__":
    main()
