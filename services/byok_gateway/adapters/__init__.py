"""Every adapter that meets the contract. Add a provider by adding its class here."""
from __future__ import annotations

from ..contract import Adapter, Fault, FaultCode
from .bedrock import BedrockVideo
from .fal import Fal
from .mapped import Mapped
from .runway import Runway
from .text import OpenAI, OpenAICompatible, OpenRouter
from .simulated import Simulated

ADAPTERS: dict[str, type[Adapter]] = {c.provider: c for c in (
    Runway, Fal, BedrockVideo, OpenAI, OpenRouter, OpenAICompatible, Mapped, Simulated)}


def adapter_class(provider: str) -> type[Adapter]:
    try:
        return ADAPTERS[provider]
    except KeyError:
        raise Fault(FaultCode.UNSUPPORTED_OPERATION, "That provider is not available here.") from None
