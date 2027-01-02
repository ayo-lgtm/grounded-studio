"""Provider Center tests. Everything runs offline: no vendor is contacted and nothing is spent."""
import base64
import hashlib
import importlib.util
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from byok_gateway import simulator
from byok_gateway.adapters import ADAPTERS
from byok_gateway.adapters.bedrock import BedrockVideo, _boto_client
from byok_gateway.adapters.text import OpenAICompatible
from byok_gateway.center import ProviderCenter
from byok_gateway.contract import Fault, FaultCode, JobState
from byok_gateway.server import create_app, create_local_app
from byok_gateway.simulator import GOOD_KEY, VendorSim, run_contract_test
from byok_gateway.transport import HttpsTransport, check_url
from byok_gateway.vault import ByokError, ByokVault, open_vault

try:
    HAVE_GUARD = importlib.util.find_spec("economics.spend.guard") is not None
except ModuleNotFoundError:
    HAVE_GUARD = False

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
T = "founder"
TODAY = time.strftime("%Y-%m-%d")
CONFIG = {"aws-bedrock": {"s3_uri": "s3://my-bucket/studio", "usd_per_second": "1.5", "price_checked": TODAY}}
MODEL = {"runway": "gen4.5", "fal": "fal-ai/kling-video/v3/standard/text-to-video", "aws-bedrock": "luma.ray-v2:0",
         "simulator": "practice-clip"}


def shot(provider="runway", **kw):
    return {"model": MODEL[provider], "prompt": "A paper boat drifts past", "duration": 5, "ratio": "9:16", **kw}


def image(**kw):
    return {"asset_id": "ast_1", "name": "boat.png", "workspace": "creative", "rights": "own", "approved": True,
            "data_b64": base64.b64encode(PNG).decode(), **kw}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def center(self, fault="", guard=None, **kw):
        self.sim = VendorSim(fault, **kw)
        return ProviderCenter(ByokVault(":memory:"), self.tmp / "out", transport=self.sim, poll_every=0, guard=guard)

    def connect(self, c, provider="runway", budget=50.0, tenant=T, config=None):
        needs_key = ADAPTERS[provider].credential == "api_key"
        cid = c.connect(tenant, provider, "Mine", GOOD_KEY if needs_key else "",
                        config if config is not None else CONFIG.get(provider, {}))["connection_id"]
        if budget:
            c.approve_budget(tenant, cid, budget, budget)
        return cid

    def go(self, c, cid, provider="runway", key="request-0001", cap=None, **kw):
        spec = shot(provider, **kw)
        est = c.estimate(T, cid, "creative", spec)
        return c.submit(T, cid, "creative", spec, estimate_id=est["estimate_id"],
                        approved_max_usd=est["usd"] if cap is None else cap, idempotency_key=key, project="p1")

    def finish(self, c, job):
        for _ in range(5):
            job = c.refresh(T, job["job_id"], force=True)
            if job["state"] in ("completed", "failed", "expired", "canceled"):
                break
        return job

    def refuses(self, code, act, *a, **kw):
        with self.assertRaises(Fault) as ctx:
            act(*a, **kw)
        self.assertEqual(ctx.exception.code, code, ctx.exception.message)
        return ctx.exception


