"""Observations for the founder dashboard. Calls the real studio with synthetic footage and a test voice.

Usage: python quality/tests/probe_studio.py   (prints every case as one JSON object)
"""
import contextlib
import json
import sys
import tempfile
import threading
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "apps/engine"), str(ROOT)]

from apps.engine.tests.test_production import fake_speak  # noqa: E402
from grounded.production import brands, document, pipeline, planner, samples, store, voice  # noqa: E402


def main() -> dict:
    seen = {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, \
            mock.patch.object(voice, "speak", fake_speak), \
            mock.patch.object(voice, "resolve", lambda v: {"id": "test", "label": "Test voice", "rights": "test only", "engine": "test"}):
        s = store.Store(Path(tmp))
        ids = samples.install(s)
        doc = document.clean(planner.new_ad("Probe", {"channel": "instagram_reels", "duration": 8, "asset_id": ids["screen"], "cta": "Start free"}, brands.get("popmiles")))
        seen["different openings offered"] = len({h["line"] for h in doc["hooks"]})
        doc["shots"] = [doc["shots"][0], doc["shots"][-1]]
        p = s.create(doc)
        eid = pipeline.render(s, p["id"], 1, "draft", "9:16", lambda *a: None, threading.Event())
        ev = json.loads(s.one("SELECT evidence FROM exports WHERE id=?", eid)["evidence"])
        seen["finished file passes inspection"] = ev["qa"]["ok"]
        edited = json.loads(json.dumps(doc))
        edited["shots"][0]["line"] = "A different first line."
        seen["shots redrawn after one line changes"] = pipeline.preflight(s, edited, "draft")["render"]
        s.save(p["id"], edited, 1, "first window")
        try:
            s.save(p["id"], doc, 1, "second window")
            seen["older window can overwrite newer work"] = True
        except store.Conflict:
            seen["older window can overwrite newer work"] = False
        with s.tx() as db:
            db.execute("UPDATE assets SET workspace='private'")
        try:
            pipeline.preflight(s, doc, "draft")
            seen["private footage accepted"] = True
        except PermissionError:
            seen["private footage accepted"] = False
        s.close()
    return seen


if __name__ == "__main__":
    with contextlib.redirect_stdout(sys.stderr):
        out = main()
    print(json.dumps(out))
