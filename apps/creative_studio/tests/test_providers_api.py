"""The Providers screen's server side, with the real key-holding program running and no outside provider called."""
import importlib.util
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

READY = bool(shutil.which("ffmpeg") and importlib.util.find_spec("skia") and importlib.util.find_spec("cryptography"))
if READY:
    from fastapi.testclient import TestClient

    from apps.creative_studio.server import create_app
    from grounded.net import NetError, local_call

KEY = "test-key-that-must-never-come-back-1234"


@unittest.skipUnless(READY, "needs ffmpeg, skia-python and cryptography")
class ProvidersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(cls.tmp.cleanup)
        root = Path(cls.tmp.name)
        env = mock.patch.dict(os.environ, {"BYOK_DATA_DIR": str(root / "keys")})
        env.start()
        cls.addClassCleanup(env.stop)
        cls.app = create_app(root / "old", studio_dir=root / "studio")
        cls.web = cls.enterClassContext(TestClient(cls.app, base_url="http://127.0.0.1"))

    def ask(self, method, path, want=200, **body):
        r = self.web.request(method, "/api/studio/providers" + path, json=body or None)
        self.assertEqual(r.status_code, want, r.text)
        self.assertNotIn(KEY, r.text)
        return r.json()

    def test_practice_clip_from_connection_to_footage(self):
        cid = self.ask("POST", "/connections", provider="simulator", name="Practice", config={"scenario": "success"})["connection_id"]
        self.assertTrue(self.ask("POST", f"/connections/{cid}/check")["status"]["authenticated"])
        want = {"connection_id": cid, "shot": {"model": "practice-clip", "prompt": "A boat drifts", "duration": 2, "ratio": "9:16"}}
        est = self.ask("POST", "/estimate", **want)
        self.assertEqual((est["usd"], est["can_be_approved"], est["leaves_the_studio"]["prompt"]), (0, True, "A boat drifts"))
        send = {**want, "estimate_id": est["estimate_id"], "approved_max_usd": 0, "idempotency_key": "press-00000001"}
        job = self.ask("POST", "/jobs", 202, **send)
        self.assertEqual(self.ask("POST", "/jobs", 202, **send)["job_id"], job["job_id"])
        for _ in range(60):
            if (job := self.ask("GET", f"/jobs/{job['job_id']}"))["asset"]:
                break
            time.sleep(0.5)
        self.assertEqual(job["state"], "completed", job)
        kept = self.ask("POST", f"/jobs/{job['job_id']}/keep", 201)
        self.assertEqual((kept["rights"], kept["concept"], "Simulated" in kept["rights_note"]), ("synthetic", 1, True))
        self.assertEqual(self.ask("POST", f"/jobs/{job['job_id']}/keep", 201)["id"], kept["id"])

    def test_a_real_provider_stays_off_until_both_limits_are_set(self):
        made = self.ask("POST", "/connections", provider="runway", api_key=KEY)
        cid = made["connection_id"]
        self.assertEqual(made["key_masked"], "***" + KEY[-4:])
        want = {"connection_id": cid, "shot": {"model": "gen4.5", "prompt": "A boat", "duration": 5, "ratio": "9:16"}}
        est = self.ask("POST", "/estimate", **want)
        self.assertAlmostEqual(est["usd"], 0.6)
        no = self.ask("POST", "/jobs", 402, **want, estimate_id=est["estimate_id"], approved_max_usd=1, idempotency_key="press-00000002")
        self.assertIn("budget", no["detail"].lower())
        self.ask("PUT", f"/connections/{cid}/budget", monthly_usd=5, daily_usd=5)
        est = self.ask("POST", "/estimate", **want)
        job = self.ask("POST", "/jobs", 202, **want, estimate_id=est["estimate_id"], approved_max_usd=1, idempotency_key="press-00000003")
        self.assertEqual((job["state"], job["cost_usd"]), ("failed", 0))
        self.assertIn("Paid work is off", job["problem"]["message"])
        self.assertEqual(self.ask("GET", "")["limits"]["paid_work"], "off")

    def test_limits_and_stop_cover_the_whole_app(self):
        caps = {"per_job": 1, "per_project": 5, "daily": 5, "monthly": 10}
        self.assertEqual(self.ask("PUT", "/limits", **caps)["left"], 5)
        self.ask("POST", "/stop", stopped=True)
        now = self.ask("GET", "")
        self.assertEqual((now["stopped"], now["limits"]["paid_work"], now["limits"]["left"]), (True, "stopped", 0))
        self.ask("POST", "/stop", stopped=False)
        self.ask("PUT", "/limits", **dict.fromkeys(caps, 0))
        self.assertEqual(self.ask("GET", "")["limits"]["paid_work"], "off")
        self.assertIn("daily", self.ask("PUT", "/limits", 422, **{**caps, "daily": -1})["detail"])

    def test_only_listed_calls_and_cleared_pictures_get_through(self):
        for method, path in (("GET", "/audit"), ("POST", "/text"), ("POST", "/callbacks/fal"), ("GET", "/connections/../../audit"), ("PUT", "/stop")):
            self.assertEqual(self.web.request(method, "/api/studio/providers" + path, json={} if method != "GET" else None).status_code, 404, path)
        self.assertEqual(self.web.post("/api/studio/providers/stop", json={"stopped": False}, headers={"Origin": "https://evil.test"}).status_code, 403)
        bad = self.web.post("/api/studio/providers/connections", json={"provider": "runway", "api_key": [KEY]})
        self.assertEqual(bad.status_code, 422)
        self.assertNotIn(KEY, bad.text)
        clip = self.web.post("/api/studio/assets/samples").json()["clip"]
        cid = self.ask("POST", "/connections", provider="simulator", config={"scenario": "success"})["connection_id"]
        shot = {"model": "practice-clip", "prompt": "A pan", "duration": 2, "ratio": "9:16",
                "images": [{"asset_id": "x", "workspace": "creative", "rights": "own", "approved": True, "data_b64": "AAAA"}]}
        self.assertEqual(self.ask("POST", "/estimate", connection_id=cid, shot=shot)["leaves_the_studio"]["files"], [])
        start = {"asset_id": clip, "at": 1}
        self.ask("POST", "/estimate", 422, connection_id=cid, shot=shot, start=start)
        sent = self.ask("POST", "/estimate", connection_id=cid, shot=shot, start={**start, "approved": True})["leaves_the_studio"]["files"]
        self.assertEqual([f["asset_id"] for f in sent], [clip])
        db = self.app_store()
        with db.tx() as tx:
            tx.execute("UPDATE assets SET workspace='private' WHERE id=?", (clip,))
        self.ask("POST", "/estimate", 403, connection_id=cid, shot=shot, start={**start, "approved": True})

    def app_store(self):
        from grounded.production.store import Store
        s = Store(Path(self.tmp.name) / "studio")
        self.addCleanup(s.close)
        return s

    def test_the_key_program_answers_only_the_studio_and_stops_with_it(self):
        from apps.creative_studio.providers_api import Gateway
        gate = Gateway()
        gate.call("GET", "/catalog")
        port, proc = gate.port, gate.proc
        status, _ = local_call("GET", port, "/v1/connections", headers={})
        self.assertEqual(status, 401)
        gate.stop()
        self.assertIsNotNone(proc.poll())
        with self.assertRaises(NetError):
            local_call("GET", port, "/health", headers={}, timeout=2)

    def test_the_key_is_not_written_down_in_the_clear(self):
        self.ask("POST", "/connections", provider="runway", api_key=KEY)
        for f in Path(self.tmp.name).rglob("*"):
            if f.is_file():
                try:
                    self.assertNotIn(KEY.encode(), f.read_bytes(), f.name)
                except PermissionError:
                    pass


if __name__ == "__main__":
    unittest.main()
