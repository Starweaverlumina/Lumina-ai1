"""Transactional SQLite persistence for New Light Nexus."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

from .utils import canonical_json, clamp, new_id, redact_secrets, utc_now

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_meta (
    version INTEGER NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_bridges (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    bridge_type TEXT NOT NULL,
    model_name TEXT NOT NULL,
    endpoint TEXT,
    is_enabled INTEGER NOT NULL DEFAULT 1 CHECK (is_enabled IN (0, 1)),
    priority INTEGER NOT NULL DEFAULT 100,
    health_status TEXT NOT NULL DEFAULT 'unknown',
    last_checked_at TEXT,
    notes TEXT NOT NULL DEFAULT '',
    UNIQUE(workspace_id, name)
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'paused', 'completed', 'deactivated')),
    selected_bridge_id TEXT REFERENCES model_bridges(id) ON DELETE SET NULL,
    summary TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    ended_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS turns (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    sequence_number INTEGER NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system', 'tool')),
    content TEXT NOT NULL,
    model_used TEXT,
    bridge_used TEXT,
    pre_state_json TEXT,
    post_state_json TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(session_id, sequence_number)
);

CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
    source_turn_id TEXT REFERENCES turns(id) ON DELETE SET NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    confidence REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    salience REAL NOT NULL CHECK (salience >= 0.0 AND salience <= 1.0),
    tags_json TEXT NOT NULL DEFAULT '[]',
    embedding_json TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'accepted'
        CHECK (review_status IN ('candidate', 'accepted', 'rejected', 'superseded')),
    supersedes_id TEXT REFERENCES memories(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_memories_workspace_kind
    ON memories(workspace_id, kind, review_status);
CREATE INDEX IF NOT EXISTS idx_memories_source_turn
    ON memories(source_turn_id);

CREATE TABLE IF NOT EXISTS profile_facts (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    confidence REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    source_turn_id TEXT REFERENCES turns(id) ON DELETE SET NULL,
    state TEXT NOT NULL DEFAULT 'active'
        CHECK (state IN ('candidate', 'active', 'superseded', 'rejected')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_profile_workspace_key
    ON profile_facts(workspace_id, key, state);

CREATE TABLE IF NOT EXISTS runtime_events (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
    turn_id TEXT REFERENCES turns(id) ON DELETE SET NULL,
    event_type TEXT NOT NULL,
    summary TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_session_created
    ON runtime_events(session_id, created_at);

CREATE TABLE IF NOT EXISTS curiosity_items (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
    source_turn_id TEXT REFERENCES turns(id) ON DELETE SET NULL,
    question TEXT NOT NULL,
    rationale TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'researching', 'answered', 'archived')),
    answer_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS emotion_signals (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
    source_turn_id TEXT REFERENCES turns(id) ON DELETE SET NULL,
    label TEXT NOT NULL,
    description TEXT NOT NULL,
    intensity REAL NOT NULL CHECK (intensity >= 0.0 AND intensity <= 1.0),
    detected_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS consent_records (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
    category TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('allow', 'deny', 'revoke')),
    scope_json TEXT NOT NULL,
    request_hash TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT
);

CREATE TABLE IF NOT EXISTS approval_proposals (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
    actor TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    request_json TEXT NOT NULL,
    request_hash TEXT NOT NULL UNIQUE,
    nonce TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending', 'approved', 'denied', 'expired',
            'claimed', 'executed', 'failed'
        )),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    decided_at TEXT,
    executed_at TEXT
);

CREATE TABLE IF NOT EXISTS audit_events (
    sequence_number INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    workspace_id TEXT REFERENCES workspaces(id) ON DELETE SET NULL,
    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    previous_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS guardian_examples (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    namespace TEXT NOT NULL,
    input_text TEXT NOT NULL,
    response_text TEXT NOT NULL,
    quality REAL NOT NULL CHECK (quality >= 0.0 AND quality <= 1.0),
    vector_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS guardian_checkpoints (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    namespace TEXT NOT NULL,
    state_json TEXT NOT NULL,
    state_hash TEXT NOT NULL,
    parent_id TEXT REFERENCES guardian_checkpoints(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);
"""


