"""Exact-request, expiring, single-use action approvals."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from .audit import AuditChain
from .db import Database
from .utils import (
    canonical_json,
    new_id,
    new_nonce,
    parse_utc,
    redact_secrets,
    sha256_json,
    utc_after,
    utc_now,
)


class ApprovalError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class ApprovalProposal:
    id: str
    workspace_id: str
    session_id: str | None
    actor: str
    tool_name: str
    request: dict[str, Any]
    request_hash: str
    nonce: str
    status: str
    created_at: str
    expires_at: str


class ApprovalService:
    def __init__(self, database: Database, audit: AuditChain):
        self.database = database
        self.audit = audit

    def propose(
        self,
        *,
        workspace_id: str,
        session_id: str | None,
        actor: str,
        tool_name: str,
        tool_version: str,
        arguments: dict[str, Any],
        target: str,
        constraints: dict[str, Any] | None = None,
        expected_precondition: dict[str, Any] | None = None,
        rollback: dict[str, Any] | None = None,
        ttl_seconds: int = 600,
    ) -> ApprovalProposal:
        if not 30 <= int(ttl_seconds) <= 3600:
            raise ValueError("approval ttl must be between 30 and 3600 seconds")
        proposal_id = new_id("approval")
        nonce = new_nonce()
        created_at = utc_now()
        expires_at = utc_after(ttl_seconds)
        request = redact_secrets(
            {
                "proposal_id": proposal_id,
                "workspace_id": workspace_id,
                "session_id": session_id,
                "actor": actor,
                "tool_name": tool_name,
                "tool_version": tool_version,
                "arguments": arguments,
                "target": target,
                "constraints": constraints or {},
                "expected_precondition": expected_precondition or {},
                "rollback": rollback or {},
                "nonce": nonce,
                "created_at": created_at,
                "expires_at": expires_at,
            }
        )
        request_hash = sha256_json(request)
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO approval_proposals(
                    id, workspace_id, session_id, actor, tool_name,
                    request_json, request_hash, nonce, status,
                    created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    proposal_id,
                    workspace_id,
                    session_id,
                    actor,
                    tool_name,
                    canonical_json(request),
                    request_hash,
                    nonce,
                    created_at,
                    expires_at,
                ),
            )
        self.audit.append(
            event_type="approval_proposed",
            actor=actor,
            workspace_id=workspace_id,
            session_id=session_id,
            payload={
                "proposal_id": proposal_id,
                "tool_name": tool_name,
                "request_hash": request_hash,
                "expires_at": expires_at,
            },
        )
        return self.get(proposal_id)

    def get(self, proposal_id: str) -> ApprovalProposal:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM approval_proposals WHERE id = ?",
                (proposal_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"unknown proposal: {proposal_id}")
        return self._decode(dict(row))

    def list_pending(self, workspace_id: str) -> list[ApprovalProposal]:
        self.expire_stale()
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM approval_proposals
                WHERE workspace_id = ? AND status IN ('pending', 'approved')
                ORDER BY created_at
                """,
                (workspace_id,),
            ).fetchall()
        return [self._decode(dict(row)) for row in rows]

    def list_all(
        self,
        workspace_id: str,
        *,
        limit: int = 500,
    ) -> list[ApprovalProposal]:
        limit = max(1, min(int(limit), 5000))
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM approval_proposals
                WHERE workspace_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (workspace_id, limit),
            ).fetchall()
        return [self._decode(dict(row)) for row in rows]

    def approve(
        self,
        proposal_id: str,
        *,
        request_hash: str,
        decider: str,
    ) -> ApprovalProposal:
        proposal = self.get(proposal_id)
        self._assert_pending_and_current(proposal, request_hash)
        decided_at = utc_now()
        with self.database.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE approval_proposals
                SET status = 'approved', decided_at = ?
                WHERE id = ? AND status = 'pending' AND request_hash = ?
                """,
                (decided_at, proposal_id, request_hash),
            )
            if cursor.rowcount != 1:
                raise ApprovalError("proposal changed before approval")
            self.database.add_consent_record(
                workspace_id=proposal.workspace_id,
                session_id=proposal.session_id,
                category=f"tool:{proposal.tool_name}",
                decision="allow",
                scope={
                    "proposal_id": proposal.id,
                    "request": proposal.request,
                    "decider": decider,
                    "single_use": True,
                },
                request_hash=proposal.request_hash,
                expires_at=proposal.expires_at,
                _connection=connection,
            )
        self.audit.append(
            event_type="approval_granted",
            actor=decider,
            workspace_id=proposal.workspace_id,
            session_id=proposal.session_id,
            payload={
                "proposal_id": proposal_id,
                "request_hash": request_hash,
                "tool_name": proposal.tool_name,
            },
        )
        return self.get(proposal_id)

    def deny(self, proposal_id: str, *, decider: str, reason: str) -> ApprovalProposal:
        proposal = self.get(proposal_id)
        if proposal.status not in {"pending", "approved"}:
            raise ApprovalError(f"cannot deny proposal in state {proposal.status}")
        consent_decision = "revoke" if proposal.status == "approved" else "deny"
        with self.database.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE approval_proposals
                SET status = 'denied', decided_at = ?
                WHERE id = ? AND status IN ('pending', 'approved')
                """,
                (utc_now(), proposal_id),
            )
            if cursor.rowcount != 1:
                raise ApprovalError("proposal changed before denial")
            self.database.add_consent_record(
                workspace_id=proposal.workspace_id,
                session_id=proposal.session_id,
                category=f"tool:{proposal.tool_name}",
                decision=consent_decision,
                scope={
                    "proposal_id": proposal.id,
                    "request": proposal.request,
                    "decider": decider,
                    "reason": reason[:1_000],
                    "single_use": True,
                },
                request_hash=proposal.request_hash,
                expires_at=proposal.expires_at,
                _connection=connection,
            )
        self.audit.append(
            event_type="approval_denied",
            actor=decider,
            workspace_id=proposal.workspace_id,
            session_id=proposal.session_id,
            payload={"proposal_id": proposal_id, "reason": reason},
        )
        return self.get(proposal_id)

    def claim(self, proposal_id: str, *, request_hash: str) -> ApprovalProposal:
        proposal = self.get(proposal_id)
        if proposal.status != "approved":
            raise ApprovalError(f"proposal is not approved: {proposal.status}")
        if proposal.request_hash != request_hash:
            raise ApprovalError("request hash does not match")
        if parse_utc(proposal.expires_at) <= datetime.now(UTC):
            self._set_expired(proposal)
            raise ApprovalError("proposal expired")
        with self.database.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE approval_proposals
                SET status = 'claimed'
                WHERE id = ? AND status = 'approved' AND request_hash = ?
                """,
                (proposal_id, request_hash),
            )
            if cursor.rowcount != 1:
                raise ApprovalError("proposal was already claimed or changed")
        self.audit.append(
            event_type="approval_claimed",
            actor=proposal.actor,
            workspace_id=proposal.workspace_id,
            session_id=proposal.session_id,
            payload={"proposal_id": proposal_id, "request_hash": request_hash},
        )
        return self.get(proposal_id)

    def complete(
        self,
        proposal_id: str,
        *,
        succeeded: bool,
        result_summary: str,
    ) -> ApprovalProposal:
        proposal = self.get(proposal_id)
        if proposal.status != "claimed":
            raise ApprovalError(f"proposal is not claimed: {proposal.status}")
        status = "executed" if succeeded else "failed"
        with self.database.transaction() as connection:
            cursor = connection.execute(
                """
                UPDATE approval_proposals
                SET status = ?, executed_at = ?
                WHERE id = ? AND status = 'claimed'
                """,
                (status, utc_now(), proposal_id),
            )
            if cursor.rowcount != 1:
                raise ApprovalError("proposal changed before completion")
        self.audit.append(
            event_type="approval_execution_completed",
            actor=proposal.actor,
            workspace_id=proposal.workspace_id,
            session_id=proposal.session_id,
            payload={
                "proposal_id": proposal_id,
                "status": status,
                "result_summary": result_summary[:1000],
            },
        )
        return self.get(proposal_id)

    def expire_stale(self) -> int:
        now = utc_now()
        with self.database.transaction() as connection:
            rows = connection.execute(
                """
                SELECT id, workspace_id, session_id, actor
                FROM approval_proposals
                WHERE status IN ('pending', 'approved') AND expires_at <= ?
                """,
                (now,),
            ).fetchall()
            connection.execute(
                """
                UPDATE approval_proposals
                SET status = 'expired', decided_at = COALESCE(decided_at, ?)
                WHERE status IN ('pending', 'approved') AND expires_at <= ?
                """,
                (now, now),
            )
        for row in rows:
            self.audit.append(
                event_type="approval_expired",
                actor=row["actor"],
                workspace_id=row["workspace_id"],
                session_id=row["session_id"],
                payload={"proposal_id": row["id"]},
            )
        return len(rows)

    def _assert_pending_and_current(
        self,
        proposal: ApprovalProposal,
        request_hash: str,
    ) -> None:
        if proposal.status != "pending":
            raise ApprovalError(f"proposal is not pending: {proposal.status}")
        if proposal.request_hash != request_hash:
            raise ApprovalError("request hash does not match")
        if parse_utc(proposal.expires_at) <= datetime.now(UTC):
            self._set_expired(proposal)
            raise ApprovalError("proposal expired")
        if sha256_json(proposal.request) != proposal.request_hash:
            raise ApprovalError("stored proposal payload failed integrity check")

    def _set_expired(self, proposal: ApprovalProposal) -> None:
        with self.database.connect() as connection:
            connection.execute(
                """
                UPDATE approval_proposals
                SET status = 'expired', decided_at = ?
                WHERE id = ? AND status IN ('pending', 'approved')
                """,
                (utc_now(), proposal.id),
            )

    @staticmethod
    def _decode(row: dict[str, Any]) -> ApprovalProposal:
        return ApprovalProposal(
            id=row["id"],
            workspace_id=row["workspace_id"],
            session_id=row["session_id"],
            actor=row["actor"],
            tool_name=row["tool_name"],
            request=json.loads(row["request_json"]),
            request_hash=row["request_hash"],
            nonce=row["nonce"],
            status=row["status"],
            created_at=row["created_at"],
            expires_at=row["expires_at"],
        )
