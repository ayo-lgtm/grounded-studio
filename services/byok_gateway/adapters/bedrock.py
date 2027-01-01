"""Video on Amazon Bedrock. AWS pages read 2027-01-01.

Amazon Nova Reel reached end of life on 2026-09-30 and every request to it fails, so it is not offered.
Luma Ray2 is the video model Bedrock still lists as active. It runs only in Oregon (us-west-2).

There is no key: the gateway uses the AWS role it runs under. Long-lived access keys are refused.
"""
from __future__ import annotations

import base64
import os
import re
from typing import Any, Callable

from ..spending import check_entered_prices
from ..contract import (Adapter, Checks, Estimate, Fault, FaultCode, JobState, ModelSpec, Snapshot, Submission,
                        VideoRequest)
from .runway import per_second

MODEL, REGION = "luma.ray-v2:0", "us-west-2"
DOCS = "https://docs.aws.amazon.com/bedrock/latest/userguide/model-parameters-luma.html"
PRICE = "https://aws.amazon.com/bedrock/pricing/"
ARN = re.compile(r"arn:aws(-[^:]+)?:bedrock:[a-z0-9-]{1,20}:[0-9]{12}:async-invoke/[a-z0-9]{12}")
S3_URI = re.compile(r"s3://([a-z0-9][a-z0-9.-]{1,61}[a-z0-9])(?:/([A-Za-z0-9/_.-]{0,200}))?")
RETIRED = {"amazon.nova-reel-v1:0": "Amazon retired Nova Reel on 30 September 2026.",
           "amazon.nova-reel-v1:1": "Amazon retired Nova Reel on 30 September 2026."}


def _boto_client(service: str, region: str) -> Any:
    if os.environ.get("AWS_ACCESS_KEY_ID") and not os.environ.get("AWS_SESSION_TOKEN"):
        raise Fault(FaultCode.INVALID_CREDENTIAL, "Long-lived AWS keys are refused. Sign in with an AWS role.")
    try:
        import boto3
        from botocore.config import Config
    except ImportError:
        raise Fault(FaultCode.MISSING_CREDENTIAL, "The AWS library (boto3) is not installed.") from None
    session = boto3.session.Session()
    creds = session.get_credentials()
    if creds is None:
        raise Fault(FaultCode.MISSING_CREDENTIAL, "No AWS role is signed in on this computer.")
    if not creds.token:
        raise Fault(FaultCode.INVALID_CREDENTIAL, "Long-lived AWS keys are refused. Sign in with an AWS role.")
    return session.client(service, region_name=region, config=Config(
        retries={"total_max_attempts": 1}, connect_timeout=5, read_timeout=60))


