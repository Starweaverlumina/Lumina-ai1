"""The model-neutral language bridge contract."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from ..models import BridgeResponse, ChatMessage


class BridgeError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class BridgeHealth:
    name: str
    available: bool
    detail: str
    latency_ms: float | None = None


@dataclass(slots=True)
class GenerationRequest:
    messages: list[ChatMessage]
    system_prompt: str
    tools: list[dict[str, Any]] = field(default_factory=list)
    temperature: float = 0.4
    max_tokens: int = 2048


class Bridge(ABC):
    name: str
    model: str
    priority: int

    @abstractmethod
    def health(self) -> BridgeHealth:
        raise NotImplementedError

    @abstractmethod
    def generate(self, request: GenerationRequest) -> BridgeResponse:
        raise NotImplementedError
