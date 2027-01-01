"""A practice provider. No account, no network, no cost, and every result says it is simulated."""
from __future__ import annotations

import secrets
import time
from typing import Any

from ..contract import (Adapter, Checks, Estimate, Fault, FaultCode, JobState, ModelSpec, Snapshot, Submission,
                        VideoRequest)
from ..media import practice_clip

SCENARIOS = {
    "success": "The clip finishes in a few seconds",
    "invalid_key": "The key is refused",
    "permission_denied": "The account may not use the model",
    "no_credit": "The account has no credit",
    "rate_limited": "Too many requests",
    "outage": "The service is down before the job is taken",
    "lost_answer": "The job may or may not have been taken",
    "rejected": "Content rules refuse the shot",
    "fails": "The job starts and then fails",
    "never_finishes": "The job keeps running",
    "unknown_status": "A status we do not recognize",
    "corrupt_video": "The finished file is damaged",
    "link_expired": "The download link has expired",
}
_ON_SUBMIT = {
    "invalid_key": Fault(FaultCode.INVALID_CREDENTIAL, "Practice: the key was refused."),
    "permission_denied": Fault(FaultCode.PERMISSION_DENIED, "Practice: the account may not use this model."),
    "no_credit": Fault(FaultCode.INSUFFICIENT_CREDIT, "Practice: the account has no credit."),
    "rate_limited": Fault(FaultCode.RATE_LIMITED, "Practice: too many requests.", retryable=True, retry_after=5),
    "outage": Fault(FaultCode.VENDOR_OUTAGE, "Practice: the service is down.", retryable=True),
    "lost_answer": Fault(FaultCode.TIMEOUT, "Practice: no answer came back.", retryable=True, ambiguous=True),
}


class Simulated(Adapter):
    provider, label, version = "simulator", "Practice provider", "1"
    slots = ("video",)
    credential = "none"
    synthetic = True
    supports = frozenset({"cancel", "delete_artifacts"})
    config_fields = {"scenario": "What should happen: " + ", ".join(SCENARIOS)}
    data_handling = "Nothing leaves this computer."
    key_help = "No key needed."
    models = (ModelSpec("practice-clip", "Practice clip (simulated)", ("text-to-video", "image-to-video"), "built in",
                        "2027-01-01", ratios=("16:9", "9:16", "1:1"), durations=tuple(range(2, 11)), max_prompt=5000,
                        usd_per_second=0.0, notes=("A moving test pattern. Not made by any AI model.",)),)
    run_seconds = 4.0

    @classmethod
    def check_config(cls, config: dict[str, Any]) -> dict[str, Any]:
        clean = super().check_config(config)
        if clean.setdefault("scenario", "success") not in SCENARIOS:
            raise Fault(FaultCode.INVALID_INPUT, f"Choose one of: {', '.join(SCENARIOS)}.")
        return clean

    @property
    def scenario(self) -> str:
        return self.config.get("scenario", "success")

    def check(self) -> Checks:
        if self.scenario == "invalid_key":
            raise _ON_SUBMIT["invalid_key"]
        if self.scenario == "permission_denied":
            return Checks(True, False, "Practice: the account may not use this model.")
        return Checks(True, True, "Practice provider is ready.")

    def estimate(self, req: VideoRequest) -> Estimate:
        self.validate(req)
        return Estimate(0.0, "simulated", "Practice clips are free.")

    def submit(self, req: VideoRequest, *, idempotency_key: str, callback_url: str = "") -> Submission:
        self.validate(req)
        if self.scenario in _ON_SUBMIT:
            raise _ON_SUBMIT[self.scenario]
        # Everything needed later is in the handle, so a practice job survives a restart like a real one.
        return Submission("sim_" + secrets.token_hex(8), {"started": time.time(), "scenario": self.scenario,
                                                          "duration": req.duration, "ratio": req.ratio})

    def status(self, job_id: str, handle: dict[str, Any]) -> Snapshot:
        scenario, done = handle["scenario"], (time.time() - handle["started"]) / max(self.run_seconds, 1e-9)
        if scenario == "unknown_status":
            return Snapshot(JobState.UNKNOWN, fault=Fault(FaultCode.BAD_RESPONSE, "Practice: an unknown status."))
        if done < 0.2:
            return Snapshot(JobState.QUEUED, 0.0)
        if done < 1 or scenario == "never_finishes":
            return Snapshot(JobState.RUNNING, min(done, 0.95))
        if scenario == "rejected":
            return Snapshot(JobState.FAILED, cost_usd=0.0, fault=Fault(
                FaultCode.CONTENT_REJECTED, "Practice: content rules refused this shot."))
        if scenario == "fails":
            return Snapshot(JobState.FAILED, cost_usd=0.0, fault=Fault(
                FaultCode.VENDOR_OUTAGE, "Practice: the job failed.", retryable=True))
        return Snapshot(JobState.COMPLETED, 1.0, None, 0.0, "simulated",
                        (f"{scenario}|{handle['duration']}|{handle['ratio']}",))

    def cancel(self, job_id: str, handle: dict[str, Any]) -> Snapshot:
        snap = self.status(job_id, handle)
        return snap if snap.state is JobState.COMPLETED else Snapshot(JobState.CANCELED, cost_usd=0.0)

    def download(self, snap: Snapshot, max_bytes: int) -> bytes:
        scenario, duration, ratio = snap.asset_urls[0].split("|")
        if scenario == "link_expired":
            raise Fault(FaultCode.ASSET_EXPIRED, "Practice: the download link has expired.", retryable=True)
        if scenario == "corrupt_video":
            return b"this is not a video"
        return practice_clip(int(duration), ratio)

    def delete_artifacts(self, job_id: str, handle: dict[str, Any]) -> None:
        return None
