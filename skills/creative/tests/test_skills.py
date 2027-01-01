"""What each skill does with awkward input. The happy path of every skill is its released sample."""
import unittest

from skills.creative import library as L

LIB = L.Library()


def ad():
    return LIB.sample("claim-check")["input"]["doc"]


def run(sid, **payload):
    return LIB.run(sid, payload)


class WritingTest(unittest.TestCase):
    def test_edit_request_from_the_brief(self):
        r = run("edit-request", doc=ad(), request="make the opening faster, retain the voice and replace scene three")
        self.assertEqual(r["output"]["keep"], ["voice"])
        self.assertEqual([c["shot"] for c in r["output"]["choices"]], ["shot_3"])
        self.assertEqual({c["shot"] for c in r["changes"]}, {"shot_1"})
        self.assertEqual(r["output"]["not_understood"], [])
        new = L.apply(ad(), r["changes"])["doc"]
        self.assertEqual(new["shots"][1:], L.document.clean(ad())["shots"][1:])
        self.assertEqual(new["voice"], ad()["voice"])

    def test_edit_request_hands_back_what_it_does_not_know(self):
        r = run("edit-request", doc=ad(), request="Turn off the captions, add a dragon, quieter music and shorten scene 40 faster")
        self.assertEqual(r["output"]["not_understood"], ["add a dragon"])
        self.assertIn(("captions.on", False), [(c["path"], c["value"]) for c in r["changes"]])
        self.assertIn("no scene 40", r["output"]["choices"][0]["ask"])

    def test_keep_wins_over_a_change_to_the_same_thing(self):
        r = run("edit-request", doc=ad(), request="make the voice faster but keep the voice")
        self.assertEqual(r["changes"], [])

    def test_tighten_keeps_numbers_and_sense(self):
        d = ad()
        d["shots"][1]["line"] = "In order to train 3 days, you actually need very little."
        r = run("script-tighten", doc=d)
        self.assertEqual(r["changes"][0]["value"], "To train 3 days, you need little.")

    def test_openings_need_a_source(self):
        d = ad()
        for f in d["brand"]["facts"]:
            f.pop("source")
        d["brand"]["offer"] = d["brand"]["pain"] = ""
        self.assertEqual(run("opening-lines", doc=d)["output"]["openings"], [])

    def test_openings_are_accepted_by_the_project(self):
        r = run("opening-lines", doc=ad())
        self.assertEqual(len(L.apply(ad(), r["changes"])["doc"]["hooks"]), 3 + len(r["output"]["openings"]))

    def test_translation_must_keep_numbers(self):
        d = ad()
        d["shots"][0]["line"] = "Train for 15 minutes."
        ok = run("localization-pack", doc=d, language="Spanish", translations={"shot_1": "Entrena 15 minutos."})
        bad = run("localization-pack", doc=d, language="Spanish", translations={"shot_1": "Entrena 50 minutos."})
        self.assertEqual((ok["output"]["accepted"], bad["output"]["accepted"]), (1, 0))


class DistributionTest(unittest.TestCase):
    def test_copy_uses_the_edited_first_line_and_fits(self):
        d = ad()
        d["shots"][0]["line"] = "A new first line."
        d["shots"][1]["line"] = "word " * 79
        r = run("platform-copy", doc=d, channels=["youtube"], today="2027-01-01")["output"]["posts"][0]
        self.assertTrue(r["text"].startswith("A new first line."))
        self.assertEqual(r["title"], "A new first line.")

    def test_copy_warns_when_limits_are_old_and_refuses_bad_links(self):
        self.assertTrue(run("platform-copy", doc=ad(), channels=["tiktok"], today="2027-06-01")["output"]["warnings"])
        for link in ("http://example.com", "javascript:alert(1)", "https://me:pw@example.com"):
            with self.assertRaises(ValueError):
                run("platform-copy", doc=ad(), channels=["tiktok"], today="2027-01-01", link=link)

    def test_too_many_hashtags(self):
        p = run("platform-copy", doc=ad(), channels=["instagram_reels"], today="2027-01-01", hashtags=[f"tag{i}" for i in range(35)])["output"]["posts"][0]
        self.assertEqual(len(p["hashtags"]), 30)

    def test_publishing_check_fails_closed(self):
        r = run("publishing-check", evidence={}, rights={}, channel="tiktok", today="2027-01-01")["output"]
        self.assertFalse(r["fits"])
        states = {c["name"]: c["state"] for c in r["checks"]}
        self.assertEqual(states["File passed inspection"], "fail")
        self.assertEqual(states["Length"], "unknown")

    def test_calendar_handles_autumn_and_bad_zones(self):
        base = {"pieces": [{"name": "A", "channel": "tiktok"}], "first_day": "2027-11-07", "weekdays": ["sun"], "times": ["09:00"]}
        self.assertEqual(run("posting-calendar", **base, zone="America/Chicago")["output"]["slots"][0]["utc"], "2027-11-07T15:00+00:00")
        with self.assertRaises(ValueError):
            run("posting-calendar", **base, zone="Mars/Base")

    def test_late_hook_and_missing_ask(self):
        d = ad()
        d["shots"][0]["line"] = "This opening goes on and on for far longer than anyone scrolling past would ever wait to hear it."
        d["shots"][-1]["scene"] = {"type": "kinetic"}
        what = " ".join(i["what"] for i in run("reel-structure", doc=d)["output"]["issues"])
        self.assertIn("opening line ends", what)
        self.assertIn("does not ask", what)


