from __future__ import annotations

import unittest

from lumina_runtime import crypto


@unittest.skipUnless(
    crypto.available(),
    "optional 'cryptography' package is not installed",
)
class CryptoTests(unittest.TestCase):
    def test_round_trip_recovers_plaintext(self) -> None:
        envelope = crypto.encrypt_bytes(b"lumina secret payload", "correct horse")
        self.assertTrue(crypto.is_encrypted_envelope(envelope))
        self.assertEqual(
            crypto.decrypt_bytes(envelope, "correct horse"),
            b"lumina secret payload",
        )

    def test_empty_plaintext_round_trips(self) -> None:
        envelope = crypto.encrypt_bytes(b"", "a passphrase")
        self.assertEqual(crypto.decrypt_bytes(envelope, "a passphrase"), b"")

    def test_wrong_passphrase_fails_closed(self) -> None:
        envelope = crypto.encrypt_bytes(b"payload", "right")
        with self.assertRaises(crypto.CryptoError):
            crypto.decrypt_bytes(envelope, "wrong")

    def test_tampered_ciphertext_fails_closed(self) -> None:
        envelope = bytearray(crypto.encrypt_bytes(b"payload", "passphrase"))
        envelope[-1] ^= 0xFF
        with self.assertRaises(crypto.CryptoError):
            crypto.decrypt_bytes(bytes(envelope), "passphrase")

    def test_tampered_header_fails_closed(self) -> None:
        envelope = bytearray(crypto.encrypt_bytes(b"payload", "passphrase"))
        envelope[len(envelope) - len(b"payload") - 20] ^= 0x01
        with self.assertRaises(crypto.CryptoError):
            crypto.decrypt_bytes(bytes(envelope), "passphrase")

    def test_truncated_envelope_rejected(self) -> None:
        envelope = crypto.encrypt_bytes(b"payload", "passphrase")
        with self.assertRaises(crypto.CryptoError):
            crypto.decrypt_bytes(envelope[:8], "passphrase")

    def test_non_envelope_bytes_rejected(self) -> None:
        with self.assertRaises(crypto.CryptoError):
            crypto.decrypt_bytes(b"not a lumina envelope at all, just junk", "x")
        self.assertFalse(crypto.is_encrypted_envelope(b"plain zip bytes"))

    def test_empty_passphrase_rejected(self) -> None:
        with self.assertRaises(crypto.CryptoError):
            crypto.encrypt_bytes(b"payload", "")

    def test_two_encryptions_use_distinct_salt_and_nonce(self) -> None:
        first = crypto.encrypt_bytes(b"same plaintext", "same passphrase")
        second = crypto.encrypt_bytes(b"same plaintext", "same passphrase")
        self.assertNotEqual(first, second)

    def test_derive_key_rejects_out_of_range_iterations(self) -> None:
        with self.assertRaises(crypto.CryptoError):
            crypto.derive_key("passphrase", b"0" * 16, iterations=10)
        with self.assertRaises(crypto.CryptoError):
            crypto.derive_key("passphrase", b"0" * 16, iterations=50_000_000)

    def test_derive_key_rejects_wrong_salt_length(self) -> None:
        with self.assertRaises(crypto.CryptoError):
            crypto.derive_key("passphrase", b"short", iterations=200_000)

    def test_generate_passphrase_is_random_and_high_entropy(self) -> None:
        first = crypto.generate_passphrase()
        second = crypto.generate_passphrase()
        self.assertNotEqual(first, second)
        self.assertGreaterEqual(len(first), 32)


class CryptoAvailabilityTests(unittest.TestCase):
    def test_available_matches_import_probe(self) -> None:
        import importlib.util

        self.assertEqual(
            crypto.available(),
            importlib.util.find_spec("cryptography") is not None,
        )


if __name__ == "__main__":
    unittest.main()
