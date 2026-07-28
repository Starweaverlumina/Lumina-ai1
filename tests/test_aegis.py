from __future__ import annotations

import hashlib
import hmac
import json
import tempfile
import unittest
from pathlib import Path

from lumina_runtime.aegis import AegisAdapter, AegisError
from lumina_runtime.approval import ApprovalError, ApprovalService
from lumina_runtime.audit import AuditChain
from lumina_runtime.db import Database
from lumina_runtime.utils import canonical_json


class AegisTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.target = self.workspace / "important.txt"
        self.target.write_text("trusted", encoding="utf-8")
        self.db = Database(self.root / "nexus.db")
        self.db.initialize()
        self.workspace_id = self.db.ensure_default_workspace()
        self.audit = AuditChain(self.db)
        self.approvals = ApprovalService(self.db, self.audit)
        self.key = "a" * 48
        self.adapter = AegisAdapter(
            home=self.root / "home",
            workspace_roots=(self.workspace,),
            approvals=self.approvals,
            audit=self.audit,
            broker_id="aegis-test-broker",
            verification_key=self.key,
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_exact_approval_only_queues_external_request(self) -> None:
        proposal = self.adapter.propose(
            workspace_id=self.workspace_id,
            session_id=None,
            action="scan_workspace_integrity",
            target=str(self.target),
            parameters={"max_files": 20},
        )
        self.approvals.approve(
            proposal.id,
            request_hash=proposal.request_hash,
            decider="christopher-test",
        )
        queued = self.adapter.queue_approved(
            proposal.id,
            request_hash=proposal.request_hash,
        )
        envelope = json.loads(Path(queued.path).read_text("utf-8"))
        self.assertEqual(envelope["execution_authority"], "external-broker-only")
        self.assertEqual(queued.status, "queued_for_external_broker")
        with self.assertRaises(ApprovalError):
            self.adapter.queue_approved(
                proposal.id,
                request_hash=proposal.request_hash,
            )
        self.assertTrue(self.audit.verify().valid)

    def test_path_target_cannot_escape_workspace(self) -> None:
        outside = self.root / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        with self.assertRaises(AegisError):
            self.adapter.propose(
                workspace_id=self.workspace_id,
                session_id=None,
                action="quarantine_workspace_file",
                target=str(outside),
                parameters={"reason": "test"},
            )

    def test_pinned_broker_receipt_is_verified(self) -> None:
        proposal = self.adapter.propose(
            workspace_id=self.workspace_id,
            session_id=None,
            action="inspect_firewall",
            target="local-host",
        )
        self.approvals.approve(
            proposal.id,
            request_hash=proposal.request_hash,
            decider="christopher-test",
        )
        queued = self.adapter.queue_approved(
            proposal.id,
            request_hash=proposal.request_hash,
        )
        payload = {
            "broker_id": "aegis-test-broker",
            "envelope_id": queued.envelope_id,
            "status": "completed",
            "result_hash": "f" * 64,
        }
        signature = hmac.new(
            self.key.encode(),
            canonical_json(payload).encode(),
            hashlib.sha256,
        ).hexdigest()
        receipt = {**payload, "signature": signature}
        self.assertTrue(self.adapter.verify_receipt(receipt))
        recorded = self.adapter.record_receipt(
            receipt,
            workspace_id=self.workspace_id,
        )
        self.assertEqual(recorded["status"], "verified")
        self.assertFalse(
            self.adapter.verify_receipt({**receipt, "status": "failed"})
        )


if __name__ == "__main__":
    unittest.main()
