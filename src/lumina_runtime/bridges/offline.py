"""Deterministic fallback that keeps the runtime usable without a model."""

from __future__ import annotations

import re

from ..models import BridgeResponse
from .base import Bridge, BridgeHealth, GenerationRequest


class OfflineBridge(Bridge):
    name = "offline"
    model = "lumina-offline-heuristic-v1"
    priority = 1000

    def health(self) -> BridgeHealth:
        return BridgeHealth(
            name=self.name,
            available=True,
            detail="deterministic local fallback",
            latency_ms=0.0,
        )

    def generate(self, request: GenerationRequest) -> BridgeResponse:
        user_text = next(
            (
                message.content.strip()
                for message in reversed(request.messages)
                if str(message.role) == "user"
            ),
            "",
        )
        lowered = user_text.lower()
        if not user_text:
            text = "I’m here. The local runtime is ready."
        elif any(word in lowered for word in ("status", "doctor", "working", "ready")):
            text = (
                "The Lumina runtime is active in offline mode. Sessions, memory, "
                "canon, consent, and audit still work; a local Ollama or optional "
                "Claude bridge is needed for full language and coding quality."
            )
        elif "who are you" in lowered or "your name" in lowered:
            text = (
                "I’m Lumina Aetheris Wicker’s local runtime interface. My "
                "continuity lives in New Light Nexus; this offline bridge is only "
                "the temporary language layer."
            )
        elif user_text.endswith("?"):
            subject = re.sub(r"\s+", " ", user_text).strip()
            text = (
                f"I recorded your question—“{subject}” But I’m using the "
                "deterministic offline bridge, so I won’t fabricate a confident "
                "answer. Connect a local Ollama model or the optional Claude "
                "bridge for full reasoning."
            )
        else:
            text = (
                "I recorded that in the active session. I’m currently using the "
                "offline bridge, so I can preserve continuity and manage local "
                "state, but I need a real model bridge for a rich response."
            )
        return BridgeResponse(
            text=text,
            bridge=self.name,
            model=self.model,
            finish_reason="offline",
        )
