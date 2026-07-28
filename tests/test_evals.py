from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
