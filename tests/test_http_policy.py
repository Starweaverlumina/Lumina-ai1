from __future__ import annotations

import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from lumina_runtime.bridges.base import BridgeError
from lumina_runtime.bridges.http import EndpointPolicy, request_json


class RedirectHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/private")
            self.end_headers()
        else:
            data = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    def log_message(self, format, *args):
        return


class HTTPPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), RedirectHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def test_loopback_json_is_allowed(self) -> None:
        payload, _ = request_json(
            url=f"{self.base}/health",
            policy=EndpointPolicy(allow_remote=False),
        )
        self.assertEqual(payload["status"], "ok")

    def test_redirects_are_not_followed(self) -> None:
        with self.assertRaises(BridgeError):
            request_json(
                url=f"{self.base}/redirect",
                policy=EndpointPolicy(allow_remote=False),
            )

    def test_private_remote_target_is_denied(self) -> None:
        with self.assertRaises(BridgeError):
            EndpointPolicy(allow_remote=True).validate("https://192.168.1.20/chat")


if __name__ == "__main__":
    unittest.main()
