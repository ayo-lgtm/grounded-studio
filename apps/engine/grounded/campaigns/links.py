"""Campaign names, tracked links and landing-page checks. Nothing here opens the link."""
from __future__ import annotations

import ipaddress
import re
from datetime import date
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .presets import finding

MEDIUM = {"organic": "organic_social", "paid": "paid_social"}


def slug(text: str, size: int = 40) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:size].strip("-") or "untitled"


def campaign_name(brand: str, goal: str, name: str, start: date) -> str:
    """Date first, so names sort in any ad account."""
    return "_".join((start.strftime("%Y%m%d"), slug(brand, 20), slug(goal, 20), slug(name)))


def check_url(url: str) -> list[dict[str, str]]:
    parts = urlsplit(url.strip())
    bad = lambda t: [finding("block", "link", t)]  # noqa: E731
    try:
        host, _ = (parts.hostname or "").lower(), parts.port
    except ValueError:
        return bad("The landing page address is not valid.")
    if parts.scheme != "https":
        return bad("The landing page must start with https://.")
    if parts.username or parts.password:
        return bad("The landing page address must not contain a sign-in name or password.")
    try:
        ipaddress.ip_address(host)
        return bad("Use the site's name, not a number address.")
    except ValueError:
        pass
    if "." not in host or host.endswith((".local", ".internal", ".localhost", ".test", ".invalid", ".example")) or re.search(r"[\s\\]", url.strip()):
        return bad("The landing page must be a public website.")
    return []


def tracked(url: str, *, source: str, campaign: str, content: str, paid: bool = False, term: str = "") -> str:
    """Add the five standard tracking fields, replacing old ones and keeping everything else in the address."""
    if problems := check_url(url):
        raise ValueError(problems[0]["text"])
    parts = urlsplit(url.strip())
    keep = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.lower().startswith("utm_")]
    utm = [("utm_source", slug(source)), ("utm_medium", MEDIUM["paid" if paid else "organic"]), ("utm_campaign", campaign), ("utm_content", slug(content))]
    if term:
        utm.append(("utm_term", slug(term)))
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", urlencode(keep + utm), parts.fragment))


def landing_report(campaign: dict[str, Any]) -> list[dict[str, str]]:
    """What can be known without visiting the page, plus what a person has confirmed by opening it."""
    url = campaign["landing_page"]
    if not url:
        return [finding("warn", "link", "No landing page is set, so clicks cannot be tracked.")]
    out = check_url(url)
    seen = campaign.get("landing_check") or {}
    if seen.get("url") != url:
        out.append(finding("warn", "link", "Nobody has confirmed that this page opens. Open it on a phone, then mark it checked."))
    else:
        for key, text in (("opens", "The page did not open."), ("matches", "The page does not match the ad's offer."), ("mobile", "The page is hard to use on a phone.")):
            if not seen.get(key):
                out.append(finding("block", "link", text))
    return out
