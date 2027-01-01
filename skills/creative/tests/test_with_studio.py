"""Skills working on a real project: released samples, real media, the HTTP routes and a finished draft."""
import importlib.util
import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

READY = bool(shutil.which("ffmpeg") and shutil.which("ffprobe") and importlib.util.find_spec("skia"))

if READY:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from grounded.production import brands, document, pipeline, planner, samples, store
    from skills.creative import library as L
    from skills.creative.web import skills_router


@unittest.skipUnless(READY, "needs ffmpeg and skia-python")
class StudioTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = store.Store(Path(tmp.name))
        self.addCleanup(self.store.close)
        self.lib, self.ctx = L.Library(Path(tmp.name) / "skills.json"), L.LocalContext(self.store)
        a = self.samples = samples.install(self.store)
        self.doc = document.clean(planner.new_ad("Test", {"channel": "instagram_reels", "duration": 20, "asset_id": a["screen"], "clip_id": a["clip"], "cta": "Start free"}, brands.get("popmiles")))
        self.doc["voice"]["on"] = False

    def test_released_samples_still_match(self):
        self.assertEqual(self.lib.check_samples(), [])

    def test_suggestions_reach_the_finished_video_and_only_touch_their_shots(self):
        def render(doc):
            p = self.store.create(doc)
            eid = pipeline.render(self.store, p["id"], 1, "draft", "9:16", lambda *a: None, threading.Event())
            return json.loads(self.store.one("SELECT evidence FROM exports WHERE id=?", eid)["evidence"])
        first = render(self.doc)
        times = pipeline.preflight(self.store, self.doc, "draft")["shots"]
        screen = next(s["id"] for s in self.doc["shots"] if s["scene"]["type"] == "screen")
        zoom = self.lib.run("tap-zooms", {"doc": self.doc, "shot": screen, "timeline": times, "taps": [{"at": 0.9, "x": 0.8, "y": 0.4}]}, self.ctx)
        quick = self.lib.run("edit-request", {"doc": self.doc, "request": "make the opening faster"}, self.ctx)
        made = L.apply(self.doc, zoom["changes"] + quick["changes"])
        self.assertFalse(made["skipped"])
        second = render(made["doc"])
        self.assertTrue(second["qa"]["ok"])
        self.assertLess(second["duration"], first["duration"])
        self.assertEqual({s["shot"] for s in second["segments"] if not s["reused"]}, {screen, self.doc["shots"][0]["id"]})
        fit = self.lib.run("publishing-check", {"evidence": second, "rights": {}, "channel": "instagram_reels", "today": "2027-01-01"}, self.ctx)["output"]
        self.assertEqual({c["name"]: c["state"] for c in fit["checks"]}["Full quality"], "fail")

    def test_repair_keeps_the_original_and_makes_a_usable_clip(self):
        clip = self.samples["clip"]
        before = self.store.asset(clip)["sha256"]
        out = self.lib.run("footage-repair", {"asset": clip}, self.ctx)["output"]
        new = self.store.add_asset(self.ctx.folder() / out["file"], "Repaired", out["rights"])
        self.assertAlmostEqual(new["probe"]["duration"], 6.0, delta=0.1)
        self.assertEqual(store.file_hash(Path(self.store.asset(clip)["file"])), before)
        self.assertEqual([p.name for p in self.ctx.folder().iterdir()], [out["file"]])

    def test_routes(self):
        app = FastAPI()
        app.include_router(skills_router(self.lib, self.store, document.clean))
        web = TestClient(app)
        self.assertEqual(len(web.get("/skills").json()["skills"]), 27)
        self.assertIn("sample", web.get("/skills/claim-check").json())
        self.assertEqual(web.get("/skills/nope").status_code, 422)
        r = web.post("/skills/edit-request/run", json={"input": {"doc": self.doc, "request": "captions off"}}).json()
        new = web.post("/skills/apply", json={"doc": self.doc, "changes": r["changes"]}).json()
        self.assertFalse(new["doc"]["captions"]["on"])
        self.assertFalse(web.patch("/skills/claim-check", json={"enabled": False}).json()["enabled"])
        self.assertEqual(web.post("/skills/claim-check/run", json={"input": {"doc": self.doc}}).status_code, 422)
        slides = web.post("/skills/carousel-kit/run", json={"input": {"doc": self.doc}}).json()["output"]["slides"]
        self.assertEqual(web.get("/skills/files/" + slides[0]["file"]).content[:4], b"\x89PNG")
        self.assertEqual(web.get("/skills/files/..%2Fstudio.db").status_code, 404)
        with self.store.tx() as db:
            db.execute("UPDATE assets SET workspace='private'")
        self.assertEqual(web.post("/skills/rights-check/run", json={"input": {"doc": self.doc}}).status_code, 422)
        self.assertEqual(web.post("/skills/apply", json={"doc": self.doc, "changes": []}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
