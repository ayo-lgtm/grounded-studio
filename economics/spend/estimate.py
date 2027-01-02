"""What a project will cost, before anything is spent.

Money is counted in whole millionths of a dollar so sums are exact. Every line is
rounded up. A price we do not have, or have not checked recently, is listed as
unknown. It is never treated as free.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

MICRO = 1_000_000
PRICES = Path(__file__).with_name("prices.json")
MAX_ATTEMPTS = 5
MAX_VARIANTS = 10


def load_prices(path: Path | str = PRICES) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def micros(usd) -> int:
    """Dollars to millionths, rounded up. Pass text or Decimal, not a float, for exact prices."""
    value = Decimal(str(usd))
    if not value.is_finite() or value < 0:
        raise ValueError("an amount of money must be zero or more")
    return int((value * MICRO).to_integral_value(ROUND_CEILING))


def dollars(amount: int) -> str:
    return f"{Decimal(amount) / MICRO:.6f}"


def _whole(value, low, high, name):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be a whole number from {low} to {high}")
    return value


def line(what: str, price_id: str, quantity, *, scene: str | None = None,
         variants: int = 1, max_attempts: int = 1) -> dict:
    """One thing to be charged for. max_attempts includes the first try."""
    amount = Decimal(str(quantity))
    if not amount.is_finite() or amount < 0:
        raise ValueError("quantity must be zero or more")
    return {"what": what, "price_id": price_id, "quantity": str(amount), "scene": scene,
            "variants": _whole(variants, 1, MAX_VARIANTS, "variants"),
            "max_attempts": _whole(max_attempts, 1, MAX_ATTEMPTS, "max_attempts")}


def cloud_render(billed_seconds, *, scene: str | None = None, max_attempts: int = 1,
                 memory_mb: int = 3008, disk_mb: int = 3072) -> list[dict]:
    """The Ohio renderer in infra/aws/creative/worker.yaml, at its deployed size."""
    seconds = Decimal(str(billed_seconds))
    gb = Decimal(1024)
    return [
        line("Cloud render, processor", "aws.lambda_gb_second", seconds * memory_mb / gb, scene=scene, max_attempts=max_attempts),
        line("Cloud render, disk", "aws.lambda_disk_gb_second", seconds * max(0, disk_mb - 512) / gb, scene=scene, max_attempts=max_attempts),
        line("Cloud render, start", "aws.lambda_request", 1, scene=scene, max_attempts=max_attempts),
    ]


def cloud_voice(text: str, *, scene: str | None = None, max_attempts: int = 1) -> list[dict]:
    """director.py asks Polly twice per script: once for sound, once for word times."""
    return [line("Cloud narration", "aws.polly_standard_character", 2 * len(text), scene=scene, max_attempts=max_attempts)]


def gpu_run(minutes, *, scene: str | None = None) -> list[dict]:
    """One run of infra/aws/creative/gpu-worker.yaml. Minutes run from launch to terminated."""
    hours = Decimal(str(minutes)) / 60
    return [
        line("GPU worker", "aws.gpu_g6e_xlarge_hour", hours, scene=scene),
        line("GPU worker disk", "aws.gp3_gb_month", 120 * hours / 730, scene=scene),
        line("GPU worker disk speed", "aws.gp3_mibps_month", 375 * hours / 730, scene=scene),
        line("GPU run supervisor", "aws.step_change", 4 * Decimal(str(minutes)) + 20, scene=scene),
    ]


def gpu_models(build_minutes, *, stored_gb=85, days=14) -> list[dict]:
    """Storing the models and worker image once. They delete themselves after 14 days."""
    return [
        line("Prepare models", "aws.codebuild_medium_minute", build_minutes),
        line("Store models", "aws.s3_gb_month", Decimal(stored_gb) * days / 30),
    ]


def quote(lines: list[dict], *, provider: str, model: str, prices: dict | None = None,
          only_scenes: set[str] | None = None, today: date | None = None) -> dict:
    """Price a list of lines. only_scenes prices a revision: just the scenes that changed.

    expected is one try of everything. maximum also pays for every allowed retry.
    maximum is None while anything is unknown, and such a quote cannot be approved.
    """
    book = prices or load_prices()
    today = today or date.today()
    priced, unknown, scenes = [], [], {}
    expected = maximum = 0
    for item in lines:
        if only_scenes is not None and item["scene"] not in only_scenes:
            continue
        price = book["prices"].get(item["price_id"])
        reason = None
        if price is None:
            reason = "no price on file"
        elif not price.get("never_stale"):
            age = (today - date.fromisoformat(price["checked"])).days
            if not 0 <= age <= book["max_age_days"]:
                reason = f"price last checked {price['checked']}"
        row = dict(item)
        if reason:
            row.update(expected=None, maximum=None, why_unknown=reason)
            unknown.append({"what": item["what"], "price_id": item["price_id"], "scene": item["scene"], "why": reason})
        else:
            once = micros(Decimal(price["usd"]) * Decimal(item["quantity"]) * item["variants"])
            row.update(expected=once, maximum=once * item["max_attempts"], unit=price["unit"],
                       usd_per_unit=price["usd"], price_checked=price["checked"])
            expected += once
            maximum += once * item["max_attempts"]
            total = scenes.setdefault(item["scene"] or "whole project", {"expected": 0, "maximum": 0})
            total["expected"] += once
            total["maximum"] += once * item["max_attempts"]
        priced.append(row)
    body = {"version": 1, "provider": provider, "model": model, "lines": priced, "by_scene": scenes,
            "unknown": unknown, "known_expected": expected, "maximum": None if unknown else maximum}
    body["fingerprint"] = fingerprint(body)
    return body


def fingerprint(body: dict) -> str:
    """Changes when the provider, model, amount or any line changes, so an old approval cannot be reused."""
    data = {k: v for k, v in body.items() if k != "fingerprint"}
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
