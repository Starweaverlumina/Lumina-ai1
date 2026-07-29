from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from lumina_runtime.audit import AuditChain
from lumina_runtime.ctm import CTMConfig, CTMDeliberator
from lumina_runtime.db import Database
from lumina_runtime.guardian import GuardianService
from lumina_runtime.utils import canonical_json, new_id, sha256_text, utc_now


class GuardianCTMTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name) / "nexus.db")
        self.db.initialize()
        self.workspace_id = self.db.ensure_default_workspace()
        self.audit = AuditChain(self.db)
        self.guardian = GuardianService(self.db, self.audit, dimensions=64)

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

    def test_recall_survives_a_malformed_neural_checkpoint(self) -> None:
        dimensions = self.guardian.embedder.dimensions
        vector = self.guardian.embedder.encode(
            "What is the New Light Nexus?\nIt is Lumina's persistent continuity store."
        )
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT INTO guardian_examples(
                    id, workspace_id, namespace, input_text, response_text,
                    quality, vector_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("gex"),
                    self.workspace_id,
                    "project-lumina",
                    "What is the New Light Nexus?",
                    "It is Lumina's persistent continuity store.",
                    0.9,
                    canonical_json(vector),
                    utc_now(),
                ),
            )
        malformed_state = {
            "schema_version": 2,
            "namespace": "project-lumina",
            "dimensions": dimensions,
            "example_count": 1,
            "centroid": [0.0] * dimensions,
            "neural_core": {
                "schema_version": 1,
                "network_type": "tied-tanh-autoencoder",
                "dimensions": dimensions,
                "hidden_dimensions": 0,
                "seed": "corrupt",
                "weights": [],
                "hidden_bias": [],
                "output_bias": [0.0] * dimensions,
                "training_steps": 0,
                "last_loss": None,
            },
        }
        state_json = canonical_json(malformed_state)
        with self.db.connect() as connection:
            connection.execute(
                """
                INSERT INTO guardian_checkpoints(
                    id, workspace_id, namespace, state_json, state_hash,
                    parent_id, created_at
                ) VALUES (?, ?, ?, ?, ?, NULL, ?)
                """,
                (
                    new_id("gcp"),
                    self.workspace_id,
                    "project-lumina",
                    state_json,
                    sha256_text(state_json),
                    utc_now(),
                ),
            )
        recalls = self.guardian.recall(
            workspace_id=self.workspace_id,
            namespace="project-lumina",
            query="persistent continuity memory",
        )
        self.assertTrue(recalls)
        self.assertEqual(recalls[0].neural_score, 0.0)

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
