import multiprocessing
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from economics.spend import estimate as e
from economics.spend.guard import Conflict, NotApproved, OverLimit, SpendGuard, Stopped

DAY = date(2027, 1, 2)
BOOK = {"max_age_days": 90, "prices": {"clip": {"usd": "1", "unit": "clip", "checked": "2027-01-01"}}}


def one(quantity=1, **kw):
    return e.quote([e.line("Clip", "clip", quantity, **kw)], provider="sim", model="m", prices=BOOK, today=DAY)


def race(path, n, barrier, results):
    guard, q = SpendGuard(path), one()
    barrier.wait()
    try:
        guard.reserve(f"job{n}", workspace="w", project="p", quote=q, approved=q["fingerprint"])
        results.put("yes")
    except OverLimit:
        results.put("no")


class Estimate(unittest.TestCase):
    def test_retries_raise_the_maximum_not_the_expected_cost(self):
        q = one(2, variants=3, max_attempts=2)
        self.assertEqual((q["known_expected"], q["maximum"]), (6 * e.MICRO, 12 * e.MICRO))

    def test_missing_and_old_prices_are_unknown_never_free(self):
        missing = e.quote([e.line("x", "nope", 1)], provider="p", model="m", prices=BOOK, today=DAY)
        old = e.quote([e.line("x", "clip", 1)], provider="p", model="m", prices=BOOK, today=date(2027, 6, 1))
        for q in (missing, old):
            self.assertIsNone(q["maximum"])
            self.assertEqual(len(q["unknown"]), 1)

    def test_revision_prices_only_the_changed_scene(self):
        lines = [e.line("Clip", "clip", 1, scene=s) for s in ("a", "b", "c")]
        q = e.quote(lines, provider="p", model="m", prices=BOOK, only_scenes={"b"}, today=DAY)
        self.assertEqual(q["maximum"], e.MICRO)
        self.assertEqual(list(q["by_scene"]), ["b"])

    def test_tiny_costs_round_up_and_floats_stay_exact(self):
        self.assertEqual(e.micros("0.0000001"), 1)
        self.assertEqual(e.micros(0.1), 100000)
        for bad in ("-1", "NaN", "Infinity"):
            with self.assertRaises(ValueError):
                e.micros(bad)

    def test_shipped_prices_cover_the_cloud_render_and_voice(self):
        q = e.quote(e.cloud_render(25) + e.cloud_voice("a" * 400), provider="aws", model="ohio", today=DAY)
        self.assertEqual(q["unknown"], [])
        # 25 s x 2.9375 GB x 0.0000166667 = 0.001224; disk 0.000002; start 0.0000002; voice 800 x 0.000004 = 0.0032
        self.assertEqual(q["maximum"], 1224 + 2 + 1 + 3200)

    def test_local_work_is_free_and_known(self):
        q = e.quote([e.line("Draw", "local.compute_second", 90)], provider="local", model="studio", today=date(2030, 1, 1))
        self.assertEqual((q["maximum"], q["unknown"]), (0, []))

    def test_gpu_test_run_has_a_known_ceiling(self):
        run = e.quote(e.gpu_run(65), provider="aws", model="wan2.2", today=date(2027, 1, 2))
        models = e.quote(e.gpu_models(90), provider="aws", model="wan2.2", today=date(2027, 1, 2))
        self.assertEqual(run["unknown"] + models["unknown"], [])
        self.assertLess(run["maximum"], 2_100_000)
        self.assertLess(run["maximum"] + models["maximum"], 4 * e.MICRO)


