from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lumina_runtime.config import load_env_file


class ConfigTests(unittest.TestCase):
    def test_env_file_is_literal_and_does_not_override_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text(
                "LUMINA_TEST_VALUE='literal $HOME value'\n"
                "export LUMINA_TEST_SECOND=two\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"LUMINA_TEST_SECOND": "existing"}, clear=False):
                loaded = load_env_file(path)
                self.assertEqual(loaded, 1)
                self.assertEqual(
                    os.environ["LUMINA_TEST_VALUE"],
                    "literal $HOME value",
                )
                self.assertEqual(os.environ["LUMINA_TEST_SECOND"], "existing")
            os.environ.pop("LUMINA_TEST_VALUE", None)

    def test_env_file_rejects_shell_syntax(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text("not a valid assignment\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_env_file(path)


if __name__ == "__main__":
    unittest.main()
