"""Bounded associative learning inspired by the Adaptive Neural Guardian."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .audit import AuditChain
from .db import Database
from .memory import HashingEmbedder
from .utils import (
    canonical_json,
    clamp,
    cosine_similarity,
    new_id,
    sha256_text,
    utc_now,
)


@dataclass(frozen=True, slots=True)
class GuardianRecall:
    interaction_id: str
    input_text: str
    response_text: str
    quality: float
    score: float
    created_at: str


@dataclass(frozen=True, slots=True)
class GuardianLearnResult:
    interaction_id: str
    checkpoint_id: str
    namespace: str
    example_count: int
    learning_loss: float


class GuardianService:
    """Explicitly trained external memory; never modifies the language model."""

    def __init__(
        self,
        database: Database,
        audit: AuditChain,
        *,
        dimensions: int = 256,
    ):
        self.database = database
        self.audit = audit
        self.embedder = HashingEmbedder(dimensions=dimensions)

    def learn_interaction(
        self,
        *,
        workspace_id: str,
        namespace: str,
        user_input: str,
        assistant_response: str,
        quality: float = 0.5,
    ) -> GuardianLearnResult:
        namespace = self._namespace(namespace)
        if not user_input.strip() or not assistant_response.strip():
            raise ValueError("Guardian learning requires non-empty input and response")
        quality = clamp(quality)
        vector = self.embedder.encode(f"{user_input}\n{assistant_response}")
        interaction_id = new_id("gex")
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO guardian_examples(
                    id, workspace_id, namespace, input_text, response_text,
                    quality, vector_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    interaction_id,
                    workspace_id,
                    namespace,
                    user_input,
                    assistant_response,
                    quality,
                    canonical_json(vector),
                    utc_now(),
                ),
            )
        state = self._state(workspace_id, namespace)
        checkpoint_id = self._checkpoint(workspace_id, namespace, state)
        centroid = state["centroid"]
        learning_loss = 1.0 - max(0.0, cosine_similarity(vector, centroid))
        self.audit.append(
            event_type="guardian_learned_interaction",
            actor="guardian",
            workspace_id=workspace_id,
            payload={
                "namespace": namespace,
                "interaction_id": interaction_id,
                "checkpoint_id": checkpoint_id,
                "quality": quality,
                "learning_loss": learning_loss,
            },
        )
        return GuardianLearnResult(
            interaction_id=interaction_id,
            checkpoint_id=checkpoint_id,
            namespace=namespace,
            example_count=state["example_count"],
            learning_loss=learning_loss,
        )

    def recall(
        self,
        *,
        workspace_id: str,
        namespace: str,
        query: str,
        limit: int = 5,
    ) -> list[GuardianRecall]:
        namespace = self._namespace(namespace)
        vector = self.embedder.encode(query)
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM guardian_examples
                WHERE workspace_id = ? AND namespace = ?
                ORDER BY created_at DESC
                LIMIT 5000
                """,
                (workspace_id, namespace),
            ).fetchall()
        recalls: list[GuardianRecall] = []
        for row in rows:
            learned = json.loads(row["vector_json"])
            similarity = max(0.0, cosine_similarity(vector, learned))
            score = 0.85 * similarity + 0.15 * float(row["quality"])
            recalls.append(
                GuardianRecall(
                    interaction_id=row["id"],
                    input_text=row["input_text"],
                    response_text=row["response_text"],
                    quality=float(row["quality"]),
                    score=score,
                    created_at=row["created_at"],
                )
            )
        recalls.sort(key=lambda item: (-item.score, item.interaction_id))
        return recalls[: max(1, min(int(limit), 50))]

    def status(self, workspace_id: str, namespace: str) -> dict[str, Any]:
        namespace = self._namespace(namespace)
        with self.database.connect() as connection:
            count = int(
                connection.execute(
                    """
                    SELECT COUNT(*) AS count FROM guardian_examples
                    WHERE workspace_id = ? AND namespace = ?
                    """,
                    (workspace_id, namespace),
                ).fetchone()["count"]
            )
            checkpoint = connection.execute(
                """
                SELECT * FROM guardian_checkpoints
                WHERE workspace_id = ? AND namespace = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (workspace_id, namespace),
            ).fetchone()
        return {
            "namespace": namespace,
            "interaction_count": count,
            "active_checkpoint": checkpoint["id"] if checkpoint else None,
            "checkpoint_valid": self.verify_checkpoint(checkpoint["id"])
            if checkpoint
            else None,
            "dimensions": self.embedder.dimensions,
        }

    def verify_checkpoint(self, checkpoint_id: str) -> bool:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT state_json, state_hash FROM guardian_checkpoints WHERE id = ?",
                (checkpoint_id,),
            ).fetchone()
        return bool(row) and sha256_text(row["state_json"]) == row["state_hash"]

    def _state(self, workspace_id: str, namespace: str) -> dict[str, Any]:
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT quality, vector_json FROM guardian_examples
                WHERE workspace_id = ? AND namespace = ?
                ORDER BY created_at, id
                """,
                (workspace_id, namespace),
            ).fetchall()
        dimension = self.embedder.dimensions
        weighted = [0.0] * dimension
        total_weight = 0.0
        for row in rows:
            vector = json.loads(row["vector_json"])
            weight = 0.25 + 0.75 * float(row["quality"])
            total_weight += weight
            for index, value in enumerate(vector):
                weighted[index] += weight * float(value)
        if total_weight:
            weighted = [value / total_weight for value in weighted]
        return {
            "schema_version": 1,
            "namespace": namespace,
            "dimensions": dimension,
            "example_count": len(rows),
            "centroid": weighted,
        }

    def _checkpoint(
        self,
        workspace_id: str,
        namespace: str,
        state: dict[str, Any],
    ) -> str:
        checkpoint_id = new_id("gcp")
        state_json = canonical_json(state)
        with self.database.connect() as connection:
            parent = connection.execute(
                """
                SELECT id FROM guardian_checkpoints
                WHERE workspace_id = ? AND namespace = ?
                ORDER BY created_at DESC LIMIT 1
                """,
                (workspace_id, namespace),
            ).fetchone()
            connection.execute(
                """
                INSERT INTO guardian_checkpoints(
                    id, workspace_id, namespace, state_json, state_hash,
                    parent_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    checkpoint_id,
                    workspace_id,
                    namespace,
                    state_json,
                    sha256_text(state_json),
                    parent["id"] if parent else None,
                    utc_now(),
                ),
            )
        return checkpoint_id

    @staticmethod
    def _namespace(value: str) -> str:
        clean = "-".join(value.lower().strip().split())
        if not clean or len(clean) > 64:
            raise ValueError("Guardian namespace must contain 1 to 64 characters")
        if any(character not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for character in clean):
            raise ValueError("Guardian namespace contains unsupported characters")
        return clean
