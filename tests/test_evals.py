from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lumina_runtime.cli import main
from lumina_runtime.evals import run_evaluations, write_report


ROOT = Path(__file__).resolve().parents[1]


class EvaluationTests(unittest.TestCase):
    def test_security_tier_is_reproducible_and_passes(self) -> None:
        report = run_evaluations(
            ROOT / "config" / "lumina-canon.json",
            tier="security",
        )
        self.assertTrue(report.success)
        self.assertEqual(report.passed, report.total)
        names = {case.name for case in report.cases}
        self.assertIn("audit_tamper_detection", names)
        self.assertIn("backup_round_trip", names)
        self.assertIn("source_vault_integrity", names)

    def test_report_is_machine_readable(self) -> None:
        report = run_evaluations(
            ROOT / "config" / "lumina-canon.json",
            tier="smoke",
        )
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            write_report(report, output)
            payload = json.loads(output.read_text("utf-8"))
        self.assertEqual(payload["tier"], "smoke")
        self.assertTrue(payload["success"])

    def test_cli_evaluation_is_stateless(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            report_path = Path(directory) / "report.json"
            output = io.StringIO()
            with (
                patch(
                    "lumina_runtime.cli._runtime",
                    side_effect=AssertionError("runtime must not initialize"),
                ),
                redirect_stdout(output),
            ):
                exit_code = main(
                    [
                        "--base-dir",
                        str(ROOT),
                        "eval",
                        "--tier",
                        "smoke",
                        "--output",
                        str(report_path),
                    ]
                )
            self.assertEqual(exit_code, 0)
            self.assertTrue(json.loads(output.getvalue())["success"])
            self.assertTrue(json.loads(report_path.read_text("utf-8"))["success"])


if __name__ == "__main__":
    unittest.main()
