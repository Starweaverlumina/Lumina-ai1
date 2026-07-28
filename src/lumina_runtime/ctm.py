"""Bounded CTM-inspired temporal deliberation research module."""

from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass

from .memory import HashingEmbedder
from .models import DeliberationTrace


@dataclass(frozen=True, slots=True)
class CTMConfig:
    input_dimensions: int = 32
    neurons: int = 12
    history_length: int = 6
    min_ticks: int = 3
    max_ticks: int = 12
    stability_threshold: float = 0.012
    seed: int = 1729

    def validate(self) -> None:
        if not 32 <= self.input_dimensions <= 2048:
            raise ValueError("input_dimensions must be between 32 and 2048")
        if not 2 <= self.neurons <= 256:
            raise ValueError("neurons must be between 2 and 256")
        if not 2 <= self.history_length <= 128:
            raise ValueError("history_length must be between 2 and 128")
        if not 1 <= self.min_ticks <= self.max_ticks <= 256:
            raise ValueError("tick bounds are invalid")
        if not 0.0 < self.stability_threshold < 1.0:
            raise ValueError("stability_threshold must be in (0, 1)")


class CTMDeliberator:
    """A deterministic experiment, not a paper-accuracy claim.

    Each neuron has private input and temporal-history parameters. Neuron
    post-activation histories are synchronized into a latent state, and the
    process stops when that state stabilizes after the minimum tick count.
    """

    def __init__(self, config: CTMConfig | None = None):
        self.config = config or CTMConfig()
        self.config.validate()
        randomizer = random.Random(self.config.seed)
        scale = 1.0 / math.sqrt(self.config.input_dimensions)
        self.input_weights = [
            [
                randomizer.uniform(-scale, scale)
                for _ in range(self.config.input_dimensions)
            ]
            for _ in range(self.config.neurons)
        ]
        history_scale = 1.0 / math.sqrt(self.config.history_length)
        self.history_weights = [
            [
                randomizer.uniform(-history_scale, history_scale)
                for _ in range(self.config.history_length)
            ]
            for _ in range(self.config.neurons)
        ]
        self.biases = [
            randomizer.uniform(-0.05, 0.05)
            for _ in range(self.config.neurons)
        ]
        self.embedder = HashingEmbedder(self.config.input_dimensions)

    def deliberate(
        self,
        text: str,
        *,
        ambiguity_count: int = 1,
    ) -> DeliberationTrace:
        if ambiguity_count < 1:
            raise ValueError("ambiguity_count must be at least 1")
        ambiguity_ticks = math.ceil(math.log2(ambiguity_count))
        effective_min_ticks = min(
            self.config.max_ticks,
            self.config.min_ticks + ambiguity_ticks,
        )
        inputs = self.embedder.encode(text)
        pre_histories = [
            deque([0.0] * self.config.history_length, maxlen=self.config.history_length)
            for _ in range(self.config.neurons)
        ]
        post_histories = [
            deque([0.0] * self.config.history_length, maxlen=self.config.history_length)
            for _ in range(self.config.neurons)
        ]
        previous_latent = [0.0] * self.config.neurons
        stability = 1.0
        latent = previous_latent
        sync_matrix: list[list[float]] = []
        ticks = 0
        for tick in range(1, self.config.max_ticks + 1):
            posts: list[float] = []
            for index in range(self.config.neurons):
                sensory = sum(
                    weight * value
                    for weight, value in zip(self.input_weights[index], inputs)
                )
                temporal = sum(
                    weight * value
                    for weight, value in zip(
                        self.history_weights[index],
                        pre_histories[index],
                    )
                )
                feedback = 0.15 * previous_latent[index]
                pre = sensory + temporal + feedback + self.biases[index]
                post = math.tanh(pre)
                pre_histories[index].append(pre)
                post_histories[index].append(post)
                posts.append(post)
            sync_matrix = self._synchronize(post_histories)
            latent = [
                sum(row) / len(row)
                for row in sync_matrix
            ]
            stability = sum(
                abs(current - previous)
                for current, previous in zip(latent, previous_latent)
            ) / len(latent)
            previous_latent = latent
            ticks = tick
            if (
                tick >= effective_min_ticks
                and stability <= self.config.stability_threshold
            ):
                break
        confidence = max(0.0, min(1.0, 1.0 - stability))
        return DeliberationTrace(
            engine="ctm-inspired-v1",
            ticks=ticks,
            confidence=confidence,
            stability=stability,
            summary=(
                f"CTM-inspired deliberation used {ticks} internal tick(s); "
                f"latent stability delta {stability:.6f}."
            ),
            latent=latent,
            metadata={
                "paper_accurate": False,
                "neurons": self.config.neurons,
                "history_length": self.config.history_length,
                "ambiguity_count": ambiguity_count,
                "effective_min_ticks": effective_min_ticks,
                "synchronization_shape": [
                    len(sync_matrix),
                    len(sync_matrix[0]) if sync_matrix else 0,
                ],
            },
        )

    @staticmethod
    def _synchronize(
        histories: list[deque[float]],
    ) -> list[list[float]]:
        length = len(histories[0])
        matrix: list[list[float]] = []
        for left in histories:
            row: list[float] = []
            for right in histories:
                similarity = sum(a * b for a, b in zip(left, right)) / length
                row.append(math.tanh(similarity))
            matrix.append(row)
        return matrix
