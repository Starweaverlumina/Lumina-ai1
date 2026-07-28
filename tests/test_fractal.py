from __future__ import annotations

import unittest
from fractions import Fraction

from lumina_runtime.fractal import (
    FiberAtlas,
    FractalBallConfig,
    InvertedFractalBall,
    KellerFiberMap,
)


class FractalBallTests(unittest.TestCase):
    def test_keller_map_certificate_is_exact(self) -> None:
        self.assertTrue(KellerFiberMap.verify_certificate())
        outputs = [
            KellerFiberMap.project(point)
            for point in KellerFiberMap.WITNESSES
        ]
        self.assertEqual(outputs, [KellerFiberMap.COLLISION_TARGET] * 3)
        samples = (
            (Fraction(0), Fraction(0), Fraction(0)),
            (Fraction(2), Fraction(-3), Fraction(5)),
            (Fraction(7, 5), Fraction(-2, 9), Fraction(11, 3)),
        )
        self.assertTrue(
            all(KellerFiberMap.jacobian_determinant(point) == -2 for point in samples)
        )

    def test_fiber_atlas_preserves_three_colliding_branches(self) -> None:
        atlas = FiberAtlas(precision=8)
        observations = [
            atlas.observe(
                KellerFiberMap.project(point),
                branch_id=f"witness-{index}",
            )
            for index, point in enumerate(KellerFiberMap.WITNESSES, start=1)
        ]
        self.assertEqual([item.ambiguity_count for item in observations], [1, 2, 3])
        self.assertEqual(len(observations[-1].branch_ids), 3)
        self.assertTrue(observations[-1].collision)

    def test_ball_is_deterministic_bounded_and_radial(self) -> None:
        ball = InvertedFractalBall()
        first = ball.process(
            "The same evidence can support multiple hypotheses.",
            "CenterAnchor remembers source provenance.",
        )
        second = ball.process(
            "The same evidence can support multiple hypotheses.",
            "CenterAnchor remembers source provenance.",
        )
        self.assertEqual(first, second)
        self.assertEqual(len(first.shells), 7)
        self.assertEqual(first.anchor_reads, 7)
        self.assertEqual(first.anchor_writes, 7)
        self.assertEqual(len(first.inward_latent), 32)
        self.assertEqual(len(first.radiated_latent), 32)
        self.assertTrue(first.metadata["phase_is_retained"])
        self.assertFalse(first.metadata["projection_is_canonical_memory_key"])
        self.assertTrue(
            all(0.0 <= shell.survivor_fraction <= 1.0 for shell in first.shells)
        )

    def test_lossy_projection_never_merges_branch_identity(self) -> None:
        config = FractalBallConfig(dimensions=32)
        ball = InvertedFractalBall(config)
        signal = [0.02 * ((index % 5) - 2) for index in range(32)]
        anchor = [0.0] * 32
        first = ball.process_vectors(signal, anchor, source_id="branch alpha")
        second = ball.process_vectors(signal, anchor, source_id="branch beta")
        self.assertNotEqual(first.branch_id, second.branch_id)
        self.assertEqual(first.projection_key, second.projection_key)
        self.assertEqual(second.ambiguity_count, 2)
        self.assertEqual(set(second.collision_branch_ids), {first.branch_id, second.branch_id})

    def test_invalid_vector_is_rejected(self) -> None:
        ball = InvertedFractalBall()
        with self.assertRaises(ValueError):
            ball.process_vectors([0.0], [0.0] * 32, source_id="invalid")


if __name__ == "__main__":
    unittest.main()
