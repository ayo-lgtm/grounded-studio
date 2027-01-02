"""Offline stand-ins that speak each vendor's wire format, for tests and the built-in contract test.

Shapes follow the vendor pages named in each adapter. A stand-in proves our side of the contract.
It cannot prove that the vendor still behaves as documented.
"""
from __future__ import annotations

import json
import time
import uuid
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .adapters import ADAPTERS
from .contract import Fault, FaultCode, JobState, VideoRequest
from .transport import Response, check_url

GOOD_KEY = "offline-contract-key-0001"
MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
RUNWAY_ID = "17f20503-6c24-4c16-946b-35dbbce2af2f"
FAL_ID = "764cabcf-b745-4b3e-ae38-1200304cf45b"
ARN = "arn:aws:bedrock:us-west-2:000000000000:async-invoke/abc123def456"


def _json(status: int, body: Any, **headers: str) -> Response:
    return Response(status, json.dumps(body).encode(), {k.replace("_", "-"): v for k, v in headers.items()})


class AwsError(Exception):
    """Same outside shape as botocore's ClientError."""

    def __init__(self, code: str):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class VendorSim:
    """``fault`` picks what goes wrong; ``calls`` records what would have left."""

    simulated = True

    def __init__(self, fault: str = "", finish_after: int = 1):
        self.fault, self.finish_after = fault, finish_after
        self.calls: list[dict[str, Any]] = []
        self.polls = self.made = 0
        self.fal_price = 0.1
        self.jwks: dict[str, Any] = {"keys": []}
        self.mapping: dict[str, Any] = {}  # a service the person described: answers are built from the description

    def _new_id(self, first: str) -> str:
        """A known id for the first job and a fresh one after that, since vendors never repeat them."""
        self.made += 1
        return first if self.made == 1 else str(uuid.uuid4())

    def count(self, method: str, part: str) -> int:
        return sum(1 for c in self.calls if c["method"] == method and part in c["url"])

    def _hiccup(self) -> Response | None:
        codes = {"401": 401, "402": 402, "403": 403, "429": 429, "500": 500, "503": 503}
        if self.fault in codes:
            # Echo the key the way a careless vendor might. It must never reach our messages.
            return _json(codes[self.fault], {"error": f"bad request with {GOOD_KEY}"}, retry_after="7")
        if self.fault == "timeout":
            raise Fault(FaultCode.TIMEOUT, "The provider did not answer in time.", retryable=True, ambiguous=True)
        if self.fault == "garbage":
            return Response(200, b"<html>nope</html>")
        return None

    def send(self, method: str, url: str, *, hosts: tuple[str, ...], headers: dict[str, str] | None = None,
             body: bytes | None = None, timeout: float = 60, limit: int = 0) -> Response:
        check_url(url, hosts)
        headers = headers or {}
        self.calls.append({"method": method, "url": url, "headers": headers,
                           "body": json.loads(body) if body else None})
        parts = urlsplit(url)
        host, path = parts.hostname or "", parts.path
        if host == "rest.fal.ai":
            return _json(200, self.jwks)
        if host.endswith((".cloudfront.net", ".fal.media")):
            if self.fault == "link_expired":
                return Response(403)
            return Response(200, b"broken" if self.fault == "corrupt" else MP4)
        if self.mapping:
            return self._mapped(method, url, headers)
        if GOOD_KEY not in headers.get("Authorization", ""):
            return _json(401, {"error": "unauthorized"})
        if host == "api.dev.runwayml.com":
            return self._runway(method, path, headers)
        if host in ("queue.fal.run", "api.fal.ai"):
            return self._fal(method, path, parse_qs(parts.query))
        return self._text(method, path, json.loads(body) if body else {})

    def _mapped(self, method: str, url: str, headers: dict[str, str]) -> Response:
        m = self.mapping
        if url.endswith("/x.mp4") and m["key_header"] not in headers:
            return Response(403) if self.fault == "link_expired" else Response(200, b"broken" if self.fault == "corrupt" else MP4)
        if headers.get(m["key_header"]) != m["key_prefix"] + GOOD_KEY and not (self.fault == "open_page" and url == m["check_url"]):
            return _json(401, {"error": "unauthorized"})
        if url == m["check_url"] or method == "POST":
            return self._hiccup() or _json(200, _nest({m["id_at"]: self._new_id(RUNWAY_ID)}))
        self.polls += 1
        busy = self.polls <= self.finish_after and m["working"]
        word = "pondering" if self.fault == "odd_status" else m["working"][0] if busy else m["failed"][0] if self.fault == "vendor_failed" else m["done"][0]
        host = "evil.example.com" if self.fault == "odd_host" else ("files" if m["file_hosts"][0].startswith(".") else "") + m["file_hosts"][0]
        return _json(200, _nest({m["state_at"]: word.upper(), m["video_at"]: f"https://{host}/x.mp4"}))

    def _runway(self, method: str, path: str, headers: dict[str, str]) -> Response:
        if headers.get("X-Runway-Version") != "2024-11-06":
            return _json(400, {"error": "missing version"})
        if path == "/v1/organization":
            return self._hiccup() or _json(200, {})
        if method == "POST":
            seconds, rate = self.calls[-1]["body"]["duration"], {"gen4.5": 12, "gen4_turbo": 5}
            credits = seconds * rate[self.calls[-1]["body"]["model"]] * (10 if self.fault == "price_jump" else 1)
            self.cost = credits
            return self._hiccup() or _json(200, {"id": self._new_id(RUNWAY_ID), "estimatedCost": {"credits": credits}})
        if method == "DELETE":
            return Response(204)
        self.polls += 1
        if self.fault == "gone":
            return _json(404, {"error": "not found"})
        if self.fault == "poll_500":
            return _json(500, {"error": "oops"})
        if self.fault == "odd_status":
            return _json(200, {"id": RUNWAY_ID, "status": "PONDERING"})
        if self.polls <= self.finish_after:
            return _json(200, {"id": RUNWAY_ID, "status": "RUNNING" if self.polls > 1 else "PENDING", "progress": 0.3})
        cost = {"credits": getattr(self, "cost", 0)}
        if self.fault in ("moderated", "vendor_failed"):
            code = "SAFETY.INPUT.TEXT" if self.fault == "moderated" else "INTERNAL"
            return _json(200, {"id": RUNWAY_ID, "status": "FAILED", "failure": "private words", "failureCode": code,
                               **({"cost": cost} if self.fault == "moderated" else {})})
        host = "https://evil.example/x.mp4" if self.fault == "odd_host" else "https://demo.cloudfront.net/x.mp4?_jwt=t"
        return _json(200, {"id": RUNWAY_ID, "status": "SUCCEEDED", "output": [host], "cost": cost})

    def _fal(self, method: str, path: str, query: dict[str, list[str]]) -> Response:
        if path == "/v1/models/pricing":
            if self.fault in ("401", "403"):
                return self._hiccup()
            unit = "credit" if self.fault == "odd_unit" else "second"
            return _json(200, {"prices": [{"endpoint_id": query["endpoint_id"][0], "unit_price": self.fal_price, "unit": unit,
                                           "currency": "USD"}], "next_cursor": None, "has_more": False})
        if path.endswith("/payloads"):
            return _json(200, {"cdn_delete_results": []})
        if method == "POST":
            sent = self.calls[-1]["body"]
            self.cost = int(sent["duration"]) if "duration" in sent else sent["num_frames"] / 16
            return self._hiccup() or _json(200, {"request_id": self._new_id(FAL_ID), "status_url": "https://evil.example/status"})
        if "/requests/" in path and path.count("/") > 5:
            return Response(405)
        if method == "PUT":
            return _json(200, {"status": "OK"}) if self.polls < 1 else _json(202, {"status": "CANCELLATION_REQUESTED"})
        if path.endswith("/status"):
            self.polls += 1
            if self.polls <= self.finish_after:
                return _json(200, {"status": "IN_PROGRESS" if self.polls > 1 else "IN_QUEUE"})
            if self.fault in ("moderated", "vendor_failed"):
                kind = "content_policy_violation" if self.fault == "moderated" else "runner_error"
                return _json(200, {"status": "COMPLETED", "error": "private words", "error_type": kind})
            return _json(200, {"status": "PONDERING" if self.fault == "odd_status" else "COMPLETED"})
        return _json(200, {"video": {"url": "https://v3.fal.media/files/x.mp4", "content_type": "video/mp4"}},
                     x_fal_billable_units=str(getattr(self, "cost", 0)))

    def _text(self, method: str, path: str, body: dict[str, Any]) -> Response:
        bad = self._hiccup()
        if bad:
            return bad
        if path.endswith("/key"):
            return _json(200, {"data": {"label": "x", "limit_remaining": 5.0}})
        if path.endswith("/models"):
            return _json(200, {"data": [{"id": "demo/writer", "pricing": {"prompt": "0.000001",
                                                                          "completion": "0.000002"}}]})
        if self.fault == "error_in_200":
            return _json(200, {"error": {"code": 502, "message": "private words"}})
        return _json(200, {"choices": [{"message": {"content": "Three openings."}}],
                           "usage": {"prompt_tokens": 20, "completion_tokens": 10, "cost": 0.00004}})

    # -- Amazon ----------------------------------------------------------------
    def aws_client(self, service: str, region: str) -> "_Aws":
        return _Aws(self, service, region)