class MotionAndSoundTest(unittest.TestCase):
    def test_cut_off_squat_gets_time_to_finish(self):
        d = ad()
        shot = next(s for s in d["shots"] if s["scene"]["type"] == "character")
        shot.update(line="", hold=1.5)
        r = run("shot-direction", doc=d)
        self.assertEqual([(c["shot"], c["path"], c["value"]) for c in r["changes"]], [(shot["id"], "hold", 2.7)])

    def test_caption_over_buttons_moves(self):
        d = ad()
        d["captions"]["y"] = 0.9
        r = run("caption-check", doc=d)
        self.assertEqual(r["changes"][0]["path"], "captions.y")
        self.assertLess(r["changes"][0]["value"], 0.82)

    def test_captions_that_run_past_the_scene_are_named(self):
        d = ad()
        t = [{"id": s["id"], "start": i * 2.0, "duration": 2.0, "words": [{"word": "late", "start": 1.5, "end": 2.6}], "timing": "exact"} for i, s in enumerate(d["shots"])]
        r = run("caption-check", doc=d, timeline=t)["output"]
        self.assertEqual(r["timing"], "measured")
        self.assertIn("runs past", r["issues"][0]["what"])
        with self.assertRaises(ValueError):
            run("caption-check", doc=d, timeline=t[:2])

    def test_pronunciation(self):
        d = ad()
        d["shots"][1]["line"] = "Lift 20 kg with Adaeze at popmiles.app using an API."
        r = run("narration-prep", doc=d)
        self.assertEqual(r["output"]["say"], {"kg": "kilograms", "popmiles.app": "popmiles dot app", "API": "ay pee eye"})
        self.assertEqual(r["output"]["ask"], ["Adaeze"])
        self.assertEqual(L.apply(d, r["changes"])["doc"]["brand"]["pronounce"]["Popmiles"], "Pop miles")

    def test_music_stays_off_when_it_was_turned_off(self):
        d = ad()
        d["music"]["mood"] = ""
        self.assertEqual(run("sound-cues", doc=d)["changes"], [])

    def test_alignment_reports_missing_words(self):
        r = run("align-script", script="one two three four", heard=[{"word": "one", "start": 0, "end": 1}, {"word": "four", "start": 1, "end": 2}])["output"]
        self.assertEqual(r["not_said"], ["two", "three"])
        self.assertFalse(r["usable"])


class TruthTest(unittest.TestCase):
    def test_changed_cell_changes_every_use(self):
        table = "Measure,May,June\nSales,100,{}\n"
        a, b = (run("data-brief", name="S", csv=table.format(n), claims=["Sales rose to 150."])["output"] for n in (150, 90))
        self.assertTrue(a["claims"][0]["supported"])
        self.assertFalse(b["claims"][0]["supported"])
        self.assertIn("down from 100", b["narration"][0])
        self.assertEqual(b["slides"][0]["big_number"], "90")
        self.assertEqual(b["figures"][0]["cite"], "S C2 and B2")

    def test_wrong_direction_and_wrong_row_are_refused(self):
        r = run("data-brief", name="S", csv="M,A,B\nSales,100,90\nCosts,5,7\n", claims=["Sales rose to 90.", "Sales are 7.", "Costs rose 40%."])["output"]
        self.assertEqual([c["supported"] for c in r["claims"]], [False, False, True])

    def test_claims(self):
        cases = {"Guaranteed results.": "promise", "We are the No. 1 app.": "best", "Lose weight fast.": "health", "Win your case.": "legal", "Bank-level security.": "security",
                 "You can earn $500 a day.": "money", "Customers love it.": "testimonial", "Only 3 left.": "urgency", "Get 40% more done.": "number"}
        for line, kind in cases.items():
            d = ad()
            d["shots"][1]["line"] = line
            self.assertIn(kind, {f["kind"] for f in run("claim-check", doc=d)["output"]["findings"]}, line)
        self.assertTrue(run("claim-check", doc=ad())["output"]["clear"])

    def test_research_refuses_guesses_with_numbers(self):
        r = run("research-log", today="2027-01-01", entries=[{"kind": "trend", "statement": "Maybe 80% like it", "basis": "guess"},
                                                             {"kind": "trend", "statement": "Seen", "url": "https://a.com/x", "seen_on": "2027-02-01"}])["output"]
        self.assertEqual(len(r["refused"]), 2)

    def test_results_keep_missing_apart_from_zero(self):
        r = run("performance-review", csv="Name,Views,Clicks\nA,5000,0\nB,5000,\n")["output"]
        rows = {x["name"]: x for x in r["rows"]}
        self.assertIn("clicks", rows["A"]["zeros"])
        self.assertIn("clicks", rows["B"]["missing"])
        self.assertIsNone(rows["B"]["rate"])
        self.assertEqual(r["winner"], "")

    def test_luck_is_not_a_winner(self):
        self.assertEqual(run("performance-review", csv="Name,Views,Clicks\nA,5000,50\nB,5000,55\n")["output"]["winner"], "")
        self.assertEqual(run("performance-review", csv="Name,Views,Clicks\nA,500,5\nB,500,50\n")["output"]["winner"], "")
        self.assertEqual(run("performance-review", csv="Name,Views,Clicks\nA,5000,50\nB,5000,120\n")["output"]["winner"], "B")

    def test_experiment_changes_one_thing(self):
        r = run("experiment-plan", doc=ad(), vary="call to action", options=["Try it today"])["output"]
        self.assertEqual([e["path"] for v in r["versions"] for e in v["edits"]], ["scene.cta"])
        with self.assertRaises(ValueError):
            run("experiment-plan", doc=ad(), vary="call to action")


if __name__ == "__main__":
    unittest.main()
