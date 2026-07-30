"""Command-line operator interface for Lumina Runtime."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from .backup import create_backup, export_workspace_json, inspect_backup, restore_backup
from .config import Settings, load_env_file
from .diagnostics import run_doctor
from .memory_vault import MAX_DOCUMENT_BYTES
from .runtime import LuminaRuntime


def _json_default(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"not JSON serializable: {type(value).__name__}")


def _print_json(value: Any) -> None:
    print(json.dumps(value, indent=2, ensure_ascii=False, default=_json_default))


def _runtime(args: argparse.Namespace) -> LuminaRuntime:
    base = Path(args.base_dir).resolve()
    load_env_file(base / ".env")
    return LuminaRuntime.from_env(base)


def _chat(runtime: LuminaRuntime, session_id: str | None = None) -> int:
    print(
        "Lumina Runtime — local-first operator console\n"
        "Type /status, /new, /sessions, /approvals, or /quit."
    )
    current = session_id
    while True:
        try:
            line = input("\nChristopher> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSession paused.")
            return 0
        if not line:
            continue
        if line in {"/quit", "/exit"}:
            return 0
        if line == "/new":
            current = runtime.create_session()
            print(f"New session: {current}")
            continue
        if line == "/status":
            _print_json(runtime.status())
            continue
        if line == "/sessions":
            _print_json(runtime.database.list_sessions(runtime.workspace_id))
            continue
        if line == "/approvals":
            _print_json(
                [asdict(item) for item in runtime.approvals.list_pending(runtime.workspace_id)]
            )
            continue
        try:
            reply = runtime.respond(line, current)
        except Exception as exc:
            print(f"Lumina error: {exc}", file=sys.stderr)
            continue
        current = reply.session_id
        print(f"\nLumina [{reply.bridge}/{reply.model}]> {reply.text}")
        if reply.pending_approvals:
            print(
                "\nPending exact-request approvals: "
                + ", ".join(reply.pending_approvals)
            )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lumina",
        description="Local-first Project Lumina runtime",
    )
    parser.add_argument(
        "--base-dir",
        default=".",
        help="Base directory for relative settings and workspace roots",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("status", help="Show runtime state")
    subparsers.add_parser(
        "kernel-status",
        help="Probe the Lumina userspace kernel and every registered component",
    )
    subparsers.add_parser(
        "kernel-heartbeat",
        help="Probe components and record one in-memory liveness heartbeat",
    )
    subparsers.add_parser(
        "neural-status",
        help="Show the persistent Guardian neural-core checkpoint state",
    )
    subparsers.add_parser("doctor", help="Run installation diagnostics")

    ask = subparsers.add_parser("ask", help="Send one message")
    ask.add_argument("message")
    ask.add_argument("--session")

    chat = subparsers.add_parser("chat", help="Open an interactive console")
    chat.add_argument("--session")

    sessions = subparsers.add_parser("sessions", help="List conversations")
    sessions.add_argument("--limit", type=int, default=50)

    turns = subparsers.add_parser("turns", help="List conversation turns")
    turns.add_argument("session")
    turns.add_argument("--limit", type=int, default=100)

    session_status = subparsers.add_parser(
        "session-status",
        help="Pause, complete, deactivate, or reactivate a session",
    )
    session_status.add_argument("session")
    session_status.add_argument(
        "status",
        choices=("active", "paused", "completed", "deactivated"),
    )

    session_summary = subparsers.add_parser(
        "session-summary",
        help="Generate a deterministic source-backed session summary",
    )
    session_summary.add_argument("session")
    session_summary.add_argument("--actor", default="christopher-local")

    session_memory = subparsers.add_parser(
        "session-derive-memory",
        help="Create a review-gated episodic memory from a session",
    )
    session_memory.add_argument("session")
    session_memory.add_argument("--actor", default="christopher-local")

    memory = subparsers.add_parser("memory", help="Search accepted Nexus memory")
    memory.add_argument("query")
    memory.add_argument("--limit", type=int, default=8)

    memory_import = subparsers.add_parser(
        "memory-import",
        help="Import one Markdown document as review-gated memory candidates",
    )
    memory_import.add_argument("file")
    memory_import.add_argument("--title")
    memory_import.add_argument("--tag", action="append", default=[])
    memory_import.add_argument("--actor", default="christopher-local")

    memory_sources = subparsers.add_parser(
        "memory-sources",
        help="List content-hashed Markdown sources in the Nexus vault",
    )
    memory_sources.add_argument("--limit", type=int, default=100)

    memory_verify = subparsers.add_parser(
        "memory-verify",
        help="Verify one Markdown source against its recorded SHA-256",
    )
    memory_verify.add_argument("source")
    memory_verify.add_argument("--actor", default="christopher-local")

    memory_queue = subparsers.add_parser(
        "memory-review-queue",
        help="List memory candidates awaiting operator review",
    )
    memory_queue.add_argument("--limit", type=int, default=100)

    memory_review = subparsers.add_parser(
        "memory-review",
        help="Accept or reject one exact memory candidate",
    )
    memory_review.add_argument("memory")
    memory_review.add_argument("decision", choices=("accepted", "rejected"))
    memory_review.add_argument("--actor", default="christopher-local")

    memory_supersede = subparsers.add_parser(
        "memory-supersede",
        help="Create a provenance-linked correction for one memory",
    )
    memory_supersede.add_argument("memory")
    memory_supersede.add_argument("content")
    memory_supersede.add_argument("--title")
    memory_supersede.add_argument("--kind")
    memory_supersede.add_argument("--confidence", type=float)
    memory_supersede.add_argument("--salience", type=float)
    memory_supersede.add_argument("--tag", action="append")
    memory_supersede.add_argument("--requires-review", action="store_true")
    memory_supersede.add_argument("--actor", default="christopher-local")

    curiosity = subparsers.add_parser(
        "curiosity",
        help="List unresolved curiosity items",
    )
    curiosity.add_argument("--all", action="store_true")
    curiosity.add_argument("--session")
    curiosity.add_argument("--limit", type=int, default=100)

    curiosity_status = subparsers.add_parser(
        "curiosity-status",
        help="Update one curiosity item's explicit lifecycle state",
    )
    curiosity_status.add_argument("item")
    curiosity_status.add_argument(
        "status",
        choices=("open", "researching", "answered", "archived"),
    )
    curiosity_status.add_argument("--answer", default="")
    curiosity_status.add_argument("--actor", default="christopher-local")

    emotion_signals = subparsers.add_parser(
        "emotion-signals",
        help="List bounded lexical tone signals",
    )
    emotion_signals.add_argument("--session")
    emotion_signals.add_argument("--limit", type=int, default=100)

    consent_history = subparsers.add_parser(
        "consent-history",
        help="List persisted exact approval and denial decisions",
    )
    consent_history.add_argument("--limit", type=int, default=100)

    care_records = subparsers.add_parser(
        "care-records",
        help="List welfare, harm, and care records",
    )
    care_records.add_argument("--include-candidates", action="store_true")
    care_records.add_argument("--include-resolved", action="store_true")
    care_records.add_argument("--limit", type=int, default=100)

    care_propose = subparsers.add_parser(
        "care-propose",
        help="Propose a review-gated welfare, harm, or care record",
    )
    care_propose.add_argument("record_type", choices=("welfare", "harm", "care"))
    care_propose.add_argument("title")
    care_propose.add_argument("--details", default="")
    care_propose.add_argument(
        "--severity",
        choices=("info", "low", "medium", "high", "critical"),
        default="info",
    )
    care_propose.add_argument("--impact", type=float, default=0.0)
    care_propose.add_argument("--session")
    care_propose.add_argument("--source-turn")
    care_propose.add_argument("--actor", default="christopher-local")

    care_review = subparsers.add_parser(
        "care-review",
        help="Accept or reject one exact care record candidate",
    )
    care_review.add_argument("record")
    care_review.add_argument("decision", choices=("accepted", "rejected"))
    care_review.add_argument("--actor", default="christopher-local")

    care_resolve = subparsers.add_parser(
        "care-resolve",
        help="Resolve or reopen one accepted care record",
    )
    care_resolve.add_argument("record")
    care_resolve.add_argument("--reopen", action="store_true")
    care_resolve.add_argument("--actor", default="christopher-local")

    events = subparsers.add_parser("events", help="List runtime events")
    events.add_argument("--session")
    events.add_argument("--limit", type=int, default=100)

    approvals = subparsers.add_parser("approvals", help="List pending proposals")
    approvals.add_argument("--all", action="store_true")

    approve = subparsers.add_parser("approve", help="Approve an exact proposal")
    approve.add_argument("proposal")
    approve.add_argument("request_hash")
    approve.add_argument("--actor", default="christopher-local")

    deny = subparsers.add_parser("deny", help="Deny a proposal")
    deny.add_argument("proposal")
    deny.add_argument("--reason", default="Denied by local operator")
    deny.add_argument("--actor", default="christopher-local")

    apply = subparsers.add_parser("apply", help="Execute an approved proposal")
    apply.add_argument("proposal")
    apply.add_argument("request_hash")

    learn = subparsers.add_parser(
        "guardian-learn",
        help="Explicitly add one reviewed Guardian interaction",
    )
    learn.add_argument("user_input")
    learn.add_argument("assistant_response")
    learn.add_argument("--quality", type=float, default=0.5)
    learn.add_argument("--namespace", default="project-lumina")

    checkpoints = subparsers.add_parser(
        "guardian-checkpoints",
        help="List hash-verified Guardian checkpoints and the active version",
    )
    checkpoints.add_argument("--namespace", default="project-lumina")
    checkpoints.add_argument("--limit", type=int, default=100)

    guardian_architecture = subparsers.add_parser(
        "guardian-propose-architecture",
        help="Propose a bounded Guardian architecture change for approval",
    )
    guardian_architecture.add_argument("hidden_dimensions", type=int)
    guardian_architecture.add_argument("reason")
    guardian_architecture.add_argument(
        "--namespace",
        default="project-lumina",
    )
    guardian_architecture.add_argument("--epochs-per-example", type=int, default=6)
    guardian_architecture.add_argument("--session")
    guardian_architecture.add_argument("--actor", default="christopher-local")

    guardian_rollback = subparsers.add_parser(
        "guardian-prepare-rollback",
        help="Prepare an exact Guardian checkpoint rollback for approval",
    )
    guardian_rollback.add_argument("checkpoint")
    guardian_rollback.add_argument("reason")
    guardian_rollback.add_argument("--namespace", default="project-lumina")
    guardian_rollback.add_argument("--session")
    guardian_rollback.add_argument("--actor", default="christopher-local")

    goals = subparsers.add_parser(
        "goals",
        help="List durable Lumina goals and their manual tasks",
    )
    goals.add_argument("--limit", type=int, default=100)

    goal_create = subparsers.add_parser(
        "goal-create",
        help="Create a proposed goal from a bounded JSON task list",
    )
    goal_create.add_argument("title")
    goal_create.add_argument("--description", default="")
    goal_create.add_argument("--success-criteria", default="")
    goal_create.add_argument("--priority", type=int, default=50)
    goal_create.add_argument(
        "--tasks",
        type=Path,
        help="JSON file containing a list of task objects",
    )
    goal_create.add_argument("--session")
    goal_create.add_argument("--actor", default="christopher-local")

    goal_status = subparsers.add_parser(
        "goal-status",
        help="Change one goal lifecycle state",
    )
    goal_status.add_argument("goal")
    goal_status.add_argument(
        "status",
        choices=("active", "paused", "completed", "cancelled"),
    )
    goal_status.add_argument("--actor", default="christopher-local")

    task_status = subparsers.add_parser(
        "goal-task-status",
        help="Change a manual goal task state and attach evidence",
    )
    task_status.add_argument("goal")
    task_status.add_argument("task")
    task_status.add_argument(
        "status",
        choices=(
            "pending",
            "ready",
            "blocked",
            "in_progress",
            "completed",
            "cancelled",
            "failed",
        ),
    )
    task_status.add_argument("--result", default="")
    task_status.add_argument(
        "--evidence",
        type=Path,
        help="JSON file containing a list of evidence objects",
    )
    task_status.add_argument("--actor", default="christopher-local")

    fractal = subparsers.add_parser(
        "fractal",
        help="Inspect one branch-aware Inverted Fractal Ball trace",
    )
    fractal.add_argument("text")
    fractal.add_argument(
        "--anchor",
        default="",
        help="Optional CenterAnchor context for the diagnostic trace",
    )

    subparsers.add_parser(
        "fiber-certificate",
        help="Verify the exact three-point constant-Jacobian collision",
    )

    aegis_status = subparsers.add_parser(
        "aegis-status",
        help="Show the external defensive-broker boundary",
    )

    aegis_propose = subparsers.add_parser(
        "aegis-propose",
        help="Create an exact approval proposal for a defensive broker request",
    )
    aegis_propose.add_argument("action")
    aegis_propose.add_argument("target")
    aegis_propose.add_argument(
        "--parameters",
        default="{}",
        help="Bounded JSON object matching the selected action",
    )
    aegis_propose.add_argument("--session")

    aegis_queue = subparsers.add_parser(
        "aegis-queue",
        help="Queue an approved request for the external broker",
    )
    aegis_queue.add_argument("proposal")
    aegis_queue.add_argument("request_hash")

    aegis_receipt = subparsers.add_parser(
        "aegis-receipt",
        help="Verify and record a signed external-broker receipt",
    )
    aegis_receipt.add_argument("receipt", type=Path)
    aegis_receipt.add_argument("--session")

    backup = subparsers.add_parser("backup", help="Create a verified state backup")
    backup.add_argument("--output", type=Path)

    inspect = subparsers.add_parser("inspect-backup", help="Validate a backup")
    inspect.add_argument("archive", type=Path)

    restore = subparsers.add_parser("restore", help="Restore a verified backup")
    restore.add_argument("archive", type=Path)
    restore.add_argument(
        "--confirm-restore",
        action="store_true",
        help="Required: confirms replacement of current runtime state",
    )
    restore.add_argument(
        "--allow-unverified-source-vault",
        action="store_true",
        help="Forensic recovery only: permit a backup marked with vault mismatch",
    )

    export = subparsers.add_parser("export", help="Create readable JSON export")
    export.add_argument("output", type=Path)

    evaluate = subparsers.add_parser("eval", help="Run isolated runtime evaluations")
    evaluate.add_argument(
        "--tier",
        choices=("smoke", "core", "security"),
        default="core",
    )
    evaluate.add_argument("--output", type=Path)

    lab = subparsers.add_parser(
        "lab",
        help="Run one validated specialist-model JSON job",
    )
    lab.add_argument("job", type=Path)

    release = subparsers.add_parser(
        "release",
        help="Build and verify a secret-resistant source release",
    )
    release.add_argument("--output-dir", type=Path, default=Path("release"))

    verify_release_parser = subparsers.add_parser(
        "verify-release",
        help="Verify every file in a Lumina source release",
    )
    verify_release_parser.add_argument("archive", type=Path)

    serve = subparsers.add_parser("serve", help="Start the local web console")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)

    return parser


def _run_stateless_command(args: argparse.Namespace) -> int | None:
    """Run commands that must not create or mutate a Lumina state directory."""

    if args.command == "eval":
        from .evals import run_evaluations, write_report

        base = Path(args.base_dir).resolve()
        load_env_file(base / ".env")
        report = run_evaluations(
            Settings.from_env(base).canon_path,
            tier=args.tier,
        )
        if args.output:
            write_report(report, args.output)
        _print_json(asdict(report))
        return 0 if report.success else 1
    if args.command == "fiber-certificate":
        from .fractal import KellerFiberMap

        _print_json(
            {
                "valid": KellerFiberMap.verify_certificate(),
                "jacobian_determinant": "-2",
                "witnesses": [
                    [str(value) for value in point]
                    for point in KellerFiberMap.WITNESSES
                ],
                "target": [
                    str(value)
                    for value in KellerFiberMap.COLLISION_TARGET
                ],
                "use": "diagnostic-only; never a canonical memory key",
            }
        )
        return 0
    if args.command == "lab":
        from .lab import run_job

        try:
            job = json.loads(args.job.read_text("utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("lab job file is not valid JSON") from exc
        if not isinstance(job, dict):
            raise ValueError("lab job must be a JSON object")
        _print_json(run_job(job))
        return 0
    if args.command == "release":
        from .release import build_release

        _print_json(
            asdict(
                build_release(
                    Path(args.base_dir),
                    args.output_dir,
                )
            )
        )
        return 0
    if args.command == "verify-release":
        from .release import verify_release

        _print_json(verify_release(args.archive))
        return 0
    return None


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        stateless_result = _run_stateless_command(args)
        if stateless_result is not None:
            return stateless_result
        runtime = _runtime(args)
        if args.command == "status":
            _print_json(runtime.status())
        elif args.command == "kernel-status":
            _print_json(runtime.kernel.status_dict())
        elif args.command == "kernel-heartbeat":
            _print_json(asdict(runtime.kernel.heartbeat()))
        elif args.command == "neural-status":
            _print_json(
                runtime.guardian.status(
                    runtime.workspace_id,
                    "project-lumina",
                )
            )
        elif args.command == "doctor":
            report = run_doctor(runtime)
            _print_json(report)
            return 1 if report["overall"] == "fail" else 0
        elif args.command == "ask":
            _print_json(asdict(runtime.respond(args.message, args.session)))
        elif args.command == "chat":
            return _chat(runtime, args.session)
        elif args.command == "sessions":
            _print_json(
                runtime.database.list_sessions(runtime.workspace_id, args.limit)
            )
        elif args.command == "turns":
            _print_json(runtime.database.list_turns(args.session, args.limit))
        elif args.command == "session-status":
            _print_json(runtime.set_session_status(args.session, args.status))
        elif args.command == "session-summary":
            _print_json(
                runtime.generate_session_summary(
                    args.session,
                    actor=args.actor,
                )
            )
        elif args.command == "session-derive-memory":
            _print_json(
                runtime.derive_session_memory(
                    args.session,
                    actor=args.actor,
                )
            )
        elif args.command == "memory":
            _print_json(
                [
                    asdict(item)
                    for item in runtime.memory.recall(
                        runtime.workspace_id,
                        args.query,
                        limit=args.limit,
                    )
                ]
            )
        elif args.command == "memory-import":
            source = Path(args.file).expanduser().resolve()
            if not source.is_file():
                raise FileNotFoundError(f"Markdown file not found: {source}")
            if source.stat().st_size > MAX_DOCUMENT_BYTES:
                raise ValueError(
                    f"Markdown file exceeds {MAX_DOCUMENT_BYTES} bytes"
                )
            content = source.read_text(encoding="utf-8")
            _print_json(
                runtime.import_memory_markdown(
                    title=args.title or source.stem,
                    content=content,
                    origin=f"local-file:{source}",
                    tags=args.tag,
                    actor=args.actor,
                )
            )
        elif args.command == "memory-sources":
            _print_json(runtime.list_memory_sources(limit=args.limit))
        elif args.command == "memory-verify":
            _print_json(
                runtime.verify_memory_source(
                    args.source,
                    actor=args.actor,
                )
            )
        elif args.command == "memory-review-queue":
            _print_json(
                runtime.memory.review_queue(
                    runtime.workspace_id,
                    limit=args.limit,
                )
            )
        elif args.command == "memory-review":
            _print_json(
                runtime.review_memory(
                    args.memory,
                    args.decision,
                    actor=args.actor,
                )
            )
        elif args.command == "memory-supersede":
            _print_json(
                runtime.supersede_memory(
                    args.memory,
                    title=args.title,
                    content=args.content,
                    kind=args.kind,
                    confidence=args.confidence,
                    salience=args.salience,
                    tags=args.tag,
                    requires_review=args.requires_review,
                    actor=args.actor,
                )
            )
        elif args.command == "curiosity":
            statuses = (
                ("open", "researching", "answered", "archived")
                if args.all
                else ("open", "researching")
            )
            _print_json(
                runtime.database.list_curiosity_items(
                    runtime.workspace_id,
                    statuses=statuses,
                    session_id=args.session,
                    limit=args.limit,
                )
            )
        elif args.command == "curiosity-status":
            _print_json(
                runtime.set_curiosity_status(
                    args.item,
                    args.status,
                    answer_summary=args.answer,
                    actor=args.actor,
                )
            )
        elif args.command == "emotion-signals":
            _print_json(
                runtime.database.list_emotion_signals(
                    runtime.workspace_id,
                    session_id=args.session,
                    limit=args.limit,
                )
            )
        elif args.command == "consent-history":
            _print_json(
                runtime.database.list_consent_records(
                    runtime.workspace_id,
                    limit=args.limit,
                )
            )
        elif args.command == "care-records":
            states = (
                ("candidate", "accepted", "rejected")
                if args.include_candidates
                else ("accepted",)
            )
            _print_json(
                runtime.database.list_care_records(
                    runtime.workspace_id,
                    review_states=states,
                    unresolved_only=not args.include_resolved,
                    limit=args.limit,
                )
            )
        elif args.command == "care-propose":
            _print_json(
                runtime.create_care_record(
                    record_type=args.record_type,
                    title=args.title,
                    details=args.details,
                    severity=args.severity,
                    impact_score=args.impact,
                    session_id=args.session,
                    source_turn_id=args.source_turn,
                    actor=args.actor,
                )
            )
        elif args.command == "care-review":
            _print_json(
                runtime.review_care_record(
                    args.record,
                    args.decision,
                    actor=args.actor,
                )
            )
        elif args.command == "care-resolve":
            _print_json(
                runtime.resolve_care_record(
                    args.record,
                    resolved=not args.reopen,
                    actor=args.actor,
                )
            )
        elif args.command == "events":
            _print_json(
                runtime.database.list_events(
                    runtime.workspace_id,
                    session_id=args.session,
                    limit=args.limit,
                )
            )
        elif args.command == "approvals":
            proposals = (
                runtime.approvals.list_pending(runtime.workspace_id)
                if not args.all
                else runtime.approvals.list_all(runtime.workspace_id)
            )
            _print_json([asdict(item) for item in proposals])
        elif args.command == "approve":
            _print_json(
                runtime.approve_proposal(
                    args.proposal,
                    request_hash=args.request_hash,
                    actor=args.actor,
                )
            )
        elif args.command == "deny":
            _print_json(
                runtime.deny_proposal(
                    args.proposal,
                    actor=args.actor,
                    reason=args.reason,
                )
            )
        elif args.command == "apply":
            _print_json(
                runtime.apply_proposal(
                    args.proposal,
                    request_hash=args.request_hash,
                )
            )
        elif args.command == "guardian-learn":
            _print_json(
                runtime.guardian_learn(
                    user_input=args.user_input,
                    assistant_response=args.assistant_response,
                    quality=args.quality,
                    namespace=args.namespace,
                )
            )
        elif args.command == "guardian-checkpoints":
            _print_json(
                runtime.guardian.list_checkpoints(
                    runtime.workspace_id,
                    args.namespace,
                    limit=args.limit,
                )
            )
        elif args.command == "guardian-propose-architecture":
            _print_json(
                runtime.guardian_propose_architecture(
                    hidden_dimensions=args.hidden_dimensions,
                    reason=args.reason,
                    namespace=args.namespace,
                    epochs_per_example=args.epochs_per_example,
                    session_id=args.session,
                    actor=args.actor,
                )
            )
        elif args.command == "guardian-prepare-rollback":
            _print_json(
                runtime.guardian_prepare_rollback(
                    checkpoint_id=args.checkpoint,
                    reason=args.reason,
                    namespace=args.namespace,
                    session_id=args.session,
                    actor=args.actor,
                )
            )
        elif args.command == "goals":
            _print_json(
                [
                    runtime.planning.as_dict(goal)
                    for goal in runtime.planning.list_goals(
                        runtime.workspace_id,
                        limit=args.limit,
                    )
                ]
            )
        elif args.command == "goal-create":
            tasks = []
            if args.tasks is not None:
                try:
                    tasks = json.loads(args.tasks.read_text("utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise ValueError("--tasks file is not valid JSON") from exc
                if not isinstance(tasks, list):
                    raise ValueError("--tasks JSON must contain a list")
            _print_json(
                runtime.create_goal(
                    title=args.title,
                    description=args.description,
                    success_criteria=args.success_criteria,
                    priority=args.priority,
                    tasks=tasks,
                    source_session_id=args.session,
                    actor=args.actor,
                )
            )
        elif args.command == "goal-status":
            _print_json(
                runtime.set_goal_status(
                    args.goal,
                    args.status,
                    actor=args.actor,
                )
            )
        elif args.command == "goal-task-status":
            evidence = []
            if args.evidence is not None:
                try:
                    evidence = json.loads(args.evidence.read_text("utf-8"))
                except (OSError, json.JSONDecodeError) as exc:
                    raise ValueError(
                        "--evidence file is not valid JSON"
                    ) from exc
                if not isinstance(evidence, list):
                    raise ValueError("--evidence JSON must contain a list")
            _print_json(
                runtime.set_goal_task_status(
                    args.goal,
                    args.task,
                    args.status,
                    result_summary=args.result,
                    evidence=evidence,
                    actor=args.actor,
                )
            )
        elif args.command == "fractal":
            _print_json(
                asdict(
                    runtime.fractal_ball.process(
                        args.text,
                        args.anchor,
                    )
                )
            )
        elif args.command == "aegis-status":
            _print_json(runtime.aegis.status())
        elif args.command == "aegis-propose":
            try:
                parameters = json.loads(args.parameters)
            except json.JSONDecodeError as exc:
                raise ValueError("--parameters must be valid JSON") from exc
            if not isinstance(parameters, dict):
                raise ValueError("--parameters must be a JSON object")
            _print_json(
                asdict(
                    runtime.aegis.propose(
                        workspace_id=runtime.workspace_id,
                        session_id=args.session,
                        action=args.action,
                        target=args.target,
                        parameters=parameters,
                    )
                )
            )
        elif args.command == "aegis-queue":
            _print_json(
                asdict(
                    runtime.aegis.queue_approved(
                        args.proposal,
                        request_hash=args.request_hash,
                    )
                )
            )
        elif args.command == "aegis-receipt":
            try:
                receipt = json.loads(args.receipt.read_text("utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError("receipt file is not valid JSON") from exc
            if not isinstance(receipt, dict):
                raise ValueError("receipt must be a JSON object")
            _print_json(
                runtime.aegis.record_receipt(
                    receipt,
                    workspace_id=runtime.workspace_id,
                    session_id=args.session,
                )
            )
        elif args.command == "backup":
            _print_json(asdict(create_backup(runtime.settings, args.output)))
        elif args.command == "inspect-backup":
            _print_json(inspect_backup(args.archive))
        elif args.command == "restore":
            if not args.confirm_restore:
                raise ValueError(
                    "restore requires --confirm-restore; a safety backup is created first"
                )
            _print_json(
                restore_backup(
                    runtime.settings,
                    args.archive,
                    allow_unverified_source_vault=(
                        args.allow_unverified_source_vault
                    ),
                )
            )
        elif args.command == "export":
            _print_json(export_workspace_json(runtime, args.output))
        elif args.command == "serve":
            from .server import serve

            serve(
                runtime,
                host=args.host or runtime.settings.host,
                port=args.port or runtime.settings.port,
            )
        else:
            raise ValueError(f"unsupported command: {args.command}")
    except (KeyError, OSError, TypeError, ValueError, RuntimeError) as exc:
        print(f"lumina: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