class _Aws:
    def __init__(self, sim: VendorSim, service: str, region: str):
        self._sim, self._service, self._region = sim, service, region

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)

        def call(**kwargs: Any) -> Any:
            return self._answer(name, kwargs)
        return call

    def _answer(self, name: str, kw: dict[str, Any]) -> Any:
        sim = self._sim
        sim.calls.append({"method": name, "url": f"aws://{self._service}.{self._region}", "headers": {}, "body": kw})
        errors = {"401": "ExpiredTokenException", "403": "AccessDeniedException", "429": "ThrottlingException",
                  "500": "InternalServerException", "503": "ServiceUnavailableException"}
        gated = name == ("get_caller_identity" if sim.fault == "401" else "get_foundation_model")
        if sim.fault in errors and (gated or name == "start_async_invoke"):
            raise AwsError(errors[sim.fault])
        if sim.fault == "timeout" and name == "start_async_invoke":
            raise TimeoutError
        if name == "get_foundation_model":
            return {"modelDetails": {"modelLifecycle": {"status": "ACTIVE"}}}
        if name == "start_async_invoke":
            return {"invocationArn": ARN}
        if name == "list_async_invokes":
            return {"asyncInvokeSummaries": [{"invocationArn": ARN, "clientRequestToken": self._token()}]}
        if name == "get_async_invoke":
            sim.polls += 1
            if sim.polls <= sim.finish_after:
                return {"status": "InProgress"}
            return {"status": {"odd_status": "Pondering", "vendor_failed": "Failed"}.get(sim.fault, "Completed")}
        if name == "list_objects_v2":
            return {"Contents": [{"Key": kw["Prefix"] + "output.mp4", "Size": len(MP4)}]}
        if name == "get_object":
            class Body:
                def read(self, n: int = -1) -> bytes:
                    return b"broken" if sim.fault == "corrupt" else MP4
            return {"Body": Body()}
        return {}

    def _token(self) -> str:
        sent = [c["body"] for c in self._sim.calls if c["method"] == "start_async_invoke"]
        return sent[-1]["clientRequestToken"] if sent else ""


