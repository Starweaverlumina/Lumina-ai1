"""Bounded associative learning inspired by the Adaptive Neural Guardian."""

from __future__ import annotations

import json
import math
import threading
from dataclasses import dataclass
from typing import Any

from .approval import ApprovalProposal, ApprovalService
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

_UNSET = object()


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
        approvals: ApprovalService | None = None,
    ):
        self.database = database
        self.audit = audit
        self.approvals = approvals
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
        base_checkpoint = self._active_checkpoint(workspace_id, namespace)
        base_id = base_checkpoint["id"] if base_checkpoint else None
        neural_core = self._core_from_checkpoint(base_checkpoint)
        if neural_core is None:
            neural_core = AssociativeNeuralCore(
                dimensions=self.embedder.dimensions,
                seed=f"lumina-guardian:{workspace_id}:{namespace}",
            )
        neural_result = neural_core.train(vector, quality=quality)
        interaction_id = new_id("gex")
        timestamp = utc_now()
        with self.database.transaction() as connection:
            current = self._active_checkpoint_with_connection(
                connection,
                workspace_id,
                namespace,
            )
            current_id = current["id"] if current else None
            if current_id != base_id:
                raise RuntimeError(
                    "Guardian state changed during reviewed learning; retry"
                )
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
                    timestamp,
                ),
            )
            rows = connection.execute(
                """
                SELECT quality, vector_json FROM guardian_examples
                WHERE workspace_id = ? AND namespace = ?
                ORDER BY created_at, id
                """,
                (workspace_id, namespace),
            ).fetchall()
            state = self._state_from_rows(
                namespace,
                rows,
                neural_core=neural_core,
            )
            checkpoint_id = self._insert_checkpoint(
                connection,
                workspace_id,
                namespace,
                state,
                parent_id=base_id,
                timestamp=timestamp,
            )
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
        checkpoint = self._active_checkpoint(workspace_id, namespace)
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

    def list_checkpoints(
        self,
        workspace_id: str,
        namespace: str,
        *,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        namespace = self._namespace(namespace)
        active = self._active_checkpoint(workspace_id, namespace)
        active_id = active["id"] if active else None
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT id, namespace, state_hash, parent_id, created_at
                FROM guardian_checkpoints
                WHERE workspace_id = ? AND namespace = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (
                    workspace_id,
                    namespace,
                    max(1, min(int(limit), 1000)),
                ),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "namespace": row["namespace"],
                "state_hash": row["state_hash"],
                "parent_id": row["parent_id"],
                "created_at": row["created_at"],
                "active": row["id"] == active_id,
                "valid": self.verify_checkpoint(row["id"]),
            }
            for row in rows
        ]

    def propose_architecture_change(
        self,
        *,
        workspace_id: str,
        namespace: str,
        hidden_dimensions: int,
        reason: str,
        actor: str = "christopher-local",
        session_id: str | None = None,
        epochs_per_example: int = 6,
        ttl_seconds: int = 600,
    ) -> ApprovalProposal:
        approvals = self._approval_service()
        namespace = self._namespace(namespace)
        hidden_dimensions = int(hidden_dimensions)
        if (
            hidden_dimensions < 2
            or hidden_dimensions > 128
            or hidden_dimensions >= self.embedder.dimensions
        ):
            raise ValueError(
                "hidden dimensions must be between 2 and 128 and smaller "
                "than the input dimensions"
            )
        epochs_per_example = max(1, min(int(epochs_per_example), 24))
        clean_reason = " ".join(reason.strip().split())
        if not clean_reason:
            raise ValueError("architecture change reason is required")
        if len(clean_reason) > 1000:
            raise ValueError("architecture change reason is too long")
        active = self._active_checkpoint(workspace_id, namespace)
        return approvals.propose(
            workspace_id=workspace_id,
            session_id=session_id,
            actor=actor,
            tool_name="guardian_architecture_change",
            tool_version="1",
            arguments={
                "namespace": namespace,
                "hidden_dimensions": hidden_dimensions,
                "epochs_per_example": epochs_per_example,
                "reason": clean_reason,
                "base_checkpoint": active["id"] if active else None,
            },
            target=f"guardian:{namespace}",
            constraints={
                "input_dimensions": self.embedder.dimensions,
                "hidden_dimensions_min": 2,
                "hidden_dimensions_max": min(
                    128,
                    self.embedder.dimensions - 1,
                ),
                "automatic_application": False,
            },
            expected_precondition={
                "active_checkpoint": active["id"] if active else None,
            },
            rollback={
                "checkpoint_id": active["id"] if active else None,
            },
            ttl_seconds=ttl_seconds,
        )

    def prepare_rollback(
        self,
        *,
        workspace_id: str,
        namespace: str,
        checkpoint_id: str,
        reason: str,
        actor: str = "christopher-local",
        session_id: str | None = None,
        ttl_seconds: int = 600,
    ) -> ApprovalProposal:
        approvals = self._approval_service()
        namespace = self._namespace(namespace)
        target = self._checkpoint_row(
            checkpoint_id,
            workspace_id=workspace_id,
            namespace=namespace,
        )
        if target is None or not self.verify_checkpoint(checkpoint_id):
            raise ValueError("rollback checkpoint is missing or invalid")
        active = self._active_checkpoint(workspace_id, namespace)
        active_id = active["id"] if active else None
        if checkpoint_id == active_id:
            raise ValueError("rollback target is already active")
        clean_reason = " ".join(reason.strip().split())
        if not clean_reason:
            raise ValueError("rollback reason is required")
        if len(clean_reason) > 1000:
            raise ValueError("rollback reason is too long")
        return approvals.propose(
            workspace_id=workspace_id,
            session_id=session_id,
            actor=actor,
            tool_name="guardian_rollback",
            tool_version="1",
            arguments={
                "namespace": namespace,
                "target_checkpoint": checkpoint_id,
                "base_checkpoint": active_id,
                "reason": clean_reason,
            },
            target=f"guardian:{namespace}:{checkpoint_id}",
            constraints={
                "same_workspace": True,
                "same_namespace": True,
                "hash_verified": True,
                "automatic_application": False,
            },
            expected_precondition={"active_checkpoint": active_id},
            rollback={"checkpoint_id": active_id},
            ttl_seconds=ttl_seconds,
        )

    def apply_proposal(
        self,
        proposal_id: str,
        *,
        request_hash: str,
    ) -> dict[str, Any]:
        with self._learning_lock:
            return self._apply_governed_proposal(
                proposal_id,
                request_hash=request_hash,
            )

    def _apply_governed_proposal(
        self,
        proposal_id: str,
        *,
        request_hash: str,
    ) -> dict[str, Any]:
        approvals = self._approval_service()
        proposal = approvals.get(proposal_id)
        if proposal.tool_name not in {
            "guardian_architecture_change",
            "guardian_rollback",
        }:
            raise ValueError("proposal does not belong to Guardian")
        arguments = proposal.request.get("arguments", {})
        if not isinstance(arguments, dict):
            raise ValueError("Guardian proposal arguments are invalid")
        namespace = self._namespace(str(arguments.get("namespace", "")))
        active = self._active_checkpoint(proposal.workspace_id, namespace)
        active_id = active["id"] if active else None
        if active_id != arguments.get("base_checkpoint"):
            raise RuntimeError(
                "Guardian active checkpoint changed after proposal creation"
            )
        approvals.claim(proposal_id, request_hash=request_hash)
        try:
            if proposal.tool_name == "guardian_architecture_change":
                checkpoint_id = self._apply_architecture_change(
                    workspace_id=proposal.workspace_id,
                    namespace=namespace,
                    hidden_dimensions=int(arguments["hidden_dimensions"]),
                    epochs_per_example=int(arguments["epochs_per_example"]),
                    expected_base_checkpoint=active_id,
                )
                summary = (
                    "activated Guardian architecture checkpoint "
                    f"{checkpoint_id}"
                )
                result = {
                    "status": "executed",
                    "action": "architecture_change",
                    "namespace": namespace,
                    "checkpoint_id": checkpoint_id,
                    "previous_checkpoint": active_id,
                }
            else:
                target = str(arguments.get("target_checkpoint", ""))
                row = self._checkpoint_row(
                    target,
                    workspace_id=proposal.workspace_id,
                    namespace=namespace,
                )
                if row is None or not self.verify_checkpoint(target):
                    raise ValueError("rollback checkpoint is missing or invalid")
                self._set_active_checkpoint(
                    proposal.workspace_id,
                    namespace,
                    target,
                    expected_current_id=active_id,
                )
                summary = f"activated Guardian rollback checkpoint {target}"
                result = {
                    "status": "executed",
                    "action": "rollback",
                    "namespace": namespace,
                    "checkpoint_id": target,
                    "previous_checkpoint": active_id,
                }
        except Exception as exc:
            approvals.complete(
                proposal_id,
                succeeded=False,
                result_summary=f"{type(exc).__name__}: {str(exc)[:500]}",
            )
            raise
        approvals.complete(
            proposal_id,
            succeeded=True,
            result_summary=summary,
        )
        self.audit.append(
            event_type="guardian_governed_change_applied",
            actor=proposal.actor,
            workspace_id=proposal.workspace_id,
            session_id=proposal.session_id,
            payload={
                **result,
                "proposal_id": proposal_id,
                "request_hash": request_hash,
            },
        )
        return result

    def verify_checkpoint(self, checkpoint_id: str) -> bool:
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT namespace, state_json, state_hash
                FROM guardian_checkpoints WHERE id = ?
                """,
                (checkpoint_id,),
            ).fetchone()
        if not row or sha256_text(row["state_json"]) != row["state_hash"]:
            return False
        try:
            state = json.loads(row["state_json"])
            centroid = state["centroid"]
            neural = state["neural_core"]
            core = AssociativeNeuralCore.from_state(neural)
            dimensions = int(state["dimensions"])
            return (
                isinstance(state, dict)
                and int(state["schema_version"]) == 2
                and state["namespace"] == row["namespace"]
                and dimensions == self.embedder.dimensions
                and core.dimensions == dimensions
                and isinstance(centroid, list)
                and len(centroid) == dimensions
                and all(math.isfinite(float(value)) for value in centroid)
                and int(state["example_count"]) >= 0
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            return False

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
        return self._state_from_rows(
            namespace,
            rows,
            neural_core=neural_core,
        )

    def _state_from_rows(
        self,
        namespace: str,
        rows,
        *,
        neural_core: AssociativeNeuralCore,
    ) -> dict[str, Any]:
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
        row = self._active_checkpoint(workspace_id, namespace)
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
        return self._core_from_checkpoint(
            self._active_checkpoint(workspace_id, namespace)
        )

    def _core_from_checkpoint(self, checkpoint) -> AssociativeNeuralCore | None:
        if (
            checkpoint is None
            or sha256_text(checkpoint["state_json"])
            != checkpoint["state_hash"]
        ):
            return None
        try:
            state = json.loads(checkpoint["state_json"])
        except json.JSONDecodeError:
            return None
        neural_state = state.get("neural_core") if isinstance(state, dict) else None
        if not isinstance(neural_state, dict):
            return None
        try:
            core = AssociativeNeuralCore.from_state(neural_state)
        except (TypeError, ValueError):
            return None
        if core.dimensions != self.embedder.dimensions:
            return None
        return core

    def _checkpoint(
        self,
        workspace_id: str,
        namespace: str,
        state: dict[str, Any],
        *,
        expected_parent_id: str | None | object = _UNSET,
    ) -> str:
        timestamp = utc_now()
        with self.database.transaction() as connection:
            parent = self._active_checkpoint_with_connection(
                connection,
                workspace_id,
                namespace,
            )
            parent_id = parent["id"] if parent else None
            if (
                expected_parent_id is not _UNSET
                and parent_id != expected_parent_id
            ):
                raise RuntimeError(
                    "Guardian active checkpoint changed before checkpoint commit"
                )
            checkpoint_id = self._insert_checkpoint(
                connection,
                workspace_id,
                namespace,
                state,
                parent_id=parent_id,
                timestamp=timestamp,
            )
        return checkpoint_id

    def _insert_checkpoint(
        self,
        connection,
        workspace_id: str,
        namespace: str,
        state: dict[str, Any],
        *,
        parent_id: str | None,
        timestamp: str,
    ) -> str:
        checkpoint_id = new_id("gcp")
        state_json = canonical_json(state)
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
                parent_id,
                timestamp,
            ),
        )
        connection.execute(
            """
            INSERT INTO guardian_namespaces(
                workspace_id, namespace, active_checkpoint_id,
                architecture_json, updated_at
            ) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(workspace_id, namespace) DO UPDATE SET
                active_checkpoint_id = excluded.active_checkpoint_id,
                architecture_json = excluded.architecture_json,
                updated_at = excluded.updated_at
            """,
            (
                workspace_id,
                namespace,
                checkpoint_id,
                canonical_json(self._architecture_payload(state)),
                timestamp,
            ),
        )
        return checkpoint_id

    def _apply_architecture_change(
        self,
        *,
        workspace_id: str,
        namespace: str,
        hidden_dimensions: int,
        epochs_per_example: int,
        expected_base_checkpoint: str | None,
    ) -> str:
        core = AssociativeNeuralCore(
            dimensions=self.embedder.dimensions,
            hidden_dimensions=hidden_dimensions,
            seed=(
                f"lumina-guardian:{workspace_id}:{namespace}:"
                f"hidden={hidden_dimensions}"
            ),
        )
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
            if count > 5000:
                raise ValueError(
                    "architecture replay is limited to 5000 reviewed examples"
                )
            rows = connection.execute(
                """
                SELECT quality, vector_json FROM guardian_examples
                WHERE workspace_id = ? AND namespace = ?
                ORDER BY created_at, id
                """,
                (workspace_id, namespace),
            ).fetchall()
        for row in rows:
            core.train(
                json.loads(row["vector_json"]),
                quality=float(row["quality"]),
                epochs=epochs_per_example,
            )
        state = self._state(
            workspace_id,
            namespace,
            neural_core=core,
        )
        return self._checkpoint(
            workspace_id,
            namespace,
            state,
            expected_parent_id=expected_base_checkpoint,
        )

    def _active_checkpoint(
        self,
        workspace_id: str,
        namespace: str,
    ):
        with self.database.connect() as connection:
            return self._active_checkpoint_with_connection(
                connection,
                workspace_id,
                namespace,
            )

    @staticmethod
    def _active_checkpoint_with_connection(
        connection,
        workspace_id: str,
        namespace: str,
    ):
        row = connection.execute(
            """
            SELECT c.* FROM guardian_namespaces n
            JOIN guardian_checkpoints c
                ON c.id = n.active_checkpoint_id
            WHERE n.workspace_id = ? AND n.namespace = ?
                AND c.workspace_id = n.workspace_id
                AND c.namespace = n.namespace
            """,
            (workspace_id, namespace),
        ).fetchone()
        if row is None:
            row = connection.execute(
                """
                SELECT * FROM guardian_checkpoints
                WHERE workspace_id = ? AND namespace = ?
                ORDER BY created_at DESC, id DESC LIMIT 1
                """,
                (workspace_id, namespace),
            ).fetchone()
        return row

    def _checkpoint_row(
        self,
        checkpoint_id: str,
        *,
        workspace_id: str,
        namespace: str,
    ):
        with self.database.connect() as connection:
            return connection.execute(
                """
                SELECT * FROM guardian_checkpoints
                WHERE id = ? AND workspace_id = ? AND namespace = ?
                """,
                (checkpoint_id, workspace_id, namespace),
            ).fetchone()

    def _set_active_checkpoint(
        self,
        workspace_id: str,
        namespace: str,
        checkpoint_id: str,
        *,
        expected_current_id: str | None | object = _UNSET,
    ) -> None:
        row = self._checkpoint_row(
            checkpoint_id,
            workspace_id=workspace_id,
            namespace=namespace,
        )
        if row is None:
            raise KeyError(f"unknown Guardian checkpoint: {checkpoint_id}")
        try:
            state = json.loads(row["state_json"])
        except json.JSONDecodeError as exc:
            raise ValueError("Guardian checkpoint state is invalid") from exc
        neural_state = (
            state.get("neural_core", {})
            if isinstance(state, dict)
            else {}
        )
        with self.database.transaction() as connection:
            current = self._active_checkpoint_with_connection(
                connection,
                workspace_id,
                namespace,
            )
            current_id = current["id"] if current else None
            if (
                expected_current_id is not _UNSET
                and current_id != expected_current_id
            ):
                raise RuntimeError(
                    "Guardian active checkpoint changed before rollback commit"
                )
            connection.execute(
                """
                INSERT INTO guardian_namespaces(
                    workspace_id, namespace, active_checkpoint_id,
                    architecture_json, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id, namespace) DO UPDATE SET
                    active_checkpoint_id = excluded.active_checkpoint_id,
                    architecture_json = excluded.architecture_json,
                    updated_at = excluded.updated_at
                """,
                (
                    workspace_id,
                    namespace,
                    checkpoint_id,
                    canonical_json(
                        self._architecture_payload(
                            {"neural_core": neural_state}
                        )
                    ),
                    utc_now(),
                ),
            )

    def _approval_service(self) -> ApprovalService:
        if self.approvals is None:
            raise RuntimeError(
                "Guardian governance requires the approval service"
            )
        return self.approvals

    @staticmethod
    def _architecture_payload(state: dict[str, Any]) -> dict[str, Any]:
        neural = state.get("neural_core")
        if not isinstance(neural, dict):
            return {}
        return {
            key: neural.get(key)
            for key in (
                "schema_version",
                "network_type",
                "dimensions",
                "hidden_dimensions",
                "seed",
            )
        }

    @staticmethod
    def _namespace(value: str) -> str:
        clean = "-".join(value.lower().strip().split())
        if not clean or len(clean) > 64:
            raise ValueError("Guardian namespace must contain 1 to 64 characters")
        if any(character not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for character in clean):
            raise ValueError("Guardian namespace contains unsupported characters")
        return clean
