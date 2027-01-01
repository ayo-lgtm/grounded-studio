"""The studio's side of the Provider Center.

Keys live in a separate program on this computer (``services/byok_gateway``). The page never talks to it. It asks the
studio, and the studio passes on only the calls listed here. Footage is read from the studio's own store, so a page
cannot claim rights to something or send a private file.
"""
from __future__ import annotations

import base64
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request

from grounded.net import NetError, local_call
from grounded.production.store import RIGHTS, Store

ROOT = Path(__file__).resolve().parents[2]
ID = r"[A-Za-z0-9_-]{1,80}"
PASS = [(m, re.compile(p)) for m, p in (
    ("POST", "/connections"), ("POST", f"/connections/{ID}/(check|contract-test)"), ("PUT", f"/connections/{ID}/(key|enabled|budget)"),
    ("DELETE", f"/connections/{ID}"), ("PUT", "/limits"), ("POST", "/stop"), ("GET", f"/jobs/{ID}"), ("POST", f"/jobs/{ID}/(cancel|look-up)"),
    ("PUT", f"/jobs/{ID}/cost"), ("DELETE", f"/jobs/{ID}/provider-copy"))]
MAX_VIDEO = 500 * 1024 * 1024


class Gateway:
    """Starts the key-holding program when it is first needed and stops it with the studio."""

    def __init__(self, folder: Path | None = None):
        self.folder, self.port, self.token = folder, 0, secrets.token_urlsafe(32)
        self.proc: subprocess.Popen[bytes] | None = None
        self.lock = threading.Lock()

    def _start(self) -> None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        env = {**os.environ, "PYTHONPATH": os.pathsep.join((str(ROOT / "services"), str(ROOT))), "BYOK_PORT": str(self.port),
               "BYOK_GATEWAY_TOKEN": self.token, "BYOK_STOP_WITH_PARENT": "1"}
        if self.folder:
            env["BYOK_DATA_DIR"] = str(self.folder)
        self.proc = subprocess.Popen([sys.executable, "-m", "byok_gateway"], cwd=ROOT, env=env, stdin=subprocess.PIPE,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(150):
            if self.proc.poll() is not None:
                break
            try:
                if self._send("GET", "/health", timeout=2)[0] == 200:
                    return
            except NetError:
                threading.Event().wait(0.1)
        self.stop()
        raise HTTPException(503, "The Provider Center did not start. Restart the studio. Videos made on this computer still work.")

    def _send(self, method: str, path: str, payload: Any = None, **kw: Any) -> tuple[int, bytes]:
        return local_call(method, self.port, path, payload=payload, headers={"X-Gateway-Token": self.token, "X-Tenant-Id": "founder"}, **kw)

    def raw(self, method: str, path: str, payload: Any = None, **kw: Any) -> bytes:
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self._start()
        try:
            status, body = self._send(method, path, payload, **{"timeout": 120, **kw})
        except NetError:
            raise HTTPException(503, "The Provider Center is not answering. Nothing was sent again. Check the job list before you retry.") from None
        if status >= 400:
            try:
                data = json.loads(body)
            except ValueError:
                data = {}
            said = (data.get("problem") or {}).get("message") or data.get("detail")
            if isinstance(said, list):  # which field was wrong, never what was typed in it
                said = "Check " + ", ".join(sorted({str(e["loc"][-1]).replace("_", " ") for e in said})) + "."
            raise HTTPException(status, said if isinstance(said, str) else "That did not work.")
        return body

    def call(self, method: str, path: str, payload: Any = None) -> Any:
        return json.loads(self.raw(method, "/v1" + path, payload))

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc and proc.poll() is None:
            proc.stdin.close()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()


def first_frame(path: str, at: float) -> bytes:
    """One picture under the size every provider accepts."""
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe", "-ss", f"{at:.3f}", "-i", path, "-frames:v", "1",
                        "-vf", "scale='min(1280,iw)':-2", "-q:v", "3", "-f", "mjpeg", "-"], capture_output=True, timeout=30)
    if p.returncode or not p.stdout:
        raise HTTPException(422, "No picture could be taken at that time. Choose an earlier moment.")
    return p.stdout


