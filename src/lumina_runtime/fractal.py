"""Branch-aware implementation of Project Lumina's Inverted Fractal Ball.

The recovered canon describes seven concentric shells, direct read/write
spokes to a CenterAnchor, Mandelbrot-style inward compression, and outward
radiation.  This module implements those mechanics as a bounded deterministic
research trace.  It does not claim that fractal arithmetic creates
consciousness or improves a foundation model by itself.

The fiber atlas is the important safety addition: a deliberately lossy
projection may show that several reasoning paths converge, but it is never
allowed to become a canonical memory identifier.  Distinct branches remain
distinct and ambiguity becomes an explicit signal.
"""

from __future__ import annotations

import hashlib
import math
import threading
from collections import OrderedDict
from dataclasses import dataclass
from fractions import Fraction
from typing import Sequence

from .memory import HashingEmbedder
from .models import FractalBallTrace, FractalShellTrace
from .utils import cosine_similarity


Scalar = int | float | Fraction
Point3 = tuple[Scalar, Scalar, Scalar]


@dataclass(frozen=True, slots=True)
class FractalBallConfig:
    dimensions: int = 32
    shells: int = 7
    iterations_per_shell: int = 6
    escape_radius: float = 2.0
    anchor_blend: float = 0.24
    anchor_write: float = 0.12
    projection_precision: int = 4

    def validate(self) -> None:
        if not 32 <= self.dimensions <= 2048 or self.dimensions % 2:
            raise ValueError("dimensions must be an even value between 32 and 2048")
        if not 1 <= self.shells <= 32:
            raise ValueError("shells must be between 1 and 32")
        if not 1 <= self.iterations_per_shell <= 64:
            raise ValueError("iterations_per_shell must be between 1 and 64")
        if not 1.0 < self.escape_radius <= 32.0:
            raise ValueError("escape_radius must be in (1, 32]")
        if not 0.0 <= self.anchor_blend <= 0.75:
            raise ValueError("anchor_blend must be in [0, 0.75]")
        if not 0.0 <= self.anchor_write <= 0.5:
            raise ValueError("anchor_write must be in [0, 0.5]")
        if not 0 <= self.projection_precision <= 12:
            raise ValueError("projection_precision must be between 0 and 12")


class KellerFiberMap:
    """Exact three-variable map shown in the July 2026 screenshot.

    It is retained as a research certificate and diagnostic lens, never as a
    memory key or an information-preserving embedding.  The three witness
    points demonstrate the local-versus-global failure mode that the branch
    ledger is designed to contain.
    """

    WITNESSES: tuple[Point3, ...] = (
        (0, 0, -Fraction(1, 4)),
        (1, -Fraction(3, 2), Fraction(13, 2)),
        (-1, Fraction(3, 2), Fraction(13, 2)),
    )
    COLLISION_TARGET: Point3 = (-Fraction(1, 4), 0, 0)

    @staticmethod
    def project(point: Point3) -> Point3:
        x, y, z = point
        u = 1 + x * y
        return (
            u**3 * z + y**2 * u * (4 + 3 * x * y),
            y + 3 * x * u**2 * z + 3 * x * y**2 * (4 + 3 * x * y),
            2 * x - 3 * x**2 * y - x**3 * z,
        )

    @staticmethod
    def jacobian_determinant(point: Point3) -> Scalar:
        """Evaluate the determinant from analytic partial derivatives.

        For exact ``Fraction`` inputs the complete calculation remains exact.
        The resulting polynomial simplifies identically to ``-2``; callers can
        independently sample or formally verify that certificate.
        """

        x, y, z = point
        u = 1 + x * y
        v = 4 + 3 * x * y
        matrix = (
            (
                3 * y * u**2 * z + y**3 * (v + 3 * u),
                3 * x * u**2 * z
                + 2 * y * u * v
                + x * y**2 * (v + 3 * u),
                u**3,
            ),
            (
                3 * u**2 * z
                + 6 * x * y * u * z
                + 3 * y**2 * v
                + 9 * x * y**3,
                1
                + 6 * x**2 * u * z
                + 6 * x * y * v
                + 9 * x**2 * y**2,
                3 * x * u**2,
            ),
            (
                2 - 6 * x * y - 3 * x**2 * z,
                -3 * x**2,
                -x**3,
            ),
        )
        return _determinant_3x3(matrix)

    @classmethod
    def verify_certificate(cls) -> bool:
        return all(
            cls.project(point) == cls.COLLISION_TARGET
            and cls.jacobian_determinant(point) == -2
            for point in cls.WITNESSES
        )


def _determinant_3x3(matrix: Sequence[Sequence[Scalar]]) -> Scalar:
    a, b, c = matrix[0]
    d, e, f = matrix[1]
    g, h, i = matrix[2]
    return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)


