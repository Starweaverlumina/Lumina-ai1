"""Generic JSON chat bridge with an explicit endpoint policy."""

from __future__ import annotations

import os

from ..models import BridgeResponse, ToolCall
from .base import Bridge, BridgeError, BridgeHealth, GenerationRequest
from .http import EndpointPolicy, request_json


class GenericBridge(Bridge):
    name = "generic"
    priority = 30

    def __init__(
        self,
        base_url: str | None,
        model: str | None,
        *,
        allow_remote: bool = False,
        timeout: float = 120.0,
    ):
        self.base_url = base_url.rstrip("/") if base_url else None
        self.model = model or "unspecified"
        self.timeout = timeout
        self.policy = EndpointPolicy(allow_remote=allow_remote)

    def health(self) -> BridgeHealth:
        if not self.base_url:
            return BridgeHealth(self.name, False, "generic endpoint not configured")
        try:
            payload, latency = request_json(
                url=f"{self.base_url}/health",
                timeout=2.0,
                max_bytes=256_000,
                policy=self.policy,
            )
            available = payload.get("status") in {"ok", "ready", "healthy", True}
            return BridgeHealth(
                self.name,
                available,
                str(payload.get("detail") or payload.get("status") or "unknown"),
                latency,
            )
        except BridgeError as exc:
            return BridgeHealth(self.name, False, str(exc))

    def generate(self, request: GenerationRequest) -> BridgeResponse:
        if not self.base_url:
            raise BridgeError("generic endpoint is not configured")
        headers = {}
        key = os.environ.get("LUMINA_GENERIC_API_KEY")
        if key:
            headers["Authorization"] = f"Bearer {key}"
        payload = {
            "model": self.model,
            "system": request.system_prompt,
            "messages": [message.as_dict() for message in request.messages],
            "tools": request.tools,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        result, _ = request_json(
            url=f"{self.base_url}/chat",
            method="POST",
            payload=payload,
            headers=headers,
            timeout=self.timeout,
            policy=self.policy,
        )
        if "text" not in result:
            raise BridgeError("generic bridge response omitted text")
        calls = [
            ToolCall(
                id=str(item.get("id") or ""),
                name=str(item["name"]),
                arguments=dict(item.get("arguments") or {}),
            )
            for item in result.get("tool_calls") or []
            if isinstance(item, dict) and item.get("name")
        ]
        usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
        return BridgeResponse(
            text=str(result["text"]),
            bridge=self.name,
            model=str(result.get("model") or self.model),
            finish_reason=str(result.get("finish_reason") or "stop"),
            tool_calls=calls,
            usage={str(key): int(value) for key, value in usage.items() if isinstance(value, int)},
        )
