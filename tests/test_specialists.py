from __future__ import annotations

import math
import unittest
from unittest import mock

from lumina_runtime.specialists import (
    AutoregressiveForecaster,
    CoxPHSurvivalModel,
    DiscreteBayesianNetwork,
    GradientBoostedRiskModel,
    IsolationForestAnomalyDetector,
    PPOBanditLab,
    capabilities,
)


class SpecialistTests(unittest.TestCase):
    def test_autoregressive_forecaster_continues_linear_series(self) -> None:
        model = AutoregressiveForecaster(order=2).fit([1, 2, 3, 4, 5, 6, 7, 8])
        prediction = model.predict(2)
        self.assertAlmostEqual(prediction[0], 9.0, places=3)
        self.assertAlmostEqual(prediction[1], 10.0, places=3)

    def test_bayesian_network_exact_inference(self) -> None:
        network = DiscreteBayesianNetwork(
            parents={"rain": (), "wet": ("rain",)},
            probabilities={
                "rain": {(): 0.2},
                "wet": {(False,): 0.1, (True,): 0.9},
            },
        )
        posterior = network.query("rain", {"wet": True})
        self.assertAlmostEqual(posterior, 0.6923076923, places=8)

    def test_ppo_bandit_increases_rewarded_action_probability(self) -> None:
        model = PPOBanditLab(actions=2, learning_rate=0.2)
        before = model.probabilities()[1]
        trajectories = []
        for _ in range(30):
            probabilities = model.probabilities()
            trajectories.extend(
                [
                    (0, 0.0, probabilities[0]),
                    (1, 1.0, probabilities[1]),
                ]
            )
            model.update(trajectories[-2:], epochs=2)
        self.assertGreater(model.probabilities()[1], before)

    def test_isolation_forest_ranks_far_outlier_high(self) -> None:
        samples = [[0.0], [0.1], [-0.1], [0.05], [-0.05], [9.0]]
        model = IsolationForestAnomalyDetector(contamination=1 / 6).fit(samples)
        scores = model.score(samples)
        self.assertEqual(max(range(len(scores)), key=scores.__getitem__), 5)
        self.assertTrue(model.is_anomaly(samples)[5])

    def test_gradient_boosted_risk_separates_simple_classes(self) -> None:
        features = [[float(value)] for value in range(80)]
        labels = [0 if value < 40 else 1 for value in range(80)]
        model = GradientBoostedRiskModel().fit(features, labels)
        low, high = model.predict_risk([[5.0], [75.0]])
        self.assertLess(low, high)

    def test_cox_model_returns_finite_positive_risk(self) -> None:
        features = [[0.0], [0.5], [1.0], [1.5], [2.0], [2.5]]
        durations = [12, 10, 9, 7, 5, 3]
        events = [1, 1, 1, 1, 1, 1]
        model = CoxPHSurvivalModel().fit(features, durations, events)
        risks = model.risk_score([[0.0], [2.5]])
        self.assertTrue(all(math.isfinite(value) and value > 0 for value in risks))
        self.assertLess(risks[0], risks[1])

    def test_cox_model_rejects_non_converged_fit(self) -> None:
        features = [[0.0], [0.5], [1.0], [1.5], [2.0], [2.5]]
        durations = [12, 10, 9, 7, 5, 3]
        events = [1, 1, 1, 1, 1, 1]

        class _NonConvergedResult:
            success = False
            fun = 3.2997634327758076
            message = "Maximum number of iterations has been exceeded."

            def __init__(self, x0):
                self.x = x0

        def fake_minimize(objective, x0, method=None, options=None):
            return _NonConvergedResult(x0)

        with mock.patch("scipy.optimize.minimize", fake_minimize):
            with self.assertRaises(RuntimeError):
                CoxPHSurvivalModel().fit(features, durations, events)

    def test_capability_registry_never_calls_untrained_models_ready(self) -> None:
        rows = {item.name: item for item in capabilities()}
        self.assertIn("arima", rows)
        self.assertIn("temporal_fusion_transformer", rows)
        self.assertFalse(rows["temporal_fusion_transformer"].trained)
        self.assertFalse(rows["deep_surv"].trained)


if __name__ == "__main__":
    unittest.main()
