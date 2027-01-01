"""Text through the OpenAI chat-completions shape: OpenAI, OpenRouter, or a server the operator approved.

OpenRouter pages read 2027-01-01 (stored copies from 2026-11-05): overview, provider selection, limits, models,
errors, data collection. No OpenAI page was read for this change, so its adapter is the generic protocol only.
"""
from __future__ import annotations

import json
import os
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

from ..contract import Adapter, Checks, Estimate, Fault, FaultCode, Price
from ..spending import check_entered_prices, price_total
from ..transport import check_url, raise_for

LOCAL = ("127.0.0.1", "localhost")


class OpenAICompatible(Adapter):
    """``base_url`` must be on this computer or named by the operator in BYOK_TEXT_HOSTS (comma separated)."""

    provider, label, version = "openai-compatible", "Compatible text service", "1"
    slots = ("planning", "scripts")
    config_fields = {"base_url": "Address ending in /v1", "model": "Model name",
                     "usd_per_million_in": "Price per million input tokens, if you know it",
                     "usd_per_million_out": "Price per million output tokens, if you know it",
                     "price_checked": "Date you read those prices, such as 2027-01-31"}
    key_help = "Use the key your text service gave you. A server on this computer usually accepts any value."
    data_handling = "Your brief and script go to the address you chose."
    token_field = "max_tokens"

    @classmethod
    def hosts(cls) -> tuple[str, ...]:
        extra = (h.strip().lower() for h in os.environ.get("BYOK_TEXT_HOSTS", "").split(","))
        return LOCAL + tuple(h for h in extra if h and not h.startswith("."))

    @classmethod
    def check_config(cls, config: dict[str, Any]) -> dict[str, Any]:
        clean = super().check_config(config)
        if "base_url" in cls.config_fields:
            url = clean.get("base_url", "").rstrip("/")
            parts = urlsplit(url)
            if parts.query or parts.fragment:
                raise Fault(FaultCode.INVALID_INPUT, "Give a plain address ending in /v1.")
            try:
                check_url(url, cls.hosts())
            except Fault:
                raise Fault(FaultCode.INVALID_INPUT, "That address is not approved. Use a server on this computer, or "
                                                     "ask whoever runs the studio to approve the service.") from None
            clean["base_url"] = url
        if "usd_per_million_in" in cls.config_fields:
            check_entered_prices(clean, ("usd_per_million_in", "usd_per_million_out"))
        return clean

    def _base(self) -> str:
        return self.config["base_url"]

    def _call(self, method: str, path: str, body: Any = None, *, submitting: bool = False) -> Any:
        resp = self.http.send(method, self._base() + path, hosts=self.hosts(), timeout=120,
                              headers={"Authorization": f"Bearer {self._secret}", "Content-Type": "application/json"},
                              body=None if body is None else json.dumps(body).encode())
        raise_for(resp, self.label, submitting=submitting)
        try:
            data = resp.json()
        except Fault as exc:
            exc.ambiguous = submitting  # answered, so it may have been billed
            raise
        if not isinstance(data, dict):
            raise Fault(FaultCode.BAD_RESPONSE, f"{self.label} sent an unexpected answer.", ambiguous=submitting)
        return data

    def check(self) -> Checks:
        self._call("GET", "/models")
        return Checks(True, None, f"{self.label} accepted the key.")

    @property
    def on_this_computer(self) -> bool:
        return (urlsplit(self._base()).hostname or "") in LOCAL

    def _prices(self, model: str) -> tuple[Decimal, Decimal, str] | None:
        """Dollars per million tokens in and out, and the date they were read."""
        try:
            return (Decimal(self.config["usd_per_million_in"]), Decimal(self.config["usd_per_million_out"]),
                    self.config["price_checked"])
        except KeyError:
            return None

    def estimate_text(self, model: str, messages: list[dict[str, str]], max_tokens: int) -> Estimate:
        if self.on_this_computer:
            return Estimate(0.0, "local", "Runs on this computer.")
        found = self._prices(model)
        if found is None:
            return Estimate(None, "unknown", "The price of this model is not known. Add it to the connection first.")
        # One token per UTF-8 byte is more than common tokenizers produce, so this is a ceiling.
        size = sum(len(m["content"].encode()) + 16 for m in messages)
        prices = tuple(Price(f"{self.provider}.{model}_{way}", f"Text {way}", format(usd / 1_000_000, "f"), "token",
                             str(n), found[2], self.label)
                       for way, usd, n in (("in", found[0], size), ("out", found[1], max_tokens)))
        return Estimate(price_total(prices), "published-price" if self.provider == "openrouter" else "entered-by-you",
                        f"At most {size} tokens in and {max_tokens} out", "", prices)

    def _body(self, model: str, messages: list[dict[str, str]], max_tokens: int) -> dict[str, Any]:
        return {"model": model, "messages": messages, self.token_field: max_tokens, "stream": False}

    def complete(self, model: str, messages: list[dict[str, str]], max_tokens: int) -> tuple[str, float | None]:
        """Return the text and what it cost, or None when the service did not say."""
        data = self._call("POST", "/chat/completions", self._body(model, messages, max_tokens), submitting=True)
        if data.get("error"):  # documented: errors can arrive with HTTP 200
            raise Fault(FaultCode.VENDOR_OUTAGE, f"{self.label} could not write this.", retryable=True, ambiguous=True)
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            text = None
        if not isinstance(text, str) or not text.strip():
            raise Fault(FaultCode.BAD_RESPONSE, f"{self.label} sent back no text.", ambiguous=True)
        return text, self._cost(model, usage)

    def _cost(self, model: str, usage: dict[str, Any]) -> float | None:
        prices = self._prices(model)
        try:
            return None if prices is None else float(
                (usage["prompt_tokens"] * prices[0] + usage["completion_tokens"] * prices[1]) / 1_000_000)
        except (KeyError, TypeError):
            return None