class BedrockVideo(Adapter):
    provider, label, version = "aws-bedrock", "Amazon Bedrock", "1"
    slots = ("video",)
    credential = "aws_identity"
    supports = frozenset({"delete_artifacts"})
    config_fields = {"s3_uri": "Private bucket folder in Oregon for results, such as s3://my-bucket/studio",
                     "usd_per_second": "Ray2 price per second from Amazon's page. Use the highest one listed.",
                     "price_checked": "Date you read that price, such as 2027-01-31"}
    key_help = ("Uses the AWS role signed in on this computer. It needs bedrock:InvokeModel for Luma Ray2 and "
                "read, write and delete on one bucket folder in us-west-2. Luma's terms must be accepted in the AWS account.")
    data_handling = "Your prompt and images go to Amazon Bedrock in Oregon. The result lands in your own bucket."
    models = (ModelSpec(MODEL, "Luma Ray2 on Bedrock", ("text-to-video", "image-to-video"), DOCS, "2027-01-01",
                        ratios=("16:9", "9:16", "1:1", "4:3", "3:4", "21:9", "9:21"), durations=(5, 9),
                        resolutions=("540p", "720p"), max_prompt=5000, regions=(REGION,), price_source=PRICE,
                        notes=("Prompts are also limited to 300 tokens, roughly 200 words.",
                               "Runs only in Oregon, not in Ohio.")),)

    def __init__(self, secret: str, config: dict[str, Any], transport: Any,
                 client: Callable[[str, str], Any] = _boto_client):
        super().__init__(secret, config, transport)
        self._client = getattr(transport, "aws_client", None) or client

    @classmethod
    def check_config(cls, config: dict[str, Any]) -> dict[str, Any]:
        clean = super().check_config(config)
        if not S3_URI.fullmatch(clean.get("s3_uri", "")) or ".." in clean["s3_uri"]:
            raise Fault(FaultCode.INVALID_INPUT, "Give the bucket folder for results, such as s3://my-bucket/studio.")
        clean["s3_uri"] = clean["s3_uri"].rstrip("/")
        check_entered_prices(clean, ("usd_per_second",))
        return clean

    def model(self, model_id: str) -> ModelSpec:
        if model_id in RETIRED:
            raise Fault(FaultCode.UNSUPPORTED_MODEL, RETIRED[model_id])
        return super().model(model_id)

    def _aws(self, service: str, method: str, *, submitting: bool = False, **kwargs: Any) -> Any:
        client = self._client(service, REGION)
        try:
            return getattr(client, method)(**kwargs)
        except Fault:
            raise
        except Exception as exc:  # noqa: BLE001 - botocore builds its error classes at run time
            raise _translate(exc, submitting) from None

    def check(self) -> Checks:
        self._aws("sts", "get_caller_identity")
        bucket = S3_URI.fullmatch(self.config["s3_uri"]).group(1)
        try:
            detail = self._aws("bedrock", "get_foundation_model", modelIdentifier=MODEL)["modelDetails"]
            if detail.get("modelLifecycle", {}).get("status") != "ACTIVE":
                return Checks(True, False, "Amazon no longer offers this model to new users.")
            self._aws("s3", "head_bucket", Bucket=bucket)
        except Fault as exc:
            if exc.code in (FaultCode.PERMISSION_DENIED, FaultCode.NOT_FOUND):
                return Checks(True, False, "The role is signed in but cannot see the model or the bucket.", exc)
            raise
        return Checks(True, None, "The role can see the model and the bucket. Permission to generate is only "
                                  "proven by a paid job.")

    def estimate(self, req: VideoRequest) -> Estimate:
        self.validate(req)
        if self.config.get("usd_per_second"):
            return per_second(f"bedrock.{MODEL}_second", self.config["usd_per_second"], req.duration,
                              self.config["price_checked"], PRICE, "entered-by-you", "Price you read on Amazon's page")
        return Estimate(None, "unknown", "Read the current Ray2 price on Amazon's page and add it to this connection. "
                                         "Until then it cannot be used.", PRICE)

    def validate(self, req: VideoRequest) -> ModelSpec:
        spec = super().validate(req)
        if req.audio:
            raise Fault(FaultCode.INVALID_INPUT, "Ray2 makes silent video. Add sound in the studio.")
        roles = [i.role for i in req.images]
        if len(set(roles)) != len(roles) or not set(roles) <= {"first", "last"}:
            raise Fault(FaultCode.INVALID_INPUT, "Ray2 takes one starting image and one ending image.")
        if any(i.media_type not in ("image/jpeg", "image/png") for i in req.images):
            raise Fault(FaultCode.INVALID_INPUT, "Use a JPEG or PNG image.")
        return spec

    def submit(self, req: VideoRequest, *, idempotency_key: str, callback_url: str = "") -> Submission:
        self.validate(req)
        model_input: dict[str, Any] = {"prompt": req.prompt, "aspect_ratio": req.ratio, "loop": False,
                                       "duration": f"{req.duration}s", "resolution": req.resolution or "720p"}
        if req.images:
            model_input["keyframes"] = {
                "frame0" if i.role == "first" else "frame1": {"type": "image", "source": {
                    "type": "base64", "media_type": i.media_type, "data": base64.b64encode(i.data).decode()}}
                for i in req.images}
        token = self._token(idempotency_key)
        out = self._aws("bedrock-runtime", "start_async_invoke", submitting=True, clientRequestToken=token,
                        modelId=MODEL, modelInput=model_input,
                        outputDataConfig={"s3OutputDataConfig": {"s3Uri": f"{self.config['s3_uri']}/{token}"}})
        arn = str((out or {}).get("invocationArn", ""))
        if not ARN.fullmatch(arn):
            raise Fault(FaultCode.BAD_RESPONSE, "Amazon accepted something but gave no job number.", ambiguous=True)
        return Submission(arn, {"s3_uri": f"{self.config['s3_uri']}/{token}"})

    @staticmethod
    def _token(idempotency_key: str) -> str:
        return re.sub(r"[^A-Za-z0-9-]", "-", idempotency_key)[:128]

    def find(self, idempotency_key: str) -> Submission | None:
        token, page = self._token(idempotency_key), {}
        for _ in range(10):
            found = self._aws("bedrock-runtime", "list_async_invokes", maxResults=100, sortBy="SubmissionTime",
                              sortOrder="Descending", **page)
            for row in found.get("asyncInvokeSummaries") or []:
                if row.get("clientRequestToken") == token and ARN.fullmatch(str(row.get("invocationArn"))):
                    return Submission(row["invocationArn"], {"s3_uri": f"{self.config['s3_uri']}/{token}"})
            if not found.get("nextToken"):
                return None
            page = {"nextToken": found["nextToken"]}
        raise Fault(FaultCode.NOT_FOUND, "Too many recent jobs to search. Check the Bedrock console.")

    def status(self, job_id: str, handle: dict[str, Any]) -> Snapshot:
        data = self._aws("bedrock-runtime", "get_async_invoke", invocationArn=job_id)
        raw = data.get("status")
        if raw == "InProgress":
            return Snapshot(JobState.RUNNING)
        if raw == "Completed":
            return Snapshot(JobState.COMPLETED, 1.0, asset_urls=(handle["s3_uri"],))
        if raw == "Failed":
            return Snapshot(JobState.FAILED, fault=Fault(FaultCode.VENDOR_OUTAGE, "Amazon could not finish this shot.",
                                                         retryable=True))
        return Snapshot(JobState.UNKNOWN, fault=Fault(FaultCode.BAD_RESPONSE,
                                                      "Amazon reported a status we do not recognize."))

    def _objects(self, uri: str) -> tuple[str, list[dict[str, Any]]]:
        bucket, prefix = S3_URI.fullmatch(uri).groups()
        found = self._aws("s3", "list_objects_v2", Bucket=bucket, Prefix=f"{prefix}/", MaxKeys=50)
        return bucket, found.get("Contents") or []

    def download(self, snap: Snapshot, max_bytes: int) -> bytes:
        bucket, objects = self._objects(snap.asset_urls[0])
        videos = [o for o in objects if str(o["Key"]).endswith(".mp4")]
        if not videos:
            raise Fault(FaultCode.BAD_RESPONSE, "Amazon finished but the bucket has no video.", retryable=True)
        if videos[0].get("Size", 0) > max_bytes:
            raise Fault(FaultCode.BAD_RESPONSE, "The video is larger than allowed.")
        return self._aws("s3", "get_object", Bucket=bucket, Key=videos[0]["Key"])["Body"].read(max_bytes)

    def delete_artifacts(self, job_id: str, handle: dict[str, Any]) -> None:
        bucket, objects = self._objects(handle["s3_uri"])
        if objects:
            self._aws("s3", "delete_objects", Bucket=bucket,
                      Delete={"Objects": [{"Key": o["Key"]} for o in objects], "Quiet": True})


