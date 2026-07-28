"""Ollama chat bridge for fully local model inference."""

from __future__ import annotations

from typing import Any

from ..models import BridgeResponse, ToolCall
from .base import Bridge, BridgeError, BridgeHealth, GenerationRequest
from .http import EndpointPolicy, request_json


class OllamaBridge(Bridge):
    name = "ollama"
    priority = 10

    def __init__(self, base_url: str, model: str, timeout: float = 120.0):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.policy = EndpointPolicy(allow_remote=False)

    def health(self) -> BridgeHealth:
        try:
            payload, latency = request_json(
                url=f"{self.base_url}/api/tags",
                timeout=2.0,
                max_bytes=1_000_000,
                policy=self.policy,
            )
            models = {
                item.get("name")
                for item in payload.get("models", [])
                if isinstance(item, dict)
            }
            available = self.model in models or any(
                name and name.split(":", 1)[0] == self.model.split(":", 1)[0]
                for name in models
            )
            detail = (
                f"model {self.model} available"
                if available
                else f"Ollama reachable; model {self.model} not installed"
            )
            return BridgeHealth(self.name, available, detail, latency)
        except BridgeError as exc:
            return BridgeHealth(self.name, False, str(exc))

    def generate(self, request: GenerationRequest) -> BridgeResponse:
        messages = [{"role": "system", "content": request.system_prompt}]
        messages.extend(message.as_dict() for message in request.messages)
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": request.temperature,
                "num_predict": request.max_tokens,
            },
        }
        if request.tools:
            payload["tools"] = request.tools
        result, _ = request_json(
            url=f"{self.base_url}/api/chat",
            method="POST",
            payload=payload,
            timeout=self.timeout,
            policy=self.policy,
        )
        message = result.get("message")
        if not isinstance(message, dict):
            raise BridgeError("Ollama response omitted message")
        calls: list[ToolCall] = []
        for index, item in enumerate(message.get("tool_calls") or []):
            function = item.get("function") if isinstance(item, dict) else None
            if not isinstance(function, dict) or not function.get("name"):
                continue
            calls.append(
                ToolCall(
                    id=str(item.get("id") or f"ollama_{index}"),
                    name=str(function["name"]),
                    arguments=dict(function.get("arguments") or {}),
                )
            )
        return BridgeResponse(
            text=str(message.get("content") or ""),
            bridge=self.name,
            model=str(result.get("model") or self.model),
            finish_reason=str(result.get("done_reason") or "stop"),
            tool_calls=calls,
            usage={
                "input_tokens": int(result.get("prompt_eval_count") or 0),
                "output_tokens": int(result.get("eval_count") or 0),
            },
        )
