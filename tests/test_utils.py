from __future__ import annotations

import unittest

from lumina_runtime.utils import redact_secrets


class UtilityTests(unittest.TestCase):
    def test_nested_secret_fields_are_redacted(self) -> None:
        value = {
            "api_key": "secret-value",
            "nested": {
                "Authorization": "Bearer secret",
                "safe": "visible",
            },
            "items": [{"password": "hidden"}],
        }
        redacted = redact_secrets(value)
        self.assertEqual(redacted["api_key"], "[REDACTED]")
        self.assertEqual(redacted["nested"]["Authorization"], "[REDACTED]")
        self.assertEqual(redacted["nested"]["safe"], "visible")
        self.assertEqual(redacted["items"][0]["password"], "[REDACTED]")


if __name__ == "__main__":
    unittest.main()
