from __future__ import annotations

import unittest

from lumina_runtime.lab import LabJobError, run_job


class LabTests(unittest.TestCase):
    def test_autoregressive_job_returns_real_predictions(self) -> None:
        result = run_job(
            {
                "action": "forecast_autoregressive",
                "values": [1, 2, 3, 4, 5, 6, 7, 8],
                "order": 2,
                "steps": 2,
            }
        )
        self.assertEqual(result["status"], "completed")
        self.assertAlmostEqual(result["predictions"][0], 9.0, places=3)
        self.assertTrue(result["ephemeral"])

    def test_bayesian_job_uses_explicit_tables(self) -> None:
        result = run_job(
            {
                "action": "query_bayesian_network",
                "parents": {"rain": [], "wet": ["rain"]},
                "probabilities": {
                    "rain": [{"when": [], "p_true": 0.2}],
                    "wet": [
                        {"when": [False], "p_true": 0.1},
                        {"when": [True], "p_true": 0.9},
                    ],
                },
                "query": "rain",
                "evidence": {"wet": True},
            }
        )
        self.assertAlmostEqual(result["posterior_true"], 0.6923076923, places=8)
        self.assertFalse(result["trained"])

    def test_non_finite_and_malformed_data_are_rejected(self) -> None:
        with self.assertRaises(LabJobError):
            run_job(
                {
                    "action": "forecast_autoregressive",
                    "values": [1, 2, 3, 4, float("nan")],
                }
            )
        with self.assertRaises(LabJobError):
            run_job({"action": "unknown"})

    def test_ppo_job_remains_simulation_only(self) -> None:
        result = run_job(
            {
                "action": "simulate_ppo_bandit",
                "action_rewards": [0.0, 1.0],
                "iterations": 40,
            }
        )
        self.assertTrue(result["simulation_only"])
        self.assertGreater(
            result["probabilities_after"][1],
            result["probabilities_before"][1],
        )


if __name__ == "__main__":
    unittest.main()
