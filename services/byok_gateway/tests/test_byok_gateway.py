"""Security, encryption, tenant-isolation, spend-limit, and revocation tests for BYOK Gateway."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from byok_gateway.providers import get_adapter
from byok_gateway.vault import ByokError, ByokVault, SpendLimitError, TenantAccessError


class _LoopbackHandler(BaseHTTPRequestHandler):
    expected_token = "sk-test-loopback-9876"

    def _auth_ok(self) -> bool:
        return self.headers.get("Authorization") == f"Bearer {self.expected_token}"

    def do_GET(self):  # noqa: N802
        if self.path == "/health" and self._auth_ok():
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok":true}')
            return
        self.send_response(401)
        self.end_headers()

    def do_POST(self):  # noqa: N802
        if self.path == "/generate" and self._auth_ok():
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length))
            out = json.dumps({"asset_id": "asset_loop_01", "cost_usd": 0.04, "echo_task": body["task"]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(out)
            return
        self.send_response(401)
        self.end_headers()

    def log_message(self, format, *args):  # noqa: A002
        pass


class ByokGatewayTests(unittest.TestCase):
    def test_encrypt_tenant_isolation_spend_limit_and_audit_redaction(self):
        vault = ByokVault(":memory:")
        raw_secret = "sk-super-secret-value-54321"
        conn = vault.add_connection(
            tenant_id="tenant-a",
            name="Test Provider",
            provider="openai",
            api_key=raw_secret,
            monthly_limit_usd=1.0,
        )
        cid = conn["connection_id"]
        # Raw secret never leaked in public record or audit log
        self.assertNotIn(raw_secret, json.dumps(conn))
        self.assertNotIn(raw_secret, json.dumps(vault.get_audit_log("tenant-a")))
        # Cross-tenant access blocked
        with self.assertRaises(TenantAccessError):
            vault.get_secret_for_execution("tenant-b", cid, 0.1)
        # Spend limit enforced
        vault.record_usage("tenant-a", cid, 0.9)
        with self.assertRaises(SpendLimitError):
            vault.get_secret_for_execution("tenant-a", cid, 0.2)
        # Rotation works
        rot = vault.rotate_key("tenant-a", cid, "sk-rotated-new-99999")
        self.assertEqual(rot["key_masked"], "***9999")
        # Disable blocks access
        vault.set_enabled("tenant-a", cid, False)
        with self.assertRaises(ByokError):
            vault.get_secret_for_execution("tenant-a", cid, 0.05)

    def test_loopback_end_to_end_and_revocation(self):
        server = HTTPServer(("127.0.0.1", 0), _LoopbackHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            vault = ByokVault(":memory:")
            conn = vault.add_connection(
                tenant_id="founder",
                name="Loopback Test",
                provider="loopback-test",
                api_key=_LoopbackHandler.expected_token,
                monthly_limit_usd=5.0,
            )
            cid = conn["connection_id"]
            provider, secret = vault.get_secret_for_execution("founder", cid, 0.05)
            adapter = get_adapter(provider)
            url = f"http://127.0.0.1:{port}"
            self.assertTrue(adapter.test_connectivity(secret, base_url_override=url)["ok"])
            res = adapter.generate(secret, "synthetic test", base_url_override=url)
            self.assertEqual(res.billing_attribution, "user_byok")
            updated = vault.record_usage("founder", cid, res.cost_usd)
            self.assertAlmostEqual(updated["used_usd"], 0.04)
            vault.revoke_and_delete("founder", cid)
            with self.assertRaises(ByokError):
                vault.get_secret_for_execution("founder", cid, 0.01)
        finally:
            server.shutdown()
            server.server_close()
