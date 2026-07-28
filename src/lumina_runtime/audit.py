"""Tamper-evident audit chain for state-changing operations."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .db import Database
from .utils import canonical_json, new_id, redact_secrets, sha256_text, utc_now


@dataclass(frozen=True, slots=True)
class AuditVerification:
    valid: bool
    checked_events: int
    first_invalid_sequence: int | None = None
    reason: str = "ok"


class AuditChain:
    GENESIS_HASH = "0" * 64

    def __init__(self, database: Database):
        self.database = database

    def append(
        self,
        *,
        event_type: str,
        actor: str,
        payload: dict[str, Any],
        workspace_id: str | None = None,
        session_id: str | None = None,
    ) -> str:
        event_id = new_id("audit")
        created_at = utc_now()
        clean_payload = redact_secrets(payload)
        with self.database.transaction() as connection:
            previous = connection.execute(
                "SELECT event_hash FROM audit_events "
                "ORDER BY sequence_number DESC LIMIT 1"
            ).fetchone()
            previous_hash = (
                str(previous["event_hash"]) if previous else self.GENESIS_HASH
            )
            event_hash = self._hash_record(
                event_id=event_id,
                workspace_id=workspace_id,
                session_id=session_id,
                event_type=event_type,
                actor=actor,
                payload=clean_payload,
                previous_hash=previous_hash,
                created_at=created_at,
            )
            connection.execute(
                """
                INSERT INTO audit_events(
                    id, workspace_id, session_id, event_type, actor,
                    payload_json, previous_hash, event_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    workspace_id,
                    session_id,
                    event_type,
                    actor,
                    canonical_json(clean_payload),
                    previous_hash,
                    event_hash,
                    created_at,
                ),
            )
        return event_id

    def verify(self) -> AuditVerification:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM audit_events ORDER BY sequence_number"
            ).fetchall()
        previous_hash = self.GENESIS_HASH
        for row in rows:
            sequence = int(row["sequence_number"])
            if row["previous_hash"] != previous_hash:
                return AuditVerification(
                    False,
                    sequence - 1,
                    sequence,
                    "previous hash does not match chain head",
                )
            try:
                payload = json.loads(row["payload_json"])
            except json.JSONDecodeError:
                return AuditVerification(
                    False,
                    sequence - 1,
                    sequence,
                    "payload is not valid JSON",
                )
            expected = self._hash_record(
                event_id=row["id"],
                workspace_id=row["workspace_id"],
                session_id=row["session_id"],
                event_type=row["event_type"],
                actor=row["actor"],
                payload=payload,
                previous_hash=row["previous_hash"],
                created_at=row["created_at"],
            )
            if row["event_hash"] != expected:
                return AuditVerification(
                    False,
                    sequence - 1,
                    sequence,
                    "event hash mismatch",
                )
            previous_hash = row["event_hash"]
        return AuditVerification(True, len(rows))

    def list_events(self, limit: int = 100) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 1000))
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM audit_events "
                "ORDER BY sequence_number DESC LIMIT ?",
                (limit,),
            ).fetchall()
        output: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["payload"] = json.loads(item.pop("payload_json"))
            output.append(item)
        return output

    @staticmethod
    def _hash_record(
        *,
        event_id: str,
        workspace_id: str | None,
        session_id: str | None,
        event_type: str,
        actor: str,
        payload: dict[str, Any],
        previous_hash: str,
        created_at: str,
    ) -> str:
        return sha256_text(
            canonical_json(
                {
                    "id": event_id,
                    "workspace_id": workspace_id,
                    "session_id": session_id,
                    "event_type": event_type,
                    "actor": actor,
                    "payload": payload,
                    "previous_hash": previous_hash,
                    "created_at": created_at,
                }
            )
        )
