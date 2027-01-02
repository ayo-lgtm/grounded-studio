"""HTTP tests for the local studio: the guided path, and the ways it must refuse."""
import copy
import importlib.util
import io
import shutil
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

READY = bool(shutil.which("ffmpeg") and importlib.util.find_spec("skia"))
BASE = "http://127.0.0.1:8710"


@unittest.skipUnless(READY, "needs ffmpeg and skia-python")
class StudioApiTest(unittest.TestCase):
    def setUp(self):
        from apps.creative_studio.server import create_app
        from apps.engine.tests.test_production import fake_speak
        from grounded.production import voice
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        label = {"id": "test", "label": "Test voice", "rights": "test only", "engine": "test"}
        for p in (mock.patch.object(voice, "speak", fake_speak), mock.patch.object(voice, "resolve", lambda v: label), mock.patch.object(voice, "available", lambda: [label])):
            p.start()
            self.addCleanup(p.stop)
        self.folder = Path(tmp.name) / "studio"
        self.app = create_app(Path(tmp.name) / "old", studio_dir=Path(tmp.name) / "studio")
        ctx = TestClient(self.app, base_url=BASE)
        self.c = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)

    def make(self, **kw):
        a = self.c.post("/api/studio/assets/samples").json()
        r = self.c.post("/api/studio/projects", json={"name": "API ad", "brand_id": "popmiles", "brief": {"duration": 8, "asset_id": a["screen"], "cta": "Start free"}, **kw})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def finish(self, job):
        end = time.time() + 90
        while job["state"] in ("queued", "running") and time.time() < end:
            time.sleep(0.1)
            job = self.c.get(f"/api/studio/jobs/{job['id']}").json()
        self.assertEqual(job["state"], "completed", job["error"])
        return job

    def test_pages(self):
        self.assertIn("Grounded Studio", self.c.get("/").text)
        self.assertEqual(self.c.get("/directors-room").status_code, 200)
        for f in ("app.js", "app.providers.js", "app.skills.js", "app.campaigns.js", "app.brands.js", "app.css", "Archivo.ttf"):
            self.assertEqual(self.c.get(f"/studio/{f}").status_code, 200)
        self.assertEqual(self.c.get("/studio/index.html").status_code, 404)

    def test_helper_suggestions_are_recorded_and_a_repaired_clip_keeps_its_rights(self):
        p = self.make()
        pid, doc = p["id"], p["doc"]
        made = self.c.post("/api/studio/skills/edit-request/run", json={"input": {"doc": doc, "request": "turn the captions off"}}).json()
        self.assertTrue(made["changes"], made)
        new = self.c.post("/api/studio/skills/apply", json={"doc": doc, "changes": made["changes"]}).json()["doc"]
        used = {k: made["provenance"][k] for k in ("skill", "version", "sha256", "input_sha256")} | {"changes": len(made["changes"])}
        saved = self.c.put(f"/api/studio/projects/{pid}", json={"doc": new | {"helpers": [used]}, "base": p["revision"], "note": "Helper"})
        self.assertEqual(saved.status_code, 200, saved.text)
        doc = self.c.get(f"/api/studio/projects/{pid}").json()["doc"]
        self.assertEqual((doc["helpers"], doc["captions"]["on"]), ([used], False))

        src = next(s["scene"]["asset"] for s in doc["shots"] if s["scene"].get("asset"))
        root = self.folder
        (root / "skill-files").mkdir(exist_ok=True)
        clip = next((root / "assets").glob("*.media"))
        shutil.copyfile(clip, root / "skill-files" / "repaired-test.mp4")
        got = self.c.post("/api/studio/assets/from-helper", json={"file": "repaired-test.mp4", "source": src})
        self.assertEqual(got.status_code, 201, got.text)
        old = next(a for a in self.c.get("/api/studio/assets").json() if a["id"] == src)
        self.assertEqual([got.json()[k] for k in ("rights", "concept")], [old["rights"], old["concept"]])
        for bad in ("../studio.db", "missing.mp4"):
            self.assertEqual(self.c.post("/api/studio/assets/from-helper", json={"file": bad, "source": src}).status_code, 404)

    def test_other_sites_and_hosts_are_refused(self):
        self.assertEqual(self.c.get("/api/studio/home", headers={"Host": "evil.example"}).status_code, 403)
        body = {"name": "x", "size": 5, "rights": "own"}
        self.assertEqual(self.c.post("/api/studio/uploads", json=body, headers={"Origin": "https://evil.example"}).status_code, 403)
        self.assertEqual(self.c.post("/api/studio/uploads", json=body, headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
        self.assertEqual(self.c.post("/api/studio/uploads", json=body, headers={"Origin": BASE}).status_code, 201)

    def test_brand_without_facts_needs_a_promise(self):
        r = self.c.post("/api/studio/projects", json={"name": "L", "brand_id": "custom", "brand_name": "Nobody Said Yet", "brief": {}})
        self.assertEqual(r.status_code, 422)
        self.assertIn("will not invent", r.json()["detail"])

    def test_saved_brand_is_checked_and_used(self):
        url = "/api/studio/brands"
        kit = {"name": "Kora", "font": "archivo", "palette": {"ink": "#111111", "paper": "#ffffff", "muted": "#555555", "accent": "#8a2be2"}, "promise": "Kora keeps recipes in order",
               "banned": ["best ever"], "facts": [{"say": "Recipes print on one page.", "source": "Kora help page"}]}
        made = self.c.post(url, json={"kit": kit})
        self.assertEqual(made.status_code, 201, made.text)
        bid = made.json()["id"]
        for bad, why in (({"facts": [{"say": "It is fast."}]}, "shown to be true"), ({"palette": kit["palette"] | {"paper": "#222222"}}, "too close"),
                         ({"tagline": "The best ever"}, "do-not-say"), ({"logo": {"width": 1, "strokes": [{"color": "url(x)", "ops": []}]}}, "logo")):
            r = self.c.post(url, json={"kit": kit | bad})
            self.assertEqual(r.status_code, 422, r.text)
            self.assertIn(why, r.json()["detail"])
        p = self.c.post("/api/studio/projects", json={"name": "K", "brand_id": bid, "brief": {}}).json()
        self.assertEqual((p["doc"]["brand"]["name"], p["doc"]["brand"]["logo"]), ("Kora", None))
        self.assertIn("Recipes print on one page.", [s["line"] for s in p["doc"]["shots"]])
        self.assertEqual(self.c.put(f"{url}/{bid}", json={"kit": kit | {"name": "Kora Two"}, "base": 1}).status_code, 200)
        self.assertEqual(self.c.put(f"{url}/{bid}", json={"kit": kit, "base": 1}).status_code, 409)
        self.assertEqual(self.c.get(f"/api/studio/projects/{p['id']}").json()["doc"]["brand"]["name"], "Kora")
        self.assertEqual(self.c.put(f"{url}/popmiles", json={"kit": kit, "base": 1}).status_code, 422)
        self.c.post(f"{url}/{bid}/archive")
        self.assertEqual(self.c.post("/api/studio/projects", json={"name": "K", "brand_id": bid, "brief": {}}).status_code, 404)

    def test_a_picture_logo_is_cleaned_and_drawn(self):
        import io

        import skia
        from PIL import Image
        from grounded.production import scenes, gfx as g
        from types import SimpleNamespace

        def png(colour, **kw):
            out = io.BytesIO()
            Image.new("RGBA", (900, 300), colour).save(out, "PNG", **kw)
            return out.getvalue()
        from PIL.PngImagePlugin import PngInfo
        note = PngInfo()
        note.add_text("Author", "a private name")
        url = "/api/studio/brands"
        self.assertIn(b"a private name", png("#8a2be2", pnginfo=note))
        logo = self.c.post(url + "/logo", content=png("#8a2be2", pnginfo=note)).json()
        import base64
        self.assertNotIn(b"private", base64.b64decode(logo["png"]))
        self.assertEqual(self.c.post(url + "/logo", content=b"<svg onload=x>").status_code, 422)
        kit = {"name": "Kora", "font": "archivo", "palette": {"ink": "#111111", "paper": "#ffffff", "muted": "#555555", "accent": "#8a2be2"},
               "promise": "Kora keeps recipes in order", "facts": [{"say": "Recipes print on one page.", "source": "Kora help page"}]}
        pale = self.c.post(url + "/logo", content=png("#fdfdfd")).json()
        self.assertIn("disappear", self.c.post(url, json={"kit": kit | {"logo": pale}}).json()["detail"])
        for bad in ({"png": "https://example.com/a.png"}, {"png": "iVBORw0KGgoAAAA"}):
            self.assertEqual(self.c.post(url, json={"kit": kit | {"logo": bad}}).status_code, 422)
        bid = self.c.post(url, json={"kit": kit | {"logo": logo}}).json()["id"]
        made = self.c.post("/api/studio/projects", json={"name": "K", "brand_id": bid, "brief": {}})
        self.assertEqual(made.status_code, 201, made.text)
        doc = made.json()["doc"]
        self.assertEqual(doc["brand"]["logo"], logo)
        surface = skia.Surface(200, 200)
        surface.getCanvas().clear(g.color("#ffffff"))
        scenes.draw_logo(SimpleNamespace(c=surface.getCanvas(), brand=doc["brand"]), 100, 100, 100)
        px = surface.makeImageSnapshot().toarray(colorType=skia.kRGBA_8888_ColorType)
        self.assertEqual([tuple(px[100, 100][:3]), tuple(px[60, 100][:3])], [(0x8a, 0x2b, 0xe2), (255, 255, 255)])  # wide stays wide

    def test_make_edit_export_and_download(self):
        p = self.make()
        url = f"/api/studio/projects/{p['id']}"
        doc = copy.deepcopy(p["doc"])
        doc["shots"] = [doc["shots"][0], doc["shots"][-1]]
        saved = self.c.put(url, json={"doc": doc, "base": 1, "note": "Shorter"})
        self.assertEqual(saved.json()["revision"], 2)
        self.assertEqual(self.c.put(url, json={"doc": doc, "base": 1}).status_code, 409)
        still = self.c.post("/api/studio/frame", json={"doc": doc, "shot_id": doc["shots"][0]["id"], "t": 1})
        self.assertEqual((still.status_code, still.content[:2]), (200, b"\xff\xd8"))
        job = self.finish(self.c.post(f"{url}/render", json={"quality": "draft"}).json())
        ex = f"/api/studio/exports/{job['export_id']}"
        part = self.c.get(f"{ex}/video.mp4", headers={"Range": "bytes=0-99"})
        self.assertEqual((part.status_code, len(part.content)), (206, 100))
        self.assertEqual(self.c.get(f"{ex}/../../studio.db").status_code, 404)
        names = zipfile.ZipFile(io.BytesIO(self.c.get(f"{ex}/kit.zip").content)).namelist()
        self.assertEqual(len(names), 7)
        doc["shots"][0]["line"] = "Something new to say."
        plan = self.c.post(f"{url}/preflight", json={"doc": doc, "quality": "draft"}).json()
        self.assertEqual((plan["render"], plan["reuse"], plan["est_cost_usd"]), (1, 1, 0))
        back = self.c.post(f"{url}/restore", json={"revision": 1, "base": 2}).json()
        self.assertEqual((back["revision"], len(back["doc"]["shots"])), (3, len(p["doc"]["shots"])))
        twin = self.c.post(f"{url}/duplicate").json()
        self.assertNotEqual(twin["id"], p["id"])
        self.c.post(f"{url}/archive")
        home = self.c.get("/api/studio/home").json()
        self.assertEqual(([x["id"] for x in home["projects"]], [x["id"] for x in home["archived"]]), ([twin["id"]], [p["id"]]))
        self.assertEqual(self.c.delete(url).status_code, 200)
        self.assertEqual(self.c.get(f"{ex}/video.mp4").status_code, 404)


if __name__ == "__main__":
    unittest.main()
