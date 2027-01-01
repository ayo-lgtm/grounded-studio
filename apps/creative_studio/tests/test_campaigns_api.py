"""The campaign screens' server side: plan, post, approve exactly what is shown, kit, results. Nothing is published."""
import importlib.util
import io
import shutil
import tempfile
import types
import unittest
import zipfile
from datetime import date, timedelta
from pathlib import Path

READY = bool(shutil.which("ffmpeg") and importlib.util.find_spec("skia"))
if READY:
    from fastapi.testclient import TestClient

    from apps.creative_studio.server import create_app
    from apps.engine.tests.test_campaigns import Base
    from grounded.production.store import Store


@unittest.skipUnless(READY, "needs ffmpeg and skia-python")
class CampaignsApiTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.web = self.enterContext(TestClient(create_app(root / "old", studio_dir=root / "studio"), base_url="http://127.0.0.1"))
        store = Store(root / "studio")
        self.addCleanup(store.close)
        self.export = lambda **kw: Base.export(types.SimpleNamespace(store=store), **kw)
        self.start = date.today() + timedelta(days=2)
        doc = {"name": "API campaign", "goal": "traffic", "platforms": ["instagram_reels", "x"], "starts": date.today().isoformat(), "cta": "Start free",
               "ends": (self.start + timedelta(days=20)).isoformat(), "timezone": "America/Chicago", "landing_page": "https://example.com/start"}
        self.cid = self.ask("POST", "/campaigns", 201, doc=doc, brand_id="popmiles")["id"]

    def ask(self, method, path, want=200, **body):
        r = self.web.request(method, "/api/studio" + path, json=body or None)
        self.assertEqual(r.status_code, want, r.text)
        return r.json()

    def ready(self):
        eid = self.export()
        # the page lists exports of real projects; the post itself only needs the finished file
        p = self.ask("POST", f"/campaigns/{self.cid}/posts", 201, variant_id="a-control", preset_id="instagram_reels", export_id=eid)
        doc = p["doc"] | {"account": {"handle": "@test"}, "when": {"local": f"{self.start}T20:00", "timezone": "America/Chicago"}}
        return self.ask("PUT", f"/posts/{p['id']}", doc=doc, base=p["revision"])

    def test_approval_covers_what_was_shown_and_a_change_withdraws_it(self):
        p = self.ready()
        self.assertTrue(p["check"]["ready"], p["check"])
        sheet = self.ask("POST", f"/posts/{p['id']}/ask")
        self.assertEqual(self.ask("GET", "/campaigns")["waiting"][0]["id"], p["id"])
        say = {"fingerprint": sheet["fingerprint"], "approver": "Tester"}
        self.assertIn("Confirm", self.ask("POST", f"/posts/{p['id']}/approve", 422, **say, confirmed=["account"])["detail"])
        self.ask("POST", f"/posts/{p['id']}/approve", 409, **(say | {"fingerprint": "0" * 64}), confirmed=sheet["confirm"])
        self.assertEqual(self.ask("POST", f"/posts/{p['id']}/approve", **say, confirmed=sheet["confirm"])["state"], "approved")
        self.ask("DELETE", f"/posts/{p['id']}", 409)
        name = self.ask("POST", "/kits", 201, posts=[p["id"]])["name"]
        self.assertTrue(name.startswith(str(self.start)), name)  # the local date, though it is already the next day in UTC
        z = zipfile.ZipFile(io.BytesIO(self.web.get(f"/api/studio/kits/{name}").content))
        self.assertTrue(any(n.endswith("video.mp4") for n in z.namelist()))
        now = self.ask("GET", f"/posts/{p['id']}")
        self.assertEqual(self.ask("PUT", f"/posts/{p['id']}", doc=now["doc"] | {"caption": "Different words"}, base=now["revision"])["state"], "draft")
        self.assertTrue(self.ask("POST", "/kits", 201, posts=[p["id"]])["name"].startswith("DRAFT"))

    def test_plan_calendar_project_results_and_drafts(self):
        p = self.ready()
        c = self.ask("GET", f"/campaigns/{self.cid}")
        self.assertEqual((len(c["plan"]["variants"]), len(c["posts"])), (4, 1))
        made = self.ask("POST", f"/campaigns/{self.cid}/projects", 201, variant_id="d-short", preset_id="instagram_reels")
        self.assertEqual(self.ask("GET", f"/campaigns/{self.cid}")["projects"][0]["project_id"], made["id"])
        days = self.ask("GET", f"/calendar?start={date.today()}&end={self.start}&timezone=America/Chicago")["days"]
        self.assertEqual((days[0]["posts"][0]["id"], days[0]["posts"][0]["time"]), (p["id"], "20:00"))
        csv = f"Post ID,Date,Views,Clicks\n{p['id']},{self.start},1000,\n".encode()
        r = self.web.post(f"/api/studio/campaigns/{self.cid}/results?platform=instagram", content=csv)
        self.assertEqual((r.status_code, r.json()["added"]), (200, 1), r.text)
        got = self.ask("GET", f"/campaigns/{self.cid}/results")
        metrics = got["summary"]["groups"][0]["metrics"]
        self.assertEqual((metrics["views"]["value"], metrics["clicks"]["kind"], got["next"]["enough"]), (1000, "missing", False))
        gone = self.ask("POST", f"/campaigns/{self.cid}/posts", 201, variant_id="a-control", preset_id="x")["id"]
        self.ask("DELETE", f"/posts/{gone}")
        self.ask("GET", f"/posts/{gone}", 404)
        self.ask("GET", "/kits/..%2Fstudio.db", 404)
        self.assertFalse(self.ask("GET", "/meta")["live"])

    def test_plain_refusals(self):
        self.ask("PUT", f"/campaigns/{self.cid}", 409, doc=self.ask("GET", f"/campaigns/{self.cid}")["doc"], base=99)
        self.ask("PUT", "/presets/instagram_reels/duration_max", 422, value=90, source="https://example.com", checked=str(date.today()))
        self.ask("GET", f"/calendar?start={date.today()}&end={self.start}&timezone=Nowhere/None", 422)


if __name__ == "__main__":
    unittest.main()
