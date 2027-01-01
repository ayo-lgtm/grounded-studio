"""Provider Center: the one object the studio talks to. Connections, prices, jobs and money.

Order of events for a paid clip: estimate, approve that exact estimate, hold the money, write the
job down, send it once, poll, settle the real cost, download, check the file.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .adapters import ADAPTERS, adapter_class
from .contract import (CONTRACT_VERSION, SLOTS, TERMINAL, Adapter, Estimate, Fault, FaultCode, InputImage, JobState, Snapshot,
                       Submission, VideoRequest)
from .media import inspect_video
from .simulator import run_contract_test
from .spending import is_current
from .transport import HttpsTransport
from .vault import ByokError, ByokVault, SpendLimitError, TenantAccessError

RIGHTS = ("own", "licensed", "synthetic")  # the same words the studio's asset store uses
ESTIMATE_LIFE = 15 * 60
MAX_OPEN_JOBS = 3
MAX_VIDEO = 500 * 1024 * 1024
MAX_IMAGE = 16 * 1024 * 1024
POLL_EVERY = 5.0
OPEN = tuple(s.value for s in JobState if s not in TERMINAL)

SCHEMA = """
CREATE TABLE IF NOT EXISTS estimates (
  estimate_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, fingerprint TEXT NOT NULL, usd REAL, quote_json TEXT,
  created_at REAL NOT NULL, used INT NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS jobs (
  job_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, workspace TEXT NOT NULL, idempotency_key TEXT NOT NULL,
  project TEXT NOT NULL, fingerprint TEXT NOT NULL, connection_id TEXT NOT NULL, provider TEXT NOT NULL, adapter_version TEXT NOT NULL,
  model TEXT NOT NULL, settings_json TEXT NOT NULL, synthetic INT NOT NULL, state TEXT NOT NULL,
  provider_job_id TEXT NOT NULL DEFAULT '', handle_json TEXT NOT NULL DEFAULT '{}', progress REAL,
  estimate_usd REAL, approved_max_usd REAL NOT NULL, cost_usd REAL, cost_basis TEXT NOT NULL DEFAULT '',
  fault_json TEXT, cancel_requested INT NOT NULL DEFAULT 0, asset_path TEXT, asset_json TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL, polled_at REAL NOT NULL DEFAULT 0,
  UNIQUE (tenant_id, idempotency_key)
);
CREATE TABLE IF NOT EXISTS defaults (
  tenant_id TEXT NOT NULL, workspace TEXT NOT NULL, slot TEXT NOT NULL, connection_id TEXT NOT NULL,
  model TEXT NOT NULL, PRIMARY KEY (tenant_id, workspace, slot)
);
"""


class ProviderCenter:
    def __init__(self, vault: ByokVault, output_root: Path | str, *, transport: Any = None,
                 guard: Any = None, callback_base: str = "", poll_every: float = POLL_EVERY):
        self.vault, self.out = vault, Path(output_root)
        self.http = transport or HttpsTransport()
        self.guard = guard  # spending.AppGuard; without it nothing real is bought
        self.callback_base = callback_base.rstrip("/")
        self.poll_every = poll_every
        with vault.lock:
            vault.conn.executescript(SCHEMA)

    # -- what exists -------------------------------------------------------------
    def catalog(self) -> dict[str, Any]:
        providers = [{
            "provider": c.provider, "label": c.label, "adapter_version": c.version, "slots": c.slots,
            "credential": c.credential, "synthetic": c.synthetic, "config_fields": c.config_fields,
            "key_help": c.key_help, "data_handling": c.data_handling, "can": sorted(c.supports),
            "models": [m.to_dict() for m in c.models], "latency": None,
        } for c in ADAPTERS.values()]
        return {"contract_version": CONTRACT_VERSION, "providers": providers, "slots": [
            {"slot": s, "providers": [c.provider for c in ADAPTERS.values() if s in c.slots and not c.synthetic],
             "works_without_a_provider": s in ("planning", "scripts", "video", "speech")} for s in SLOTS]}

    # -- connections ----------------------------------------------------------------
    def connect(self, tenant: str, provider: str, name: str, secret: str = "",
                config: dict[str, Any] | None = None) -> dict[str, Any]:
        cls = adapter_class(provider)
        clean = cls.check_config(config or {})
        secret = secret.strip()
        if cls.credential == "api_key":
            if not 8 <= len(secret) <= 512 or not secret.isascii() or not secret.isprintable() or " " in secret:
                raise Fault(FaultCode.MISSING_CREDENTIAL, f"Paste your whole {cls.label} key.")
        elif secret:
            raise Fault(FaultCode.INVALID_INPUT, f"{cls.label} does not take a key. Nothing was saved.")
        else:
            secret = f"no-key-{cls.credential}"
        row = self.vault.add_connection(tenant_id=tenant, name=name or cls.label, provider=provider, api_key=secret,
                                        config=clean, monthly_limit_usd=0.0)
        return self._show(row)

    def connections(self, tenant: str) -> list[dict[str, Any]]:
        return [self._show(r) for r in self.vault.list_connections(tenant)]

    def connection(self, tenant: str, conn_id: str) -> dict[str, Any]:
        with self._vault_errors():
            return self._show(self.vault._public_row(self.vault._get_owned(tenant, conn_id)))

    def _show(self, row: dict[str, Any]) -> dict[str, Any]:
        cls = ADAPTERS.get(row["provider"])
        if cls and cls.credential != "api_key":
            row["key_masked"] = "AWS role" if cls.credential == "aws_identity" else "No key"
        row["label"] = cls.label if cls else row["provider"]
        if row["provider"] == "mapped":  # described by the person, so the details belong to the connection
            mine = cls("", row["config"], None)
            row["label"], row["models"] = mine.label, [m.to_dict() for m in mine.models]
        row["synthetic"] = bool(cls and cls.synthetic)
        return row

    def rotate(self, tenant: str, conn_id: str, secret: str) -> dict[str, Any]:
        row = self.connection(tenant, conn_id)
        if adapter_class(row["provider"]).credential != "api_key":
            raise Fault(FaultCode.INVALID_INPUT, "This connection has no key to replace.")
        with self._vault_errors():
            return self._show(self.vault.rotate_key(tenant, conn_id, secret))

    def set_enabled(self, tenant: str, conn_id: str, enabled: bool) -> dict[str, Any]:
        with self._vault_errors():
            return self._show(self.vault.set_enabled(tenant, conn_id, enabled))

    def disconnect(self, tenant: str, conn_id: str, *, abandon_jobs: bool = False) -> None:
        row = self.connection(tenant, conn_id)
        if not abandon_jobs and not row["synthetic"]:
            marks = ",".join("?" * len(OPEN))
            if self.vault.rows(f"SELECT 1 FROM jobs WHERE connection_id=? AND state IN ({marks}) LIMIT 1", conn_id, *OPEN):
                raise Fault(FaultCode.CONFLICT, "A job is still open with this provider. Finish or cancel it first, "
                                                "or disconnect anyway and lose its result.")
        for job in self.vault.rows("SELECT * FROM jobs WHERE connection_id=?", conn_id):
            if job["state"] in OPEN:
                self._finish(job, Snapshot(JobState.EXPIRED, fault=Fault(
                    FaultCode.NOT_FOUND, "The provider was disconnected before this finished.")))
        with self._vault_errors():
            self.vault.revoke_and_delete(tenant, conn_id)
        with self.vault.lock:
            self.vault.conn.execute("DELETE FROM defaults WHERE connection_id=?", (conn_id,))

    def approve_budget(self, tenant: str, conn_id: str, monthly_usd: float, daily_usd: float) -> dict[str, Any]:
        with self._vault_errors():
            return self._show(self.vault.approve_budget(tenant, conn_id, monthly_usd, daily_usd))

    def stop_all(self, tenant: str, stopped: bool) -> dict[str, Any]:
        """Emergency stop: no new paid work. Jobs already with a provider are not canceled."""
        self.vault.set_setting(tenant, "paused", "1" if stopped else "0")
        if self.guard:
            self.guard.stop(stopped, tenant)
        return {"stopped": stopped}

    def limits(self) -> dict[str, Any]:
        """The app-wide spending limits, on top of each connection's own budget."""
        if not self.guard:
            raise Fault(FaultCode.BUDGET, "The studio's spending record is not connected, so paid work stays off.")
        return self.guard.status()

    def set_limits(self, tenant: str, limits: dict[str, float]) -> dict[str, Any]:
        self.limits()
        self.vault._audit(tenant, "limits.set", json.dumps(limits))
        return self.guard.set_limits(tenant, limits)

    def check(self, tenant: str, conn_id: str) -> dict[str, Any]:
        """Free test of the credential. Records two separate answers."""
        adapter = self._adapter(tenant, conn_id)
        simulated = adapter.synthetic or self.http.simulated
        note = "Practice only. " if simulated else ""
        try:
            result = adapter.check()
            auth, perms, detail, fault = result.authenticated, result.permissions, result.detail, result.fault
        except Fault as exc:
            fault, detail = exc, exc.message
            auth = {FaultCode.INVALID_CREDENTIAL: False, FaultCode.MISSING_CREDENTIAL: False,
                    FaultCode.PERMISSION_DENIED: True}.get(exc.code)
            perms = False if exc.code is FaultCode.PERMISSION_DENIED else None
        self.vault.set_check(conn_id, "authenticated", auth, note + detail)
        self.vault.set_check(conn_id, "permissions_verified", perms, note + detail)
        return {**self.connection(tenant, conn_id), "problem": fault.to_dict() if fault else None}

    def contract_test(self, tenant: str, conn_id: str) -> dict[str, Any]:
        row = self.connection(tenant, conn_id)
        adapter_class(row["provider"])
        ok, detail = run_contract_test(row["provider"], row["config"])
        self.vault.set_check(conn_id, "contract_tested", ok, detail)
        return self.connection(tenant, conn_id)

    # -- defaults -----------------------------------------------------------------------
    def set_default(self, tenant: str, workspace: str, slot: str, conn_id: str | None, model: str = "") -> list[dict[str, Any]]:
        self._workspace(workspace)
        if slot not in SLOTS:
            raise Fault(FaultCode.INVALID_INPUT, "That kind of work does not exist.")
        if conn_id:
            adapter = self._adapter(tenant, conn_id)
            if slot not in adapter.slots:
                raise Fault(FaultCode.INVALID_INPUT, f"{adapter.label} cannot be used for {slot}.")
            if adapter.models:
                adapter.model(model)
            elif not model.strip():
                raise Fault(FaultCode.INVALID_INPUT, "Name the model to use.")
        with self.vault.tx() as db:
            db.execute("DELETE FROM defaults WHERE tenant_id=? AND workspace=? AND slot=?", (tenant, workspace, slot))
            if conn_id:
                db.execute("INSERT INTO defaults VALUES (?, ?, ?, ?, ?)", (tenant, workspace, slot, conn_id, model))
        return self.defaults(tenant, workspace)

    def defaults(self, tenant: str, workspace: str) -> list[dict[str, Any]]:
        return self.vault.rows("SELECT slot, connection_id, model FROM defaults WHERE tenant_id=? AND workspace=? "
                               "ORDER BY slot", tenant, workspace)

    # -- trust boundary --------------------------------------------------------------------
    @staticmethod
    def _workspace(workspace: str) -> None:
        if workspace != "creative":
            raise Fault(FaultCode.PRIVATE_MATERIAL, "Only Creative Studio work may use outside services. "
                                                    "Private briefings stay on approved infrastructure.")

    def request(self, adapter: Adapter, workspace: str, spec: dict[str, Any]) -> VideoRequest:
        """Turn plain data into a checked request. Anything not clearly allowed is refused."""
        self._workspace(workspace)
        images = []
        for raw in spec.get("images") or []:
            if raw.get("workspace") != "creative" or raw.get("rights") not in RIGHTS or raw.get("approved") is not True:
                raise Fault(FaultCode.PRIVATE_MATERIAL, "This image is not cleared to leave the studio. It must be in "
                                                        "Creative Studio, with your rights stated and sharing approved.")
            try:
                data = base64.b64decode(raw["data_b64"], validate=True)
            except (KeyError, ValueError, TypeError):
                raise Fault(FaultCode.INVALID_INPUT, "The image could not be read.") from None
            kind = _image_type(data)
            if not kind or len(data) > MAX_IMAGE:
                raise Fault(FaultCode.INVALID_INPUT, "Use a JPEG, PNG or WebP image under 16 MB.")
            images.append(InputImage(data, kind, str(raw.get("name") or "image")[:120], str(raw.get("asset_id") or ""),
                                     raw["rights"], str(raw.get("role") or "first")))
        req = VideoRequest(str(spec.get("model") or ""), str(spec.get("prompt") or ""), int(spec.get("duration") or 0),
                           str(spec.get("ratio") or ""), str(spec.get("resolution") or ""), bool(spec.get("audio")),
                           spec.get("seed"), tuple(images))
        adapter.validate(req)
        return req

    @staticmethod
    def _fingerprint(conn_id: str, workspace: str, req: VideoRequest) -> str:
        parts = [conn_id, workspace, req.model, req.prompt, req.duration, req.ratio, req.resolution, req.audio,
                 req.seed, [[hashlib.sha256(i.data).hexdigest(), i.role, i.rights] for i in req.images]]
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()

    # -- price, then job -----------------------------------------------------------------------
    def estimate(self, tenant: str, conn_id: str, workspace: str, spec: dict[str, Any]) -> dict[str, Any]:
        """What it costs and exactly what would leave. Sends no creative material."""
        adapter = self._adapter(tenant, conn_id)
        req = self.request(adapter, workspace, spec)
        est = adapter.estimate(req)
        if est.usd is not None and not is_current(est):
            est = Estimate(None, "unknown", "Our copy of this price is over 90 days old. It has to be checked again.",
                           est.source)
        quote = None
        if self.guard and est.prices and est.usd is not None:
            quote = self.guard.quote(est, adapter.provider, req.model)
        eid, now = "est_" + uuid.uuid4().hex[:16], time.time()
        with self.vault.tx() as db:
            db.execute("DELETE FROM estimates WHERE created_at<?", (now - 86400,))
            db.execute("INSERT INTO estimates VALUES (?, ?, ?, ?, ?, ?, 0)",
                       (eid, tenant, self._fingerprint(conn_id, workspace, req), est.usd,
                        json.dumps(quote) if quote else None, now))
        return {
            "estimate_id": eid, "expires_at": now + ESTIMATE_LIFE, **est.to_dict(), "synthetic": adapter.synthetic,
            "settings": _settings(req), "can_be_approved": est.usd is not None,
            "leaves_the_studio": {
                "to": adapter.label, "data_handling": adapter.data_handling, "prompt": req.prompt,
                "files": [{"asset_id": i.asset_id, "name": i.name, "bytes": len(i.data), "rights": i.rights}
                          for i in req.images]},
        }

    def submit(self, tenant: str, conn_id: str, workspace: str, spec: dict[str, Any], *, estimate_id: str,
               approved_max_usd: float, idempotency_key: str, project: str = "", retry_of: str | None = None,
               ) -> dict[str, Any]:
        """Send one job, once. The same idempotency key always returns the same job."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", idempotency_key):
            raise Fault(FaultCode.INVALID_INPUT, "The request is missing its number.")
        adapter = self._adapter(tenant, conn_id)
        req = self.request(adapter, workspace, spec)
        print_ = self._fingerprint(conn_id, workspace, req)
        guarded = self._needs_guard(adapter)
        job_id, now = "job_" + uuid.uuid4().hex[:16], time.time()
        with self._vault_errors(), self.vault.tx() as db:
            old = self.vault.rows("SELECT * FROM jobs WHERE tenant_id=? AND idempotency_key=?", tenant, idempotency_key)
            if old:
                if old[0]["fingerprint"] != print_:
                    raise Fault(FaultCode.CONFLICT, "That request number was already used for a different shot.")
                return self._public(old[0])
            est = self.vault.rows("SELECT * FROM estimates WHERE estimate_id=? AND tenant_id=?", estimate_id, tenant)
            if not est or est[0]["used"] or est[0]["fingerprint"] != print_ or now - est[0]["created_at"] > ESTIMATE_LIFE:
                raise Fault(FaultCode.CONFLICT, "The shot changed or the price is out of date. Check the price again.")
            usd = est[0]["usd"]
            if usd is None or (guarded and not est[0]["quote_json"]):
                raise Fault(FaultCode.BUDGET, "The price is not known, so this cannot be approved yet.")
            if not usd <= approved_max_usd + 1e-9 < 10_000:
                raise Fault(FaultCode.BUDGET, "You approved less than the estimated price.")
            marks = ",".join("?" * len(OPEN))
            count = self.vault.rows(f"SELECT COUNT(*) AS n FROM jobs WHERE connection_id=? AND state IN ({marks})",
                                    conn_id, *OPEN)[0]["n"]
            if count >= MAX_OPEN_JOBS:
                raise Fault(FaultCode.RATE_LIMITED, f"{MAX_OPEN_JOBS} jobs are already open with this provider.",
                            retryable=True)
            if not adapter.synthetic:
                self.vault.reserve(db, tenant, conn_id, job_id, usd)
            db.execute("UPDATE estimates SET used=1 WHERE estimate_id=?", (estimate_id,))
            # Written as "unknown" first: if we crash while sending, that is the truth.
            db.execute("INSERT INTO jobs (job_id, tenant_id, workspace, idempotency_key, project, fingerprint, connection_id, "
                       "provider, adapter_version, model, settings_json, synthetic, state, estimate_usd, "
                       "approved_max_usd, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (job_id, tenant, workspace, idempotency_key, project or "unfiled", print_, conn_id, adapter.provider, adapter.version,
                        req.model, json.dumps(_settings(req)), int(adapter.synthetic or self.http.simulated),
                        JobState.UNKNOWN.value, usd, approved_max_usd, now, now))
        callback = ""
        if self.callback_base and "callback" in adapter.supports:
            callback = f"{self.callback_base}/v1/callbacks/{adapter.provider}"
        try:
            if guarded:
                self.guard.begin(job_id, project or "unfiled", json.loads(est[0]["quote_json"]), retry_of)
        except Fault as exc:
            self._refused(job_id, exc)
            return self._public(self._job(tenant, job_id))
        try:
            try:
                sub = adapter.submit(req, idempotency_key=job_id, callback_url=callback)
            except Fault:
                raise
            except Exception:  # noqa: BLE001 - a bug after sending must not look like "never sent"
                raise Fault(FaultCode.BAD_RESPONSE, "Something went wrong while sending.", ambiguous=True) from None
        except Fault as exc:
            if exc.ambiguous:
                self._set(job_id, fault=Fault(exc.code, "We got no clear answer, so this may have started and may be "
                                              "charged. It will not be sent again. Check your account there."))
                if guarded:
                    self.guard.finish(job_id, None)
            else:
                self._refused(job_id, exc)
                if guarded:
                    self.guard.nothing_charged(job_id)
            return self._public(self._job(tenant, job_id))
        self._adopt(job_id, sub, guarded)
        if sub.vendor_max_usd is not None and sub.vendor_max_usd > approved_max_usd + 1e-9:
            self.cancel(tenant, job_id)
            self._set(job_id, fault=Fault(FaultCode.BUDGET, "The provider's price was above what you approved, so we "
                                                            "asked it to stop."))
        elif sub.vendor_max_usd is not None and not adapter.synthetic and sub.vendor_max_usd > usd:
            with self.vault.lock:
                self.vault.conn.execute("UPDATE spend SET amount_usd=? WHERE spend_id=? AND state='reserved'",
                                        (sub.vendor_max_usd, job_id))
        return self._public(self._job(tenant, job_id))

    def _needs_guard(self, adapter: Adapter) -> bool:
        """Real paid work goes through the app's spending record or does not go at all."""
        if adapter.synthetic or (self.http.simulated and not self.guard):
            return False
        if not self.guard:
            raise Fault(FaultCode.BUDGET, "Paid work is off because the studio's spending record is not connected.")
        return True

    def _refused(self, job_id: str, exc: Fault) -> None:
        basis = "refused before it started"
        self.vault.settle(job_id, 0.0, basis)
        self._set(job_id, state=JobState.FAILED, fault=exc, cost_usd=0.0, cost_basis=basis)

    def _adopt(self, job_id: str, sub: Submission, guarded: bool) -> None:
        with self.vault.lock:
            self.vault.conn.execute("UPDATE jobs SET state=?, provider_job_id=?, handle_json=?, fault_json=NULL, "
                                    "updated_at=? WHERE job_id=? AND provider_job_id=''",
                                    (JobState.QUEUED.value, sub.provider_job_id, json.dumps(sub.handle), time.time(), job_id))
        if guarded:
            self.guard.sent(job_id, sub.provider_job_id)

    def jobs(self, tenant: str, limit: int = 50) -> list[dict[str, Any]]:
        return [self._public(j) for j in self.vault.rows(
            "SELECT * FROM jobs WHERE tenant_id=? ORDER BY created_at DESC LIMIT ?", tenant, max(1, min(limit, 200)))]

    def refresh(self, tenant: str, job_id: str, *, force: bool = False) -> dict[str, Any]:
        """Ask the provider, at most once every few seconds. Safe to call as often as a screen likes."""
        with self.vault.tx() as db:
            job, now = self._job(tenant, job_id), time.time()
            settled = job["state"] in {s.value for s in TERMINAL}
            wants_file = job["state"] == JobState.COMPLETED.value and not job["asset_path"] and _can_retry(job)
            if not job["provider_job_id"] or (settled and not wants_file) \
                    or (not force and now - job["polled_at"] < self.poll_every):
                return self._public(job)
            db.execute("UPDATE jobs SET polled_at=? WHERE job_id=?", (now, job_id))
        adapter, handle = self._adapter(tenant, job["connection_id"], any_state=True), json.loads(job["handle_json"])
        try:
            snap = adapter.status(job["provider_job_id"], handle)
        except Fault as exc:  # a failed question is not a failed job
            self._set(job_id, fault=exc)
            return self._public(self._job(tenant, job_id))
        self._apply(adapter, job, snap)
        return self._public(self._job(tenant, job_id))

    def _apply(self, adapter: Adapter, job: dict[str, Any], snap: Snapshot) -> None:
        if snap.state in TERMINAL:
            self._finish(job, snap)
            if snap.state is JobState.COMPLETED:
                self._collect(adapter, self._job(job["tenant_id"], job["job_id"]), snap)
        else:
            self._set(job["job_id"], state=snap.state, fault=snap.fault, progress=snap.progress)

    def _finish(self, job: dict[str, Any], snap: Snapshot) -> None:
        """Settle once. A later, conflicting answer never changes a finished job."""
        cost, basis, known = snap.cost_usd, snap.cost_basis, snap.cost_usd
        if _practice(job):
            cost, basis = 0.0, "simulated"
        elif cost is None:
            held = self.vault.rows("SELECT amount_usd FROM spend WHERE spend_id=?", job["job_id"])
            cost = held[0]["amount_usd"] if held else 0.0
            basis = "assumed: the full estimate, because the provider did not report a cost"
        with self.vault.tx() as db:
            marks = ",".join("?" * len(OPEN))
            won = db.execute(f"UPDATE jobs SET state=?, progress=?, fault_json=?, cost_usd=?, cost_basis=?, updated_at=? "
                             f"WHERE job_id=? AND state IN ({marks})",
                             (snap.state.value, 1.0 if snap.state is JobState.COMPLETED else job["progress"],
                              json.dumps(snap.fault.to_dict()) if snap.fault else None, cost, basis, time.time(),
                              job["job_id"], *OPEN)).rowcount
            if won:
                self.vault.settle(job["job_id"], cost, basis)
        if won:
            if self.guard and not _practice(job):
                self.guard.finish(job["job_id"], known)
            self.vault._audit(job["tenant_id"], f"job.{snap.state.value}", f"{job['provider']} {basis}",
                              job["connection_id"], cost)

    def _collect(self, adapter: Adapter, job: dict[str, Any], snap: Snapshot) -> None:
        if job["asset_path"]:
            return
        folder = self.out / hashlib.sha256(job["tenant_id"].encode()).hexdigest()[:16]
        folder.mkdir(parents=True, exist_ok=True)
        final = folder / f"{'SIMULATED_' if job['synthetic'] else ''}{job['job_id']}.mp4"
        temp = folder / f".{uuid.uuid4().hex}.part"
        try:
            try:
                data = adapter.download(snap, MAX_VIDEO)
            except Fault as exc:
                if exc.code is not FaultCode.ASSET_EXPIRED:
                    raise
                fresh = adapter.status(job["provider_job_id"], json.loads(job["handle_json"]))
                data = adapter.download(fresh, MAX_VIDEO)
            temp.write_bytes(data)
            info = {} if self.http.simulated else inspect_video(temp)
            os.replace(temp, final)
        except Fault as exc:
            self._set(job["job_id"], fault=exc)
            return
        finally:
            temp.unlink(missing_ok=True)
        info.update(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), simulated=bool(job["synthetic"]))
        with self.vault.lock:
            self.vault.conn.execute("UPDATE jobs SET asset_path=?, asset_json=?, fault_json=NULL, updated_at=? WHERE job_id=?",
                                    (str(final), json.dumps(info), time.time(), job["job_id"]))
        if not job["synthetic"]:
            self.vault.set_check(job["connection_id"], "live_generation_verified", True,
                                 f"{job['model']} made a real video that was downloaded and checked.")

    def cancel(self, tenant: str, job_id: str) -> dict[str, Any]:
        job = self._job(tenant, job_id)
        if job["state"] not in OPEN:
            return self._public(job)
        if not job["provider_job_id"]:
            raise Fault(FaultCode.CONFLICT, "We do not know whether this job started, so it cannot be canceled here. "
                                            "Look for it first.")
        adapter = self._adapter(tenant, job["connection_id"], any_state=True)
        try:
            snap = adapter.cancel(job["provider_job_id"], json.loads(job["handle_json"]))
        except Fault as exc:
            if exc.code is FaultCode.UNSUPPORTED_OPERATION:
                raise
            self._set(job_id, fault=exc)
            return self._public(self._job(tenant, job_id))
        with self.vault.lock:
            self.vault.conn.execute("UPDATE jobs SET cancel_requested=1 WHERE job_id=?", (job_id,))
        self._apply(adapter, job, snap)
        return self._public(self._job(tenant, job_id))

    def look_up(self, tenant: str, job_id: str) -> dict[str, Any]:
        """Find out what happened to a job that never got an answer. Never sends it again."""
        job = self._job(tenant, job_id)
        if job["provider_job_id"] or job["state"] not in OPEN:
            return self.refresh(tenant, job_id, force=True)
        if time.time() - job["created_at"] < 120 and not self.http.simulated:
            raise Fault(FaultCode.CONFLICT, "Wait two minutes after sending before looking for it.", retryable=True)
        adapter = self._adapter(tenant, job["connection_id"], any_state=True)
        sub = adapter.find(job_id)
        if sub:
            self._adopt(job_id, sub, self._needs_guard(adapter))
            return self.refresh(tenant, job_id, force=True)
        self._finish(job, Snapshot(JobState.FAILED, cost_usd=0.0, cost_basis="the provider has no such job",
                                   fault=Fault(FaultCode.TIMEOUT, "The provider never received this.", retryable=True)))
        return self._public(self._job(tenant, job_id))

    def correct_cost(self, tenant: str, job_id: str, usd: float) -> dict[str, Any]:
        """Record what the provider's own bill says. Also closes a job that never got an answer."""
        job = self._job(tenant, job_id)
        if _practice(job) or not 0 <= usd < 10_000:
            raise Fault(FaultCode.INVALID_INPUT, "That cost cannot be recorded.")
        basis = "entered by you from the provider's bill"
        if job["state"] in OPEN:
            if job["provider_job_id"]:
                raise Fault(FaultCode.CONFLICT, "Wait until the job has finished.")
            self._finish(job, Snapshot(JobState.EXPIRED, cost_usd=usd, cost_basis=basis, fault=Fault(
                FaultCode.TIMEOUT, "Closed by you. The provider never answered.")))
        else:
            self.vault.correct(job_id, usd, basis)
            if self.guard and job["cost_basis"].startswith("assumed"):
                self.guard.finish(job_id, usd)
            with self.vault.lock:
                self.vault.conn.execute("UPDATE jobs SET cost_usd=?, cost_basis=? WHERE job_id=?", (usd, basis, job_id))
        self.vault._audit(tenant, "cost.corrected", basis, job["connection_id"], usd)
        return self._public(self._job(tenant, job_id))

    def resume(self) -> int:
        """After a restart, ask about every job that was still open."""
        if self.guard:
            self.guard.sweep()
        marks = ",".join("?" * len(OPEN))
        found = self.vault.rows(f"SELECT tenant_id, job_id FROM jobs WHERE state IN ({marks}) AND provider_job_id!=''", *OPEN)
        for job in found:
            try:
                self.refresh(job["tenant_id"], job["job_id"], force=True)
            except Fault:
                continue  # for example, disabled; the next look at the job will say so
        return len(found)

    def callback(self, provider: str, headers: dict[str, str], body: bytes) -> None:
        """A callback only says "look now". The answer always comes from asking the provider."""
        adapter = adapter_class(provider)("", {}, self.http)
        pid = adapter.verify_callback(headers, body, time.time())
        for job in self.vault.rows("SELECT tenant_id, job_id FROM jobs WHERE provider=? AND provider_job_id=?", provider, pid):
            self.refresh(job["tenant_id"], job["job_id"])

    def delete_provider_copy(self, tenant: str, job_id: str) -> dict[str, Any]:
        job = self._job(tenant, job_id)
        if job["state"] in OPEN:
            raise Fault(FaultCode.CONFLICT, "Wait until the job has finished.")
        if job["state"] == JobState.COMPLETED.value and not job["asset_path"] and _can_retry(job):
            raise Fault(FaultCode.CONFLICT, "Your copy has not been downloaded yet.")
        if job["provider_job_id"]:
            self._adapter(tenant, job["connection_id"], any_state=True).delete_artifacts(
                job["provider_job_id"], json.loads(job["handle_json"]))
        return {"deleted_at_provider": True, "job_id": job_id}

    def asset(self, tenant: str, job_id: str) -> Path:
        path = self._job(tenant, job_id)["asset_path"]
        if not path or not Path(path).is_file():
            raise Fault(FaultCode.NOT_FOUND, "There is no video for this job yet.")
        return Path(path)

    # -- text --------------------------------------------------------------------------------------
    def write(self, tenant: str, conn_id: str, workspace: str, *, model: str, messages: list[dict[str, str]],
              max_tokens: int, approved_max_usd: float, nonconfidential: bool, project: str = "") -> dict[str, Any]:
        """One text answer. The caller must state that the words are not confidential."""
        self._workspace(workspace)
        if nonconfidential is not True:
            raise Fault(FaultCode.PRIVATE_MATERIAL, "Confirm that this text is not confidential before sending it out.")
        adapter = self._adapter(tenant, conn_id)
        if not hasattr(adapter, "complete"):
            raise Fault(FaultCode.INVALID_INPUT, f"{adapter.label} does not write text.")
        if not messages or any(m.get("role") not in ("system", "user", "assistant") or not isinstance(m.get("content"), str)
                               for m in messages) or not 1 <= max_tokens <= 16_000:
            raise Fault(FaultCode.INVALID_INPUT, "The text request is not complete.")
        est = adapter.estimate_text(model, messages, max_tokens)
        if est.usd is None or not is_current(est):
            raise Fault(FaultCode.BUDGET, est.detail if est.usd is None else "This price has to be checked again.")
        hold = est.usd
        if est.usd > approved_max_usd + 1e-9:
            raise Fault(FaultCode.BUDGET, f"This could cost up to ${est.usd:.4f}, more than you approved.")
        sid = "txt_" + uuid.uuid4().hex[:16]
        paid = not adapter.on_this_computer
        guarded = paid and self._needs_guard(adapter)
        if paid:
            with self._vault_errors(), self.vault.tx() as db:
                self.vault.reserve(db, tenant, conn_id, sid, hold)
        try:
            if guarded:
                self.guard.begin(sid, project or "unfiled", self.guard.quote(est, adapter.provider, model), None)
        except BaseException:
            self.vault.settle(sid, 0.0, "refused before it started")
            raise
        try:
            text, cost = adapter.complete(model, messages, max_tokens)
        except BaseException as exc:
            sure = isinstance(exc, Fault) and not exc.ambiguous
            self.vault.settle(sid, 0.0 if sure else hold, "refused" if sure else "assumed: no clear answer")
            if guarded:
                self.guard.nothing_charged(sid) if sure else self.guard.finish(sid, None)
            raise
        self.vault.settle(sid, hold if cost is None else cost, "assumed: no cost reported" if cost is None else "reported")
        if guarded:
            self.guard.finish(sid, cost)
        return {"text": text, "provider": adapter.provider, "model": model, "cost_usd": hold if cost is None else cost,
                "cost_known": cost is not None, "simulated": self.http.simulated}

    # -- plumbing -----------------------------------------------------------------------------------
    def _adapter(self, tenant: str, conn_id: str, *, any_state: bool = False) -> Adapter:
        """``any_state`` lets a disabled connection still finish work already paid for."""
        with self._vault_errors():
            row = self.vault._get_owned(tenant, conn_id)
            if not row["enabled"] and not any_state:
                raise Fault(FaultCode.PERMISSION_DENIED, "This provider is turned off.")
            secret = self.vault._decrypt(row["nonce_b64"], row["ciphertext_b64"], tenant, conn_id)
        return adapter_class(row["provider"])(secret, json.loads(row["config_json"]), self.http)

    @contextmanager
    def _vault_errors(self) -> Iterator[None]:
        try:
            yield
        except SpendLimitError as exc:
            raise Fault(FaultCode.BUDGET, str(exc)) from None
        except TenantAccessError:
            raise Fault(FaultCode.NOT_FOUND, "That connection does not exist.") from None
        except ByokError as exc:
            raise Fault(FaultCode.NOT_FOUND if "not found" in str(exc) else FaultCode.INVALID_INPUT, str(exc)) from None

    def _job(self, tenant: str, job_id: str) -> dict[str, Any]:
        found = self.vault.rows("SELECT * FROM jobs WHERE job_id=? AND tenant_id=?", job_id, tenant)
        if not found:
            raise Fault(FaultCode.NOT_FOUND, "That job does not exist.")
        return found[0]

    def _set(self, job_id: str, *, state: JobState | None = None, fault: Fault | None = None,
             progress: float | None = None, cost_usd: float | None = None, cost_basis: str | None = None) -> None:
        sets, args = ["fault_json=?", "updated_at=?"], [json.dumps(fault.to_dict()) if fault else None, time.time()]
        for name, value in (("state", state.value if state else None), ("progress", progress), ("cost_usd", cost_usd),
                            ("cost_basis", cost_basis)):
            if value is not None:
                sets.append(f"{name}=?")
                args.append(value)
        guard = ""
        if state is not None:  # never move a finished job
            guard = f" AND state IN ({','.join('?' * len(OPEN))})"
        with self.vault.lock:
            self.vault.conn.execute(f"UPDATE jobs SET {', '.join(sets)} WHERE job_id=?{guard}",
                                    (*args, job_id, *(OPEN if guard else ())))

    @staticmethod
    def _public(job: dict[str, Any]) -> dict[str, Any]:
        """For the screen and the project manifest. No key, no prompt, no download link, no local path."""
        return {
            "job_id": job["job_id"], "project": job["project"], "connection_id": job["connection_id"], "provider": job["provider"],
            "adapter_version": job["adapter_version"], "contract_version": CONTRACT_VERSION, "model": job["model"],
            "settings": json.loads(job["settings_json"]), "simulated": bool(job["synthetic"]), "state": job["state"],
            "progress": job["progress"], "estimate_usd": job["estimate_usd"], "approved_max_usd": job["approved_max_usd"],
            "cost_usd": job["cost_usd"], "cost_basis": job["cost_basis"],
            "problem": json.loads(job["fault_json"]) if job["fault_json"] else None,
            "cancel_requested": bool(job["cancel_requested"]),
            "needs_lookup": job["state"] == JobState.UNKNOWN.value and not job["provider_job_id"],
            "asset": json.loads(job["asset_json"]) if job["asset_json"] else None,
            "created_at": job["created_at"], "updated_at": job["updated_at"],
        }


def _settings(req: VideoRequest) -> dict[str, Any]:
    return {"model": req.model, "task": req.task, "duration": req.duration, "ratio": req.ratio,
            "resolution": req.resolution, "audio": req.audio, "seed": req.seed,
            "prompt_sha256": hashlib.sha256(req.prompt.encode()).hexdigest(),
            "images": [{"asset_id": i.asset_id, "role": i.role, "rights": i.rights,
                        "sha256": hashlib.sha256(i.data).hexdigest()} for i in req.images]}


def _practice(job: dict[str, Any]) -> bool:
    return adapter_class(job["provider"]).synthetic


def _can_retry(job: dict[str, Any]) -> bool:
    """A damaged file stays damaged; anything else about a download may pass."""
    return not job["fault_json"] or json.loads(job["fault_json"])["code"] != FaultCode.CORRUPT_MEDIA.value


def _image_type(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""