def _translate(exc: Exception, submitting: bool) -> Fault:
    response = getattr(exc, "response", None) or {}
    code = str((response.get("Error") or {}).get("Code") or "")
    if code in ("AccessDeniedException", "AccessDenied", "403"):
        return Fault(FaultCode.PERMISSION_DENIED, "Your AWS role is not allowed to do this.")
    if code in ("ExpiredToken", "ExpiredTokenException", "UnrecognizedClientException", "InvalidClientTokenId"):
        return Fault(FaultCode.INVALID_CREDENTIAL, "Your AWS sign-in has expired.")
    if code in ("ThrottlingException", "ServiceQuotaExceededException", "TooManyRequestsException"):
        return Fault(FaultCode.RATE_LIMITED, "Your AWS account has reached its limit for now.", retryable=True)
    if code in ("ResourceNotFoundException", "NoSuchBucket", "404"):
        return Fault(FaultCode.NOT_FOUND, "Amazon cannot find the model, job or bucket.")
    if code == "ValidationException":
        return Fault(FaultCode.INVALID_INPUT, "Amazon did not accept these settings.")
    if code == "ConflictException":
        return Fault(FaultCode.CONFLICT, "Amazon already has a different job with this number.", ambiguous=submitting)
    if code == "ServiceUnavailableException":
        return Fault(FaultCode.VENDOR_OUTAGE, "Amazon Bedrock is unavailable. Try again shortly.", retryable=True)
    return Fault(FaultCode.TIMEOUT, "Amazon did not give a clear answer.", retryable=True, ambiguous=submitting)