class Database:
    """Small repository layer that keeps raw SQL out of orchestration code."""

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser().resolve()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.executescript(_SCHEMA)
            row = connection.execute(
                "SELECT version FROM schema_meta ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            if row is None:
                connection.execute(
                    "INSERT INTO schema_meta(version, applied_at) VALUES (?, ?)",
                    (SCHEMA_VERSION, utc_now()),
                )
            elif int(row["version"]) != SCHEMA_VERSION:
                raise RuntimeError(
                    f"unsupported database schema {row['version']}; "
                    f"runtime expects {SCHEMA_VERSION}"
                )

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            yield connection

    def ensure_default_workspace(self) -> str:
        with self.transaction() as connection:
            row = connection.execute(
                "SELECT id FROM workspaces WHERE is_active = 1 "
                "ORDER BY created_at LIMIT 1"
            ).fetchone()
            if row:
                return str(row["id"])
            row = connection.execute(
                "SELECT id FROM workspaces ORDER BY created_at LIMIT 1"
            ).fetchone()
            if row:
                workspace_id = str(row["id"])
                connection.execute(
                    "UPDATE workspaces SET is_active = CASE WHEN id = ? THEN 1 ELSE 0 END",
                    (workspace_id,),
                )
                return workspace_id
            workspace_id = new_id("ws")
            timestamp = utc_now()
            connection.execute(
                """
                INSERT INTO workspaces(
                    id, name, description, is_active, created_at, updated_at
                ) VALUES (?, ?, ?, 1, ?, ?)
                """,
                (
                    workspace_id,
                    "Lumina Primary Workspace",
                    "Local-first Project Lumina continuity workspace",
                    timestamp,
                    timestamp,
                ),
            )
            return workspace_id

    def create_session(
        self,
        workspace_id: str,
        title: str = "New conversation",
    ) -> str:
        session_id = new_id("ses")
        timestamp = utc_now()
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO sessions(
                    id, workspace_id, title, status, started_at, updated_at
                ) VALUES (?, ?, ?, 'active', ?, ?)
                """,
                (session_id, workspace_id, title.strip() or "New conversation", timestamp, timestamp),
            )
        return session_id

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        return dict(row) if row else None

    def list_sessions(
        self,
        workspace_id: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM sessions
                WHERE workspace_id = ?
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (workspace_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def set_session_status(self, session_id: str, status: str) -> dict[str, Any]:
        """Change lifecycle state without deleting conversation history."""

        allowed = {"active", "paused", "completed", "deactivated"}
        if status not in allowed:
            raise ValueError(f"unsupported session status: {status}")
        timestamp = utc_now()
        ended_at = timestamp if status in {"completed", "deactivated"} else None
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE sessions
                SET status = ?, ended_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, ended_at, timestamp, session_id),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"unknown session: {session_id}")
        session = self.get_session(session_id)
        assert session is not None
        return session

    def add_turn(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        model_used: str | None = None,
        bridge_used: str | None = None,
        pre_state: dict[str, Any] | None = None,
        post_state: dict[str, Any] | None = None,
    ) -> str:
        if role not in {"user", "assistant", "system", "tool"}:
            raise ValueError(f"unsupported role: {role}")
        if not content.strip():
            raise ValueError("turn content cannot be empty")
        turn_id = new_id("turn")
        timestamp = utc_now()
        with self.transaction() as connection:
            session = connection.execute(
                "SELECT id FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if session is None:
                raise KeyError(f"unknown session: {session_id}")
            row = connection.execute(
                "SELECT COALESCE(MAX(sequence_number), 0) + 1 AS next_seq "
                "FROM turns WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            sequence = int(row["next_seq"])
            connection.execute(
                """
                INSERT INTO turns(
                    id, session_id, sequence_number, role, content,
                    model_used, bridge_used, pre_state_json, post_state_json,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    turn_id,
                    session_id,
                    sequence,
                    role,
                    content,
                    model_used,
                    bridge_used,
                    canonical_json(redact_secrets(pre_state)) if pre_state else None,
                    canonical_json(redact_secrets(post_state)) if post_state else None,
                    timestamp,
                ),
            )
            connection.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (timestamp, session_id),
            )
        return turn_id

    def update_turn_state(
        self,
        turn_id: str,
        *,
        pre_state: dict[str, Any] | None = None,
        post_state: dict[str, Any] | None = None,
    ) -> None:
        assignments: list[str] = []
        values: list[Any] = []
        if pre_state is not None:
            assignments.append("pre_state_json = ?")
            values.append(canonical_json(redact_secrets(pre_state)))
        if post_state is not None:
            assignments.append("post_state_json = ?")
            values.append(canonical_json(redact_secrets(post_state)))
        if not assignments:
            return
        values.append(turn_id)
        with self.connect() as connection:
            cursor = connection.execute(
                f"UPDATE turns SET {', '.join(assignments)} WHERE id = ?",
                values,
            )
            if cursor.rowcount != 1:
                raise KeyError(f"unknown turn: {turn_id}")

    def list_turns(
        self,
        session_id: str,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 2000))
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM (
                    SELECT * FROM turns
                    WHERE session_id = ?
                    ORDER BY sequence_number DESC
                    LIMIT ?
                ) ORDER BY sequence_number ASC
                """,
                (session_id, limit),
            ).fetchall()
        return [self._decode_turn(dict(row)) for row in rows]

    def add_memory(
        self,
        *,
        workspace_id: str,
        kind: str,
        title: str,
        content: str,
        embedding: Sequence[float],
        confidence: float,
        salience: float,
        tags: Sequence[str] = (),
        session_id: str | None = None,
        source_turn_id: str | None = None,
        review_status: str = "accepted",
        supersedes_id: str | None = None,
    ) -> str:
        memory_id = new_id("mem")
        timestamp = utc_now()
        clean_tags = sorted({str(tag).strip().lower() for tag in tags if str(tag).strip()})
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO memories(
                    id, workspace_id, session_id, source_turn_id, kind,
                    title, content, confidence, salience, tags_json,
                    embedding_json, review_status, supersedes_id,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    memory_id,
                    workspace_id,
                    session_id,
                    source_turn_id,
                    kind,
                    title.strip(),
                    content.strip(),
                    clamp(confidence),
                    clamp(salience),
                    canonical_json(clean_tags),
                    canonical_json([round(float(value), 10) for value in embedding]),
                    review_status,
                    supersedes_id,
                    timestamp,
                    timestamp,
                ),
            )
        return memory_id

    def list_memory_rows(
        self,
        workspace_id: str,
        *,
        kinds: Sequence[str] | None = None,
        states: Sequence[str] = ("accepted",),
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        clauses = ["workspace_id = ?"]
        values: list[Any] = [workspace_id]
        if kinds:
            placeholders = ",".join("?" for _ in kinds)
            clauses.append(f"kind IN ({placeholders})")
            values.extend(kinds)
        if states:
            placeholders = ",".join("?" for _ in states)
            clauses.append(f"review_status IN ({placeholders})")
            values.extend(states)
        limit = max(1, min(int(limit), 10000))
        values.append(limit)
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM memories
                WHERE {' AND '.join(clauses)}
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                values,
            ).fetchall()
        return [self._decode_memory(dict(row)) for row in rows]

    def add_profile_fact(
        self,
        workspace_id: str,
        key: str,
        value: str,
        confidence: float,
        source_turn_id: str | None,
        state: str = "active",
    ) -> str:
        fact_id = new_id("profile")
        timestamp = utc_now()
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO profile_facts(
                    id, workspace_id, key, value, confidence,
                    source_turn_id, state, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fact_id,
                    workspace_id,
                    key.strip().lower(),
                    value.strip(),
                    clamp(confidence),
                    source_turn_id,
                    state,
                    timestamp,
                    timestamp,
                ),
            )
        return fact_id

    def list_profile_facts(
        self,
        workspace_id: str,
        states: Sequence[str] = ("active",),
    ) -> list[dict[str, Any]]:
        placeholders = ",".join("?" for _ in states)
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM profile_facts
                WHERE workspace_id = ? AND state IN ({placeholders})
                ORDER BY key, confidence DESC, updated_at DESC
                """,
                [workspace_id, *states],
            ).fetchall()
        return [dict(row) for row in rows]

    def add_event(
        self,
        *,
        workspace_id: str,
        event_type: str,
        summary: str,
        status: str = "ok",
        payload: dict[str, Any] | None = None,
        session_id: str | None = None,
        turn_id: str | None = None,
    ) -> str:
        event_id = new_id("evt")
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO runtime_events(
                    id, workspace_id, session_id, turn_id, event_type,
                    summary, status, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    workspace_id,
                    session_id,
                    turn_id,
                    event_type,
                    summary,
                    status,
                    canonical_json(redact_secrets(payload or {})),
                    utc_now(),
                ),
            )
        return event_id

    def list_events(
        self,
        workspace_id: str,
        *,
        session_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses = ["workspace_id = ?"]
        values: list[Any] = [workspace_id]
        if session_id:
            clauses.append("session_id = ?")
            values.append(session_id)
        values.append(max(1, min(int(limit), 1000)))
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM runtime_events
                WHERE {' AND '.join(clauses)}
                ORDER BY created_at DESC
                LIMIT ?
                """,
                values,
            ).fetchall()
        output: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["payload"] = json.loads(item.pop("payload_json"))
            output.append(item)
        return output

    def stats(self, workspace_id: str) -> dict[str, int]:
        with self.connect() as connection:
            tables = {
                "sessions": "SELECT COUNT(*) AS count FROM sessions WHERE workspace_id = ?",
                "turns": (
                    "SELECT COUNT(*) AS count FROM turns t JOIN sessions s "
                    "ON s.id = t.session_id WHERE s.workspace_id = ?"
                ),
                "memories": "SELECT COUNT(*) AS count FROM memories WHERE workspace_id = ?",
                "profile_facts": (
                    "SELECT COUNT(*) AS count FROM profile_facts "
                    "WHERE workspace_id = ? AND state = 'active'"
                ),
                "events": "SELECT COUNT(*) AS count FROM runtime_events WHERE workspace_id = ?",
            }
            return {
                name: int(connection.execute(sql, (workspace_id,)).fetchone()["count"])
                for name, sql in tables.items()
            }

    @staticmethod
    def _decode_turn(item: dict[str, Any]) -> dict[str, Any]:
        for column, output_name in (
            ("pre_state_json", "pre_state"),
            ("post_state_json", "post_state"),
        ):
            raw = item.pop(column)
            item[output_name] = json.loads(raw) if raw else None
        return item

    @staticmethod
    def _decode_memory(item: dict[str, Any]) -> dict[str, Any]:
        item["tags"] = json.loads(item.pop("tags_json"))
        item["embedding"] = json.loads(item.pop("embedding_json"))
        return item
