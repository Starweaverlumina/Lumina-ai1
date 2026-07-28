from __future__ import annotations

import tempfile
import unittest
import sys
from pathlib import Path

from lumina_runtime.approval import ApprovalService
from lumina_runtime.audit import AuditChain
from lumina_runtime.db import Database
from lumina_runtime.tools import (
    ToolContext,
    ToolError,
    ToolRegistry,
    WorkspaceSandbox,
)


class ToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        self.root.mkdir()
        (self.root / "hello.txt").write_text("hello world\n")
        self.db = Database(Path(self.temp.name) / "nexus.db")
        self.db.initialize()
        self.workspace_id = self.db.ensure_default_workspace()
        self.audit = AuditChain(self.db)
        self.approvals = ApprovalService(self.db, self.audit)
        self.registry = ToolRegistry(
            WorkspaceSandbox((self.root,), Path(self.temp.name) / "backups"),
            self.approvals,
        )
        self.context = ToolContext(self.workspace_id, None, "lumina")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_read_and_search_are_workspace_scoped(self) -> None:
        read = self.registry.invoke(
            "workspace_read_text",
            {"path": "hello.txt"},
            self.context,
        )
        self.assertEqual(read["content"], "hello world\n")
        search = self.registry.invoke(
            "workspace_search_text",
            {"path": ".", "query": "world"},
            self.context,
        )
        self.assertEqual(search["matches"][0]["line"], 1)

    def test_path_traversal_is_denied(self) -> None:
        with self.assertRaises(ToolError):
            self.registry.invoke(
                "workspace_read_text",
                {"path": "../nexus.db"},
                self.context,
            )

    def test_symlink_write_is_denied_after_exact_approval(self) -> None:
        outside = Path(self.temp.name) / "outside.txt"
        outside.write_text("outside\n", encoding="utf-8")
        link = self.root / "link.txt"
        link.symlink_to(outside)
        result = self.registry.invoke(
            "workspace_write_text",
            {
                "path": "link.txt",
                "content": "changed\n",
                "expected_sha256": WorkspaceSandbox.file_hash(outside),
            },
            self.context,
        )
        self.approvals.approve(
            result["proposal_id"],
            request_hash=result["request_hash"],
            decider="test",
        )
        with self.assertRaises(ToolError):
            self.registry.apply_approved(
                result["proposal_id"],
                request_hash=result["request_hash"],
            )
        self.assertEqual(outside.read_text("utf-8"), "outside\n")

    def test_write_requires_separate_exact_approval(self) -> None:
        proposal_result = self.registry.invoke(
            "workspace_write_text",
            {
                "path": "new.txt",
                "content": "created safely\n",
                "expected_sha256": None,
            },
            self.context,
        )
        self.assertEqual(proposal_result["status"], "pending_approval")
        self.assertFalse((self.root / "new.txt").exists())
        proposal = self.approvals.approve(
            proposal_result["proposal_id"],
            request_hash=proposal_result["request_hash"],
            decider="christopher-local",
        )
        executed = self.registry.apply_approved(
            proposal.id,
            request_hash=proposal.request_hash,
        )
        self.assertEqual(executed["status"], "executed")
        self.assertEqual((self.root / "new.txt").read_text(), "created safely\n")
        with self.assertRaises(Exception):
            self.registry.apply_approved(
                proposal.id,
                request_hash=proposal.request_hash,
            )

    def test_write_precondition_detects_changed_file(self) -> None:
        original_hash = self.registry.invoke(
            "workspace_hash_file",
            {"path": "hello.txt"},
            self.context,
        )["sha256"]
        pending = self.registry.invoke(
            "workspace_write_text",
            {
                "path": "hello.txt",
                "content": "replacement\n",
                "expected_sha256": original_hash,
            },
            self.context,
        )
        (self.root / "hello.txt").write_text("changed elsewhere\n")
        approved = self.approvals.approve(
            pending["proposal_id"],
            request_hash=pending["request_hash"],
            decider="christopher-local",
        )
        with self.assertRaises(ToolError):
            self.registry.apply_approved(
                approved.id,
                request_hash=approved.request_hash,
            )
        self.assertEqual(
            self.approvals.get(approved.id).status,
            "failed",
        )

    def test_diff_is_read_only_and_bound_to_current_hash(self) -> None:
        target = self.root / "diff.txt"
        target.write_text("one\n", encoding="utf-8")
        result = self.registry.invoke(
            "workspace_diff_text",
            {"path": "diff.txt", "proposed_content": "two\n"},
            self.context,
        )
        self.assertIn("-one", result["diff"])
        self.assertIn("+two", result["diff"])
        self.assertEqual(target.read_text("utf-8"), "one\n")
        self.assertEqual(
            result["current_sha256"],
            WorkspaceSandbox.file_hash(target),
        )

    def test_argument_schema_is_enforced_by_runtime(self) -> None:
        with self.assertRaises(ToolError):
            self.registry.invoke(
                "workspace_list",
                {"path": ".", "max_entries": "many"},
                self.context,
            )
        with self.assertRaises(ToolError):
            self.registry.invoke(
                "workspace_list",
                {"path": ".", "max_entries": 5000},
                self.context,
            )

    def test_approved_allowlisted_check_uses_no_shell(self) -> None:
        source = self.root / "valid.py"
        source.write_text("value = 42\n", encoding="utf-8")
        result = self.registry.invoke(
            "workspace_run_check",
            {
                "path": ".",
                "check": "python_compile",
                "timeout_seconds": 20,
            },
            self.context,
        )
        self.assertEqual(result["status"], "pending_approval")
        self.approvals.approve(
            result["proposal_id"],
            request_hash=result["request_hash"],
            decider="test",
        )
        executed = self.registry.apply_approved(
            result["proposal_id"],
            request_hash=result["request_hash"],
        )
        self.assertTrue(executed["result"]["passed"])
        self.assertFalse(executed["result"]["network_isolated"])
        self.assertEqual(executed["result"]["argv"][0], sys.executable)

    def test_directory_creation_requires_approval(self) -> None:
        result = self.registry.invoke(
            "workspace_create_directory",
            {"path": "new-folder"},
            self.context,
        )
        self.assertFalse((self.root / "new-folder").exists())
        self.approvals.approve(
            result["proposal_id"],
            request_hash=result["request_hash"],
            decider="test",
        )
        self.registry.apply_approved(
            result["proposal_id"],
            request_hash=result["request_hash"],
        )
        self.assertTrue((self.root / "new-folder").is_dir())


if __name__ == "__main__":
    unittest.main()
