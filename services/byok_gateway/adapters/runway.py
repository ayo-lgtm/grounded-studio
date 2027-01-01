"""Runway developer API. Pages read 2027-01-01: docs.dev.runwayml.com api, pricing, inputs, errors, task-failures."""
from __future__ import annotations

import base64
import json
import re
from typing import Any

from ..contract import (Adapter, Checks, Estimate, Fault, FaultCode, JobState, ModelSpec, Price, Snapshot,
                        Submission, VideoRequest)
from ..spending import price_total
from ..transport import raise_for

BASE = "https://api.dev.runwayml.com"
API_HOSTS = ("api.dev.runwayml.com",)
# The docs show outputs on a CloudFront name and do not promise a fixed one.
ASSET_HOSTS = (".cloudfront.net", ".runwayml.com")
USD_PER_CREDIT = 0.01
DATA_URI_LIMIT = 5 * 1024 * 1024
PRICE = "https://docs.dev.runwayml.com/guides/pricing"
DOCS = "https://docs.dev.runwayml.com/api"
RATIOS = {"16:9": "1280:720", "9:16": "720:1280", "4:3": "1104:832", "3:4": "832:1104", "1:1": "960:960",
          "21:9": "1584:672"}
JOB_ID = re.compile(r"[0-9a-fA-F-]{8,64}")

_STATES = {"PENDING": JobState.QUEUED, "THROTTLED": JobState.QUEUED, "RUNNING": JobState.RUNNING,
           "SUCCEEDED": JobState.COMPLETED, "FAILED": JobState.FAILED, "CANCELLED": JobState.CANCELED}


class Runway(Adapter):
    provider, label, version = "runway", "Runway", "1"
    slots = ("video",)
    supports = frozenset({"cancel", "delete_artifacts"})
    key_help = "Create an API key at https://dev.runway.com. API credits are bought there, separately from a Runway app plan."
    data_handling = ("Your prompt and chosen images go to Runway. Result links expire within 24 to 48 hours. "
                     "Moderated jobs are charged like finished ones.")
    models = (
        ModelSpec("gen4.5", "Gen-4.5", ("text-to-video", "image-to-video"), DOCS, "2027-01-01",
                  ratios=tuple(RATIOS), durations=tuple(range(2, 11)), usd_per_second=0.12, price_source=PRICE,
                  notes=("Without a starting image only 16:9 and 9:16 are available.",)),
        ModelSpec("gen4_turbo", "Gen-4 Turbo", ("image-to-video",), DOCS, "2027-01-01",
                  ratios=tuple(RATIOS), durations=tuple(range(2, 11)), usd_per_second=0.05, price_source=PRICE,
                  notes=("Needs a starting image.",)),
    )

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._secret}", "X-Runway-Version": "2024-11-06",
                "Content-Type": "application/json"}

    def _call(self, method: str, path: str, body: Any = None, *, submitting: bool = False):
        resp = self.http.send(method, BASE + path, hosts=API_HOSTS, headers=self._headers(),
                              body=None if body is None else json.dumps(body).encode())
        raise_for(resp, self.label, submitting=submitting)
        return resp

    def validate(self, req: VideoRequest) -> ModelSpec:
        spec = super().validate(req)
        if req.task == "text-to-video" and req.ratio not in ("16:9", "9:16"):
            raise Fault(FaultCode.INVALID_INPUT, "Gen-4.5 needs a starting image for this shape.")
        if req.audio:
            raise Fault(FaultCode.INVALID_INPUT, "These Runway models make silent video. Add sound in the studio.")
        if len(req.images) > 1 or any(i.role != "first" for i in req.images):
            raise Fault(FaultCode.INVALID_INPUT, "These Runway models take one starting image.")
        for img in req.images:
            if img.media_type not in ("image/jpeg", "image/png", "image/webp"):
                raise Fault(FaultCode.INVALID_INPUT, "Use a JPEG, PNG or WebP image.")
            if len(img.data) * 4 / 3 + 64 > DATA_URI_LIMIT:
                raise Fault(FaultCode.INVALID_INPUT, "The image is too large for Runway. Keep it under 3.7 MB.")
        return spec

    def check(self) -> Checks:
        # Documented as "Get organization information". Its field names were not readable, so none are relied on.
        self._call("GET", "/v1/organization")
        return Checks(True, None, "Runway accepted the key. Whether it may use each model is only known "
                                  "once a job is sent.")

    def estimate(self, req: VideoRequest) -> Estimate:
        spec = self.validate(req)
        return per_second(f"runway.{spec.id}_second", str(spec.usd_per_second), req.duration, spec.verified, PRICE,
                          "published-price", "Runway's price list, before tax")

    def submit(self, req: VideoRequest, *, idempotency_key: str, callback_url: str = "") -> Submission:
        self.validate(req)
        body: dict[str, Any] = {"model": req.model, "promptText": req.prompt, "ratio": RATIOS[req.ratio],
                                "duration": req.duration}
        if req.seed is not None:
            body["seed"] = req.seed
        path = "/v1/text_to_video"
        if req.images:
            img = req.images[0]
            body["promptImage"] = f"data:{img.media_type};base64,{base64.b64encode(img.data).decode()}"
            path = "/v1/image_to_video"
        resp = self._call("POST", path, body, submitting=True)
        try:
            data = resp.json()
            job_id = str(data["id"])
            if not JOB_ID.fullmatch(job_id):
                raise ValueError
        except (Fault, KeyError, TypeError, ValueError):
            raise Fault(FaultCode.BAD_RESPONSE, "Runway accepted something but gave no job number.",
                        ambiguous=True) from None
        return Submission(job_id, {}, _credits(data.get("estimatedCost")))

    def status(self, job_id: str, handle: dict[str, Any]) -> Snapshot:
        try:
            data = self._call("GET", f"/v1/tasks/{job_id}").json()
        except Fault as exc:
            if exc.code is FaultCode.NOT_FOUND:
                return Snapshot(JobState.EXPIRED, fault=Fault(
                    FaultCode.NOT_FOUND, "Runway no longer has this job. It was canceled or deleted there."))
            raise
        if not isinstance(data, dict):
            raise Fault(FaultCode.BAD_RESPONSE, "Runway sent an unexpected answer.")
        state = _STATES.get(str(data.get("status")), JobState.UNKNOWN)
        cost = _credits(data.get("cost"))
        fault = None
        if state is JobState.FAILED:
            fault = _failure(str(data.get("failureCode") or ""))
        elif state is JobState.UNKNOWN:
            fault = Fault(FaultCode.BAD_RESPONSE, "Runway reported a status we do not recognize.")
        output = data.get("output") if state is JobState.COMPLETED else None
        urls = tuple(u for u in output if isinstance(u, str)) if isinstance(output, list) else ()
        progress = data.get("progress")
        return Snapshot(state, float(progress) if isinstance(progress, (int, float)) else None, fault, cost,
                        "reported by Runway" if cost is not None else "", urls)

    def cancel(self, job_id: str, handle: dict[str, Any]) -> Snapshot:
        before = self.status(job_id, handle)
        if before.state not in (JobState.QUEUED, JobState.RUNNING):
            return before  # DELETE on a finished task would delete the result
        self._call("DELETE", f"/v1/tasks/{job_id}")
        return Snapshot(JobState.CANCELED, cost_usd=None)  # a running job is not refunded; we cannot be sure

    def download(self, snap: Snapshot, max_bytes: int) -> bytes:
        return fetch_asset(self, snap, ASSET_HOSTS, max_bytes)

    def delete_artifacts(self, job_id: str, handle: dict[str, Any]) -> None:
        self._call("DELETE", f"/v1/tasks/{job_id}")


