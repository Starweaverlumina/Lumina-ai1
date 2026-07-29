"""Bounded associative learning inspired by the Adaptive Neural Guardian."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from typing import Any

from .audit import AuditChain
from .db import Database
from .memory import HashingEmbedder
from .neural import AssociativeNeuralCore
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
    vector_score: float
    neural_score: float
    score: float
    created_at: str


@dataclass(frozen=True, slots=True)
class GuardianLearnResult:
    interaction_id: str
    checkpoint_id: str
    namespace: str
    example_count: int
    learning_loss: float
    neural_loss_before: float
    neural_loss_after: float
    neural_fingerprint: str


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
        self._learning_lock = threading.RLock()

    def learn_interaction(
        self,
        *,
        workspace_id: str,
        namespace: str,
        user_input: str,
        assistant_response: str,
        quality: float = 0.5,
    ) -> GuardianLearnResult:
        with self._learning_lock:
            return self._learn_interaction(
                workspace_id=workspace_id,
                namespace=namespace,
                user_input=user_input,
                assistant_response=assistant_response,
                quality=quality,
            )

    def _learn_interaction(
        self,
        *,
        workspace_id: str,
        namespace: str,
        user_input: str,
        assistant_response: str,
        quality: float,
    ) -> GuardianLearnResult:
        namespace = self._namespace(namespace)
        if not user_input.strip() or not assistant_response.strip():
            raise ValueError("Guardian learning requires non-empty input and response")
        quality = clamp(quality)
        vector = self.embedder.encode(f"{user_input}\n{assistant_response}")
        neural_core = self._load_neural_core(workspace_id, namespace)
        if neural_core is None:
            neural_core = AssociativeNeuralCore(
                dimensions=self.embedder.dimensions,
                seed=f"lumina-guardian:{workspace_id}:{namespace}",
            )
        neural_result = neural_core.train(vector, quality=quality)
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
        state = self._state(
            workspace_id,
            namespace,
            neural_core=neural_core,
        )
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
                "neural_loss_before": neural_result.loss_before,
                "neural_loss_after": neural_result.loss_after,
                "neural_fingerprint": neural_core.fingerprint(),
            },
        )
        return GuardianLearnResult(
            interaction_id=interaction_id,
            checkpoint_id=checkpoint_id,
            namespace=namespace,
            example_count=state["example_count"],
            learning_loss=learning_loss,
            neural_loss_before=neural_result.loss_before,
            neural_loss_after=neural_result.loss_after,
            neural_fingerprint=neural_core.fingerprint(),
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
        neural_core = self._load_neural_core(workspace_id, namespace)
        query_neural = neural_core.encode(vector) if neural_core else None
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
            neural_similarity = 0.0
            if neural_core is not None and query_neural is not None:
                neural_similarity = max(
                    0.0,
                    cosine_similarity(
                        query_neural,
                        neural_core.encode(learned),
                    ),
                )
                score = (
                    0.65 * similarity
                    + 0.20 * neural_similarity
                    + 0.15 * float(row["quality"])
                )
            else:
                score = 0.85 * similarity + 0.15 * float(row["quality"])
            recalls.append(
                GuardianRecall(
                    interaction_id=row["id"],
                    input_text=row["input_text"],
                    response_text=row["response_text"],
                    quality=float(row["quality"]),
                    vector_score=similarity,
                    neural_score=neural_similarity,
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
        neural_core = self._load_neural_core(workspace_id, namespace)
        return {
            "namespace": namespace,
            "interaction_count": count,
            "active_checkpoint": checkpoint["id"] if checkpoint else None,
            "checkpoint_valid": self.verify_checkpoint(checkpoint["id"])
            if checkpoint
            else None,
            "dimensions": self.embedder.dimensions,
            "neural_core": (
                {
                    "network_type": "tied-tanh-autoencoder",
                    "input_dimensions": neural_core.dimensions,
                    "hidden_dimensions": neural_core.hidden_dimensions,
                    "training_steps": neural_core.training_steps,
                    "last_loss": neural_core.last_loss,
                    "fingerprint": neural_core.fingerprint(),
                }
                if neural_core is not None
                else {
                    "network_type": "tied-tanh-autoencoder",
                    "input_dimensions": self.embedder.dimensions,
                    "hidden_dimensions": min(
                        16,
                        max(4, self.embedder.dimensions // 4),
                    ),
                    "training_steps": 0,
                    "last_loss": None,
                    "fingerprint": None,
                }
            ),
        }

    def verify_checkpoint(self, checkpoint_id: str) -> bool:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT state_json, state_hash FROM guardian_checkpoints WHERE id = ?",
                (checkpoint_id,),
            ).fetchone()
        return bool(row) and sha256_text(row["state_json"]) == row["state_hash"]

    def _state(
        self,
        workspace_id: str,
        namespace: str,
        *,
        neural_core: AssociativeNeuralCore,
    ) -> dict[str, Any]:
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
            "schema_version": 2,
            "namespace": namespace,
            "dimensions": dimension,
            "example_count": len(rows),
            "centroid": weighted,
            "neural_core": neural_core.export_state(),
        }

    def _latest_state(
        self,
        workspace_id: str,
        namespace: str,
    ) -> dict[str, Any] | None:
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT state_json, state_hash FROM guardian_checkpoints
                WHERE workspace_id = ? AND namespace = ?
                ORDER BY created_at DESC, id DESC LIMIT 1
                """,
                (workspace_id, namespace),
            ).fetchone()
        if row is None or sha256_text(row["state_json"]) != row["state_hash"]:
            return None
        try:
            state = json.loads(row["state_json"])
        except json.JSONDecodeError:
            return None
        return state if isinstance(state, dict) else None

    def _load_neural_core(
        self,
        workspace_id: str,
        namespace: str,
    ) -> AssociativeNeuralCore | None:
        state = self._latest_state(workspace_id, namespace)
        neural_state = state.get("neural_core") if state else None
        if not isinstance(neural_state, dict):
            return None
        try:
            core = AssociativeNeuralCore.from_state(neural_state)
        except (TypeError, ValueError):
            return None
        if core.dimensions != self.embedder.dimensions:
            return None
        if (
            len(core.weights) != core.hidden_dimensions
            or len(core.hidden_bias) != core.hidden_dimensions
        ):
            return None
        return core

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
