"""A video service described by the person who uses it, for the common pattern: start a job, ask about it, fetch a file.

The description is data, never code. Values are only swapped in whole, the key goes only to the host of the addresses
given here, and the finished file is only fetched from hosts named here.
"""
from __future__ import annotations

import copy
import json
import re
from datetime import date
from typing import Any
from urllib.parse import quote, urlsplit

from ..contract import (Adapter, Checks, Estimate, Fault, FaultCode, JobState, ModelSpec, Snapshot, Submission,
                        VideoRequest)
from ..spending import check_entered_prices
from ..transport import Response, check_url, raise_for
from .runway import fetch_asset, per_second

HOST = re.compile(r"(?=.{4,200}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
INSIDE = (".local", ".localhost", ".internal", ".intranet", ".lan", ".home", ".corp", ".test", ".arpa")
HEADER = re.compile(r"[A-Za-z][A-Za-z0-9-]{1,40}")
NO_HEADER = {"host", "cookie", "content-length", "content-type", "transfer-encoding", "connection", "user-agent"}
PATH = re.compile(r"[A-Za-z0-9_$-]{1,60}(\.[A-Za-z0-9_$-]{1,60}){0,9}")
SHAPE = re.compile(r"[1-9][0-9]?:[1-9][0-9]?")
JOB = re.compile(r"[A-Za-z0-9._:-]{1,200}")
SLOTS_IN = ("{{prompt}}", "{{seconds}}", "{{seconds_text}}", "{{shape}}", "{{model}}")
TEXT = ("service", "model", "start_url", "status_url", "check_url", "key_header", "key_prefix", "id_at", "state_at",
        "video_at", "docs_page", "usd_per_second", "price_checked")
LISTS = ("done", "failed", "working", "file_hosts", "shapes", "seconds")


def bad(message: str) -> Fault:
    return Fault(FaultCode.INVALID_INPUT, message)


def outside_host(host: str) -> bool:
    return bool(HOST.fullmatch(host)) and not host.endswith(INSIDE)


def fill(node: Any, values: dict[str, Any]) -> Any:
    """Only a value that is exactly one blank is replaced, so a prompt can never change the shape of a request."""
    if isinstance(node, dict):
        return {k: fill(v, values) for k, v in node.items()}
    if isinstance(node, list):
        return [fill(v, values) for v in node]
    return values.get(node, node) if isinstance(node, str) else node


def blanks(node: Any) -> list[str]:
    if isinstance(node, dict):
        return [b for k, v in node.items() for b in ([k] if "{{" in k else []) + blanks(v)]
    if isinstance(node, list):
        return [b for v in node for b in blanks(v)]
    return [node] if isinstance(node, str) and "{{" in node else []


def pick(data: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        elif isinstance(data, dict):
            data = data.get(part)
        else:
            return None
    return data


def check_mapping(raw: str) -> dict[str, Any]:
    try:
        m = json.loads(raw)
    except ValueError:
        raise bad("The description of this service could not be read.") from None
    if not isinstance(m, dict) or len(raw) > 20_000 or set(m) - set(TEXT + LISTS + ("body",)):
        raise bad("The description of this service has parts the studio does not know.")
    m = {**{k: str(m.get(k) or "").strip() if k != "key_prefix" else str(m.get(k) or "") for k in TEXT},
         **{k: m.get(k) or [] for k in LISTS}, "body": m.get("body")}
    if not m["service"] or len(m["service"]) > 60 or not m["model"] or len(m["model"]) > 120:
        raise bad("Give the service a name and say which model to use.")
    hosts = set()
    for key, what in (("start_url", "start a video"), ("status_url", "ask about a video"), ("check_url", "check the key")):
        if key == "check_url" and not m[key]:
            continue
        host = (urlsplit(m[key]).hostname or "").lower()
        if not outside_host(host) or len(m[key]) > 500 or not m[key].isascii() or re.search(r"[\s\\]", m[key]):
            raise bad(f"The address to {what} must be a full web address starting with https://.")
        try:
            check_url(m[key], (host,))
        except Fault:
            raise bad(f"The address to {what} must be a full web address starting with https://.") from None
        hosts.add(host)
    if len(hosts) != 1:
        raise bad("All the addresses must be on the same site, because your key is sent to them.")
    if m["status_url"].count("{id}") != 1 or "{id}" in urlsplit(m["status_url"]).netloc or "{" in m["start_url"] + m["check_url"]:
        raise bad("The address to ask about a video needs {id} once, where the job number goes.")
    if not HEADER.fullmatch(m["key_header"]) or m["key_header"].lower() in NO_HEADER:
        raise bad("The name of the key header is not one that can carry a key.")
    if not re.fullmatch(r"[\x21-\x7e]{0,20} ?", m["key_prefix"]):
        raise bad("The word before the key is too long or has odd characters.")
    for key, what in (("id_at", "job number"), ("state_at", "status"), ("video_at", "video address")):
        if not PATH.fullmatch(m[key]):
            raise bad(f"Say where the {what} is in the answer.")
    for key in LISTS[:3]:
        if not isinstance(m[key], list) or len(m[key]) > 12 or not all(isinstance(w, str) and 0 < len(w.strip()) <= 60 for w in m[key]):
            raise bad("The status words must be short words.")
        m[key] = [w.strip().lower() for w in m[key]]
    words = m["done"] + m["failed"] + m["working"]
    if not m["done"] or not m["failed"] or len(set(words)) != len(words):
        raise bad("Give at least one word for finished and one for failed, and use each word once.")
    m["file_hosts"] = [str(h).strip().lower() for h in m["file_hosts"]]
    if not 1 <= len(m["file_hosts"]) <= 6 or not all(outside_host(h.removeprefix(".")) and h.count(".") >= (2 if h.startswith(".") else 1) for h in m["file_hosts"]):
        raise bad("Say which site the finished video is downloaded from, such as cdn.example.com.")
    if not all(type(s) is int and 1 <= s <= 60 for s in m["seconds"]) or not 1 <= len(m["seconds"]) <= 30:
        raise bad("Say which lengths the model makes, in whole seconds up to 60.")
    if not all(isinstance(s, str) and SHAPE.fullmatch(s) for s in m["shapes"]) or not 1 <= len(m["shapes"]) <= 10:
        raise bad("Say which shapes the model makes, such as 9:16.")
    m["seconds"], m["shapes"] = sorted(set(m["seconds"])), list(dict.fromkeys(m["shapes"]))
    used = blanks(m["body"])
    if not isinstance(m["body"], dict) or any(b not in SLOTS_IN for b in used):
        raise bad(f"In the request, a blank must be a whole value, and one of: {', '.join(SLOTS_IN)}.")
    if "{{prompt}}" not in used or "{{model}}" not in used and m["model"] not in json.dumps(m["body"]) + m["start_url"]:
        raise bad("The request must contain {{prompt}} where your words go, and the model's name or {{model}}.")
    if not {"{{seconds}}", "{{seconds_text}}"} & set(used) or "{{shape}}" not in used and len(m["shapes"]) > 1:
        raise bad("The request must contain {{seconds}}, and {{shape}} if there is more than one shape. Otherwise the price could be wrong.")
    price = {k: m[k] for k in ("usd_per_second", "price_checked") if m[k]}
    check_entered_prices(price, ("usd_per_second",))
    docs = urlsplit(m["docs_page"])
    if docs.scheme != "https" or not outside_host((docs.hostname or "").lower()) or len(m["docs_page"]) > 500:
        raise bad("Give the web page where you read the price and how the service works.")
    return m


class Mapped(Adapter):
    provider, label, version = "mapped", "Another video service", "1"
    slots = ("video",)
    config_fields = {"mapping": "Description of the service"}
    key_help = "Open the service's own API page first. You will copy an example request and its answers from there."
    data_handling = ("Your key and your words go to the address you give, and nowhere else. The studio has not checked "
                     "this service. Read its terms and its privacy page before you connect it.")

    def __init__(self, secret: str, config: dict[str, Any], transport: Any):
        super().__init__(secret, config, transport)
        if not config:  # the class can be asked what it is before anything is described
            return
        m = self.map = json.loads(config["mapping"])
        self.host = (urlsplit(m["start_url"]).hostname or "").lower()
        self.label = f"{m['service']} ({self.host})"
        self.data_handling = f"Your words go to {self.host}. You described this service yourself, and the studio has not checked it or its privacy terms."
        self.models = (ModelSpec(m["model"], m["model"], ("text-to-video",), m["docs_page"], m["price_checked"],
                                 ratios=tuple(m["shapes"]), durations=tuple(m["seconds"]), max_prompt=2000,
                                 usd_per_second=float(m["usd_per_second"]) if m["usd_per_second"] else None,
                                 price_source=m["docs_page"], notes=("Uses words only. Set up by you, so check the first result and the bill.",)),)

    @classmethod
    def check_config(cls, config: dict[str, Any]) -> dict[str, Any]:
        clean = super().check_config(config)
        return {"mapping": json.dumps(check_mapping(clean.get("mapping", "")))}

    def _call(self, method: str, url: str, body: Any = None, *, secret: str | None = None) -> Response:
        m = self.map
        return self.http.send(method, url, hosts=(self.host,), timeout=90, body=None if body is None else json.dumps(body).encode(),
                              headers={m["key_header"]: m["key_prefix"] + (secret or self._secret), "Content-Type": "application/json", "Accept": "application/json"})

    def check(self) -> Checks:
        url = self.map["check_url"]
        if not url:
            return Checks(None, None, "No page to check the key was given, so the key is only tested by your first clip.")
        raise_for(self._call("GET", url), self.label)
        if self._call("GET", url, secret="not-a-real-key-0000").status not in (401, 403):
            return Checks(None, None, "That page answers any key, so it cannot show whether yours works.")
        return Checks(True, None, f"{self.label} accepted the key and refused a wrong one. Whether it may start jobs is only known once one is sent.")

    def estimate(self, req: VideoRequest) -> Estimate:
        self.validate(req)
        m = self.map
        if not m["usd_per_second"]:
            return Estimate(None, "unknown", "You have not entered a price for this service.", m["docs_page"])
        return per_second(f"{self.host}_{m['model']}_second", m["usd_per_second"], req.duration, m["price_checked"], m["docs_page"], "entered-by-you",
                          f"From the price you entered, read on {date.fromisoformat(m['price_checked']):%d %B %Y}")

    def submit(self, req: VideoRequest, *, idempotency_key: str, callback_url: str = "") -> Submission:
        self.validate(req)
        if req.audio:
            raise bad("Sound is not part of this setup.")
        m = self.map
        body = fill(copy.deepcopy(m["body"]), {"{{prompt}}": req.prompt, "{{seconds}}": req.duration, "{{seconds_text}}": str(req.duration), "{{shape}}": req.ratio, "{{model}}": req.model})
        resp = self._call("POST", m["start_url"], body)
        raise_for(resp, self.label, submitting=True)
        try:
            found = pick(resp.json(), m["id_at"])
        except Fault:
            found = None
        job = str(found) if isinstance(found, (str, int)) and not isinstance(found, bool) else ""
        if not JOB.fullmatch(job) or set(job) <= {"."}:
            raise Fault(FaultCode.BAD_RESPONSE, f"{self.label} accepted something but gave no job number where you said it would be.", ambiguous=True)
        return Submission(job)

    def status(self, job_id: str, handle: dict[str, Any]) -> Snapshot:
        m = self.map
        resp = self._call("GET", m["status_url"].replace("{id}", quote(job_id, safe="")))
        raise_for(resp, self.label)
        data = resp.json()
        word = str(pick(data, m["state_at"])).strip().lower()
        if word in m["done"]:
            url = pick(data, m["video_at"])
            return Snapshot(JobState.COMPLETED, 1.0, asset_urls=(url,) if isinstance(url, str) else ())
        if word in m["failed"]:
            return Snapshot(JobState.FAILED, fault=Fault(FaultCode.VENDOR_OUTAGE, f"{self.label} could not finish this shot. Look in your account there for the reason."))
        if word in m["working"]:
            return Snapshot(JobState.RUNNING)
        return Snapshot(JobState.UNKNOWN, fault=Fault(FaultCode.BAD_RESPONSE, "The service gave a status word you did not list. Look in your account there."))

    def download(self, snap: Snapshot, max_bytes: int) -> bytes:
        if snap.asset_urls:
            try:
                check_url(snap.asset_urls[0], tuple(self.map["file_hosts"]))
            except Fault:
                host = (urlsplit(snap.asset_urls[0]).hostname or "")[:100]
                where = f" It is on {host}." if HOST.fullmatch(host.lower()) else ""
                raise Fault(FaultCode.BAD_RESPONSE, f"The video is finished, but not on a site you listed, so it was not fetched.{where} You can download it from your account there.") from None
        return fetch_asset(self, snap, tuple(self.map["file_hosts"]), max_bytes)
