"""Opt-in private ComfyUI adapter for creative clips, not briefing evidence."""
from __future__ import annotations

import copy
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit, urlencode
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request

from .egress import assert_private_model
from .policy import assert_not_hosted_runtime

class CreativeError(RuntimeError):
    pass

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise CreativeError("GPU endpoint redirects refused")

class CreativeVideo:
    """Operator-owned API-format workflow; never accept arbitrary user graphs."""
    def __init__(self, endpoint: str):
        assert_not_hosted_runtime()
        if os.environ.get("GROUNDED_CREATIVE_ENABLED") != "1":
            raise CreativeError("creative generation disabled")
        self.endpoint = assert_private_model(endpoint)
        u = urlsplit(self.endpoint)
        if u.scheme not in ("http", "https") or u.username or u.password or u.query or u.fragment or u.path:
            raise CreativeError("expected private HTTP origin")
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def _request(self, path, payload=None, limit=2*1024*1024):
        req = Request(self.endpoint + path, data=None if payload is None else json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
        with self.opener.open(req, timeout=30) as response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise CreativeError("GPU response exceeds limit")
        return data

    def submit(self, workflow, *, prompt_node, seed_node, prompt, seed,
               image_node=None, reference=None):
        if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 4000:
            raise CreativeError("invalid prompt")
        if type(seed) is not int or not 0 <= seed < 2**63:
            raise CreativeError("invalid seed")
        graph = copy.deepcopy(workflow)
        if graph[prompt_node]["class_type"] != "CLIPTextEncode":
            raise CreativeError("unsupported prompt node")
        sampler = graph[seed_node]
        field = {"KSampler": "seed", "KSamplerAdvanced": "noise_seed"}.get(sampler["class_type"])
        if not field:
            raise CreativeError("unsupported sampler node")
        if field == "noise_seed" and sampler["inputs"].get("add_noise") != "enable":
            raise CreativeError("select the sampler that adds initial noise")
        if image_node is not None or reference is not None:
            if (not image_node or not isinstance(reference, str) or ".." in reference
                    or not re.fullmatch(r"[a-zA-Z0-9_-]{1,120}\.(?:png|jpg|jpeg|webp)", reference)
                    or graph[image_node]["class_type"] != "LoadImage"):
                raise CreativeError("expected a staged reference image and LoadImage node")
            graph[image_node]["inputs"]["image"] = reference
        graph[prompt_node]["inputs"]["text"] = prompt
        sampler["inputs"][field] = seed
        result = json.loads(self._request("/prompt", {"prompt": graph}))
        job = result.get("prompt_id", "")
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", job):
            raise CreativeError("invalid GPU job identifier")
        return job

    def wait(self, job, timeout=600):
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", job):
            raise CreativeError("invalid GPU job identifier")
        if not 1 <= timeout <= 1800:
            raise CreativeError("invalid timeout")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            record = json.loads(self._request("/history/" + job)).get(job)
            if record:
                status = record.get("status", {})
                if status.get("status_str") != "success":
                    raise CreativeError("GPU job failed")
                for node in record.get("outputs", {}).values():
                    for kind in ("videos", "gifs", "images"):
                        for item in node.get(kind, []):
                            name = item.get("filename", "")
                            sub = item.get("subfolder", "")
                            if (re.fullmatch(r"[A-Za-z0-9_.-]+\.mp4", name)
                                and ".." not in name and not sub and item.get("type") == "output"):
                                return item
                raise CreativeError("no supported MP4 output")
            time.sleep(2)
        raise CreativeError("timed out; job may still be running; do not retry automatically")

    def download(self, item, destination: Path):
        name = item.get("filename", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.mp4", name) or ".." in name or item.get("subfolder") or item.get("type") != "output":
            raise CreativeError("invalid output")
        data = self._request("/view?" + urlencode({"filename": name, "type": "output"}), limit=128*1024*1024)
        if len(data) < 12 or data[4:8] != b"ftyp":
            raise CreativeError("not an MP4 container")
        with destination.open("xb") as out:
            out.write(data)
        return destination
