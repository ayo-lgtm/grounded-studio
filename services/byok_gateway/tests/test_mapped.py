"""A video service the person describes themselves. Offline: nothing is contacted."""
import json
import unittest

from byok_gateway.contract import FaultCode
from byok_gateway.simulator import GOOD_KEY, SAMPLE_MAPPING, run_contract_test
from byok_gateway.tests.test_provider_center import T, Base

try:
    from byok_gateway.spending import AppGuard
    import economics.spend.guard  # noqa: F401
    GUARD = True
except ModuleNotFoundError:
    GUARD = False


class Described(Base):
    def made(self, fault="", change=None, **kw):
        m = {**SAMPLE_MAPPING, **(change or {})}
        c = self.center(fault, **kw)
        self.sim.mapping = m
        return c, self.connect(c, "mapped", config={"mapping": json.dumps(m)})

    def run_one(self, c, cid, prompt="A paper boat"):
        spec = {"model": "paper-1", "prompt": prompt, "duration": 5, "ratio": "9:16"}
        e = c.estimate(T, cid, "creative", spec)
        return c.submit(T, cid, "creative", spec, estimate_id=e["estimate_id"], approved_max_usd=e["usd"], idempotency_key="request-0001", project="p")

    def test_from_price_to_file(self):
        c, cid = self.made()
        row = c.connection(T, cid)
        self.assertEqual((row["label"], row["models"][0]["id"]), ("Example Video (api.example.com)", "paper-1"))
        job = self.finish(c, self.run_one(c, cid, 'Say "{{model}}", "x": 1}'))
        self.assertEqual((job["state"], job["problem"], job["cost_usd"]), ("completed", None, 0.5))
        sent = next(x for x in self.sim.calls if x["method"] == "POST")
        self.assertEqual(sent["body"], {"model": "paper-1", "input": {"text": 'Say "{{model}}", "x": 1}'}, "options": [5, "9:16"]})
        for call in self.sim.calls:
            self.assertEqual(GOOD_KEY in json.dumps(call["headers"]), "api.example.com" in call["url"])

    def test_key_check_is_not_fooled_by_an_open_page(self):
        c, cid = self.made()
        self.assertEqual(c.check(T, cid)["status"]["authenticated"]["state"], "yes")
        c, cid = self.made("open_page")
        self.assertEqual(c.check(T, cid)["status"]["authenticated"]["state"], "unknown")
        c, cid = self.made(change={"check_url": ""})
        self.assertEqual(c.check(T, cid)["status"]["authenticated"]["state"], "unknown")
        self.assertEqual(self.sim.calls, [])

    def test_trouble(self):
        for fault, state, words in (("odd_status", "unknown", "status word"), ("vendor_failed", "failed", "could not finish"), ("odd_host", "completed", "evil.example.com"), ("timeout", "unknown", "will not be sent again")):
            with self.subTest(fault):
                c, cid = self.made(fault)
                job = self.finish(c, self.run_one(c, cid))
                self.assertEqual(job["state"], state)
                self.assertIn(words, job["problem"]["message"])
                self.assertFalse([x for x in self.sim.calls if "evil" in x["url"]])
                self.assertEqual(self.sim.count("POST", "/v1/videos"), 1)

    def test_no_price_means_no_job(self):
        c, cid = self.made(change={"usd_per_second": "", "price_checked": ""})
        e = c.estimate(T, cid, "creative", {"model": "paper-1", "prompt": "A boat", "duration": 5, "ratio": "9:16"})
        self.assertEqual((e["usd"], e["can_be_approved"]), (None, False))

    def test_unsafe_or_unclear_descriptions_are_refused(self):
        body = SAMPLE_MAPPING["body"]
        bad = [{"start_url": u} for u in ("http://api.example.com/v1", "https://127.0.0.1/v1", "https://localhost/v1", "https://studio.internal/v1", "https://a:b@api.example.com/v1",
                                          "https://api.example.com:8443/v1", "https://other.example.com/v1", "https://169.254.169.254/latest", "file:///c:/x", "https://api.example.com/a b")]
        bad += [{"status_url": "https://api.example.com/v1/videos"}, {"status_url": "https://{id}.example.com/v1"}, {"check_url": "https://evil.example.net/me"},
                {"key_header": "Host"}, {"key_header": "X-Key\r\nX-Evil"}, {"key_prefix": "Bearer\r\n"}, {"id_at": "__import__('os')"}, {"done": []}, {"failed": ["succeeded"]},
                {"file_hosts": []}, {"file_hosts": ["*"]}, {"file_hosts": [".com"]}, {"file_hosts": ["10.0.0.1"]}, {"seconds": [0]}, {"seconds": [True]}, {"seconds": [9999]}, {"shapes": ["wide"]},
                {"body": {"model": "{{model}}", "text": "fixed", "n": "{{seconds}}"}}, {"body": {**body, "x": "{{key}}"}}, {"body": {**body, "options": ["{{shape}}"]}}, {"body": {**body, "options": ["{{seconds}}"]}},
                {"body": {**body, "input": "Make: {{prompt}}"}}, {"body": "text"}, {"usd_per_second": "0"}, {"usd_per_second": "-1"}, {"price_checked": "yesterday"}, {"docs_page": "javascript:alert(1)"}, {"surprise": 1}]
        c = self.center()
        for change in bad:
            with self.subTest(change):
                self.refuses(FaultCode.INVALID_INPUT, c.connect, T, "mapped", "Mine", GOOD_KEY, {"mapping": json.dumps({**SAMPLE_MAPPING, **change})})
        self.refuses(FaultCode.INVALID_INPUT, c.connect, T, "mapped", "Mine", GOOD_KEY, {"mapping": "{"})
        self.refuses(FaultCode.INVALID_INPUT, c.connect, T, "mapped", "Mine", GOOD_KEY, {})
        self.assertEqual(c.connections(T), [])

    def test_contract_test_uses_the_persons_own_description(self):
        other = {**SAMPLE_MAPPING, "key_header": "x-api-key", "key_prefix": "", "check_url": "", "working": [], "id_at": "0.job", "state_at": "state", "video_at": "result.1", "file_hosts": [".cdn.example.com"], "shapes": ["9:16"]}
        ok, detail = run_contract_test("mapped", {"mapping": json.dumps(other)})
        self.assertTrue(ok, detail)

    @unittest.skipUnless(GUARD, "needs the spending record")
    def test_the_app_limits_cover_it(self):
        c, cid = self.made(guard=AppGuard(self.tmp / "spend.db"))
        self.sim.simulated = False
        job = self.run_one(c, cid)
        self.assertEqual(self.sim.count("POST", "/v1/videos"), 0)
        self.assertEqual(job["problem"]["code"], "budget")


if __name__ == "__main__":
    unittest.main()
