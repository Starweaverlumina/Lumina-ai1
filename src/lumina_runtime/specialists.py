"""Task-specific research models with explicit data and dependency gates."""

from __future__ import annotations

import importlib.util
import itertools
import math
import random
from dataclasses import dataclass
from typing import Any, Iterable, Sequence


class SpecialistUnavailable(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Capability:
    name: str
    available: bool
    implementation: str
    reason: str
    trained: bool = False

    @property
    def status(self) -> str:
        if self.name in {"deep_surv", "temporal_fusion_transformer"}:
            return "reserved"
        return "ready" if self.available else "unavailable"


class AutoregressiveForecaster:
    """Ridge-regularized autoregressive baseline.

    This is intentionally labeled AR rather than ARIMA. Use the optional
    StatsmodelsARIMA adapter when moving-average and differencing behavior is
    required.
    """

    def __init__(self, order: int = 3, ridge: float = 1e-6):
        if order < 1:
            raise ValueError("order must be positive")
        self.order = int(order)
        self.ridge = float(ridge)
        self.coefficients = None
        self.history = None

    def fit(self, values: Sequence[float]) -> "AutoregressiveForecaster":
        np = _numpy()
        series = np.asarray(values, dtype=float)
        if series.ndim != 1 or len(series) <= self.order + 1:
            raise ValueError("series is too short for the requested order")
        rows = []
        targets = []
        for index in range(self.order, len(series)):
            rows.append([1.0, *series[index - self.order : index][::-1]])
            targets.append(series[index])
        design = np.asarray(rows, dtype=float)
        target = np.asarray(targets, dtype=float)
        penalty = self.ridge * np.eye(design.shape[1])
        penalty[0, 0] = 0.0
        self.coefficients = np.linalg.solve(
            design.T @ design + penalty,
            design.T @ target,
        )
        self.history = series.tolist()
        return self

    def predict(self, steps: int = 1) -> list[float]:
        if self.coefficients is None or self.history is None:
            raise RuntimeError("forecaster is not fitted")
        if steps < 1 or steps > 10000:
            raise ValueError("steps must be between 1 and 10000")
        history = list(self.history)
        predictions: list[float] = []
        for _ in range(steps):
            features = [1.0, *history[-self.order :][::-1]]
            value = float(sum(a * b for a, b in zip(self.coefficients, features)))
            predictions.append(value)
            history.append(value)
        return predictions


class StatsmodelsARIMA:
    def __init__(self, order: tuple[int, int, int] = (1, 0, 0)):
        self.order = order
        self.result = None

    def fit(self, values: Sequence[float]) -> "StatsmodelsARIMA":
        if not importlib.util.find_spec("statsmodels"):
            raise SpecialistUnavailable("statsmodels is not installed")
        from statsmodels.tsa.arima.model import ARIMA

        self.result = ARIMA(values, order=self.order).fit()
        return self

    def predict(self, steps: int = 1) -> list[float]:
        if self.result is None:
            raise RuntimeError("ARIMA model is not fitted")
        return [float(value) for value in self.result.forecast(steps=steps)]


class IsolationForestAnomalyDetector:
    def __init__(
        self,
        *,
        contamination: float = 0.05,
        random_state: int = 1729,
    ):
        self.contamination = contamination
        self.random_state = random_state
        self.model = None

    def fit(self, samples: Sequence[Sequence[float]]):
        if not importlib.util.find_spec("sklearn"):
            raise SpecialistUnavailable("scikit-learn is not installed")
        from sklearn.ensemble import IsolationForest

        self.model = IsolationForest(
            contamination=self.contamination,
            random_state=self.random_state,
            n_estimators=200,
        ).fit(samples)
        return self

    def score(self, samples: Sequence[Sequence[float]]) -> list[float]:
        if self.model is None:
            raise RuntimeError("isolation forest is not fitted")
        return [-float(value) for value in self.model.decision_function(samples)]

    def is_anomaly(self, samples: Sequence[Sequence[float]]) -> list[bool]:
        if self.model is None:
            raise RuntimeError("isolation forest is not fitted")
        return [int(value) == -1 for value in self.model.predict(samples)]


class GradientBoostedRiskModel:
    """Scikit-learn boosted-tree fallback for tabular risk work."""

    def __init__(self, *, random_state: int = 1729):
        self.random_state = random_state
        self.model = None

    def fit(
        self,
        features: Sequence[Sequence[float]],
        labels: Sequence[int],
    ) -> "GradientBoostedRiskModel":
        if not importlib.util.find_spec("sklearn"):
            raise SpecialistUnavailable("scikit-learn is not installed")
        from sklearn.ensemble import HistGradientBoostingClassifier

        self.model = HistGradientBoostingClassifier(
            max_iter=150,
            learning_rate=0.06,
            max_leaf_nodes=15,
            l2_regularization=0.1,
            random_state=self.random_state,
        ).fit(features, labels)
        return self

    def predict_risk(
        self,
        features: Sequence[Sequence[float]],
    ) -> list[float]:
        if self.model is None:
            raise RuntimeError("risk model is not fitted")
        classes = list(self.model.classes_)
        if 1 not in classes:
            raise RuntimeError("risk model has no positive class")
        positive = classes.index(1)
        return [
            float(row[positive])
            for row in self.model.predict_proba(features)
        ]


class XGBoostRiskModel:
    def __init__(self, **parameters: Any):
        self.parameters = parameters
        self.model = None

    def fit(self, features, labels) -> "XGBoostRiskModel":
        if not importlib.util.find_spec("xgboost"):
            raise SpecialistUnavailable("xgboost is not installed")
        from xgboost import XGBClassifier

        defaults = {
            "n_estimators": 200,
            "max_depth": 5,
            "learning_rate": 0.05,
            "subsample": 0.8,
            "colsample_bytree": 0.8,
            "eval_metric": "logloss",
            "random_state": 1729,
        }
        defaults.update(self.parameters)
        self.model = XGBClassifier(**defaults).fit(features, labels)
        return self

    def predict_risk(self, features) -> list[float]:
        if self.model is None:
            raise RuntimeError("XGBoost model is not fitted")
        return [float(row[1]) for row in self.model.predict_proba(features)]


class CoxPHSurvivalModel:
    """Small Cox proportional-hazards implementation for bounded research."""

    def __init__(self, l2: float = 1e-3):
        self.l2 = float(l2)
        self.coefficients = None
        self.feature_mean = None
        self.feature_scale = None
        self.optimization_result = None

    def fit(
        self,
        features: Sequence[Sequence[float]],
        durations: Sequence[float],
        events: Sequence[int],
    ) -> "CoxPHSurvivalModel":
        np = _numpy()
        if not importlib.util.find_spec("scipy"):
            raise SpecialistUnavailable("scipy is not installed")
        from scipy.optimize import minimize
        from scipy.special import logsumexp

        x = np.asarray(features, dtype=float)
        t = np.asarray(durations, dtype=float)
        e = np.asarray(events, dtype=int)
        if x.ndim != 2 or len(x) != len(t) or len(t) != len(e):
            raise ValueError("features, durations, and events have incompatible shapes")
        if len(x) < 3 or not np.any(e == 1) or np.any(t <= 0):
            raise ValueError("survival data requires positive durations and events")
        self.feature_mean = x.mean(axis=0)
        self.feature_scale = x.std(axis=0)
        self.feature_scale[self.feature_scale == 0.0] = 1.0
        z = (x - self.feature_mean) / self.feature_scale

        def objective(beta):
            eta = z @ beta
            value = 0.0
            for index in np.where(e == 1)[0]:
                risk = eta[t >= t[index]]
                value -= eta[index] - logsumexp(risk)
            value += 0.5 * self.l2 * float(beta @ beta)
            return value

        result = minimize(
            objective,
            np.zeros(x.shape[1], dtype=float),
            method="BFGS",
            options={"maxiter": 500},
        )
        if not result.success and not math.isfinite(float(result.fun)):
            raise RuntimeError(f"Cox optimization failed: {result.message}")
        self.coefficients = result.x
        self.optimization_result = result
        return self

    def risk_score(
        self,
        features: Sequence[Sequence[float]],
    ) -> list[float]:
        if self.coefficients is None:
            raise RuntimeError("Cox model is not fitted")
        np = _numpy()
        x = np.asarray(features, dtype=float)
        z = (x - self.feature_mean) / self.feature_scale
        return [float(value) for value in np.exp(z @ self.coefficients)]


class DiscreteBayesianNetwork:
    """Exact inference for small Boolean Bayesian networks."""

    def __init__(
        self,
        parents: dict[str, Sequence[str]],
        probabilities: dict[str, dict[tuple[bool, ...], float]],
    ):
        self.parents = {node: tuple(values) for node, values in parents.items()}
        self.probabilities = probabilities
        self.nodes = tuple(self.parents)
        self._validate()

    def query(self, variable: str, evidence: dict[str, bool]) -> float:
        if variable not in self.parents:
            raise KeyError(variable)
        if variable in evidence:
            return 1.0 if evidence[variable] else 0.0
        true_evidence = dict(evidence)
        true_evidence[variable] = True
        false_evidence = dict(evidence)
        false_evidence[variable] = False
        true_probability = self._evidence_probability(true_evidence)
        false_probability = self._evidence_probability(false_evidence)
        total = true_probability + false_probability
        if total == 0.0:
            raise RuntimeError("evidence has zero probability")
        return true_probability / total

    def _evidence_probability(self, evidence: dict[str, bool]) -> float:
        hidden = [node for node in self.nodes if node not in evidence]
        total = 0.0
        for values in itertools.product((False, True), repeat=len(hidden)):
            assignment = dict(evidence)
            assignment.update(zip(hidden, values))
            probability = 1.0
            for node in self.nodes:
                parent_values = tuple(
                    assignment[parent] for parent in self.parents[node]
                )
                p_true = self.probabilities[node][parent_values]
                probability *= p_true if assignment[node] else 1.0 - p_true
            total += probability
        return total

    def _validate(self) -> None:
        if set(self.parents) != set(self.probabilities):
            raise ValueError("parents and probability nodes differ")
        for node, parents in self.parents.items():
            if any(parent not in self.parents for parent in parents):
                raise ValueError(f"unknown parent for {node}")
            expected = 2 ** len(parents)
            if len(self.probabilities[node]) != expected:
                raise ValueError(f"incomplete probability table for {node}")
            if any(not 0.0 <= value <= 1.0 for value in self.probabilities[node].values()):
                raise ValueError(f"invalid probability for {node}")
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(node: str) -> None:
            if node in visiting:
                raise ValueError("Bayesian network contains a cycle")
            if node in visited:
                return
            visiting.add(node)
            for parent in self.parents[node]:
                visit(parent)
            visiting.remove(node)
            visited.add(node)

        for node in self.nodes:
            visit(node)


class PPOBanditLab:
    """Clipped-policy optimization in a bounded multi-armed bandit lab."""

    def __init__(
        self,
        actions: int,
        *,
        learning_rate: float = 0.08,
        clip_ratio: float = 0.2,
        seed: int = 1729,
    ):
        if not 2 <= actions <= 128:
            raise ValueError("actions must be between 2 and 128")
        self.actions = actions
        self.learning_rate = learning_rate
        self.clip_ratio = clip_ratio
        self.logits = [0.0] * actions
        self.random = random.Random(seed)

    def probabilities(self) -> list[float]:
        maximum = max(self.logits)
        exponentials = [math.exp(value - maximum) for value in self.logits]
        total = sum(exponentials)
        return [value / total for value in exponentials]

    def sample(self) -> tuple[int, float]:
        probabilities = self.probabilities()
        draw = self.random.random()
        cumulative = 0.0
        for action, probability in enumerate(probabilities):
            cumulative += probability
            if draw <= cumulative:
                return action, probability
        return self.actions - 1, probabilities[-1]

    def update(
        self,
        trajectories: Sequence[tuple[int, float, float]],
        *,
        epochs: int = 4,
    ) -> None:
        """Update from (action, reward, old_probability) tuples."""

        if not trajectories:
            raise ValueError("PPO update requires trajectories")
        baseline = sum(item[1] for item in trajectories) / len(trajectories)
        for _ in range(max(1, min(int(epochs), 32))):
            gradient = [0.0] * self.actions
            probabilities = self.probabilities()
            for action, reward, old_probability in trajectories:
                if not 0 <= action < self.actions or old_probability <= 0.0:
                    raise ValueError("trajectory contains invalid action/probability")
                advantage = reward - baseline
                ratio = probabilities[action] / old_probability
                clipped = max(
                    1.0 - self.clip_ratio,
                    min(1.0 + self.clip_ratio, ratio),
                )
                unclipped_objective = ratio * advantage
                clipped_objective = clipped * advantage
                if unclipped_objective <= clipped_objective:
                    for index in range(self.actions):
                        indicator = 1.0 if index == action else 0.0
                        gradient[index] += (
                            advantage
                            * ratio
                            * (indicator - probabilities[index])
                        )
            scale = self.learning_rate / len(trajectories)
            self.logits = [
                value + scale * delta
                for value, delta in zip(self.logits, gradient)
            ]


def capabilities() -> list[Capability]:
    has_numpy = importlib.util.find_spec("numpy") is not None
    has_scipy = importlib.util.find_spec("scipy") is not None
    has_sklearn = importlib.util.find_spec("sklearn") is not None
    has_statsmodels = importlib.util.find_spec("statsmodels") is not None
    has_xgboost = importlib.util.find_spec("xgboost") is not None
    has_torch = importlib.util.find_spec("torch") is not None
    return [
        Capability(
            "autoregressive",
            has_numpy,
            "local ridge AR baseline",
            "ready for a supplied numeric series" if has_numpy else "numpy missing",
        ),
        Capability(
            "arima",
            has_statsmodels,
            "statsmodels ARIMA adapter",
            "requires a supplied numeric series" if has_statsmodels else "statsmodels missing",
        ),
        Capability(
            "xgboost",
            has_xgboost,
            "XGBoost classifier adapter",
            "requires labeled tabular data" if has_xgboost else "xgboost missing",
        ),
        Capability(
            "gradient_boosted_risk",
            has_sklearn,
            "scikit-learn histogram gradient boosting",
            "requires labeled tabular data" if has_sklearn else "scikit-learn missing",
        ),
        Capability(
            "cox_survival",
            has_numpy and has_scipy,
            "local Cox partial-likelihood model",
            "requires censored event-time data" if has_scipy else "numpy/scipy missing",
        ),
        Capability(
            "deep_surv",
            has_torch,
            "reserved neural survival adapter",
            "not implemented or trained; PyTorch and event-time data required",
        ),
        Capability(
            "bayesian_network",
            True,
            "local exact Boolean inference",
            "ready when graph and conditional tables are supplied",
        ),
        Capability(
            "ppo",
            True,
            "bounded clipped-policy bandit laboratory",
            "simulation only; never privileged live actions",
        ),
        Capability(
            "isolation_forest",
            has_sklearn,
            "scikit-learn isolation forest",
            "requires calibrated telemetry" if has_sklearn else "scikit-learn missing",
        ),
        Capability(
            "temporal_fusion_transformer",
            has_torch,
            "reserved TFT adapter",
            "not implemented or trained; multivariate forecasting data required",
        ),
    ]


def _numpy():
    if not importlib.util.find_spec("numpy"):
        raise SpecialistUnavailable("numpy is not installed")
    import numpy as np

    return np