class WholeLife(Base):
    def test_each_video_provider_from_price_to_file(self):
        for provider, price in (("runway", 0.6), ("fal", 0.5), ("aws-bedrock", 7.5)):
            with self.subTest(provider):
                c = self.center()
                cid = self.connect(c, provider)
                job = self.finish(c, self.go(c, cid, provider))
                self.assertEqual((job["state"], job["problem"]), ("completed", None))
                self.assertAlmostEqual(job["cost_usd"], price)
                self.assertAlmostEqual(c.connection(T, cid)["used_usd"], price)
                self.assertEqual(c.connection(T, cid)["reserved_usd"], 0)
                self.assertTrue(c.asset(T, job["job_id"]).name.startswith("SIMULATED_"))
                self.assertTrue(job["simulated"])
                # A stand-in never counts as a real generation.
                self.assertEqual(c.connection(T, cid)["status"]["live_generation_verified"]["state"], "not_checked")

    def test_wire_format_runway(self):
        c = self.center()
        cid = self.connect(c)
        self.go(c, cid, images=[image()], seed=7)
        sent = next(x for x in self.sim.calls if x["method"] == "POST")
        self.assertEqual(sent["url"], "https://api.dev.runwayml.com/v1/image_to_video")
        self.assertEqual(sent["headers"]["X-Runway-Version"], "2024-11-06")
        self.assertEqual({k: v for k, v in sent["body"].items() if k != "promptImage"},
                         {"model": "gen4.5", "promptText": "A paper boat drifts past", "ratio": "720:1280",
                          "duration": 5, "seed": 7})
        self.assertTrue(sent["body"]["promptImage"].startswith("data:image/png;base64,"))

    def test_wire_format_fal_ignores_addresses_in_the_answer(self):
        c = self.center()
        cid = self.connect(c, "fal")
        self.finish(c, self.go(c, cid, "fal"))
        sent = next(x for x in self.sim.calls if x["method"] == "POST")
        self.assertEqual(sent["body"], {"prompt": "A paper boat drifts past", "duration": "5", "aspect_ratio": "9:16",
                                        "generate_audio": False})
        self.assertEqual(self.sim.count("GET", "evil.example"), 0)
        self.assertTrue(self.sim.count("GET", "queue.fal.run/fal-ai/kling-video/requests/"))

    def test_wan_moves_one_picture_and_never_under_quotes(self):
        wan = "fal-ai/wan/v2.2-a14b/image-to-video"
        c = self.center()
        cid = self.connect(c, "fal")
        for size, live, usd in (("720p", 0.01, 0.405), ("480p", 0.01, 0.2025), ("480p", 0.08, 0.405), ("", 0.2, 1.0125)):
            self.sim.fal_price = live
            est = c.estimate(T, cid, "creative", shot("fal", model=wan, images=[image()], resolution=size))
            self.assertAlmostEqual(est["usd"], usd)
        for bad in ({}, {"images": [image(), image(role="last")]}, {"images": [image()], "audio": True},
                    {"images": [image()], "duration": 11}):
            self.refuses(FaultCode.INVALID_INPUT, c.estimate, T, cid, "creative", shot("fal", model=wan, **bad))
        self.sim.fal_price = 0.08
        job = self.finish(c, self.go(c, cid, "fal", model=wan, images=[image()], seed=7))
        self.assertEqual((job["state"], job["problem"]), ("completed", None))
        self.assertAlmostEqual(job["cost_usd"], 0.405)
        post = next(x for x in self.sim.calls if x["method"] == "POST")
        self.assertEqual(post["url"], "https://queue.fal.run/" + wan)
        sent = post["body"]
        self.assertEqual((sent["num_frames"], sent["frames_per_second"], sent["resolution"], sent["aspect_ratio"], sent["seed"]),
                         (81, 16, "720p", "9:16", 7))
        self.assertTrue(sent["image_url"].startswith("data:image/png;base64,"))
        self.assertTrue(sent["enable_safety_checker"] and not sent["enable_prompt_expansion"])

    def test_bedrock_uses_our_job_number_and_oregon(self):
        c = self.center()
        job = self.go(c, self.connect(c, "aws-bedrock"), "aws-bedrock", images=[image(), image(role="last")])
        call = next(x for x in self.sim.calls if x["method"] == "start_async_invoke")
        self.assertEqual(call["url"], "aws://bedrock-runtime.us-west-2")
        self.assertEqual(call["body"]["clientRequestToken"], job["job_id"].replace("_", "-"))
        self.assertEqual(set(call["body"]["modelInput"]["keyframes"]), {"frame0", "frame1"})

    def test_retired_and_unknown_models(self):
        c = self.center()
        cid = self.connect(c, "aws-bedrock")
        exc = self.refuses(FaultCode.UNSUPPORTED_MODEL, c.estimate, T, cid, "creative",
                           shot("aws-bedrock", model="amazon.nova-reel-v1:1"))
        self.assertIn("retired", exc.message)
        self.refuses(FaultCode.UNSUPPORTED_MODEL, c.estimate, T, self.connect(c), "creative", shot(model="gen3a_turbo"))

    def test_incompatible_inputs_are_refused_before_sending(self):
        c = self.center()
        cid = self.connect(c)
        for bad in ({"duration": 30}, {"ratio": "1:1"}, {"prompt": "x" * 1001}, {"prompt": " "}, {"audio": True},
                    {"model": "gen4_turbo"}, {"images": [image(data_b64="AAAA")]}, {"images": [image(), image()]},
                    {"images": [image(data_b64=base64.b64encode(PNG + b"0" * 4_000_000).decode())]}):
            with self.subTest(str(bad)[:60]):
                self.refuses(FaultCode.INVALID_INPUT, c.estimate, T, cid, "creative", shot(**bad))
        self.assertEqual(self.sim.calls, [])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_practice_provider_makes_a_playable_labelled_clip_for_free(self):
        c = ProviderCenter(ByokVault(":memory:"), self.tmp / "out", transport=HttpsTransport(), poll_every=0)
        cid = self.connect(c, "simulator", budget=0)
        with mock.patch.object(ADAPTERS["simulator"], "run_seconds", 0.0):
            job = self.finish(c, self.go(c, cid, "simulator"))
        self.assertEqual((job["state"], job["cost_usd"], job["simulated"]), ("completed", 0.0, True))
        self.assertAlmostEqual(job["asset"]["seconds"], 5, places=1)
        self.assertEqual((job["asset"]["width"], job["asset"]["height"]), (360, 640))
        self.assertEqual(c.connection(T, cid)["status"]["live_generation_verified"]["state"], "not_checked")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs FFmpeg")
    def test_practice_failures(self):
        for scenario, state, code in (("rejected", "failed", "content_rejected"), ("fails", "failed", "vendor_outage"),
                                      ("lost_answer", "unknown", "timeout"), ("no_credit", "failed", "insufficient_credit"),
                                      ("corrupt_video", "completed", "corrupt_media"),
                                      ("link_expired", "completed", "asset_expired"),
                                      ("unknown_status", "unknown", "bad_response")):
            with self.subTest(scenario), mock.patch.object(ADAPTERS["simulator"], "run_seconds", 0.0):
                c = ProviderCenter(ByokVault(":memory:"), self.tmp / "out", transport=HttpsTransport(), poll_every=0)
                cid = self.connect(c, "simulator", budget=0, config={"scenario": scenario})
                job = self.finish(c, self.go(c, cid, "simulator"))
                self.assertEqual((job["state"], job["problem"]["code"]), (state, code))


