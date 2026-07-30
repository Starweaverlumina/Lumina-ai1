"""Transactional SQLite persistence for New Light Nexus."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

from .utils import canonical_json, clamp, new_id, redact_secrets, utc_now

SCHEMA_VERSION = 4

_SCHEMA_V1 = """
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

_MIGRATION_V2 = """
CREATE TABLE IF NOT EXISTS guardian_namespaces (
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    namespace TEXT NOT NULL,
    active_checkpoint_id TEXT REFERENCES guardian_checkpoints(id)
        ON DELETE SET NULL,
    architecture_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    PRIMARY KEY(workspace_id, namespace)
);

CREATE TABLE IF NOT EXISTS goals (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    source_session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    success_criteria TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'proposed'
        CHECK (status IN (
            'proposed', 'active', 'paused', 'completed', 'cancelled'
        )),
    priority INTEGER NOT NULL DEFAULT 50
        CHECK (priority >= 0 AND priority <= 100),
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_goals_workspace_status
    ON goals(workspace_id, status, priority);

CREATE TABLE IF NOT EXISTS goal_tasks (
    id TEXT PRIMARY KEY,
    goal_id TEXT NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending', 'ready', 'blocked', 'in_progress',
            'completed', 'cancelled', 'failed'
        )),
    risk_class TEXT NOT NULL DEFAULT 'read_only'
        CHECK (risk_class IN (
            'read_only', 'local_write', 'local_execution',
            'network', 'privileged'
        )),
    requires_approval INTEGER NOT NULL DEFAULT 0
        CHECK (requires_approval IN (0, 1)),
    position INTEGER NOT NULL CHECK (position >= 0),
    depends_on_json TEXT NOT NULL DEFAULT '[]',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    result_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT,
    UNIQUE(goal_id, position)
);

CREATE INDEX IF NOT EXISTS idx_goal_tasks_goal_status
    ON goal_tasks(goal_id, status, position);
"""

_MIGRATION_V3 = """
CREATE TABLE IF NOT EXISTS care_records (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
    source_turn_id TEXT REFERENCES turns(id) ON DELETE SET NULL,
    record_type TEXT NOT NULL
        CHECK (record_type IN ('welfare', 'harm', 'care')),
    title TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    severity TEXT NOT NULL DEFAULT 'info'
        CHECK (severity IN ('info', 'low', 'medium', 'high', 'critical')),
    impact_score REAL NOT NULL DEFAULT 0.0
        CHECK (impact_score >= 0.0 AND impact_score <= 1.0),
    review_status TEXT NOT NULL DEFAULT 'candidate'
        CHECK (review_status IN ('candidate', 'accepted', 'rejected')),
    resolved INTEGER NOT NULL DEFAULT 0 CHECK (resolved IN (0, 1)),
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_care_workspace_type_state
    ON care_records(workspace_id, record_type, review_status, resolved);
CREATE INDEX IF NOT EXISTS idx_curiosity_workspace_status
    ON curiosity_items(workspace_id, status, updated_at);
CREATE INDEX IF NOT EXISTS idx_emotion_workspace_detected
    ON emotion_signals(workspace_id, detected_at);
CREATE INDEX IF NOT EXISTS idx_consent_workspace_created
    ON consent_records(workspace_id, created_at);
"""

_MIGRATION_V4_SOURCES = """
CREATE TABLE IF NOT EXISTS memory_sources (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    media_type TEXT NOT NULL DEFAULT 'text/markdown',
    relative_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    byte_count INTEGER NOT NULL CHECK (byte_count >= 0),
    provenance_json TEXT NOT NULL DEFAULT '{}',
    state TEXT NOT NULL DEFAULT 'quarantined'
        CHECK (state IN (
            'quarantined', 'indexed', 'rejected', 'superseded',
            'missing', 'tampered'
        )),
    supersedes_id TEXT REFERENCES memory_sources(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(workspace_id, sha256)
);

CREATE INDEX IF NOT EXISTS idx_memory_sources_workspace_state
    ON memory_sources(workspace_id, state, updated_at);
"""

