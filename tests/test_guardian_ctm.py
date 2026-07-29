from __future__ import annotations

import tempfile
import json
import unittest
from pathlib import Path

from lumina_runtime.approval import ApprovalError, ApprovalService
from lumina_runtime.audit import AuditChain
from lumina_runtime.ctm import CTMConfig, CTMDeliberator
from lumina_runtime.db import Database
from lumina_runtime.guardian import GuardianService
from lumina_runtime.utils import sha256_text


class GuardianCTMTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name) / "nexus.db")
        self.db.initialize()
        self.workspace_id = self.db.ensure_default_workspace()
        self.audit = AuditChain(self.db)
        self.approvals = ApprovalService(self.db, self.audit)
        self.guardian = GuardianService(
            self.db,
            self.audit,
            dimensions=64,
            approvals=self.approvals,
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_guardian_learn_recall_and_checkpoint(self) -> None:
        result = self.guardian.learn_interaction(
            workspace_id=self.workspace_id,
            namespace="project-lumina",
            user_input="What is the New Light Nexus?",
            assistant_response="It is Lumina's persistent continuity store.",
            quality=0.9,
        )
        self.assertEqual(result.example_count, 1)
        self.assertLess(result.neural_loss_after, result.neural_loss_before)
        self.assertTrue(result.neural_fingerprint)
        self.assertTrue(self.guardian.verify_checkpoint(result.checkpoint_id))
        recall = self.guardian.recall(
            workspace_id=self.workspace_id,
            namespace="project-lumina",
            query="persistent continuity memory",
        )
        self.assertEqual(recall[0].interaction_id, result.interaction_id)
        self.assertGreaterEqual(recall[0].neural_score, 0.0)
        status = self.guardian.status(
            self.workspace_id,
            "project-lumina",
        )
        self.assertGreater(status["neural_core"]["training_steps"], 0)
        self.assertTrue(status["neural_core"]["fingerprint"])
        self.assertTrue(self.audit.verify().valid)

    def test_guardian_namespaces_are_isolated(self) -> None:
        self.guardian.learn_interaction(
            workspace_id=self.workspace_id,
            namespace="one",
            user_input="alpha",
            assistant_response="first",
        )
        self.assertEqual(
            self.guardian.recall(
                workspace_id=self.workspace_id,
                namespace="two",
                query="alpha",
            ),
            [],
        )

    def test_checkpoint_shape_is_verified_beyond_its_hash(self) -> None:
        learned = self.guardian.learn_interaction(
            workspace_id=self.workspace_id,
            namespace="project-lumina",
            user_input="shape",
            assistant_response="verified",
        )
        with self.db.connect() as connection:
            row = connection.execute(
                """
                SELECT state_json FROM guardian_checkpoints WHERE id = ?
                """,
                (learned.checkpoint_id,),
            ).fetchone()
            state = json.loads(row["state_json"])
            state["neural_core"]["weights"] = []
            malformed = json.dumps(
                state,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            connection.execute(
                """
                UPDATE guardian_checkpoints
                SET state_json = ?, state_hash = ? WHERE id = ?
                """,
                (
                    malformed,
                    sha256_text(malformed),
                    learned.checkpoint_id,
                ),
            )
        self.assertFalse(
            self.guardian.verify_checkpoint(learned.checkpoint_id)
        )

    def test_guardian_architecture_change_and_rollback_are_exactly_approved(
        self,
    ) -> None:
        first = self.guardian.learn_interaction(
            workspace_id=self.workspace_id,
            namespace="project-lumina",
            user_input="First reviewed example",
            assistant_response="First reviewed response",
            quality=0.8,
        )
        self.guardian.learn_interaction(
            workspace_id=self.workspace_id,
            namespace="project-lumina",
            user_input="Second reviewed example",
            assistant_response="Second reviewed response",
            quality=0.9,
        )
        proposal = self.guardian.propose_architecture_change(
            workspace_id=self.workspace_id,
            namespace="project-lumina",
            hidden_dimensions=8,
            reason="Compare a smaller bounded representation.",
        )
        with self.assertRaises(ApprovalError):
            self.approvals.approve(
                proposal.id,
                request_hash="0" * 64,
                decider="christopher-local",
            )
        self.approvals.approve(
            proposal.id,
            request_hash=proposal.request_hash,
            decider="christopher-local",
        )
        changed = self.guardian.apply_proposal(
            proposal.id,
            request_hash=proposal.request_hash,
        )
        self.assertEqual(changed["action"], "architecture_change")
        status = self.guardian.status(
            self.workspace_id,
            "project-lumina",
        )
        self.assertEqual(status["neural_core"]["hidden_dimensions"], 8)
        with self.assertRaises(RuntimeError):
            self.guardian.apply_proposal(
                proposal.id,
                request_hash=proposal.request_hash,
            )

        rollback = self.guardian.prepare_rollback(
            workspace_id=self.workspace_id,
            namespace="project-lumina",
            checkpoint_id=first.checkpoint_id,
            reason="Restore the first verified state.",
        )
        self.approvals.approve(
            rollback.id,
            request_hash=rollback.request_hash,
            decider="christopher-local",
        )
        restored = self.guardian.apply_proposal(
            rollback.id,
            request_hash=rollback.request_hash,
        )
        self.assertEqual(restored["checkpoint_id"], first.checkpoint_id)
        checkpoints = self.guardian.list_checkpoints(
            self.workspace_id,
            "project-lumina",
        )
        active = [item for item in checkpoints if item["active"]]
        self.assertEqual(active[0]["id"], first.checkpoint_id)
        self.assertTrue(all(item["valid"] for item in checkpoints))

    def test_guardian_rejects_architecture_proposal_from_stale_base(self) -> None:
        self.guardian.learn_interaction(
            workspace_id=self.workspace_id,
            namespace="project-lumina",
            user_input="Initial reviewed state",
            assistant_response="Initial response",
        )
        proposal = self.guardian.propose_architecture_change(
            workspace_id=self.workspace_id,
            namespace="project-lumina",
            hidden_dimensions=8,
            reason="Proposal bound to the initial base.",
        )
        self.guardian.learn_interaction(
            workspace_id=self.workspace_id,
            namespace="project-lumina",
            user_input="Concurrent reviewed state",
            assistant_response="New checkpoint",
        )
        self.approvals.approve(
            proposal.id,
            request_hash=proposal.request_hash,
            decider="christopher-local",
        )
        with self.assertRaises(RuntimeError):
            self.guardian.apply_proposal(
                proposal.id,
                request_hash=proposal.request_hash,
            )
        self.assertEqual(self.approvals.get(proposal.id).status, "approved")

    def test_ctm_trace_is_deterministic_and_bounded(self) -> None:
        config = CTMConfig(
            input_dimensions=32,
            neurons=6,
            history_length=4,
            min_ticks=2,
            max_ticks=8,
            seed=42,
        )
        first = CTMDeliberator(config).deliberate("Temporal memory test")
        second = CTMDeliberator(config).deliberate("Temporal memory test")
        self.assertEqual(first, second)
        self.assertGreaterEqual(first.ticks, 2)
        self.assertLessEqual(first.ticks, 8)
        self.assertEqual(len(first.latent), 6)
        self.assertEqual(first.metadata["synchronization_shape"], [6, 6])
        self.assertFalse(first.metadata["paper_accurate"])

    def test_ctm_uses_extra_minimum_ticks_for_fiber_ambiguity(self) -> None:
        config = CTMConfig(
            input_dimensions=32,
            neurons=6,
            history_length=4,
            min_ticks=2,
            max_ticks=8,
            seed=42,
        )
        trace = CTMDeliberator(config).deliberate(
            "Three branches share one outer state.",
            ambiguity_count=3,
        )
        self.assertGreaterEqual(trace.ticks, 4)
        self.assertEqual(trace.metadata["ambiguity_count"], 3)
        self.assertEqual(trace.metadata["effective_min_ticks"], 4)


if __name__ == "__main__":
    unittest.main()
