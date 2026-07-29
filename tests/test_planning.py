from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from lumina_runtime.audit import AuditChain
from lumina_runtime.db import Database
from lumina_runtime.planning import PlanningService


class PlanningTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name) / "nexus.db")
        self.db.initialize()
        self.workspace_id = self.db.ensure_default_workspace()
        self.audit = AuditChain(self.db)
        self.planning = PlanningService(self.db, self.audit)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_dependency_aware_manual_goal_lifecycle(self) -> None:
        goal = self.planning.create_goal(
            workspace_id=self.workspace_id,
            title="Build continuity layer",
            description="Add durable, operator-visible planning.",
            success_criteria="All tests and evidence pass.",
            priority=90,
            tasks=[
                {"title": "Design schema"},
                {
                    "title": "Implement changes",
                    "risk_class": "local_write",
                    "depends_on": [0],
                },
            ],
        )
        self.assertEqual(goal.status, "proposed")
        self.assertEqual(len(goal.tasks), 2)
        self.assertFalse(goal.tasks[0].requires_approval)
        self.assertTrue(goal.tasks[1].requires_approval)
        self.assertEqual(self.planning.ready_tasks(self.workspace_id, goal.id), [])

        goal = self.planning.set_goal_status(
            workspace_id=self.workspace_id,
            goal_id=goal.id,
            status="active",
        )
        self.assertEqual(
            [task.id for task in self.planning.ready_tasks(
                self.workspace_id,
                goal.id,
            )],
            [goal.tasks[0].id],
        )
        with self.assertRaises(ValueError):
            self.planning.set_task_status(
                workspace_id=self.workspace_id,
                goal_id=goal.id,
                task_id=goal.tasks[1].id,
                status="ready",
            )

        first = goal.tasks[0]
        for status in ("ready", "in_progress", "completed"):
            goal = self.planning.set_task_status(
                workspace_id=self.workspace_id,
                goal_id=goal.id,
                task_id=first.id,
                status=status,
                result_summary="Schema verified" if status == "completed" else "",
                evidence=(
                    [{"type": "test", "result": "passed"}]
                    if status == "completed"
                    else []
                ),
            )
        second = goal.tasks[1]
        for status in ("ready", "in_progress", "completed"):
            goal = self.planning.set_task_status(
                workspace_id=self.workspace_id,
                goal_id=goal.id,
                task_id=second.id,
                status=status,
            )
        self.assertEqual(goal.status, "completed")
        self.assertEqual(goal.tasks[0].evidence[0]["result"], "passed")
        self.assertTrue(self.audit.verify().valid)

    def test_future_or_self_dependency_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.planning.create_goal(
                workspace_id=self.workspace_id,
                title="Invalid graph",
                tasks=[{"title": "First", "depends_on": [0]}],
            )

    def test_privileged_task_always_requires_approval(self) -> None:
        goal = self.planning.create_goal(
            workspace_id=self.workspace_id,
            title="Defensive operation",
            tasks=[
                {
                    "title": "Request external containment",
                    "risk_class": "privileged",
                    "requires_approval": False,
                }
            ],
        )
        self.assertTrue(goal.tasks[0].requires_approval)
        self.assertEqual(
            self.db.stats(self.workspace_id)["goal_tasks"],
            1,
        )

    def test_task_evidence_redacts_secrets_before_persistence(self) -> None:
        goal = self.planning.create_goal(
            workspace_id=self.workspace_id,
            title="Review evidence",
            tasks=[{"title": "Record bounded evidence"}],
        )
        goal = self.planning.set_goal_status(
            workspace_id=self.workspace_id,
            goal_id=goal.id,
            status="active",
        )
        task_id = goal.tasks[0].id
        for status in ("ready", "in_progress"):
            goal = self.planning.set_task_status(
                workspace_id=self.workspace_id,
                goal_id=goal.id,
                task_id=task_id,
                status=status,
            )
        goal = self.planning.set_task_status(
            workspace_id=self.workspace_id,
            goal_id=goal.id,
            task_id=task_id,
            status="completed",
            evidence=[
                {
                    "result": "passed",
                    "api_key": "must-not-persist",
                    "nested": {"authorization": "Bearer secret"},
                }
            ],
        )
        evidence = goal.tasks[0].evidence[0]
        self.assertEqual(evidence["api_key"], "[REDACTED]")
        self.assertEqual(evidence["nested"]["authorization"], "[REDACTED]")
        self.assertNotIn("must-not-persist", str(evidence))


if __name__ == "__main__":
    unittest.main()
