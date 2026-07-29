from __future__ import annotations

import unittest

from lumina_runtime.kernel import KernelState, LuminaKernel


class KernelTests(unittest.TestCase):
    def test_boots_when_required_components_are_healthy(self) -> None:
        kernel = LuminaKernel(version="test")
        kernel.register(
            "nexus",
            kind="state-store",
            healthcheck=lambda: (True, "ok"),
        )
        status = kernel.boot()
        self.assertEqual(status.state, "ready")
        self.assertTrue(status.boot_id)
        self.assertEqual(status.components[0].name, "nexus")
        kernel.require_operational()

    def test_optional_failure_degrades_without_panicking(self) -> None:
        kernel = LuminaKernel(version="test")
        kernel.register(
            "nexus",
            kind="state-store",
            healthcheck=lambda: True,
        )
        kernel.register(
            "external",
            kind="optional-adapter",
            healthcheck=lambda: (False, "not configured"),
            required=False,
        )
        status = kernel.boot()
        self.assertEqual(status.state, "degraded")
        kernel.require_operational()

    def test_required_failure_enters_panic(self) -> None:
        kernel = LuminaKernel(version="test")
        kernel.register(
            "nexus",
            kind="state-store",
            healthcheck=lambda: (False, "corrupt"),
        )
        with self.assertRaises(RuntimeError):
            kernel.boot()
        self.assertEqual(kernel.state, KernelState.PANIC)
        with self.assertRaises(RuntimeError):
            kernel.require_operational()

    def test_shutdown_hooks_are_reversible_lifecycle_boundary(self) -> None:
        calls: list[str] = []
        kernel = LuminaKernel(version="test")
        kernel.register(
            "first",
            kind="service",
            healthcheck=lambda: True,
            shutdown=lambda: calls.append("first"),
        )
        kernel.register(
            "second",
            kind="service",
            healthcheck=lambda: True,
            shutdown=lambda: calls.append("second"),
        )
        kernel.boot()
        status = kernel.shutdown()
        self.assertEqual(status.state, "stopped")
        self.assertEqual(calls, ["second", "first"])
        self.assertIn("reversible", status.reason)

    def test_heartbeat_records_probe_and_liveness_events(self) -> None:
        kernel = LuminaKernel(version="test")
        kernel.register(
            "nexus",
            kind="state-store",
            healthcheck=lambda: (True, "ok"),
        )
        boot = kernel.boot()
        heartbeat = kernel.heartbeat()
        self.assertGreater(heartbeat.probe_count, boot.probe_count)
        self.assertIsNotNone(heartbeat.last_probe_at)
        kinds = {event.kind for event in heartbeat.recent_events}
        self.assertIn("boot_ready", kinds)
        self.assertIn("heartbeat", kinds)


if __name__ == "__main__":
    unittest.main()
