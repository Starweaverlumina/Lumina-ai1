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
from .planning import PlanningService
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

_UNRESOLVED_PATTERNS = (
    re.compile(
        r"\b(?:we|i)\s+(?:(?:need|want)\s+to|should)\s+"
        r"(?:research|investigate|look into|find out|verify|check)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:open question|unresolved|future investigation|research later)\b",
        re.IGNORECASE,
    ),
)

_ASSISTANT_UNCERTAINTY = re.compile(
    r"\b(?:I (?:do not|don't) know|not enough information|"
    r"cannot determine|can't determine|need to verify|would need to check|"
    r"not sure)\b",
    re.IGNORECASE,
)


class StateBuilder:
    def __init__(
        self,
        database: Database,
        memory: MemoryService,
        persona: PersonaPolicy,
        deliberator: CTMDeliberator | None = None,
        guardian: GuardianService | None = None,
        fractal_ball: InvertedFractalBall | None = None,
        planning: PlanningService | None = None,
    ):
        self.database = database
        self.memory = memory
        self.persona = persona
        self.deliberator = deliberator
        self.guardian = guardian
        self.fractal_ball = fractal_ball
        self.planning = planning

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
        curiosity = self.database.list_curiosity_items(
            workspace_id,
            statuses=("open", "researching"),
            limit=8,
        )
        emotion_signals = self.database.list_emotion_signals(
            workspace_id,
            session_id=session_id,
            limit=8,
        )
        care_context = self.database.list_care_records(
            workspace_id,
            record_types=("welfare", "harm"),
            review_states=("accepted",),
            unresolved_only=True,
            limit=8,
        )
        goals = self._goal_context(workspace_id)
        control = self.persona.resolve_control_phrase(user_input)
        anchor_context = self._anchor_context(
            memories,
            guardian_recalls,
            profile,
            curiosity,
            emotion_signals,
            care_context,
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
            f"Open curiosity items: {len(curiosity)}.",
            f"Recent lexical emotion signals: {len(emotion_signals)}.",
            f"Accepted unresolved care/safety records: {len(care_context)}.",
            f"Open durable goals: {len(goals)}.",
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
            curiosity=curiosity,
            emotion_signals=emotion_signals,
            care_context=care_context,
            goals=goals,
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
        curiosity = self._curiosity(user_input, assistant_text)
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
        curiosity: list[dict[str, Any]],
        emotion_signals: list[dict[str, Any]],
        care_context: list[dict[str, Any]],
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
        parts.extend(
            str(item.get("question", ""))
            for item in curiosity[:8]
        )
        parts.extend(
            str(item.get("description", ""))
            for item in emotion_signals[:8]
        )
        parts.extend(
            f"{item.get('title', '')}: {item.get('details', '')}"
            for item in care_context[:8]
        )
        return "\n".join(part for part in parts if part)[:12_000]

    @staticmethod
    def _curiosity(user_input: str, assistant_text: str) -> str | None:
        normalized = re.sub(r"\s+", " ", user_input).strip()
        explicit = any(pattern.search(normalized) for pattern in _UNRESOLVED_PATTERNS)
        unresolved_answer = (
            normalized.endswith("?")
            and bool(_ASSISTANT_UNCERTAINTY.search(assistant_text))
        )
        if not explicit and not unresolved_answer:
            return None
        return normalized[:4_000]

    def _goal_context(self, workspace_id: str) -> list[dict[str, Any]]:
        if self.planning is None:
            return []
        goals = self.planning.list_goals(
            workspace_id,
            statuses=("active", "proposed", "paused"),
            limit=8,
        )
        output: list[dict[str, Any]] = []
        for goal in goals:
            ready = (
                self.planning.ready_tasks(workspace_id, goal.id)
                if goal.status == "active"
                else []
            )
            output.append(
                {
                    "id": goal.id,
                    "title": goal.title,
                    "status": goal.status,
                    "priority": goal.priority,
                    "success_criteria": goal.success_criteria,
                    "ready_tasks": [
                        {
                            "id": task.id,
                            "title": task.title,
                            "risk_class": task.risk_class,
                            "requires_approval": task.requires_approval,
                        }
                        for task in ready[:8]
                    ],
                    "planner_executes_tasks": False,
                }
            )
        return output

    @staticmethod
    def _memory_candidates(text: str) -> list[MemoryCandidate]:
        normalized = re.sub(r"\s+", " ", text).strip()
        candidates: list[MemoryCandidate] = []
        remember = re.search(
            r"\b(?:remember|save|do not forget)(?:\s+that)?\s+(.+)",
            normalized,
            re.IGNORECASE,
        )
        if remember:
            content = remember.group(1).strip(" .")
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
