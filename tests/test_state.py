from __future__ import annotations

import unittest

from lumina_runtime.models import MemoryKind
from lumina_runtime.state import StateBuilder


class MemoryCandidateTests(unittest.TestCase):
    def _saved_facts(self, text: str) -> list[str]:
        candidates = StateBuilder._memory_candidates(text)
        return [
            candidate.content
            for candidate in candidates
            if candidate.kind == MemoryKind.SEMANTIC
            and candidate.title == "Explicitly saved fact"
        ]

    def test_negated_remember_is_not_saved(self) -> None:
        self.assertEqual(
            self._saved_facts(
                "Please don't remember that I told you about my medication."
            ),
            [],
        )

    def test_negated_save_is_not_saved(self) -> None:
        self.assertEqual(
            self._saved_facts("Do not save that I was at the clinic today."),
            [],
        )

    def test_never_remember_is_not_saved(self) -> None:
        self.assertEqual(
            self._saved_facts("Never remember that I mentioned my ex's name."),
            [],
        )

    def test_positive_remember_is_still_saved(self) -> None:
        self.assertEqual(
            self._saved_facts("Remember that my favorite color is blue."),
            ["my favorite color is blue"],
        )

    def test_positive_save_is_still_saved(self) -> None:
        self.assertEqual(
            self._saved_facts("Please save that my project deadline is Friday."),
            ["my project deadline is Friday"],
        )

    def test_do_not_forget_idiom_is_still_saved(self) -> None:
        self.assertEqual(
            self._saved_facts("Do not forget that the meeting moved to 3pm."),
            ["the meeting moved to 3pm"],
        )


if __name__ == "__main__":
    unittest.main()
