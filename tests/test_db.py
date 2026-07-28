from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path

from lumina_runtime.db import Database


class DatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name) / "nexus.db")
        self.db.initialize()
        self.workspace_id = self.db.ensure_default_workspace()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_default_workspace_is_idempotent(self) -> None:
        self.assertEqual(self.workspace_id, self.db.ensure_default_workspace())
        self.assertEqual(self.db.stats(self.workspace_id)["sessions"], 0)

    def test_session_and_turn_order(self) -> None:
        session_id = self.db.create_session(self.workspace_id, "Test")
        first = self.db.add_turn(session_id, "user", "hello")
        second = self.db.add_turn(session_id, "assistant", "hi")
        rows = self.db.list_turns(session_id)
        self.assertEqual([row["id"] for row in rows], [first, second])
        self.assertEqual([row["sequence_number"] for row in rows], [1, 2])

    def test_concurrent_turns_keep_unique_sequences(self) -> None:
        session_id = self.db.create_session(self.workspace_id, "Concurrency")
        errors: list[Exception] = []

        def worker(index: int) -> None:
            try:
                self.db.add_turn(session_id, "user", f"message {index}")
            except Exception as exc:  # pragma: no cover - diagnostic capture
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(index,)) for index in range(12)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        rows = self.db.list_turns(session_id)
        self.assertEqual([row["sequence_number"] for row in rows], list(range(1, 13)))

    def test_unknown_session_rejected(self) -> None:
        with self.assertRaises(KeyError):
            self.db.add_turn("missing", "user", "hello")

    def test_empty_turn_rejected(self) -> None:
        session_id = self.db.create_session(self.workspace_id)
        with self.assertRaises(ValueError):
            self.db.add_turn(session_id, "user", "   ")


if __name__ == "__main__":
    unittest.main()
