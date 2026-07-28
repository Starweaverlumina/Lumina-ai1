"""Narrow, authenticated outbox adapter for an external AEGIS broker."""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .approval import ApprovalService
from .audit import AuditChain
from .utils import canonical_json, new_id, sha256_json, utc_now


class AegisError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class DefensiveAction:
    name: str
    description: str
    path_target: bool
    allowed_parameters: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AegisQueuedRequest:
    envelope_id: str
    proposal_id: str
    request_hash: str
    envelope_hash: str
    path: str
    status: str = "queued_for_external_broker"


ACTIONS = {
    item.name: item
    for item in (
        DefensiveAction(
            "collect_system_inventory",
            "Collect OS, hardware, service, and security-product inventory.",
            False,
            ("include_packages",),
        ),
        DefensiveAction(
            "inspect_network_listeners",
            "Inspect local listening sockets and owning processes.",
            False,
            ("include_loopback",),
        ),
        DefensiveAction(
            "inspect_firewall",
            "Read the active host firewall policy and status.",
            False,
            (),
        ),
        DefensiveAction(
            "inspect_security_updates",
            "Check for available security updates without installing them.",
            False,
            (),
        ),
        DefensiveAction(
            "scan_workspace_integrity",
            "Hash and compare files beneath one approved workspace target.",
            True,
            ("baseline_id", "max_files"),
        ),
        DefensiveAction(
            "quarantine_workspace_file",
            "Move one approved workspace file into broker quarantine.",
            True,
            ("expected_sha256", "reason"),
        ),
        DefensiveAction(
            "collect_security_logs",
            "Collect a bounded defensive log window for local review.",
            False,
            ("since_minutes", "max_records"),
        ),
    )
}