class VendorTrouble(Base):
    def test_clear_refusals_cost_nothing(self):
        for fault, code in (("401", "invalid_credential"), ("402", "insufficient_credit"), ("403", "permission_denied"),
                            ("429", "rate_limited"), ("503", "vendor_outage")):
            with self.subTest(fault):
                c = self.center(fault)
                cid = self.connect(c)
                job = self.go(c, cid)
                self.assertEqual((job["state"], job["problem"]["code"], job["cost_usd"]), ("failed", code, 0.0))
                self.assertEqual(c.connection(T, cid)["reserved_usd"], 0)
                self.assertNotIn(GOOD_KEY, json.dumps(job))

    def test_lost_answer_holds_the_money_and_is_never_sent_again(self):
        for fault in ("timeout", "500", "garbage"):
            with self.subTest(fault):
                c = self.center(fault)
                cid = self.connect(c)
                job = self.go(c, cid)
                self.assertEqual((job["state"], job["needs_lookup"]), ("unknown", True))
                self.assertAlmostEqual(c.connection(T, cid)["reserved_usd"], 0.6)
                c.refresh(T, job["job_id"], force=True)
                c.resume()
                self.assertEqual(self.sim.count("POST", "text_to_video"), 1)
                self.refuses(FaultCode.UNSUPPORTED_OPERATION, c.look_up, T, job["job_id"])
                self.refuses(FaultCode.CONFLICT, c.cancel, T, job["job_id"])
                closed = c.correct_cost(T, job["job_id"], 0.0)
                self.assertEqual((closed["state"], c.connection(T, cid)["reserved_usd"]), ("expired", 0))

    def test_amazon_lost_answer_is_found_by_our_number(self):
        c = self.center("timeout")
        job = self.go(c, self.connect(c, "aws-bedrock"), "aws-bedrock")
        self.assertEqual(job["state"], "unknown")
        self.sim.fault = ""
        found = self.finish(c, c.look_up(T, job["job_id"]))
        self.assertEqual(found["state"], "completed")
        self.assertEqual(self.sim.count("start_async_invoke", "aws"), 1)

    def test_trouble_while_waiting_is_not_a_failed_job(self):
        for fault in ("poll_500", "odd_status"):
            with self.subTest(fault):
                c = self.center(fault)
                cid = self.connect(c)
                job = c.refresh(T, self.go(c, cid)["job_id"], force=True)
                self.assertNotIn(job["state"], ("failed", "completed"))
                self.assertTrue(job["problem"])
                self.sim.fault = ""
                self.assertEqual(self.finish(c, job)["state"], "completed")

    def test_moderated_job_is_charged_and_an_unreported_cost_is_assumed(self):
        for fault, basis in (("moderated", "reported by Runway"), ("vendor_failed", "assumed"), ("gone", "assumed")):
            with self.subTest(fault):
                c = self.center(fault)
                cid = self.connect(c)
                job = self.finish(c, self.go(c, cid))
                self.assertIn(job["state"], ("failed", "expired"))
                self.assertAlmostEqual(c.connection(T, cid)["used_usd"], 0.6)
                self.assertTrue(job["cost_basis"].startswith(basis))
                self.assertNotIn("private words", json.dumps(job))
                c.correct_cost(T, job["job_id"], 0.1)
                self.assertAlmostEqual(c.connection(T, cid)["used_usd"], 0.1)

    def test_download_trouble_keeps_the_job_and_can_be_tried_again(self):
        for fault, code in (("link_expired", "asset_expired"), ("odd_host", "bad_response")):
            with self.subTest(fault):
                c = self.center(fault)
                job = self.finish(c, self.go(c, self.connect(c)))
                self.assertEqual((job["state"], job["problem"]["code"]), ("completed", code))
                self.assertEqual(self.sim.count("GET", "evil.example"), 0)
                self.sim.fault = ""
                job = c.refresh(T, job["job_id"], force=True)
                self.assertTrue(job["asset"])
                self.assertAlmostEqual(c.connections(T)[0]["used_usd"], 0.6)  # charged once

    def test_price_above_approval_is_stopped(self):
        c = self.center("price_jump")
        job = self.go(c, self.connect(c, budget=100))
        self.assertEqual((job["state"], job["problem"]["code"]), ("canceled", "budget"))
        self.assertEqual(self.sim.count("DELETE", "/v1/tasks/"), 1)

    def test_cancel(self):
        c = self.center()
        cid = self.connect(c, "fal")
        job = c.cancel(T, self.go(c, cid, "fal")["job_id"])
        self.assertEqual((job["state"], job["cost_usd"]), ("canceled", 0.0))
        again = self.finish(c, job)  # a later "finished" from the provider changes nothing
        self.assertEqual(again["state"], "canceled")
        c = self.center()
        job = self.finish(c, self.go(c, self.connect(c)))
        self.assertEqual(c.cancel(T, job["job_id"])["state"], "completed")
        self.assertEqual(self.sim.count("DELETE", "runway"), 0)  # would have deleted the result


