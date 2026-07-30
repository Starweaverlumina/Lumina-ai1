"""Operator-driven session consolidation for durable, reviewable continuity."""

from __future__ import annotations

from collections import Counter
from typing import Any

from .audit import AuditChain
from .db import Database
from .memory import MemoryService
from .models import MemoryKind
from .utils import sha256_json, tokenize

_SUMMARY_STOPWORDS = {
    "about",
    "after",
    "again",
    "also",
    "and",
    "are",
    "because",
    "been",
    "but",
    "can",
    "could",
    "did",
    "does",
    "for",
    "from",
    "have",
    "how",
    "into",
    "just",
    "like",
    "more",
    "need",
    "not",
    "our",
    "that",
    "the",
    "their",
    "then",
    "there",
    "they",
    "this",
    "through",
    "want",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "will",
    "with",
    "would",
    "you",
    "your",
}


class ContinuityService:
    """Build deterministic summaries and review-gated session memories."""

    def __init__(
        self,
        database: Database,
        memory: MemoryService,
        audit: AuditChain,
    ):
        self.database = database
        self.memory = memory
        self.audit = audit

    def generate_session_summary(
        self,
        *,
        workspace_id: str,
        session_id: str,
        actor: str,
    ) -> dict[str, Any]:
        session = self._session(workspace_id, session_id)
        turns = self.database.list_turns(session_id, limit=2_000)
        if not turns:
            raise ValueError("cannot summarize an empty session")

        source_hash = sha256_json(
            [
                {
                    "id": turn["id"],
                    "sequence_number": turn["sequence_number"],
                    "role": turn["role"],
                    "content": turn["content"],
                }
                for turn in turns
            ]
        )
        topics = self._topics(turns)
        emotions = self.database.list_emotion_signals(
            workspace_id,
            session_id=session_id,
            limit=500,
        )
        curiosities = self.database.list_curiosity_items(
            workspace_id,
            statuses=("open", "researching"),
            session_id=session_id,
            limit=100,
        )
        memories = [
            item
            for item in self.database.list_memory_rows(
                workspace_id,
                states=("accepted", "candidate", "rejected", "superseded"),
                session_id=session_id,
                limit=10_000,
            )
            if "session-summary" not in item["tags"]
        ]
        care = self.database.list_care_records(
            workspace_id,
            review_states=("accepted",),
            session_id=session_id,
            unresolved_only=True,
            limit=1_000,
        )

        user_turns = sum(turn["role"] == "user" for turn in turns)
        assistant_turns = sum(turn["role"] == "assistant" for turn in turns)
        candidate_memories = [
            item for item in memories if item["review_status"] == "candidate"
        ]
        tone = self._tone_summary(emotions)
        follow_up = self._recommended_follow_up(
            candidate_memories=candidate_memories,
            curiosities=curiosities,
            care=care,
        )
        summary_lines = [
            "Session summary (deterministic, source-backed; not a model judgment)",
            f"Session: {self._bounded(session['title'], 300)}",
            (
                f"Source window: {len(turns)} turn(s) "
                f"({user_turns} user, {assistant_turns} assistant); "
                f"SHA-256 {source_hash}."
            ),
            f"Major topics: {', '.join(topics) if topics else 'general conversation'}.",
            f"Emotional tone signals: {tone}.",
            (
                "Key memory records: "
                + (
                    "; ".join(
                        f"{self._bounded(item['title'], 240)} "
                        f"[{item['review_status']}]"
                        for item in memories[:8]
                    )
                    if memories
                    else "none"
                )
                + "."
            ),
            (
                "Unresolved questions: "
                + (
                    "; ".join(
                        self._bounded(item["question"], 240)
                        for item in curiosities[:8]
                    )
                    if curiosities
                    else "none"
                )
                + "."
            ),
            f"Recommended follow-up: {follow_up}",
        ]
        summary = "\n".join(summary_lines)
        self.database.set_session_summary(
            session_id,
            workspace_id=workspace_id,
            summary=summary,
        )
        event_id = self.database.add_event(
            workspace_id=workspace_id,
            session_id=session_id,
            event_type="session_summary_generated",
            summary=(
                f"Generated deterministic summary from {len(turns)} source turn(s)"
            ),
            payload={
                "source_hash": source_hash,
                "source_turn_count": len(turns),
                "first_sequence": turns[0]["sequence_number"],
                "last_sequence": turns[-1]["sequence_number"],
                "candidate_memory_count": len(candidate_memories),
                "open_curiosity_count": len(curiosities),
                "open_care_count": len(care),
                "model_used": None,
            },
        )
        self.audit.append(
            event_type="session_summary_generated",
            actor=actor,
            workspace_id=workspace_id,
            session_id=session_id,
            payload={
                "source_hash": source_hash,
                "source_turn_count": len(turns),
                "event_id": event_id,
                "deterministic": True,
            },
        )
        return {
            "session_id": session_id,
            "summary": summary,
            "source_hash": source_hash,
            "source_turn_count": len(turns),
            "topics": topics,
            "emotion_signal_count": len(emotions),
            "open_curiosity_count": len(curiosities),
            "candidate_memory_count": len(candidate_memories),
            "open_care_count": len(care),
            "event_id": event_id,
        }

    def derive_session_memory(
        self,
        *,
        workspace_id: str,
        session_id: str,
        actor: str,
    ) -> dict[str, Any]:
        session = self._session(workspace_id, session_id)
        summary = self.generate_session_summary(
            workspace_id=workspace_id,
            session_id=session_id,
            actor=actor,
        )
        existing = [
            item
            for item in self.database.list_memory_rows(
                workspace_id,
                kinds=(MemoryKind.EPISODIC.value,),
                states=("accepted", "candidate", "rejected", "superseded"),
                session_id=session_id,
                limit=10_000,
            )
            if "session-summary" in item["tags"]
            and item["content"] == summary["summary"]
        ]
        if existing:
            return {
                "created": False,
                "memory": existing[0],
                "source_hash": summary["source_hash"],
                "requires_review": existing[0]["review_status"] == "candidate",
            }

        turns = self.database.list_turns(session_id, limit=2_000)
        source_turn_id = turns[-1]["id"] if turns else None
        memory_id = self.memory.remember(
            workspace_id=workspace_id,
            session_id=session_id,
            source_turn_id=source_turn_id,
            kind=MemoryKind.EPISODIC,
            title=f"Session summary: {self._bounded(session['title'], 300)}",
            content=summary["summary"],
            confidence=0.82,
            salience=0.75,
            tags=(
                "session-summary",
                "derived",
                f"source-{summary['source_hash'][:16]}",
            ),
            requires_review=True,
        )
        memory = self.database.get_memory(memory_id, workspace_id=workspace_id)
        assert memory is not None
        event_id = self.database.add_event(
            workspace_id=workspace_id,
            session_id=session_id,
            turn_id=source_turn_id,
            event_type="session_memory_derived",
            summary="Created a review-gated episodic memory from the session summary",
            payload={
                "memory_id": memory_id,
                "source_hash": summary["source_hash"],
                "review_status": "candidate",
                "automatic_acceptance": False,
            },
        )
        self.audit.append(
            event_type="session_memory_derived",
            actor=actor,
            workspace_id=workspace_id,
            session_id=session_id,
            payload={
                "memory_id": memory_id,
                "source_hash": summary["source_hash"],
                "event_id": event_id,
                "requires_review": True,
            },
        )
        return {
            "created": True,
            "memory": memory,
            "source_hash": summary["source_hash"],
            "requires_review": True,
            "event_id": event_id,
        }

    def _session(self, workspace_id: str, session_id: str) -> dict[str, Any]:
        session = self.database.get_session(session_id)
        if session is None or session["workspace_id"] != workspace_id:
            raise KeyError(f"unknown session: {session_id}")
        return session

    @staticmethod
    def _topics(turns: list[dict[str, Any]]) -> list[str]:
        counts: Counter[str] = Counter()
        first_seen: dict[str, int] = {}
        position = 0
        for turn in turns:
            if turn["role"] != "user":
                continue
            for token in tokenize(turn["content"]):
                if len(token) < 3 or token in _SUMMARY_STOPWORDS:
                    continue
                counts[token] += 1
                first_seen.setdefault(token, position)
                position += 1
        ordered = sorted(
            counts,
            key=lambda token: (-counts[token], first_seen[token], token),
        )
        return ordered[:6]

    @staticmethod
    def _tone_summary(emotions: list[dict[str, Any]]) -> str:
        if not emotions:
            return "none recorded"
        counts = Counter(item["label"] for item in emotions)
        average = sum(float(item["intensity"]) for item in emotions) / len(emotions)
        labels = ", ".join(
            f"{label} ×{count}"
            for label, count in sorted(
                counts.items(),
                key=lambda item: (-item[1], item[0]),
            )[:12]
        )
        return (
            f"{labels}; mean intensity {average:.2f}; "
            "lexical and fallible, not a clinical inference"
        )

    @staticmethod
    def _recommended_follow_up(
        *,
        candidate_memories: list[dict[str, Any]],
        curiosities: list[dict[str, Any]],
        care: list[dict[str, Any]],
    ) -> str:
        if care:
            return "Review the accepted unresolved care/safety record with the operator."
        if candidate_memories:
            return (
                f"Accept or reject {len(candidate_memories)} pending memory "
                "candidate(s)."
            )
        if curiosities:
            return "Resolve or archive the oldest open curiosity item."
        return "Continue when the operator has new work; no automated action is queued."

    @staticmethod
    def _bounded(value: str, limit: int) -> str:
        clean = " ".join(value.split())
        if len(clean) <= limit:
            return clean
        return clean[: limit - 1].rstrip() + "…"
