"""Security, encryption, tenant-isolation, spend-limit, and revocation tests for BYOK Gateway."""
import base64
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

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


class _MockMetaMuseHandler(BaseHTTPRequestHandler):
    expected_token = "meta-muse-test-key-4321"
    poll_count = 0
    fake_mp4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
    fake_png = b"\x89PNG\r\n\x1a\nFAKEPNG"

    def _auth_ok(self) -> bool:
        return self.headers.get("Authorization") == f"Bearer {self.expected_token}"

    def do_GET(self):  # noqa: N802
        if not self._auth_ok():
            self.send_response(401)
            self.end_headers()
            return
        if self.path == "/v1/videos?limit=1":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"data":[]}')
            return
        if self.path == "/v1/videos/vid_mock_01":
            type(self).poll_count += 1
            status = "processing" if type(self).poll_count == 1 else "completed"
            payload = {"id": "vid_mock_01", "status": status, "seconds": 6}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())
            return
        if self.path == "/v1/videos/vid_mock_01/content":
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.end_headers()
            self.wfile.write(self.fake_mp4)
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):  # noqa: N802
        if not self._auth_ok():
            self.send_response(401)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length))
        if self.path == "/v1/images/generations":
            assert body["model"] == "muse-image-2.0"
            out = {"data": [{"b64_json": base64.b64encode(self.fake_png).decode("ascii")}]}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(out).encode())
            return
        if self.path == "/v1/videos":
            assert body["model"] == "muse-video-2.0"
            assert body["duration"] == 6
            assert body["ratio"] == "16:9"
            out = {"id": "vid_mock_01", "status": "queued", "seconds": 6}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(out).encode())
            return
        self.send_response(404)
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

    def test_meta_muse_video_and_image_end_to_end_via_mock_server(self):
        _MockMetaMuseHandler.poll_count = 0
        server = HTTPServer(("127.0.0.1", 0), _MockMetaMuseHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                vault = ByokVault(":memory:")
                conn = vault.add_connection(
                    tenant_id="founder",
                    name="Meta Muse 2",
                    provider="meta-muse",
                    api_key=_MockMetaMuseHandler.expected_token,
                    models=["muse-video-2.0", "muse-image-2.0"],
                    monthly_limit_usd=0.60,
                )
                cid = conn["connection_id"]
                self.assertNotIn(_MockMetaMuseHandler.expected_token, json.dumps(conn))

                provider, secret = vault.get_secret_for_execution("founder", cid, 0.01)
                adapter = get_adapter(provider)
                base_url = f"http://127.0.0.1:{port}/v1"

                conn_check = adapter.test_connectivity(secret, base_url_override=base_url)
                self.assertTrue(conn_check["ok"])

                img_res = adapter.generate(
                    secret,
                    "original anime hero portrait",
                    task="text-to-image",
                    base_url_override=base_url,
                    output_dir=tmp,
                )
                self.assertEqual(img_res.cost_usd, 0.01)
                self.assertEqual(img_res.billing_attribution, "user_byok")
                self.assertEqual(Path(img_res.payload["output_path"]).read_bytes(), _MockMetaMuseHandler.fake_png)
                vault.record_usage("founder", cid, img_res.cost_usd)

                provider, secret = vault.get_secret_for_execution("founder", cid, 0.48)
                vid_res = adapter.generate(
                    secret,
                    "anime rooftop chase at dusk",
                    task="text-to-video",
                    duration_sec=6.0,
                    ratio="16:9",
                    base_url_override=base_url,
                    output_dir=tmp,
                    poll_interval_sec=0.01,
                )
                self.assertEqual(vid_res.cost_usd, 0.48)
                self.assertEqual(vid_res.payload["video_id"], "vid_mock_01")
                self.assertEqual(Path(vid_res.payload["output_path"]).read_bytes(), _MockMetaMuseHandler.fake_mp4)
                self.assertGreaterEqual(_MockMetaMuseHandler.poll_count, 2)
                updated = vault.record_usage("founder", cid, vid_res.cost_usd)
                self.assertAlmostEqual(updated["used_usd"], 0.49)

                # Spend limit ($0.60) blocks another $0.48 clip
                with self.assertRaises(SpendLimitError):
                    vault.get_secret_for_execution("founder", cid, 0.48)
        finally:
            server.shutdown()
            server.server_close()
