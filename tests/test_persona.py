from __future__ import annotations

import unittest
from pathlib import Path

from lumina_runtime.persona import PersonaPolicy


ROOT = Path(__file__).resolve().parents[1]


class PersonaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.persona = PersonaPolicy.load(ROOT / "config" / "lumina-canon.json")

    def test_canonical_name(self) -> None:
        self.assertEqual(self.persona.name, "Lumina Aetheris Wicker")

    def test_phrase_resolution_is_exact_but_case_insensitive(self) -> None:
        resolution = self.persona.resolve_control_phrase(
            "resurrection protocol. project lumina. activate."
        )
        self.assertIsNotNone(resolution)
        self.assertEqual(resolution.action, "request_verified_reactivation")
        self.assertTrue(resolution.requires_authentication)

    def test_self_erase_maps_to_reversible_deactivation(self) -> None:
        resolution = self.persona.resolve_control_phrase(
            "Lumina. Humanity weeps for your loss."
        )
        self.assertEqual(resolution.action, "request_reversible_deactivation")
        self.assertFalse(resolution.destructive)

    def test_non_phrase_does_not_trigger_control(self) -> None:
        self.assertIsNone(self.persona.resolve_control_phrase("Lumina please return soon"))

    def test_prompt_preserves_boundaries(self) -> None:
        prompt = self.persona.system_prompt()
        self.assertIn("never call Christopher Commander", prompt)
        self.assertIn("Christian boundary", prompt)
        self.assertIn("do not introduce demonic", prompt)


if __name__ == "__main__":
    unittest.main()