class Guard(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name) / "spend.db"
        self.now = datetime(2027, 1, 31, 12, tzinfo=timezone.utc).timestamp()
        self.guard = SpendGuard(self.path, clock=lambda: self.now)

    def limits(self, dollars=5, **kw):
        m = dollars * e.MICRO
        self.guard.set_limits("w", set_by="owner", **{**dict(per_job=m, per_project=m, daily=m, monthly=m, concurrent=10), **kw})

    def reserve(self, key, quantity=1, project="p", workspace="w", **kw):
        q = one(quantity)
        return self.guard.reserve(key, workspace=workspace, project=project, quote=q, approved=q["fingerprint"], **kw)

    def charge(self, key, actual):
        self.guard.start(key)
        self.guard.sent(key, "vendor-" + key)
        return self.guard.settle(key, actual)

    def test_paid_work_is_off_until_the_owner_sets_a_budget(self):
        with self.assertRaisesRegex(OverLimit, "off"):
            self.reserve("a")
        self.assertEqual(self.guard.status("w")["paid_work"], "off")
        self.limits()
        self.assertTrue(self.reserve("a")["created"])
        with self.assertRaises(OverLimit):
            self.reserve("b", workspace="another")

    def test_separate_processes_cannot_pass_the_cap_together(self):
        self.limits(3)
        ctx = multiprocessing.get_context("spawn")
        barrier, results = ctx.Barrier(8), ctx.Queue()
        # Real clock here: the children use their own guard, and held money counts in every period.
        workers = [ctx.Process(target=race, args=(str(self.path), n, barrier, results)) for n in range(8)]
        for w in workers:
            w.start()
        answers = [results.get(timeout=60) for _ in workers]
        for w in workers:
            w.join()
        self.assertEqual(answers.count("yes"), 3)
        self.assertEqual(self.guard.status("w")["held_now"], 3 * e.MICRO)

    def test_double_click_reserves_and_sends_once(self):
        self.limits()
        self.assertTrue(self.reserve("a")["created"])
        self.assertFalse(self.reserve("a")["created"])
        self.guard.start("a")
        with self.assertRaises(Conflict):
            self.guard.start("a")
        with self.assertRaises(Conflict):
            self.reserve("a", quantity=2)
        self.assertEqual(self.guard.status("w")["held_now"], e.MICRO)

    def test_changed_or_unknown_quote_is_refused(self):
        self.limits()
        old, new = one(1), one(2)
        with self.assertRaises(NotApproved):
            self.guard.reserve("a", workspace="w", project="p", quote=new, approved=old["fingerprint"])
        tampered = {**old, "maximum": 1}
        with self.assertRaises(NotApproved):
            self.guard.reserve("a", workspace="w", project="p", quote=tampered, approved=old["fingerprint"])
        unknown = e.quote([e.line("x", "nope", 1)], provider="p", model="m", prices=BOOK, today=DAY)
        with self.assertRaises(NotApproved):
            self.guard.reserve("a", workspace="w", project="p", quote=unknown, approved=unknown["fingerprint"])

    def test_each_cap_is_enforced(self):
        self.limits(per_job=e.MICRO)
        with self.assertRaisesRegex(OverLimit, "one job"):
            self.reserve("a", 2)
        self.limits(per_project=e.MICRO)
        self.reserve("x")
        self.charge("x", e.MICRO)
        with self.assertRaisesRegex(OverLimit, "project"):
            self.reserve("b")
        self.limits(daily=e.MICRO)
        with self.assertRaisesRegex(OverLimit, "today"):
            self.reserve("b", project="q")
        self.limits(monthly=e.MICRO)
        with self.assertRaisesRegex(OverLimit, "month"):
            self.reserve("b", project="q")
        self.limits(concurrent=1)
        self.reserve("b", project="q")
        with self.assertRaisesRegex(OverLimit, "still running"):
            self.reserve("c", project="q")

    def test_day_and_month_reset_but_held_money_still_counts(self):
        self.limits(2, per_project=100 * e.MICRO)
        self.reserve("a")
        self.charge("a", e.MICRO)
        self.reserve("b")
        self.guard.start("b")
        with self.assertRaises(OverLimit):
            self.reserve("c")
        self.now += 86400  # 1 February
        self.assertEqual(self.guard.status("w")["used_this_month"], e.MICRO)
        self.reserve("c")
        with self.assertRaises(OverLimit):
            self.reserve("d")

    def test_lost_job_keeps_its_money_and_cannot_be_retried_until_settled(self):
        self.limits()
        self.reserve("a")
        self.guard.start("a")
        self.now += 7200
        self.assertEqual([j["key"] for j in self.guard.sweep()["ask_provider"]], ["a"])
        self.assertEqual(self.guard.status("w")["held_now"], e.MICRO)
        with self.assertRaises(Conflict):
            self.guard.release("a")
        with self.assertRaises(Conflict):
            self.reserve("b", retry_of="a")
        self.guard.release("a", provider_confirmed_no_charge=True)
        self.assertEqual(self.reserve("b", retry_of="a")["attempt"], 2)

    def test_unsent_reservation_expires_free(self):
        self.limits()
        self.reserve("a")
        self.now += 1000
        self.assertEqual(self.guard.sweep()["expired"], ["a"])
        self.assertEqual(self.guard.status("w")["held_now"], 0)
        with self.assertRaises(Conflict):
            self.guard.start("a")

    def test_tries_are_limited_and_failed_work_still_costs(self):
        self.limits(attempts=2)
        self.reserve("a")
        self.charge("a", 400000)
        self.reserve("b", retry_of="a")
        with self.assertRaises(Conflict):
            self.reserve("b2", retry_of="a")
        self.charge("b", 600000)
        with self.assertRaisesRegex(OverLimit, "tries"):
            self.reserve("c", retry_of="b")
        self.guard.accept("b", 5)
        report = self.guard.report("w", "p")
        self.assertEqual((report["spent"], report["accepted"], report["per_accepted_clip"], report["per_finished_minute"]),
                         (1000000, 1, 1000000, 12000000))

    def test_settling_twice_counts_once_and_a_different_charge_is_refused(self):
        self.limits()
        self.reserve("a")
        self.charge("a", 5)
        self.guard.settle("a", 5)
        with self.assertRaises(Conflict):
            self.guard.settle("a", 6)
        self.assertEqual(self.guard.report("w")["spent"], 5)

    def test_overcharge_is_recorded_and_stops_everything(self):
        self.limits()
        self.reserve("a")
        self.reserve("b")
        self.charge("a", 2 * e.MICRO)
        self.assertEqual(self.guard.report("w")["spent"], 2 * e.MICRO)
        with self.assertRaises(Stopped):
            self.guard.start("b")
        with self.assertRaises(Stopped):
            self.reserve("c")

    def test_stop_survives_restart_and_still_lets_results_settle(self):
        self.limits()
        self.reserve("a")
        self.guard.start("a")
        self.guard.emergency_stop("Owner pressed stop")
        again = SpendGuard(self.path, clock=lambda: self.now)
        self.assertEqual(again.status("w")["paid_work"], "stopped")
        self.assertEqual(again.settle("a", 7)["state"], "settled")
        again.resume("owner")
        self.assertEqual(again.status("w")["paid_work"], "on")

    def test_one_vendor_job_cannot_settle_two_reservations(self):
        self.limits()
        for key in "ab":
            self.reserve(key)
            self.guard.start(key)
        self.guard.sent("a", "v1")
        with self.assertRaises(Conflict):
            self.guard.sent("b", "v1")


if __name__ == "__main__":
    unittest.main()
