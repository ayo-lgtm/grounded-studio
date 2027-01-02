"""fal queue API with Kling 3.0 and Wan 2.2. Pages read 2027-01-01 (stored copies from November 2026): fal.ai/docs queue,
webhooks, media-expiration, platform pricing and payload deletion, and the Kling v3 pages. The Wan 2.2 page was read live on
2027-01-01."""
from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import date
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from ..contract import (Adapter, Checks, Estimate, Fault, FaultCode, JobState, ModelSpec, Price, Snapshot, Submission,
                        VideoRequest)
from ..spending import price_total
from ..transport import Response, raise_for
from .runway import fetch_asset, per_second

QUEUE, PLATFORM = "https://queue.fal.run", "https://api.fal.ai"
API_HOSTS = ("queue.fal.run", "api.fal.ai")
ASSET_HOSTS = (".fal.media", "storage.googleapis.com")
JWKS = "https://rest.fal.ai/.well-known/jwks.json"
JOB_ID = re.compile(r"[A-Za-z0-9-]{8,80}")
PRICE = "https://fal.ai/docs/platform-apis/v1/models/pricing"
DOCS = "https://fal.ai/docs/model-api-reference/video-generation-api/kling-video-v3-"
WAN = "fal-ai/wan/v2.2-a14b/image-to-video"
WAN_DOCS = f"https://fal.ai/models/{WAN}/llms.txt"
WAN_FPS = 16  # fal bills frames divided by 16, whatever speed the clip plays at
WAN_USD = {"720p": "0.08", "580p": "0.06", "480p": "0.04"}
WAN_AVOID = ("warped hands, extra fingers, extra limbs, changing face, changing clothes, sliding feet, jitter, flicker, "
             "text, subtitles, logo, watermark")
IMAGE_LIMIT = 8 * 1024 * 1024
_NOTE = ("Uses text only. fal documents image input as a web address, and the studio does not put your files on the web.",
         "Sound is off unless asked for, and may cost more than the estimate.")


def _kling(tier: str, label: str) -> ModelSpec:
    return ModelSpec(f"fal-ai/kling-video/v3/{tier}/text-to-video", label, ("text-to-video",), DOCS + tier,
                     "2027-01-01", ratios=("16:9", "9:16", "1:1"), durations=tuple(range(3, 16)), max_prompt=2500,
                     price_source=PRICE, notes=_NOTE + ("fal does not state a prompt limit. We stop at 2,500 characters.",))


_WAN = ModelSpec(WAN, "Wan 2.2 (moves a picture)", ("image-to-video",), WAN_DOCS, "2027-01-01",
                 ratios=("9:16", "16:9", "1:1"), durations=tuple(range(2, 11)), resolutions=tuple(WAN_USD),
                 max_prompt=2500, usd_per_second=0.08, price_source=WAN_DOCS,
                 notes=("Needs a starting picture, which goes to fal with your words.",
                        "Makes silent video. Shots of about 5 seconds are what the model is set up for.",
                        "fal does not state a prompt limit. We stop at 2,500 characters."))


