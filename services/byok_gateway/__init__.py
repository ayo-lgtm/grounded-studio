"""Isolated, AES-256-GCM encrypted Bring Your Own Key (BYOK) gateway.

Kept strictly outside apps/ so confidential Grounded Studio briefings can never
access external provider credentials or route private data to third-party APIs.
"""
from .vault import ByokVault, ByokError, TenantAccessError, SpendLimitError
from .providers import SUPPORTED_PROVIDERS, ProviderAdapter, get_adapter

__all__ = [
    "ByokVault",
    "ByokError",
    "TenantAccessError",
    "SpendLimitError",
    "SUPPORTED_PROVIDERS",
    "ProviderAdapter",
    "get_adapter",
]
