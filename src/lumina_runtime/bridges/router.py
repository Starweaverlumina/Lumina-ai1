"""Health-aware bridge selection and safe fallback."""

from __future__ import annotations

from dataclasses import dataclass

from ..models import BridgeResponse
from .base import Bridge, BridgeError, BridgeHealth, GenerationRequest
from .offline import OfflineBridge


@dataclass(slots=True)
class RouteResult:
    response: BridgeResponse
    attempts: list[dict[str, str]]


class BridgeRouter:
    def __init__(
        self,
        bridges: list[Bridge],
        preferred: str = "auto",
    ):
        deduplicated: dict[str, Bridge] = {}
        for bridge in bridges:
            deduplicated[bridge.name] = bridge
        if "offline" not in deduplicated:
            deduplicated["offline"] = OfflineBridge()
        self.bridges = sorted(
            deduplicated.values(),
            key=lambda bridge: (bridge.priority, bridge.name),
        )
        self.preferred = preferred

    def health(self) -> list[BridgeHealth]:
        return [bridge.health() for bridge in self.bridges]

    def route(self, request: GenerationRequest) -> RouteResult:
        ordered = self._ordered()
        attempts: list[dict[str, str]] = []
        for bridge in ordered:
            health = bridge.health()
            if not health.available:
                attempts.append(
                    {"bridge": bridge.name, "status": "unavailable", "detail": health.detail}
                )
                continue
            try:
                response = bridge.generate(request)
                attempts.append(
                    {"bridge": bridge.name, "status": "succeeded", "detail": response.model}
                )
                return RouteResult(response=response, attempts=attempts)
            except BridgeError as exc:
                attempts.append(
                    {"bridge": bridge.name, "status": "failed", "detail": str(exc)}
                )
        raise BridgeError(f"no bridge could generate a response: {attempts}")

    def _ordered(self) -> list[Bridge]:
        if self.preferred == "auto":
            return list(self.bridges)
        matching = [bridge for bridge in self.bridges if bridge.name == self.preferred]
        remaining = [bridge for bridge in self.bridges if bridge.name != self.preferred]
        return matching + remaining