def _nest(values: dict[str, Any]) -> Any:
    """Build an answer with each value at its dotted place."""
    top: dict[str, Any] = {}
    for path, value in values.items():
        node: Any = top
        parts = path.split(".")
        for part, after in zip(parts, parts[1:] + [""]):
            new: Any = value if not after else [] if after.isdigit() else {}
            if isinstance(node, list):
                while len(node) <= int(part):
                    node.append(None)
                node[int(part)] = new if node[int(part)] is None or not after else node[int(part)]
                node = node[int(part)]
            else:
                node[part] = new if part not in node or not after else node[part]
                node = node[part]
    return top


SAMPLE_MAPPING = {
    "service": "Example Video", "model": "paper-1", "start_url": "https://api.example.com/v1/videos",
    "status_url": "https://api.example.com/v1/videos/{id}", "check_url": "https://api.example.com/v1/account",
    "key_header": "Authorization", "key_prefix": "Bearer ", "id_at": "data.id", "state_at": "data.status", "video_at": "data.files.0.url",
    "body": {"model": "{{model}}", "input": {"text": "{{prompt}}"}, "options": ["{{seconds}}", "{{shape}}"]},
    "done": ["succeeded"], "failed": ["failed"], "working": ["queued", "running"], "file_hosts": ["cdn.example.com"],
    "seconds": [5, 10], "shapes": ["16:9", "9:16"], "usd_per_second": "0.10", "price_checked": time.strftime("%Y-%m-%d"),
    "docs_page": "https://docs.example.com/video"}
