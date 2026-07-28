"""Validated JSON job runner for Lumina's specialist model laboratory."""

from __future__ import annotations

import math
from typing import Any

from .specialists import (
    AutoregressiveForecaster,
    CoxPHSurvivalModel,
    DiscreteBayesianNetwork,
    GradientBoostedRiskModel,
    IsolationForestAnomalyDetector,
    PPOBanditLab,
    StatsmodelsARIMA,
    XGBoostRiskModel,
)


class LabJobError(ValueError):
    pass


MAX_ROWS = 100_000
MAX_FEATURES = 512


def run_job(job: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(job, dict):
        raise LabJobError("lab job must be a JSON object")
    action = job.get("action")
    if not isinstance(action, str):
        raise LabJobError("lab job requires a text action")
    handlers = {
        "forecast_autoregressive": _forecast_ar,
        "forecast_arima": _forecast_arima,
        "detect_anomalies": _anomalies,
        "fit_gradient_risk": _gradient_risk,
        "fit_xgboost_risk": _xgboost_risk,
        "fit_cox_survival": _cox,
        "query_bayesian_network": _bayesian,
        "simulate_ppo_bandit": _ppo,
    }
    handler = handlers.get(action)
    if handler is None:
        raise LabJobError(f"unsupported lab action: {action}")
    output = handler(job)
    return {
        "status": "completed",
        "action": action,
        "ephemeral": True,
        "authority": "analytical output only",
        **output,
    }


def _forecast_ar(job: dict[str, Any]) -> dict[str, Any]:
    values = _vector(job.get("values"), "values", minimum_length=5)
    order = _bounded_int(job.get("order", 3), "order", 1, min(128, len(values) - 2))
    steps = _bounded_int(job.get("steps", 1), "steps", 1, 1000)
    model = AutoregressiveForecaster(order=order).fit(values)
    return {
        "model": "ridge-autoregressive",
        "trained": True,
        "training_rows": len(values),
        "predictions": model.predict(steps),
    }


def _forecast_arima(job: dict[str, Any]) -> dict[str, Any]:
    values = _vector(job.get("values"), "values", minimum_length=8)
    raw_order = job.get("order", [1, 0, 0])
    if not isinstance(raw_order, list) or len(raw_order) != 3:
        raise LabJobError("ARIMA order must be a three-integer list")
    order = tuple(
        _bounded_int(value, f"order[{index}]", 0, 20)
        for index, value in enumerate(raw_order)
    )
    steps = _bounded_int(job.get("steps", 1), "steps", 1, 1000)
    model = StatsmodelsARIMA(order=order).fit(values)
    return {
        "model": "statsmodels-arima",
        "trained": True,
        "training_rows": len(values),
        "order": list(order),
        "predictions": model.predict(steps),
    }


def _anomalies(job: dict[str, Any]) -> dict[str, Any]:
    samples = _matrix(job.get("samples"), "samples", minimum_rows=4)
    contamination = _bounded_float(
        job.get("contamination", 0.05),
        "contamination",
        1.0 / len(samples),
        0.5,
    )
    model = IsolationForestAnomalyDetector(
        contamination=contamination,
    ).fit(samples)
    return {
        "model": "isolation-forest",
        "trained": True,
        "training_rows": len(samples),
        "scores": model.score(samples),
        "is_anomaly": model.is_anomaly(samples),
    }


def _gradient_risk(job: dict[str, Any]) -> dict[str, Any]:
    train = _matrix(job.get("train_features"), "train_features", minimum_rows=20)
    labels = _binary_labels(job.get("labels"), len(train))
    predict = _matrix(
        job.get("predict_features"),
        "predict_features",
        expected_features=len(train[0]),
    )
    model = GradientBoostedRiskModel().fit(train, labels)
    return {
        "model": "histogram-gradient-boosting",
        "trained": True,
        "training_rows": len(train),
        "predicted_risk": model.predict_risk(predict),
    }


def _xgboost_risk(job: dict[str, Any]) -> dict[str, Any]:
    train = _matrix(job.get("train_features"), "train_features", minimum_rows=20)
    labels = _binary_labels(job.get("labels"), len(train))
    predict = _matrix(
        job.get("predict_features"),
        "predict_features",
        expected_features=len(train[0]),
    )
    model = XGBoostRiskModel().fit(train, labels)
    return {
        "model": "xgboost-classifier",
        "trained": True,
        "training_rows": len(train),
        "predicted_risk": model.predict_risk(predict),
    }


def _cox(job: dict[str, Any]) -> dict[str, Any]:
    features = _matrix(job.get("features"), "features", minimum_rows=3)
    durations = _vector(
        job.get("durations"),
        "durations",
        expected_length=len(features),
        positive=True,
    )
    events = _binary_labels(
        job.get("events"),
        len(features),
        require_both=False,
    )
    predict = _matrix(
        job.get("predict_features"),
        "predict_features",
        expected_features=len(features[0]),
    )
    model = CoxPHSurvivalModel().fit(features, durations, events)
    return {
        "model": "cox-proportional-hazards",
        "trained": True,
        "training_rows": len(features),
        "relative_risk": model.risk_score(predict),
        "interpretation": "relative hazard only; not an event probability",
    }


def _bayesian(job: dict[str, Any]) -> dict[str, Any]:
    raw_parents = job.get("parents")
    raw_probabilities = job.get("probabilities")
    if not isinstance(raw_parents, dict) or not isinstance(raw_probabilities, dict):
        raise LabJobError("Bayesian job requires parents and probabilities objects")
    parents: dict[str, tuple[str, ...]] = {}
    probabilities: dict[str, dict[tuple[bool, ...], float]] = {}
    for raw_node, raw_values in raw_parents.items():
        node = _node_name(raw_node)
        if not isinstance(raw_values, list):
            raise LabJobError(f"parents for {node} must be a list")
        parents[node] = tuple(_node_name(item) for item in raw_values)
    for node in parents:
        rows = raw_probabilities.get(node)
        if not isinstance(rows, list):
            raise LabJobError(f"probabilities for {node} must be a list")
        table: dict[tuple[bool, ...], float] = {}
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"when", "p_true"}:
                raise LabJobError(f"invalid probability row for {node}")
            when = row["when"]
            if (
                not isinstance(when, list)
                or len(when) != len(parents[node])
                or any(not isinstance(value, bool) for value in when)
            ):
                raise LabJobError(f"invalid parent assignment for {node}")
            table[tuple(when)] = _bounded_float(
                row["p_true"],
                f"{node}.p_true",
                0.0,
                1.0,
            )
        probabilities[node] = table
    query = _node_name(job.get("query"))
    raw_evidence = job.get("evidence", {})
    if not isinstance(raw_evidence, dict) or any(
        not isinstance(value, bool) for value in raw_evidence.values()
    ):
        raise LabJobError("Bayesian evidence must map node names to booleans")
    evidence = {_node_name(key): value for key, value in raw_evidence.items()}
    network = DiscreteBayesianNetwork(parents, probabilities)
    return {
        "model": "exact-boolean-bayesian-network",
        "trained": False,
        "node_count": len(parents),
        "query": query,
        "posterior_true": network.query(query, evidence),
    }