def per_second(price_id: str, usd: str, seconds: int, checked: str, source: str, basis: str, where: str) -> Estimate:
    prices = (Price(price_id, "Video generation", usd, "second", str(seconds), checked, source),)
    return Estimate(price_total(prices), basis, f"{seconds} s at ${usd} a second. {where}.", source, prices)


def fetch_asset(adapter: Adapter, snap: Snapshot, hosts: tuple[str, ...], max_bytes: int) -> bytes:
    """Fetch the first result. The key is never sent to a file host."""
    if not snap.asset_urls:
        raise Fault(FaultCode.BAD_RESPONSE, f"{adapter.label} finished but gave no video.")
    resp = adapter.http.send("GET", snap.asset_urls[0], hosts=hosts, timeout=300, limit=max_bytes)
    if resp.status in (401, 403, 404, 410):
        raise Fault(FaultCode.ASSET_EXPIRED, "The download link has expired.", retryable=True)
    raise_for(resp, adapter.label)
    return resp.body


def _credits(node: Any) -> float | None:
    value = node.get("credits") if isinstance(node, dict) else None
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0
    return round(value * USD_PER_CREDIT, 6) if ok else None


def _failure(code: str) -> Fault:
    if code.startswith(("SAFETY", "INPUT_PREPROCESSING.SAFETY")):
        return Fault(FaultCode.CONTENT_REJECTED, "Runway's content rules rejected this shot. Change it before "
                                                 "trying again. Runway charges for these.")
    if code.startswith("ASSET.INVALID"):
        return Fault(FaultCode.INVALID_INPUT, "Runway could not use the image.")
    if code.startswith("THIRD_PARTY"):
        return Fault(FaultCode.VENDOR_OUTAGE, "The model is unavailable at Runway. Try later.", retryable=True)
    return Fault(FaultCode.VENDOR_OUTAGE, "Runway could not finish this shot.", retryable=True)