def providers_router(store: Store, gate: Gateway) -> APIRouter:
    api = APIRouter(prefix="/providers")

    def shot(body: dict[str, Any]) -> dict[str, Any]:
        """The request to price or send. The only picture it can carry is one the studio took from its own footage."""
        raw = body.get("shot")
        if not isinstance(raw, dict):
            raise HTTPException(422, "Describe the clip first.")
        made = {k: raw[k] for k in ("model", "prompt", "duration", "ratio", "resolution", "audio", "seed") if raw.get(k) is not None}
        start = body.get("start")
        if start:
            try:
                a, at = store.asset(str(start["asset_id"])), max(0.0, float(start.get("at") or 0))
            except (KeyError, TypeError, ValueError):
                raise HTTPException(404, "That footage is not in this studio.") from None
            if a["workspace"] != "creative" or a["rights"] not in RIGHTS:
                raise HTTPException(403, "Private briefing material cannot be sent to a provider.")
            if start.get("approved") is not True:
                raise HTTPException(422, "Confirm that this picture may be sent to the provider.")
            data = first_frame(a["file"], min(at, max(0.0, a["probe"]["duration"] - 0.1)))
            made["images"] = [{"asset_id": a["id"], "name": a["name"][:120], "workspace": a["workspace"], "rights": a["rights"], "approved": True,
                               "data_b64": base64.b64encode(data).decode()}]
        return {"connection_id": str(body.get("connection_id") or ""), "workspace": "creative", "shot": made}

    async def read(request: Request) -> dict[str, Any]:
        # Read by hand: the framework's own error would repeat what was sent, which can be a key.
        raw = await request.body()
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            body = None
        if not isinstance(body, dict) or len(raw) > 100_000:
            raise HTTPException(422, "That request could not be read.")
        return body

    from fastapi.concurrency import run_in_threadpool as aside

    @api.get("")
    def everything() -> dict[str, Any]:
        found = gate.call("GET", "/connections")
        return {**gate.call("GET", "/catalog"), **found, "limits": gate.call("GET", "/limits") if found["paid_work_available"] else None,
                "jobs": gate.call("GET", "/jobs?limit=20")["jobs"]}

    @api.post("/estimate")
    async def estimate(request: Request) -> dict[str, Any]:
        body = await read(request)
        return await aside(lambda: gate.call("POST", "/estimates", shot(body)))

    @api.post("/jobs", status_code=202)
    async def submit(request: Request) -> dict[str, Any]:
        body = await read(request)
        extra = {k: body.get(k) for k in ("estimate_id", "approved_max_usd", "idempotency_key")}
        extra["project"] = str(body.get("project") or "")[:80]
        return await aside(lambda: gate.call("POST", "/jobs", {**shot(body), **extra}))

    @api.post("/jobs/{jid}/keep", status_code=201)
    def keep(jid: str) -> dict[str, Any]:
        """Copy a finished clip into the studio's footage, marked as made by a model."""
        if not re.fullmatch(ID, jid):
            raise HTTPException(404, "job not found")
        job = gate.call("GET", f"/jobs/{jid}")
        note = f"{'Simulated practice clip' if job['simulated'] else 'Generated'} by {job['provider']} {job['model']}, job {jid}"
        old = store.one("SELECT id FROM assets WHERE rights_note=?", note)
        if old:
            return {k: v for k, v in store.asset(old["id"]).items() if k != "file"}
        data = gate.raw("GET", f"/v1/jobs/{jid}/video", limit=MAX_VIDEO)
        with tempfile.TemporaryDirectory(dir=store.root) as tmp:
            path = Path(tmp) / "clip.mp4"
            path.write_bytes(data)
            a = store.add_asset(path, f"{'Practice clip' if job['simulated'] else 'Generated clip'} {jid[4:10]}", "synthetic", note, True)
        return {k: v for k, v in a.items() if k != "file"}

    @api.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE"])
    async def forward(path: str, request: Request) -> Any:
        target = "/" + path
        if not any(m == request.method and p.fullmatch(target) for m, p in PASS):
            raise HTTPException(404, "not found")
        body = None if request.method in {"GET", "DELETE"} else await read(request)
        query = "?abandon_jobs=true" if request.method == "DELETE" and request.query_params.get("abandon_jobs") == "true" else ""
        return await aside(lambda: gate.call(request.method, quote(target) + query, body))

    return api