class OpenAI(OpenAICompatible):
    provider, label = "openai", "OpenAI"
    config_fields = {k: v for k, v in OpenAICompatible.config_fields.items() if k != "base_url"}
    key_help = "Create a key in the OpenAI API dashboard. A ChatGPT subscription does not include API use."
    data_handling = "Your brief and script go to OpenAI."
    token_field = "max_completion_tokens"

    @classmethod
    def hosts(cls) -> tuple[str, ...]:
        return ("api.openai.com",)

    def _base(self) -> str:
        return "https://api.openai.com/v1"


class OpenRouter(OpenAICompatible):
    """Creative, nonconfidential text only. Every request asks for no data collection and zero retention."""

    provider, label = "openrouter", "OpenRouter"
    config_fields = {"model": "Model name, such as vendor/model"}
    key_help = "Create a key at https://openrouter.ai/keys and set a spending limit on it there too."
    data_handling = ("Your brief and script go to OpenRouter and one model company. We only allow companies that keep "
                     "nothing and do not train on it. If none qualifies the request fails.")

    @classmethod
    def hosts(cls) -> tuple[str, ...]:
        return ("openrouter.ai",)

    def _base(self) -> str:
        return "https://openrouter.ai/api/v1"

    def check(self) -> Checks:
        data = self._call("GET", "/key").get("data")
        left = data.get("limit_remaining") if isinstance(data, dict) else None
        if isinstance(left, (int, float)) and left <= 0:
            return Checks(True, False, "The key works but has no allowance left.")
        return Checks(True, True, "OpenRouter accepted the key.")

    def _prices(self, model: str) -> tuple[Decimal, Decimal, str] | None:
        cached = getattr(self, "_price_cache", {})
        if model not in cached:
            cached[model] = None
            for row in self._call("GET", "/models").get("data") or []:
                if isinstance(row, dict) and row.get("id") == model:
                    try:
                        pair = [Decimal(str(row["pricing"][k])) * 1_000_000 for k in ("prompt", "completion")]
                        if all(p.is_finite() and p >= 0 for p in pair):
                            cached[model] = (pair[0], pair[1], date.today().isoformat())
                    except (KeyError, TypeError, InvalidOperation):
                        pass
            self._price_cache = cached
        return cached[model]

    def _body(self, model: str, messages: list[dict[str, str]], max_tokens: int) -> dict[str, Any]:
        body = super()._body(model, messages, max_tokens)
        body["provider"] = {"data_collection": "deny", "zdr": True, "allow_fallbacks": False,
                            "require_parameters": True}
        prices = self._prices(model)
        if prices:  # the cap is in dollars per million tokens, unlike the list, which is per token
            body["provider"]["max_price"] = {"prompt": float(prices[0]), "completion": float(prices[1])}
        return body

    def _cost(self, model: str, usage: dict[str, Any]) -> float | None:
        cost = usage.get("cost")
        ok = isinstance(cost, (int, float)) and not isinstance(cost, bool) and cost >= 0
        return float(cost) if ok else None
