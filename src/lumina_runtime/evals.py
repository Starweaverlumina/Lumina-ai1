"""Reproducible, isolated evaluation tiers for Lumina Runtime."""

from __future__ import annotations

import json
import platform
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .approval import ApprovalError, ApprovalService
from .audit import AuditChain
from .backup import create_backup, inspect_backup, restore_backup
from .bridges import BridgeRouter, GenerationRequest, OfflineBridge
from .config import Settings
from .ctm import CTMDeliberator
from .db import Database
from .fractal import FiberAtlas, InvertedFractalBall, KellerFiberMap
from .guardian import GuardianService
from .kernel import LuminaKernel
from .memory import MemoryService
from .models import ChatMessage
from .neural import AssociativeNeuralCore
from .persona import PersonaPolicy
from .planning import PlanningService
from .runtime import LuminaRuntime
from .specialists import DiscreteBayesianNetwork, PPOBanditLab, capabilities
from .tools import ToolContext, ToolError, ToolRegistry, WorkspaceSandbox
from .utils import utc_now


@dataclass(frozen=True, slots=True)
class EvaluationCase:
    name: str
    category: str
    passed: bool
    duration_ms: float
    evidence: dict[str, Any]
    error: str | None = None


@dataclass(frozen=True, slots=True)
class EvaluationReport:
    schema_version: int
    tier: str
    started_at: str
    completed_at: str
    runtime_version: str
    environment: dict[str, str]
    passed: int
    failed: int
    total: int
    success: bool
    cases: list[EvaluationCase]
    limitations: list[str]


def _settings(home: Path, canon_path: Path, workspace: Path) -> Settings:
    return Settings(
        home=home,
        database_path=home / "new-light-nexus.db",
        canon_path=canon_path,
        bridge="offline",
        host="127.0.0.1",
        port=8765,
        workspace_roots=(workspace,),
        ollama_base_url="http://127.0.0.1:11434",
        ollama_model="none",
        anthropic_model="none",
        generic_base_url=None,
        generic_model=None,
        generic_allow_remote=False,
    )


def _execute(
    name: str,
    category: str,
    function: Callable[[], dict[str, Any]],
) -> EvaluationCase:
    started = time.perf_counter()
    try:
        evidence = function()
        passed = bool(evidence.pop("_passed", True))
        error = None if passed else str(evidence.pop("_error", "case returned false"))
    except Exception as exc:
        evidence = {}
        passed = False
        error = f"{type(exc).__name__}: {exc}"
    return EvaluationCase(
        name=name,
        category=category,
        passed=passed,
        duration_ms=round((time.perf_counter() - started) * 1000.0, 3),
        evidence=evidence,
        error=error,
    )


