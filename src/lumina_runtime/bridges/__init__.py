"""Language-model bridge implementations."""

from .anthropic import AnthropicBridge
from .base import Bridge, BridgeError, BridgeHealth, GenerationRequest
from .generic import GenericBridge
from .offline import OfflineBridge
from .ollama import OllamaBridge
from .router import BridgeRouter

__all__ = [
    "AnthropicBridge",
    "Bridge",
    "BridgeError",
    "BridgeHealth",
    "BridgeRouter",
    "GenerationRequest",
    "GenericBridge",
    "OfflineBridge",
    "OllamaBridge",
]
