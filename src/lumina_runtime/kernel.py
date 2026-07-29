"""Runtime-owned lifecycle kernel for Project Lumina.

This is a userspace microkernel, not an operating-system kernel.  Linux owns
hardware, processes, and virtual memory; this kernel owns Lumina's component
lifecycle, health gates, boot identity, and reversible shutdown boundary.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any

from .utils import new_id, utc_now


class KernelState(str, Enum):
    COLD = "cold"
    BOOTING = "booting"
    READY = "ready"
    DEGRADED = "degraded"
    SHUTTING_DOWN = "shutting_down"
    STOPPED = "stopped"
    PANIC = "panic"


HealthCheck = Callable[[], bool | tuple[bool, str] | Mapping[str, Any] | None]
ShutdownHook = Callable[[], None]


@dataclass(frozen=True, slots=True)
class ComponentHealth:
    name: str
    kind: str
    required: bool
    healthy: bool
    detail: str


@dataclass(frozen=True, slots=True)
class KernelEvent:
    sequence: int
    kind: str
    state: str
    detail: str
    created_at: str


@dataclass(frozen=True, slots=True)
class KernelStatus:
    name: str
    version: str
    state: str
    boot_id: str | None
    booted_at: str | None
    uptime_seconds: float
    components: tuple[ComponentHealth, ...]
    reason: str
    probe_count: int
    last_probe_at: str | None
    recent_events: tuple[KernelEvent, ...]


@dataclass(slots=True)
class _Component:
    name: str
    kind: str
    required: bool
    healthcheck: HealthCheck
    shutdown: ShutdownHook | None
    health: ComponentHealth | None = None


class LuminaKernel:
    """Small deterministic kernel that gates Lumina's runtime lifecycle."""

    def __init__(self, *, version: str, name: str = "lumina-kernel"):
        self.name = name
        self.version = version
        self._state = KernelState.COLD
        self._boot_id: str | None = None
        self._booted_at: str | None = None
        self._boot_monotonic: float | None = None
        self._reason = "not booted"
        self._components: dict[str, _Component] = {}
        self._lock = threading.RLock()
        self._probe_count = 0
        self._last_probe_at: str | None = None
        self._event_sequence = 0
        self._events: deque[KernelEvent] = deque(maxlen=256)

    @property
    def state(self) -> KernelState:
        with self._lock:
            return self._state

    def register(
        self,
        name: str,
        *,
        kind: str,
        healthcheck: HealthCheck,
        required: bool = True,
        shutdown: ShutdownHook | None = None,
    ) -> None:
        clean_name = name.strip()
        clean_kind = kind.strip()
        if not clean_name or not clean_kind:
            raise ValueError("kernel component name and kind are required")
        if not callable(healthcheck):
            raise TypeError("kernel healthcheck must be callable")
        with self._lock:
            if self._state not in {KernelState.COLD, KernelState.STOPPED}:
                raise RuntimeError("components can only be registered while stopped")
            if clean_name in self._components:
                raise ValueError(f"duplicate kernel component: {clean_name}")
            self._components[clean_name] = _Component(
                name=clean_name,
                kind=clean_kind,
                required=bool(required),
                healthcheck=healthcheck,
                shutdown=shutdown,
            )

    def boot(self) -> KernelStatus:
        with self._lock:
            if self._state in {KernelState.READY, KernelState.DEGRADED}:
                return self.status(probe=False)
            if self._state in {KernelState.BOOTING, KernelState.SHUTTING_DOWN}:
                raise RuntimeError(f"kernel is currently {self._state.value}")
            if not self._components:
                raise RuntimeError("kernel has no registered components")
            self._state = KernelState.BOOTING
            self._boot_id = new_id("boot")
            self._booted_at = utc_now()
            self._boot_monotonic = time.monotonic()
            self._reason = "probing registered components"
            self._record_event("boot_started", self._reason)

            health = self._probe_all()
            required_failures = [
                item.name for item in health if item.required and not item.healthy
            ]
            optional_failures = [
                item.name for item in health if not item.required and not item.healthy
            ]
            if required_failures:
                self._state = KernelState.PANIC
                self._reason = (
                    "required component failure: " + ", ".join(required_failures)
                )
                self._record_event("panic", self._reason)
                raise RuntimeError(self._reason)
            if optional_failures:
                self._state = KernelState.DEGRADED
                self._reason = (
                    "optional component unavailable: " + ", ".join(optional_failures)
                )
                self._record_event("boot_degraded", self._reason)
            else:
                self._state = KernelState.READY
                self._reason = "all registered components healthy"
                self._record_event("boot_ready", self._reason)
            return self.status(probe=False)

    def status(self, *, probe: bool = True) -> KernelStatus:
        with self._lock:
            if probe and self._state in {
                KernelState.READY,
                KernelState.DEGRADED,
            }:
                health = self._probe_all()
                required_failures = [
                    item.name
                    for item in health
                    if item.required and not item.healthy
                ]
                optional_failures = [
                    item.name
                    for item in health
                    if not item.required and not item.healthy
                ]
                if required_failures:
                    previous = self._state
                    self._state = KernelState.PANIC
                    self._reason = (
                        "required component failure: "
                        + ", ".join(required_failures)
                    )
                    if previous != self._state:
                        self._record_event("panic", self._reason)
                elif optional_failures:
                    previous = self._state
                    self._state = KernelState.DEGRADED
                    self._reason = (
                        "optional component unavailable: "
                        + ", ".join(optional_failures)
                    )
                    if previous != self._state:
                        self._record_event("degraded", self._reason)
                else:
                    previous = self._state
                    self._state = KernelState.READY
                    self._reason = "all registered components healthy"
                    if previous != self._state:
                        self._record_event("recovered", self._reason)

            uptime = 0.0
            if self._boot_monotonic is not None and self._state not in {
                KernelState.COLD,
                KernelState.STOPPED,
            }:
                uptime = max(0.0, time.monotonic() - self._boot_monotonic)
            return KernelStatus(
                name=self.name,
                version=self.version,
                state=self._state.value,
                boot_id=self._boot_id,
                booted_at=self._booted_at,
                uptime_seconds=round(uptime, 6),
                components=tuple(
                    component.health
                    or ComponentHealth(
                        component.name,
                        component.kind,
                        component.required,
                        False,
                        "not probed",
                    )
                    for component in self._components.values()
                ),
                reason=self._reason,
                probe_count=self._probe_count,
                last_probe_at=self._last_probe_at,
                recent_events=tuple(self._events),
            )

    def status_dict(self, *, probe: bool = True) -> dict[str, Any]:
        return asdict(self.status(probe=probe))

    def require_operational(self) -> None:
        with self._lock:
            if self._state not in {KernelState.READY, KernelState.DEGRADED}:
                raise RuntimeError(
                    f"Lumina kernel is not operational: {self._state.value}"
                )

    def heartbeat(self) -> KernelStatus:
        """Probe every component and return a liveness snapshot."""

        with self._lock:
            status = self.status(probe=True)
            self._record_event(
                "heartbeat",
                f"probe={status.probe_count}; state={status.state}",
            )
            return self.status(probe=False)

    def shutdown(self) -> KernelStatus:
        with self._lock:
            if self._state == KernelState.STOPPED:
                return self.status(probe=False)
            if self._state == KernelState.COLD:
                self._state = KernelState.STOPPED
                self._reason = "stopped before boot"
                return self.status(probe=False)
            self._state = KernelState.SHUTTING_DOWN
            self._record_event("shutdown_started", "running shutdown hooks")
            failures: list[str] = []
            for component in reversed(tuple(self._components.values())):
                if component.shutdown is None:
                    continue
                try:
                    component.shutdown()
                except Exception:
                    failures.append(component.name)
            self._state = KernelState.PANIC if failures else KernelState.STOPPED
            self._reason = (
                "shutdown hook failure: " + ", ".join(failures)
                if failures
                else "reversible userspace shutdown complete"
            )
            self._record_event(
                "shutdown_failed" if failures else "shutdown_complete",
                self._reason,
            )
            return self.status(probe=False)

    def _probe_all(self) -> tuple[ComponentHealth, ...]:
        self._probe_count += 1
        self._last_probe_at = utc_now()
        results: list[ComponentHealth] = []
        for component in self._components.values():
            previous = component.health
            try:
                raw = component.healthcheck()
                healthy, detail = self._normalize_health(raw)
            except Exception as exc:
                healthy = False
                detail = f"{type(exc).__name__}: {str(exc)[:300]}"
            component.health = ComponentHealth(
                name=component.name,
                kind=component.kind,
                required=component.required,
                healthy=healthy,
                detail=detail,
            )
            results.append(component.health)
            if (
                previous is None
                or previous.healthy != component.health.healthy
                or previous.detail != component.health.detail
            ):
                self._record_event(
                    "component_health",
                    (
                        f"{component.name}: "
                        f"{'healthy' if healthy else 'unhealthy'}; {detail}"
                    ),
                )
        return tuple(results)

    def _record_event(self, kind: str, detail: str) -> None:
        self._event_sequence += 1
        self._events.append(
            KernelEvent(
                sequence=self._event_sequence,
                kind=kind,
                state=self._state.value,
                detail=str(detail)[:500],
                created_at=utc_now(),
            )
        )

    @staticmethod
    def _normalize_health(
        raw: bool | tuple[bool, str] | Mapping[str, Any] | None,
    ) -> tuple[bool, str]:
        if raw is None:
            return True, "healthy"
        if isinstance(raw, bool):
            return raw, "healthy" if raw else "unhealthy"
        if isinstance(raw, tuple):
            if len(raw) != 2:
                raise ValueError("health tuple must contain (healthy, detail)")
            return bool(raw[0]), str(raw[1])[:500]
        if isinstance(raw, Mapping):
            if "healthy" not in raw:
                raise ValueError("health mapping requires a healthy field")
            return bool(raw["healthy"]), str(raw.get("detail", ""))[:500]
        raise TypeError("unsupported healthcheck result")
