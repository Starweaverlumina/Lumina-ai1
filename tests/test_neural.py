from __future__ import annotations

import math
import unittest

from lumina_runtime.neural import AssociativeNeuralCore


class NeuralCoreTests(unittest.TestCase):
    def test_initialization_is_deterministic(self) -> None:
        first = AssociativeNeuralCore(
            dimensions=32,
            hidden_dimensions=8,
            seed="lumina",
        )
        second = AssociativeNeuralCore(
            dimensions=32,
            hidden_dimensions=8,
            seed="lumina",
        )
        self.assertEqual(first.fingerprint(), second.fingerprint())
        self.assertEqual(first.encode([0.1] * 32), second.encode([0.1] * 32))

    def test_training_reduces_reconstruction_loss(self) -> None:
        core = AssociativeNeuralCore(
            dimensions=32,
            hidden_dimensions=8,
            seed="training",
        )
        vector = [0.0] * 32
        vector[2] = 0.8
        vector[9] = -0.6
        result = core.train(vector, quality=0.9, epochs=12)
        self.assertLess(result.loss_after, result.loss_before)
        self.assertEqual(result.training_steps, 12)
        self.assertEqual(len(core.encode(vector)), 8)

    def test_checkpoint_round_trip_preserves_network(self) -> None:
        core = AssociativeNeuralCore(
            dimensions=32,
            hidden_dimensions=8,
            seed="checkpoint",
        )
        vector = [math.sin(index) / 5.0 for index in range(32)]
        core.train(vector, quality=1.0)
        restored = AssociativeNeuralCore.from_state(core.export_state())
        self.assertEqual(restored.fingerprint(), core.fingerprint())
        for left, right in zip(restored.encode(vector), core.encode(vector)):
            self.assertAlmostEqual(left, right, places=9)

    def test_rejects_non_finite_or_wrong_shape_input(self) -> None:
        core = AssociativeNeuralCore(dimensions=32, hidden_dimensions=8)
        with self.assertRaises(ValueError):
            core.encode([0.0] * 31)
        bad = [0.0] * 32
        bad[0] = float("nan")
        with self.assertRaises(ValueError):
            core.train(bad)

    def test_rejects_checkpoint_with_zero_hidden_dimensions(self) -> None:
        core = AssociativeNeuralCore(dimensions=32, hidden_dimensions=8)
        state = dict(
            core.export_state(),
            hidden_dimensions=0,
            weights=[],
            hidden_bias=[],
        )
        with self.assertRaises(ValueError):
            AssociativeNeuralCore.from_state(state)

    def test_explicit_hidden_dimensions_is_not_treated_as_unset(self) -> None:
        with self.assertRaises(ValueError):
            AssociativeNeuralCore(dimensions=32, hidden_dimensions=0)


if __name__ == "__main__":
    unittest.main()