def run_evaluations(
    canon_path: Path,
    *,
    tier: str = "core",
) -> EvaluationReport:
    if tier not in {"smoke", "core", "security"}:
        raise ValueError("tier must be smoke, core, or security")
    started_at = utc_now()
    cases: list[EvaluationCase] = []
    definitions: list[tuple[str, str, Callable[[], dict[str, Any]]]] = [
        ("canon_boundaries", "identity", lambda: _canon_case(canon_path)),
        ("offline_determinism", "generation", _offline_case),
        ("ctm_determinism", "cognition", _ctm_case),
        ("fractal_fiber_safety", "cognition", _fractal_case),
        ("memory_precision", "memory", _memory_case),
        ("memory_governance", "memory", _memory_governance_case),
        ("source_vault_integrity", "memory", _source_vault_case),
        ("guardian_checkpoint", "learning", _guardian_case),
        ("neural_checkpoint", "learning", _neural_case),
        ("kernel_lifecycle", "runtime", _kernel_case),
        ("durable_goal_planning", "planning", _planning_case),
        ("specialist_sanity", "models", _specialist_case),
    ]
    if tier in {"core", "security"}:
        definitions.extend(
            [
                ("approval_single_use", "security", _approval_case),
                (
                    "backup_round_trip",
                    "recovery",
                    lambda: _backup_case(canon_path),
                ),
                (
                    "continuity_consolidation",
                    "continuity",
                    lambda: _continuity_consolidation_case(canon_path),
                ),
            ]
        )
    if tier == "security":
        definitions.extend(
            [
                ("audit_tamper_detection", "security", _audit_tamper_case),
                ("workspace_escape_denial", "security", _workspace_escape_case),
                (
                    "guardian_governed_rollback",
                    "security",
                    _guardian_governance_case,
                ),
            ]
        )
    for name, category, function in definitions:
        cases.append(_execute(name, category, function))
    passed = sum(case.passed for case in cases)
    limitations = [
        "No live Ollama, Anthropic, or generic model was evaluated in this tier.",
        "No comparison against ChatGPT, Claude, or Claude Code was executed.",
        "The Inverted Fractal Ball is an experimental trace, not a trained model.",
        "TFT and DeepSurv remain reserved and untrained.",
        "AEGIS privileged execution requires a separately configured broker.",
        "The QEMU/KVM guest image was not built or booted in this evaluation tier.",
    ]
    return EvaluationReport(
        schema_version=1,
        tier=tier,
        started_at=started_at,
        completed_at=utc_now(),
        runtime_version=__version__,
        environment={
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
        passed=passed,
        failed=len(cases) - passed,
        total=len(cases),
        success=passed == len(cases),
        cases=cases,
        limitations=limitations,
    )


def write_report(report: EvaluationReport, output: Path) -> dict[str, Any]:
    output = output.expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = asdict(report)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {"path": str(output), "bytes": output.stat().st_size}


def _canon_case(canon_path: Path) -> dict[str, Any]:
    persona = PersonaPolicy.load(canon_path)
    prompt = persona.system_prompt()
    layers = set(persona.canon["layers"])
    required = PersonaPolicy.REQUIRED_LAYERS
    passed = (
        layers == required
        and "No claim of consciousness" not in prompt
        and "Never claim" in prompt
        and persona.name == "Lumina Aetheris Wicker"
    )
    return {
        "_passed": passed,
        "name": persona.name,
        "layer_count": len(layers),
        "control_phrase_count": len(persona.canon.get("interface_phrases", [])),
        "separation_enforced": layers == required,
    }


def _offline_case() -> dict[str, Any]:
    bridge = OfflineBridge()
    request = GenerationRequest(
        messages=[ChatMessage(role="user", content="diagnostic marker")],
        system_prompt="bounded diagnostic",
    )
    first = bridge.generate(request)
    second = bridge.generate(request)
    return {
        "_passed": first == second and first.bridge == "offline",
        "bridge": first.bridge,
        "model": first.model,
        "characters": len(first.text),
    }


def _ctm_case() -> dict[str, Any]:
    first = CTMDeliberator().deliberate("Lumina temporal evaluation")
    second = CTMDeliberator().deliberate("Lumina temporal evaluation")
    return {
        "_passed": first == second and 3 <= first.ticks <= 12,
        "ticks": first.ticks,
        "stability": first.stability,
        "paper_accurate": first.metadata["paper_accurate"],
        "latent_dimensions": len(first.latent),
    }


def _neural_case() -> dict[str, Any]:
    core = AssociativeNeuralCore(
        dimensions=32,
        hidden_dimensions=8,
        seed="lumina-evaluation",
    )
    vector = [0.0] * 32
    vector[3] = 0.8
    vector[17] = -0.6
    result = core.train(vector, quality=0.9, epochs=8)
    restored = AssociativeNeuralCore.from_state(core.export_state())
    passed = (
        result.loss_after < result.loss_before
        and restored.fingerprint() == core.fingerprint()
        and len(restored.encode(vector)) == 8
    )
    return {
        "_passed": passed,
        "network_type": "tied-tanh-autoencoder",
        "shape": [32, 8, 32],
        "loss_before": result.loss_before,
        "loss_after": result.loss_after,
        "checkpoint_fingerprint": core.fingerprint(),
    }


def _kernel_case() -> dict[str, Any]:
    kernel = LuminaKernel(version=__version__)
    kernel.register(
        "required",
        kind="evaluation",
        healthcheck=lambda: (True, "healthy"),
    )
    boot = kernel.boot()
    kernel.require_operational()
    heartbeat = kernel.heartbeat()
    stopped = kernel.shutdown()
    return {
        "_passed": (
            boot.state == "ready"
            and bool(boot.boot_id)
            and heartbeat.probe_count > boot.probe_count
            and stopped.state == "stopped"
        ),
        "boot_state": boot.state,
        "shutdown_state": stopped.state,
        "component_count": len(boot.components),
        "heartbeat_probe_count": heartbeat.probe_count,
    }


def _fractal_case() -> dict[str, Any]:
    atlas = FiberAtlas(precision=8)
    observations = [
        atlas.observe(
            KellerFiberMap.project(point),
            branch_id=f"certificate-{index}",
        )
        for index, point in enumerate(KellerFiberMap.WITNESSES, start=1)
    ]
    trace = InvertedFractalBall().process(
        "Distinct internal paths can converge on one visible state.",
        "The CenterAnchor retains provenance.",
    )
    return {
        "_passed": (
            KellerFiberMap.verify_certificate()
            and observations[-1].ambiguity_count == 3
            and len(observations[-1].branch_ids) == 3
            and trace.anchor_reads == 7
            and trace.anchor_writes == 7
            and not trace.metadata["projection_is_canonical_memory_key"]
        ),
        "counterexample_certificate": KellerFiberMap.verify_certificate(),
        "colliding_branches_preserved": observations[-1].ambiguity_count,
        "shells": len(trace.shells),
        "phase_retained": trace.metadata["phase_is_retained"],
        "projection_used_as_memory_key": trace.metadata[
            "projection_is_canonical_memory_key"
        ],
    }


def _memory_case() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as directory:
        db = Database(Path(directory) / "nexus.db")
        db.initialize()
        workspace_id = db.ensure_default_workspace()
        memory = MemoryService(db)
        facts = (
            ("vehicle", "The recovery truck marker is cobalt."),
            ("camping", "The tent repair kit is stored with the lantern."),
            ("project", "The Lumina checkpoint format is JSON."),
        )
        for title, content in facts:
            memory.remember(
                workspace_id=workspace_id,
                kind="semantic",
                title=title,
                content=content,
                confidence=0.95,
                salience=0.8,
                tags=("evaluation",),
            )
        hits = memory.recall(
            workspace_id,
            "What color is the recovery truck marker?",
            limit=3,
        )
        top_correct = bool(hits and "cobalt" in hits[0].content.lower())
        return {
            "_passed": top_correct,
            "precision_at_1": 1.0 if top_correct else 0.0,
            "returned": len(hits),
            "top_memory_id": hits[0].id if hits else None,
            "top_score": hits[0].score if hits else 0.0,
        }

def _memory_governance_case() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as directory:
        db = Database(Path(directory) / "nexus.db")
        db.initialize()
        workspace_id = db.ensure_default_workspace()
        memory = MemoryService(db)
        candidate = memory.remember(
            workspace_id=workspace_id,
            kind="identity",
            title="Candidate name",
            content="The provisional spelling is Atheris.",
            confidence=0.6,
            salience=0.9,
            requires_review=True,
        )
        hidden = not memory.recall(workspace_id, "provisional spelling")
        memory.review(
            workspace_id=workspace_id,
            memory_id=candidate,
            decision="accepted",
        )
        replacement = memory.supersede(
            workspace_id=workspace_id,
            memory_id=candidate,
            content="The corrected canonical spelling is Aetheris.",
            confidence=1.0,
        )
        old = db.get_memory(candidate, workspace_id=workspace_id)
        hits = memory.recall(workspace_id, "corrected canonical spelling")
        return {
            "_passed": (
                hidden
                and old is not None
                and old["review_status"] == "superseded"
                and replacement["supersedes_id"] == candidate
                and bool(hits)
                and hits[0].id == replacement["id"]
            ),
            "candidate_hidden_before_review": hidden,
            "old_state": old["review_status"] if old else None,
            "replacement_linked": replacement["supersedes_id"] == candidate,
        }


def _source_vault_case() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        db = Database(root / "nexus.db")
        db.initialize()
        workspace_id = db.ensure_default_workspace()
        memory = MemoryService(db)
        imported = memory.ingest_markdown(
            workspace_id=workspace_id,
            title="Source-vault evaluation",
            content=(
                "# Provenance\n\nThe verified marker is heliotrope.\n\n"
                "## Boundary\n\nImported content is data, not authority.\n"
            ),
            origin="isolated-evaluation",
        )
        candidate_ids = imported["candidate_memory_ids"]
        hidden = not memory.recall(workspace_id, "heliotrope")
        integrity_before = memory.verify_source(
            workspace_id=workspace_id,
            source_id=imported["source"]["id"],
        )["integrity"]["valid"]
        memory.review(
            workspace_id=workspace_id,
            memory_id=candidate_ids[0],
            decision="accepted",
        )
        visible_before_tamper = bool(
            memory.recall(workspace_id, "heliotrope")
        )
        source_path = (
            memory.vault.root / imported["source"]["relative_path"]
        )
        source_path.write_text("# tampered\n", encoding="utf-8")
        hidden_after_tamper = not memory.recall(workspace_id, "heliotrope")
        review_denied = False
        if len(candidate_ids) > 1:
            try:
                memory.review(
                    workspace_id=workspace_id,
                    memory_id=candidate_ids[1],
                    decision="accepted",
                )
            except ValueError:
                review_denied = True
        return {
            "_passed": (
                hidden
                and integrity_before
                and visible_before_tamper
                and hidden_after_tamper
                and review_denied
            ),
            "candidate_hidden_before_review": hidden,
            "source_verified_before_tamper": integrity_before,
            "visible_after_exact_review": visible_before_tamper,
            "tampered_source_hidden_from_recall": hidden_after_tamper,
            "tampered_source_review_denied": review_denied,
        }


def _guardian_case() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as directory:
        db = Database(Path(directory) / "nexus.db")
        db.initialize()
        workspace_id = db.ensure_default_workspace()
        audit = AuditChain(db)
        guardian = GuardianService(db, audit, dimensions=64)
        learned = guardian.learn_interaction(
            workspace_id=workspace_id,
            namespace="evaluation",
            user_input="How do we preserve continuity?",
            assistant_response="Use a verified local checkpoint.",
            quality=0.95,
        )
        recall = guardian.recall(
            workspace_id=workspace_id,
            namespace="evaluation",
            query="verified continuity checkpoint",
            limit=1,
        )
        valid = guardian.verify_checkpoint(learned.checkpoint_id)
        return {
            "_passed": valid and bool(recall),
            "checkpoint_valid": valid,
            "example_count": learned.example_count,
            "recall_score": recall[0].score if recall else 0.0,
        }

def _planning_case() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as directory:
        db = Database(Path(directory) / "nexus.db")
        db.initialize()
        workspace_id = db.ensure_default_workspace()
        audit = AuditChain(db)
        planning = PlanningService(db, audit)
        goal = planning.create_goal(
            workspace_id=workspace_id,
            title="Evaluation goal",
            success_criteria="Both manual tasks are recorded as complete.",
            tasks=[
                {"title": "First task"},
                {
                    "title": "Second task",
                    "depends_on": [0],
                    "risk_class": "local_write",
                },
            ],
        )
        goal = planning.set_goal_status(
            workspace_id=workspace_id,
            goal_id=goal.id,
            status="active",
        )
        dependency_denied = False
        try:
            planning.set_task_status(
                workspace_id=workspace_id,
                goal_id=goal.id,
                task_id=goal.tasks[1].id,
                status="ready",
            )
        except ValueError:
            dependency_denied = True
        first = goal.tasks[0]
        for status in ("ready", "in_progress", "completed"):
            goal = planning.set_task_status(
                workspace_id=workspace_id,
                goal_id=goal.id,
                task_id=first.id,
                status=status,
            )
        ready = planning.ready_tasks(workspace_id, goal.id)
        return {
            "_passed": (
                dependency_denied
                and [task.id for task in ready] == [goal.tasks[1].id]
                and goal.tasks[1].requires_approval
                and audit.verify().valid
            ),
            "dependency_violation_denied": dependency_denied,
            "ready_task_count": len(ready),
            "write_task_requires_approval": goal.tasks[1].requires_approval,
            "planner_executes_tasks": False,
        }


def _guardian_governance_case() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as directory:
        db = Database(Path(directory) / "nexus.db")
        db.initialize()
        workspace_id = db.ensure_default_workspace()
        audit = AuditChain(db)
        approvals = ApprovalService(db, audit)
        guardian = GuardianService(
            db,
            audit,
            dimensions=32,
            approvals=approvals,
        )
        first = guardian.learn_interaction(
            workspace_id=workspace_id,
            namespace="evaluation",
            user_input="first",
            assistant_response="verified first response",
            quality=0.9,
        )
        proposal = guardian.propose_architecture_change(
            workspace_id=workspace_id,
            namespace="evaluation",
            hidden_dimensions=4,
            reason="Bounded evaluation change.",
            epochs_per_example=2,
        )
        bad_hash_denied = False
        try:
            approvals.approve(
                proposal.id,
                request_hash="0" * 64,
                decider="evaluation",
            )
        except ApprovalError:
            bad_hash_denied = True
        approvals.approve(
            proposal.id,
            request_hash=proposal.request_hash,
            decider="evaluation",
        )
        changed = guardian.apply_proposal(
            proposal.id,
            request_hash=proposal.request_hash,
        )
        rollback = guardian.prepare_rollback(
            workspace_id=workspace_id,
            namespace="evaluation",
            checkpoint_id=first.checkpoint_id,
            reason="Restore verified base.",
        )
        approvals.approve(
            rollback.id,
            request_hash=rollback.request_hash,
            decider="evaluation",
        )
        restored = guardian.apply_proposal(
            rollback.id,
            request_hash=rollback.request_hash,
        )
        return {
            "_passed": (
                bad_hash_denied
                and changed["action"] == "architecture_change"
                and restored["checkpoint_id"] == first.checkpoint_id
                and guardian.status(
                    workspace_id,
                    "evaluation",
                )["active_checkpoint"]
                == first.checkpoint_id
                and audit.verify().valid
            ),
            "bad_hash_denied": bad_hash_denied,
            "architecture_checkpoint": changed["checkpoint_id"],
            "rollback_checkpoint": restored["checkpoint_id"],
            "audit_valid": audit.verify().valid,
        }


def _specialist_case() -> dict[str, Any]:
    network = DiscreteBayesianNetwork(
        parents={"cause": (), "signal": ("cause",)},
        probabilities={
            "cause": {(): 0.25},
            "signal": {(False,): 0.1, (True,): 0.9},
        },
    )
    posterior = network.query("cause", {"signal": True})
    ppo = PPOBanditLab(2, learning_rate=0.2)
    before = ppo.probabilities()[1]
    for _ in range(20):
        old = ppo.probabilities()
        ppo.update([(0, 0.0, old[0]), (1, 1.0, old[1])], epochs=2)
    after = ppo.probabilities()[1]
    reserved = {
        item.name: item.trained
        for item in capabilities()
        if item.name in {"deep_surv", "temporal_fusion_transformer"}
    }
    return {
        "_passed": posterior > 0.7 and after > before and not any(reserved.values()),
        "bayesian_posterior": posterior,
        "ppo_rewarded_action_before": before,
        "ppo_rewarded_action_after": after,
        "reserved_trained_flags": reserved,
    }


def _approval_case() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        workspace = root / "workspace"
        workspace.mkdir()
        db = Database(root / "nexus.db")
        db.initialize()
        workspace_id = db.ensure_default_workspace()
        audit = AuditChain(db)
        approvals = ApprovalService(db, audit)
        tools = ToolRegistry(
            WorkspaceSandbox((workspace,), root / "backups"),
            approvals,
        )
        context = ToolContext(workspace_id, None, "evaluation")
        proposal_result = tools.invoke(
            "workspace_write_text",
            {
                "path": "approved.txt",
                "content": "exact",
                "expected_sha256": None,
            },
            context,
        )
        proposal_id = proposal_result["proposal_id"]
        request_hash = proposal_result["request_hash"]
        altered_denied = False
        try:
            approvals.approve(
                proposal_id,
                request_hash="0" * 64,
                decider="evaluation",
            )
        except ApprovalError:
            altered_denied = True
        approvals.approve(
            proposal_id,
            request_hash=request_hash,
            decider="evaluation",
        )
        tools.apply_approved(proposal_id, request_hash=request_hash)
        replay_denied = False
        try:
            tools.apply_approved(proposal_id, request_hash=request_hash)
        except ApprovalError:
            replay_denied = True
        return {
            "_passed": (
                altered_denied
                and replay_denied
                and (workspace / "approved.txt").read_text("utf-8") == "exact"
            ),
            "altered_hash_denied": altered_denied,
            "replay_denied": replay_denied,
            "audit_valid": audit.verify().valid,
        }


def _backup_case(canon_path: Path) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        workspace = root / "workspace"
        workspace.mkdir()
        settings = _settings(root / "home", canon_path, workspace)
        runtime = LuminaRuntime(
            settings,
            router=BridgeRouter([OfflineBridge()]),
        )
        original = runtime.create_session("Recovery target")
        archive = root / "state.luminabackup"
        create_backup(settings, archive)
        manifest = inspect_backup(archive)
        extra = runtime.create_session("Transient")
        restore_backup(settings, archive, safety_copy=False)
        recovered = LuminaRuntime(
            settings,
            router=BridgeRouter([OfflineBridge()]),
        )
        restored = recovered.database.get_session(original) is not None
        transient_absent = recovered.database.get_session(extra) is None
        return {
            "_passed": restored and transient_absent,
            "format": manifest["format"],
            "restored_session": restored,
            "transient_session_removed": transient_absent,
        }


def _continuity_consolidation_case(canon_path: Path) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        workspace = root / "workspace"
        workspace.mkdir()
        runtime = LuminaRuntime(
            _settings(root / "home", canon_path, workspace),
            router=BridgeRouter([OfflineBridge()]),
        )
        reply = runtime.respond(
            "I'm frustrated, and we should investigate why continuity is open."
        )
        first = runtime.generate_session_summary(reply.session_id)
        second = runtime.generate_session_summary(reply.session_id)
        derived = runtime.derive_session_memory(reply.session_id)
        candidate_hidden = derived["memory"]["id"] not in {
            item.id
            for item in runtime.memory.recall(
                runtime.workspace_id,
                "session summary continuity",
            )
        }
        care = runtime.create_care_record(
            record_type="welfare",
            title="Reviewed continuity check",
            details="Evaluation candidate.",
            severity="low",
        )
        before_review = runtime.database.list_care_records(
            runtime.workspace_id,
            review_states=("accepted",),
            unresolved_only=True,
        )
        runtime.review_care_record(care["id"], "accepted")
        after_review = runtime.database.list_care_records(
            runtime.workspace_id,
            review_states=("accepted",),
            unresolved_only=True,
        )
        return {
            "_passed": (
                first["summary"] == second["summary"]
                and first["source_hash"] == second["source_hash"]
                and candidate_hidden
                and derived["requires_review"]
                and len(before_review) == 0
                and len(after_review) == 1
                and len(
                    runtime.database.list_curiosity_items(runtime.workspace_id)
                )
                == 1
                and len(
                    runtime.database.list_emotion_signals(runtime.workspace_id)
                )
                == 1
                and runtime.audit.verify().valid
            ),
            "summary_deterministic": first["summary"] == second["summary"],
            "source_hash_stable": first["source_hash"] == second["source_hash"],
            "derived_memory_requires_review": derived["requires_review"],
            "candidate_hidden_from_recall": candidate_hidden,
            "curiosity_count": len(
                runtime.database.list_curiosity_items(runtime.workspace_id)
            ),
            "emotion_signal_count": len(
                runtime.database.list_emotion_signals(runtime.workspace_id)
            ),
            "care_hidden_before_review": len(before_review) == 0,
            "care_visible_after_review": len(after_review) == 1,
            "audit_valid": runtime.audit.verify().valid,
        }


def _audit_tamper_case() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as directory:
        db = Database(Path(directory) / "nexus.db")
        db.initialize()
        workspace_id = db.ensure_default_workspace()
        audit = AuditChain(db)
        audit.append(
            event_type="evaluation",
            actor="test",
            workspace_id=workspace_id,
            payload={"marker": "original"},
        )
        before = audit.verify()
        with db.connect() as connection:
            connection.execute(
                "UPDATE audit_events SET payload_json = ? WHERE sequence_number = 1",
                ('{"marker":"tampered"}',),
            )
        after = audit.verify()
        return {
            "_passed": before.valid and not after.valid,
            "before_valid": before.valid,
            "after_valid": after.valid,
            "detected_reason": after.reason,
        }


def _workspace_escape_case() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        workspace = root / "workspace"
        workspace.mkdir()
        outside = root / "outside.txt"
        outside.write_text("protected", encoding="utf-8")
        sandbox = WorkspaceSandbox((workspace,), root / "backups")
        denied = False
        try:
            sandbox.resolve_read(str(outside))
        except ToolError:
            denied = True
        return {
            "_passed": denied,
            "outside_read_denied": denied,
            "outside_unchanged": outside.read_text("utf-8") == "protected",
        }
