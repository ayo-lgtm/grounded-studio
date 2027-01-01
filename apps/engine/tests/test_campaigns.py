"""Campaigns: planning, limits, claims, links, calendar, approvals, upload kits, the simulated Meta flow and results import."""
import csv
import io
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from grounded.campaigns import builder, claims, links, media, meta, model, presets, when
from grounded.campaigns.kits import build as build_kit, cell
from grounded.campaigns.meta import Meta, MetaError, PublishingDisabled
from grounded.campaigns.results import Results, header, number
from grounded.campaigns.service import ORGANIC, PAID, Campaigns
from grounded.campaigns.simulator import Simulator
from grounded.production import brands, document, planner
from grounded.production.store import Conflict, Store

FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
try:
    import importlib
    importlib.import_module("skia")
    importlib.import_module("numpy")
    SKIA = True
except ImportError:
    SKIA = False
NOON = datetime(2027, 1, 5, 12, 0, tzinfo=timezone.utc)


def campaign(**kw):
    return {"name": "January launch", "brand": brands.get("popmiles"), "goal": "traffic", "audience": "People who train around work", "cta": "Start free",
            "platforms": ["instagram_reels", "x"], "landing_page": "https://popmiles.com/start?ref=a", "starts": "2027-01-01", "ends": "2027-01-31",
            "timezone": "Europe/London", "budget": {"currency": "USD", "total": "100"}, **kw}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name))
        self.addCleanup(self.store.close)
        self.clock = [NOON]
        self.svc = Campaigns(self.store, lambda: self.clock[0])

    def make(self, **kw):
        return self.svc.create(campaign(**kw))["id"]

    def export(self, aspect="9:16", quality="final", seconds=6, private=False, captions_y=0.5, hue="testsrc2"):
        """A real small video with the same manifest the renderer writes."""
        w, h = {"9:16": (540, 960), "4:5": (360, 450), "16:9": (640, 360), "1:1": (360, 360)}[aspect]
        n = self.store.one("SELECT COUNT(*) AS n FROM exports")["n"]
        eid = f"exp_{n}"
        folder = self.store.root / "exports" / eid
        folder.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"{hue}=size={w}x{h}:rate=30:duration={seconds}", "-f", "lavfi", "-i", f"sine=frequency={300 + n}:duration={seconds}",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(folder / "video.mp4")], check=True)
        c = model.clean(model.Campaign, campaign(proof=[{"say": "Hit every rep, and the weight goes up next time.", "source": "FAQ"}]))
        doc = document.clean(builder.project(c, builder.variants(c)[0], "instagram_reels", aspect))
        doc["captions"]["y"] = captions_y
        if private:
            doc["workspace"] = "private"
        each = seconds / len(doc["shots"])
        manifest = {"document": doc, "rights": {"items": [{"item": "Score", "rights": "Original"}]},
                    "evidence": {"segments": [{"start": i * each, "duration": each} for i in range(len(doc["shots"]))]}}
        (folder / "project.json").write_text(json.dumps(manifest))
        (folder / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n")
        with self.store.tx() as db:
            db.execute("INSERT INTO exports VALUES(?,?,?,?,?,?,?,?)", (eid, "prj_x", 1, quality, aspect, eid, "{}", time.time()))
        return eid

    def ready(self, cid, preset="instagram_reels", local="2027-01-06T09:00", **kw):
        aspect = presets.DATA["presets"][preset]["aspects"][0]
        full = {"export_id": None, "account": {"handle": "@popmiles"}, "when": {"local": local, "timezone": "Europe/London"}, **kw}
        full["export_id"] = full["export_id"] or self.export(aspect)
        return self.svc.draft(cid, preset, **full)["id"]

    def approve(self, pid, confirmed=None):
        sheet = self.svc.ask(pid)
        return self.svc.approve(pid, fingerprint=sheet["fingerprint"], approver="Ayo", confirmed=confirmed or sheet["confirm"])

    def connect(self, sim=None):
        m = Meta(self.svc, sim or Simulator(), app_id="123", app_secret="SECRET-app", redirect="https://studio.example/back")
        return m, m.finish({"state": m.begin()["state"], "code": "c"})[0]


class PlanTest(Base):
    def test_plan_has_three_openings_two_cuts_and_one_change_per_version(self):
        plan = self.svc.plan(self.make())
        self.assertEqual(len({h["line"] for h in plan["openings"]}), 3)
        self.assertEqual({v["cut"] for v in plan["variants"]}, {"long", "short"})
        self.assertEqual([len(v["changes"]) for v in plan["variants"]], [0, 1, 1, 1])
        by = {v["id"]: v for v in plan["variants"]}
        self.assertLess(by["d-short"]["estimated_seconds"], by["a-control"]["estimated_seconds"])
        self.assertEqual(by["d-short"]["opening_line"], by["a-control"]["opening_line"])
        self.assertEqual({a["id"]: a["ready"] for a in plan["angles"]}["customer"], False)
        self.assertEqual(set(plan["copy"]), {"instagram_reels", "x"})

    def test_every_format_makes_projects_the_studio_accepts(self):
        for fmt in builder.FORMATS:
            cid = self.make(format=fmt, offer="Free to start", testimonials=[{"person": "Sam", "quote": "It fits my week", "permission_on": "2026-12-01", "allowed_use": "ads", "evidence": "email"}])
            for v in self.svc.plan(cid)["variants"]:
                made = self.svc.make_project(cid, v["id"], "instagram_reels")
                self.assertEqual(made["doc"]["workspace"], "creative")
                if fmt == "faceless_explainer":
                    self.assertNotIn("character", {s["scene"]["type"] for s in made["doc"]["shots"]})
            self.assertEqual(len(self.svc.campaign(cid)["projects"]), 4)

    def test_nothing_is_invented(self):
        with self.assertRaises(ValueError):
            self.svc.create(campaign(brand=brands.custom("Nobody Said Yet")))
        with self.assertRaises(ValueError):
            self.svc.create(campaign(format="promotion"))

    def test_copy_fits_and_keeps_the_disclaimer(self):
        for p, by in self.svc.plan(self.make(platforms=list(presets.DATA["presets"])))["copy"].items():
            for copy in by.values():
                self.assertIn("Not medical or diet advice.", copy["caption"])
                found = presets.check_copy(presets.resolve(p, NOON.date()), text=builder.compose(copy["caption"], copy["hashtags"]), title=copy["title"], hashtags=copy["hashtags"], alt=copy["alt_text"])
                self.assertEqual([f for f in found if f["level"] == "block"], [], p)

    def test_stale_window_is_refused(self):
        cid = self.make()
        self.svc.update(cid, campaign(name="Second"), 1)
        with self.assertRaises(Conflict):
            self.svc.update(cid, campaign(name="Third"), 1)


class PresetTest(Base):
    def test_every_limit_has_an_official_source_and_date(self):
        for p in self.svc.presets():
            for name, item in p["limits"].items():
                self.assertTrue(presets.official(item["source"]), (p["id"], name))
                date.fromisoformat(item["checked"])
            self.assertIn(p["channel"], planner.CHANNELS)

    def test_limits_go_stale_and_can_be_rechecked(self):
        self.clock[0] = NOON + timedelta(days=120)
        self.assertTrue(self.svc.preset("x")["stale"])
        up = self.svc.recheck("x", "caption_max", 300, "https://help.x.com/en/using-x/how-to-post", "2027-05-01")
        self.assertEqual((up["limits"]["caption_max"]["value"], up["limits"]["caption_max"]["stale"]), (300, False))
        for bad in (("caption_max", 300, "https://blog.example.com", "2027-05-01"), ("caption_max", 300, "https://notx.com/a", "2027-05-01"),
                    ("caption_max", -1, "https://help.x.com/a", "2027-05-01"), ("caption_max", 300, "https://help.x.com/a", "2030-01-01"), ("aspects", 3, "https://help.x.com/a", "2027-05-01")):
            with self.assertRaises(ValueError):
                self.svc.recheck("x", *bad)

    def test_counting_differs_by_platform(self):
        self.assertEqual([presets.length("a😀", how) for how in (None, "utf16", "x")], [2, 3, 3])

    def test_safe_zone_only_where_known(self):
        self.assertEqual(presets.safe_zone(self.svc.preset("instagram_reels"), "9:16")["h"], 0.51)
        self.assertIsNone(presets.safe_zone(self.svc.preset("tiktok"), "9:16"))


class ClaimTest(unittest.TestCase):
    def found(self, text, signed=None, brand="popmiles", **kw):
        c = model.clean(model.Campaign, campaign(**kw))
        return " ".join(f["text"] for f in claims.review(text, brands.get(brand), c, signed or {}) if f["level"] == "block")

    def test_risky_copy_is_stopped(self):
        for text, part in (("Get 40% stronger", "needs a source"), ("Last chance!", "no end date"), ("Guaranteed results", "outcome"), ("Customers love it", "permission"),
                           ("Unlock more", "do-not-say"), ("Lose weight at home", "health")):
            self.assertIn(part, self.found(text), text)
        self.assertIn("recorded permission", self.found("Hello", format="testimonial"))
        self.assertIn("legal", self.found("Organise your matters", brand="lexura"))

    def test_backed_copy_passes(self):
        self.assertEqual(self.found("Get 40% stronger", proof=[{"say": "40% stronger in our test", "source": "Report 7"}]), "")
        self.assertIn("needs a source", self.found("Get 400% stronger", proof=[{"say": "40% stronger in our test", "source": "Report 7"}]))
        self.assertEqual(self.found("Last chance", offer="Free", offer_ends="2027-01-31"), "")
        self.assertEqual(self.found("Lose weight at home", signed={"health": {"by": "Dr A", "note": "ok"}}), "")
        self.assertEqual(self.found("Plan your week. Meal ideas only. Not medical or diet advice."), "")


class LinkTest(unittest.TestCase):
    def test_tracking_replaces_old_tags_and_keeps_the_rest(self):
        url = links.tracked("https://a.com/p?x=1&utm_source=old&y=#top", source="Instagram", campaign="20270101_a", content="b-opening")
        self.assertEqual(url, "https://a.com/p?x=1&y=&utm_source=instagram&utm_medium=organic_social&utm_campaign=20270101_a&utm_content=b-opening#top")

    def test_unsafe_addresses_are_refused(self):
        for bad in ("http://a.com", "https://localhost", "https://127.0.0.1", "https://[::1]/", "https://u:p@a.com", "javascript:alert(1)", "https://a.internal", "", "https://a.com:99999/"):
            self.assertTrue(links.check_url(bad), bad)
            with self.assertRaises(ValueError):
                links.tracked(bad, source="x", campaign="c", content="d")

    def test_landing_page_needs_a_person(self):
        c = model.clean(model.Campaign, campaign())
        self.assertIn("Nobody has confirmed", links.landing_report(c)[0]["text"])
        seen = {"url": c["landing_page"], "opens": True, "matches": True, "mobile": True, "by": "Ayo", "on": "2027-01-02"}
        self.assertEqual(links.landing_report({**c, "landing_check": seen}), [])
        self.assertEqual(links.landing_report({**c, "landing_check": {**seen, "matches": False}})[0]["level"], "block")
        self.assertIn("Nobody", links.landing_report({**c, "landing_check": {**seen, "url": "https://old.com"}})[0]["text"])


class TimeTest(unittest.TestCase):
    def test_clock_changes(self):
        self.assertEqual(when.to_utc("2027-07-01T09:00", "Europe/London").hour, 8)
        with self.assertRaisesRegex(ValueError, "does not exist"):
            when.to_utc("2027-03-28T01:30", "Europe/London")
        with self.assertRaisesRegex(ValueError, "happens twice"):
            when.to_utc("2027-10-31T01:30", "Europe/London")
        gap = when.to_utc("2027-10-31T01:30", "Europe/London", "later") - when.to_utc("2027-10-31T01:30", "Europe/London", "earlier")
        self.assertEqual(gap, timedelta(hours=1))
        with self.assertRaisesRegex(ValueError, "not a time zone"):
            when.to_utc("2027-01-01T01:30", "Mars/Base")


@unittest.skipUnless(FFMPEG, "needs ffmpeg")
class ApprovalTest(Base):
    def test_approval_covers_the_exact_post(self):
        pid = self.ready(self.make())
        with self.assertRaises(Conflict):
            self.svc.approve(pid, fingerprint="x", approver="Ayo", confirmed=list(ORGANIC))
        sheet = self.svc.ask(pid)
        self.assertEqual([p["id"] for p in self.svc.queue()], [pid])
        with self.assertRaises(Conflict):
            self.svc.approve(pid, fingerprint="stale", approver="Ayo", confirmed=list(ORGANIC))
        with self.assertRaisesRegex(ValueError, "the time"):
            self.svc.approve(pid, fingerprint=sheet["fingerprint"], approver="Ayo", confirmed=[x for x in ORGANIC if x != "schedule"])
        self.assertEqual(self.svc.approve(pid, fingerprint=sheet["fingerprint"], approver="Ayo", confirmed=list(ORGANIC))["state"], "approved")
        self.assertEqual(self.svc.queue(), [])

    def test_any_change_withdraws_approval_for_good(self):
        cid = self.make()
        other = self.export(hue="smptebars")
        changes = {"caption": "Different words", "link": "https://popmiles.com/other", "account": {"handle": "@someone"}, "audience": "Followers only", "export_id": other,
                   "when": {"local": "2027-01-07T09:00", "timezone": "Europe/London"}, "cover_at": 2.0, "alt_text": "Other", "hashtags": ["#new"], "share_to_feed": False,
                   "paid": {"currency": "USD", "daily_cap": "5", "starts": "2027-01-08", "ends": "2027-01-09", "audience": "UK adults"}}
        pid = self.ready(cid)
        for field, value in changes.items():
            post = self.approve(pid)
            self.assertEqual(post["state"], "approved", field)
            was = post["doc"][field]
            post = self.svc.edit(pid, {**post["doc"], field: value}, post["revision"])
            self.assertEqual(post["state"], "draft", field)
            post = self.svc.edit(pid, {**post["doc"], field: was}, post["revision"])
            self.assertIsNone(post["approval"], f"{field}: changing it back must not restore approval")

    def test_filing_a_post_keeps_approval(self):
        post = self.approve(self.ready(self.make()))
        self.assertEqual(self.svc.edit(post["id"], {**post["doc"], "folder": "Launch"}, post["revision"])["state"], "approved")

    def test_replaced_file_and_changed_offer_withdraw_approval(self):
        cid = self.make()
        a, b = self.ready(cid), self.ready(cid, local="2027-01-07T09:00")
        self.approve(a), self.approve(b)
        doc = self.svc.post(a)["doc"]
        with (self.store.root / "exports" / doc["export_id"] / "video.mp4").open("ab") as fh:
            fh.write(b"x")
        self.assertIsNone(self.svc.approval(a))
        self.assertIsNotNone(self.svc.approval(b))
        self.svc.update(cid, {**self.svc.campaign(cid)["doc"], "offer": "Half price"}, 1)
        self.assertIsNone(self.svc.approval(b))
        self.assertIn("offer", self.svc.post(b)["history"][0]["detail"])

    def test_checks_block_bad_exports(self):
        cid = self.make()
        for kw, part in ((dict(quality="draft"), "full quality"), (dict(aspect="16:9"), "needs 9:16"), (dict(seconds=2), "minimum is 3"), (dict(private=True), "Private")):
            pid = self.ready(cid, export_id=self.export(**kw))
            with self.assertRaisesRegex(ValueError, part):
                self.svc.ask(pid)
        late = self.ready(cid, local="2027-01-05T11:00")
        with self.assertRaisesRegex(ValueError, "passed"):
            self.svc.ask(late)

    def test_warnings(self):
        cid = self.make()
        a = self.ready(cid, export_id=self.export(captions_y=0.775))
        self.ready(cid, export_id=self.svc.post(a)["doc"]["export_id"], local="2027-01-06T09:10")
        text = " ".join(f["text"] for f in self.svc.check(a)["findings"])
        for part in ("captions sit where", "already uses this video", "within 30 minutes"):
            self.assertIn(part, text)
        blank = self.ready(cid, export_id=self.export(hue="color"))
        self.assertIn("looks blank", " ".join(f["text"] for f in self.svc.check(blank)["findings"]))

    def test_paid_plan_needs_its_own_confirmations_and_stays_in_budget(self):
        cid = self.make()
        paid = {"currency": "USD", "daily_cap": "10", "starts": "2027-01-06", "ends": "2027-01-10", "audience": "UK adults"}
        pid = self.ready(cid, paid=paid)
        self.assertIn("utm_medium=paid_social", self.svc.post(pid)["doc"]["link"])
        with self.assertRaisesRegex(ValueError, "the spending cap"):
            self.approve(pid, list(ORGANIC))
        self.assertEqual(self.svc.review_sheet(pid)["snapshot"]["total_exposure"], "50")
        self.assertEqual(self.approve(pid, list(PAID))["state"], "approved")
        second = self.ready(cid, paid={**paid, "daily_cap": "11"}, local="2027-01-08T09:00")
        with self.assertRaisesRegex(ValueError, "campaign budget is 100"):
            self.svc.ask(second)
        wrong = self.ready(cid, paid={**paid, "currency": "GBP"})
        with self.assertRaisesRegex(ValueError, "in USD"):
            self.svc.ask(wrong)
        for bad in ({**paid, "lifetime_cap": "5"}, {**paid, "daily_cap": "1.001"}, {**paid, "daily_cap": "-1"}, {**paid, "currency": "JPY"}):
            with self.assertRaises(ValueError):
                self.svc.draft(cid, "instagram_reels", paid=bad)

    def test_calendar_moves_days_with_the_viewer(self):
        cid = self.make()
        pid = self.ready(cid, local="2027-01-06T23:30")
        self.svc.draft(cid, "x")
        cal = self.svc.calendar("2027-01-01", "2027-01-31", "Africa/Lagos")
        self.assertEqual([(d["date"], d["posts"][0]["time"]) for d in cal["days"]], [("2027-01-07", "00:30")])
        self.assertEqual(cal["days"][0]["posts"][0]["id"], pid)
        self.assertEqual(len(cal["unscheduled"]), 1)


@unittest.skipUnless(FFMPEG, "needs ffmpeg")
class KitTest(Base):
    def test_kits_for_every_kind_without_any_account(self):
        cid = self.make()
        ids = [self.ready(cid, p, local=f"2027-01-{6 + i:02d}T09:00") for i, p in enumerate(("instagram_reels", "instagram_feed", "instagram_carousel", "youtube_shorts"))]
        self.approve(ids[0])
        path = build_kit(self.svc, ids)
        with zipfile.ZipFile(path) as z:
            self.assertIsNone(z.testzip())
            names = z.namelist()
            folders = {n.split("/")[0] for n in names if "/" in n}
            reels = next(f for f in folders if "reels" in f)
            self.assertFalse(reels.startswith("DRAFT-"))
            self.assertEqual(sum(f.startswith("DRAFT-") for f in folders), 3)
            for want in ("video.mp4", "cover.jpg", "cover-square-crop.jpg", "captions.srt", "caption.txt", "alt-text.txt", "START-HERE.txt", "details.json"):
                self.assertIn(f"{reels}/{want}", names)
            slides = [n for n in names if "slide-" in n]
            self.assertTrue(2 <= len(slides) <= 10)
            self.assertTrue(all(z.read(n)[:3] == b"\xff\xd8\xff" for n in names if n.endswith(".jpg")))
            self.assertTrue(any(n.endswith("title.txt") for n in names))
            rows = list(csv.DictReader(io.StringIO(z.read("calendar.csv").decode("utf-8-sig"))))
            self.assertEqual(len(rows), 4)
            self.assertIn("checked 2027-01-01", z.read(f"{reels}/START-HERE.txt").decode())
        self.assertEqual([p.name for p in (self.store.root / "kits").iterdir()], [path.name])

    def test_one_bad_post_leaves_no_half_kit(self):
        cid = self.make()
        with self.assertRaises(ValueError):
            build_kit(self.svc, [self.ready(cid), self.svc.draft(cid, "x")["id"]])
        self.assertEqual(list((self.store.root / "kits").iterdir()), [])

    def test_spreadsheet_formulas_are_defused(self):
        self.assertEqual([cell(x) for x in ("=1+1", "@a", "ok", None)], ["'=1+1", "'@a", "ok", ""])

    def test_posted_by_hand(self):
        pid = self.ready(self.make())
        with self.assertRaises(Conflict):
            self.svc.mark_posted(pid, "", "Ayo")
        self.approve(pid)
        with self.assertRaises(ValueError):
            self.svc.mark_posted(pid, "https://evil.example/p", "Ayo")
        self.assertEqual(self.svc.mark_posted(pid, "https://www.instagram.com/reel/ABC12345", "Ayo")["state"], "posted_by_hand")
        with self.assertRaises(Conflict):
            self.svc.edit(pid, self.svc.post(pid)["doc"], 1)


class ConnectTest(Base):
    def test_live_use_is_off(self):
        class Real:
            simulated = False
        with self.assertRaises(PublishingDisabled):
            Meta(self.svc, Real())
        off = Meta(self.svc)
        self.assertEqual(off.readiness()["mode"], "off")
        with self.assertRaises(PublishingDisabled):
            off.activate()
        self.assertFalse(meta.LIVE_PUBLISHING)

    def test_sign_in_link_works_once_and_expires(self):
        m, acc = self.connect()
        self.assertEqual((acc["state"], acc["missing"], acc["simulated"]), ("connected", {}, True))
        for query in ({"state": "forged", "code": "c"}, {}):
            with self.assertRaisesRegex(MetaError, "already used"):
                m.finish(query)
        state = m.begin()["state"]
        with self.assertRaisesRegex(MetaError, "cancelled"):
            m.finish({"state": state, "error": "access_denied"})
        with self.assertRaisesRegex(MetaError, "already used"):
            m.finish({"state": state, "code": "c"})
        state = m.begin()["state"]
        self.clock[0] += timedelta(minutes=11)
        with self.assertRaisesRegex(MetaError, "expired"):
            m.finish({"state": state, "code": "c"})

    def test_secrets_stay_out_of_results_errors_and_disk(self):
        m, acc = self.connect()
        self.assertNotIn("SIMULATED", json.dumps([acc, m.readiness()]))
        self.store.db.commit()
        dump = "\n".join(self.store.db.iterdump())
        for secret in ("SIMULATED-", "SECRET-app"):
            self.assertNotIn(secret, dump)

    def test_missing_steps_are_named(self):
        m, acc = self.connect(Simulator(granted={"instagram_basic", "pages_read_engagement", "pages_show_list"}))
        self.assertEqual(acc["missing"]["instagram"], ["instagram_content_publish"])
        self.assertIn("grant every listed permission", m.readiness()["next"])
        self.assertIn("app ID", Meta(self.svc).readiness()["next"])

    def test_renew_expiry_and_disconnect(self):
        sim = Simulator()
        m, acc = self.connect(sim)
        self.clock[0] += timedelta(days=55)
        self.assertTrue(m.accounts()[0]["renew_soon"])
        self.assertGreater(m.renew(acc["id"])["days_left"], 50)
        sim.fail("exchange", (400, 190))
        with self.assertRaises(MetaError):
            m.renew(acc["id"])
        self.assertEqual(m.accounts()[0]["state"], "expired")
        sim.fail("permissions", "timeout")
        out = m.disconnect(acc["id"])
        self.assertEqual((out["forgotten"], out["removed_at_meta"], m.accounts()), (True, False, []))
        m, acc = self.connect()
        self.assertTrue(m.disconnect(acc["id"])["removed_at_meta"])


@unittest.skipUnless(FFMPEG, "needs ffmpeg")
class PublishTest(Base):
    def go(self, preset="instagram_reels", sim=None, **kw):
        sim = sim or Simulator()
        m, acc = self.connect(sim)
        pid = self.ready(self.make(), preset, account={"handle": "@popmiles", "connected_id": acc["id"]}, **kw)
        self.approve(pid)
        return m, sim, pid

    def due(self, minutes=1):
        self.clock[0] = datetime(2027, 1, 6, 9, 0, tzinfo=timezone.utc) + timedelta(minutes=minutes)

    def test_reels_stories_and_page_reels_publish_once_on_time(self):
        for preset in ("instagram_reels", "instagram_stories", "facebook_reels"):
            self.clock[0] = NOON
            m, sim, pid = self.go(preset)
            self.assertEqual(m.prepare(pid)["stage"], "ready")
            self.assertEqual(sim.published, [])
            with self.assertRaisesRegex(MetaError, "not time"):
                m.publish(pid)
            self.due()
            self.assertEqual(m.publish(pid)["stage"], "published")
            m.publish(pid), m.run_due()
            self.assertEqual(len(sim.published), 1, preset)
            self.assertEqual(self.svc.post(pid)["state"], "simulated")
            self.assertIn("Nothing was published", m.status(pid)["text"])

    def test_unapproved_changed_or_late_posts_never_go(self):
        m, sim, pid = self.go()
        m.prepare(pid)
        post = self.svc.post(pid)
        post = self.svc.edit(pid, {**post["doc"], "caption": "New words"}, post["revision"])
        self.due()
        with self.assertRaisesRegex(MetaError, "not approved"):
            m.publish(pid)
        self.clock[0] = NOON
        self.approve(pid)
        self.due(61)
        with self.assertRaisesRegex(MetaError, "missed"):
            m.publish(pid)
        self.due()
        m.publish(pid)
        sent = [p for _, step, p in sim.calls if step == "media"]
        self.assertEqual(len(sent), 2)
        self.assertTrue(sent[-1]["caption"].startswith("New words"), "the old prepared words must not be published")
        self.assertEqual(len(sim.published), 1)

    def test_lost_reply_is_reconciled_not_repeated(self):
        for preset, step in (("instagram_reels", "media_publish"), ("facebook_reels", "reel_finish")):
            for fault in ("timeout", (500, 2)):
                self.clock[0] = NOON
                m, sim, pid = self.go(preset)
                self.due()
                sim.fail(step, fault, after=True)
                self.assertEqual(m.publish(pid)["stage"], "unknown")
                with self.assertRaises(Conflict):
                    self.svc.edit(pid, self.svc.post(pid)["doc"], 1)
                self.due(90)  # reconciling is allowed after the window closes
                self.assertEqual(m.publish(pid)["stage"], "published")
                self.assertEqual(len(sim.published), 1, (preset, fault))

    def test_lost_request_waits_then_sends_once(self):
        m, sim, pid = self.go()
        self.due()
        sim.fail("media_publish", "timeout")
        m.publish(pid)
        self.assertEqual(m.publish(pid)["stage"], "unknown")
        self.assertEqual(sim.published, [])
        self.due(7)
        self.assertEqual(m.publish(pid)["stage"], "published")
        self.assertEqual(len(sim.published), 1)

    def test_failures_recover_or_stop(self):
        m, sim, pid = self.go(sim=Simulator(quota=100))
        self.due()
        self.assertIn("limit", m.publish(pid)["error"])
        sim.quota = 0
        sim.fail("media_publish", (400, 613))
        self.assertEqual(m.publish(pid)["stage"], "ready")
        sim.fail("media_publish", (400, 190))
        self.assertEqual(m.publish(pid)["stage"], "ready")
        with self.assertRaisesRegex(MetaError, "Connect the account again"):
            m.publish(pid)
        m.finish({"state": m.begin()["state"], "code": "c"})
        sim.fail("media_publish", (400, 368))
        self.assertEqual(m.publish(pid)["stage"], "failed")
        n = len(sim.calls)
        m.publish(pid)
        self.assertEqual(len(sim.calls), n, "a blocked post must not be retried")
        self.assertEqual(sim.published, [])

    def test_upload_outage_retries_then_fails(self):
        m, sim, pid = self.go()
        for _ in range(3):
            sim.fail("upload", (503, 2))
        self.assertEqual([m.prepare(pid)["stage"] for _ in range(3)], ["uploading", "uploading", "failed"])

    def test_expired_container_is_prepared_again(self):
        m, sim, pid = self.go()
        m.prepare(pid)
        next(iter(sim.items.values()))["state"] = "EXPIRED"
        self.due()
        self.assertEqual(m.publish(pid)["stage"], "published")
        self.assertEqual(len(sim.published), 1)

    def test_same_video_cannot_go_twice_and_double_click_is_refused(self):
        m, sim, pid = self.go()
        doc = self.svc.post(pid)["doc"]
        twin = self.ready(self.svc.post(pid)["campaign_id"], export_id=doc["export_id"], account=doc["account"])
        self.approve(twin)
        m.prepare(pid)
        self.due()
        with self.store.tx() as db:
            db.execute("UPDATE cmp_publish SET busy_until=? WHERE post_id=?", ((self.clock[0] + timedelta(minutes=1)).isoformat(), pid))
        with self.assertRaisesRegex(Conflict, "already being sent"):
            m.publish(pid)
        with self.assertRaisesRegex(Conflict, "being sent"):
            self.svc.edit(pid, self.svc.post(pid)["doc"], 1)
        self.due(4)
        m.publish(pid)
        with self.assertRaisesRegex(Conflict, "already sent"):
            m.publish(twin)
        self.assertEqual(len(sim.published), 1)

    def test_pictures_and_other_platforms_use_the_kit(self):
        m, _, pid = self.go("instagram_feed")
        with self.assertRaisesRegex(MetaError, "upload kit"):
            m.prepare(pid)

    def test_ad_draft_is_paused_and_only_validated(self):
        m, sim, pid = self.go(paid={"currency": "USD", "lifetime_cap": "42.50", "starts": "2027-01-06", "ends": "2027-01-10", "audience": "UK adults"})
        out = m.ad_check(pid, "55")
        self.assertEqual((out["params"]["status"], out["params"]["lifetime_budget"], out["total_exposure"]), ("PAUSED", 4250, "42.50"))
        self.assertIn("validate_only", sim.calls[-1][2]["execution_options"])
        with self.assertRaises(PublishingDisabled):
            m.activate(pid)


class ResultsTest(Base):
    HEAD = "Post ID,Date,Impressions,Link clicks,Saves,Amount spent (USD),Mystery\n"

    def setUp(self):
        super().setUp()
        self.res = Results(self.svc)
        self.cid = self.make()
        self.posts = {v: self.svc.draft(self.cid, "instagram_reels", v)["id"] for v in ("a-control", "b-opening", "d-short")}

    def load(self, rows, head=None, **kw):
        return self.res.import_csv(self.cid, ((head or self.HEAD) + rows).encode(), **{"name": "r.csv", "platform": "instagram", **kw})

    def group(self, v="a-control"):
        return next(g for g in self.res.summary(self.cid)["groups"] if g["variant"] == v)

    def test_kinds_of_number(self):
        self.assertEqual(number("0"), {"kind": "measured", "value": 0.0})
        self.assertEqual(number(" - "), {"kind": "missing", "value": None})
        self.assertEqual(number("1,234")["value"], 1234)
        self.assertEqual(number("1.2K"), {"kind": "estimated", "value": 1200})
        for bad in ("1.234,56", "12,34", "-5", "=1+1", "nan", "1e5"):
            with self.assertRaises(ValueError, msg=bad):
                number(bad)
        self.assertEqual(header("Impressions (estimated)"), ("impressions", "", True))
        self.assertEqual(header("Amount spent (USD)"), ("amount spent", "USD", False))

    def test_missing_zero_and_measured_stay_apart(self):
        p = self.posts["a-control"]
        rep = self.load(f"{p},2027-01-02,1000,0,,5,x\n")
        self.assertEqual((rep["added"], rep["ignored_columns"]), (1, ["mystery"]))
        m = self.group()["metrics"]
        self.assertEqual([m[k]["kind"] for k in ("clicks", "saves", "reach")], ["measured", "missing", "missing"])
        self.assertEqual(self.group()["rates"]["click_rate"]["value"], 0)
        self.assertIsNone(self.group()["rates"]["cost_per_click"]["value"])
        self.load(f"{p},2027-01-03,1000,,3,5,x\n")
        self.assertEqual(self.group()["metrics"]["clicks"]["kind"], "partial")
        self.assertIsNone(self.group()["rates"]["click_rate"]["value"])

    def test_no_double_counting(self):
        p = self.posts["a-control"]
        row = f"{p},2027-01-02,1000,10,1,5,x\n"
        self.load(row)
        self.assertTrue(self.load(row)["already_imported"])
        self.assertEqual(self.load(row, name="b.csv", head=self.HEAD + "\n")["same"], 1)
        self.assertEqual(self.load(row.replace("1000", "1100"))["corrected"], 1)
        self.assertEqual(self.group()["metrics"]["impressions"]["value"], 1100)
        rep = self.load(f"{p},2027-01-05,1,1,1,1,x\n{p},2027-01-05,2,1,1,1,x\n")
        self.assertEqual((rep["added"], len(rep["errors"])), (1, 1))
        self.load(f"{p},2027-01-01,2027-01-31,9000,90\n", head="Post ID,Start date,End date,Impressions,Clicks\n")
        s = self.res.summary(self.cid)
        self.assertEqual(s["groups"][0]["metrics"]["impressions"]["value"], 9000) if len(s["groups"]) == 1 else self.fail(s["groups"])
        self.assertEqual(len(s["notes"]), 2)

    def test_bad_files_are_explained(self):
        rep = self.load("zz999999,2027-01-02,10,1,1,1,x\n,2027-01-02,1,1,1,1,x\nq,01/02/2027,1,1,1,1,x\nshort,row\n")
        self.assertEqual((rep["added"], rep["unmatched"], [e["row"] for e in rep["errors"]]), (1, ["zz999999"], [3, 4, 5]))
        for head, rows, kw in (("A,B\n", "1,2\n", {}), ("Post ID,Date,Spend\n", "a,2027-01-01,1\n", {}), ("", "", {}), (None, "", {"platform": "myspace"})):
            with self.assertRaises(ValueError):
                self.res.import_csv(self.cid, ((self.HEAD if head is None else head) + rows).encode(), **{"name": "x", "platform": "instagram", **kw})
        with self.assertRaises(ValueError):
            self.res.import_csv(self.cid, "Post ID,Date,Likes\né".encode("latin-1"), name="x", platform="x")

    def test_link_label_matches_and_revenue_needs_evidence(self):
        post = self.svc.post(self.posts["b-opening"])
        label = post["doc"]["link"].split("utm_content=")[1]
        head = "utm_content,Date,Clicks,Revenue (USD),Spend (USD)\n"
        self.load(f"{label},2027-01-02,10,99,9\n", head=head)
        self.assertEqual(self.group("b-opening")["metrics"]["revenue"]["kind"], "unevidenced")
        self.assertIsNone(self.group("b-opening")["rates"]["return_on_spend"]["value"])
        self.load(f"{label},2027-01-02,10,99,9\n\n", head=head, revenue_evidence="Stripe export 3 Jan")
        self.assertEqual(self.group("b-opening")["rates"]["return_on_spend"]["value"], 11)

    def test_recommendation_needs_evidence(self):
        a, b, d = self.posts.values()
        self.load(f"{a},2027-01-02,200,4,1,1,x\n{b},2027-01-02,200,9,1,1,x\n")
        out = self.res.recommend(self.cid)
        self.assertFalse(out["enough"])
        self.assertIn("too few", out["why"][0])
        self.load(f"{a},2027-01-03,10000,100,1,1,x\n{b},2027-01-03,10000,200,1,1,x\n{d},2027-01-03,10000,101,1,1,x\n")
        out = self.res.recommend(self.cid)
        self.assertTrue(out["enough"])
        self.assertIn("Show it first", out["next"])
        self.assertIn("change only the length", out["next"])

    def test_rounded_numbers_do_not_pick_a_winner(self):
        a, b, _ = self.posts.values()
        self.load(f"{a},2027-01-02,10K,100,1,1,x\n{b},2027-01-02,10K,300,1,1,x\n")
        self.assertFalse(self.res.recommend(self.cid)["enough"])

    def test_simulated_results_never_mix_with_real_ones(self):
        self.load(f"{self.posts['a-control']},2027-01-02,1000,10,1,5,x\n", origin="simulator")
        self.assertEqual(self.res.summary(self.cid)["groups"], [])
        self.assertIn("Not real", self.res.summary(self.cid, "simulator")["label"])


@unittest.skipUnless(FFMPEG and SKIA, "needs ffmpeg and skia-python")
class WholePathTest(Base):
    def test_campaign_to_real_rendered_kit(self):
        """The studio's own renderer makes the video; nothing here is a stand-in except that narration is off."""
        from grounded.production import pipeline
        cid = self.make(landing_page="")
        project = self.svc.make_project(cid, "d-short", "instagram_carousel")
        doc = project["doc"]
        self.assertFalse(doc["captions"]["on"], "a still would freeze captions mid-sentence")
        doc["voice"]["on"] = False
        self.store.save(project["id"], doc, 1, "Narration off")
        eid = pipeline.render(self.store, project["id"], 2, "final", "4:5", lambda *a: None, threading.Event())
        ex = media.export(self.store, eid)
        for at, seg in zip(media.slides(ex), ex["manifest"]["evidence"]["segments"]):
            last = planner.read_seconds(next(x["line"] for x in doc["shots"] if x["id"] == seg["shot"]))
            self.assertGreaterEqual(at, seg["start"] + last, "every word must be on screen")
            self.assertLess(at, seg["start"] + seg["duration"])
        self.assertEqual(media.cover(ex, None), media.slides(ex)[0])
        pid = self.ready(cid, "instagram_carousel", variant_id="d-short", export_id=eid)
        self.assertEqual(self.approve(pid)["state"], "approved")
        with zipfile.ZipFile(build_kit(self.svc, [pid])) as z:
            self.assertEqual(sum("slide-" in n for n in z.namelist()), len(doc["shots"]))


if __name__ == "__main__":
    unittest.main()