_MIGRATION_V4_ENTITY_INDEX = """
CREATE INDEX IF NOT EXISTS idx_memories_source_document
    ON memories(source_document_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_memories_source_fragment
    ON memories(source_document_id, source_fragment_index)
    WHERE source_document_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS memory_entities (
    memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    display_name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    PRIMARY KEY(memory_id, normalized_name)
);

CREATE INDEX IF NOT EXISTS idx_memory_entities_workspace_name
    ON memory_entities(workspace_id, normalized_name, memory_id);
"""


def _execute_schema_statements(
    connection: sqlite3.Connection,
    script: str,
) -> None:
    """Execute a schema script inside the caller's existing transaction."""

    pending = ""
    for line in script.splitlines():
        pending += line + "\n"
        if sqlite3.complete_statement(pending):
            statement = pending.strip()
            pending = ""
            if statement:
                connection.execute(statement)
    if pending.strip():
        raise RuntimeError("database schema contains an incomplete statement")


def _ensure_schema_v4(connection: sqlite3.Connection) -> None:
    """Apply the idempotent source-vault migration.

    Tests deliberately replay older schema markers against newer table shapes,
    so the column additions are guarded independently from the version row.
    """

    _execute_schema_statements(connection, _MIGRATION_V4_SOURCES)
    columns = {
        str(row["name"])
        for row in connection.execute("PRAGMA table_info(memories)").fetchall()
    }
    additions = {
        "source_document_id": (
            "TEXT REFERENCES memory_sources(id) ON DELETE SET NULL"
        ),
        "source_locator_json": "TEXT NOT NULL DEFAULT '{}'",
        "source_fragment_index": "INTEGER",
        "content_sha256": "TEXT NOT NULL DEFAULT ''",
    }
    for name, declaration in additions.items():
        if name not in columns:
            connection.execute(
                f"ALTER TABLE memories ADD COLUMN {name} {declaration}"
            )
    rows = connection.execute(
        "SELECT id, content FROM memories WHERE content_sha256 = ''"
    ).fetchall()
    for row in rows:
        digest = hashlib.sha256(str(row["content"]).encode("utf-8")).hexdigest()
        connection.execute(
            "UPDATE memories SET content_sha256 = ? WHERE id = ?",
            (digest, row["id"]),
        )
    _execute_schema_statements(connection, _MIGRATION_V4_ENTITY_INDEX)


