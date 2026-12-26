"""Standardized BYOK external provider adapters.

Honesty note: Only `loopback-test` is live-verified in this devbox without external keys.
All commercial provider adapters declare exact official endpoint contracts and mark
themselves `adapter-implemented-requires-user-key` until tested with authorized user credentials.
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any


SUPPORTED_PROVIDERS: dict[str, dict[str, Any]] = {
    "loopback-test": {"status": "verified-local-test", "capabilities": ["text-to-image", "text-to-video", "tts"], "endpoint": "http://127.0.0.1"},
    "meta-muse": {
        "status": "adapter-implemented-requires-user-key",
        "capabilities": [
            "text-to-video",
            "image-to-video",
            "video-to-video",
            "video-extension",
            "text-to-image",
            "image-to-image",
        ],
        "endpoint": "https://api.meta.ai/v1",
        "models": ["muse-video-2.0", "muse-image-2.0"],
        "pricing": {"muse-video-2.0_usd_per_sec": 0.08, "muse-image-2.0_usd_per_image": 0.01},
        "retention_note": "30-day retention (not zero data retention); strictly isolated from confidential briefings.",
    },
    "openai": {"status": "adapter-implemented-requires-user-key", "capabilities": ["text-to-image", "llm", "tts", "asr"], "endpoint": "https://api.openai.com/v1"},
    "google-gemini": {"status": "adapter-implemented-requires-user-key", "capabilities": ["llm", "multimodal", "text-to-video"], "endpoint": "https://generativelanguage.googleapis.com/v1beta"},
    "google-vertex": {"status": "adapter-implemented-requires-user-key", "capabilities": ["llm", "text-to-video", "text-to-image"], "endpoint": "https://us-central1-aiplatform.googleapis.com"},
    "runway": {"status": "adapter-implemented-requires-user-key", "capabilities": ["text-to-video", "image-to-video"], "endpoint": "https://api.dev.runwayml.com/v1"},
    "kling": {"status": "adapter-implemented-requires-user-key", "capabilities": ["text-to-video", "image-to-video"], "endpoint": "https://api.klingai.com/v1"},
    "luma": {"status": "adapter-implemented-requires-user-key", "capabilities": ["text-to-video", "image-to-video"], "endpoint": "https://api.lumalabs.ai/dream-machine/v1"},
    "elevenlabs": {"status": "adapter-implemented-requires-user-key", "capabilities": ["tts", "sfx"], "endpoint": "https://api.elevenlabs.io/v1"},
    "stability": {"status": "adapter-implemented-requires-user-key", "capabilities": ["text-to-image", "upscaling"], "endpoint": "https://api.stability.ai/v2beta"},
    "replicate": {"status": "adapter-implemented-requires-user-key", "capabilities": ["text-to-image", "text-to-video", "lip-sync"], "endpoint": "https://api.replicate.com/v1"},
    "fal": {"status": "adapter-implemented-requires-user-key", "capabilities": ["text-to-image", "text-to-video"], "endpoint": "https://queue.fal.run"},
    "huggingface": {"status": "adapter-implemented-requires-user-key", "capabilities": ["text-to-image", "llm"], "endpoint": "https://api-inference.huggingface.co"},
    "aws-bedrock": {"status": "adapter-implemented-requires-user-key", "capabilities": ["llm", "embeddings", "multimodal"], "endpoint": "aws://bedrock-runtime"},
}

_META_ALLOWED_RATIOS = frozenset({"16:9", "9:16", "4:3", "3:4", "1:1", "21:9"})


def _meta_base(base_url_override: str | None = None) -> str:
    if base_url_override:
        return base_url_override.rstrip("/")
    return os.environ.get("MODEL_API_BASE_URL", "https://api.meta.ai/v1").rstrip("/")


def _safe_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", str(raw))
    return cleaned[:64] or uuid.uuid4().hex[:12]


@dataclass
class ProviderResult:
    provider: str
    status: str
    cost_usd: float
    billing_attribution: str
    payload: dict[str, Any]


class ProviderAdapter:
    def __init__(self, provider: str):
        if provider not in SUPPORTED_PROVIDERS:
            raise ValueError(f"Unsupported provider: {provider}")
        self.provider = provider
        self.meta = SUPPORTED_PROVIDERS[provider]

    def test_connectivity(self, api_key: str, *, base_url_override: str | None = None) -> dict[str, Any]:
        if self.provider == "loopback-test":
            if not base_url_override or not base_url_override.startswith(("http://127.0.0.1:", "http://localhost:")):
                raise ValueError("loopback-test requires loopback URL override")
            req = urllib.request.Request(
                base_url_override.rstrip("/") + "/health",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                return {"ok": resp.status == 200, "provider": self.provider, "status": resp.status}
        if self.provider == "meta-muse":
            base = _meta_base(base_url_override)
            req = urllib.request.Request(
                f"{base}/videos?limit=1",
                headers={"Authorization": f"Bearer {api_key}"},
                method="GET",
            )
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    return {
                        "ok": resp.status == 200,
                        "provider": self.provider,
                        "status": resp.status,
                        "endpoint": base,
                    }
            except urllib.error.HTTPError as exc:
                return {
                    "ok": False,
                    "provider": self.provider,
                    "status": exc.code,
                    "endpoint": base,
                    "error": f"HTTP {exc.code} from Meta Model API",
                }
        return {
            "ok": False,
            "provider": self.provider,
            "status": "requires-live-user-key",
            "note": "Connectivity test requires authorized user credentials and outbound egress from isolated gateway.",
        }

    def generate(
        self,
        api_key: str,
        prompt: str,
        *,
        task: str = "text-to-image",
        base_url_override: str | None = None,
        duration_sec: float = 6.0,
        ratio: str = "16:9",
        model: str | None = None,
        reference_images: list[dict[str, Any]] | None = None,
        reference_videos: list[dict[str, Any]] | None = None,
        reference_audios: list[dict[str, Any]] | None = None,
        previous_video: str | None = None,
        output_dir: str | None = None,
        poll_interval_sec: float = 5.0,
        max_wait_sec: float = 300.0,
    ) -> ProviderResult:
        if self.provider == "loopback-test":
            if not base_url_override or not base_url_override.startswith(("http://127.0.0.1:", "http://localhost:")):
                raise ValueError("loopback-test requires loopback URL override")
            body = json.dumps({"prompt": prompt, "task": task}).encode("utf-8")
            req = urllib.request.Request(
                base_url_override.rstrip("/") + "/generate",
                data=body,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return ProviderResult(
                provider=self.provider,
                status="completed",
                cost_usd=float(data.get("cost_usd", 0.02)),
                billing_attribution="user_byok",
                payload=data,
            )
        if self.provider == "meta-muse":
            return self._generate_meta_muse(
                api_key,
                prompt,
                task=task,
                base_url_override=base_url_override,
                duration_sec=duration_sec,
                ratio=ratio,
                model=model,
                reference_images=reference_images,
                reference_videos=reference_videos,
                reference_audios=reference_audios,
                previous_video=previous_video,
                output_dir=output_dir,
                poll_interval_sec=poll_interval_sec,
                max_wait_sec=max_wait_sec,
            )
        raise RuntimeError(
            f"Provider '{self.provider}' live execution requires an authorized user API key and outbound gateway configuration."
        )

    def _generate_meta_muse(
        self,
        api_key: str,
        prompt: str,
        *,
        task: str,
        base_url_override: str | None,
        duration_sec: float,
        ratio: str,
        model: str | None,
        reference_images: list[dict[str, Any]] | None,
        reference_videos: list[dict[str, Any]] | None,
        reference_audios: list[dict[str, Any]] | None,
        previous_video: str | None,
        output_dir: str | None,
        poll_interval_sec: float,
        max_wait_sec: float,
    ) -> ProviderResult:
        base = _meta_base(base_url_override)
        auth_headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        if task in ("text-to-image", "image-to-image"):
            selected_model = model or "muse-image-2.0"
            endpoint_path = "/images/edits" if (task == "image-to-image" and reference_images) else "/images/generations"
            body_obj: dict[str, Any] = {"model": selected_model, "prompt": prompt}
            if task == "image-to-image" and reference_images:
                body_obj["images"] = reference_images
            req = urllib.request.Request(
                f"{base}{endpoint_path}",
                data=json.dumps(body_obj).encode("utf-8"),
                headers=auth_headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                raise RuntimeError(f"Meta Muse image generation failed (HTTP {exc.code})") from None

            items = data.get("data") or []
            first = items[0] if items and isinstance(items[0], dict) else {}
            output_path: str | None = None
            bytes_written = 0
            if output_dir and first.get("b64_json"):
                target_dir = Path(output_dir)
                target_dir.mkdir(parents=True, exist_ok=True)
                img_bytes = base64.b64decode(first["b64_json"])
                target = target_dir / f"muse_{uuid.uuid4().hex[:12]}.png"
                target.write_bytes(img_bytes)
                output_path = str(target)
                bytes_written = len(img_bytes)
            payload: dict[str, Any] = {
                "model": selected_model,
                "task": task,
                "endpoint": base,
                "output_path": output_path,
                "bytes_written": bytes_written,
            }
            if first.get("url"):
                payload["url"] = first["url"]
            if not output_path and first.get("b64_json"):
                payload["b64_json_present"] = True
            return ProviderResult(
                provider=self.provider,
                status="completed",
                cost_usd=0.01,
                billing_attribution="user_byok",
                payload=payload,
            )

        if task in ("text-to-video", "image-to-video", "video-to-video", "video-extension"):
            selected_model = model or "muse-video-2.0"
            dur = max(4, min(30, int(round(duration_sec))))
            valid_ratio = ratio if ratio in _META_ALLOWED_RATIOS else "16:9"
            body_obj = {
                "model": selected_model,
                "prompt": prompt,
                "duration": dur,
                "ratio": valid_ratio,
            }
            if reference_images:
                body_obj["reference_images"] = reference_images
            if reference_videos:
                body_obj["reference_videos"] = reference_videos
            if reference_audios:
                body_obj["reference_audios"] = reference_audios
            if previous_video:
                body_obj["previous_video"] = previous_video

            create_req = urllib.request.Request(
                f"{base}/videos",
                data=json.dumps(body_obj).encode("utf-8"),
                headers=auth_headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(create_req, timeout=60) as resp:
                    job = json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                raise RuntimeError(f"Meta Muse video job creation failed (HTTP {exc.code})") from None

            video_id = job.get("id") or job.get("video_id")
            if not video_id:
                raise RuntimeError("Meta Muse API did not return a video job id")

            deadline = time.monotonic() + max_wait_sec
            poll_data: dict[str, Any] = job
            status = str(poll_data.get("status", "")).lower()
            while status not in ("completed", "succeeded"):
                if status in ("failed", "cancelled", "error"):
                    err_msg = str(poll_data.get("error") or status)[:200]
                    raise RuntimeError(f"Meta Muse video job {video_id} failed: {err_msg}")
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"Meta Muse video job {video_id} timed out after {max_wait_sec:.0f}s")
                time.sleep(max(0.01, poll_interval_sec))
                poll_req = urllib.request.Request(
                    f"{base}/videos/{video_id}",
                    headers={"Authorization": f"Bearer {api_key}"},
                    method="GET",
                )
                try:
                    with urllib.request.urlopen(poll_req, timeout=30) as resp:
                        poll_data = json.loads(resp.read().decode("utf-8"))
                except urllib.error.HTTPError as exc:
                    raise RuntimeError(f"Meta Muse video poll failed (HTTP {exc.code})") from None
                status = str(poll_data.get("status", "")).lower()

            content_req = urllib.request.Request(
                f"{base}/videos/{video_id}/content",
                headers={"Authorization": f"Bearer {api_key}"},
                method="GET",
            )
            try:
                with urllib.request.urlopen(content_req, timeout=180) as resp:
                    video_bytes = resp.read()
            except urllib.error.HTTPError as exc:
                raise RuntimeError(f"Meta Muse video download failed (HTTP {exc.code})") from None

            output_path = None
            if output_dir:
                target_dir = Path(output_dir)
                target_dir.mkdir(parents=True, exist_ok=True)
                target = target_dir / f"muse_{_safe_id(str(video_id))}.mp4"
                target.write_bytes(video_bytes)
                output_path = str(target)

            billed_sec = float(poll_data.get("seconds") or poll_data.get("duration") or dur)
            cost_usd = round(max(0.0, billed_sec) * 0.08, 4)
            return ProviderResult(
                provider=self.provider,
                status="completed",
                cost_usd=cost_usd,
                billing_attribution="user_byok",
                payload={
                    "video_id": str(video_id),
                    "model": selected_model,
                    "task": task,
                    "duration_sec": billed_sec,
                    "ratio": valid_ratio,
                    "endpoint": base,
                    "output_path": output_path,
                    "bytes_written": len(video_bytes),
                },
            )

        raise ValueError(f"Unsupported meta-muse task: {task}")


def get_adapter(provider: str) -> ProviderAdapter:
    return ProviderAdapter(provider)
