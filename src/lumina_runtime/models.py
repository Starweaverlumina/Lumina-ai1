"""Typed data passed between Lumina runtime components."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class Role(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"


class MemoryKind(StrEnum):
    EPISODIC = "episodic"
    SEMANTIC = "semantic"
    PROFILE = "profile"
    IDENTITY = "identity"
    CURIOSITY = "curiosity"
    AFFECT = "affect"
    CONSENT = "consent"
    OPERATIONAL = "operational"
    NEURAL = "neural"


class RiskClass(StrEnum):
    READ_ONLY = "read_only"
    LOCAL_WRITE = "local_write"
    LOCAL_EXECUTION = "local_execution"
    NETWORK = "network"
    PRIVILEGED = "privileged"


@dataclass(slots=True)
class ChatMessage:
    role: Role | str
    content: str

    def as_dict(self) -> dict[str, str]:
        return {"role": str(self.role), "content": self.content}


@dataclass(slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class BridgeResponse:
    text: str
    bridge: str
    model: str
    finish_reason: str = "stop"
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class MemoryHit:
    id: str
    kind: str
    title: str
    content: str
    confidence: float
    salience: float
    source_turn_id: str | None
    score: float
    tags: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    source_document_id: str | None = None
    source_locator: dict[str, Any] = field(default_factory=dict)
    content_sha256: str = ""


@dataclass(slots=True)
class DeliberationTrace:
    engine: str
    ticks: int
    confidence: float
    stability: float
    summary: str
    latent: list[float] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class FractalShellTrace:
    index: int
    radius: float
    compression: float
    input_norm: float
    output_norm: float
    survivor_fraction: float
    anchor_alignment: float
    phase_signature: str


@dataclass(slots=True)
class FractalBallTrace:
    engine: str
    branch_id: str
    source_fingerprint: str
    projection_key: str
    ambiguity_count: int
    collision_branch_ids: list[str]
    anchor_reads: int
    anchor_writes: int
    inward_latent: list[float]
    radiated_latent: list[float]
    shells: list[FractalShellTrace]
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class PreState:
    session_id: str
    topic: str
    recent_turns: list[dict[str, Any]]
    memories: list[MemoryHit]
    guardian_recalls: list[dict[str, Any]]
    profile: list[dict[str, Any]]
    curiosity: list[dict[str, Any]]
    emotion_signals: list[dict[str, Any]]
    care_context: list[dict[str, Any]]
    goals: list[dict[str, Any]]
    control_action: str | None
    deliberation: DeliberationTrace | None
    fractal: FractalBallTrace | None
    summary: str


@dataclass(slots=True)
class MemoryCandidate:
    kind: MemoryKind | str
    title: str
    content: str
    confidence: float
    salience: float
    tags: list[str] = field(default_factory=list)
    requires_review: bool = False


@dataclass(slots=True)
class PostState:
    summary: str
    memory_candidates: list[MemoryCandidate] = field(default_factory=list)
    emotion_label: str | None = None
    emotion_intensity: float = 0.0
    curiosity: str | None = None


@dataclass(slots=True)
class RuntimeReply:
    session_id: str
    user_turn_id: str
    assistant_turn_id: str
    text: str
    bridge: str
    model: str
    pre_state_summary: str
    post_state_summary: str
    events: list[str] = field(default_factory=list)
    pending_approvals: list[str] = field(default_factory=list)
