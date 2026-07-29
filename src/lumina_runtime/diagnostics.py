"""Self-diagnostics for a local Lumina installation."""

from __future__ import annotations

import platform
import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .specialists import capabilities


@dataclass(frozen=True, slots=True)
class DiagnosticCheck:
    name: str
    status: str
    detail: str


def run_doctor(runtime: Any) -> dict[str, Any]:
    checks: list[DiagnosticCheck] = []

    version = tuple(int(part) for part in platform.python_version_tuple())
    checks.append(
        DiagnosticCheck(
            "python",
            "pass" if version >= (3, 11, 0) else "fail",
            f"Python {platform.python_version()} (requires 3.11+)",
        )
    )

    for name, path in (
        ("home", runtime.settings.home),
        ("database_parent", runtime.settings.database_path.parent),
    ):
        checks.append(
            DiagnosticCheck(
                name,
                "pass" if path.is_dir() else "fail",
                str(path),
            )
        )

    try:
        with runtime.database.connect() as connection:
            result = connection.execute("PRAGMA quick_check").fetchone()[0]
            schema_version = int(
                connection.execute(
                    """
                    SELECT version FROM schema_meta
                    ORDER BY rowid DESC LIMIT 1
                    """
                ).fetchone()["version"]
            )
            planning_tables = int(
                connection.execute(
                    """
                    SELECT COUNT(*) AS count FROM sqlite_master
                    WHERE type = 'table'
                        AND name IN ('goals', 'goal_tasks')
                    """
                ).fetchone()["count"]
            )
        checks.append(
            DiagnosticCheck(
                "database_integrity",
                "pass" if str(result).lower() == "ok" else "fail",
                str(result),
            )
        )
        checks.append(
            DiagnosticCheck(
                "continuity_schema",
                "pass"
                if schema_version >= 2 and planning_tables == 2
                else "fail",
                (
                    f"schema={schema_version}; "
                    f"planning_tables={planning_tables}/2"
                ),
            )
        )
    except sqlite3.Error:
        checks.append(DiagnosticCheck("database_integrity", "fail", "database check failed"))

    canon_count = sum(
        len(runtime.persona.canon.get(collection, []))
        for collection in (
            "entities",
            "places_and_systems",
            "interface_phrases",
            "decisions",
        )
    )
    checks.append(
        DiagnosticCheck(
            "canon",
            "pass" if canon_count >= 1 else "fail",
            f"{canon_count} validated records from {runtime.settings.canon_path}",
        )
    )

    audit = runtime.audit.verify()
    checks.append(
        DiagnosticCheck(
            "audit_chain",
            "pass" if audit.valid else "fail",
            f"{audit.checked_events} chained events; {audit.reason}",
        )
    )

    kernel = runtime.kernel.status()
    checks.append(
        DiagnosticCheck(
            "lumina_kernel",
            (
                "pass"
                if kernel.state in {"ready", "degraded"}
                else "fail"
            ),
            (
                f"{kernel.state}; {len(kernel.components)} component(s); "
                f"probes={kernel.probe_count}; {kernel.reason}"
            ),
        )
    )

    neural = runtime.guardian.status(
        runtime.workspace_id,
        "project-lumina",
    )["neural_core"]
    checks.append(
        DiagnosticCheck(
            "neural_core",
            "pass",
            (
                f"{neural['network_type']} "
                f"{neural['input_dimensions']}→{neural['hidden_dimensions']}→"
                f"{neural['input_dimensions']}; "
                f"training_steps={neural['training_steps']}"
            ),
        )
    )

    roots_ok = all(path.is_dir() for path in runtime.settings.workspace_roots)
    checks.append(
        DiagnosticCheck(
            "workspace_roots",
            "pass" if roots_ok else "fail",
            ", ".join(str(path) for path in runtime.settings.workspace_roots),
        )
    )

    bridge_health = runtime.router.health()
    real_available = any(
        item.available and item.name != "offline" for item in bridge_health
    )
    checks.append(
        DiagnosticCheck(
            "language_model",
            "pass" if real_available else "warn",
            (
                "A generative model bridge is available."
                if real_available
                else "Offline diagnostics bridge only; start Ollama for full chat."
            ),
        )
    )
    for item in bridge_health:
        checks.append(
            DiagnosticCheck(
                f"bridge:{item.name}",
                "pass" if item.available else "info",
                item.detail,
            )
        )

    model_caps = capabilities()
    checks.append(
        DiagnosticCheck(
            "specialist_models",
            "pass",
            (
                f"{sum(cap.status == 'ready' for cap in model_caps)} ready, "
                f"{sum(cap.status != 'ready' for cap in model_caps)} gated or reserved"
            ),
        )
    )
    overall = (
        "fail"
        if any(item.status == "fail" for item in checks)
        else "warn"
        if any(item.status == "warn" for item in checks)
        else "pass"
    )
    return {
        "overall": overall,
        "checks": [asdict(item) for item in checks],
        "capabilities": [
            {**asdict(item), "status": item.status}
            for item in model_caps
        ],
    }
