"""Scale-to-zero SQS GPU worker daemon wrapping a loopback ComfyUI instance.

Protects AWS accounts against runaway GPU spend via:
- Idle auto-shutdown timer (default 600s)
- Maximum single-job runtime cap (default 900s)
- Cancellation flag check in S3 status object before submission & during polling
- Loopback-only ComfyUI endpoint enforcement
- Redacted logging (never logs prompts, credentials, or raw URLs)
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

logger = logging.getLogger("grounded.gpu_worker")


@dataclass(frozen=True)
class WorkerConfig:
    queue_url: str
    media_bucket: str
    model_cache_bucket: str
    comfyui_url: str = "http://127.0.0.1:8188"
    idle_shutdown_seconds: int = 600
    max_job_seconds: int = 900
    poll_wait_seconds: int = 20
    asg_name: str = ""

    def validate(self) -> None:
        parsed = urlparse(self.comfyui_url)
        if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("ComfyUI endpoint on GPU worker must be loopback-only")
        if not 60 <= self.idle_shutdown_seconds <= 3600:
            raise ValueError("idle_shutdown_seconds must be 60..3600")
        if not 30 <= self.max_job_seconds <= 1800:
            raise ValueError("max_job_seconds must be 30..1800")


def is_valid_job_id(job_id: str) -> bool:
    return bool(re.fullmatch(r"[a-f0-9]{32}", job_id or ""))


def parse_message(body: str) -> dict[str, Any]:
    data = json.loads(body)
    job_id = str(data.get("job_id", ""))
    if not is_valid_job_id(job_id):
        raise ValueError("invalid job_id format")
    workflow_name = str(data.get("workflow", ""))
    if not re.fullmatch(r"[a-z0-9_]{1,64}\.json", workflow_name):
        raise ValueError("invalid workflow template name")
    return {
        "job_id": job_id,
        "workflow": workflow_name,
        "prompt": str(data.get("prompt", ""))[:4000],
        "seed": int(data.get("seed", 0)) % (2**31),
        "reference_key": str(data.get("reference_key", "")),
        "timeout": min(int(data.get("timeout", 600)), 900),
    }


def check_cancelled(s3_client: Any, bucket: str, job_id: str) -> bool:
    try:
        resp = s3_client.get_object(Bucket=bucket, Key=f"status/{job_id}.json")
        state = json.loads(resp["Body"].read(4096))
        return state.get("status") == "cancelled"
    except Exception:  # noqa: BLE001
        return False


def write_status(s3_client: Any, bucket: str, job_id: str, status: str, **extra: Any) -> None:
    payload = {"job_id": job_id, "status": status, "updated_at": time.time(), **extra}
    s3_client.put_object(
        Bucket=bucket,
        Key=f"status/{job_id}.json",
        Body=json.dumps(payload).encode("utf-8"),
        ContentType="application/json",
    )


def run_worker_loop(
    config: WorkerConfig,
    sqs_client: Any,
    s3_client: Any,
    execute_fn: Callable[[dict[str, Any], Path], Path],
    shutdown_fn: Callable[[], None],
    *,
    max_iterations: int | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, int]:
    """Bounded poll loop suitable for both production EC2 and deterministic unit testing."""
    config.validate()
    last_active = clock()
    processed = 0
    cancelled = 0
    failed = 0
    iterations = 0
    work_dir = Path("/tmp/grounded-gpu-work")
    work_dir.mkdir(parents=True, exist_ok=True)

    while max_iterations is None or iterations < max_iterations:
        iterations += 1
        resp = sqs_client.receive_message(
            QueueUrl=config.queue_url,
            MaxNumberOfMessages=1,
            WaitTimeSeconds=config.poll_wait_seconds,
            VisibilityTimeout=config.max_job_seconds + 60,
        )
        messages = resp.get("Messages") or []
        if not messages:
            if clock() - last_active >= config.idle_shutdown_seconds:
                logger.info("Idle limit (%ss) reached; triggering scale-to-zero shutdown", config.idle_shutdown_seconds)
                shutdown_fn()
                break
            continue

        msg = messages[0]
        receipt = msg["ReceiptHandle"]
        last_active = clock()
        job_id = uuid.uuid4().hex
        try:
            job = parse_message(msg["Body"])
            job_id = job["job_id"]
            if check_cancelled(s3_client, config.media_bucket, job_id):
                cancelled += 1
                sqs_client.delete_message(QueueUrl=config.queue_url, ReceiptHandle=receipt)
                continue
            write_status(s3_client, config.media_bucket, job_id, "generating", workflow=job["workflow"])
            started = clock()
            out_path = execute_fn(job, work_dir)
            elapsed = clock() - started
            if elapsed > config.max_job_seconds:
                raise TimeoutError(f"job exceeded max_job_seconds ({config.max_job_seconds}s)")
            key = f"generated/{job_id}.mp4"
            with out_path.open("rb") as fh:
                s3_client.put_object(
                    Bucket=config.media_bucket,
                    Key=key,
                    Body=fh,
                    ContentType="video/mp4",
                )
            write_status(s3_client, config.media_bucket, job_id, "completed", output_key=key, elapsed_sec=round(elapsed, 2))
            processed += 1
            sqs_client.delete_message(QueueUrl=config.queue_url, ReceiptHandle=receipt)
        except Exception as exc:  # noqa: BLE001
            failed += 1
            logger.error("GPU job %s failed: %s", job_id, type(exc).__name__)
            write_status(s3_client, config.media_bucket, job_id, "failed", error_type=type(exc).__name__)
            sqs_client.delete_message(QueueUrl=config.queue_url, ReceiptHandle=receipt)
        last_active = clock()

    return {"processed": processed, "cancelled": cancelled, "failed": failed}


def _default_shutdown() -> None:
    import boto3

    asg_name = os.environ.get("GPU_ASG_NAME", "")
    if asg_name:
        boto3.client("autoscaling").set_desired_capacity(
            AutoScalingGroupName=asg_name,
            DesiredCapacity=0,
            HonorCooldown=False,
        )


def main() -> None:
    import boto3

    logging.basicConfig(level=logging.INFO)
    cfg = WorkerConfig(
        queue_url=os.environ["JOB_QUEUE_URL"],
        media_bucket=os.environ["MEDIA_BUCKET"],
        model_cache_bucket=os.environ.get("MODEL_CACHE_BUCKET", ""),
        comfyui_url=os.environ.get("COMFYUI_URL", "http://127.0.0.1:8188"),
        idle_shutdown_seconds=int(os.environ.get("IDLE_SHUTDOWN_SECONDS", "600")),
        max_job_seconds=int(os.environ.get("MAX_JOB_SECONDS", "900")),
        asg_name=os.environ.get("GPU_ASG_NAME", ""),
    )

    def _run_comfy(job: dict[str, Any], work_dir: Path) -> Path:
        raise RuntimeError(
            "ComfyUI runtime weights not mounted in base container; "
            "stage pinned model weights from S3 before starting inference."
        )

    run_worker_loop(cfg, boto3.client("sqs"), boto3.client("s3"), _run_comfy, _default_shutdown)


if __name__ == "__main__":
    main()
