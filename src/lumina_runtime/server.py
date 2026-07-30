"""Dependency-free localhost web console and JSON API."""

from __future__ import annotations

import json
import mimetypes
import os
import secrets
from dataclasses import asdict, is_dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import __version__
from .backup import create_backup, export_workspace_json
from .diagnostics import run_doctor


MAX_BODY_BYTES = 1_000_000
UI_DIR = Path(__file__).parent / "ui"


class ConsoleServerError(RuntimeError):
    pass


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"unsupported JSON value: {type(value).__name__}")


def _is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


class LuminaHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, handler, *, runtime: Any, token: str | None):
        super().__init__(address, handler)
        self.runtime = runtime
        self.token = token


class LuminaHandler(BaseHTTPRequestHandler):
    server_version = f"LuminaConsole/{__version__}"

    @property
    def runtime(self):
        return self.server.runtime  # type: ignore[attr-defined]

    @property
    def token(self) -> str | None:
        return self.server.token  # type: ignore[attr-defined]

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            if parsed.path.startswith("/api/"):
                self._require_api_access()
                self._handle_get(parsed.path, parse_qs(parsed.query))
            else:
                self._serve_asset(parsed.path)
        except Exception as exc:
            self._error(exc)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            self._require_api_access(mutation=True)
            body = self._read_json()
            self._handle_post(parsed.path, body)
        except Exception as exc:
            self._error(exc)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(HTTPStatus.NO_CONTENT)
        self._security_headers()
        self.end_headers()

    def _handle_get(self, path: str, query: dict[str, list[str]]) -> None:
        runtime = self.runtime
        if path == "/api/status":
            self._send_json(runtime.status())
        elif path == "/api/doctor":
            self._send_json(run_doctor(runtime))
        elif path == "/api/sessions":
            limit = self._query_int(query, "limit", 50, 1, 500)
            self._send_json(runtime.database.list_sessions(runtime.workspace_id, limit))
        elif path == "/api/turns":
            session = self._query_required(query, "session")
            limit = self._query_int(query, "limit", 200, 1, 2000)
            self._send_json(runtime.database.list_turns(session, limit))
        elif path == "/api/memory":
            text = self._query_required(query, "q")
            limit = self._query_int(query, "limit", 8, 1, 50)
            self._send_json(
                [asdict(item) for item in runtime.memory.recall(
                    runtime.workspace_id,
                    text,
                    limit=limit,
                )]
            )
        elif path == "/api/memory-sources":
            limit = self._query_int(query, "limit", 100, 1, 1000)
            self._send_json(runtime.list_memory_sources(limit=limit))
        elif path == "/api/memory-review":
            limit = self._query_int(query, "limit", 100, 1, 1000)
            self._send_json(
                runtime.memory.review_queue(
                    runtime.workspace_id,
                    limit=limit,
                )
            )
        elif path == "/api/curiosity":
            limit = self._query_int(query, "limit", 100, 1, 1000)
            session = query.get("session", [None])[0]
            self._send_json(
                runtime.database.list_curiosity_items(
                    runtime.workspace_id,
                    statuses=("open", "researching", "answered", "archived"),
                    session_id=session,
                    limit=limit,
                )
            )
        elif path == "/api/emotion-signals":
            limit = self._query_int(query, "limit", 100, 1, 1000)
            session = query.get("session", [None])[0]
            self._send_json(
                runtime.database.list_emotion_signals(
                    runtime.workspace_id,
                    session_id=session,
                    limit=limit,
                )
            )
        elif path == "/api/consent":
            limit = self._query_int(query, "limit", 100, 1, 1000)
            self._send_json(
                runtime.database.list_consent_records(
                    runtime.workspace_id,
                    limit=limit,
                )
            )
        elif path == "/api/care-records":
            limit = self._query_int(query, "limit", 100, 1, 1000)
            self._send_json(
                runtime.database.list_care_records(
                    runtime.workspace_id,
                    review_states=("candidate", "accepted", "rejected"),
                    limit=limit,
                )
            )
        elif path == "/api/goals":
            limit = self._query_int(query, "limit", 100, 1, 500)
            self._send_json(
                [
                    runtime.planning.as_dict(goal)
                    for goal in runtime.planning.list_goals(
                        runtime.workspace_id,
                        limit=limit,
                    )
                ]
            )
        elif path == "/api/guardian/checkpoints":
            limit = self._query_int(query, "limit", 100, 1, 1000)
            namespace = query.get(
                "namespace",
                ["project-lumina"],
            )[0]
            self._send_json(
                runtime.guardian.list_checkpoints(
                    runtime.workspace_id,
                    namespace,
                    limit=limit,
                )
            )
        elif path == "/api/events":
            limit = self._query_int(query, "limit", 100, 1, 1000)
            session = query.get("session", [None])[0]
            self._send_json(
                runtime.database.list_events(
                    runtime.workspace_id,
                    session_id=session,
                    limit=limit,
                )
            )
        elif path == "/api/approvals":
            self._send_json(
                [
                    asdict(item)
                    for item in runtime.approvals.list_pending(runtime.workspace_id)
                ]
            )
        elif path == "/api/audit":
            limit = self._query_int(query, "limit", 100, 1, 1000)
            self._send_json(
                {
                    "verification": asdict(runtime.audit.verify()),
                    "events": runtime.audit.list_events(limit),
                }
            )
        else:
            self._send_json({"error": "API route not found"}, HTTPStatus.NOT_FOUND)

    def _handle_post(self, path: str, body: dict[str, Any]) -> None:
        runtime = self.runtime
        if path == "/api/chat":
            message = self._required_text(body, "message", max_length=200_000)
            session = self._optional_text(body, "session_id", max_length=128)
            self._send_json(asdict(runtime.respond(message, session)))
        elif path == "/api/sessions":
            title = self._optional_text(body, "title", max_length=200) or "New conversation"
            session_id = runtime.create_session(title)
            self._send_json(
                runtime.database.get_session(session_id),
                HTTPStatus.CREATED,
            )
        elif path == "/api/session-status":
            session = self._required_text(body, "session_id", max_length=128)
            status = self._required_text(body, "status", max_length=32)
            self._send_json(runtime.set_session_status(session, status))
        elif path == "/api/session/summary":
            self._send_json(
                runtime.generate_session_summary(
                    self._required_text(body, "session_id", max_length=128),
                    actor="christopher-web-console",
                )
            )
        elif path == "/api/session/derive-memory":
            self._send_json(
                runtime.derive_session_memory(
                    self._required_text(body, "session_id", max_length=128),
                    actor="christopher-web-console",
                ),
                HTTPStatus.CREATED,
            )
        elif path == "/api/approvals/approve":
            proposal = self._required_text(body, "proposal_id", max_length=128)
            request_hash = self._required_text(body, "request_hash", max_length=128)
            self._send_json(
                runtime.approve_proposal(
                    proposal,
                    request_hash=request_hash,
                    actor="christopher-web-console",
                )
            )
        elif path == "/api/approvals/deny":
            proposal = self._required_text(body, "proposal_id", max_length=128)
            reason = self._optional_text(body, "reason", max_length=1000)
            self._send_json(
                runtime.deny_proposal(
                    proposal,
                    actor="christopher-web-console",
                    reason=reason or "Denied in local web console",
                )
            )
        elif path == "/api/approvals/apply":
            proposal = self._required_text(body, "proposal_id", max_length=128)
            request_hash = self._required_text(body, "request_hash", max_length=128)
            self._send_json(
                runtime.apply_proposal(
                    proposal,
                    request_hash=request_hash,
                )
            )
        elif path == "/api/guardian/learn":
            self._send_json(
                runtime.guardian_learn(
                    user_input=self._required_text(body, "user_input", 200_000),
                    assistant_response=self._required_text(
                        body,
                        "assistant_response",
                        200_000,
                    ),
                    quality=float(body.get("quality", 0.5)),
                    namespace=self._optional_text(body, "namespace", 100)
                    or "project-lumina",
                )
            )
        elif path == "/api/guardian/propose-architecture":
            self._send_json(
                runtime.guardian_propose_architecture(
                    hidden_dimensions=int(body.get("hidden_dimensions", 0)),
                    reason=self._required_text(body, "reason", 1000),
                    namespace=self._optional_text(body, "namespace", 100)
                    or "project-lumina",
                    epochs_per_example=int(body.get("epochs_per_example", 6)),
                    session_id=self._optional_text(body, "session_id", 128),
                    actor="christopher-web-console",
                ),
                HTTPStatus.CREATED,
            )
        elif path == "/api/guardian/prepare-rollback":
            self._send_json(
                runtime.guardian_prepare_rollback(
                    checkpoint_id=self._required_text(
                        body,
                        "checkpoint_id",
                        128,
                    ),
                    reason=self._required_text(body, "reason", 1000),
                    namespace=self._optional_text(body, "namespace", 100)
                    or "project-lumina",
                    session_id=self._optional_text(body, "session_id", 128),
                    actor="christopher-web-console",
                ),
                HTTPStatus.CREATED,
            )
        elif path == "/api/memory/review":
            self._send_json(
                runtime.review_memory(
                    self._required_text(body, "memory_id", 128),
                    self._required_text(body, "decision", 32),
                    actor="christopher-web-console",
                )
            )
        elif path == "/api/memory/import":
            tags = body.get("tags", [])
            if not isinstance(tags, list) or not all(
                isinstance(tag, str) for tag in tags
            ):
                raise ValueError("tags must be a list of text values")
            self._send_json(
                runtime.import_memory_markdown(
                    title=self._required_text(body, "title", 500),
                    content=self._required_text(body, "content", 800_000),
                    origin=self._optional_text(body, "origin", 2_000)
                    or "web-console-inline",
                    tags=tags,
                    actor="christopher-web-console",
                ),
                HTTPStatus.CREATED,
            )
        elif path == "/api/memory/verify":
            self._send_json(
                runtime.verify_memory_source(
                    self._required_text(body, "source_id", 128),
                    actor="christopher-web-console",
                )
            )
        elif path == "/api/memory/supersede":
            tags = body.get("tags")
            if tags is not None and not isinstance(tags, list):
                raise ValueError("tags must be a list")
            self._send_json(
                runtime.supersede_memory(
                    self._required_text(body, "memory_id", 128),
                    title=self._optional_text(body, "title", 500),
                    content=self._optional_text(body, "content", 200_000),
                    kind=self._optional_text(body, "kind", 100),
                    confidence=(
                        None
                        if body.get("confidence") is None
                        else float(body["confidence"])
                    ),
                    salience=(
                        None
                        if body.get("salience") is None
                        else float(body["salience"])
                    ),
                    tags=tags,
                    requires_review=bool(body.get("requires_review", False)),
                    actor="christopher-web-console",
                ),
                HTTPStatus.CREATED,
            )
        elif path == "/api/curiosity/status":
            self._send_json(
                runtime.set_curiosity_status(
                    self._required_text(body, "curiosity_id", 128),
                    self._required_text(body, "status", 32),
                    answer_summary=self._optional_text(
                        body,
                        "answer_summary",
                        10_000,
                    )
                    or "",
                    actor="christopher-web-console",
                )
            )
        elif path == "/api/care-records":
            self._send_json(
                runtime.create_care_record(
                    record_type=self._required_text(body, "record_type", 32),
                    title=self._required_text(body, "title", 500),
                    details=self._optional_text(body, "details", 20_000) or "",
                    severity=self._optional_text(body, "severity", 32) or "info",
                    impact_score=float(body.get("impact_score", 0.0)),
                    session_id=self._optional_text(body, "session_id", 128),
                    source_turn_id=self._optional_text(
                        body,
                        "source_turn_id",
                        128,
                    ),
                    actor="christopher-web-console",
                ),
                HTTPStatus.CREATED,
            )
        elif path == "/api/care/review":
            self._send_json(
                runtime.review_care_record(
                    self._required_text(body, "care_record_id", 128),
                    self._required_text(body, "decision", 32),
                    actor="christopher-web-console",
                )
            )
        elif path == "/api/care/resolve":
            self._send_json(
                runtime.resolve_care_record(
                    self._required_text(body, "care_record_id", 128),
                    resolved=bool(body.get("resolved", True)),
                    actor="christopher-web-console",
                )
            )
        elif path == "/api/goals":
            tasks = body.get("tasks", [])
            if not isinstance(tasks, list):
                raise ValueError("tasks must be a list")
            self._send_json(
                runtime.create_goal(
                    title=self._required_text(body, "title", 200),
                    description=self._optional_text(
                        body,
                        "description",
                        10_000,
                    )
                    or "",
                    success_criteria=self._optional_text(
                        body,
                        "success_criteria",
                        5_000,
                    )
                    or "",
                    priority=int(body.get("priority", 50)),
                    tasks=tasks,
                    source_session_id=self._optional_text(
                        body,
                        "source_session_id",
                        128,
                    ),
                    actor="christopher-web-console",
                ),
                HTTPStatus.CREATED,
            )
        elif path == "/api/goals/status":
            self._send_json(
                runtime.set_goal_status(
                    self._required_text(body, "goal_id", 128),
                    self._required_text(body, "status", 32),
                    actor="christopher-web-console",
                )
            )
        elif path == "/api/goals/task-status":
            evidence = body.get("evidence", [])
            if not isinstance(evidence, list):
                raise ValueError("evidence must be a list")
            self._send_json(
                runtime.set_goal_task_status(
                    self._required_text(body, "goal_id", 128),
                    self._required_text(body, "task_id", 128),
                    self._required_text(body, "status", 32),
                    result_summary=self._optional_text(
                        body,
                        "result_summary",
                        10_000,
                    )
                    or "",
                    evidence=evidence,
                    actor="christopher-web-console",
                )
            )
        elif path == "/api/backup":
            self._send_json(asdict(create_backup(runtime.settings)), HTTPStatus.CREATED)
        elif path == "/api/export":
            output = runtime.settings.home / "exports" / "lumina-readable-export.json"
            self._send_json(export_workspace_json(runtime, output), HTTPStatus.CREATED)
        else:
            self._send_json({"error": "API route not found"}, HTTPStatus.NOT_FOUND)

    def _serve_asset(self, path: str) -> None:
        asset_name = "index.html" if path in {"", "/"} else path.removeprefix("/")
        if asset_name not in {"index.html", "app.js", "styles.css"}:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        asset = UI_DIR / asset_name
        if not asset.is_file():
            raise ConsoleServerError("web console assets are missing")
        data = asset.read_bytes()
        media_type = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{media_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._security_headers()
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict[str, Any]:
        content_type = self.headers.get("Content-Type", "")
        if content_type.split(";", 1)[0].strip().lower() != "application/json":
            raise ValueError("Content-Type must be application/json")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("invalid Content-Length") from exc
        if length <= 0 or length > MAX_BODY_BYTES:
            raise ValueError(f"request body must be 1–{MAX_BODY_BYTES} bytes")
        try:
            value = json.loads(self.rfile.read(length))
        except json.JSONDecodeError as exc:
            raise ValueError("request body is not valid JSON") from exc
        if not isinstance(value, dict):
            raise ValueError("request body must be a JSON object")
        return value

    def _require_api_access(self, mutation: bool = False) -> None:
        if self.token:
            supplied = self.headers.get("X-Lumina-Token") or ""
            if not secrets.compare_digest(supplied, self.token):
                raise PermissionError("valid Lumina console token required")
        host_header = self.headers.get("Host") or ""
        try:
            request_host = urlparse(f"//{host_header}").hostname
        except ValueError as exc:
            raise PermissionError("invalid Host header") from exc
        bound_host = str(self.server.server_address[0])  # type: ignore[attr-defined]
        if _is_loopback(bound_host):
            allowed_hosts = {"127.0.0.1", "::1", "localhost"}
            if not request_host or request_host.lower() not in allowed_hosts:
                raise PermissionError("non-loopback Host header denied")
        if mutation and self.headers.get("X-Lumina-Request") != "local-console":
            raise PermissionError("local console request marker required")
        origin = self.headers.get("Origin")
        if origin:
            expected = f"http://{self.headers.get('Host')}"
            if origin.rstrip("/") != expected.rstrip("/"):
                raise PermissionError("cross-origin API access denied")

    def _send_json(
        self,
        payload: Any,
        status: HTTPStatus = HTTPStatus.OK,
    ) -> None:
        data = json.dumps(
            payload,
            ensure_ascii=False,
            default=_jsonable,
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._security_headers()
        self.end_headers()
        self.wfile.write(data)

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
        )
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")

    def _error(self, exc: Exception) -> None:
        if isinstance(exc, PermissionError):
            status = HTTPStatus.FORBIDDEN
        elif isinstance(exc, KeyError):
            status = HTTPStatus.NOT_FOUND
        elif isinstance(exc, (ValueError, TypeError)):
            status = HTTPStatus.BAD_REQUEST
        else:
            status = HTTPStatus.CONFLICT
        detail = str(exc)[:1000] or type(exc).__name__
        try:
            self._send_json({"error": detail}, status)
        except (BrokenPipeError, ConnectionResetError):
            pass

    @staticmethod
    def _required_text(
        body: dict[str, Any],
        key: str,
        max_length: int,
    ) -> str:
        value = body.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{key} must be non-empty text")
        if len(value) > max_length:
            raise ValueError(f"{key} exceeds {max_length} characters")
        return value.strip()

    @staticmethod
    def _optional_text(
        body: dict[str, Any],
        key: str,
        max_length: int,
    ) -> str | None:
        value = body.get(key)
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError(f"{key} must be text")
        if len(value) > max_length:
            raise ValueError(f"{key} exceeds {max_length} characters")
        return value.strip() or None

    @staticmethod
    def _query_required(query: dict[str, list[str]], key: str) -> str:
        value = query.get(key, [""])[0].strip()
        if not value:
            raise ValueError(f"missing query parameter: {key}")
        return value

    @staticmethod
    def _query_int(
        query: dict[str, list[str]],
        key: str,
        default: int,
        minimum: int,
        maximum: int,
    ) -> int:
        try:
            value = int(query.get(key, [str(default)])[0])
        except ValueError as exc:
            raise ValueError(f"{key} must be an integer") from exc
        return max(minimum, min(maximum, value))

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[lumina-web] {self.address_string()} {format % args}")


def serve(runtime: Any, *, host: str = "127.0.0.1", port: int = 8765) -> None:
    token = os.environ.get("LUMINA_SERVER_TOKEN") or None
    if not _is_loopback(host):
        if not token or len(token) < 24:
            raise ConsoleServerError(
                "non-loopback binding requires LUMINA_SERVER_TOKEN "
                "with at least 24 characters"
            )
    if port < 1 or port > 65535:
        raise ConsoleServerError("port must be between 1 and 65535")
    server = LuminaHTTPServer(
        (host, port),
        LuminaHandler,
        runtime=runtime,
        token=token,
    )
    print(f"Lumina console: http://{host}:{server.server_port}")
    print("Press Ctrl+C to stop. Runtime state remains on disk.")
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\nLumina console stopped.")
    finally:
        server.server_close()
        runtime.shutdown()