class Money(Base):
    def test_off_until_approved_then_limits_hold(self):
        c = self.center()
        cid = self.connect(c, budget=0)
        self.refuses(FaultCode.BUDGET, self.go, c, cid)
        c.approve_budget(T, cid, 5, 1.0)
        self.assertEqual(self.go(c, cid, key="request-0001")["state"], "queued")
        self.refuses(FaultCode.BUDGET, self.go, c, cid, key="request-0002")  # 0.60 held + 0.60 > 1.00 a day
        c.approve_budget(T, cid, 5, 5)
        c.stop_all(T, True)
        self.refuses(FaultCode.BUDGET, self.go, c, cid, key="request-0003")
        self.assertEqual(self.sim.count("POST", "text_to_video"), 1)

    def test_two_at_once_cannot_both_fit(self):
        c = self.center(finish_after=99)
        cid = self.connect(c, budget=1.0)
        ests = [c.estimate(T, cid, "creative", shot(seed=i)) for i in range(6)]
        gate = threading.Barrier(6)

        def one(i):
            gate.wait()
            try:
                return c.submit(T, cid, "creative", shot(seed=i), estimate_id=ests[i]["estimate_id"],
                                approved_max_usd=1, idempotency_key=f"request-{i:04}")["state"]
            except Fault as exc:
                return exc.code.value
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(sorted(pool.map(one, range(6))), ["budget"] * 5 + ["queued"])

    def test_double_click_sends_once(self):
        c = self.center()
        cid = self.connect(c)
        est = c.estimate(T, cid, "creative", shot())
        args = dict(estimate_id=est["estimate_id"], approved_max_usd=1, idempotency_key="request-0001")
        with ThreadPoolExecutor(4) as pool:
            jobs = list(pool.map(lambda _: c.submit(T, cid, "creative", shot(), **args), range(4)))
        self.assertEqual(len({j["job_id"] for j in jobs}), 1)
        self.assertEqual(self.sim.count("POST", "text_to_video"), 1)
        self.refuses(FaultCode.CONFLICT, c.submit, T, cid, "creative", shot(prompt="Other"), **args)

    def test_approval_covers_only_that_exact_shot_and_price(self):
        c = self.center()
        cid = self.connect(c)
        est = c.estimate(T, cid, "creative", shot())["estimate_id"]
        say = lambda spec, cap, key: c.submit(T, cid, "creative", spec, estimate_id=est,  # noqa: E731
                                              approved_max_usd=cap, idempotency_key=key)
        self.refuses(FaultCode.CONFLICT, say, shot(duration=10), 9, "request-0001")
        self.refuses(FaultCode.BUDGET, say, shot(), 0.1, "request-0002")
        say(shot(), 1, "request-0003")
        self.refuses(FaultCode.CONFLICT, say, shot(), 1, "request-0004")  # one approval, one job
        with mock.patch("byok_gateway.center.ESTIMATE_LIFE", -1):
            self.refuses(FaultCode.CONFLICT, self.go, c, cid, key="request-0005")

    def test_unknown_or_old_price_cannot_be_approved(self):
        c = self.center("odd_unit")
        cid = self.connect(c, "fal")
        self.assertFalse(c.estimate(T, cid, "creative", shot("fal"))["can_be_approved"])
        self.refuses(FaultCode.BUDGET, self.go, c, cid, "fal", cap=5)
        for config in ({"s3_uri": "s3://my-bucket/studio"},
                       {"s3_uri": "s3://my-bucket/studio", "usd_per_second": "1", "price_checked": "2020-01-01"}):
            cid = self.connect(c, "aws-bedrock", config=config)
            self.assertIsNone(c.estimate(T, cid, "creative", shot("aws-bedrock"))["usd"])

    def test_real_paid_work_needs_the_spending_record(self):
        c = ProviderCenter(ByokVault(":memory:"), self.tmp, transport=HttpsTransport())
        cid = self.connect(c)
        with mock.patch.object(HttpsTransport, "send", side_effect=AssertionError("must not send")):
            exc = self.refuses(FaultCode.BUDGET, self.go, c, cid)
        self.assertIn("spending record", exc.message)

    @unittest.skipUnless(HAVE_GUARD, "economics/spend (pull request 11) is not merged yet")
    def test_app_spending_record(self):
        from byok_gateway.spending import WORKSPACE, AppGuard
        guard = AppGuard(self.tmp / "spend.db")
        c = self.center(guard=guard)
        cid = self.connect(c)
        job = self.go(c, cid)
        self.assertEqual((job["state"], job["problem"]["code"]), ("failed", "budget"))  # the owner set no limits
        self.assertEqual(self.sim.count("POST", "text_to_video"), 0)
        guard.guard.set_limits(WORKSPACE, set_by="test", per_job=2_000_000, per_project=9_000_000, daily=9_000_000,
                               monthly=9_000_000, concurrent=2)
        used = lambda: guard.guard.status(WORKSPACE)  # noqa: E731
        job = self.go(c, cid, key="request-0002")
        self.assertEqual(used()["held_now"], 600_000)
        self.finish(c, job)
        self.assertEqual((used()["held_now"], used()["used_today"]), (0, 600_000))
        self.sim.fault = "429"
        self.go(c, cid, key="request-0003")
        self.assertEqual(used()["used_today"], 600_000)
        self.sim.fault = "timeout"
        lost = self.go(c, cid, key="request-0004")
        self.assertEqual((used()["held_now"], used()["waiting_on_provider"]), (600_000, 1))
        c.correct_cost(T, lost["job_id"], 0.25)
        self.assertEqual((used()["held_now"], used()["used_today"]), (0, 850_000))
        self.sim.fault, self.sim.polls = "vendor_failed", 0
        odd = self.finish(c, self.go(c, cid, key="request-0005"))
        self.assertEqual(used()["held_now"], 600_000)  # no cost reported, so it stays held
        c.correct_cost(T, odd["job_id"], 0.0)
        self.assertEqual(used()["held_now"], 0)
        self.sim.fault = ""
        tid = self.connect(c, "openrouter")
        c.write(T, tid, "creative", model="demo/writer", messages=[{"role": "user", "content": "Hi"}], max_tokens=50,
                approved_max_usd=1, nonconfidential=True)
        self.assertEqual(used()["used_today"], 850_040)

    @unittest.skipUnless(HAVE_GUARD, "the app's spending record is not in this checkout")
    def test_spending_record_mismatch(self):
        from byok_gateway.spending import WORKSPACE, AppGuard
        guard = AppGuard(self.tmp / "spend.db")
        guard.guard.set_limits(WORKSPACE, set_by="test", per_job=2_000_000, per_project=9_000_000, daily=9_000_000,
                               monthly=9_000_000, concurrent=3)
        c = self.center(guard=guard)
        cid = self.connect(c)
        self.go(c, cid)
        self.sim.made = 0  # the vendor repeats a job number
        job = self.go(c, cid, key="request-0002")
        self.assertEqual(job["state"], "queued")
        self.assertEqual(guard.guard.status(WORKSPACE)["held_now"], 1_200_000)
        guard.finish("never-held", 0.0)
        self.assertEqual(guard.guard.status(WORKSPACE)["paid_work"], "on")
        guard.finish("never-held", 0.5)
        self.assertEqual(guard.guard.status(WORKSPACE)["paid_work"], "stopped")