class Fal(Adapter):
    provider, label, version = "fal", "fal", "2"
    slots = ("video",)
    supports = frozenset({"cancel", "callback", "delete_artifacts"})
    key_help = "Create a key at https://fal.ai/dashboard/keys. Deleting fal's copies needs a key with full access."
    data_handling = ("Your prompt, and the starting picture if there is one, go to fal and the model's maker. fal keeps the request for 90 days "
                     "unless you delete it. We ask it to remove the video after 7 days. Until then anyone with the "
                     "link can open it.")
    models = (_kling("standard", "Kling 3.0 Standard"), _kling("pro", "Kling 3.0 Pro"), _WAN)

    def validate(self, req: VideoRequest) -> ModelSpec:
        spec = super().validate(req)
        if req.model != WAN:
            return spec
        if req.audio:
            raise Fault(FaultCode.INVALID_INPUT, "Wan 2.2 makes silent video. Add sound in the studio.")
        if len(req.images) != 1 or req.images[0].role != "first":
            raise Fault(FaultCode.INVALID_INPUT, "Wan 2.2 takes one starting picture.")
        if len(req.images[0].data) > IMAGE_LIMIT:
            raise Fault(FaultCode.INVALID_INPUT, "The picture is too large. Keep it under 8 MB.")
        return spec

    def _call(self, method: str, url: str, body: Any = None, *, headers: dict[str, str] | None = None,
              submitting: bool = False, ok: tuple[int, ...] = ()) -> Response:
        resp = self.http.send(method, url, hosts=API_HOSTS,
                              headers={"Authorization": f"Key {self._secret}", "Content-Type": "application/json",
                                       **(headers or {})},
                              body=None if body is None else json.dumps(body).encode())
        if resp.status not in ok:
            raise_for(resp, self.label, submitting=submitting)
        return resp

    def _unit_price(self, model: str) -> tuple[float, str] | None:
        data = self._call("GET", f"{PLATFORM}/v1/models/pricing?{urlencode({'endpoint_id': model})}").json()
        for row in (data.get("prices") or []) if isinstance(data, dict) else []:
            price = row.get("unit_price")
            if row.get("endpoint_id") == model and row.get("currency") == "USD" and isinstance(price, (int, float)) \
                    and price > 0:
                return float(price), str(row.get("unit") or "").lower()
        return None

    def check(self) -> Checks:
        self._call("GET", f"{PLATFORM}/v1/models/pricing?{urlencode({'endpoint_id': self.models[0].id})}")
        return Checks(True, None, "fal accepted the key. Whether it may start jobs is only known once one is sent.")

    def estimate(self, req: VideoRequest) -> Estimate:
        self.validate(req)
        found = self._unit_price(req.model)
        if req.model == WAN:
            return self._wan_price(req, found)
        if not found or found[1] not in ("second", "seconds", "video second", "video seconds"):
            return Estimate(None, "unknown", "fal did not give a price per second for this model.", PRICE)
        if req.audio:
            return Estimate(None, "unknown", "fal's price list does not say what sound adds.", PRICE)
        return per_second(f"{req.model}_second", str(found[0]), req.duration, date.today().isoformat(), PRICE,
                          "vendor-price-api", "From fal's price list just now")

    def _wan_price(self, req: VideoRequest, found: tuple[float, str] | None) -> Estimate:
        """The published price for the size, or fal's live price if that is higher. Never the lower of the two."""
        size, frames = req.resolution or "720p", req.duration * WAN_FPS + 1
        rate = Decimal(WAN_USD[size])
        if found and "second" in found[1]:
            rate = max(rate, Decimal(str(found[0])))
        seconds = Decimal(frames) / WAN_FPS
        price = Price(f"{WAN}_{size}_second", "Video generation", str(rate), "second", str(seconds), "2027-01-01", WAN_DOCS)
        return Estimate(price_total((price,)), "published-price",
                        f"{frames} frames count as {seconds} s at ${rate} a second for {size}. From fal's page for this model.",
                        WAN_DOCS, (price,))

    def _body(self, req: VideoRequest) -> dict[str, Any]:
        if req.model != WAN:
            return {"prompt": req.prompt, "duration": str(req.duration), "aspect_ratio": req.ratio,
                    "generate_audio": req.audio}
        img = req.images[0]
        # The picture travels inside the request, so it is never put on a public address by us.
        body = {"prompt": req.prompt, "negative_prompt": WAN_AVOID, "num_frames": req.duration * WAN_FPS + 1,
                "frames_per_second": WAN_FPS, "resolution": req.resolution or "720p", "aspect_ratio": req.ratio,
                "enable_safety_checker": True, "enable_output_safety_checker": True, "enable_prompt_expansion": False,
                "image_url": f"data:{img.media_type};base64,{base64.b64encode(img.data).decode()}"}
        return body if req.seed is None else {**body, "seed": req.seed}

    def submit(self, req: VideoRequest, *, idempotency_key: str, callback_url: str = "") -> Submission:
        self.validate(req)
        found = self._unit_price(req.model)  # before sending, so a failure here costs nothing
        url = f"{QUEUE}/{req.model}"
        if callback_url:
            url += "?" + urlencode({"fal_webhook": callback_url})
        resp = self._call("POST", url, self._body(req),
                          # Request storage stays on: with it off, fal drops the result minutes after finishing,
                          # so closing the studio would lose a paid video.
                          headers={"X-Fal-No-Retry": "1",
                                   "X-Fal-Object-Lifecycle-Preference": '{"expiration_duration_seconds": 604800}'},
                          submitting=True)
        try:
            job_id = str(resp.json()["request_id"])
            if not JOB_ID.fullmatch(job_id):
                raise ValueError
        except (Fault, KeyError, TypeError, ValueError):
            raise Fault(FaultCode.BAD_RESPONSE, "fal accepted something but gave no job number.",
                        ambiguous=True) from None
        # Follow-up addresses use only the owner and app, and are built here instead of trusted from the answer.
        return Submission(job_id, {"app": "/".join(req.model.split("/")[:2]),
                                   "unit_price": found[0] if found else None})

    def _url(self, job_id: str, handle: dict[str, Any], tail: str = "") -> str:
        return f"{QUEUE}/{handle['app']}/requests/{job_id}{tail}"

    def status(self, job_id: str, handle: dict[str, Any]) -> Snapshot:
        try:
            data = self._call("GET", self._url(job_id, handle, "/status")).json()
        except Fault as exc:
            if exc.code is FaultCode.NOT_FOUND:
                return Snapshot(JobState.EXPIRED, fault=Fault(FaultCode.NOT_FOUND, "fal no longer has this job."))
            raise
        raw = data.get("status") if isinstance(data, dict) else None
        if raw == "IN_QUEUE":
            return Snapshot(JobState.QUEUED)
        if raw == "IN_PROGRESS":
            return Snapshot(JobState.RUNNING)
        if raw != "COMPLETED":
            return Snapshot(JobState.UNKNOWN, fault=Fault(FaultCode.BAD_RESPONSE,
                                                          "fal reported a status we do not recognize."))
        if data.get("error") or data.get("error_type"):  # fal marks failed and canceled jobs COMPLETED too
            kind = str(data.get("error_type") or "").lower()
            if "cancel" in kind:
                return Snapshot(JobState.CANCELED)
            if "content" in kind or "moderation" in kind or "policy" in kind:
                return Snapshot(JobState.FAILED, fault=Fault(FaultCode.CONTENT_REJECTED,
                                                             "The model's content rules rejected this shot."))
            return Snapshot(JobState.FAILED, fault=Fault(FaultCode.VENDOR_OUTAGE, "fal could not finish this shot.",
                                                         retryable=True))
        resp = self._call("GET", self._url(job_id, handle))
        body = resp.json()
        video = body.get("video") if isinstance(body, dict) else None
        url = video.get("url") if isinstance(video, dict) else None
        cost = None
        try:
            units = float(resp.headers.get("x-fal-billable-units", ""))
            if handle.get("unit_price") and units >= 0:
                cost = round(units * handle["unit_price"], 6)
        except ValueError:
            pass
        return Snapshot(JobState.COMPLETED, 1.0, None, cost, "units reported by fal" if cost is not None else "",
                        (url,) if isinstance(url, str) else ())

    def cancel(self, job_id: str, handle: dict[str, Any]) -> Snapshot:
        resp = self._call("PUT", self._url(job_id, handle, "/cancel"), ok=(400,))
        if resp.status == 200:
            return Snapshot(JobState.CANCELED, cost_usd=0.0, cost_basis="removed from the queue before it started")
        return self.status(job_id, handle)  # 202: may still finish. 400: already finished.

    def verify_callback(self, headers: dict[str, str], body: bytes, now: float) -> str:
        bad = Fault(FaultCode.PERMISSION_DENIED, "The callback is not genuine.")
        h = {k.lower(): v for k, v in headers.items()}
        try:
            rid, uid, ts, sig = (h[f"x-fal-webhook-{n}"] for n in ("request-id", "user-id", "timestamp", "signature"))
            if abs(now - int(ts)) > 300:
                raise bad
            signature = bytes.fromhex(sig)
            parsed = json.loads(body)
            claimed = {parsed.get("request_id"), parsed.get("gateway_request_id")}
        except (KeyError, ValueError, TypeError, AttributeError):
            raise bad from None
        message = "\n".join((rid, uid, ts, hashlib.sha256(body).hexdigest())).encode()
        keys = self.http.send("GET", JWKS, hosts=("rest.fal.ai",), timeout=15).json()
        for key in (keys.get("keys") or []) if isinstance(keys, dict) else []:
            try:
                x = str(key["x"])
                Ed25519PublicKey.from_public_bytes(base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))).verify(
                    signature, message)
            except (InvalidSignature, ValueError, KeyError, TypeError):
                continue
            if rid not in claimed:
                raise bad
            return rid
        raise bad

    def download(self, snap: Snapshot, max_bytes: int) -> bytes:
        return fetch_asset(self, snap, ASSET_HOSTS, max_bytes)

    def delete_artifacts(self, job_id: str, handle: dict[str, Any]) -> None:
        self._call("DELETE", f"{PLATFORM}/v1/models/requests/{job_id}/payloads")
