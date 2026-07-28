"""Small deterministic utilities shared across the runtime."""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Iterable, Sequence

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_'’-]*", re.IGNORECASE)
_SECRET_FIELD_RE = re.compile(
    r"(?:api[_-]?key|authorization|password|passwd|secret|token|credential)",
    re.IGNORECASE,
)


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp with second precision."""

    return datetime.now(UTC).replace(microsecond=0).isoformat()


def utc_after(seconds: int | float) -> str:
    return (
        datetime.now(UTC) + timedelta(seconds=float(seconds))
    ).replace(microsecond=0).isoformat()


def parse_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def new_id(prefix: str) -> str:
    """Create a stable-looking, globally unique text identifier."""

    return f"{prefix}_{uuid.uuid4().hex}"


def new_nonce() -> str:
    """Create a high-entropy nonce suitable for single-use proposals."""

    return secrets.token_urlsafe(24)


def canonical_json(value: Any) -> str:
    """Serialize JSON deterministically for hashing and audit receipts."""

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_text(canonical_json(value))


def tokenize(text: str) -> list[str]:
    return [match.group(0).lower().replace("’", "'") for match in _TOKEN_RE.finditer(text)]


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right):
        raise ValueError("vectors must have equal dimensions")
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return dot / (left_norm * right_norm)


def lexical_overlap(query_tokens: Iterable[str], candidate_tokens: Iterable[str]) -> float:
    query = set(query_tokens)
    candidate = set(candidate_tokens)
    if not query or not candidate:
        return 0.0
    return len(query & candidate) / math.sqrt(len(query) * len(candidate))


def redact_secrets(value: Any) -> Any:
    """Recursively redact values stored under secret-looking field names."""

    if isinstance(value, dict):
        return {
            str(key): (
                "[REDACTED]"
                if _SECRET_FIELD_RE.search(str(key))
                else redact_secrets(child)
            )
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [redact_secrets(child) for child in value]
    if isinstance(value, tuple):
        return tuple(redact_secrets(child) for child in value)
    return value


def clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, float(value)))
