from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from lumina_runtime.approval import ApprovalError, ApprovalService
from lumina_runtime.audit import AuditChain
from lumina_runtime.db import Database


class AuditApprovalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name) / "nexus.db")
        self.db.initialize()
        self.workspace_id = self.db.ensure_default_workspace()
        self.audit = AuditChain(self.db)
        self.approvals = ApprovalService(self.db, self.audit)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def proposal(self):
        return self.approvals.propose(
            workspace_id=self.workspace_id,
            session_id=None,
            actor="lumina",
            tool_name="workspace_write_text",
            tool_version="1",
            arguments={
                "path": "notes.txt",
                "content": "safe",
                "expected_sha256": None,
            },
            target="notes.txt",
        )

    def test_audit_chain_detects_tampering(self) -> None:
        self.audit.append(
            event_type="test",
            actor="test",
            workspace_id=self.workspace_id,
            payload={"value": 1},
        )
        self.assertTrue(self.audit.verify().valid)
        with self.db.connect() as connection:
            connection.execute(
                "UPDATE audit_events SET payload_json = ? WHERE sequence_number = 1",
                (json.dumps({"value": 2}),),
            )
        verification = self.audit.verify()
        self.assertFalse(verification.valid)
        self.assertEqual(verification.first_invalid_sequence, 1)

    def test_approval_is_bound_to_exact_hash(self) -> None:
        proposal = self.proposal()
        with self.assertRaises(ApprovalError):
            self.approvals.approve(
                proposal.id,
                request_hash="0" * 64,
                decider="christopher-local",
            )
        approved = self.approvals.approve(
            proposal.id,
            request_hash=proposal.request_hash,
            decider="christopher-local",
        )
        self.assertEqual(approved.status, "approved")
        consent = self.db.list_consent_records(self.workspace_id)
        self.assertEqual(consent[0]["decision"], "allow")
        self.assertEqual(consent[0]["request_hash"], proposal.request_hash)
        self.assertEqual(consent[0]["scope"]["proposal_id"], proposal.id)

    def test_denial_and_revocation_persist_consent_history(self) -> None:
        denied = self.proposal()
        self.approvals.deny(
            denied.id,
            decider="christopher-local",
            reason="Not approved.",
        )
        approved = self.proposal()
        self.approvals.approve(
            approved.id,
            request_hash=approved.request_hash,
            decider="christopher-local",
        )
        self.approvals.deny(
            approved.id,
            decider="christopher-local",
            reason="Approval revoked before use.",
        )
        decisions = [
            item["decision"]
            for item in self.db.list_consent_records(self.workspace_id)
        ]
        self.assertCountEqual(decisions, ["revoke", "allow", "deny"])

    def test_approval_cannot_be_replayed(self) -> None:
        proposal = self.proposal()
        self.approvals.approve(
            proposal.id,
            request_hash=proposal.request_hash,
            decider="christopher-local",
        )
        self.approvals.claim(proposal.id, request_hash=proposal.request_hash)
        with self.assertRaises(ApprovalError):
            self.approvals.claim(proposal.id, request_hash=proposal.request_hash)
        self.approvals.complete(
            proposal.id,
            succeeded=True,
            result_summary="done",
        )
        self.assertEqual(self.approvals.get(proposal.id).status, "executed")

    def test_expired_approval_is_denied(self) -> None:
        proposal = self.proposal()
        with self.db.connect() as connection:
            connection.execute(
                "UPDATE approval_proposals SET expires_at = ? WHERE id = ?",
                ("2000-01-01T00:00:00+00:00", proposal.id),
            )
        with self.assertRaises(ApprovalError):
            self.approvals.approve(
                proposal.id,
                request_hash=proposal.request_hash,
                decider="test",
            )
        self.assertEqual(self.approvals.get(proposal.id).status, "expired")


if __name__ == "__main__":
    unittest.main()
