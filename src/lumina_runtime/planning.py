"""Durable, bounded goal and task planning for Lumina.

Plans are continuity records, not authority.  This service never executes a
task, invokes a tool, or bypasses the exact-request approval boundary.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any, Mapping, Sequence

from .audit import AuditChain
from .db import Database
from .models import RiskClass
from .utils import canonical_json, new_id, redact_secrets, utc_now


@dataclass(frozen=True, slots=True)
class GoalTask:
    id: str
    goal_id: str
    title: str
    description: str
    status: str
    risk_class: str
    requires_approval: bool
    position: int
    depends_on: tuple[str, ...]
    evidence: tuple[dict[str, Any], ...]
    result_summary: str
    created_at: str
    updated_at: str
    completed_at: str | None


@dataclass(frozen=True, slots=True)
class GoalPlan:
    id: str
    title: str
    description: str
    success_criteria: str
    status: str
    priority: int
    created_by: str
    source_session_id: str | None
    created_at: str
    updated_at: str
    completed_at: str | None
    tasks: tuple[GoalTask, ...]


class PlanningService:
    """Store human-visible goals with dependency-aware manual task state."""

    _GOAL_TRANSITIONS = {
        "proposed": {"active", "cancelled"},
        "active": {"paused", "completed", "cancelled"},
        "paused": {"active", "cancelled"},
        "completed": set(),
        "cancelled": set(),
    }
    _TASK_TRANSITIONS = {
        "pending": {"ready", "blocked", "cancelled"},
        "ready": {"in_progress", "blocked", "cancelled"},
        "blocked": {"pending", "ready", "cancelled"},
        "in_progress": {"completed", "failed", "blocked", "cancelled"},
        "failed": {"pending", "ready", "cancelled"},
        "completed": set(),
        "cancelled": set(),
    }

    def __init__(self, database: Database, audit: AuditChain):
        self.database = database
        self.audit = audit

    def create_goal(
        self,
        *,
        workspace_id: str,
        title: str,
        description: str = "",
        success_criteria: str = "",
        priority: int = 50,
        tasks: Sequence[Mapping[str, Any]] = (),
        created_by: str = "christopher-local",
        source_session_id: str | None = None,
    ) -> GoalPlan:
        clean_title = self._text(title, "goal title", 200, required=True)
        clean_description = self._text(description, "goal description", 10_000)
        clean_success = self._text(
            success_criteria,
            "success criteria",
            5_000,
        )
        clean_creator = self._text(
            created_by,
            "created_by",
            128,
            required=True,
        )
        priority = max(0, min(int(priority), 100))
        if len(tasks) > 64:
            raise ValueError("a goal can contain at most 64 tasks")

        goal_id = new_id("goal")
        task_ids = [new_id("task") for _ in tasks]
        timestamp = utc_now()
        normalized_tasks: list[dict[str, Any]] = []
        for position, raw in enumerate(tasks):
            if not isinstance(raw, Mapping):
                raise ValueError("each task must be an object")
            risk = str(raw.get("risk_class", RiskClass.READ_ONLY.value))
            if risk not in {item.value for item in RiskClass}:
                raise ValueError(f"unsupported task risk class: {risk}")
            raw_dependencies = raw.get("depends_on", [])
            if not isinstance(raw_dependencies, (list, tuple)):
                raise ValueError("task depends_on must be a list of earlier positions")
            dependency_ids: list[str] = []
            for dependency in raw_dependencies:
                dependency_position = int(dependency)
                if dependency_position < 0 or dependency_position >= position:
                    raise ValueError(
                        "task dependencies must reference earlier task positions"
                    )
                dependency_id = task_ids[dependency_position]
                if dependency_id not in dependency_ids:
                    dependency_ids.append(dependency_id)
            approval_default = risk != RiskClass.READ_ONLY.value
            requires_approval = bool(
                raw.get("requires_approval", approval_default)
            )
            if risk in {
                RiskClass.LOCAL_EXECUTION.value,
                RiskClass.NETWORK.value,
                RiskClass.PRIVILEGED.value,
            }:
                requires_approval = True
            normalized_tasks.append(
                {
                    "id": task_ids[position],
                    "title": self._text(
                        str(raw.get("title", "")),
                        "task title",
                        300,
                        required=True,
                    ),
                    "description": self._text(
                        str(raw.get("description", "")),
                        "task description",
                        10_000,
                    ),
                    "risk_class": risk,
                    "requires_approval": requires_approval,
                    "depends_on": dependency_ids,
                }
            )

        with self.database.transaction() as connection:
            if source_session_id is not None:
                session = connection.execute(
                    """
                    SELECT 1 FROM sessions
                    WHERE id = ? AND workspace_id = ?
                    """,
                    (source_session_id, workspace_id),
                ).fetchone()
                if session is None:
                    raise KeyError(f"unknown session: {source_session_id}")
            connection.execute(
                """
                INSERT INTO goals(
                    id, workspace_id, source_session_id, title, description,
                    success_criteria, status, priority, created_by,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'proposed', ?, ?, ?, ?)
                """,
                (
                    goal_id,
                    workspace_id,
                    source_session_id,
                    clean_title,
                    clean_description,
                    clean_success,
                    priority,
                    clean_creator,
                    timestamp,
                    timestamp,
                ),
            )
            for position, task in enumerate(normalized_tasks):
                connection.execute(
                    """
                    INSERT INTO goal_tasks(
                        id, goal_id, workspace_id, title, description,
                        status, risk_class, requires_approval, position,
                        depends_on_json, evidence_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, '[]', ?, ?)
                    """,
                    (
                        task["id"],
                        goal_id,
                        workspace_id,
                        task["title"],
                        task["description"],
                        task["risk_class"],
                        int(task["requires_approval"]),
                        position,
                        canonical_json(task["depends_on"]),
                        timestamp,
                        timestamp,
                    ),
                )
        self.audit.append(
            event_type="goal_created",
            actor=clean_creator,
            workspace_id=workspace_id,
            session_id=source_session_id,
            payload={
                "goal_id": goal_id,
                "title": clean_title,
                "task_count": len(normalized_tasks),
                "execution_mode": "manual",
            },
        )
        return self.get_goal(workspace_id, goal_id)

    def get_goal(self, workspace_id: str, goal_id: str) -> GoalPlan:
        with self.database.connect() as connection:
            goal = connection.execute(
                "SELECT * FROM goals WHERE id = ? AND workspace_id = ?",
                (goal_id, workspace_id),
            ).fetchone()
            if goal is None:
                raise KeyError(f"unknown goal: {goal_id}")
            tasks = connection.execute(
                """
                SELECT * FROM goal_tasks
                WHERE goal_id = ? AND workspace_id = ?
                ORDER BY position
                """,
                (goal_id, workspace_id),
            ).fetchall()
        return self._decode_goal(dict(goal), [dict(row) for row in tasks])

    def list_goals(
        self,
        workspace_id: str,
        *,
        statuses: Sequence[str] | None = None,
        limit: int = 100,
    ) -> list[GoalPlan]:
        clauses = ["workspace_id = ?"]
        values: list[Any] = [workspace_id]
        if statuses:
            invalid = set(statuses) - set(self._GOAL_TRANSITIONS)
            if invalid:
                raise ValueError(
                    "unsupported goal status: " + ", ".join(sorted(invalid))
                )
            placeholders = ",".join("?" for _ in statuses)
            clauses.append(f"status IN ({placeholders})")
            values.extend(statuses)
        values.append(max(1, min(int(limit), 500)))
        with self.database.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT id FROM goals
                WHERE {' AND '.join(clauses)}
                ORDER BY
                    CASE status
                        WHEN 'active' THEN 0
                        WHEN 'proposed' THEN 1
                        WHEN 'paused' THEN 2
                        ELSE 3
                    END,
                    priority DESC,
                    updated_at DESC
                LIMIT ?
                """,
                values,
            ).fetchall()
        return [self.get_goal(workspace_id, row["id"]) for row in rows]

    def set_goal_status(
        self,
        *,
        workspace_id: str,
        goal_id: str,
        status: str,
        actor: str = "christopher-local",
    ) -> GoalPlan:
        goal = self.get_goal(workspace_id, goal_id)
        if status == goal.status:
            return goal
        if status not in self._GOAL_TRANSITIONS.get(goal.status, set()):
            raise ValueError(
                f"goal cannot transition from {goal.status} to {status}"
            )
        if status == "completed" and any(
            task.status not in {"completed", "cancelled"} for task in goal.tasks
        ):
            raise ValueError("goal cannot complete while tasks remain unfinished")
        timestamp = utc_now()
        with self.database.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE goals
                SET status = ?, updated_at = ?, completed_at = ?
                WHERE id = ? AND workspace_id = ? AND status = ?
                """,
                (
                    status,
                    timestamp,
                    timestamp if status == "completed" else None,
                    goal_id,
                    workspace_id,
                    goal.status,
                ),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("goal changed before status update")
        self.audit.append(
            event_type="goal_status_changed",
            actor=actor,
            workspace_id=workspace_id,
            session_id=goal.source_session_id,
            payload={
                "goal_id": goal_id,
                "before": goal.status,
                "after": status,
            },
        )
        return self.get_goal(workspace_id, goal_id)

    def set_task_status(
        self,
        *,
        workspace_id: str,
        goal_id: str,
        task_id: str,
        status: str,
        actor: str = "christopher-local",
        result_summary: str = "",
        evidence: Sequence[Mapping[str, Any]] = (),
    ) -> GoalPlan:
        goal = self.get_goal(workspace_id, goal_id)
        task = next((item for item in goal.tasks if item.id == task_id), None)
        if task is None:
            raise KeyError(f"unknown task: {task_id}")
        if status == task.status:
            return goal
        if status not in self._TASK_TRANSITIONS.get(task.status, set()):
            raise ValueError(
                f"task cannot transition from {task.status} to {status}"
            )
        if status == "in_progress" and goal.status != "active":
            raise ValueError("task cannot start until its goal is active")
        completed_ids = {
            item.id for item in goal.tasks if item.status == "completed"
        }
        if status in {"ready", "in_progress", "completed"} and not set(
            task.depends_on
        ).issubset(completed_ids):
            raise ValueError("task dependencies are not complete")
        clean_result = self._text(
            result_summary,
            "task result summary",
            10_000,
        )
        clean_evidence: list[dict[str, Any]] = []
        for item in evidence:
            if not isinstance(item, Mapping):
                raise ValueError("task evidence entries must be objects")
            encoded = canonical_json(redact_secrets(dict(item)))
            if len(encoded) > 20_000:
                raise ValueError("task evidence entry is too large")
            clean_evidence.append(json.loads(encoded))
        combined_evidence = [*task.evidence, *clean_evidence]
        if len(combined_evidence) > 100:
            raise ValueError("a task can contain at most 100 evidence records")
        timestamp = utc_now()
        with self.database.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE goal_tasks
                SET status = ?, result_summary = ?, evidence_json = ?,
                    updated_at = ?, completed_at = ?
                WHERE id = ? AND goal_id = ? AND workspace_id = ?
                    AND status = ?
                """,
                (
                    status,
                    clean_result or task.result_summary,
                    canonical_json(combined_evidence),
                    timestamp,
                    timestamp if status == "completed" else None,
                    task_id,
                    goal_id,
                    workspace_id,
                    task.status,
                ),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("task changed before status update")
            remaining = int(
                connection.execute(
                    """
                    SELECT COUNT(*) AS count FROM goal_tasks
                    WHERE goal_id = ? AND status NOT IN ('completed', 'cancelled')
                    """,
                    (goal_id,),
                ).fetchone()["count"]
            )
            if remaining == 0 and goal.status == "active":
                connection.execute(
                    """
                    UPDATE goals
                    SET status = 'completed', updated_at = ?, completed_at = ?
                    WHERE id = ? AND workspace_id = ? AND status = 'active'
                    """,
                    (timestamp, timestamp, goal_id, workspace_id),
                )
            else:
                connection.execute(
                    "UPDATE goals SET updated_at = ? WHERE id = ?",
                    (timestamp, goal_id),
                )
        self.audit.append(
            event_type="goal_task_status_changed",
            actor=actor,
            workspace_id=workspace_id,
            session_id=goal.source_session_id,
            payload={
                "goal_id": goal_id,
                "task_id": task_id,
                "before": task.status,
                "after": status,
                "risk_class": task.risk_class,
                "requires_approval": task.requires_approval,
                "evidence_added": len(clean_evidence),
                "executed_by_planner": False,
            },
        )
        return self.get_goal(workspace_id, goal_id)

    def ready_tasks(self, workspace_id: str, goal_id: str) -> list[GoalTask]:
        goal = self.get_goal(workspace_id, goal_id)
        if goal.status != "active":
            return []
        completed = {
            task.id for task in goal.tasks if task.status == "completed"
        }
        return [
            task
            for task in goal.tasks
            if task.status in {"pending", "ready"}
            and set(task.depends_on).issubset(completed)
        ]

    @staticmethod
    def as_dict(goal: GoalPlan) -> dict[str, Any]:
        return asdict(goal)

    @staticmethod
    def _decode_goal(
        row: dict[str, Any],
        task_rows: list[dict[str, Any]],
    ) -> GoalPlan:
        tasks = []
        for task in task_rows:
            tasks.append(
                GoalTask(
                    id=task["id"],
                    goal_id=task["goal_id"],
                    title=task["title"],
                    description=task["description"],
                    status=task["status"],
                    risk_class=task["risk_class"],
                    requires_approval=bool(task["requires_approval"]),
                    position=int(task["position"]),
                    depends_on=tuple(json.loads(task["depends_on_json"])),
                    evidence=tuple(json.loads(task["evidence_json"])),
                    result_summary=task["result_summary"],
                    created_at=task["created_at"],
                    updated_at=task["updated_at"],
                    completed_at=task["completed_at"],
                )
            )
        return GoalPlan(
            id=row["id"],
            title=row["title"],
            description=row["description"],
            success_criteria=row["success_criteria"],
            status=row["status"],
            priority=int(row["priority"]),
            created_by=row["created_by"],
            source_session_id=row["source_session_id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            completed_at=row["completed_at"],
            tasks=tuple(tasks),
        )

    @staticmethod
    def _text(
        value: str,
        label: str,
        maximum: int,
        *,
        required: bool = False,
    ) -> str:
        clean = " ".join(str(value).strip().split())
        if required and not clean:
            raise ValueError(f"{label} is required")
        if len(clean) > maximum:
            raise ValueError(f"{label} exceeds {maximum} characters")
        return clean
