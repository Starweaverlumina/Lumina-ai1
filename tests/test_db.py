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

    def test_schema_v1_migrates_through_continuity_consolidation(self) -> None:
        with self.db.connect() as connection:
            connection.execute("DROP TABLE goal_tasks")
            connection.execute("DROP TABLE goals")
            connection.execute("DROP TABLE guardian_namespaces")
            connection.execute("DROP TABLE care_records")
            connection.execute("DELETE FROM schema_meta WHERE version > 1")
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
        self.assertEqual(version, 4)
        self.assertTrue(
            {
                "goals",
                "goal_tasks",
                "guardian_namespaces",
                "care_records",
            }.issubset(tables)
        )

    def test_schema_v2_migrates_to_care_records(self) -> None:
        with self.db.connect() as connection:
            connection.execute("DROP TABLE care_records")
            connection.execute("DELETE FROM schema_meta WHERE version > 2")
        self.db.initialize()
        with self.db.connect() as connection:
            version = connection.execute(
                "SELECT version FROM schema_meta ORDER BY rowid DESC LIMIT 1"
            ).fetchone()["version"]
            care_table = connection.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type = 'table' AND name = 'care_records'
                """
            ).fetchone()
        self.assertEqual(version, 4)
        self.assertIsNotNone(care_table)

    def test_schema_v3_migrates_to_source_vault_index(self) -> None:
        with self.db.connect() as connection:
            connection.execute("DROP TABLE memory_entities")
            connection.execute("DROP TABLE memory_sources")
            connection.execute("DELETE FROM schema_meta WHERE version > 3")
        self.db.initialize()
        with self.db.connect() as connection:
            version = connection.execute(
                "SELECT version FROM schema_meta ORDER BY rowid DESC LIMIT 1"
            ).fetchone()["version"]
            tables = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(memories)"
                ).fetchall()
            }
        self.assertEqual(version, 4)
        self.assertTrue({"memory_sources", "memory_entities"}.issubset(tables))
        self.assertTrue(
            {
                "source_document_id",
                "source_locator_json",
                "source_fragment_index",
                "content_sha256",
            }.issubset(columns)
        )

    def test_continuity_signal_records_have_explicit_lifecycles(self) -> None:
        session_id = self.db.create_session(self.workspace_id, "Signals")
        turn_id = self.db.add_turn(
            session_id,
            "user",
            "We should investigate the open question.",
        )
        curiosity_id = self.db.add_curiosity_item(
            workspace_id=self.workspace_id,
            session_id=session_id,
            source_turn_id=turn_id,
            question="Investigate the open question.",
            rationale="Explicit future investigation.",
        )
        self.assertEqual(
            self.db.list_curiosity_items(self.workspace_id)[0]["id"],
            curiosity_id,
        )
        answered = self.db.set_curiosity_status(
            curiosity_id,
            workspace_id=self.workspace_id,
            status="answered",
            answer_summary="Verified.",
        )
        self.assertEqual(answered["status"], "answered")

        emotion_id = self.db.add_emotion_signal(
            workspace_id=self.workspace_id,
            session_id=session_id,
            source_turn_id=turn_id,
            label="frustrated",
            description="Lexical signal only.",
            intensity=0.6,
        )
        self.assertEqual(
            self.db.list_emotion_signals(self.workspace_id)[0]["id"],
            emotion_id,
        )

        consent_id = self.db.add_consent_record(
            workspace_id=self.workspace_id,
            session_id=session_id,
            category="test",
            decision="deny",
            scope={"target": "none"},
        )
        self.assertEqual(
            self.db.list_consent_records(self.workspace_id)[0]["id"],
            consent_id,
        )

        care_id = self.db.add_care_record(
            workspace_id=self.workspace_id,
            session_id=session_id,
            source_turn_id=turn_id,
            record_type="welfare",
            title="Operator-authored check",
            details="Needs explicit review.",
            severity="medium",
            impact_score=0.4,
            created_by="test",
        )
        self.assertEqual(
            self.db.list_care_records(
                self.workspace_id,
                review_states=("candidate",),
            )[0]["id"],
            care_id,
        )
        accepted = self.db.review_care_record(
            care_id,
            workspace_id=self.workspace_id,
            decision="accepted",
        )
        self.assertEqual(accepted["review_status"], "accepted")
        resolved = self.db.resolve_care_record(
            care_id,
            workspace_id=self.workspace_id,
        )
        self.assertEqual(resolved["resolved"], 1)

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