class Boundary(Base):
    def test_private_material_never_leaves(self):
        c = self.center()
        cid = self.connect(c)
        self.refuses(FaultCode.PRIVATE_MATERIAL, c.estimate, T, cid, "briefings", shot())
        for bad in ({"workspace": "private"}, {"rights": "unknown"}, {"approved": False}, {"approved": "yes"}):
            self.refuses(FaultCode.PRIVATE_MATERIAL, c.estimate, T, cid, "creative", shot(images=[image(**bad)]))
        tid = self.connect(c, "openrouter")
        words = dict(model="demo/writer", messages=[{"role": "user", "content": "Hi"}], max_tokens=50, approved_max_usd=1)
        self.refuses(FaultCode.PRIVATE_MATERIAL, c.write, T, tid, "briefings", nonconfidential=True, **words)
        self.refuses(FaultCode.PRIVATE_MATERIAL, c.write, T, tid, "creative", nonconfidential=False, **words)
        self.assertEqual(self.sim.calls, [])

    def test_estimate_says_what_will_leave_and_sends_none_of_it(self):
        c = self.center()
        est = c.estimate(T, self.connect(c, "fal"), "creative", shot("fal"))
        self.assertEqual(est["leaves_the_studio"]["to"], "fal")
        self.assertNotIn("paper boat", json.dumps(self.sim.calls))
        est = c.estimate(T, self.connect(c), "creative", shot(images=[image()]))
        self.assertEqual(est["leaves_the_studio"]["files"][0]["asset_id"], "ast_1")

    def test_workspaces_are_separate(self):
        c = self.center()
        cid = self.connect(c)
        job = self.go(c, cid)
        for act in (lambda: c.check("other", cid), lambda: c.estimate("other", cid, "creative", shot()),
                    lambda: c.disconnect("other", cid), lambda: c.refresh("other", job["job_id"]),
                    lambda: c.asset("other", job["job_id"]), lambda: c.set_default("other", "creative", "video", cid, "gen4.5")):
            self.refuses(FaultCode.NOT_FOUND, act)
        self.assertEqual((c.connections("other"), c.jobs("other")), ([], []))

    def test_addresses(self):
        hosts = ("api.fal.ai", ".fal.media")
        check_url("https://v3.fal.media/x", hosts)
        for bad in ("http://api.fal.ai/x", "https://api.fal.ai.evil.com/", "https://evilfal.media/", "https://api.fal.ai:8443/",
                    "https://u:p@api.fal.ai/", "https://169.254.169.254/", "file:///etc/passwd", "https://127.0.0.1/", ""):
            with self.subTest(bad):
                self.refuses(FaultCode.BAD_RESPONSE, check_url, bad, hosts)
        for bad in ("http://10.0.0.5/v1", "https://evil.example/v1", "http://127.0.0.1:1/v1?x=1", ""):
            self.refuses(FaultCode.INVALID_INPUT, OpenAICompatible.check_config, {"base_url": bad})
        OpenAICompatible.check_config({"base_url": "http://127.0.0.1:11434/v1"})
        with mock.patch.dict(os.environ, {"BYOK_TEXT_HOSTS": "models.example.com"}):
            OpenAICompatible.check_config({"base_url": "https://models.example.com/v1"})

    def test_long_lived_aws_keys_are_refused(self):
        with mock.patch.dict(os.environ, {"AWS_ACCESS_KEY_ID": "AKIAEXAMPLE", "AWS_SESSION_TOKEN": ""}):
            self.refuses(FaultCode.INVALID_CREDENTIAL, _boto_client, "sts", "us-west-2")
        for bad in ("", "my-bucket", "s3://my-bucket/../x", "https://my-bucket"):
            self.refuses(FaultCode.INVALID_INPUT, BedrockVideo.check_config, {"s3_uri": bad})