def _ppo(job: dict[str, Any]) -> dict[str, Any]:
    rewards = _vector(
        job.get("action_rewards"),
        "action_rewards",
        minimum_length=2,
    )
    if len(rewards) > 128:
        raise LabJobError("PPO bandit supports at most 128 actions")
    iterations = _bounded_int(job.get("iterations", 100), "iterations", 1, 10_000)
    model = PPOBanditLab(len(rewards))
    before = model.probabilities()
    for _ in range(iterations):
        old = model.probabilities()
        trajectories = [
            (action, reward, old[action])
            for action, reward in enumerate(rewards)
        ]
        model.update(trajectories, epochs=2)
    return {
        "model": "ppo-clipped-bandit-lab",
        "trained": True,
        "simulation_only": True,
        "probabilities_before": before,
        "probabilities_after": model.probabilities(),
    }


def _matrix(
    value: Any,
    name: str,
    *,
    minimum_rows: int = 1,
    expected_features: int | None = None,
) -> list[list[float]]:
    if not isinstance(value, list) or not minimum_rows <= len(value) <= MAX_ROWS:
        raise LabJobError(
            f"{name} must contain between {minimum_rows} and {MAX_ROWS} rows"
        )
    output: list[list[float]] = []
    width = expected_features
    for index, row in enumerate(value):
        if not isinstance(row, list) or not row:
            raise LabJobError(f"{name}[{index}] must be a non-empty row")
        if width is None:
            width = len(row)
        if len(row) != width or len(row) > MAX_FEATURES:
            raise LabJobError(f"{name} has inconsistent or excessive features")
        output.append(
            [
                _finite_number(item, f"{name}[{index}]")
                for item in row
            ]
        )
    return output


def _vector(
    value: Any,
    name: str,
    *,
    minimum_length: int = 1,
    expected_length: int | None = None,
    positive: bool = False,
) -> list[float]:
    if not isinstance(value, list):
        raise LabJobError(f"{name} must be a list")
    if expected_length is not None and len(value) != expected_length:
        raise LabJobError(f"{name} length must be {expected_length}")
    if not minimum_length <= len(value) <= MAX_ROWS:
        raise LabJobError(
            f"{name} must contain between {minimum_length} and {MAX_ROWS} values"
        )
    output = [_finite_number(item, name) for item in value]
    if positive and any(item <= 0.0 for item in output):
        raise LabJobError(f"{name} values must be positive")
    return output


def _binary_labels(
    value: Any,
    expected_length: int,
    *,
    require_both: bool = True,
) -> list[int]:
    if (
        not isinstance(value, list)
        or len(value) != expected_length
        or any(type(item) is not int or item not in {0, 1} for item in value)
    ):
        raise LabJobError("labels/events must be a 0/1 list matching feature rows")
    if require_both and set(value) != {0, 1}:
        raise LabJobError("training labels must include both classes")
    if not require_both and 1 not in value:
        raise LabJobError("survival events must include at least one observed event")
    return value


def _finite_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LabJobError(f"{name} must contain numbers")
    number = float(value)
    if not math.isfinite(number):
        raise LabJobError(f"{name} contains a non-finite number")
    return number


def _bounded_int(value: Any, name: str, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise LabJobError(f"{name} must be an integer from {minimum} to {maximum}")
    return value


def _bounded_float(
    value: Any,
    name: str,
    minimum: float,
    maximum: float,
) -> float:
    number = _finite_number(value, name)
    if not minimum <= number <= maximum:
        raise LabJobError(f"{name} must be from {minimum} to {maximum}")
    return number


def _node_name(value: Any) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 100
        or any(character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for character in value)
    ):
        raise LabJobError("Bayesian node names must be 1–100 safe characters")
    return value
