"""The one contract every generation provider has to meet (version 1.0).

To add a provider, subclass :class:`Adapter`, translate its wire format into these
types, register it in ``adapters/__init__.py`` and give it a vendor fake in
``simulator.py``. Nothing outside the adapter should know a vendor's field names.

Two rules matter more than the rest:

* If we cannot tell whether a vendor accepted a job, raise ``Fault(..., ambiguous=True)``.
  The job is then parked for reconciliation. It is never sent a second time by itself.
* A price we cannot prove is ``None``. It is never zero.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

CONTRACT_VERSION = "1.0"

SLOTS = ("planning", "scripts", "vision", "image", "video", "transcription", "speech", "sound", "enhancement")


class JobState(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"
    EXPIRED = "expired"
    UNKNOWN = "unknown"  # the vendor may or may not have the job; needs reconciling


TERMINAL = frozenset({JobState.COMPLETED, JobState.FAILED, JobState.CANCELED, JobState.EXPIRED})


class FaultCode(str, Enum):
    MISSING_CREDENTIAL = "missing_credential"
    INVALID_CREDENTIAL = "invalid_credential"
    PERMISSION_DENIED = "permission_denied"
    INSUFFICIENT_CREDIT = "insufficient_credit"
    UNSUPPORTED_MODEL = "unsupported_model"
    UNSUPPORTED_REGION = "unsupported_region"
    INVALID_INPUT = "invalid_input"
    CONTENT_REJECTED = "content_rejected"
    RATE_LIMITED = "rate_limited"
    TIMEOUT = "timeout"
    VENDOR_OUTAGE = "vendor_outage"
    BAD_RESPONSE = "bad_response"
    NOT_FOUND = "not_found"
    ASSET_EXPIRED = "asset_expired"
    CORRUPT_MEDIA = "corrupt_media"
    UNSUPPORTED_OPERATION = "unsupported_operation"
    PRIVATE_MATERIAL = "private_material"
    BUDGET = "budget"
    CONFLICT = "conflict"


class Fault(RuntimeError):
    """A normalized error. ``message`` is written by us, so it never carries vendor text or a key."""

    def __init__(self, code: FaultCode, message: str, *, retryable: bool = False, ambiguous: bool = False,
                 retry_after: float | None = None, http_status: int | None = None):
        super().__init__(message)
        self.code, self.message = code, message
        self.retryable, self.ambiguous = retryable, ambiguous
        self.retry_after, self.http_status = retry_after, http_status

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code.value, "message": self.message, "retryable": self.retryable,
                "retry_after": self.retry_after}


@dataclass(frozen=True)
class ModelSpec:
    """What one model accepts, and where and when we read that."""

    id: str
    label: str
    tasks: tuple[str, ...]
    source: str
    verified: str  # date the vendor page was read
    ratios: tuple[str, ...] = ()
    durations: tuple[int, ...] = ()
    resolutions: tuple[str, ...] = ()
    max_prompt: int = 1000
    regions: tuple[str, ...] = ()
    usd_per_second: float | None = None
    price_source: str = ""
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class InputImage:
    """Image bytes that leave with a job, and who said they may."""

    data: bytes
    media_type: str
    name: str
    asset_id: str
    rights: str
    role: str = "first"  # first | last


@dataclass(frozen=True)
class VideoRequest:
    model: str
    prompt: str
    duration: int
    ratio: str
    resolution: str = ""
    audio: bool = False
    seed: int | None = None
    images: tuple[InputImage, ...] = ()

    @property
    def task(self) -> str:
        return "image-to-video" if self.images else "text-to-video"


@dataclass(frozen=True)
class Price:
    """One unit price and where it came from. Money is text, so no cent is lost to rounding."""

    id: str
    what: str
    usd: str
    unit: str
    quantity: str
    checked: str
    source: str


@dataclass(frozen=True)
class Estimate:
    usd: float | None  # None means the price is unknown, and such a job cannot be approved
    basis: str  # published-price | vendor-price-api | entered-by-you | unknown | simulated | local
    detail: str
    source: str = ""
    prices: tuple[Price, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Submission:
    provider_job_id: str
    handle: dict[str, Any] = field(default_factory=dict)  # non-secret data needed to poll again after a restart
    vendor_max_usd: float | None = None


@dataclass(frozen=True)
class Snapshot:
    state: JobState
    progress: float | None = None
    fault: Fault | None = None
    cost_usd: float | None = None  # None means the vendor has not told us
    cost_basis: str = ""
    asset_urls: tuple[str, ...] = ()  # short-lived; never stored


@dataclass(frozen=True)
class Checks:
    """Each answer is True, False, or None for "could not find out without paying"."""

    authenticated: bool | None
    permissions: bool | None
    detail: str
    fault: Fault | None = None


class Adapter:
    """Base class. ``secret`` and ``config`` come from the vault for one connection."""

    provider = ""
    label = ""
    version = "1"
    slots: tuple[str, ...] = ()
    credential = "api_key"  # api_key | aws_identity | none
    models: tuple[ModelSpec, ...] = ()
    synthetic = False
    data_handling = ""
    key_help = ""
    supports: frozenset[str] = frozenset()  # cancel | callback | delete_artifacts
    config_fields: dict[str, str] = {}

    def __init__(self, secret: str, config: dict[str, Any], transport: Any):
        self._secret, self.config, self.http = secret, config, transport

    # -- shared validation ------------------------------------------------
    @classmethod
    def check_config(cls, config: dict[str, Any]) -> dict[str, Any]:
        unknown = set(config) - set(cls.config_fields)
        if unknown:
            raise Fault(FaultCode.INVALID_INPUT, f"{cls.label} does not use the setting: {', '.join(sorted(unknown))}.")
        return {k: str(v).strip() for k, v in config.items() if str(v).strip()}

    def model(self, model_id: str) -> ModelSpec:
        for spec in self.models:
            if spec.id == model_id:
                return spec
        raise Fault(FaultCode.UNSUPPORTED_MODEL, f"{self.label} does not offer the model {model_id!r} here.")

    def validate(self, req: VideoRequest) -> ModelSpec:
        spec = self.model(req.model)
        if req.task not in spec.tasks:
            raise Fault(FaultCode.INVALID_INPUT, f"{spec.label} cannot do {req.task}.")
        if not req.prompt.strip():
            raise Fault(FaultCode.INVALID_INPUT, "Write what should happen in the shot.")
        if len(req.prompt.encode("utf-16-le")) // 2 > spec.max_prompt:
            raise Fault(FaultCode.INVALID_INPUT, f"{spec.label} accepts at most {spec.max_prompt} characters.")
        if spec.durations and req.duration not in spec.durations:
            raise Fault(FaultCode.INVALID_INPUT,
                        f"{spec.label} makes clips of {', '.join(map(str, spec.durations))} seconds.")
        if spec.ratios and req.ratio not in spec.ratios:
            raise Fault(FaultCode.INVALID_INPUT, f"{spec.label} supports the shapes {', '.join(spec.ratios)}.")
        if req.resolution and req.resolution not in spec.resolutions:
            raise Fault(FaultCode.INVALID_INPUT, f"{spec.label} does not offer the size {req.resolution}.")
        return spec

    # -- the contract -----------------------------------------------------
    def check(self) -> Checks:
        """Nonbillable test of the credential."""
        raise NotImplementedError

    def estimate(self, req: VideoRequest) -> Estimate:
        raise NotImplementedError

    def submit(self, req: VideoRequest, *, idempotency_key: str, callback_url: str = "") -> Submission:
        raise NotImplementedError

    def status(self, job_id: str, handle: dict[str, Any]) -> Snapshot:
        raise NotImplementedError

    def cancel(self, job_id: str, handle: dict[str, Any]) -> Snapshot:
        raise Fault(FaultCode.UNSUPPORTED_OPERATION, f"{self.label} has no way to cancel a running job.")

    def find(self, idempotency_key: str) -> Submission | None:
        """Look for a job whose submission got no answer. None means the vendor never got it."""
        raise Fault(FaultCode.UNSUPPORTED_OPERATION, f"{self.label} has no way to look a lost job up. "
                                                     "Check your account there.")

    def verify_callback(self, headers: dict[str, str], body: bytes, now: float) -> str:
        """Return the provider job id of an authentic callback. Anything else raises."""
        raise Fault(FaultCode.UNSUPPORTED_OPERATION, f"{self.label} does not send signed callbacks.")

    def download(self, snap: Snapshot, max_bytes: int) -> bytes:
        raise NotImplementedError

    def delete_artifacts(self, job_id: str, handle: dict[str, Any]) -> None:
        raise Fault(FaultCode.UNSUPPORTED_OPERATION, f"{self.label} has no documented way to delete its copy.")
