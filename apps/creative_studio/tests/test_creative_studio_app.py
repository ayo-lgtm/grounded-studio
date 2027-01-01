"""API integration tests and Playwright inline-playback verification for apps/creative_studio."""
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from apps.creative_studio.server import create_app


class CreativeStudioAppTests(unittest.TestCase):
    def test_api_endpoints_split_reorder_license_and_webm(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp))
            with TestClient(app) as client:
                self.assertEqual(client.get("/").status_code, 200)
                self.assertEqual(client.get("/landing").status_code, 200)
                ov = client.get("/api/creative/overview").json()
                self.assertEqual(ov["stage_count"], 35)
                self.assertIn(ov["tts_engine"], {"kokoro", "piper", "espeak-ng", "fallback-tone"})

                # Strict commercial licensing blocks conditional model until acknowledged
                blocked = client.post(
                    "/api/creative/route",
                    json={"prompt": "ad", "mode": "custom", "preferred_model_id": "ltx-video-2b", "commercial": True, "acknowledge_conditional_licenses": False},
                )
                self.assertEqual(blocked.status_code, 400)
                allowed = client.post(
                    "/api/creative/route",
                    json={"prompt": "ad", "mode": "custom", "preferred_model_id": "ltx-video-2b", "commercial": True, "acknowledge_conditional_licenses": True},
                )
                self.assertEqual(allowed.status_code, 200)

                # Split & reorder timeline endpoints
                spl = client.post("/api/creative/timeline/split", json={"clip_id": "sc_01", "at_offset_sec": 1.5})
                self.assertEqual(spl.status_code, 200)
                ids = [c["clip_id"] for c in spl.json()["timeline"]["tracks"]["video"]]
                self.assertEqual(len(ids), 4)
                reo = client.post("/api/creative/timeline/reorder", json={"ordered_ids": list(reversed(ids))})
                self.assertEqual(reo.status_code, 200)
                self.assertTrue(client.post("/api/creative/timeline/undo").json()["undone"])

                # Workflow, ads, kill switch
                wf = client.post("/api/creative/workflow/run").json()
                self.assertEqual(len(wf["execution"]["completed_nodes"]), 10)
                ad = client.post("/api/creative/ads/plan", json={"brand_key": "lexura", "duration_sec": 15}).json()
                self.assertEqual(ad["brand"], "Lexura")
                sus = client.post("/api/creative/finops/suspend", json={"suspended": True}).json()
                self.assertTrue(sus["emergency_suspend"])
                client.post("/api/creative/finops/suspend", json={"suspended": False})

    def test_playwright_directors_room_and_inline_webm_playback(self):
        try:
            import uvicorn
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright/uvicorn not installed")

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()

        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp))
            cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
            server = uvicorn.Server(cfg)
            t = threading.Thread(target=server.run, daemon=True)
            t.start()
            for _ in range(40):
                if server.started:
                    break
                time.sleep(0.1)
            try:
                errors = []
                with sync_playwright() as p:
                    browser = p.chromium.launch()
                    for vw, vh in [(1440, 900), (390, 844)]:
                        page = browser.new_page(viewport={"width": vw, "height": vh})
                        page.on("pageerror", lambda e: errors.append(str(e)))
                        page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")
                        page.wait_for_selector("#timeline-tracks .track")

                        if vw == 1440:
                            desk = page.evaluate("""() => {
                                const vid = document.querySelector('.clip.video');
                                const aud = document.querySelector('.clip.audio');
                                return {
                                    sh: document.documentElement.scrollHeight,
                                    sw: document.documentElement.scrollWidth,
                                    ratio: (vid && aud) ? aud.getBoundingClientRect().width / Math.max(vid.getBoundingClientRect().width, 1) : 0,
                                };
                            }""")
                            self.assertLessEqual(desk["sh"], 920)
                            self.assertLessEqual(desk["sw"], 1440)
                            self.assertGreaterEqual(desk["ratio"], 2.2)
                        else:
                            mob = page.evaluate("""() => {
                                const tabs = [...document.querySelectorAll('nav[role="tablist"] button')].map(b => b.getBoundingClientRect().right);
                                return { sw: document.documentElement.scrollWidth, maxTabRight: Math.max(...tabs) };
                            }""")
                            self.assertLessEqual(mob["sw"], 390)
                            self.assertLessEqual(mob["maxTabRight"], 390)

                        # Simple <-> Director mode switch
                        page.click("#btn-mode-simple")
                        assert page.is_hidden("#director-timeline")
                        page.click("#btn-mode-director")
                        assert page.is_visible("#director-timeline")

                        # Budget & Guardrails dialog opens cleanly
                        page.click("#btn-open-guardrails")
                        page.wait_for_selector("#models-tbody tr")
                        page.click("#btn-close-guardrails")

                        # Localized edit & undo
                        page.fill("#nl-edit", "Replace the third scene")
                        page.click("#btn-apply-edit")
                        page.wait_for_function("() => document.querySelector('#edit-feedback').textContent.includes('Preserved:')")
                        page.click("#btn-undo")

                        # Stage tabs work on both desktop & 390px mobile
                        page.click("#tab-cast")
                        page.wait_for_selector("#char-sheet svg")
                        if vw == 1440:
                            self.assertGreaterEqual(page.locator("#environments-list .card").count(), 1)
                            page.click("#btn-use-char")
                            self.assertIn("Kaze", page.input_value("#prompt"))

                        page.click("#tab-campaigns")
                        page.wait_for_selector("#ad-out .beat-strip")
                        page.wait_for_selector("#short-out .beat-list")
                        if vw == 1440:
                            self.assertEqual(page.locator("#ad-out .beat-seg").count(), 4)
                            page.click("#btn-send-ad")
                            self.assertIn("HEFT", page.input_value("#prompt"))

                        page.click("#tab-pipeline")
                        page.click("#btn-run-wf")
                        page.wait_for_function("() => document.querySelector('#wf-status').textContent.includes('Completed')")
                        if vw == 1440:
                            pipe = page.evaluate("""() => {
                                const c = document.querySelector('#wf-canvas').getBoundingClientRect();
                                const nodes = [...document.querySelectorAll('#wf-canvas .wf-node')];
                                const maxR = Math.max(...nodes.map(n => n.getBoundingClientRect().right));
                                return { count: nodes.length, clipped: maxR > c.right + 1 };
                            }""")
                            self.assertEqual(pipe["count"], 10)
                            self.assertFalse(pipe["clipped"])
                            page.locator("#wf-canvas .wf-node").nth(1).click()
                            self.assertIn("Script", page.text_content("#wf-inspector"))
                        page.click("#tab-direct")

                        # On desktop, generate a real 2s clip and verify inline WebM playback decodes cleanly (B-05 fix)
                        if vw == 1440:
                            page.fill("#duration", "2")
                            page.fill("#prompt", "Create a short rooftop anime duel")
                            page.click("#btn-produce")
                            page.wait_for_function("() => !document.querySelector('#qa-badge').hidden", timeout=45000)
                            page.wait_for_function(
                                "() => { const v = document.querySelector('#preview-video'); return v.readyState >= 2 && v.videoWidth > 0 && !v.error; }",
                                timeout=20000,
                            )

                        # Public landing page check (desktop & 390px mobile zero overflow + interactive studio tour)
                        page.goto(f"http://127.0.0.1:{port}/landing", wait_until="networkidle")
                        land_sw = page.evaluate("() => document.documentElement.scrollWidth")
                        self.assertLessEqual(land_sw, vw)
                        page.click('.tour-btn[data-stage="pipeline"]')
                        self.assertIn("Pipeline", page.text_content("#tour-eyebrow"))
                        page.close()
                    browser.close()
                self.assertEqual(errors, [])
            finally:
                server.should_exit = True
                t.join(timeout=5)
