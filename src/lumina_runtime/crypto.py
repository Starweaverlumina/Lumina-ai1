"""Passphrase-sealed, authenticated encryption for Lumina backup archives.

Scope (deliberately narrow — see PROJECT_LEDGER.md LUM-027 and
docs/GAP_AUDIT_0.3.md rank 17): this module seals exported
``.luminabackup`` archives at rest. It does not encrypt the live
New Light Nexus SQLite file in place (that database is written
continuously by many call sites; transparent encryption of an
open, WAL-mode SQLite file would require an encrypted VFS or
full-disk/volume encryption, which is out of scope for this
increment and is left to the operator's host). It also does not
implement multi-user identity, which is the other half of gap
rank 17 and remains open.

Construction
------------
AES-256-GCM (authenticated encryption with associated data) with a
key derived from an operator passphrase using PBKDF2-HMAC-SHA256.
Encrypt-then-authenticate is provided by GCM itself: a corrupted or
truncated envelope, or a wrong passphrase, always fails closed with
``CryptoError`` rather than returning tampered plaintext.

Envelope layout (all integers big-endian, all lengths fixed):

    magic (12 bytes) | version (1 byte) | iterations (4 bytes)
    | salt (16 bytes) | nonce (12 bytes) | AES-GCM ciphertext+tag

The magic bytes are also passed as AEAD associated data, so an
envelope cannot be truncated to the header and re-purposed for a
different payload without detection.

Dependency posture
-------------------
Lumina has no mandatory third-party dependency (see docs/ARCHITECTURE.md
and ``config.py``). This module depends on the optional ``cryptography``
package, installed via the ``crypto`` extra
(``pip install -e '.[crypto]'``). Every entry point below fails closed
with :class:`CryptoUnavailable` when the package is absent — there is no
silent fallback to a weaker, hand-rolled cipher.
"""

from __future__ import annotations

import importlib.util
import os
import secrets
import struct

_MAGIC = b"LuminaEncV1\x00"
_VERSION = 1
_SALT_LEN = 16
_NONCE_LEN = 12
_KEY_LEN = 32  # AES-256
_MIN_ITERATIONS = 200_000
_MAX_ITERATIONS = 5_000_000
_DEFAULT_ITERATIONS = 600_000
_HEADER_LEN = len(_MAGIC) + 1 + 4 + _SALT_LEN + _NONCE_LEN


class CryptoError(RuntimeError):
    """Raised for encryption/decryption failures, including bad passphrases."""


class CryptoUnavailable(CryptoError):
    """Raised when the optional ``cryptography`` package is not installed."""


def available() -> bool:
    """Report whether the optional encryption dependency is installed."""

    return importlib.util.find_spec("cryptography") is not None


def _require_cryptography():
    if not available():
        raise CryptoUnavailable(
            "encryption at rest requires the optional 'cryptography' "
            "package; install it with: pip install -e '.[crypto]'"
        )
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    return AESGCM, PBKDF2HMAC, hashes, InvalidTag


def derive_key(
    passphrase: str,
    salt: bytes,
    iterations: int = _DEFAULT_ITERATIONS,
) -> bytes:
    """Derive a 32-byte AES-256 key from a passphrase with PBKDF2-HMAC-SHA256."""

    if not passphrase:
        raise CryptoError("passphrase must not be empty")
    if len(salt) != _SALT_LEN:
        raise CryptoError(f"salt must be exactly {_SALT_LEN} bytes")
    if not (_MIN_ITERATIONS <= iterations <= _MAX_ITERATIONS):
        raise CryptoError(
            "iteration count must be between "
            f"{_MIN_ITERATIONS} and {_MAX_ITERATIONS}"
        )
    _, PBKDF2HMAC, hashes, _ = _require_cryptography()
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=_KEY_LEN,
        salt=salt,
        iterations=iterations,
    )
    return kdf.derive(passphrase.encode("utf-8"))


def generate_passphrase() -> str:
    """Generate a random, high-entropy passphrase using the OS CSPRNG.

    Convenience helper for operators who have no passphrase of their own;
    never used implicitly — callers must persist the returned value
    themselves, since Lumina never stores a backup passphrase.
    """

    return secrets.token_urlsafe(32)


def is_encrypted_envelope(data: bytes) -> bool:
    """Sniff whether ``data`` begins with a Lumina encryption envelope."""

    return data[: len(_MAGIC)] == _MAGIC


def encrypt_bytes(
    plaintext: bytes,
    passphrase: str,
    *,
    iterations: int = _DEFAULT_ITERATIONS,
) -> bytes:
    """Seal ``plaintext`` into a self-describing, authenticated envelope."""

    AESGCM, _, _, _ = _require_cryptography()
    salt = os.urandom(_SALT_LEN)
    nonce = os.urandom(_NONCE_LEN)
    key = derive_key(passphrase, salt, iterations)
    header = _MAGIC + bytes([_VERSION]) + struct.pack(">I", iterations) + salt + nonce
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, header)
    return header + ciphertext


def decrypt_bytes(envelope: bytes, passphrase: str) -> bytes:
    """Open an envelope produced by :func:`encrypt_bytes`.

    Raises :class:`CryptoError` for any truncated, malformed, tampered, or
    wrong-passphrase envelope. Never returns unauthenticated plaintext.
    """

    AESGCM, _, _, InvalidTag = _require_cryptography()
    if len(envelope) < _HEADER_LEN:
        raise CryptoError("encrypted envelope is truncated")
    if not is_encrypted_envelope(envelope):
        raise CryptoError("not a recognized Lumina-encrypted envelope")
    offset = len(_MAGIC)
    version = envelope[offset]
    offset += 1
    if version != _VERSION:
        raise CryptoError(f"unsupported envelope version: {version}")
    (iterations,) = struct.unpack(">I", envelope[offset : offset + 4])
    offset += 4
    salt = envelope[offset : offset + _SALT_LEN]
    offset += _SALT_LEN
    nonce = envelope[offset : offset + _NONCE_LEN]
    offset += _NONCE_LEN
    header = envelope[:offset]
    ciphertext = envelope[offset:]
    key = derive_key(passphrase, salt, iterations)
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, header)
    except InvalidTag as exc:
        raise CryptoError(
            "decryption failed: wrong passphrase or corrupted archive"
        ) from exc
