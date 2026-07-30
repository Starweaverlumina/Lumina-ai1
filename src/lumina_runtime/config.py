"""Runtime configuration with no mandatory third-party dependency."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path


_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")


def load_env_file(path: Path, *, override: bool = False) -> int:
    """Load literal KEY=VALUE settings without shell evaluation or expansion."""

    if not path.is_file():
        return 0
    loaded = 0
    for number, raw_line in enumerate(
        path.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise ValueError(f"invalid environment line {number}")
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip()
        if not _ENV_NAME.fullmatch(name):
            raise ValueError(f"invalid environment name on line {number}")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if "\x00" in value:
            raise ValueError(f"invalid environment value on line {number}")
        if override or name not in os.environ:
            os.environ[name] = value
            loaded += 1
    return loaded


def _path_from_env(name: str, default: Path, base_dir: Path) -> Path:
    raw = os.environ.get(name)
    path = Path(raw).expanduser() if raw else default
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve()


@dataclass(frozen=True, slots=True)
class Settings:
    home: Path
    database_path: Path
    canon_path: Path
    bridge: str
    host: str
    port: int
    workspace_roots: tuple[Path, ...]
    ollama_base_url: str
    ollama_model: str
    anthropic_model: str
    generic_base_url: str | None
    generic_model: str | None
    generic_allow_remote: bool

    @property
    def memory_vault_path(self) -> Path:
        """Canonical, human-readable memory documents owned by this runtime."""

        return self.home / "memory-vault"

    @classmethod
    def from_env(cls, base_dir: Path | None = None) -> "Settings":
        base = (base_dir or Path.cwd()).resolve()
        package_canon = Path(__file__).parent / "config" / "lumina-canon.json"
        home = _path_from_env("LUMINA_HOME", Path.home() / ".lumina", base)
        database_path = _path_from_env(
            "LUMINA_DATABASE",
            home / "new-light-nexus.db",
            base,
        )
        canon_path = _path_from_env("LUMINA_CANON_PATH", package_canon, base)
        raw_roots = os.environ.get("LUMINA_WORKSPACE_ROOTS", str(base))
        roots = tuple(
            Path(item).expanduser().resolve()
            for item in raw_roots.split(os.pathsep)
            if item.strip()
        )
        return cls(
            home=home,
            database_path=database_path,
            canon_path=canon_path,
            bridge=os.environ.get("LUMINA_BRIDGE", "auto").strip().lower(),
            host=os.environ.get("LUMINA_HOST", "127.0.0.1").strip(),
            port=int(os.environ.get("LUMINA_PORT", "8765")),
            workspace_roots=roots or (base,),
            ollama_base_url=os.environ.get(
                "OLLAMA_BASE_URL",
                "http://127.0.0.1:11434",
            ).rstrip("/"),
            ollama_model=os.environ.get("OLLAMA_MODEL", "qwen3:8b"),
            anthropic_model=os.environ.get(
                "ANTHROPIC_MODEL",
                "claude-sonnet-4-5",
            ),
            generic_base_url=(
                os.environ.get("LUMINA_GENERIC_BASE_URL", "").rstrip("/") or None
            ),
            generic_model=os.environ.get("LUMINA_GENERIC_MODEL") or None,
            generic_allow_remote=os.environ.get(
                "LUMINA_GENERIC_ALLOW_REMOTE",
                "0",
            ).strip().lower()
            in {"1", "true", "yes", "on"},
        )

    def prepare(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.memory_vault_path.mkdir(mode=0o700, parents=True, exist_ok=True)
