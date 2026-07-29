"""A small persistent neural core for Lumina's reviewed associative memory.

The network is deliberately bounded and inspectable: a tied-weight
autoencoder trained only on interactions the operator explicitly accepts.
It does not modify a language model and it has no authority over tools.
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from typing import Any, Sequence

from .utils import canonical_json, clamp, sha256_text


@dataclass(frozen=True, slots=True)
class NeuralTrainResult:
    loss_before: float
    loss_after: float
    epochs: int
    training_steps: int


class AssociativeNeuralCore:
    """Tied-weight tanh autoencoder with deterministic initialization."""

    SCHEMA_VERSION = 1

    def __init__(
        self,
        *,
        dimensions: int,
        hidden_dimensions: int | None = None,
        seed: str = "project-lumina",
    ):
        if dimensions < 32 or dimensions > 2048:
            raise ValueError("neural dimensions must be between 32 and 2048")
        if hidden_dimensions is None:
            hidden = min(16, max(4, dimensions // 4))
        else:
            hidden = hidden_dimensions
        if hidden < 2 or hidden > 128 or hidden >= dimensions:
            raise ValueError(
                "hidden dimensions must be between 2 and 128 and smaller "
                "than input dimensions"
            )
        self.dimensions = int(dimensions)
        self.hidden_dimensions = int(hidden)
        self.seed = str(seed)[:128]
        digest = hashlib.sha256(self.seed.encode("utf-8")).digest()
        generator = random.Random(int.from_bytes(digest[:8], "big"))
        scale = math.sqrt(2.0 / (self.dimensions + self.hidden_dimensions))
        self.weights = [
            [
                generator.uniform(-scale, scale)
                for _ in range(self.dimensions)
            ]
            for _ in range(self.hidden_dimensions)
        ]
        self.hidden_bias = [0.0] * self.hidden_dimensions
        self.output_bias = [0.0] * self.dimensions
        self.training_steps = 0
        self.last_loss: float | None = None

    def encode(self, vector: Sequence[float]) -> list[float]:
        values = self._vector(vector)
        return [
            math.tanh(
                self.hidden_bias[hidden]
                + sum(
                    weight * value
                    for weight, value in zip(
                        self.weights[hidden],
                        values,
                    )
                )
            )
            for hidden in range(self.hidden_dimensions)
        ]

    def reconstruct(self, vector: Sequence[float]) -> list[float]:
        hidden = self.encode(vector)
        return [
            math.tanh(
                self.output_bias[index]
                + sum(
                    self.weights[unit][index] * hidden[unit]
                    for unit in range(self.hidden_dimensions)
                )
            )
            for index in range(self.dimensions)
        ]

    def loss(self, vector: Sequence[float]) -> float:
        values = self._vector(vector)
        output = self.reconstruct(values)
        return sum(
            (predicted - expected) ** 2
            for predicted, expected in zip(output, values)
        ) / self.dimensions

    def train(
        self,
        vector: Sequence[float],
        *,
        quality: float = 0.5,
        epochs: int = 6,
        learning_rate: float = 0.035,
    ) -> NeuralTrainResult:
        values = self._vector(vector)
        epochs = max(1, min(int(epochs), 64))
        learning_rate = max(0.0001, min(float(learning_rate), 0.2))
        effective_rate = learning_rate * (0.25 + 0.75 * clamp(quality))
        before = self.loss(values)

        for _ in range(epochs):
            hidden = self.encode(values)
            output = [
                math.tanh(
                    self.output_bias[index]
                    + sum(
                        self.weights[unit][index] * hidden[unit]
                        for unit in range(self.hidden_dimensions)
                    )
                )
                for index in range(self.dimensions)
            ]
            output_delta = [
                (predicted - expected) * (1.0 - predicted * predicted)
                for predicted, expected in zip(output, values)
            ]
            hidden_delta = [
                (
                    sum(
                        output_delta[index] * self.weights[unit][index]
                        for index in range(self.dimensions)
                    )
                    * (1.0 - hidden[unit] * hidden[unit])
                )
                for unit in range(self.hidden_dimensions)
            ]

            for unit in range(self.hidden_dimensions):
                for index in range(self.dimensions):
                    gradient = (
                        output_delta[index] * hidden[unit]
                        + hidden_delta[unit] * values[index]
                    )
                    gradient = max(-1.0, min(1.0, gradient))
                    self.weights[unit][index] = max(
                        -2.0,
                        min(
                            2.0,
                            self.weights[unit][index]
                            - effective_rate * gradient,
                        ),
                    )
            for unit in range(self.hidden_dimensions):
                self.hidden_bias[unit] -= (
                    effective_rate * max(-1.0, min(1.0, hidden_delta[unit]))
                )
            for index in range(self.dimensions):
                self.output_bias[index] -= (
                    effective_rate
                    * max(-1.0, min(1.0, output_delta[index]))
                )
            self.training_steps += 1

        after = self.loss(values)
        self.last_loss = after
        return NeuralTrainResult(
            loss_before=before,
            loss_after=after,
            epochs=epochs,
            training_steps=self.training_steps,
        )

    def export_state(self) -> dict[str, Any]:
        return {
            "schema_version": self.SCHEMA_VERSION,
            "network_type": "tied-tanh-autoencoder",
            "dimensions": self.dimensions,
            "hidden_dimensions": self.hidden_dimensions,
            "seed": self.seed,
            "weights": [
                [round(value, 12) for value in row]
                for row in self.weights
            ],
            "hidden_bias": [
                round(value, 12) for value in self.hidden_bias
            ],
            "output_bias": [
                round(value, 12) for value in self.output_bias
            ],
            "training_steps": self.training_steps,
            "last_loss": (
                round(self.last_loss, 12)
                if self.last_loss is not None
                else None
            ),
        }

    @classmethod
    def from_state(cls, state: dict[str, Any]) -> "AssociativeNeuralCore":
        if not isinstance(state, dict):
            raise ValueError("neural state must be an object")
        if int(state.get("schema_version", 0)) != cls.SCHEMA_VERSION:
            raise ValueError("unsupported neural state schema")
        dimensions = int(state.get("dimensions", 0))
        hidden_dimensions = int(state.get("hidden_dimensions", 0))
        core = cls(
            dimensions=dimensions,
            hidden_dimensions=hidden_dimensions,
            seed=str(state.get("seed", "project-lumina")),
        )
        weights = state.get("weights")
        hidden_bias = state.get("hidden_bias")
        output_bias = state.get("output_bias")
        if (
            not isinstance(weights, list)
            or len(weights) != hidden_dimensions
            or any(
                not isinstance(row, list) or len(row) != dimensions
                for row in weights
            )
        ):
            raise ValueError("neural weight shape is invalid")
        if not isinstance(hidden_bias, list) or len(hidden_bias) != hidden_dimensions:
            raise ValueError("neural hidden bias shape is invalid")
        if not isinstance(output_bias, list) or len(output_bias) != dimensions:
            raise ValueError("neural output bias shape is invalid")
        core.weights = [
            [core._finite(value, "weight") for value in row]
            for row in weights
        ]
        core.hidden_bias = [
            core._finite(value, "hidden bias") for value in hidden_bias
        ]
        core.output_bias = [
            core._finite(value, "output bias") for value in output_bias
        ]
        core.training_steps = max(0, int(state.get("training_steps", 0)))
        raw_loss = state.get("last_loss")
        core.last_loss = (
            None if raw_loss is None else core._finite(raw_loss, "loss")
        )
        return core

    def fingerprint(self) -> str:
        return sha256_text(canonical_json(self.export_state()))

    def _vector(self, vector: Sequence[float]) -> list[float]:
        if len(vector) != self.dimensions:
            raise ValueError(
                f"neural vector requires {self.dimensions} values"
            )
        return [self._finite(value, "input") for value in vector]

    @staticmethod
    def _finite(value: Any, label: str) -> float:
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError(f"neural {label} must be finite")
        return parsed