class Statuses(Base):
    def test_five_separate_answers(self):
        c = self.center()
        cid = self.connect(c)
        states = lambda: {k: v["state"] for k, v in c.connection(T, cid)["status"].items()}  # noqa: E731
        self.assertEqual(states(), {"configured": "yes", "authenticated": "not_checked", "permissions_verified": "not_checked",
                                    "contract_tested": "not_checked", "live_generation_verified": "not_checked"})
        c.check(T, cid)
        self.assertEqual((states()["authenticated"], states()["permissions_verified"]), ("yes", "unknown"))
        self.assertEqual({x["method"] for x in self.sim.calls}, {"GET"})  # nothing billable
        c.contract_test(T, cid)
        self.assertEqual(states()["contract_tested"], "yes")
        c.rotate(T, cid, "another-key-000000")
        self.assertEqual((states()["authenticated"], states()["contract_tested"]), ("not_checked", "yes"))
        c.check(T, cid)
        self.assertEqual(states()["authenticated"], "no")

    def test_outage_says_unknown_not_no(self):
        c = self.center("503")
        cid = self.connect(c)
        self.assertEqual(c.check(T, cid)["status"]["authenticated"]["state"], "unknown")

    def test_every_adapter_passes_the_built_in_contract_test(self):
        for provider in ADAPTERS:
            with self.subTest(provider):
                ok, detail = run_contract_test(provider)
                self.assertTrue(ok, detail)

    def test_contract_test_can_fail(self):
        with mock.patch.object(simulator, "MP4", b"x"), mock.patch.object(
                ADAPTERS["runway"], "download", lambda *a: b"y"):
            self.assertFalse(run_contract_test("runway")[0])

    def test_add_select_switch_disconnect_without_restart(self):
        c = self.center()
        first, second = self.connect(c), self.connect(c, "fal")
        self.assertEqual(c.set_default(T, "creative", "video", first, "gen4.5")[0]["connection_id"], first)
        self.assertEqual(c.set_default(T, "creative", "video", second, MODEL["fal"])[0]["connection_id"], second)
        self.refuses(FaultCode.INVALID_INPUT, c.set_default, T, "creative", "scripts", first, "gen4.5")
        self.go(c, second, "fal")
        self.refuses(FaultCode.CONFLICT, c.disconnect, T, second)
        c.disconnect(T, second, abandon_jobs=True)
        self.assertEqual((c.defaults(T, "creative"), len(c.connections(T))), ([], 1))
        c.set_enabled(T, first, False)
        self.refuses(FaultCode.PERMISSION_DENIED, c.estimate, T, first, "creative", shot())