SAMPLE_CONFIG: dict[str, dict[str, Any]] = {
    "aws-bedrock": {"s3_uri": "s3://offline-contract/studio"},
    "openai-compatible": {"base_url": "http://127.0.0.1:9/v1"},
    "mapped": {"mapping": json.dumps(SAMPLE_MAPPING)},
}


def run_contract_test(provider: str, described: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Drive one adapter through its whole life offline. Free and instant. A described service is tested as described."""
    cls = ADAPTERS[provider]
    config = cls.check_config(described if provider == "mapped" and described else SAMPLE_CONFIG.get(provider, {}))
    mapping = json.loads(config["mapping"]) if provider == "mapped" else {}

    def make(fault: str = "") -> Any:
        sim = VendorSim(fault)
        sim.mapping = mapping
        return cls(GOOD_KEY, config, sim)

    def expect(step: str, code: FaultCode, act: Any, ambiguous: bool | None = None) -> None:
        try:
            act()
        except Fault as exc:
            if exc.code is not code or (ambiguous is not None and exc.ambiguous != ambiguous):
                raise AssertionError(step) from None
            if GOOD_KEY in str(exc):
                raise AssertionError("key leaked") from None
            return
        raise AssertionError(step)

    def must(step: str, ok: bool) -> None:
        if not ok:
            raise AssertionError(step)

    try:
        if cls.synthetic:
            return True, "The practice provider needs no contract test."
        if not mapping or mapping["check_url"]:
            must("check", make().check().authenticated is True)
            expect("refused key", FaultCode.INVALID_CREDENTIAL, make("401").check)
        if "video" in cls.slots:
            adapter = make()
            spec = adapter.models[0]
            req = VideoRequest(spec.id, "A paper boat drifts past", spec.durations[0], "16:9" if "16:9" in spec.ratios else spec.ratios[0])
            adapter.estimate(req)
            sub = adapter.submit(req, idempotency_key="contract-test")
            if not mapping or mapping["working"]:
                must("still working", adapter.status(sub.provider_job_id, sub.handle).state not in (
                    JobState.COMPLETED, JobState.FAILED))
            done = adapter.status(sub.provider_job_id, sub.handle)
            must("finished", done.state is JobState.COMPLETED)
            must("download", adapter.download(done, 1000) == MP4)
            send = lambda fault: lambda: make(fault).submit(req, idempotency_key="contract-test")  # noqa: E731
            expect("rate limit", FaultCode.RATE_LIMITED, send("429"), ambiguous=False)
            expect("no answer", FaultCode.TIMEOUT, send("timeout"), ambiguous=True)
            odd = make("odd_status")
            odd.status(sub.provider_job_id, sub.handle)
            must("odd status", odd.status(sub.provider_job_id, sub.handle).state is JobState.UNKNOWN)
        else:
            msgs = [{"role": "user", "content": "Write an opening."}]
            must("text", make().complete("demo/writer", msgs, 50)[0] == "Three openings.")
            expect("rate limit", FaultCode.RATE_LIMITED, lambda: make("429").complete("demo/writer", msgs, 50))
            expect("unreadable answer", FaultCode.BAD_RESPONSE, lambda: make("garbage").complete("demo/writer", msgs, 50))
    except AssertionError as exc:
        return False, f"Failed at: {exc}."
    except Fault as exc:
        return False, f"Stopped: {exc.message}"
    return True, f"Adapter version {cls.version} passed offline. This used a stand-in, not the real service."
