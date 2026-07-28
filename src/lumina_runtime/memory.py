"""Layered, provenance-aware memory retrieval."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Sequence

from .db import Database
from .models import MemoryHit, MemoryKind
from .utils import clamp, cosine_similarity, lexical_overlap, tokenize


@dataclass(frozen=True, slots=True)
class HashingEmbedder:
    """Deterministic local text vectorizer with no model download.

    It is deliberately simple: a signed hashing trick over unigrams and
    adjacent token pairs. Real embedding bridges can replace it later without
    changing the database contract.
    """

    dimensions: int = 256

    def encode(self, text: str) -> list[float]:
        if self.dimensions < 32:
            raise ValueError("embedding dimensions must be at least 32")
        tokens = tokenize(text)
        features = list(tokens)
        features.extend(
            f"{left}::{right}" for left, right in zip(tokens, tokens[1:])
        )
        vector = [0.0] * self.dimensions
        for feature in features:
            digest = hashlib.blake2b(
                feature.encode("utf-8"),
                digest_size=16,
                person=b"lumina-memory",
            ).digest()
            bucket = int.from_bytes(digest[:8], "big") % self.dimensions
            sign = 1.0 if digest[8] & 1 else -1.0
            vector[bucket] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm:
            vector = [value / norm for value in vector]
        return vector


class MemoryService:
    def __init__(
        self,
        database: Database,
        embedder: HashingEmbedder | None = None,
    ):
        self.database = database
        self.embedder = embedder or HashingEmbedder()

    def remember(
        self,
        *,
        workspace_id: str,
        kind: MemoryKind | str,
        title: str,
        content: str,
        confidence: float,
        salience: float,
        tags: Sequence[str] = (),
        session_id: str | None = None,
        source_turn_id: str | None = None,
        requires_review: bool = False,
    ) -> str:
        if not content.strip():
            raise ValueError("memory content cannot be empty")
        kind_value = kind.value if isinstance(kind, MemoryKind) else str(kind)
        embedding = self.embedder.encode(f"{title}\n{content}")
        return self.database.add_memory(
            workspace_id=workspace_id,
            session_id=session_id,
            source_turn_id=source_turn_id,
            kind=kind_value,
            title=title,
            content=content,
            embedding=embedding,
            confidence=clamp(confidence),
            salience=clamp(salience),
            tags=tags,
            review_status="candidate" if requires_review else "accepted",
        )

    def recall(
        self,
        workspace_id: str,
        query: str,
        *,
        kinds: Sequence[MemoryKind | str] | None = None,
        limit: int = 8,
        include_candidates: bool = False,
    ) -> list[MemoryHit]:
        if not query.strip():
            return []
        kind_values = None
        if kinds:
            kind_values = [
                kind.value if isinstance(kind, MemoryKind) else str(kind)
                for kind in kinds
            ]
        states = ("accepted", "candidate") if include_candidates else ("accepted",)
        rows = self.database.list_memory_rows(
            workspace_id,
            kinds=kind_values,
            states=states,
            limit=5000,
        )
        query_vector = self.embedder.encode(query)
        query_tokens = tokenize(query)
        hits: list[MemoryHit] = []
        for row in rows:
            semantic = max(0.0, cosine_similarity(query_vector, row["embedding"]))
            lexical = lexical_overlap(
                query_tokens,
                tokenize(f"{row['title']} {row['content']} {' '.join(row['tags'])}"),
            )
            confidence = float(row["confidence"])
            salience = float(row["salience"])
            score = (
                0.50 * semantic
                + 0.25 * lexical
                + 0.15 * confidence
                + 0.10 * salience
            )
            hits.append(
                MemoryHit(
                    id=row["id"],
                    kind=row["kind"],
                    title=row["title"],
                    content=row["content"],
                    confidence=confidence,
                    salience=salience,
                    source_turn_id=row["source_turn_id"],
                    score=score,
                    tags=row["tags"],
                )
            )
        hits.sort(key=lambda hit: (-hit.score, hit.id))
        return hits[: max(1, min(int(limit), 50))]

    def context_block(
        self,
        workspace_id: str,
        query: str,
        *,
        limit: int = 8,
    ) -> tuple[list[MemoryHit], str]:
        hits = self.recall(workspace_id, query, limit=limit)
        if not hits:
            return [], "No relevant accepted long-term memory was retrieved."
        lines = ["Relevant memory (fallible; source-backed):"]
        for hit in hits:
            lines.append(
                f"- [{hit.kind}; confidence={hit.confidence:.2f}; "
                f"memory_id={hit.id}] {hit.content}"
            )
        return hits, "\n".join(lines)
