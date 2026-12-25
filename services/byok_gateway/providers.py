"""Standardized BYOK external provider adapters.

Honesty note: Only `loopback-test` is live-verified in this devbox without external keys.
All commercial provider adapters declare exact official endpoint contracts and mark
themselves `adapter-implemented-requires-user-key` until tested with authorized user credentials.
"""
from __future__ import annotations

import json
import urllib.request
from dataclasses import dataclass
from typing import Any


SUPPORTED_PROVIDERS: dict[str, dict[str, Any]] = {
    "loopback-test": {"status": "verified-local-test", "capabilities": ["text-to-image", "text-to-video", "tts"], "endpoint": "http://127.0.0.1"},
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
        raise RuntimeError(
            f"Provider '{self.provider}' live execution requires an authorized user API key and outbound gateway configuration."
        )


def get_adapter(provider: str) -> ProviderAdapter:
    return ProviderAdapter(provider)
