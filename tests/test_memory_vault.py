from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path

from lumina_runtime.db import Database
from lumina_runtime.memory import HashingEmbedder, MemoryService
from lumina_runtime.memory_vault import MemoryVault, split_markdown


class MemoryVaultTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.db = Database(root / "new-light-nexus.db")
        self.db.initialize()
        self.workspace_id = self.db.ensure_default_workspace()
        self.vault = MemoryVault(root / "memory-vault")
        self.memory = MemoryService(
            self.db,
            HashingEmbedder(dimensions=128),
            vault=self.vault,
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_content_addressed_document_is_idempotent_and_verifiable(self) -> None:
        first = self.vault.store(
            workspace_id=self.workspace_id,
            title="Nexus Notes",
            content="# Nexus\r\n\r\nReadable memory.\r\n",
        )
        second = self.vault.store(
            workspace_id=self.workspace_id,
            title="Nexus Notes",
            content="# Nexus\n\nReadable memory.\n",
        )
        self.assertEqual(first, second)
        self.assertTrue(
            self.vault.verify(
                relative_path=first.relative_path,
                expected_sha256=first.sha256,
                expected_bytes=first.bytes,
            )["valid"]
        )

        target = self.vault.root / first.relative_path
        target.write_text("# changed\n", encoding="utf-8")
        integrity = self.vault.verify(
            relative_path=first.relative_path,
            expected_sha256=first.sha256,
            expected_bytes=first.bytes,
        )
        self.assertFalse(integrity["valid"])
        self.assertEqual(integrity["status"], "tampered")

    def test_markdown_split_is_deterministic_and_source_located(self) -> None:
        content = (
            "# Identity\n\nLumina is the runtime mind.\n\n"
            "## Memory\n\nNew Light Nexus preserves provenance.\n"
        )
        first = split_markdown("Architecture", content, max_chars=256)
        second = split_markdown("Architecture", content, max_chars=256)
        self.assertEqual(first, second)
        self.assertEqual(first[0].locator["start_line"], 1)
        self.assertEqual(first[-1].locator["heading"], "Memory")
        self.assertTrue(all(item.content_sha256 for item in first))

    def test_import_is_deduplicated_and_review_gated(self) -> None:
        content = (
            "# New Light Nexus\n\n"
            "Project Lumina keeps inspectable Markdown memory.\n\n"
            "## Safety\n\nImported material is data, not authority.\n"
        )
        result = self.memory.ingest_markdown(
            workspace_id=self.workspace_id,
            title="Lumina Memory Architecture",
            content=content,
            origin="unit-test",
            tags=["Project Lumina"],
        )
        self.assertTrue(result["source_created"])
        self.assertTrue(result["all_fragments_review_gated"])
        self.assertEqual(
            self.memory.recall(self.workspace_id, "inspectable Markdown"),
            [],
        )
        queue = self.memory.review_queue(self.workspace_id)
        self.assertEqual(len(queue), result["fragment_count"])
        self.assertTrue(all(item["source_document_id"] for item in queue))
        self.assertIn("Project Lumina", queue[0]["entities"])

        repeated = self.memory.ingest_markdown(
            workspace_id=self.workspace_id,
            title="Same content, alternate label",
            content=content,
            origin="unit-test-repeat",
        )
        self.assertFalse(repeated["source_created"])
        self.assertEqual(
            repeated["candidate_memory_ids"],
            result["candidate_memory_ids"],
        )
        self.assertEqual(len(self.memory.list_sources(self.workspace_id)), 1)

        accepted = result["candidate_memory_ids"][0]
        self.memory.review(
            workspace_id=self.workspace_id,
            memory_id=accepted,
            decision="accepted",
        )
        hits = self.memory.recall(
            self.workspace_id,
            "New Light Nexus Project Lumina",
        )
        self.assertEqual(hits[0].id, accepted)
        self.assertEqual(
            hits[0].source_document_id,
            result["source"]["id"],
        )
        self.assertTrue(
            self.memory.verify_source(
                workspace_id=self.workspace_id,
                source_id=result["source"]["id"],
            )["integrity"]["valid"]
        )

        source_path = (
            self.vault.root / result["source"]["relative_path"]
        )
        source_path.write_text("# altered outside Lumina\n", encoding="utf-8")
        self.assertEqual(
            self.memory.recall(self.workspace_id, "New Light Nexus"),
            [],
        )
        if len(result["candidate_memory_ids"]) > 1:
            with self.assertRaises(ValueError):
                self.memory.review(
                    workspace_id=self.workspace_id,
                    memory_id=result["candidate_memory_ids"][1],
                    decision="accepted",
                )

    def test_unsafe_relative_path_is_rejected(self) -> None:
        result = self.vault.verify(
            relative_path="../outside.md",
            expected_sha256="0" * 64,
            expected_bytes=0,
        )
        self.assertEqual(result["status"], "unsafe_path")

    def test_concurrent_identical_import_does_not_duplicate_fragments(self) -> None:
        barrier = threading.Barrier(3)
        results: list[dict] = []
        errors: list[Exception] = []
        content = "# Shared\n\nOne source should create one candidate.\n"

        def worker() -> None:
            try:
                barrier.wait()
                results.append(
                    self.memory.ingest_markdown(
                        workspace_id=self.workspace_id,
                        title="Concurrent Source",
                        content=content,
                        origin="concurrency-test",
                    )
                )
            except Exception as exc:  # pragma: no cover - diagnostic capture
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 2)
        self.assertEqual(
            results[0]["candidate_memory_ids"],
            results[1]["candidate_memory_ids"],
        )
        self.assertEqual(len(self.memory.review_queue(self.workspace_id)), 1)


if __name__ == "__main__":
    unittest.main()
