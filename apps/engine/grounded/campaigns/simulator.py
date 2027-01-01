"""A pretend Meta for tests and demonstrations. Keeps state in memory, can be told to fail, and never opens a connection."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .meta import SCOPES


class Simulator:
    """Queue a fault with ``fail('media_publish', ...)``. ``after=True`` applies the action first, then loses the reply."""
    simulated = True

    def __init__(self, granted: set[str] | None = None, instagram: bool = True, polls: int = 1, quota: int = 0):
        self.granted, self.instagram, self.polls, self.quota = set(SCOPES) if granted is None else granted, instagram, polls, quota
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.items: dict[str, dict[str, Any]] = {}
        self.faults: dict[str, list[tuple[Any, bool]]] = {}
        self.published: list[str] = []
        self.revoked = False
        self.n = 1000

    def fail(self, step: str, fault: Any, after: bool = False) -> None:
        """``fault`` is 'timeout' or a (status, code) pair."""
        self.faults.setdefault(step, []).append((fault, after))

    def _step(self, method: str, url: str, params: dict[str, Any]) -> str:
        tail = url.split("?")[0].rstrip("/").split("/")[-1]
        if "rupload" in url:
            return "upload"
        if tail == "access_token":
            return "exchange" if params.get("grant_type") else "code"
        if tail == "video_reels":
            return "reel_" + params["upload_phase"]
        if tail.isdigit():
            return "status"
        return tail

    def call(self, method: str, url: str, params: dict[str, Any], headers: dict[str, str] | None = None, file: Path | None = None) -> tuple[int, Any]:
        step = self._step(method, url, params)
        self.calls.append((method, step, {k: v for k, v in params.items() if "token" not in k and "secret" not in k}))
        fault = self.faults.get(step) or []
        what, after = fault.pop(0) if fault else (None, False)
        if what and not after:
            return self._fault(what)
        out = self._answer(method, step, url, params, file)
        return self._fault(what) if what else out

    def _fault(self, what: Any) -> tuple[int, Any]:
        if what == "timeout":
            raise TimeoutError
        status, code = what
        return status, {"error": {"message": "simulated", "code": code}}

    def _new(self, **kw: Any) -> str:
        self.n += 1
        self.items[str(self.n)] = {"uploaded": 0, "polls": 0, "state": "IN_PROGRESS", **kw}
        return str(self.n)

    def _answer(self, method: str, step: str, url: str, params: dict[str, Any], file: Path | None) -> tuple[int, Any]:
        if self.revoked and step not in {"code", "exchange"}:
            return 400, {"error": {"code": 190}}
        if step in {"code", "exchange"}:
            return 200, {"access_token": f"SIMULATED-{step}-token", "token_type": "bearer", "expires_in": 5183944 if step == "exchange" else 3600}
        if step == "me":
            return 200, {"id": "700"}
        if step == "permissions":
            if method == "DELETE":
                self.revoked = True
                return 200, True
            return 200, {"data": [{"permission": s, "status": "granted" if s in self.granted else "declined"} for s in SCOPES]}
        if step == "accounts":
            page: dict[str, Any] = {"id": "800", "name": "Simulated Page", "access_token": "SIMULATED-page-token"}
            return 200, {"data": [page | ({"instagram_business_account": {"id": "900"}} if self.instagram else {})]}
        if step == "media":
            return 200, {"id": self._new(kind="ig", params=params)}
        if step == "upload":
            item = self.items[url.rsplit("/", 1)[1]]
            item["uploaded"] = file.stat().st_size if file else 0
            return 200, {"success": True}
        if step == "reel_start":
            vid = self._new(kind="fb")
            return 200, {"video_id": vid, "upload_url": "https://elsewhere.example/not-used"}
        if step == "reel_finish":
            self._publish(params["video_id"])
            return 200, {"success": True}
        if step == "status":
            return 200, self._status(url.rsplit("/", 1)[1])
        if step == "content_publishing_limit":
            return 200, {"data": [{"quota_usage": self.quota, "config": {"quota_total": 100}}]}
        if step == "media_publish":
            self._publish(params["creation_id"])
            return 200, {"id": "5" + params["creation_id"]}
        if step == "campaigns":
            if params.get("status") != "PAUSED" or "validate_only" not in params.get("execution_options", ""):
                return 400, {"error": {"code": 100}}
            return 200, {"success": True}
        return 400, {"error": {"code": 100}}

    def _publish(self, item: str) -> None:
        self.items[item]["state"] = "PUBLISHED"
        self.published.append(item)

    def _status(self, item: str) -> dict[str, Any]:
        it = self.items[item]
        it["polls"] += 1
        if it["state"] == "IN_PROGRESS" and it["uploaded"] and it["polls"] >= self.polls:
            it["state"] = "FINISHED"
        if it["kind"] == "ig":
            return {"status_code": it["state"], "id": item}
        done = it["state"] in {"FINISHED", "PUBLISHED"}
        return {"status": {"video_status": "ready" if done else "processing", "uploading_phase": {"status": "complete" if it["uploaded"] else "in_progress"},
                           "processing_phase": {"status": "complete" if done else "not_started"}, "publishing_phase": {"status": "complete" if it["state"] == "PUBLISHED" else "not_started"}}}