class Text(Base):
    WORDS = dict(model="demo/writer", messages=[{"role": "user", "content": "Write an opening"}], max_tokens=100,
                 approved_max_usd=0.01, nonconfidential=True)

    def test_openrouter_privacy_price_cap_and_cost(self):
        c = self.center()
        cid = self.connect(c, "openrouter")
        out = c.write(T, cid, "creative", **self.WORDS)
        self.assertEqual((out["text"], out["cost_usd"], out["cost_known"]), ("Three openings.", 0.00004, True))
        sent = next(x for x in self.sim.calls if x["method"] == "POST")
        self.assertEqual(sent["body"]["provider"], {
            "data_collection": "deny", "zdr": True, "allow_fallbacks": False, "require_parameters": True,
            "max_price": {"prompt": 1.0, "completion": 2.0}})
        self.assertFalse({"HTTP-Referer", "X-Title", "X-OpenRouter-Title"} & set(sent["headers"]))
        self.assertNotIn("Write an opening", json.dumps(c.vault.get_audit_log(T)))
        self.refuses(FaultCode.BUDGET, c.write, T, cid, "creative", **{**self.WORDS, "approved_max_usd": 0.0})
        self.refuses(FaultCode.BUDGET, c.write, T, cid, "creative", **{**self.WORDS, "model": "not/listed"})

    def test_error_inside_a_success_keeps_the_hold_as_spent(self):
        c = self.center("error_in_200")
        cid = self.connect(c, "openrouter")
        exc = self.refuses(FaultCode.VENDOR_OUTAGE, c.write, T, cid, "creative", **self.WORDS)
        self.assertNotIn("private words", exc.message)
        self.assertGreater(c.connection(T, cid)["used_usd"], 0)

    def test_openai_needs_a_price_and_a_local_server_is_free(self):
        c = self.center()
        self.refuses(FaultCode.BUDGET, c.write, T, self.connect(c, "openai"), "creative", **self.WORDS)
        priced = self.connect(c, "openai", config={"usd_per_million_in": "1", "usd_per_million_out": "2", "price_checked": TODAY})
        self.assertAlmostEqual(c.write(T, priced, "creative", **self.WORDS)["cost_usd"], 0.00004)
        self.assertEqual(self.sim.calls[-1]["body"]["max_completion_tokens"], 100)
        local = self.connect(c, "openai-compatible", budget=0, config={"base_url": "http://127.0.0.1:11434/v1"})
        self.assertEqual(c.write(T, local, "creative", **{**self.WORDS, "approved_max_usd": 0})["cost_usd"], 0.0)


class Callbacks(Base):
    def signed(self, key, body, when=None, rid=simulator.FAL_ID):
        ts = str(int(when or time.time()))
        msg = "\n".join((rid, "user", ts, hashlib.sha256(body).hexdigest())).encode()
        return {"X-Fal-Webhook-Request-Id": rid, "X-Fal-Webhook-User-Id": "user", "X-Fal-Webhook-Timestamp": ts,
                "X-Fal-Webhook-Signature": key.sign(msg).hex()}

    def test_only_genuine_callbacks_and_replays_change_nothing(self):
        c = self.center(finish_after=0)
        key = Ed25519PrivateKey.generate()
        self.sim.jwks = {"keys": [{"x": "bad"}, {"x": base64.urlsafe_b64encode(
            key.public_key().public_bytes_raw()).decode().rstrip("=")}]}
        cid = self.connect(c, "fal")
        job = self.go(c, cid, "fal")
        body = json.dumps({"request_id": simulator.FAL_ID, "status": "ERROR"}).encode()  # claims failure; we ask fal
        good = self.signed(key, body)
        for headers, sent in (({}, body), (good, body + b" "), (self.signed(key, body, time.time() - 400), body),
                              (self.signed(Ed25519PrivateKey.generate(), body), body),
                              (self.signed(key, body, rid="other-request"), body)):
            self.refuses(FaultCode.PERMISSION_DENIED, c.callback, "fal", headers, sent)
        self.assertEqual(c.jobs(T)[0]["state"], "queued")
        c.callback("fal", good, body)
        c.callback("fal", good, body)
        self.assertEqual(c.jobs(T)[0]["state"], "completed")
        self.assertAlmostEqual(c.connection(T, cid)["used_usd"], 0.5)
        self.assertEqual(c.jobs(T)[0]["job_id"], job["job_id"])
        self.refuses(FaultCode.UNSUPPORTED_OPERATION, c.callback, "runway", good, body)


