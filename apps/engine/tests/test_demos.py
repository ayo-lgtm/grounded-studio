"""The demonstration projects, the chart scene, and that a new brand starts empty."""
import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path

READY = bool(shutil.which("ffmpeg") and importlib.util.find_spec("skia"))
if READY:
    from grounded.production import brands, demos, document, pipeline
    from grounded.production.store import Store


@unittest.skipUnless(READY, "needs ffmpeg and skia-python")
class DemoTest(unittest.TestCase):
    def test_a_new_brand_inherits_nothing(self):
        kit = brands.custom("Somebody New")
        self.assertIsNone(kit["logo"])
        self.assertEqual(kit["facts"], [])
        for field in ("tagline", "descriptor", "promise", "offer", "disclaimer", "message", "pain", "assumes", "reality", "audience"):
            self.assertEqual(kit[field], "", field)
        words = str(kit).lower()
        for other in brands.KITS.values():
            self.assertNotIn(other["name"].lower(), words)

    def test_a_chart_needs_figures_and_a_source(self):
        doc = demos.briefing()
        chart = next(s for s in doc["shots"] if s["scene"]["type"] == "chart")
        for broken in ({"text": ""}, {"bars": []}, {"bars": [{"label": "x", "value": -1}]}, {"bars": [{"label": "x", "value": float("nan")}]}):
            keep = dict(chart["scene"])
            chart["scene"] = keep | broken
            with self.assertRaises(ValueError, msg=str(broken)):
                document.clean(doc)
            chart["scene"] = keep

    def test_demos_build_once_and_changing_one_line_redraws_one_shot(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            store = Store(Path(tmp))
            self.addCleanup(store.close)
            made = demos.build(store)
            self.assertEqual(demos.build(store), made)
            self.assertEqual({store.project(made[k])["doc"]["format"]["aspect"] for k in ("vertical", "square", "wide")}, {"9:16", "1:1", "16:9"})
            doc = store.project(made["caughtfirst"])["doc"]
            self.assertEqual([p for s in doc["shots"] for p in brands.claim_problems(s["line"], doc["brand"])], [])
            self.assertEqual(sum(bool(a["concept"]) for a in store.all("SELECT concept FROM assets WHERE name LIKE 'CaughtFirst%'")), 1)
            doc["voice"]["on"] = False

            def keys():
                return [pipeline.segment_job(store, doc, it, "9:16", "draft")["key"] for it in pipeline.timeline(store, doc)["items"]]
            before = keys()
            doc["shots"][3]["scene"]["trim_in"] = 7.0
            self.assertEqual([a == b for a, b in zip(before, keys())].count(False), 1)


if __name__ == "__main__":
    unittest.main()
