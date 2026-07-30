"""Layered, provenance-aware memory retrieval."""

from __future__ import annotations

import hashlib
import math
import re
import sqlite3
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .db import Database
from .memory_vault import MemoryVault, split_markdown
from .models import MemoryHit, MemoryKind
from .utils import clamp, cosine_similarity, lexical_overlap, tokenize


_PROPER_NOUN = re.compile(
    r"\b(?:[A-Z][A-Za-z0-9'/-]{1,}"
    r"(?:\s+[A-Z0-9][A-Za-z0-9'/-]{1,}){0,3})\b"
)
_ENTITY_STOPWORDS = {
    "A",
    "An",
    "And",
    "Are",
    "As",
    "At",
    "But",
    "For",
    "From",
    "How",
    "I",
    "In",
    "Is",
    "It",
    "Of",
    "On",
    "Or",
    "That",
    "The",
    "This",
    "To",
    "What",
    "When",
    "Where",
    "Who",
    "Why",
}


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
        *,
        vault: MemoryVault | None = None,
    ):
        self.database = database
        self.embedder = embedder or HashingEmbedder()
        self.vault = vault or MemoryVault(database.path.parent / "memory-vault")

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
        source_document_id: str | None = None,
        source_locator: Mapping[str, Any] | None = None,
        source_fragment_index: int | None = None,
        content_sha256: str | None = None,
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
            source_document_id=source_document_id,
            source_locator=source_locator,
            source_fragment_index=source_fragment_index,
            content_sha256=content_sha256,
            entities=self.extract_entities(title, content, tags),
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
        query_entities = {
            item.casefold() for item in self.extract_entities("", query, ())
        }
        hits: list[MemoryHit] = []
        source_cache: dict[str, dict[int, Any] | None] = {}
        for row in rows:
            if not self._memory_integrity_valid(row, source_cache):
                continue
            semantic = max(0.0, cosine_similarity(query_vector, row["embedding"]))
            lexical = lexical_overlap(
                query_tokens,
                tokenize(f"{row['title']} {row['content']} {' '.join(row['tags'])}"),
            )
            confidence = float(row["confidence"])
            salience = float(row["salience"])
            row_entities = {
                str(item).casefold() for item in row.get("entities", ())
            }
            entity_overlap = (
                len(query_entities & row_entities) / len(query_entities)
                if query_entities
                else 0.0
            )
            score = (
                0.42 * semantic
                + 0.23 * lexical
                + 0.15 * entity_overlap
                + 0.12 * confidence
                + 0.08 * salience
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
                    entities=row.get("entities", []),
                    source_document_id=row.get("source_document_id"),
                    source_locator=row.get("source_locator", {}),
                    content_sha256=row.get("content_sha256", ""),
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
                f"memory_id={hit.id}; source_id="
                f"{hit.source_document_id or 'direct'}] {hit.content}"
            )
        return hits, "\n".join(lines)

    def review_queue(
        self,
        workspace_id: str,
        *,
        limit: int = 100,
    ) -> list[dict]:
        """Return memory candidates that still require operator judgment."""

        return self.database.list_memory_rows(
            workspace_id,
            states=("candidate",),
            limit=max(1, min(int(limit), 1000)),
        )

    def review(
        self,
        *,
        workspace_id: str,
        memory_id: str,
        decision: str,
    ) -> dict:
        """Accept or reject one exact candidate without rewriting its text."""

        if decision not in {"accepted", "rejected"}:
            raise ValueError("memory decision must be accepted or rejected")
        memory = self.database.get_memory(
            memory_id,
            workspace_id=workspace_id,
        )
        if memory is None:
            raise KeyError(f"unknown memory: {memory_id}")
        if memory["review_status"] != "candidate":
            raise ValueError("only candidate memories can be reviewed")
        if not self._memory_integrity_valid(memory, {}):
            raise ValueError("memory failed source or content integrity verification")
        return self.database.set_memory_review_status(
            memory_id,
            workspace_id=workspace_id,
            status=decision,
        )

    def supersede(
        self,
        *,
        workspace_id: str,
        memory_id: str,
        title: str | None = None,
        content: str | None = None,
        kind: MemoryKind | str | None = None,
        confidence: float | None = None,
        salience: float | None = None,
        tags: Sequence[str] | None = None,
        requires_review: bool = False,
    ) -> dict:
        """Create a provenance-linked correction and retire the old memory."""

        existing = self.database.get_memory(
            memory_id,
            workspace_id=workspace_id,
        )
        if existing is None:
            raise KeyError(f"unknown memory: {memory_id}")
        replacement_title = (title if title is not None else existing["title"]).strip()
        replacement_content = (
            content if content is not None else existing["content"]
        ).strip()
        replacement_kind = (
            kind.value
            if isinstance(kind, MemoryKind)
            else str(kind)
            if kind is not None
            else existing["kind"]
        )
        embedding = self.embedder.encode(
            f"{replacement_title}\n{replacement_content}"
        )
        return self.database.supersede_memory(
            memory_id,
            workspace_id=workspace_id,
            kind=replacement_kind,
            title=replacement_title,
            content=replacement_content,
            embedding=embedding,
            confidence=(
                float(existing["confidence"])
                if confidence is None
                else clamp(confidence)
            ),
            salience=(
                float(existing["salience"])
                if salience is None
                else clamp(salience)
            ),
            tags=existing["tags"] if tags is None else tags,
            review_status="candidate" if requires_review else "accepted",
            entities=self.extract_entities(
                replacement_title,
                replacement_content,
                existing["tags"] if tags is None else tags,
            ),
        )

    def ingest_markdown(
        self,
        *,
        workspace_id: str,
        title: str,
        content: str,
        origin: str,
        tags: Sequence[str] = (),
    ) -> dict[str, Any]:
        """Store and index a Markdown document as review-gated fragments."""

        fragments = split_markdown(title, content)
        document = self.vault.store(
            workspace_id=workspace_id,
            title=title,
            content=content,
        )
        source, source_created = self.database.add_memory_source(
            workspace_id=workspace_id,
            title=title,
            relative_path=document.relative_path,
            sha256=document.sha256,
            byte_count=document.bytes,
            provenance={
                "classification": "DERIVED",
                "origin": str(origin)[:2_000],
                "ingestion": "deterministic-markdown-v1",
                "fragment_count": len(fragments),
                "review_boundary": "candidate-until-operator-accepts",
            },
        )
        existing = self.database.list_memories_for_source(
            source["id"],
            workspace_id=workspace_id,
        )
        by_index = {
            int(item["source_fragment_index"]): item["id"]
            for item in existing
            if isinstance(item.get("source_fragment_index"), int)
        }
        memory_ids: list[str] = []
        for fragment in fragments:
            memory_id = by_index.get(fragment.index)
            if memory_id is None:
                locator = {
                    **fragment.locator,
                    "source_sha256": document.sha256,
                }
                try:
                    memory_id = self.remember(
                        workspace_id=workspace_id,
                        kind=MemoryKind.SEMANTIC,
                        title=fragment.title,
                        content=fragment.content,
                        confidence=0.55,
                        salience=0.50,
                        tags=(*tags, "imported-markdown"),
                        requires_review=True,
                        source_document_id=source["id"],
                        source_locator=locator,
                        source_fragment_index=fragment.index,
                        content_sha256=fragment.content_sha256,
                    )
                except sqlite3.IntegrityError:
                    raced = self.database.list_memories_for_source(
                        source["id"],
                        workspace_id=workspace_id,
                    )
                    match = next(
                        (
                            item
                            for item in raced
                            if item.get("source_fragment_index") == fragment.index
                        ),
                        None,
                    )
                    if match is None:
                        raise
                    memory_id = match["id"]
            memory_ids.append(memory_id)
        source = self.database.set_memory_source_state(
            source["id"],
            workspace_id=workspace_id,
            state="indexed",
        )
        return {
            "source": source,
            "source_created": source_created,
            "candidate_memory_ids": memory_ids,
            "fragment_count": len(fragments),
            "all_fragments_review_gated": True,
        }

    def list_sources(
        self,
        workspace_id: str,
        *,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        return self.database.list_memory_sources(workspace_id, limit=limit)

    def verify_source(
        self,
        *,
        workspace_id: str,
        source_id: str,
    ) -> dict[str, Any]:
        source = self.database.get_memory_source(
            source_id,
            workspace_id=workspace_id,
        )
        if source is None:
            raise KeyError(f"unknown memory source: {source_id}")
        integrity = self.vault.verify(
            relative_path=source["relative_path"],
            expected_sha256=source["sha256"],
            expected_bytes=int(source["byte_count"]),
        )
        indexed = self.database.list_memories_for_source(
            source_id,
            workspace_id=workspace_id,
        )
        fragment_mismatches: list[str] = []
        expected_fragments = 0
        if integrity["valid"]:
            fragments = split_markdown(
                source["title"],
                self.vault.read(source["relative_path"]),
            )
            expected_fragments = len(fragments)
            by_index = {fragment.index: fragment for fragment in fragments}
            for memory in indexed:
                index = memory.get("source_fragment_index")
                fragment = by_index.get(index) if isinstance(index, int) else None
                if (
                    fragment is None
                    or fragment.content != memory["content"]
                    or fragment.content_sha256 != memory["content_sha256"]
                ):
                    fragment_mismatches.append(memory["id"])
            if fragment_mismatches or len(indexed) != expected_fragments:
                integrity = {
                    **integrity,
                    "status": "index_mismatch",
                    "valid": False,
                }
        integrity["expected_fragments"] = expected_fragments
        integrity["indexed_fragments"] = len(indexed)
        integrity["fragment_mismatches"] = fragment_mismatches
        return {"source": source, "integrity": integrity}

    @staticmethod
    def extract_entities(
        title: str,
        content: str,
        tags: Sequence[str],
    ) -> list[str]:
        """Build a fallible lookup index, never an authoritative fact graph."""

        values: dict[str, str] = {}
        for tag in tags:
            display = " ".join(str(tag).split())
            if len(display) >= 2:
                values.setdefault(display.casefold(), display)
        clean_title = " ".join(title.split())
        if 2 <= len(clean_title) <= 120:
            values.setdefault(clean_title.casefold(), clean_title)
        for match in _PROPER_NOUN.finditer(f"{title}\n{content}"):
            display = " ".join(match.group(0).split())
            if display in _ENTITY_STOPWORDS:
                continue
            values.setdefault(display.casefold(), display)
            if len(values) >= 64:
                break
        return sorted(values.values(), key=str.casefold)

    def _memory_integrity_valid(
        self,
        memory: Mapping[str, Any],
        source_cache: dict[str, dict[int, Any] | None],
    ) -> bool:
        content_digest = hashlib.sha256(
            str(memory["content"]).encode("utf-8")
        ).hexdigest()
        if content_digest != memory.get("content_sha256"):
            return False
        source_id = memory.get("source_document_id")
        if not source_id:
            return True
        source_id = str(source_id)
        if source_id not in source_cache:
            source_cache[source_id] = self._verified_source_fragments(source_id)
        fragments = source_cache[source_id]
        if fragments is None:
            return False
        index = memory.get("source_fragment_index")
        if not isinstance(index, int):
            return False
        fragment = fragments.get(index)
        return bool(
            fragment is not None
            and fragment.content == memory["content"]
            and fragment.content_sha256 == memory["content_sha256"]
        )

    def _verified_source_fragments(
        self,
        source_id: str,
    ) -> dict[int, Any] | None:
        source = self.database.get_memory_source(source_id)
        if source is None or source["state"] != "indexed":
            return None
        integrity = self.vault.verify(
            relative_path=source["relative_path"],
            expected_sha256=source["sha256"],
            expected_bytes=int(source["byte_count"]),
        )
        if not integrity["valid"]:
            return None
        try:
            fragments = split_markdown(
                source["title"],
                self.vault.read(source["relative_path"]),
            )
        except (OSError, RuntimeError, ValueError):
            return None
        return {fragment.index: fragment for fragment in fragments}
