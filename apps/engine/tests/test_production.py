"""The local ad path: planning, editing, reuse, recovery, media checks. Rendering tests need ffmpeg and skia."""
import json
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

try:
    import importlib
    importlib.import_module("skia")
    import numpy as np
    READY = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
except ImportError:
    READY = False

if READY:
    from grounded.production import brands, document, pipeline, planner, samples, store, verify, voice


def fake_speak(lines, voice_id, rate, pronounce, cache):
    """A quiet, deterministic stand-in so tests do not depend on a voice being installed."""
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    out = []
    for line in lines:
        key = voice.key_for(line, "test", rate, pronounce)
        secs = round(0.25 * len(line.split()) + 0.1, 3)
        wav = cache / f"{key}.wav"
        made = not wav.is_file()
        if made:
            t = np.arange(int(secs * voice.RATE)) / voice.RATE
            voice.write_wav(wav, (0.2 * np.sin(2 * np.pi * 180 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * t))).astype(np.float32))
        words = [{"word": w, "start": round(0.25 * i, 3), "end": round(0.25 * (i + 1), 3)} for i, w in enumerate(line.split())]
        out.append({"text": line, "duration": secs, "timing": "exact", "words": words, "key": key, "wav": str(wav), "reused": not made})
    return out


@unittest.skipUnless(READY, "needs ffmpeg and skia-python")
class ProductionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = store.Store(self.root)
        for p in (mock.patch.object(voice, "speak", fake_speak),
                  mock.patch.object(voice, "resolve", lambda v: {"id": "test", "label": "Test voice", "rights": "test only", "engine": "test"})):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.store.close)

    def ad(self, brand="popmiles", **brief):
        a = samples.install(self.store)
        full = {"channel": "instagram_reels", "duration": 12, "asset_id": a["screen"], "clip_id": a["clip"], "cta": "Start free", **brief}
        return document.clean(planner.new_ad("Test ad", full, brands.get(brand)))

    def render(self, doc, pid=None, note="edit"):
        p = self.store.save(pid, doc, self.store.project(pid)["revision"], note) if pid else self.store.create(doc)
        eid = pipeline.render(self.store, p["id"], p["revision"], "draft", doc["format"]["aspect"], lambda *a: None, threading.Event())
        row = self.store.one("SELECT * FROM exports WHERE id=?", eid)
        return p["id"], self.root / "exports" / row["dir"], json.loads(row["evidence"])

    # planning
    def test_three_openings_differ_in_argument_and_picture(self):
        hooks = self.ad()["hooks"]
        self.assertEqual(len({h["line"] for h in hooks}), 3)
        self.assertEqual(len({json.dumps(h["scene"], sort_keys=True) for h in hooks}), 3)

    def test_planned_claims_carry_sources_and_pass_brand_rules(self):
        for brand in ("popmiles", "caughtfirst"):
            doc = self.ad(brand)
            shown = [s for s in doc["shots"] if s["purpose"] == "Show"]
            self.assertTrue(shown and all(s["source"] for s in shown))
            self.assertEqual([p for s in doc["shots"] for p in brands.claim_problems(s["line"], doc["brand"])], [])

    def test_banned_and_numeric_claims_are_flagged(self):
        kit = brands.get("caughtfirst")
        self.assertTrue(brands.claim_problems("Certified and 99% accurate", kit))
        self.assertEqual(brands.claim_problems("Each finding shows its evidence.", kit), [])

    def test_document_rejects_unsafe_values(self):
        doc = self.ad()
        for path, bad in ((("shots", 0, "scene", "type"), "shell"), (("shots", 0, "hold"), 1e9), (("format", "fps"), 1000),
                          (("brand", "palette", "ink"), "red;x"), (("workspace",), "private"), (("shots", 0, "scene", "asset"), "../../etc/passwd")):
            raw = json.loads(json.dumps(doc))
            node = raw
            for k in path[:-1]:
                node = node[k]
            node[path[-1]] = bad
            with self.subTest(path=path), self.assertRaises(ValueError):
                document.clean(raw)

    # store
    def test_conflicting_save_is_refused_and_restore_works(self):
        doc = self.ad()
        p = self.store.create(doc)
        first = json.loads(json.dumps(doc))
        first["shots"][0]["line"] = "First window."
        self.store.save(p["id"], first, 1, "one")
        with self.assertRaises(store.Conflict):
            self.store.save(p["id"], doc, 1, "two")
        self.assertEqual(self.store.project(p["id"])["doc"]["shots"][0]["line"], "First window.")
        self.store.save(p["id"], self.store.version(p["id"], 1), 2, "restore")
        self.assertEqual(self.store.project(p["id"])["doc"], doc)

    def test_upload_resumes_and_refuses_fake_video(self):
        data = (samples.MEDIA / "screen.mp4").read_bytes()
        uid = self.store.begin_upload("..\\..\\clip.mp4", len(data), "own", "", False)
        self.store.append(uid, 0, data[:1000])
        with self.assertRaises(store.Conflict):
            self.store.append(uid, 0, data[:1000])
        self.store.append(uid, self.store.upload_status(uid)["received"], data[1000:])
        self.assertEqual(self.store.finish_upload(uid)["name"], "clip.mp4")
        uid = self.store.begin_upload("fake.mp4", 9, "own", "", False)
        self.store.append(uid, 0, b"not video")
        with self.assertRaises(store.BadMedia):
            self.store.finish_upload(uid)
        with self.assertRaises(store.BadMedia):
            self.store.begin_upload("x.mp4", 10, "", "", False)

    def test_private_asset_cannot_be_used(self):
        doc = self.ad()
        old = self.store.create(doc)
        with self.store.tx() as db:
            db.execute("UPDATE assets SET workspace='private'")
        doc["shots"] = [doc["shots"][0], doc["shots"][-1]]  # only the brief and an unused opening still mention it
        for attempt in (lambda: pipeline.preflight(self.store, doc, "draft"), lambda: self.store.create(doc),
                        lambda: pipeline.render(self.store, old["id"], 1, "draft", "9:16", lambda *a: None, threading.Event())):
            with self.assertRaises(PermissionError):
                attempt()

    def test_music_is_exactly_as_long_as_the_picture(self):
        from grounded.production import sound
        for frames in (31, 37, 41, 47, 53, 59):  # 30 fps lengths that do not land on a whole sample count in floating point
            self.assertEqual(len(sound.music(frames / 30, "steady")), round(frames / 30 * sound.RATE))
        self.assertEqual(len(sound.music(10.2, "steady")), 489600)

    # rendering
    def test_edit_rerenders_only_the_changed_shot(self):
        doc = self.ad()
        doc["shots"] = [doc["shots"][0], doc["shots"][2], doc["shots"][-1]]
        pid, folder, ev = self.render(doc)
        self.assertTrue(ev["qa"]["ok"], ev["qa"])
        self.assertEqual([c["name"] for c in ev["qa"]["checks"] if not c["ok"]], [])  # no warnings either, so frame one is not blank
        self.assertEqual([s["reused"] for s in ev["segments"]], [False] * 3)
        for name in ("video.mp4", "captions.srt", "captions.vtt", "thumbnail.jpg", "copy.txt", "rights.json", "project.json"):
            self.assertGreater((folder / name).stat().st_size, 20, name)
        doc["shots"][1]["line"] = "A new line here."
        pf = pipeline.preflight(self.store, doc, "draft")
        self.assertEqual([s["reuse"] for s in pf["shots"]], [True, False, True])
        _, _, ev2 = self.render(doc, pid)
        self.assertEqual([s["reused"] for s in ev2["segments"]], [True, False, True])
        self.assertEqual([ev["segments"][i]["key"] == ev2["segments"][i]["key"] for i in range(3)], [True, False, True])
        planner.set_hook(doc, "h_human")
        self.assertEqual(pipeline.preflight(self.store, doc, "draft")["render"], 1)
        rights = json.loads((folder / "rights.json").read_text(encoding="utf-8"))
        self.assertTrue(any(i["concept"] for i in rights["items"] if i["kind"] == "Footage"))

    def test_an_ad_that_hides_its_message_is_flagged(self):
        """The owner's verdict on 2027-01-01: an ad full of props got no message across."""
        doc = self.ad()
        kit = brands.get("popmiles")
        doc["brief"]["message"] = kit["message"]
        good = pipeline.message_problems(doc, pipeline.timeline(self.store, doc))
        self.assertEqual(good, [])
        for s, line in zip(doc["shots"][:-1], ("You own a chair.", "And a bag of rice.", "The rice goes on the chair.", "Then the rice goes in the pot.", "Yes, you can cook it.", "It is rice.")):
            s.update(line=line, scene={"type": "objects", "objects": ["rice"]})
        found = " ".join(pipeline.message_problems(doc, pipeline.timeline(self.store, doc)))
        self.assertIn("not clear in the first", found)
        self.assertIn("remember the props", found)
        for field in ("message", "promise"):
            doc["brief"].pop(field, None)
            doc["brand"][field] = ""
        self.assertIn("no main message", pipeline.message_problems(doc, pipeline.timeline(self.store, doc))[0])

    def test_changing_the_opening_takes_its_reply_with_it(self):
        doc = document.clean(planner.new_ad("x", {"channel": "instagram_reels"}, brands.get("caughtfirst")))
        rest = [s["id"] for s in doc["shots"][2:]]
        self.assertEqual(doc["shots"][1]["purpose"], "Turn")
        planner.set_hook(doc, "h_human")
        self.assertEqual([s["id"] for s in doc["shots"][1:]], rest)
        planner.set_hook(doc, "h_tension")
        self.assertEqual((doc["shots"][1]["purpose"], [s["id"] for s in doc["shots"][2:]]), ("Turn", rest))
        doc["shots"][1]["line"] = "My own words."
        planner.set_hook(doc, "h_human")
        self.assertEqual(doc["shots"][1]["line"], "My own words.")

    def test_a_person_talking_with_the_app_beside_them(self):
        """The ad study, 2027-01-02: keep the face, float the app, label an AI-made person, and ask for something."""
        from grounded.production import document, gfx as g, planner, scenes, segment
        doc = planner.new_ad("Talk", {"product": "Popmiles"}, brands.get("popmiles"))
        self.assertTrue(planner.ASK.search(doc["shots"][-1]["line"]))
        self.assertFalse(planner.ASK.search("Popmiles. Your pace. Your promise. Free to start."))
        self.assertNotIn("notice", document.clean(doc))  # projects saved before labels stay the same
        shot = doc["shots"][0]
        shot["layers"] = [{"id": "lay_app", "kind": "screen", "asset": "ast_app", "x": .74, "y": .36, "size": .4}]
        self.assertEqual(pipeline.shot_assets(document.clean(doc)["shots"][0]), ["ast_app"])
        for bad in ({"id": "b", "kind": "screen"}, {"id": "b", "kind": "text", "asset": "ast_app"}, {"id": "b", "kind": "screen", "asset": "ast_app"}):
            broken = json.loads(json.dumps(doc))
            broken["shots"][0]["layers"].append(bad)
            with self.assertRaises(ValueError):
                document.clean(broken)

        class Green:
            scale = 1.0
            aspect = staticmethod(lambda key: 0.5)
            is_concept = staticmethod(lambda key: False)

            def frame(self, key, t, w, h, focus=None, closer=1.0):
                surface, _ = g.canvas(int(w), int(h))
                surface.getCanvas().clear(g.color("#00ff00"))
                return surface.makeImageSnapshot()
        surface, pixels = g.canvas(1080, 1920)
        job = {"scene": {"type": "kinetic", "tone": "light"}, "layers": shot["layers"], "words": [], "duration": 3, "aspect": "9:16", "captions": {"on": True},
               "brand": brands.get("popmiles"), "notice": "AI-generated person"}
        with surface as c:
            segment.draw_frame(c, job, 1.5, Green())
        self.assertEqual(list(pixels[int(1920 * .36), int(1080 * .74), :3]), [0, 255, 0])
        self.assertLess(int(pixels[300, 400:680, :3].min()), 60)  # the dark label, inside the area apps leave clear

    def test_an_ai_made_person_is_labelled_and_claims_nothing(self):
        from types import SimpleNamespace
        from grounded.production import planner
        store = SimpleNamespace(asset=lambda a: {"rights": "synthetic", "name": "Talking shot", "rights_note": "AI-generated person"})
        doc = planner.new_ad("Talk", {"product": "Popmiles"}, brands.get("popmiles"))
        self.assertEqual(pipeline.person_problems(store, doc), [])
        doc["shots"][0].update(scene={"type": "footage", "asset": "ast_her"}, line="I use it every day.")
        found = " ".join(p["text"] for p in pipeline.person_problems(store, doc))
        self.assertIn("Add the label", found)
        self.assertIn("cannot speak from experience", found)
        doc["notice"], doc["shots"][0]["line"] = "AI-generated person", "Stop doing workouts that were made for somebody else."
        self.assertEqual(pipeline.person_problems(store, doc), [])

    def test_logo_and_end_card_leave_the_caption_band_empty(self):
        """Seen 2027-01-01: captions covered the button on the end card."""
        from grounded.production import gfx as g, scenes
        words = [{"word": w, "start": i * .2, "end": i * .2 + .2} for i, w in enumerate("Words that are not on the card at all".split())]
        brand = {**brands.get("popmiles"), "logo": None}
        for scene in ({"type": "reveal", "text": "Workouts and meals that fit the day you have"},
                      {"type": "endcard", "headline": "Your plan, not someone else's at all.", "cta": "Free to start", "disclaimer": ""}):
            surface, pixels = g.canvas(1080, 1920)
            with surface as c:
                scenes.SCENES[scene["type"]](scenes.Frame(c, 1080, 1920, 2.5, 3, brand, words, None), scene)
            band = pixels[int(1920 * .55):int(1920 * .62), 300:780, :3].astype(int)
            self.assertLess(band.std(), 12, scene["type"])

    def test_every_shape_passes_inspection(self):
        doc = self.ad()
        doc["shots"] = [doc["shots"][-1]]
        doc["shots"][0]["hold"] = 1.0
        for aspect in ("1:1", "4:5", "16:9"):
            with self.subTest(aspect=aspect):
                doc["format"]["aspect"] = aspect
                self.assertTrue(self.render(doc)[2]["qa"]["ok"])

    def test_interrupted_job_resumes_and_keeps_finished_shots(self):
        doc = self.ad()
        doc["shots"] = [doc["shots"][0], doc["shots"][-1]]
        pid, _, _ = self.render(doc)
        with self.store.tx() as db:
            db.execute("INSERT INTO jobs(id,project_id,revision,quality,aspect,state,attempts,created,updated) VALUES('job_a',?,1,'draft','9:16','running',1,1,1)", (pid,))
            db.execute("INSERT INTO jobs(id,project_id,revision,quality,aspect,state,attempts,created,updated) VALUES('job_b',?,1,'draft','9:16','running',2,2,2)", (pid,))
        runner = pipeline.Runner(self.store)
        self.addCleanup(runner.close)
        self.assertEqual(runner.job("job_b")["state"], "failed")
        end = time.time() + 60
        while runner.job("job_a")["state"] not in ("completed", "failed") and time.time() < end:
            time.sleep(0.1)
        job = runner.job("job_a")
        self.assertEqual(job["state"], "completed", job["error"])
        ev = json.loads(self.store.one("SELECT evidence FROM exports WHERE id=?", job["export_id"])["evidence"])
        self.assertTrue(all(s["reused"] for s in ev["segments"]))

    def test_cancel_leaves_no_partial_files(self):
        doc = self.ad()
        p = self.store.create(doc)
        runner = pipeline.Runner(self.store)
        self.addCleanup(runner.close)
        job = runner.submit(p["id"], 1, "draft", "9:16")
        self.assertEqual(runner.submit(p["id"], 1, "draft", "9:16")["id"], job["id"])
        end = time.time() + 30
        while "Drawing" not in runner.job(job["id"])["detail"] and time.time() < end:
            time.sleep(0.05)
        runner.cancel(job["id"])
        while runner.job(job["id"])["state"] == "running" and time.time() < end:
            time.sleep(0.05)
        self.assertEqual(runner.job(job["id"])["state"], "canceled")
        self.assertEqual(list((self.root / "exports").iterdir()), [])
        self.assertEqual(list((self.root / "segments").glob("*.json")), [])

    def test_failure_is_reported_in_words_and_exports_nothing(self):
        doc = self.ad()
        p = self.store.create(doc)
        for f in (self.root / "assets").glob("*.media"):
            f.write_bytes(b"damaged")
        with self.assertRaisesRegex(RuntimeError, "A shot could not be drawn"):
            pipeline.render(self.store, p["id"], 1, "draft", "9:16", lambda *a: None, threading.Event())
        self.assertEqual(list((self.root / "exports").iterdir()), [])

    def test_little_memory_draws_one_shot_at_a_time(self):
        for free, most in ((90, 1), (1500, 2), (64000, pipeline.WORKERS), (None, pipeline.WORKERS)):
            with mock.patch.object(pipeline, "free_mb", lambda f=free: f):
                self.assertEqual(pipeline.workers(), min(most, pipeline.WORKERS))
        self.assertGreater(pipeline.free_mb() or 1, 0)

    def test_a_lost_encoder_is_tried_once_more_then_explained(self):
        doc = self.ad()
        doc["shots"] = doc["shots"][-1:]
        p = self.store.create(document.clean(doc))
        calls = []
        real = pipeline.subprocess.Popen

        def dying(cmd, *a, **kw):
            if "grounded.production.segment" in cmd:
                calls.append(1)
                cmd = [cmd[0], "-c", "raise OSError(22, 'Invalid argument')"]
            return real(cmd, *a, **kw)
        with mock.patch.object(pipeline.subprocess, "Popen", dying), self.assertRaisesRegex(RuntimeError, "ran out of memory"):
            pipeline.render(self.store, p["id"], 1, "draft", "9:16", lambda *a: None, threading.Event())
        self.assertEqual(len(calls), 2)
        self.assertEqual(list((self.root / "exports").iterdir()), [])

    def test_inspection_catches_a_bad_file(self):
        bad = self.root / "bad.mp4"
        import subprocess
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=540x960:r=30:d=2", "-pix_fmt", "yuv420p", str(bad)], check=True)
        qa = verify.inspect(bad, width=540, height=960, duration=2, audio=True)
        self.assertFalse(qa["ok"])
        self.assertIn("No black gaps", [c["name"] for c in qa["checks"] if not c["ok"]])

    # layers, caption timing, footage sound
    def test_layers_move_hide_and_change_only_their_shot(self):
        import skia
        from grounded.production import gfx, layers, segment
        doc = self.ad()
        before = pipeline.preflight(self.store, doc, "draft")
        shot = next(s for s in doc["shots"] if s["scene"]["type"] == "screen")
        shot["layers"] = [{"id": "lay_hide", "kind": "blur", "x": 0.5, "y": 0.5, "size": 0.8, "height": 0.3},
                          {"id": "lay_text", "kind": "text", "text": "Hello", "start": 0.5, "x": 0.2, "keys": [{"at": 1.5, "x": 0.8}]}]
        doc = document.clean(doc)
        after = pipeline.preflight(self.store, doc, "draft")
        changed = [b["id"] for a, b in zip(before["shots"], after["shots"]) if a["key"] != b["key"]]
        self.assertEqual(changed, [shot["id"]])
        text = next(s for s in doc["shots"] if s["id"] == shot["id"])["layers"][1]
        self.assertAlmostEqual(layers.state(text, 0.5)["x"], 0.2)
        self.assertTrue(0.2 < layers.state(text, 1.0)["x"] < 0.8)
        self.assertAlmostEqual(layers.state(text, 9)["x"], 0.8)
        # a blur hides what is under it from its very first frame
        from grounded.production import scenes
        surface, px = gfx.canvas(540, 960)
        with surface as c:
            c.clear(gfx.color("#ffffff"))
            for x in range(0, 540, 12):
                c.drawRect(skia.Rect.MakeXYWH(x, 0, 6, 960), gfx.fill("#000000"))
            f = scenes.Frame(c, 540, 960, 0.0, 3, doc["brand"], [], None)
            layers.draw(f, [{"id": "lay_hide", "kind": "blur", "size": 0.8, "height": 0.3}], None)
        self.assertGreater(px[100:200, 100:440, 0].std(), 100)
        self.assertLess(px[400:560, 120:420, 0].std(), 8)
        self.assertTrue(segment.SIZES)
        # a drawn triangle hides inside its edge and nowhere else
        surface, px = gfx.canvas(400, 400)
        with surface as c:
            c.clear(gfx.color("#ffffff"))
            for x in range(0, 400, 12):
                c.drawRect(skia.Rect.MakeXYWH(x, 0, 6, 400), gfx.fill("#000000"))
            f = scenes.Frame(c, 400, 400, 0.0, 3, doc["brand"], [], None)
            layers.draw(f, [{"id": "lay_hide", "kind": "blur", "size": 0.8, "height": 0.8, "shape": "free", "points": [(-0.5, 0.5), (0.5, 0.5), (-0.5, -0.5)]}], None)
        self.assertLess(px[290:340, 70:160, 0].std(), 12)
        self.assertGreater(px[60:110, 260:340, 0].std(), 100)

    def test_shortening_a_shot_moves_everything_after_it(self):
        doc = self.ad()
        doc["shots"][1]["hold"] = 9
        long = pipeline.timeline(self.store, document.clean(doc))["items"]
        doc["shots"][1]["hold"] = 1
        short = pipeline.timeline(self.store, document.clean(doc))["items"]
        gap = long[1]["duration"] - short[1]["duration"]
        self.assertGreater(gap, 1)
        for a, b in zip(long[2:], short[2:]):
            self.assertAlmostEqual(a["start"] - b["start"], gap, places=3)
            self.assertAlmostEqual(a["duration"], b["duration"], places=3)

    def test_layer_rules(self):
        for bad in ({"kind": "script"}, {"kind": "text", "start": 2, "end": 1}, {"kind": "text", "keys": [{"at": 2}, {"at": 1}]},
                    {"kind": "text", "color": "red;x"}, {"kind": "text", "x": float("nan")}, {"kind": "blur", "shape": "free", "points": [(0, 0), (0.1, 0.1)]},
                    {"kind": "text", "shape": "oval"}, {"kind": "blur", "shape": "free", "points": [(0, 0), (9, 0), (0, 0.1)]}):
            doc = self.ad()
            doc["shots"][0]["layers"] = [{"id": "lay_1", **bad}]
            with self.assertRaises(ValueError, msg=str(bad)):
                document.clean(doc)

    def test_hand_timed_captions_apply_until_the_line_changes(self):
        doc = self.ad()
        info = pipeline.preflight(self.store, doc, "draft")["shots"][0]
        words = [dict(w) for w in info["words"]]
        words[0]["word"] = "Fixed"
        doc["shots"][0]["cues"] = {"take": info["take"], "words": words}
        doc = document.clean(doc)
        now = pipeline.preflight(self.store, doc, "draft")
        self.assertEqual((now["shots"][0]["timing"], now["shots"][0]["words"][0]["word"]), ("yours", "Fixed"))
        doc["shots"][0]["line"] = "A different line entirely."
        now = pipeline.preflight(self.store, doc, "draft")
        self.assertEqual(now["shots"][0]["words"][0]["word"], "A")
        self.assertTrue(any("caption timing" in w["text"] for w in now["warnings"]))

    def test_footage_that_stops_being_read_is_an_error_not_a_frozen_picture(self):
        """Seen 2027-01-01 on a computer short of memory: the person froze and the file passed inspection."""
        from unittest import mock
        from grounded.production import segment
        whole = bytes(40 * 40 * 4)
        for code in (0, 1):
            proc = mock.Mock()
            proc.stdout.read.side_effect = [whole, b""]
            proc.wait.return_value = code
            media = segment.Media({"a": {"path": "x", "width": 40, "height": 40}}, 30)
            with mock.patch.object(segment.subprocess, "Popen", return_value=proc):
                media.frame("a", 0.0, 40, 40)
                if code:
                    with self.assertRaisesRegex(RuntimeError, "partway"):
                        media.frame("a", 0.5, 40, 40)
                else:
                    media.frame("a", 0.5, 40, 40)  # a clip that simply ended holds its last picture

    def test_footage_sound_is_mixed_without_redrawing(self):
        import subprocess
        from grounded.production import sound
        src = self.root / "tone.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=320x240:r=30:d=4", "-f", "lavfi", "-i", "sine=440:d=4", "-shortest", "-pix_fmt", "yuv420p", str(src)], check=True)
        data = sound.clip(str(src), 0.5, 2.0, 1.5)
        self.assertAlmostEqual(len(data) / sound.RATE, 1.5, delta=0.05)
        sound.mix(3.0, [], [], "", -12, 1, self.root / "m.wav", [(1.0, data, 0.5)])
        mono = self.root / "mono.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.root / "m.wav"), "-ac", "1", "-ar", str(voice.RATE), "-c:a", "pcm_s16le", str(mono)], check=True)
        out = voice.read_wav(mono)
        rate = len(out) / 3.0
        self.assertLess(abs(out[:int(0.8 * rate)]).max(), 0.01)
        self.assertGreater(abs(out[int(1.2 * rate):int(2.2 * rate)]).max(), 0.05)
        doc = self.ad()
        a = pipeline.preflight(self.store, doc, "draft")
        next(s for s in doc["shots"] if s["scene"].get("asset"))["scene"]["volume"] = 0.5
        b = pipeline.preflight(self.store, document.clean(doc), "draft")
        self.assertEqual([x["key"] for x in a["shots"]], [x["key"] for x in b["shots"]])
        self.assertNotEqual(a["mix"], b["mix"])


if __name__ == "__main__":
    unittest.main()
