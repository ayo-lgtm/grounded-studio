"""AES-256-GCM encrypted, tenant-isolated BYOK credential vault with redacted audit logs."""
from __future__ import annotations

import base64
import calendar
import json
import os
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class ByokError(RuntimeError):
    pass


class TenantAccessError(ByokError):
    pass


class SpendLimitError(ByokError):
    pass


CHECKS = ("authenticated", "permissions_verified", "contract_tested", "live_generation_verified")


def period_start(now: float, kind: str) -> float:
    """Start of the current UTC day or month."""
    t = time.gmtime(now)
    return float(calendar.timegm((t.tm_year, t.tm_mon, t.tm_mday if kind == "day" else 1, 0, 0, 0)))


def load_master_key(folder: Path) -> bytes:
    """Use BYOK_MASTER_KEY_B64, or a key file readable only by this user, made on first start.

    The file protects a copied or backed-up database. It does not protect against someone
    already signed in as this user. Production should supply the key from a secrets service.
    """
    env_key = os.environ.get("BYOK_MASTER_KEY_B64", "").strip()
    if env_key:
        return base64.b64decode(env_key)
    path = folder / "master.key"
    if not path.exists():
        if (folder / "vault.db").exists():
            raise ByokError("The key file for saved connections is missing. Restore master.key, or remove vault.db "
                            "and connect your providers again.")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as out:
            out.write(base64.b64encode(secrets.token_bytes(32)))
    return base64.b64decode(path.read_bytes())


