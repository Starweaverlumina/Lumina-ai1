"""Typed, workspace-scoped tools and approval-gated atomic writes."""

from __future__ import annotations

import difflib
import hashlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .approval import ApprovalService
from .models import RiskClass
from .utils import new_id

try:
    import resource
except ImportError:  # pragma: no cover - Windows
    resource = None


class ToolError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class ToolContext:
    workspace_id: str
    session_id: str | None
    actor: str


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    version: str
    description: str
    risk: RiskClass
    parameters: dict[str, Any]
    handler: Callable[..., dict[str, Any]]

    def model_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class WorkspaceSandbox:
    def __init__(self, roots: tuple[Path, ...], backup_dir: Path):
        if not roots:
            raise ValueError("at least one workspace root is required")
        self.roots = tuple(root.expanduser().resolve() for root in roots)
        self.backup_dir = backup_dir.expanduser().resolve()

    def resolve_read(self, raw_path: str) -> Path:
        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            path = self.roots[0] / path
        try:
            resolved = path.resolve(strict=True)
        except FileNotFoundError as exc:
            raise ToolError(f"path does not exist: {raw_path}") from exc
        self._assert_within_root(resolved)
        return resolved

    def resolve_write(self, raw_path: str) -> Path:
        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            path = self.roots[0] / path
        if path.exists() and path.is_symlink():
            raise ToolError("refusing to write through a symlink")
        parent = path.parent.resolve(strict=True)
        self._assert_within_root(parent)
        resolved = parent / path.name
        self._assert_within_root(resolved)
        return resolved

    def relative_display(self, path: Path) -> str:
        for root in self.roots:
            try:
                return str(path.relative_to(root))
            except ValueError:
                continue
        return str(path)

    def atomic_write(
        self,
        path: Path,
        content: str,
        *,
        expected_sha256: str | None,
        max_bytes: int = 1_000_000,
    ) -> dict[str, Any]:
        encoded = content.encode("utf-8")
        if len(encoded) > max_bytes:
            raise ToolError(f"write exceeds {max_bytes} byte limit")
        current_hash = self.file_hash(path) if path.exists() else None
        if expected_sha256 != current_hash:
            raise ToolError(
                "write precondition failed: current file hash changed "
                f"(expected {expected_sha256!r}, found {current_hash!r})"
            )
        backup_path = None
        if path.exists():
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            backup_path = self.backup_dir / (
                f"{path.name}.{current_hash}.{new_id('backup')}.bak"
            )
            shutil.copy2(path, backup_path)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{path.name}.lumina-",
            dir=path.parent,
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()
        return {
            "path": self.relative_display(path),
            "bytes": len(encoded),
            "sha256": self.file_hash(path),
            "previous_sha256": current_hash,
            "backup": str(backup_path) if backup_path else None,
        }

    @staticmethod
    def file_hash(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _assert_within_root(self, path: Path) -> None:
        if not any(path == root or root in path.parents for root in self.roots):
            raise ToolError("path is outside the approved workspace roots")


class ToolRegistry:
    def __init__(
        self,
        sandbox: WorkspaceSandbox,
        approvals: ApprovalService,
    ):
        self.sandbox = sandbox
        self.approvals = approvals
        self._specs: dict[str, ToolSpec] = {}
        self._register_defaults()

    def schemas(self) -> list[dict[str, Any]]:
        return [spec.model_schema() for spec in self._specs.values()]

    def invoke(
        self,
        name: str,
        arguments: dict[str, Any],
        context: ToolContext,
    ) -> dict[str, Any]:
        spec = self._specs.get(name)
        if spec is None:
            raise ToolError(f"unknown tool: {name}")
        self._validate_arguments(spec, arguments)
        if spec.risk == RiskClass.READ_ONLY:
            return spec.handler(**arguments)
        target = str(arguments.get("path") or name)
        expected_hash = arguments.get("expected_sha256")
        proposal = self.approvals.propose(
            workspace_id=context.workspace_id,
            session_id=context.session_id,
            actor=context.actor,
            tool_name=spec.name,
            tool_version=spec.version,
            arguments=arguments,
            target=target,
            constraints={
                "workspace_roots": [str(root) for root in self.sandbox.roots],
                "risk_class": spec.risk.value,
                "max_write_bytes": 1_000_000,
                "shell": False,
                "network_isolation": (
                    "not guaranteed for approved project-code checks"
                    if spec.risk == RiskClass.LOCAL_EXECUTION
                    else "not applicable"
                ),
            },
            expected_precondition={"sha256": expected_hash},
            rollback={
                "backup": spec.name == "workspace_write_text",
                "atomic_replace": spec.name == "workspace_write_text",
            },
        )
        return {
            "status": "pending_approval",
            "proposal_id": proposal.id,
            "request_hash": proposal.request_hash,
            "expires_at": proposal.expires_at,
            "tool": spec.name,
            "target": target,
        }

    def apply_approved(
        self,
        proposal_id: str,
        *,
        request_hash: str,
    ) -> dict[str, Any]:
        proposal = self.approvals.claim(
            proposal_id,
            request_hash=request_hash,
        )
        spec = self._specs.get(proposal.tool_name)
        if spec is None or spec.risk == RiskClass.READ_ONLY:
            self.approvals.complete(
                proposal_id,
                succeeded=False,
                result_summary="tool missing or risk contract changed",
            )
            raise ToolError("approved tool is unavailable or changed")
        if proposal.request.get("tool_version") != spec.version:
            self.approvals.complete(
                proposal_id,
                succeeded=False,
                result_summary="tool version changed",
            )
            raise ToolError("tool version changed after approval")
        arguments = dict(proposal.request["arguments"])
        try:
            result = spec.handler(**arguments)
        except Exception as exc:
            self.approvals.complete(
                proposal_id,
                succeeded=False,
                result_summary=str(exc),
            )
            raise
        self.approvals.complete(
            proposal_id,
            succeeded=True,
            result_summary=f"{spec.name} completed",
        )
        return {"status": "executed", "proposal_id": proposal_id, "result": result}

    def _register_defaults(self) -> None:
        self._add(
            ToolSpec(
                "workspace_list",
                "1",
                "List files beneath an approved workspace directory.",
                RiskClass.READ_ONLY,
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "max_entries": {"type": "integer", "minimum": 1, "maximum": 1000},
                    },
                    "required": ["path"],
                    "additionalProperties": False,
                },
                self._list,
            )
        )
        self._add(
            ToolSpec(
                "workspace_read_text",
                "1",
                "Read a bounded UTF-8 text file inside an approved workspace.",
                RiskClass.READ_ONLY,
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "max_bytes": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 1_000_000,
                        },
                    },
                    "required": ["path"],
                    "additionalProperties": False,
                },
                self._read,
            )
        )
        self._add(
            ToolSpec(
                "workspace_search_text",
                "1",
                "Search literal text beneath an approved workspace path.",
                RiskClass.READ_ONLY,
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "query": {"type": "string"},
                        "max_matches": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 500,
                        },
                    },
                    "required": ["path", "query"],
                    "additionalProperties": False,
                },
                self._search,
            )
        )
        self._add(
            ToolSpec(
                "workspace_hash_file",
                "1",
                "Calculate the SHA-256 of a file inside an approved workspace.",
                RiskClass.READ_ONLY,
                {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                    "additionalProperties": False,
                },
                self._hash,
            )
        )
        self._add(
            ToolSpec(
                "workspace_diff_text",
                "1",
                "Create a bounded unified diff without writing the proposed content.",
                RiskClass.READ_ONLY,
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "maxLength": 4096},
                        "proposed_content": {
                            "type": "string",
                            "maxLength": 1_000_000,
                        },
                    },
                    "required": ["path", "proposed_content"],
                    "additionalProperties": False,
                },
                self._diff,
            )
        )
        self._add(
            ToolSpec(
                "workspace_write_text",
                "1",
                "Propose an approval-gated atomic UTF-8 file write.",
                RiskClass.LOCAL_WRITE,
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                        "expected_sha256": {
                            "type": ["string", "null"],
                        },
                    },
                    "required": ["path", "content", "expected_sha256"],
                    "additionalProperties": False,
                },
                self._write,
            )
        )
        self._add(
            ToolSpec(
                "workspace_create_directory",
                "1",
                "Propose creation of one directory below an existing approved parent.",
                RiskClass.LOCAL_WRITE,
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "maxLength": 4096},
                    },
                    "required": ["path"],
                    "additionalProperties": False,
                },
                self._create_directory,
            )
        )
        self._add(
            ToolSpec(
                "workspace_run_check",
                "1",
                "Propose one allowlisted project check. This executes project code "
                "only after exact approval and never invokes a shell.",
                RiskClass.LOCAL_EXECUTION,
                {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "maxLength": 4096},
                        "check": {
                            "type": "string",
                            "enum": [
                                "python_compile",
                                "python_unittest",
                                "npm_test",
                                "npm_lint",
                                "cargo_test",
                                "go_test",
                            ],
                        },
                        "timeout_seconds": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 300,
                        },
                    },
                    "required": ["path", "check", "timeout_seconds"],
                    "additionalProperties": False,
                },
                self._run_check,
            )
        )

    def _add(self, spec: ToolSpec) -> None:
        if spec.name in self._specs:
            raise ValueError(f"duplicate tool: {spec.name}")
        self._specs[spec.name] = spec

    @staticmethod
    def _validate_arguments(spec: ToolSpec, arguments: dict[str, Any]) -> None:
        if not isinstance(arguments, dict):
            raise ToolError("tool arguments must be an object")
        required = set(spec.parameters.get("required", []))
        missing = required - arguments.keys()
        if missing:
            raise ToolError(f"missing tool arguments: {sorted(missing)}")
        if not spec.parameters.get("additionalProperties", True):
            allowed = set(spec.parameters.get("properties", {}))
            extra = arguments.keys() - allowed
            if extra:
                raise ToolError(f"unsupported tool arguments: {sorted(extra)}")
        for name, value in arguments.items():
            schema = spec.parameters.get("properties", {}).get(name, {})
            ToolRegistry._validate_value(name, value, schema)

    @staticmethod
    def _validate_value(name: str, value: Any, schema: dict[str, Any]) -> None:
        raw_types = schema.get("type")
        if raw_types:
            allowed = raw_types if isinstance(raw_types, list) else [raw_types]
            type_checks = {
                "string": lambda item: isinstance(item, str),
                "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
                "number": lambda item: isinstance(item, (int, float))
                and not isinstance(item, bool),
                "boolean": lambda item: isinstance(item, bool),
                "object": lambda item: isinstance(item, dict),
                "array": lambda item: isinstance(item, list),
                "null": lambda item: item is None,
            }
            if not any(
                kind in type_checks and type_checks[kind](value)
                for kind in allowed
            ):
                raise ToolError(
                    f"tool argument {name} must have type {' or '.join(allowed)}"
                )
        if "enum" in schema and value not in schema["enum"]:
            raise ToolError(f"tool argument {name} is not an allowed value")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in schema and value < schema["minimum"]:
                raise ToolError(f"tool argument {name} is below its minimum")
            if "maximum" in schema and value > schema["maximum"]:
                raise ToolError(f"tool argument {name} exceeds its maximum")
        if isinstance(value, str) and "maxLength" in schema:
            if len(value) > int(schema["maxLength"]):
                raise ToolError(f"tool argument {name} is too long")

    def _list(self, path: str, max_entries: int = 200) -> dict[str, Any]:
        root = self.sandbox.resolve_read(path)
        if not root.is_dir():
            raise ToolError("workspace_list requires a directory")
        max_entries = max(1, min(int(max_entries), 1000))
        entries: list[dict[str, Any]] = []
        for item in sorted(root.rglob("*")):
            if len(entries) >= max_entries:
                break
            if item.is_symlink():
                kind = "symlink"
            elif item.is_dir():
                kind = "directory"
            elif item.is_file():
                kind = "file"
            else:
                kind = "other"
            entries.append(
                {
                    "path": self.sandbox.relative_display(item),
                    "kind": kind,
                    "bytes": item.stat().st_size if item.is_file() else None,
                }
            )
        return {
            "root": self.sandbox.relative_display(root),
            "entries": entries,
            "truncated": len(entries) >= max_entries,
        }

    def _read(self, path: str, max_bytes: int = 256_000) -> dict[str, Any]:
        target = self.sandbox.resolve_read(path)
        if not target.is_file():
            raise ToolError("workspace_read_text requires a file")
        max_bytes = max(1, min(int(max_bytes), 1_000_000))
        with target.open("rb") as handle:
            raw = handle.read(max_bytes + 1)
        truncated = len(raw) > max_bytes
        raw = raw[:max_bytes]
        return {
            "path": self.sandbox.relative_display(target),
            "content": raw.decode("utf-8", errors="replace"),
            "truncated": truncated,
            "sha256": self.sandbox.file_hash(target),
        }

    def _search(
        self,
        path: str,
        query: str,
        max_matches: int = 100,
    ) -> dict[str, Any]:
        if not query:
            raise ToolError("search query cannot be empty")
        root = self.sandbox.resolve_read(path)
        candidates = [root] if root.is_file() else sorted(root.rglob("*"))
        matches: list[dict[str, Any]] = []
        max_matches = max(1, min(int(max_matches), 500))
        for candidate in candidates:
            if len(matches) >= max_matches:
                break
            if not candidate.is_file() or candidate.is_symlink():
                continue
            try:
                if candidate.stat().st_size > 2_000_000:
                    continue
                lines = candidate.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for line_number, line in enumerate(lines, start=1):
                if query.casefold() in line.casefold():
                    matches.append(
                        {
                            "path": self.sandbox.relative_display(candidate),
                            "line": line_number,
                            "text": line[:500],
                        }
                    )
                    if len(matches) >= max_matches:
                        break
        return {"matches": matches, "truncated": len(matches) >= max_matches}

    def _hash(self, path: str) -> dict[str, Any]:
        target = self.sandbox.resolve_read(path)
        if not target.is_file():
            raise ToolError("workspace_hash_file requires a file")
        return {
            "path": self.sandbox.relative_display(target),
            "sha256": self.sandbox.file_hash(target),
            "bytes": target.stat().st_size,
        }

    def _diff(self, path: str, proposed_content: str) -> dict[str, Any]:
        target = self.sandbox.resolve_read(path)
        if not target.is_file():
            raise ToolError("workspace_diff_text requires an existing file")
        if len(proposed_content.encode("utf-8")) > 1_000_000:
            raise ToolError("proposed content exceeds the one-megabyte limit")
        current = target.read_text(encoding="utf-8", errors="replace")
        display = self.sandbox.relative_display(target)
        lines = list(
            difflib.unified_diff(
                current.splitlines(keepends=True),
                proposed_content.splitlines(keepends=True),
                fromfile=f"a/{display}",
                tofile=f"b/{display}",
                n=3,
            )
        )
        encoded = "".join(lines).encode("utf-8")
        truncated = len(encoded) > 500_000
        return {
            "path": display,
            "diff": encoded[:500_000].decode("utf-8", errors="replace"),
            "truncated": truncated,
            "current_sha256": self.sandbox.file_hash(target),
        }

    def _write(
        self,
        path: str,
        content: str,
        expected_sha256: str | None,
    ) -> dict[str, Any]:
        target = self.sandbox.resolve_write(path)
        return self.sandbox.atomic_write(
            target,
            content,
            expected_sha256=expected_sha256,
        )

    def _create_directory(self, path: str) -> dict[str, Any]:
        target = self.sandbox.resolve_write(path)
        if target.exists():
            raise ToolError("directory target already exists")
        target.mkdir(mode=0o755)
        return {
            "path": self.sandbox.relative_display(target),
            "created": True,
        }

    def _run_check(
        self,
        path: str,
        check: str,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        working_directory = self.sandbox.resolve_read(path)
        if not working_directory.is_dir():
            raise ToolError("workspace_run_check requires a directory")
        commands = {
            "python_compile": [sys.executable, "-m", "compileall", "-q", "."],
            "python_unittest": [
                sys.executable,
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-v",
            ],
            "npm_test": ["npm", "test", "--silent"],
            "npm_lint": ["npm", "run", "lint", "--silent"],
            "cargo_test": ["cargo", "test", "--locked"],
            "go_test": ["go", "test", "./..."],
        }
        command = commands.get(check)
        if command is None:
            raise ToolError("project check is not allowlisted")
        executable = command[0]
        if executable != sys.executable and shutil.which(executable) is None:
            raise ToolError(f"required executable is unavailable: {executable}")
        timeout_seconds = max(1, min(int(timeout_seconds), 300))
        environment = {
            "PATH": os.environ.get("PATH", ""),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "PYTHONPATH": str(working_directory / "src"),
        }
        limit_callback = None
        if resource is not None:
            def apply_limits() -> None:
                resource.setrlimit(
                    resource.RLIMIT_CPU,
                    (timeout_seconds + 2, timeout_seconds + 3),
                )
                resource.setrlimit(
                    resource.RLIMIT_FSIZE,
                    (2_000_000, 2_000_000),
                )

            limit_callback = apply_limits
        with tempfile.TemporaryFile() as output:
            process = subprocess.Popen(
                command,
                cwd=working_directory,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                shell=False,
                start_new_session=os.name == "posix",
                preexec_fn=limit_callback,
            )
            try:
                exit_code = process.wait(timeout=timeout_seconds)
                timed_out = False
            except subprocess.TimeoutExpired:
                timed_out = True
                if os.name == "posix":
                    os.killpg(process.pid, signal.SIGKILL)
                else:  # pragma: no cover - Windows
                    process.kill()
                exit_code = process.wait(timeout=5)
            output.flush()
            size = output.tell()
            output.seek(0)
            text = output.read(500_000).decode("utf-8", errors="replace")
        return {
            "path": self.sandbox.relative_display(working_directory),
            "check": check,
            "argv": command,
            "exit_code": exit_code,
            "timed_out": timed_out,
            "output": text,
            "output_truncated": size > 500_000,
            "passed": not timed_out and exit_code == 0,
            "network_isolated": False,
        }
