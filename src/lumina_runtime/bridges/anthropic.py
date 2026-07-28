"""Optional Anthropic Messages API bridge."""

from __future__ import annotations

import os
from typing import Any

from ..models import BridgeResponse, ToolCall
from .base import Bridge, BridgeError, BridgeHealth, GenerationRequest
from .http import EndpointPolicy, request_json


class AnthropicBridge(Bridge):
    name = "anthropic"
    priority = 20
    endpoint = "https://api.anthropic.com/v1/messages"

    def __init__(self, model: str, timeout: float = 120.0):
        self.model = model
        self.timeout = timeout
        self.policy = EndpointPolicy(
            allow_remote=True,
            allowed_hosts=("api.anthropic.com",),
        )

    @staticmethod
    def _key() -> str | None:
        return os.environ.get("ANTHROPIC_API_KEY") or None

    def health(self) -> BridgeHealth:
        if not self._key():
            return BridgeHealth(
                self.name,
                False,
                "ANTHROPIC_API_KEY is not configured",
            )
        return BridgeHealth(
            self.name,
            True,
            "credential configured; live request not performed by health check",
        )

    def generate(self, request: GenerationRequest) -> BridgeResponse:
        key = self._key()
        if not key:
            raise BridgeError("Anthropic credential is not configured")
        messages = [
            message.as_dict()
            for message in request.messages
            if str(message.role) in {"user", "assistant"}
        ]
        payload: dict[str, Any] = {
            "model": self.model,
            "system": request.system_prompt,
            "messages": messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.tools:
            payload["tools"] = [
                {
                    "name": tool["function"]["name"],
                    "description": tool["function"].get("description", ""),
                    "input_schema": tool["function"].get(
                        "parameters",
                        {"type": "object", "properties": {}},
                    ),
                }
                for tool in request.tools
                if tool.get("type") == "function" and tool.get("function")
            ]
        result, _ = request_json(
            url=self.endpoint,
            method="POST",
            payload=payload,
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
            },
            timeout=self.timeout,
            policy=self.policy,
        )
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        for block in result.get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                text_parts.append(str(block.get("text") or ""))
            elif block.get("type") == "tool_use" and block.get("name"):
                calls.append(
                    ToolCall(
                        id=str(block.get("id") or ""),
                        name=str(block["name"]),
                        arguments=dict(block.get("input") or {}),
                    )
                )
        usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
        return BridgeResponse(
            text="".join(text_parts),
            bridge=self.name,
            model=str(result.get("model") or self.model),
            finish_reason=str(result.get("stop_reason") or "stop"),
            tool_calls=calls,
            usage={
                "input_tokens": int(usage.get("input_tokens") or 0),
                "output_tokens": int(usage.get("output_tokens") or 0),
            },
        )