class Storage(Base):
    def test_restart_keeps_connections_encrypted_and_picks_up_jobs(self):
        home = self.tmp / "home"
        with mock.patch.dict(os.environ, {"BYOK_MASTER_KEY_B64": ""}):
            sim = VendorSim()
            c = ProviderCenter(open_vault(home), self.tmp / "out", transport=sim, poll_every=0)
            cid = self.connect(c)
            job = self.go(c, cid)
            sim.polls = 9
            c.vault.conn.close()
            self.assertNotIn(GOOD_KEY.encode(), (home / "vault.db").read_bytes())
            if os.name == "posix":
                self.assertEqual((home / "master.key").stat().st_mode & 0o777, 0o600)
            c = ProviderCenter(open_vault(home), self.tmp / "out", transport=sim, poll_every=0)
            c.resume()
            self.assertEqual(c.jobs(T)[0]["state"], "completed")
            self.assertEqual(sim.count("POST", "text_to_video"), 1)
            self.assertEqual(c.jobs(T)[0]["job_id"], job["job_id"])
            c.vault.conn.close()
            (home / "master.key").rename(home / "kept")
            with self.assertRaises(ByokError):
                open_vault(home)
            (home / "master.key").write_bytes(base64.b64encode(b"x" * 32))
            with self.assertRaises(ByokError):
                open_vault(home)

    def test_key_shows_nowhere(self):
        c = self.center()
        cid = self.connect(c)
        c.check(T, cid)
        job = self.finish(c, self.go(c, cid))
        seen = json.dumps([c.connections(T), c.jobs(T), c.catalog(), c.vault.get_audit_log(T), job])
        self.assertNotIn(GOOD_KEY, seen)
        self.assertNotIn("paper boat", seen)
        self.assertNotIn("_jwt", seen)
        self.assertNotIn(GOOD_KEY, json.dumps([x["headers"] for x in self.sim.calls if "cloudfront" in x["url"]]))


class Web(Base):
    def setUp(self):
        super().setUp()
        self.c = self.center()
        self.web = TestClient(create_app(self.c.vault, center=self.c, auto_bootstrap_env=False),
                              base_url="http://127.0.0.1:8791")

    def test_whole_path_over_http(self):
        w = self.web
        r = w.post("/v1/connections", json={"provider": "runway", "api_key": GOOD_KEY})
        self.assertEqual(r.status_code, 201)
        self.assertNotIn(GOOD_KEY, r.text)
        cid = r.json()["connection_id"]
        w.put(f"/v1/connections/{cid}/budget", json={"monthly_usd": 5, "daily_usd": 5})
        ask = {"connection_id": cid, "workspace": "creative", "shot": shot()}
        est = w.post("/v1/estimates", json=ask).json()
        job = w.post("/v1/jobs", json={**ask, "estimate_id": est["estimate_id"], "approved_max_usd": est["usd"],
                                       "idempotency_key": "request-0001"}).json()
        for _ in range(3):
            job = w.get(f"/v1/jobs/{job['job_id']}").json()
        self.assertEqual(job["state"], "completed")
        self.assertEqual(w.get(f"/v1/jobs/{job['job_id']}/video").content, simulator.MP4)
        self.assertEqual(w.get("/v1/jobs/job_nope").status_code, 404)
        self.assertEqual(w.delete(f"/v1/connections/{cid}").json(), {"disconnected": True})

    def test_bad_input_does_not_repeat_the_key(self):
        for path, body in (("/v1/connections", {"provider": ["x"], "api_key": GOOD_KEY}),
                           ("/connections", {"name": "", "provider": "openai", "api_key": GOOD_KEY}),
                           ("/v1/connections", {"provider": "runway", "api_key": GOOD_KEY + " x"})):
            r = self.web.post(path, json=body, headers={"X-Tenant-Id": T})
            self.assertGreaterEqual(r.status_code, 400)
            self.assertNotIn(GOOD_KEY, r.text)

    def test_other_sites_and_hosts_are_refused(self):
        for headers in ({"Host": "evil.example"}, {"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(self.web.get("/v1/connections", headers=headers).status_code, 403)
        with mock.patch.dict(os.environ, {"BYOK_GATEWAY_TOKEN": "t0ken"}):
            self.assertEqual(self.web.get("/v1/connections").status_code, 401)
            self.assertEqual(self.web.get("/v1/connections", headers={"X-Gateway-Token": "t0ken"}).status_code, 200)

    def test_older_path_cannot_send_a_key_elsewhere_or_spend_unapproved(self):
        h = {"X-Tenant-Id": T}
        cid = self.web.post("/connections", headers=h, json={"name": "M", "provider": "meta-muse", "api_key": GOOD_KEY}
                            ).json()["connection_id"]
        r = self.web.post(f"/connections/{cid}/test", headers=h, json={"base_url_override": "http://127.0.0.1:9"})
        self.assertEqual((r.status_code, "address" in r.text), (404, True))
        r = self.web.post("/generate", headers=h, json={"connection_id": cid, "prompt": "x"})
        self.assertEqual(r.status_code, 402)

    def test_real_start_up(self):
        with mock.patch.dict(os.environ, {"BYOK_DATA_DIR": str(self.tmp / "data"), "MODEL_API_KEY": "", "BYOK_MASTER_KEY_B64": ""}):
            with TestClient(create_local_app(), base_url="http://localhost") as w:
                self.assertEqual(w.get("/v1/connections").json()["paid_work_available"], HAVE_GUARD)
                names = {p["provider"] for p in w.get("/v1/catalog").json()["providers"]}
                self.assertEqual(names, set(ADAPTERS))

    def test_state_words_match_the_contract(self):
        self.assertEqual({s.value for s in JobState},
                         {"queued", "running", "completed", "failed", "canceled", "expired", "unknown"})


if __name__ == "__main__":
    unittest.main()
