from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from lumina_runtime.bridges import BridgeRouter, OfflineBridge
from lumina_runtime.config import Settings
from lumina_runtime.models import MemoryKind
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

    def test_goal_and_memory_governance_routes(self) -> None:
        headers = {
            "Content-Type": "application/json",
            "X-Lumina-Request": "local-console",
        }
        response, data = self.request(
            "POST",
            "/api/goals",
            body=json.dumps(
                {
                    "title": "Verify continuity",
                    "tasks": [
                        {"title": "Inspect evidence"},
                        {
                            "title": "Record result",
                            "depends_on": [0],
                            "risk_class": "local_write",
                        },
                    ],
                }
            ),
            headers=headers,
        )
        self.assertEqual(response.status, 201)
        goal = json.loads(data)
        self.assertEqual(goal["status"], "proposed")
        self.assertEqual(len(goal["tasks"]), 2)

        response, data = self.request("GET", "/api/goals")
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(data)[0]["id"], goal["id"])

        candidate = self.runtime.memory.remember(
            workspace_id=self.runtime.workspace_id,
            kind=MemoryKind.SEMANTIC,
            title="Candidate",
            content="This needs operator review.",
            confidence=0.6,
            salience=0.4,
            requires_review=True,
        )
        response, data = self.request("GET", "/api/memory-review")
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(data)[0]["id"], candidate)
        response, data = self.request(
            "POST",
            "/api/memory/review",
            body=json.dumps(
                {
                    "memory_id": candidate,
                    "decision": "accepted",
                }
            ),
            headers=headers,
        )
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(data)["review_status"], "accepted")

    def test_continuity_consolidation_routes(self) -> None:
        headers = {
            "Content-Type": "application/json",
            "X-Lumina-Request": "local-console",
        }
        reply = self.runtime.respond(
            "I'm frustrated, and we should investigate why this remains open."
        )
        response, data = self.request(
            "POST",
            "/api/session/summary",
            body=json.dumps({"session_id": reply.session_id}),
            headers=headers,
        )
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(data)["source_turn_count"], 2)

        response, data = self.request(
            "POST",
            "/api/session/derive-memory",
            body=json.dumps({"session_id": reply.session_id}),
            headers=headers,
        )
        self.assertEqual(response.status, 201)
        self.assertTrue(json.loads(data)["requires_review"])

        response, data = self.request("GET", "/api/curiosity")
        self.assertEqual(response.status, 200)
        self.assertEqual(len(json.loads(data)), 1)
        response, data = self.request("GET", "/api/emotion-signals")
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(data)[0]["label"], "frustrated")

        response, data = self.request(
            "POST",
            "/api/care-records",
            body=json.dumps(
                {
                    "record_type": "care",
                    "title": "Operator-authored support",
                    "details": "Review this exact record.",
                }
            ),
            headers=headers,
        )
        self.assertEqual(response.status, 201)
        care = json.loads(data)
        self.assertEqual(care["review_status"], "candidate")
        response, data = self.request(
            "POST",
            "/api/care/review",
            body=json.dumps(
                {
                    "care_record_id": care["id"],
                    "decision": "accepted",
                }
            ),
            headers=headers,
        )
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(data)["review_status"], "accepted")

    def test_memory_source_import_list_and_verify_routes(self) -> None:
        headers = {
            "Content-Type": "application/json",
            "X-Lumina-Request": "local-console",
        }
        response, data = self.request(
            "POST",
            "/api/memory/import",
            body=json.dumps(
                {
                    "title": "Source-backed memory",
                    "content": (
                        "# Provenance\n\n"
                        "Imported text remains quarantined until review.\n"
                    ),
                    "origin": "server-test",
                    "tags": ["New Light Nexus"],
                }
            ),
            headers=headers,
        )
        self.assertEqual(response.status, 201)
        imported = json.loads(data)
        self.assertTrue(imported["all_fragments_review_gated"])
        source_id = imported["source"]["id"]

        response, data = self.request("GET", "/api/memory-sources")
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(data)[0]["id"], source_id)

        response, data = self.request(
            "POST",
            "/api/memory/verify",
            body=json.dumps({"source_id": source_id}),
            headers=headers,
        )
        self.assertEqual(response.status, 200)
        self.assertTrue(json.loads(data)["integrity"]["valid"])


if __name__ == "__main__":
    unittest.main()
