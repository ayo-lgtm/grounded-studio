"""Platform copy: one set of true lines, cut to each platform's documented limits."""
from __future__ import annotations

import re
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from grounded.production import planner
from pydantic import Field
from skills.creative.common import PLATFORMS, Doc, Strict, opening


class Input(Strict):
    doc: Doc
    channels: list[str] = Field(min_length=1, max_length=6)
    today: date
    link: str = Field(default="", max_length=2000)
    campaign: str = Field(default="", max_length=80)
    hashtags: list[str] = Field(default=[], max_length=40)


class Post(Strict):
    channel: str
    label: str
    title: str
    text: str
    hashtags: list[str]
    alt_text: str
    link: str
    length: int
    limit: int | None
    problems: list[str]
    source: str


class Output(Strict):
    posts: list[Post]
    limits_checked_on: date
    warnings: list[str]


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def track(link: str, channel: str, campaign: str, content: str) -> str:
    u = urlsplit(link)
    if u.scheme != "https" or not u.hostname or u.username:
        raise ValueError("Use a full https link for the landing page.")
    q = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if not k.startswith("utm_")]
    q += [("utm_source", channel.split("_")[0]), ("utm_medium", "social"), ("utm_campaign", campaign), ("utm_content", content)]
    return urlunsplit((u.scheme, u.netloc, u.path, urlencode(q), u.fragment))


def run(inp: Input, ctx) -> dict:
    doc, kit, brief = inp.doc, inp.doc["brand"], inp.doc["brief"]
    hook = opening(doc)
    body = [s["line"] for s in doc["shots"][1:-1] if s["line"]]
    cta = planner.sentence(brief.get("cta") or kit.get("offer") or "")
    tags = list(dict.fromkeys("#" + re.sub(r"\W", "", t) for t in inp.hashtags if re.sub(r"\W", "", t)))
    posts, warnings = [], []
    age = (inp.today - date.fromisoformat(PLATFORMS["verified_on"])).days
    if age > PLATFORMS["stale_after_days"]:
        warnings.append(f"These platform limits were checked {age} days ago. Check them again before posting.")
    for ch in dict.fromkeys(inp.channels):
        if ch not in PLATFORMS["platforms"]:
            raise ValueError(f"There is no channel called {ch}.")
        rule, problems = PLATFORMS["platforms"][ch], []
        link = track(inp.link, ch, slug(inp.campaign or doc["name"]), doc["hook_id"]) if inp.link else ""
        use = tags[:rule["hashtags_max"]] if rule.get("hashtags_max") else tags
        if len(use) < len(tags):
            problems.append(f"Kept {len(use)} of {len(tags)} tags.")
        tail = [x for x in (cta, link if not ch.startswith("instagram") else "", kit.get("disclaimer", ""), " ".join(use)) if x]
        if link and ch.startswith("instagram"):
            problems.append("Links in Instagram captions cannot be tapped. Put the tracked link in the profile or the ad's button.")
        size = (lambda s: len(s.encode("utf-16-le")) // 2) if rule.get("caption_unit") == "utf16" else len
        kept, limit = list(body), rule["caption_max"]
        text = "\n\n".join(x for x in [hook, "\n".join(kept), *tail] if x)
        while limit and size(text) > limit and kept:
            kept.pop()
            text = "\n\n".join(x for x in [hook, "\n".join(kept), *tail] if x)
        if limit and size(text) > limit:
            problems.append(f"Still {size(text) - limit} characters too long.")
        if limit is None:
            problems.append("The platform's page does not state a length limit, so none was checked.")
        title = ""
        if cap := rule.get("title_max"):
            title = hook if len(hook) <= cap else hook[:cap + 1].rsplit(" ", 1)[0]
        alt = f"Video ad for {kit['name']}. " + " ".join(s["line"] for s in doc["shots"] if s["line"])
        if rule.get("alt_text_max") and len(alt) > rule["alt_text_max"]:
            alt = alt[:rule["alt_text_max"]].rsplit(" ", 1)[0]
        posts.append({"channel": ch, "label": rule["label"], "title": title, "text": text, "hashtags": use, "alt_text": alt, "link": link,
                      "length": size(text), "limit": limit, "problems": problems, "source": rule["source"]})
    return {"posts": posts, "limits_checked_on": PLATFORMS["verified_on"], "warnings": warnings}
