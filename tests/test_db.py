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

    def test_schema_v1_migrates_to_planning_and_guardian_governance(self) -> None:
        with self.db.connect() as connection:
            connection.execute("DROP TABLE goal_tasks")
            connection.execute("DROP TABLE goals")
            connection.execute("DROP TABLE guardian_namespaces")
            connection.execute("DELETE FROM schema_meta WHERE version = 2")
        self.db.initialize()
        with self.db.connect() as connection:
            version = connection.execute(
                "SELECT version FROM schema_meta ORDER BY rowid DESC LIMIT 1"
            ).fetchone()["version"]
            tables = {
                row["name"]
                for row in connection.execute(
                    """
                    SELECT name FROM sqlite_master
                    WHERE type = 'table'
                    """
                ).fetchall()
            }
        self.assertEqual(version, 2)
        self.assertTrue(
            {"goals", "goal_tasks", "guardian_namespaces"}.issubset(tables)
        )

    def test_unknown_future_schema_is_rejected_without_mutation(self) -> None:
        with self.db.connect() as connection:
            connection.execute(
                "INSERT INTO schema_meta(version, applied_at) VALUES (?, ?)",
                (999, "future"),
            )
        with self.assertRaises(RuntimeError):
            self.db.initialize()
        with self.db.connect() as connection:
            latest = connection.execute(
                "SELECT version FROM schema_meta ORDER BY rowid DESC LIMIT 1"
            ).fetchone()["version"]
        self.assertEqual(latest, 999)


if __name__ == "__main__":
    unittest.main()