def open_vault(folder: Path | str) -> "ByokVault":
    """A vault that survives a restart."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = load_master_key(folder)
    vault = ByokVault(folder / "vault.db", master_key=key)
    os.chmod(folder / "vault.db", 0o600)
    return vault


def _mask_secret(raw: str) -> str:
    if len(raw) <= 6:
        return "***"
    return f"***{raw[-4:]}"


class _Result:
    def __init__(self, cursor: sqlite3.Cursor):
        self._rows, self.rowcount = cursor.fetchall(), cursor.rowcount

    def fetchall(self) -> list[sqlite3.Row]:
        return self._rows

    def fetchone(self) -> sqlite3.Row | None:
        return self._rows[0] if self._rows else None


class _Shared:
    """One SQLite connection used by many web threads: every statement runs and is read under the lock."""

    def __init__(self, raw: sqlite3.Connection, lock: threading.RLock):
        self._raw, self._lock = raw, lock

    def execute(self, sql: str, args: Any = ()) -> _Result:
        with self._lock:
            return _Result(self._raw.execute(sql, args))

    def executescript(self, sql: str) -> None:
        with self._lock:
            self._raw.executescript(sql)

    def close(self) -> None:
        with self._lock:
            self._raw.close()


class ByokVault:
    """Envelope-encrypted multi-tenant credential store.

    - Encrypts secrets with AES-256-GCM (random 96-bit nonce + tenant/conn AAD).
    - Never logs, returns, or serializes plaintext API keys.
    - Enforces per-connection spending caps, fallback policies, disable, rotation, and revocation.
    """

    def __init__(self, db_path: Path | str = ":memory:", *, master_key: bytes | None = None):
        env_key = os.environ.get("BYOK_MASTER_KEY_B64", "").strip()
        if master_key is not None:
            key = master_key
        elif env_key:
            key = base64.b64decode(env_key)
        else:
            # Ephemeral key for local dev/testing; production MUST supply KMS-unwrapped 32-byte key.
            key = secrets.token_bytes(32)
        if len(key) != 32:
            raise ValueError("BYOK master key must be exactly 32 bytes (AES-256)")
        self._aead = AESGCM(key)
        self.lock = threading.RLock()
        raw = sqlite3.connect(str(db_path), check_same_thread=False, isolation_level=None, timeout=30)
        raw.row_factory = sqlite3.Row
        self.conn = _Shared(raw, self.lock)
        self.conn.execute("PRAGMA secure_delete=ON")
        self._init_schema()
        self._check_master_key()

    @contextmanager
    def tx(self) -> Iterator[_Shared]:
        """One writer at a time, across threads and processes."""
        with self.lock:
            self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise
            self.conn.execute("COMMIT")

    def rows(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def _check_master_key(self) -> None:
        """Say so at once if the key does not match the saved connections."""
        found = self.rows("SELECT value FROM meta WHERE name='canary'")
        if not found:
            nonce, ct = self._encrypt("canary", "meta", "canary")
            with self.lock:
                self.conn.execute("INSERT OR IGNORE INTO meta VALUES ('canary', ?)", (f"{nonce}:{ct}",))
            return
        try:
            self._decrypt(*found[0]["value"].split(":"), "meta", "canary")
        except InvalidTag:
            raise ByokError("The key does not match the saved connections. Nothing was changed.") from None

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS connections (
              connection_id TEXT PRIMARY KEY,
              tenant_id TEXT NOT NULL,
              name TEXT NOT NULL,
              provider TEXT NOT NULL,
              key_suffix TEXT NOT NULL,
              nonce_b64 TEXT NOT NULL,
              ciphertext_b64 TEXT NOT NULL,
              models_json TEXT NOT NULL,
              preferred INT NOT NULL DEFAULT 0,
              restrict_to_own INT NOT NULL DEFAULT 0,
              fallback_connection_id TEXT,
              monthly_limit_usd REAL NOT NULL DEFAULT 25.0,
              used_usd REAL NOT NULL DEFAULT 0.0,
              enabled INT NOT NULL DEFAULT 1,
              created_at REAL NOT NULL,
              updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS byok_audit (
              event_id TEXT PRIMARY KEY,
              tenant_id TEXT NOT NULL,
              connection_id TEXT,
              action TEXT NOT NULL,
              detail TEXT NOT NULL,
              cost_usd REAL NOT NULL DEFAULT 0.0,
              created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS checks (
              connection_id TEXT NOT NULL, name TEXT NOT NULL, state TEXT NOT NULL,
              detail TEXT NOT NULL, checked_at REAL NOT NULL, PRIMARY KEY (connection_id, name)
            );
            CREATE TABLE IF NOT EXISTS spend (
              spend_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, connection_id TEXT NOT NULL,
              state TEXT NOT NULL, amount_usd REAL NOT NULL, basis TEXT NOT NULL, created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (
              tenant_id TEXT NOT NULL, name TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (tenant_id, name)
            );
            """
        )
        have = {r["name"] for r in self.rows("PRAGMA table_info(connections)")}
        for name, kind in (("config_json", "TEXT NOT NULL DEFAULT '{}'"), ("daily_limit_usd", "REAL"),
                           ("paid_enabled", "INT NOT NULL DEFAULT 0")):
            if name not in have:
                self.conn.execute(f"ALTER TABLE connections ADD COLUMN {name} {kind}")

    def _encrypt(self, secret: str, tenant_id: str, conn_id: str) -> tuple[str, str]:
        nonce = secrets.token_bytes(12)
        aad = f"{tenant_id}:{conn_id}".encode("utf-8")
        ct = self._aead.encrypt(nonce, secret.encode("utf-8"), aad)
        return base64.b64encode(nonce).decode("ascii"), base64.b64encode(ct).decode("ascii")

    def _decrypt(self, nonce_b64: str, ct_b64: str, tenant_id: str, conn_id: str) -> str:
        nonce = base64.b64decode(nonce_b64)
        ct = base64.b64decode(ct_b64)
        aad = f"{tenant_id}:{conn_id}".encode("utf-8")
        return self._aead.decrypt(nonce, ct, aad).decode("utf-8")

    def _audit(self, tenant_id: str, action: str, detail: str, conn_id: str | None = None, cost_usd: float = 0.0) -> None:
        self.conn.execute(
            "INSERT INTO byok_audit (event_id, tenant_id, connection_id, action, detail, cost_usd, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (uuid.uuid4().hex, tenant_id, conn_id, action, detail[:240], round(cost_usd, 6), time.time()),
        )

    def _public_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "connection_id": row["connection_id"],
            "tenant_id": row["tenant_id"],
            "name": row["name"],
            "provider": row["provider"],
            "key_masked": f"***{row['key_suffix']}",
            "models": json.loads(row["models_json"]),
            "preferred": bool(row["preferred"]),
            "restrict_to_own": bool(row["restrict_to_own"]),
            "fallback_connection_id": row["fallback_connection_id"],
            "monthly_limit_usd": row["monthly_limit_usd"],
            "daily_limit_usd": row["daily_limit_usd"],
            "paid_enabled": bool(row["paid_enabled"]),
            "config": json.loads(row["config_json"]),
            "used_usd": self.spent(row["connection_id"], "month"),
            "used_today_usd": self.spent(row["connection_id"], "day"),
            "reserved_usd": self.reserved(row["connection_id"]),
            "status": self.checks(row["connection_id"]),
            "enabled": bool(row["enabled"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def add_connection(
        self,
        *,
        tenant_id: str,
        name: str,
        provider: str,
        api_key: str,
        models: list[str] | None = None,
        monthly_limit_usd: float = 25.0,
        preferred: bool = False,
        restrict_to_own: bool = False,
        fallback_connection_id: str | None = None,
        config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not tenant_id or not api_key or len(api_key.strip()) < 8:
            raise ByokError("tenant_id and valid api_key (>=8 chars) required")
        conn_id = f"byok_{uuid.uuid4().hex[:12]}"
        clean_key = api_key.strip()
        nonce_b64, ct_b64 = self._encrypt(clean_key, tenant_id, conn_id)
        now = time.time()
        suffix = clean_key[-4:]
        self.conn.execute(
            """INSERT INTO connections (
                connection_id, tenant_id, name, provider, key_suffix, nonce_b64, ciphertext_b64,
                models_json, preferred, restrict_to_own, fallback_connection_id,
                monthly_limit_usd, used_usd, enabled, created_at, updated_at, config_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, 1, ?, ?, ?)""",
            (
                conn_id, tenant_id, name[:80], provider.lower(), suffix, nonce_b64, ct_b64,
                json.dumps(models or []), int(preferred), int(restrict_to_own),
                fallback_connection_id, max(0.0, float(monthly_limit_usd)), now, now, json.dumps(config or {}),
            ),
        )
        self._audit(tenant_id, "connection.added", f"provider={provider.lower()} key={_mask_secret(clean_key)}", conn_id)
        row = self.conn.execute("SELECT * FROM connections WHERE connection_id=?", (conn_id,)).fetchone()
        return self._public_row(row)

    def list_connections(self, tenant_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM connections WHERE tenant_id=? ORDER BY created_at DESC", (tenant_id,)
        ).fetchall()
        return [self._public_row(r) for r in rows]

    def _get_owned(self, tenant_id: str, conn_id: str) -> sqlite3.Row:
        row = self.conn.execute("SELECT * FROM connections WHERE connection_id=?", (conn_id,)).fetchone()
        if not row:
            raise ByokError("connection not found")
        if row["tenant_id"] != tenant_id:
            self._audit(tenant_id, "connection.denied", "cross-tenant access blocked", conn_id)
            raise TenantAccessError("cross-tenant credential access denied")
        return row

    def get_secret_for_execution(self, tenant_id: str, conn_id: str, estimated_cost_usd: float) -> tuple[str, str]:
        row = self._get_owned(tenant_id, conn_id)
        if not row["enabled"]:
            raise ByokError("connection disabled or revoked")
        used = self.spent(conn_id, "month") + self.reserved(conn_id)
        if used + max(0.0, estimated_cost_usd) > float(row["monthly_limit_usd"]):
            raise SpendLimitError(
                f"BYOK spend cap ${row['monthly_limit_usd']:.2f} would be exceeded (used ${used:.4f})"
            )
        secret = self._decrypt(row["nonce_b64"], row["ciphertext_b64"], tenant_id, conn_id)
        self._audit(tenant_id, "connection.accessed", f"provider={row['provider']} key=***{row['key_suffix']}", conn_id)
        return row["provider"], secret

    def record_usage(self, tenant_id: str, conn_id: str, actual_cost_usd: float, detail: str = "generation") -> dict[str, Any]:
        self._get_owned(tenant_id, conn_id)
        with self.tx() as db:
            db.execute("INSERT INTO spend VALUES (?, ?, ?, 'settled', ?, ?, ?)",
                       (uuid.uuid4().hex, tenant_id, conn_id, max(0.0, actual_cost_usd), detail[:80], time.time()))
        self._audit(tenant_id, "usage.recorded", f"{detail} billing_attribution=user_byok", conn_id, actual_cost_usd)
        return self._public_row(self._get_owned(tenant_id, conn_id))

    # -- money ---------------------------------------------------------------
    def spent(self, conn_id: str, period: str) -> float:
        since = period_start(time.time(), period)
        return round(self.rows("SELECT COALESCE(SUM(amount_usd), 0) AS n FROM spend WHERE connection_id=? "
                               "AND state='settled' AND created_at>=?", conn_id, since)[0]["n"], 6)

    def reserved(self, conn_id: str) -> float:
        return round(self.rows("SELECT COALESCE(SUM(amount_usd), 0) AS n FROM spend WHERE connection_id=? "
                               "AND state='reserved'", conn_id)[0]["n"], 6)

    def approve_budget(self, tenant_id: str, conn_id: str, monthly_usd: float, daily_usd: float) -> dict[str, Any]:
        """Turn paid work on for one connection, up to these limits. Zero turns it off."""
        self._get_owned(tenant_id, conn_id)
        if not (0 <= daily_usd <= monthly_usd <= 10_000):
            raise ByokError("The daily limit must not be above the monthly limit.")
        with self.lock:
            self.conn.execute("UPDATE connections SET monthly_limit_usd=?, daily_limit_usd=?, paid_enabled=?, "
                              "updated_at=? WHERE connection_id=?",
                              (monthly_usd, daily_usd, int(daily_usd > 0), time.time(), conn_id))
        self._audit(tenant_id, "budget.approved", f"monthly={monthly_usd:.2f} daily={daily_usd:.2f}", conn_id)
        return self._public_row(self._get_owned(tenant_id, conn_id))

    def reserve(self, db: _Shared, tenant_id: str, conn_id: str, spend_id: str, usd: float) -> None:
        """Hold money before anything is sent. Call inside ``tx`` so two requests cannot both fit."""
        row = self._get_owned(tenant_id, conn_id)
        if self.setting(tenant_id, "paused") == "1":
            raise SpendLimitError("Paid work is stopped. Turn it back on in Settings, Providers.")
        if not row["paid_enabled"]:
            raise SpendLimitError("Paid work is off for this provider. Approve a budget first.")
        held = self.reserved(conn_id)
        for period, limit in (("month", row["monthly_limit_usd"]), ("day", row["daily_limit_usd"])):
            if limit is not None and self.spent(conn_id, period) + held + usd > limit + 1e-9:
                raise SpendLimitError(f"This would pass your limit of ${limit:.2f} a {period}.")
        db.execute("INSERT INTO spend VALUES (?, ?, ?, 'reserved', ?, 'estimate', ?)",
                   (spend_id, tenant_id, conn_id, usd, time.time()))

    def settle(self, spend_id: str, usd: float, basis: str) -> None:
        with self.lock:
            self.conn.execute("UPDATE spend SET state='settled', amount_usd=?, basis=?, created_at=? "
                              "WHERE spend_id=? AND state='reserved'", (max(0.0, usd), basis[:80], time.time(), spend_id))

    def correct(self, spend_id: str, usd: float, basis: str) -> None:
        with self.lock:
            self.conn.execute("UPDATE spend SET state='settled', amount_usd=?, basis=? WHERE spend_id=?",
                              (max(0.0, usd), basis[:80], spend_id))

    # -- settings and checks ---------------------------------------------------
    def setting(self, tenant_id: str, name: str, default: str = "") -> str:
        found = self.rows("SELECT value FROM settings WHERE tenant_id=? AND name=?", tenant_id, name)
        return found[0]["value"] if found else default

    def set_setting(self, tenant_id: str, name: str, value: str) -> None:
        with self.lock:
            self.conn.execute("INSERT OR REPLACE INTO settings VALUES (?, ?, ?)", (tenant_id, name, value))

    def checks(self, conn_id: str) -> dict[str, dict[str, Any]]:
        """Separate answers. One being yes never implies another."""
        found = {r["name"]: {"state": r["state"], "detail": r["detail"], "checked_at": r["checked_at"]}
                 for r in self.rows("SELECT * FROM checks WHERE connection_id=?", conn_id)}
        blank = {"state": "not_checked", "detail": "", "checked_at": None}
        return {"configured": {"state": "yes", "detail": "Saved", "checked_at": None},
                **{name: found.get(name, blank) for name in CHECKS}}

    def set_check(self, conn_id: str, name: str, state: bool | None, detail: str) -> None:
        if name not in CHECKS:
            raise ValueError(name)
        word = {True: "yes", False: "no", None: "unknown"}[state]
        with self.lock:
            self.conn.execute("INSERT OR REPLACE INTO checks VALUES (?, ?, ?, ?, ?)",
                              (conn_id, name, word, detail[:240], time.time()))

    def rotate_key(self, tenant_id: str, conn_id: str, new_api_key: str) -> dict[str, Any]:
        self._get_owned(tenant_id, conn_id)
        clean = new_api_key.strip()
        if len(clean) < 8:
            raise ByokError("invalid replacement api_key")
        nonce_b64, ct_b64 = self._encrypt(clean, tenant_id, conn_id)
        self.conn.execute(
            "UPDATE connections SET key_suffix=?, nonce_b64=?, ciphertext_b64=?, updated_at=? WHERE connection_id=?",
            (clean[-4:], nonce_b64, ct_b64, time.time(), conn_id),
        )
        with self.lock:  # a new key has to prove itself again
            self.conn.execute("DELETE FROM checks WHERE connection_id=? AND name!='contract_tested'", (conn_id,))
        self._audit(tenant_id, "connection.rotated", f"key={_mask_secret(clean)}", conn_id)
        return self._public_row(self._get_owned(tenant_id, conn_id))

    def set_enabled(self, tenant_id: str, conn_id: str, enabled: bool) -> dict[str, Any]:
        self._get_owned(tenant_id, conn_id)
        self.conn.execute("UPDATE connections SET enabled=?, updated_at=? WHERE connection_id=?", (int(enabled), time.time(), conn_id))
        self._audit(tenant_id, "connection.enabled" if enabled else "connection.disabled", "state updated", conn_id)
        return self._public_row(self._get_owned(tenant_id, conn_id))

    def revoke_and_delete(self, tenant_id: str, conn_id: str) -> None:
        self._get_owned(tenant_id, conn_id)
        self.conn.execute("DELETE FROM connections WHERE connection_id=? AND tenant_id=?", (conn_id, tenant_id))
        with self.lock:
            self.conn.execute("DELETE FROM checks WHERE connection_id=?", (conn_id,))
        self._audit(tenant_id, "connection.deleted", "credential permanently deleted", conn_id)

    def get_audit_log(self, tenant_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT event_id, connection_id, action, detail, cost_usd, created_at FROM byok_audit WHERE tenant_id=? ORDER BY created_at DESC LIMIT 100",
            (tenant_id,),
        ).fetchall()
        return [dict(r) for r in rows]