@dataclass(frozen=True, slots=True)
class FiberObservation:
    projection_key: str
    branch_id: str
    branch_ids: tuple[str, ...]
    ambiguity_count: int
    collision: bool


class FiberAtlas:
    """Bounded, thread-safe index of output projections to source branches."""

    def __init__(self, *, precision: int = 4, max_projections: int = 4096):
        if not 0 <= precision <= 12:
            raise ValueError("precision must be between 0 and 12")
        if not 16 <= max_projections <= 1_000_000:
            raise ValueError("max_projections must be between 16 and 1,000,000")
        self.precision = precision
        self.max_projections = max_projections
        self._projections: OrderedDict[str, set[str]] = OrderedDict()
        self._lock = threading.RLock()

    def observe(
        self,
        projected_state: Sequence[Scalar],
        *,
        branch_id: str,
    ) -> FiberObservation:
        if not branch_id:
            raise ValueError("branch_id cannot be empty")
        key = self.projection_key(projected_state)
        with self._lock:
            branches = self._projections.setdefault(key, set())
            branches.add(branch_id)
            self._projections.move_to_end(key)
            while len(self._projections) > self.max_projections:
                self._projections.popitem(last=False)
            ordered = tuple(sorted(branches))
        return FiberObservation(
            projection_key=key,
            branch_id=branch_id,
            branch_ids=ordered,
            ambiguity_count=len(ordered),
            collision=len(ordered) > 1,
        )

    def projection_key(self, projected_state: Sequence[Scalar]) -> str:
        if not projected_state:
            raise ValueError("projected_state cannot be empty")
        canonical: list[str] = []
        for value in projected_state:
            if isinstance(value, Fraction):
                canonical.append(f"{value.numerator}/{value.denominator}")
                continue
            numeric = float(value)
            if not math.isfinite(numeric):
                raise ValueError("projected_state values must be finite")
            canonical.append(f"{numeric:.{self.precision}f}")
        digest = hashlib.blake2b(
            "|".join(canonical).encode("ascii"),
            digest_size=16,
            person=b"lumina-fiber-v1",
        ).hexdigest()
        return f"fiber:{digest}"

    @property
    def projection_count(self) -> int:
        with self._lock:
            return len(self._projections)


