"""Pre-state and post-state derivation."""

from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any

from .ctm import CTMDeliberator
from .db import Database
from .fractal import InvertedFractalBall
from .guardian import GuardianService
from .memory import MemoryService
from .models import MemoryCandidate, MemoryKind, PostState, PreState
from .persona import PersonaPolicy
from .utils import clamp, tokenize

_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "but",
    "by",
    "for",
    "from",
    "how",
    "i",
    "in",
    "is",
    "it",
    "me",
    "my",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "we",
    "what",
    "with",
    "you",
}

_EMOTIONS = {
    "excited": {"excited", "awesome", "badass", "great", "love", "dope"},
    "frustrated": {"frustrated", "angry", "mad", "annoyed", "sigh", "damn"},
    "sad": {"sad", "hurt", "loss", "grief", "cry", "tired"},
    "anxious": {"anxious", "worried", "afraid", "nervous", "scared"},
}


class StateBuilder:
    def __init__(
        self,
        database: Database,
        memory: MemoryService,
        persona: PersonaPolicy,
        deliberator: CTMDeliberator | None = None,
        guardian: GuardianService | None = None,
        fractal_ball: InvertedFractalBall | None = None,
    ):
        self.database = database
        self.memory = memory
        self.persona = persona
        self.deliberator = deliberator
        self.guardian = guardian
        self.fractal_ball = fractal_ball

    def build_pre_state(
        self,
        *,
        workspace_id: str,
        session_id: str,
        user_input: str,
    ) -> PreState:
        recent_turns = self.database.list_turns(session_id, limit=24)
        memories = self.memory.recall(workspace_id, user_input, limit=8)
        guardian_recalls = []
        if self.guardian is not None:
            guardian_recalls = [
                asdict(item)
                for item in self.guardian.recall(
                    workspace_id=workspace_id,
                    namespace="project-lumina",
                    query=user_input,
                    limit=3,
                )
                if item.score >= 0.15
            ]
        profile = self.database.list_profile_facts(workspace_id)
        control = self.persona.resolve_control_phrase(user_input)
        anchor_context = self._anchor_context(
            memories,
            guardian_recalls,
            profile,
        )
        fractal = (
            self.fractal_ball.process(user_input, anchor_context)
            if self.fractal_ball is not None
            else None
        )
        deliberation = (
            self.deliberator.deliberate(
                user_input,
                ambiguity_count=fractal.ambiguity_count if fractal else 1,
            )
            if self.deliberator is not None
            else None
        )
        topic = self._topic(user_input)
        summary_lines = [
            f"Topic: {topic}.",
            f"Recent turns available: {len(recent_turns)}.",
            f"Relevant accepted memories: {len(memories)}.",
            f"Explicit Guardian examples recalled: {len(guardian_recalls)}.",
            f"Active profile facts: {len(profile)}.",
        ]
        if control:
            summary_lines.append(
                f"Canonical control phrase resolved to {control.action}; "
                f"authentication required: {control.requires_authentication}."
            )
        if deliberation:
            summary_lines.append(deliberation.summary)
        if fractal:
            summary_lines.append(
                f"Branch-aware inverted fractal ball ran {fractal.anchor_reads} "
                f"radial shell read/write cycle(s); fiber ambiguity "
                f"{fractal.ambiguity_count}."
            )
        return PreState(
            session_id=session_id,
            topic=topic,
            recent_turns=recent_turns,
            memories=memories,
            guardian_recalls=guardian_recalls,
            profile=profile,
            control_action=control.action if control else None,
            deliberation=deliberation,
            fractal=fractal,
            summary=" ".join(summary_lines),
        )

    def build_post_state(
        self,
        *,
        user_input: str,
        assistant_text: str,
    ) -> PostState:
        candidates = self._memory_candidates(user_input)
        emotion_label, intensity = self._emotion(user_input)
        curiosity = user_input.strip() if user_input.strip().endswith("?") else None
        return PostState(
            summary=(
                f"Generated {len(assistant_text)} response characters; "
                f"derived {len(candidates)} long-term memory candidate(s)"
                + (f"; detected {emotion_label} tone." if emotion_label else ".")
            ),
            memory_candidates=candidates,
            emotion_label=emotion_label,
            emotion_intensity=intensity,
            curiosity=curiosity,
        )

    @staticmethod
    def pre_state_payload(state: PreState) -> dict[str, Any]:
        payload = asdict(state)
        payload["memories"] = [asdict(hit) for hit in state.memories]
        return payload

    @staticmethod
    def post_state_payload(state: PostState) -> dict[str, Any]:
        return asdict(state)

    @staticmethod
    def _topic(text: str) -> str:
        tokens = [token for token in tokenize(text) if token not in _STOPWORDS]
        return " ".join(tokens[:5]) or "general"

    @staticmethod
    def _emotion(text: str) -> tuple[str | None, float]:
        tokens = set(tokenize(text))
        scored = [
            (label, len(tokens & words))
            for label, words in _EMOTIONS.items()
            if tokens & words
        ]
        if not scored:
            return None, 0.0
        label, count = max(scored, key=lambda item: (item[1], item[0]))
        return label, clamp(0.45 + 0.15 * count)

    @staticmethod
    def _anchor_context(
        memories,
        guardian_recalls: list[dict[str, Any]],
        profile: list[dict[str, Any]],
    ) -> str:
        """Build a bounded, source-derived CenterAnchor snapshot."""

        parts = [hit.content for hit in memories[:8]]
        parts.extend(
            str(item.get("response_text", ""))
            for item in guardian_recalls[:3]
        )
        parts.extend(
            str(item.get("value", ""))
            for item in profile[:12]
        )
        return "\n".join(part for part in parts if part)[:12_000]

    _NEGATIONS = (
        "don't", "do not", "won't", "will not", "never", "can't", "cannot",
        "shouldn't", "wouldn't", "doesn't", "didn't", "isn't", "aren't",
        "haven't", "hasn't", "not",
    )
    _NEGATION_GUARD = "".join(
        f"(?<!{re.escape(word)} )" for word in _NEGATIONS
    )

    @classmethod
    def _memory_candidates(cls, text: str) -> list[MemoryCandidate]:
        normalized = re.sub(r"\s+", " ", text).strip()
        candidates: list[MemoryCandidate] = []
        # "do not forget" is a fixed idiom meaning "please remember," so it is
        # matched on its own and is not subject to the negation guard that
        # protects "remember"/"save" (e.g. "don't remember that ...").
        remember = re.search(
            rf"\b{cls._NEGATION_GUARD}(?:remember|save)(?:\s+that)?\s+(.+)"
            r"|\bdo not forget(?:\s+that)?\s+(.+)",
            normalized,
            re.IGNORECASE,
        )
        if remember:
            content = (remember.group(1) or remember.group(2) or "").strip(" .")
            if content:
                candidates.append(
                    MemoryCandidate(
                        kind=MemoryKind.SEMANTIC,
                        title="Explicitly saved fact",
                        content=content,
                        confidence=0.98,
                        salience=0.9,
                        tags=["explicit", "user-saved"],
                    )
                )
        preference = re.search(
            r"\bI\s+(?:really\s+)?(?:prefer|like|love|want)\s+(.+)",
            normalized,
            re.IGNORECASE,
        )
        if preference:
            content = preference.group(1).strip(" .")
            if content and len(content) <= 500:
                candidates.append(
                    MemoryCandidate(
                        kind=MemoryKind.PROFILE,
                        title="Stated preference",
                        content=content,
                        confidence=0.88,
                        salience=0.7,
                        tags=["preference", "explicit"],
                        requires_review=False,
                    )
                )
        return candidates
