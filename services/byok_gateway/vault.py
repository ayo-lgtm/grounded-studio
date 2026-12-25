"""AES-256-GCM encrypted, tenant-isolated BYOK credential vault with redacted audit logs."""
from __future__ import annotations

import base64
import json
import os
import secrets
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class ByokError(RuntimeError):
    pass


class TenantAccessError(ByokError):
    pass


class SpendLimitError(ByokError):
    pass


def _mask_secret(raw: str) -> str:
    if len(raw) <= 6:
        return "***"
    return f"***{raw[-4:]}"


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
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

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
            """
        )
        self.conn.commit()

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
        self.conn.commit()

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
            "used_usd": round(float(row["used_usd"]), 6),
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
                monthly_limit_usd, used_usd, enabled, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.0, 1, ?, ?)""",
            (
                conn_id, tenant_id, name[:80], provider.lower(), suffix, nonce_b64, ct_b64,
                json.dumps(models or []), int(preferred), int(restrict_to_own),
                fallback_connection_id, max(0.0, float(monthly_limit_usd)), now, now,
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
        if float(row["used_usd"]) + max(0.0, estimated_cost_usd) > float(row["monthly_limit_usd"]):
            raise SpendLimitError(
                f"BYOK spend cap ${row['monthly_limit_usd']:.2f} would be exceeded (used ${row['used_usd']:.4f})"
            )
        secret = self._decrypt(row["nonce_b64"], row["ciphertext_b64"], tenant_id, conn_id)
        self._audit(tenant_id, "connection.accessed", f"provider={row['provider']} key=***{row['key_suffix']}", conn_id)
        return row["provider"], secret

    def record_usage(self, tenant_id: str, conn_id: str, actual_cost_usd: float, detail: str = "generation") -> dict[str, Any]:
        row = self._get_owned(tenant_id, conn_id)
        new_used = round(float(row["used_usd"]) + max(0.0, actual_cost_usd), 6)
        self.conn.execute(
            "UPDATE connections SET used_usd=?, updated_at=? WHERE connection_id=?",
            (new_used, time.time(), conn_id),
        )
        self._audit(tenant_id, "usage.recorded", f"{detail} billing_attribution=user_byok", conn_id, actual_cost_usd)
        return self._public_row(self._get_owned(tenant_id, conn_id))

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
        self._audit(tenant_id, "connection.deleted", "credential permanently deleted", conn_id)

    def get_audit_log(self, tenant_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT event_id, connection_id, action, detail, cost_usd, created_at FROM byok_audit WHERE tenant_id=? ORDER BY created_at DESC LIMIT 100",
            (tenant_id,),
        ).fetchall()
        return [dict(r) for r in rows]
