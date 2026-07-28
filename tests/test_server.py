from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from lumina_runtime.bridges import BridgeRouter, OfflineBridge
from lumina_runtime.config import Settings
from lumina_runtime.runtime import LuminaRuntime
from lumina_runtime.server import LuminaHTTPServer, LuminaHandler


ROOT = Path(__file__).resolve().parents[1]


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        home = Path(self.temp.name)
        settings = Settings(
            home=home,
            database_path=home / "nexus.db",
            canon_path=ROOT / "config" / "lumina-canon.json",
            bridge="offline",
            host="127.0.0.1",
            port=0,
            workspace_roots=(ROOT,),
            ollama_base_url="http://127.0.0.1:11434",
            ollama_model="none",
            anthropic_model="none",
            generic_base_url=None,
            generic_model=None,
            generic_allow_remote=False,
        )
        self.runtime = LuminaRuntime(
            settings,
            router=BridgeRouter([OfflineBridge()]),
        )
        self.server = LuminaHTTPServer(
            ("127.0.0.1", 0),
            LuminaHandler,
            runtime=self.runtime,
            token=None,
        )
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            daemon=True,
        )
        self.thread.start()
        self.connection = http.client.HTTPConnection(
            "127.0.0.1",
            self.server.server_port,
            timeout=5,
        )

    def tearDown(self) -> None:
        self.connection.close()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.temp.cleanup()

    def request(self, method: str, path: str, body=None, headers=None):
        self.connection.request(method, path, body=body, headers=headers or {})
        response = self.connection.getresponse()
        data = response.read()
        return response, data

    def test_console_and_status_have_security_headers(self) -> None:
        response, body = self.request("GET", "/")
        self.assertEqual(response.status, 200)
        self.assertIn(b"Lumina Runtime", body)
        self.assertEqual(response.getheader("X-Frame-Options"), "DENY")

        response, body = self.request("GET", "/api/status")
        self.assertEqual(response.status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["persona"], "Lumina Aetheris Wicker")

    def test_chat_mutation_requires_console_marker(self) -> None:
        body = json.dumps({"message": "hello"})
        response, _ = self.request(
            "POST",
            "/api/chat",
            body=body,
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(response.status, 403)

        response, data = self.request(
            "POST",
            "/api/chat",
            body=body,
            headers={
                "Content-Type": "application/json",
                "X-Lumina-Request": "local-console",
            },
        )
        self.assertEqual(response.status, 200)
        payload = json.loads(data)
        self.assertEqual(payload["bridge"], "offline")

    def test_cross_origin_api_request_is_denied(self) -> None:
        response, _ = self.request(
            "GET",
            "/api/status",
            headers={"Origin": "https://attacker.invalid"},
        )
        self.assertEqual(response.status, 403)

    def test_dns_rebinding_style_host_header_is_denied(self) -> None:
        response, _ = self.request(
            "GET",
            "/api/status",
            headers={"Host": "attacker.invalid"},
        )
        self.assertEqual(response.status, 403)


if __name__ == "__main__":
    unittest.main()
