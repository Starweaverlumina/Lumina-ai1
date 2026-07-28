from __future__ import annotations

import unittest
from unittest.mock import patch

from lumina_runtime.bridges import (
    Bridge,
    BridgeError,
    BridgeHealth,
    BridgeRouter,
    GenerationRequest,
    OfflineBridge,
)
from lumina_runtime.models import BridgeResponse, ChatMessage


class FailingBridge(Bridge):
    name = "failing"
    model = "none"
    priority = 1

    def health(self):
        return BridgeHealth(self.name, True, "test")

    def generate(self, request):
        raise BridgeError("expected failure")


class WorkingBridge(Bridge):
    name = "working"
    model = "test-model"
    priority = 2

    def health(self):
        return BridgeHealth(self.name, True, "test")

    def generate(self, request):
        return BridgeResponse("worked", self.name, self.model)


class BridgeTests(unittest.TestCase):
    def test_offline_bridge_is_always_available(self) -> None:
        bridge = OfflineBridge()
        self.assertTrue(bridge.health().available)
        response = bridge.generate(
            GenerationRequest(
                messages=[ChatMessage("user", "Who are you?")],
                system_prompt="test",
            )
        )
        self.assertEqual(response.bridge, "offline")
        self.assertIn("Lumina", response.text)

    def test_offline_bridge_performs_no_network_lookup(self) -> None:
        bridge = OfflineBridge()
        with patch(
            "socket.getaddrinfo",
            side_effect=AssertionError("offline bridge attempted network"),
        ):
            response = bridge.generate(
                GenerationRequest(
                    messages=[ChatMessage("user", "status")],
                    system_prompt="test",
                )
            )
        self.assertEqual(response.bridge, "offline")

    def test_router_falls_through_after_generation_failure(self) -> None:
        router = BridgeRouter([FailingBridge(), WorkingBridge()])
        result = router.route(
            GenerationRequest(
                messages=[ChatMessage("user", "hello")],
                system_prompt="test",
            )
        )
        self.assertEqual(result.response.text, "worked")
        self.assertEqual(
            [attempt["status"] for attempt in result.attempts],
            ["failed", "succeeded"],
        )

    def test_preferred_bridge_moves_first(self) -> None:
        router = BridgeRouter(
            [WorkingBridge(), OfflineBridge()],
            preferred="offline",
        )
        result = router.route(
            GenerationRequest(
                messages=[ChatMessage("user", "status")],
                system_prompt="test",
            )
        )
        self.assertEqual(result.response.bridge, "offline")


if __name__ == "__main__":
    unittest.main()