class Database:
    """Small repository layer that keeps raw SQL out of orchestration code."""

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser().resolve()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            # Serialize initialization and keep schema tables plus the version
            # marker in one transaction. sqlite3.executescript() would commit
            # implicitly, so schema statements are executed individually.
            connection.execute("BEGIN IMMEDIATE")
            has_meta = connection.execute(
                """
                SELECT 1 FROM sqlite_master
                WHERE type = 'table' AND name = 'schema_meta'
                """
            ).fetchone()
            if has_meta is None:
                _execute_schema_statements(connection, _SCHEMA_V1)
                connection.execute(
                    "INSERT INTO schema_meta(version, applied_at) VALUES (?, ?)",
                    (1, utc_now()),
                )
            row = connection.execute(
                "SELECT version FROM schema_meta ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            if row is None:
                raise RuntimeError("database schema metadata is empty")
            version = int(row["version"])
            if version < 1 or version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"unsupported database schema {version}; "
                    f"runtime expects {SCHEMA_VERSION}"
                )
            _execute_schema_statements(connection, _SCHEMA_V1)
            if version == 1:
                _execute_schema_statements(connection, _MIGRATION_V2)
                connection.execute(
                    "INSERT INTO schema_meta(version, applied_at) VALUES (?, ?)",
                    (2, utc_now()),
                )
                version = 2
            else:
                _execute_schema_statements(connection, _MIGRATION_V2)
            if version == 2:
                _execute_schema_statements(connection, _MIGRATION_V3)
                connection.execute(
                    "INSERT INTO schema_meta(version, applied_at) VALUES (?, ?)",
                    (3, utc_now()),
                )
                version = 3
            else:
                _execute_schema_statements(connection, _MIGRATION_V3)
            _ensure_schema_v4(connection)
            if version == 3:
                connection.execute(
                    "INSERT INTO schema_meta(version, applied_at) VALUES (?, ?)",
                    (SCHEMA_VERSION, utc_now()),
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

    def set_session_summary(
        self,
        session_id: str,
        *,
        workspace_id: str,
        summary: str,
    ) -> dict[str, Any]:
        """Store a bounded derived summary without changing session lifecycle."""

        clean_summary = summary.strip()
        if not clean_summary:
            raise ValueError("session summary cannot be empty")
        if len(clean_summary) > 20_000:
            raise ValueError("session summary exceeds 20000 characters")
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE sessions SET summary = ?, updated_at = ?
                WHERE id = ? AND workspace_id = ?
                """,
                (clean_summary, utc_now(), session_id, workspace_id),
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
        source_document_id: str | None = None,
        source_locator: Mapping[str, Any] | None = None,
        source_fragment_index: int | None = None,
        content_sha256: str | None = None,
        entities: Sequence[str] = (),
    ) -> str:
        memory_id = new_id("mem")
        timestamp = utc_now()
        clean_tags = sorted({str(tag).strip().lower() for tag in tags if str(tag).strip()})
        clean_content = content.strip()
        if source_fragment_index is not None and int(source_fragment_index) < 0:
            raise ValueError("source fragment index cannot be negative")
        if source_document_id is not None and source_fragment_index is None:
            raise ValueError("source-backed memory requires a fragment index")
        digest = content_sha256 or hashlib.sha256(
            clean_content.encode("utf-8")
        ).hexdigest()
        clean_entities = self._clean_entities(entities)
        with self.transaction() as connection:
            connection.execute(
                """
                INSERT INTO memories(
                    id, workspace_id, session_id, source_turn_id, kind,
                    title, content, confidence, salience, tags_json,
                    embedding_json, review_status, supersedes_id,
                    created_at, updated_at, source_document_id,
                    source_locator_json, source_fragment_index, content_sha256
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?
                )
                """,
                (
                    memory_id,
                    workspace_id,
                    session_id,
                    source_turn_id,
                    kind,
                    title.strip(),
                    clean_content,
                    clamp(confidence),
                    clamp(salience),
                    canonical_json(clean_tags),
                    canonical_json([round(float(value), 10) for value in embedding]),
                    review_status,
                    supersedes_id,
                    timestamp,
                    timestamp,
                    source_document_id,
                    canonical_json(dict(source_locator or {})),
                    source_fragment_index,
                    digest,
                ),
            )
            self._insert_memory_entities(
                connection,
                memory_id=memory_id,
                workspace_id=workspace_id,
                entities=clean_entities,
            )
        return memory_id

    def list_memory_rows(
        self,
        workspace_id: str,
        *,
        kinds: Sequence[str] | None = None,
        states: Sequence[str] = ("accepted",),
        session_id: str | None = None,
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
        if session_id is not None:
            clauses.append("session_id = ?")
            values.append(session_id)
        limit = max(1, min(int(limit), 10000))
        values.append(limit)
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM memories
                WHERE {' AND '.join(clauses)}
                ORDER BY updated_at DESC, id
                LIMIT ?
                """,
                values,
            ).fetchall()
            output = [self._decode_memory(dict(row)) for row in rows]
            self._attach_memory_entities(connection, output)
        return output

    def get_memory(
        self,
        memory_id: str,
        *,
        workspace_id: str | None = None,
    ) -> dict[str, Any] | None:
        clauses = ["id = ?"]
        values: list[Any] = [memory_id]
        if workspace_id is not None:
            clauses.append("workspace_id = ?")
            values.append(workspace_id)
        with self.connect() as connection:
            row = connection.execute(
                f"SELECT * FROM memories WHERE {' AND '.join(clauses)}",
                values,
            ).fetchone()
            if row is None:
                return None
            memory = self._decode_memory(dict(row))
            self._attach_memory_entities(connection, [memory])
        return memory

    def set_memory_review_status(
        self,
        memory_id: str,
        *,
        workspace_id: str,
        status: str,
    ) -> dict[str, Any]:
        if status not in {"accepted", "rejected"}:
            raise ValueError("memory review status must be accepted or rejected")
        with self.transaction() as connection:
            row = connection.execute(
                """
                SELECT review_status FROM memories
                WHERE id = ? AND workspace_id = ?
                """,
                (memory_id, workspace_id),
            ).fetchone()
            if row is None:
                raise KeyError(f"unknown memory: {memory_id}")
            if row["review_status"] != "candidate":
                raise ValueError("only candidate memories can be reviewed")
            cursor = connection.execute(
                """
                UPDATE memories SET review_status = ?, updated_at = ?
                WHERE id = ? AND workspace_id = ?
                    AND review_status = 'candidate'
                """,
                (status, utc_now(), memory_id, workspace_id),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("memory changed before review commit")
        memory = self.get_memory(memory_id, workspace_id=workspace_id)
        assert memory is not None
        return memory

    def supersede_memory(
        self,
        memory_id: str,
        *,
        workspace_id: str,
        kind: str,
        title: str,
        content: str,
        embedding: Sequence[float],
        confidence: float,
        salience: float,
        tags: Sequence[str] = (),
        review_status: str = "accepted",
        entities: Sequence[str] = (),
    ) -> dict[str, Any]:
        if review_status not in {"candidate", "accepted"}:
            raise ValueError("replacement memory must be candidate or accepted")
        if not title.strip() or not content.strip():
            raise ValueError("replacement memory title and content are required")
        replacement_id = new_id("mem")
        timestamp = utc_now()
        clean_tags = sorted(
            {
                str(tag).strip().lower()
                for tag in tags
                if str(tag).strip()
            }
        )
        clean_entities = self._clean_entities(entities)
        content_digest = hashlib.sha256(content.strip().encode("utf-8")).hexdigest()
        with self.transaction() as connection:
            source = connection.execute(
                """
                SELECT session_id, source_turn_id, review_status,
                       source_document_id, source_locator_json,
                       source_fragment_index
                FROM memories WHERE id = ? AND workspace_id = ?
                """,
                (memory_id, workspace_id),
            ).fetchone()
            if source is None:
                raise KeyError(f"unknown memory: {memory_id}")
            if source["review_status"] == "superseded":
                raise ValueError("memory has already been superseded")
            prior_locator = json.loads(source["source_locator_json"] or "{}")
            replacement_locator: dict[str, Any] = {
                "classification": "operator-correction",
            }
            if source["source_document_id"]:
                replacement_locator.update(
                    {
                        "derived_from_source_document_id": source[
                            "source_document_id"
                        ],
                        "derived_from_locator": prior_locator,
                    }
                )
            connection.execute(
                """
                INSERT INTO memories(
                    id, workspace_id, session_id, source_turn_id, kind,
                    title, content, confidence, salience, tags_json,
                    embedding_json, review_status, supersedes_id,
                    created_at, updated_at, source_document_id,
                    source_locator_json, source_fragment_index, content_sha256
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?
                )
                """,
                (
                    replacement_id,
                    workspace_id,
                    source["session_id"],
                    source["source_turn_id"],
                    kind.strip(),
                    title.strip(),
                    content.strip(),
                    clamp(confidence),
                    clamp(salience),
                    canonical_json(clean_tags),
                    canonical_json(
                        [round(float(value), 10) for value in embedding]
                    ),
                    review_status,
                    memory_id,
                    timestamp,
                    timestamp,
                    None,
                    canonical_json(replacement_locator),
                    None,
                    content_digest,
                ),
            )
            self._insert_memory_entities(
                connection,
                memory_id=replacement_id,
                workspace_id=workspace_id,
                entities=clean_entities,
            )
            connection.execute(
                """
                UPDATE memories
                SET review_status = 'superseded', updated_at = ?
                WHERE id = ? AND workspace_id = ?
                """,
                (timestamp, memory_id, workspace_id),
            )
        replacement = self.get_memory(
            replacement_id,
            workspace_id=workspace_id,
        )
        assert replacement is not None
        return replacement

    def add_memory_source(
        self,
        *,
        workspace_id: str,
        title: str,
        relative_path: str,
        sha256: str,
        byte_count: int,
        provenance: Mapping[str, Any],
        media_type: str = "text/markdown",
    ) -> tuple[dict[str, Any], bool]:
        """Register one immutable source document, deduplicated by content."""

        clean_title = " ".join(title.split())
        clean_hash = sha256.strip().lower()
        if not clean_title or not relative_path.strip():
            raise ValueError("memory source title and path are required")
        if len(clean_hash) != 64 or any(
            character not in "0123456789abcdef" for character in clean_hash
        ):
            raise ValueError("memory source SHA-256 is invalid")
        if int(byte_count) < 0:
            raise ValueError("memory source byte count cannot be negative")
        timestamp = utc_now()
        source_id = new_id("source")
        created = False
        with self.transaction() as connection:
            row = connection.execute(
                """
                SELECT * FROM memory_sources
                WHERE workspace_id = ? AND sha256 = ?
                """,
                (workspace_id, clean_hash),
            ).fetchone()
            if row is None:
                connection.execute(
                    """
                    INSERT INTO memory_sources(
                        id, workspace_id, title, media_type, relative_path,
                        sha256, byte_count, provenance_json, state,
                        supersedes_id, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'quarantined', NULL, ?, ?)
                    """,
                    (
                        source_id,
                        workspace_id,
                        clean_title,
                        media_type.strip().lower(),
                        relative_path.strip(),
                        clean_hash,
                        int(byte_count),
                        canonical_json(dict(provenance)),
                        timestamp,
                        timestamp,
                    ),
                )
                created = True
            else:
                source_id = str(row["id"])
        source = self.get_memory_source(source_id, workspace_id=workspace_id)
        assert source is not None
        return source, created

    def get_memory_source(
        self,
        source_id: str,
        *,
        workspace_id: str | None = None,
    ) -> dict[str, Any] | None:
        clauses = ["id = ?"]
        values: list[Any] = [source_id]
        if workspace_id is not None:
            clauses.append("workspace_id = ?")
            values.append(workspace_id)
        with self.connect() as connection:
            row = connection.execute(
                f"SELECT * FROM memory_sources WHERE {' AND '.join(clauses)}",
                values,
            ).fetchone()
        return self._decode_memory_source(dict(row)) if row else None

    def list_memory_sources(
        self,
        workspace_id: str,
        *,
        states: Sequence[str] | None = None,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        clauses = ["workspace_id = ?"]
        values: list[Any] = [workspace_id]
        if states:
            placeholders = ",".join("?" for _ in states)
            clauses.append(f"state IN ({placeholders})")
            values.extend(states)
        values.append(max(1, min(int(limit), 10_000)))
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM memory_sources
                WHERE {' AND '.join(clauses)}
                ORDER BY updated_at DESC, id
                LIMIT ?
                """,
                values,
            ).fetchall()
        return [self._decode_memory_source(dict(row)) for row in rows]

    def set_memory_source_state(
        self,
        source_id: str,
        *,
        workspace_id: str,
        state: str,
    ) -> dict[str, Any]:
        allowed = {
            "quarantined",
            "indexed",
            "rejected",
            "superseded",
            "missing",
            "tampered",
        }
        if state not in allowed:
            raise ValueError("invalid memory source state")
        with self.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE memory_sources SET state = ?, updated_at = ?
                WHERE id = ? AND workspace_id = ?
                """,
                (state, utc_now(), source_id, workspace_id),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"unknown memory source: {source_id}")
        source = self.get_memory_source(source_id, workspace_id=workspace_id)
        assert source is not None
        return source

    def list_memories_for_source(
        self,
        source_id: str,
        *,
        workspace_id: str,
        limit: int = 10_000,
    ) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM memories
                WHERE source_document_id = ? AND workspace_id = ?
                ORDER BY source_fragment_index, created_at, id
                LIMIT ?
                """,
                (source_id, workspace_id, max(1, min(int(limit), 10_000))),
            ).fetchall()
            output = [self._decode_memory(dict(row)) for row in rows]
            self._attach_memory_entities(connection, output)
        return output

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

    def add_curiosity_item(
        self,
        *,
        workspace_id: str,
        question: str,
        rationale: str = "",
        session_id: str | None = None,
        source_turn_id: str | None = None,
    ) -> str:
        clean_question = question.strip()
        if not clean_question:
            raise ValueError("curiosity question cannot be empty")
        if len(clean_question) > 4_000 or len(rationale) > 10_000:
            raise ValueError("curiosity item exceeds its size limit")
        item_id = new_id("curiosity")
        timestamp = utc_now()
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO curiosity_items(
                    id, workspace_id, session_id, source_turn_id,
                    question, rationale, status, answer_summary,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'open', '', ?, ?)
                """,
                (
                    item_id,
                    workspace_id,
                    session_id,
                    source_turn_id,
                    clean_question,
                    rationale.strip(),
                    timestamp,
                    timestamp,
                ),
            )
        return item_id

    def list_curiosity_items(
        self,
        workspace_id: str,
        *,
        statuses: Sequence[str] = ("open", "researching"),
        session_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        allowed = {"open", "researching", "answered", "archived"}
        if any(status not in allowed for status in statuses):
            raise ValueError("unsupported curiosity status")
        clauses = ["workspace_id = ?"]
        values: list[Any] = [workspace_id]
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            clauses.append(f"status IN ({placeholders})")
            values.extend(statuses)
        if session_id is not None:
            clauses.append("session_id = ?")
            values.append(session_id)
        values.append(max(1, min(int(limit), 1000)))
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM curiosity_items
                WHERE {' AND '.join(clauses)}
                ORDER BY updated_at DESC, id
                LIMIT ?
                """,
                values,
            ).fetchall()
        return [dict(row) for row in rows]

    def set_curiosity_status(
        self,
        item_id: str,
        *,
        workspace_id: str,
        status: str,
        answer_summary: str = "",
    ) -> dict[str, Any]:
        if status not in {"open", "researching", "answered", "archived"}:
            raise ValueError("unsupported curiosity status")
        if len(answer_summary) > 10_000:
            raise ValueError("curiosity answer exceeds 10000 characters")
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE curiosity_items
                SET status = ?, answer_summary = ?, updated_at = ?
                WHERE id = ? AND workspace_id = ?
                """,
                (
                    status,
                    answer_summary.strip(),
                    utc_now(),
                    item_id,
                    workspace_id,
                ),
            )
            if cursor.rowcount != 1:
                raise KeyError(f"unknown curiosity item: {item_id}")
            row = connection.execute(
                "SELECT * FROM curiosity_items WHERE id = ?",
                (item_id,),
            ).fetchone()
        assert row is not None
        return dict(row)

    def add_emotion_signal(
        self,
        *,
        workspace_id: str,
        label: str,
        description: str,
        intensity: float,
        session_id: str | None = None,
        source_turn_id: str | None = None,
    ) -> str:
        clean_label = label.strip().lower()
        if not clean_label or len(clean_label) > 100:
            raise ValueError("emotion label is required and must be at most 100 characters")
        if not description.strip() or len(description) > 2_000:
            raise ValueError(
                "emotion description is required and must be at most 2000 characters"
            )
        signal_id = new_id("emotion")
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO emotion_signals(
                    id, workspace_id, session_id, source_turn_id,
                    label, description, intensity, detected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    signal_id,
                    workspace_id,
                    session_id,
                    source_turn_id,
                    clean_label,
                    description.strip(),
                    clamp(intensity),
                    utc_now(),
                ),
            )
        return signal_id

    def list_emotion_signals(
        self,
        workspace_id: str,
        *,
        session_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses = ["workspace_id = ?"]
        values: list[Any] = [workspace_id]
        if session_id is not None:
            clauses.append("session_id = ?")
            values.append(session_id)
        values.append(max(1, min(int(limit), 1000)))
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM emotion_signals
                WHERE {' AND '.join(clauses)}
                ORDER BY detected_at DESC, id
                LIMIT ?
                """,
                values,
            ).fetchall()
        return [dict(row) for row in rows]

    def add_consent_record(
        self,
        *,
        workspace_id: str,
        category: str,
        decision: str,
        scope: Mapping[str, Any],
        session_id: str | None = None,
        request_hash: str | None = None,
        expires_at: str | None = None,
        _connection: sqlite3.Connection | None = None,
    ) -> str:
        if decision not in {"allow", "deny", "revoke"}:
            raise ValueError("consent decision must be allow, deny, or revoke")
        clean_category = category.strip()
        if not clean_category or len(clean_category) > 200:
            raise ValueError("consent category is required and must be at most 200 characters")
        record_id = new_id("consent")
        values = (
            record_id,
            workspace_id,
            session_id,
            clean_category,
            decision,
            canonical_json(redact_secrets(dict(scope))),
            request_hash,
            utc_now(),
            expires_at,
        )

        def insert(connection: sqlite3.Connection) -> None:
            connection.execute(
                """
                INSERT INTO consent_records(
                    id, workspace_id, session_id, category, decision,
                    scope_json, request_hash, created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                values,
            )
        if _connection is None:
            with self.connect() as connection:
                insert(connection)
        else:
            insert(_connection)
        return record_id

    def list_consent_records(
        self,
        workspace_id: str,
        *,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM consent_records
                WHERE workspace_id = ?
                ORDER BY created_at DESC, id
                LIMIT ?
                """,
                (workspace_id, max(1, min(int(limit), 1000))),
            ).fetchall()
        output: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["scope"] = json.loads(item.pop("scope_json"))
            output.append(item)
        return output

    def add_care_record(
        self,
        *,
        workspace_id: str,
        record_type: str,
        title: str,
        details: str = "",
        severity: str = "info",
        impact_score: float = 0.0,
        review_status: str = "candidate",
        created_by: str,
        session_id: str | None = None,
        source_turn_id: str | None = None,
    ) -> str:
        if record_type not in {"welfare", "harm", "care"}:
            raise ValueError("care record type must be welfare, harm, or care")
        if severity not in {"info", "low", "medium", "high", "critical"}:
            raise ValueError("unsupported care record severity")
        if review_status not in {"candidate", "accepted", "rejected"}:
            raise ValueError("unsupported care record review status")
        clean_title = title.strip()
        if not clean_title or len(clean_title) > 500:
            raise ValueError("care record title is required and must be at most 500 characters")
        if len(details) > 20_000:
            raise ValueError("care record details exceed 20000 characters")
        record_id = new_id("care")
        timestamp = utc_now()
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO care_records(
                    id, workspace_id, session_id, source_turn_id,
                    record_type, title, details, severity, impact_score,
                    review_status, resolved, created_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """,
                (
                    record_id,
                    workspace_id,
                    session_id,
                    source_turn_id,
                    record_type,
                    clean_title,
                    details.strip(),
                    severity,
                    clamp(impact_score),
                    review_status,
                    created_by.strip() or "local-operator",
                    timestamp,
                    timestamp,
                ),
            )
        return record_id

    def list_care_records(
        self,
        workspace_id: str,
        *,
        record_types: Sequence[str] = ("welfare", "harm", "care"),
        review_states: Sequence[str] = ("accepted",),
        session_id: str | None = None,
        unresolved_only: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        allowed_types = {"welfare", "harm", "care"}
        allowed_states = {"candidate", "accepted", "rejected"}
        if any(item not in allowed_types for item in record_types):
            raise ValueError("unsupported care record type")
        if any(item not in allowed_states for item in review_states):
            raise ValueError("unsupported care record review state")
        clauses = ["workspace_id = ?"]
        values: list[Any] = [workspace_id]
        if record_types:
            placeholders = ",".join("?" for _ in record_types)
            clauses.append(f"record_type IN ({placeholders})")
            values.extend(record_types)
        if review_states:
            placeholders = ",".join("?" for _ in review_states)
            clauses.append(f"review_status IN ({placeholders})")
            values.extend(review_states)
        if session_id is not None:
            clauses.append("session_id = ?")
            values.append(session_id)
        if unresolved_only:
            clauses.append("resolved = 0")
        values.append(max(1, min(int(limit), 1000)))
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM care_records
                WHERE {' AND '.join(clauses)}
                ORDER BY updated_at DESC, id
                LIMIT ?
                """,
                values,
            ).fetchall()
        return [dict(row) for row in rows]

    def get_care_record(
        self,
        record_id: str,
        *,
        workspace_id: str,
    ) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM care_records
                WHERE id = ? AND workspace_id = ?
                """,
                (record_id, workspace_id),
            ).fetchone()
        return dict(row) if row else None

    def review_care_record(
        self,
        record_id: str,
        *,
        workspace_id: str,
        decision: str,
    ) -> dict[str, Any]:
        if decision not in {"accepted", "rejected"}:
            raise ValueError("care review decision must be accepted or rejected")
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE care_records SET review_status = ?, updated_at = ?
                WHERE id = ? AND workspace_id = ? AND review_status = 'candidate'
                """,
                (decision, utc_now(), record_id, workspace_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("care record is missing or no longer a candidate")
            row = connection.execute(
                "SELECT * FROM care_records WHERE id = ?",
                (record_id,),
            ).fetchone()
        assert row is not None
        return dict(row)

    def resolve_care_record(
        self,
        record_id: str,
        *,
        workspace_id: str,
        resolved: bool = True,
    ) -> dict[str, Any]:
        timestamp = utc_now()
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE care_records
                SET resolved = ?, resolved_at = ?, updated_at = ?
                WHERE id = ? AND workspace_id = ? AND review_status = 'accepted'
                """,
                (
                    int(bool(resolved)),
                    timestamp if resolved else None,
                    timestamp,
                    record_id,
                    workspace_id,
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError("only an accepted care record can change resolution")
            row = connection.execute(
                "SELECT * FROM care_records WHERE id = ?",
                (record_id,),
            ).fetchone()
        assert row is not None
        return dict(row)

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
                "memory_sources": (
                    "SELECT COUNT(*) AS count FROM memory_sources "
                    "WHERE workspace_id = ?"
                ),
                "profile_facts": (
                    "SELECT COUNT(*) AS count FROM profile_facts "
                    "WHERE workspace_id = ? AND state = 'active'"
                ),
                "events": "SELECT COUNT(*) AS count FROM runtime_events WHERE workspace_id = ?",
                "goals": "SELECT COUNT(*) AS count FROM goals WHERE workspace_id = ?",
                "goal_tasks": (
                    "SELECT COUNT(*) AS count FROM goal_tasks "
                    "WHERE workspace_id = ?"
                ),
                "open_curiosity": (
                    "SELECT COUNT(*) AS count FROM curiosity_items "
                    "WHERE workspace_id = ? AND status IN ('open', 'researching')"
                ),
                "emotion_signals": (
                    "SELECT COUNT(*) AS count FROM emotion_signals "
                    "WHERE workspace_id = ?"
                ),
                "consent_records": (
                    "SELECT COUNT(*) AS count FROM consent_records "
                    "WHERE workspace_id = ?"
                ),
                "open_care_records": (
                    "SELECT COUNT(*) AS count FROM care_records "
                    "WHERE workspace_id = ? AND review_status = 'accepted' "
                    "AND resolved = 0 AND record_type IN ('welfare', 'harm')"
                ),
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
        locator = item.pop("source_locator_json", "{}")
        item["source_locator"] = json.loads(locator or "{}")
        item.setdefault("entities", [])
        return item

    @staticmethod
    def _decode_memory_source(item: dict[str, Any]) -> dict[str, Any]:
        item["provenance"] = json.loads(item.pop("provenance_json"))
        return item

    @staticmethod
    def _clean_entities(entities: Sequence[str]) -> list[tuple[str, str]]:
        output: dict[str, str] = {}
        for value in entities:
            display = " ".join(str(value).split())[:200]
            normalized = display.casefold()
            if len(normalized) < 2:
                continue
            output.setdefault(normalized, display)
        return sorted(
            ((display, normalized) for normalized, display in output.items()),
            key=lambda item: item[1],
        )

    @staticmethod
    def _insert_memory_entities(
        connection: sqlite3.Connection,
        *,
        memory_id: str,
        workspace_id: str,
        entities: Sequence[tuple[str, str]],
    ) -> None:
        connection.executemany(
            """
            INSERT OR IGNORE INTO memory_entities(
                memory_id, workspace_id, display_name, normalized_name
            ) VALUES (?, ?, ?, ?)
            """,
            (
                (memory_id, workspace_id, display, normalized)
                for display, normalized in entities
            ),
        )

    @staticmethod
    def _attach_memory_entities(
        connection: sqlite3.Connection,
        memories: list[dict[str, Any]],
    ) -> None:
        if not memories:
            return
        by_id = {str(memory["id"]): memory for memory in memories}
        identifiers = list(by_id)
        for start in range(0, len(identifiers), 500):
            batch = identifiers[start : start + 500]
            placeholders = ",".join("?" for _ in batch)
            rows = connection.execute(
                f"""
                SELECT memory_id, display_name FROM memory_entities
                WHERE memory_id IN ({placeholders})
                ORDER BY normalized_name
                """,
                batch,
            ).fetchall()
            for row in rows:
                by_id[str(row["memory_id"])]["entities"].append(
                    str(row["display_name"])
                )