class AegisAdapter:
    """Queues requests; it never performs the defensive action itself."""

    def __init__(
        self,
        *,
        home: Path,
        workspace_roots: tuple[Path, ...],
        approvals: ApprovalService,
        audit: AuditChain,
        broker_id: str | None,
        verification_key: str | None,
    ):
        self.home = home.expanduser().resolve()
        self.workspace_roots = tuple(path.expanduser().resolve() for path in workspace_roots)
        self.approvals = approvals
        self.audit = audit
        self.broker_id = broker_id.strip() if broker_id else None
        self._verification_key = verification_key.encode("utf-8") if verification_key else None
        self.outbox = self.home / "aegis" / "outbox"
        self.receipts = self.home / "aegis" / "receipts"

    @classmethod
    def from_env(
        cls,
        *,
        home: Path,
        workspace_roots: tuple[Path, ...],
        approvals: ApprovalService,
        audit: AuditChain,
    ) -> "AegisAdapter":
        return cls(
            home=home,
            workspace_roots=workspace_roots,
            approvals=approvals,
            audit=audit,
            broker_id=os.environ.get("LUMINA_AEGIS_BROKER_ID"),
            verification_key=os.environ.get("LUMINA_AEGIS_HMAC_KEY"),
        )

    @property
    def enabled(self) -> bool:
        return bool(
            self.broker_id
            and self._verification_key
            and len(self._verification_key) >= 32
        )

    def status(self) -> dict[str, Any]:
        queued = 0
        if self.outbox.is_dir():
            queued = sum(1 for path in self.outbox.glob("*.json") if path.is_file())
        return {
            "enabled": self.enabled,
            "broker_id": self.broker_id,
            "queued_requests": queued,
            "actions": [asdict(item) for item in ACTIONS.values()],
            "boundary": "external authenticated broker; no direct execution",
        }

    def propose(
        self,
        *,
        workspace_id: str,
        session_id: str | None,
        action: str,
        target: str,
        parameters: dict[str, Any] | None = None,
        actor: str = "christopher-local",
    ):
        if not self.enabled:
            raise AegisError(
                "AEGIS adapter is disabled; configure a pinned broker ID and "
                "a verification key of at least 32 characters"
            )
        spec = self._validate(action, target, parameters or {})
        return self.approvals.propose(
            workspace_id=workspace_id,
            session_id=session_id,
            actor=actor,
            tool_name="aegis_external_broker",
            tool_version="1",
            arguments={
                "action": action,
                "target": target,
                "parameters": parameters or {},
            },
            target=target,
            constraints={
                "allowed_action": spec.name,
                "broker_id": self.broker_id,
                "external_execution_only": True,
                "authorization_scope": "owned-or-authorized systems only",
            },
            expected_precondition={},
            rollback={
                "broker_required": True,
                "preserve_recovery_channel": True,
            },
        )

    def queue_approved(
        self,
        proposal_id: str,
        *,
        request_hash: str,
    ) -> AegisQueuedRequest:
        if not self.enabled:
            raise AegisError("AEGIS adapter is disabled")
        proposal = self.approvals.claim(proposal_id, request_hash=request_hash)
        try:
            if proposal.tool_name != "aegis_external_broker":
                raise AegisError("approval is not for the AEGIS broker")
            if proposal.request.get("tool_version") != "1":
                raise AegisError("AEGIS adapter version changed after approval")
            arguments = proposal.request.get("arguments")
            if not isinstance(arguments, dict):
                raise AegisError("approved AEGIS arguments are invalid")
            self._validate(
                str(arguments.get("action") or ""),
                str(arguments.get("target") or ""),
                arguments.get("parameters") or {},
            )
            envelope_id = new_id("aegis")
            envelope = {
                "schema_version": 1,
                "envelope_id": envelope_id,
                "broker_id": self.broker_id,
                "proposal_id": proposal.id,
                "approval_request_hash": proposal.request_hash,
                "action": arguments["action"],
                "target": arguments["target"],
                "parameters": arguments["parameters"],
                "queued_at": utc_now(),
                "execution_authority": "external-broker-only",
                "authorization_scope": "owned-or-authorized systems only",
            }
            envelope["envelope_hash"] = sha256_json(envelope)
            self.outbox.mkdir(parents=True, exist_ok=True, mode=0o700)
            output = self.outbox / f"{envelope_id}.json"
            descriptor = os.open(
                output,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o600,
            )
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                    handle.write(canonical_json(envelope) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
            except Exception:
                output.unlink(missing_ok=True)
                raise
        except Exception as exc:
            self.approvals.complete(
                proposal_id,
                succeeded=False,
                result_summary=f"AEGIS queue failed: {exc}",
            )
            raise
        self.approvals.complete(
            proposal_id,
            succeeded=True,
            result_summary=(
                "request queued for external broker; defensive action has not "
                "yet executed"
            ),
        )
        self.audit.append(
            event_type="aegis_request_queued",
            actor="lumina-aegis-adapter",
            workspace_id=proposal.workspace_id,
            session_id=proposal.session_id,
            payload={
                "envelope_id": envelope_id,
                "proposal_id": proposal_id,
                "request_hash": request_hash,
                "envelope_hash": envelope["envelope_hash"],
                "broker_id": self.broker_id,
                "action": envelope["action"],
                "target": envelope["target"],
                "execution_status": "not_executed_by_runtime",
            },
        )
        return AegisQueuedRequest(
            envelope_id=envelope_id,
            proposal_id=proposal_id,
            request_hash=request_hash,
            envelope_hash=envelope["envelope_hash"],
            path=str(output),
        )

    def verify_receipt(self, receipt: dict[str, Any]) -> bool:
        """Verify a broker receipt signed with the pinned HMAC key."""

        if not self.enabled or not self._verification_key:
            return False
        signature = receipt.get("signature")
        if not isinstance(signature, str):
            return False
        payload = {key: value for key, value in receipt.items() if key != "signature"}
        if payload.get("broker_id") != self.broker_id:
            return False
        expected = hmac.new(
            self._verification_key,
            canonical_json(payload).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(signature, expected)

    def record_receipt(
        self,
        receipt: dict[str, Any],
        *,
        workspace_id: str,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        if not self.verify_receipt(receipt):
            raise AegisError("AEGIS broker receipt signature is invalid")
        envelope_id = str(receipt.get("envelope_id") or "")
        if not envelope_id.startswith("aegis_"):
            raise AegisError("receipt envelope ID is invalid")
        source = self.outbox / f"{envelope_id}.json"
        if not source.is_file():
            raise AegisError("receipt has no matching queued request")
        self.receipts.mkdir(parents=True, exist_ok=True, mode=0o700)
        destination = self.receipts / f"{envelope_id}.receipt.json"
        descriptor = os.open(
            destination,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(canonical_json(receipt) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self.audit.append(
            event_type="aegis_receipt_verified",
            actor=str(self.broker_id),
            workspace_id=workspace_id,
            session_id=session_id,
            payload={
                "envelope_id": envelope_id,
                "status": receipt.get("status"),
                "receipt_hash": sha256_json(receipt),
            },
        )
        return {
            "status": "verified",
            "envelope_id": envelope_id,
            "receipt_path": str(destination),
        }

    def _validate(
        self,
        action: str,
        target: str,
        parameters: dict[str, Any],
    ) -> DefensiveAction:
        spec = ACTIONS.get(action)
        if spec is None:
            raise AegisError(f"unsupported defensive action: {action}")
        if not isinstance(parameters, dict):
            raise AegisError("AEGIS parameters must be an object")
        extra = set(parameters) - set(spec.allowed_parameters)
        if extra:
            raise AegisError(f"unsupported AEGIS parameters: {sorted(extra)}")
        if len(canonical_json(parameters).encode("utf-8")) > 16_384:
            raise AegisError("AEGIS parameters exceed the bounded size")
        if spec.path_target:
            try:
                resolved = Path(target).expanduser().resolve(strict=True)
            except (OSError, RuntimeError) as exc:
                raise AegisError("AEGIS path target does not exist") from exc
            if not any(
                resolved == root or root in resolved.parents
                for root in self.workspace_roots
            ):
                raise AegisError("AEGIS path target is outside approved roots")
        elif target != "local-host":
            raise AegisError("host inspection target must be exactly 'local-host'")
        return spec