class InvertedFractalBall:
    """Bounded seven-shell radial compressor with branch provenance."""

    ENGINE = "inverted-fractal-ball-v1"

    def __init__(
        self,
        config: FractalBallConfig | None = None,
        *,
        atlas: FiberAtlas | None = None,
    ):
        self.config = config or FractalBallConfig()
        self.config.validate()
        self.embedder = HashingEmbedder(self.config.dimensions)
        self.atlas = atlas or FiberAtlas(
            precision=self.config.projection_precision,
        )

    def process(self, text: str, anchor_context: str = "") -> FractalBallTrace:
        if not text.strip():
            raise ValueError("text cannot be empty")
        return self.process_vectors(
            self.embedder.encode(text),
            self.embedder.encode(anchor_context),
            source_id=f"{text}\n---anchor---\n{anchor_context}",
        )

    def process_vectors(
        self,
        input_vector: Sequence[float],
        anchor_vector: Sequence[float],
        *,
        source_id: str,
    ) -> FractalBallTrace:
        signal = self._validate_vector(input_vector, "input_vector")
        center_anchor = self._validate_vector(anchor_vector, "anchor_vector")
        if not source_id:
            raise ValueError("source_id cannot be empty")

        source_fingerprint = hashlib.sha256(source_id.encode("utf-8")).hexdigest()
        branch_id = hashlib.blake2b(
            (
                source_fingerprint
                + "|"
                + ",".join(f"{value:.12g}" for value in signal)
                + "|"
                + ",".join(f"{value:.12g}" for value in center_anchor)
            ).encode("ascii"),
            digest_size=12,
            person=b"lumina-branch",
        ).hexdigest()

        shell_states: list[list[float]] = []
        shell_traces: list[FractalShellTrace] = []
        for index in range(self.config.shells):
            radius = (
                1.0
                if self.config.shells == 1
                else 1.0 - index / (self.config.shells - 1)
            )
            compression = (
                1.0
                if self.config.shells == 1
                else index / (self.config.shells - 1)
            )
            blend = self.config.anchor_blend * ((index + 1) / self.config.shells)
            blended = [
                (1.0 - blend) * value + blend * anchor
                for value, anchor in zip(signal, center_anchor)
            ]
            input_norm = _norm(blended)
            signal, survivors, phase_signature = self._compress_shell(
                blended,
                compression=compression,
                radius=radius,
            )
            output_norm = _norm(signal)
            center_anchor = [
                (1.0 - self.config.anchor_write) * anchor
                + self.config.anchor_write * value
                for anchor, value in zip(center_anchor, signal)
            ]
            shell_states.append(list(signal))
            shell_traces.append(
                FractalShellTrace(
                    index=index,
                    radius=radius,
                    compression=compression,
                    input_norm=input_norm,
                    output_norm=output_norm,
                    survivor_fraction=survivors,
                    anchor_alignment=max(
                        -1.0,
                        min(1.0, cosine_similarity(signal, center_anchor)),
                    ),
                    phase_signature=phase_signature,
                )
            )

        inward = list(signal)
        outward = list(inward)
        for shell_state in reversed(shell_states):
            outward = [
                math.tanh(0.55 * radiated + 0.30 * shell + 0.15 * anchor)
                for radiated, shell, anchor in zip(
                    outward,
                    shell_state,
                    center_anchor,
                )
            ]

        lens_input = _three_channel_summary(outward)
        lens_output = tuple(float(value) for value in KellerFiberMap.project(lens_input))
        observation = self.atlas.observe(lens_output, branch_id=branch_id)
        return FractalBallTrace(
            engine=self.ENGINE,
            branch_id=branch_id,
            source_fingerprint=source_fingerprint,
            projection_key=observation.projection_key,
            ambiguity_count=observation.ambiguity_count,
            collision_branch_ids=list(observation.branch_ids),
            anchor_reads=self.config.shells,
            anchor_writes=self.config.shells,
            inward_latent=inward,
            radiated_latent=outward,
            shells=shell_traces,
            metadata={
                "experimental": True,
                "consciousness_evidence": False,
                "canonical_shell_count": self.config.shells == 7,
                "full_branch_latent_retained": True,
                "projection_is_canonical_memory_key": False,
                "fiber_collision_detected": observation.collision,
                "fiber_lens": "Keller three-variable counterexample diagnostic",
                "fiber_lens_input": list(lens_input),
                "fiber_lens_output": list(lens_output),
                "escaped_signals_are_traced": True,
                "phase_is_retained": True,
            },
        )

    def _compress_shell(
        self,
        values: Sequence[float],
        *,
        compression: float,
        radius: float,
    ) -> tuple[list[float], float, str]:
        # The shell position is encoded in c, as in the recovered prototype.
        # A shifted/scaled c keeps the bounded experiment numerically useful
        # while preserving an outer-to-inner radial progression.
        c = complex(-0.75 + 0.35 * compression, 0.22 * (radius - 0.5))
        output: list[float] = []
        phase_bins: list[str] = []
        survivors = 0
        pairs = len(values) // 2
        for offset in range(0, len(values), 2):
            z = complex(values[offset], values[offset + 1])
            escaped = False
            for _ in range(self.config.iterations_per_shell):
                z = z * z + c
                if abs(z) > self.config.escape_radius:
                    escaped = True
                    break
            if escaped:
                output.extend((0.0, 0.0))
                phase_bins.append("x")
                continue
            survivors += 1
            bounded = z / (1.0 + abs(z))
            output.extend((bounded.real, bounded.imag))
            angle = math.atan2(z.imag, z.real)
            phase_bins.append(str(int(((angle + math.pi) / (2 * math.pi)) * 8) % 8))
        signature = hashlib.blake2s(
            "".join(phase_bins).encode("ascii"),
            digest_size=8,
            person=b"lumphase",
        ).hexdigest()
        return output, survivors / pairs, signature

    def _validate_vector(
        self,
        vector: Sequence[float],
        label: str,
    ) -> list[float]:
        if len(vector) != self.config.dimensions:
            raise ValueError(
                f"{label} must contain exactly {self.config.dimensions} values"
            )
        values = [float(value) for value in vector]
        if not all(math.isfinite(value) for value in values):
            raise ValueError(f"{label} values must be finite")
        return values

    def status(self) -> dict[str, int | str | bool]:
        return {
            "engine": self.ENGINE,
            "shells": self.config.shells,
            "dimensions": self.config.dimensions,
            "fiber_projections": self.atlas.projection_count,
            "branch_aware": True,
            "experimental": True,
        }


def _norm(vector: Sequence[float]) -> float:
    return math.sqrt(sum(value * value for value in vector))


def _three_channel_summary(vector: Sequence[float]) -> tuple[float, float, float]:
    third = max(1, len(vector) // 3)
    groups = (
        vector[:third],
        vector[third : 2 * third],
        vector[2 * third :],
    )
    return tuple(
        sum(group) / len(group) if group else 0.0
        for group in groups
    )  # type: ignore[return-value]
