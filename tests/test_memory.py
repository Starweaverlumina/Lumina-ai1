from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from lumina_runtime.db import Database
from lumina_runtime.memory import HashingEmbedder, MemoryService
from lumina_runtime.models import MemoryKind


class MemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name) / "nexus.db")
        self.db.initialize()
        self.workspace_id = self.db.ensure_default_workspace()
        self.memory = MemoryService(self.db, HashingEmbedder(dimensions=128))

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_embedding_is_deterministic(self) -> None:
        embedder = HashingEmbedder(dimensions=64)
        self.assertEqual(embedder.encode("New Light Nexus"), embedder.encode("New Light Nexus"))

    def test_recall_ranks_relevant_memory_first(self) -> None:
        truck = self.memory.remember(
            workspace_id=self.workspace_id,
            kind=MemoryKind.EPISODIC,
            title="Truck",
            content="Christopher owns a 1994 Chevrolet C/K 1500 with a 305 engine.",
            confidence=0.98,
            salience=0.8,
            tags=["vehicle", "chevy"],
        )
        self.memory.remember(
            workspace_id=self.workspace_id,
            kind=MemoryKind.SEMANTIC,
            title="Food",
            content="A Philly sandwich usually includes onions, mayo, and cheese.",
            confidence=0.8,
            salience=0.4,
        )
        hits = self.memory.recall(self.workspace_id, "What engine is in the Chevy truck?")
        self.assertTrue(hits)
        self.assertEqual(hits[0].id, truck)

    def test_candidates_are_hidden_by_default(self) -> None:
        candidate = self.memory.remember(
            workspace_id=self.workspace_id,
            kind=MemoryKind.PROFILE,
            title="Possible preference",
            content="Christopher might prefer very long responses.",
            confidence=0.3,
            salience=0.2,
            requires_review=True,
        )
        self.assertEqual(self.memory.recall(self.workspace_id, "long responses"), [])
        hits = self.memory.recall(
            self.workspace_id,
            "long responses",
            include_candidates=True,
        )
        self.assertEqual(hits[0].id, candidate)

    def test_zero_text_returns_no_hits(self) -> None:
        self.assertEqual(self.memory.recall(self.workspace_id, "  "), [])


if __name__ == "__main__":
    unittest.main()
