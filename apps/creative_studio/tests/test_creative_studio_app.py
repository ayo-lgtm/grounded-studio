"""API integration tests and Playwright UI smoke tests for apps/creative_studio."""
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from apps.creative_studio.server import create_app


class CreativeStudioAppTests(unittest.TestCase):
    def test_api_endpoints_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(Path(tmp))
            client = TestClient(app)
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/landing").status_code, 200)
            ov = client.get("/api/creative/overview").json()
            self.assertEqual(ov["stage_count"], 35)
            rt = client.post("/api/creative/route", json={"prompt": "rooftop anime fight for $2", "duration_sec": 6, "budget_usd": 2.0})
            self.assertEqual(rt.status_code, 200)
            self.assertTrue(rt.json()["decision"]["budget_approved"])
            ed = client.post("/api/creative/timeline/edit", json={"instruction": "Replace the third scene and convert to vertical"}).json()
            self.assertEqual(ed["timeline"]["aspect"], "9:16")
            self.assertTrue(client.post("/api/creative/timeline/undo").json()["undone"])
            wf = client.post("/api/creative/workflow/run").json()
            self.assertEqual(len(wf["execution"]["completed_nodes"]), 10)
            ad = client.post("/api/creative/ads/plan", json={"brand_key": "lexura", "duration_sec": 15}).json()
            self.assertEqual(ad["brand"], "Lexura")
            sus = client.post("/api/creative/finops/suspend", json={"suspended": True}).json()
            self.assertTrue(sus["emergency_suspend"])
            client.post("/api/creative/finops/suspend", json={"suspended": False})

    def test_playwright_desktop_and_mobile_smoke(self):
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
                        page.click("#btn-estimate")
                        page.wait_for_function("() => document.querySelector('#cost-readout').textContent.includes('Model:')")
                        page.click("#tab-models")
                        page.wait_for_selector("#models-tbody tr")
                        page.click("#tab-workflows")
                        page.click("#btn-run-wf")
                        page.wait_for_function("() => document.querySelector('#wf-status').textContent.includes('Completed')")
                        page.close()
                    browser.close()
                self.assertEqual(errors, [])
            finally:
                server.should_exit = True
                t.join(timeout=5)
