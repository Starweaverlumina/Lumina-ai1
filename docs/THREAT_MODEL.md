# Lumina Threat Model

## Protected assets

- conversation and memory data;
- Markdown source-vault integrity and provenance;
- user identity, preferences, and canon;
- local files and source code;
- model/provider credentials;
- Guardian checkpoints;
- audit-chain integrity;
- approval authority;
- AEGIS broker identity and capabilities;
- host availability and recovery path.

## Trust boundaries

| Boundary | Untrusted side | Trusted decision point |
|---|---|---|
| User input → kernel | Prompt content and attachments | Input normalization and policy |
| Memory recall → prompt | Stale or poisoned memory | Provenance-aware context builder |
| Markdown source → memory index | Prompt injection, tampering, path escape, or false provenance | Quarantine, safe paths, content hashes, exact fragment locators |
| Derived continuity → prompt | Misleading summary, curiosity, affect, or care signal | Source hashes, review state, bounded context labels |
| Goal graph → prompt | Stale plan, malicious evidence, or implied authority | Bounded planner and data-only context |
| Model → runtime | Text and tool-call proposals | Tool schema, policy, consent |
| Runtime → filesystem | Paths and proposed bytes | Workspace sandbox and atomic writer |
| Runtime → network | URL, DNS, response content | Bridge-specific allowlist and limits |
| Guardian → kernel | Learned ranking and architecture proposals | Confidence, base checkpoint, exact approval |
| CTM/lab → kernel | Experimental latent output | Feature flag and bounded trace |
| Lumina → AEGIS | Defensive request | Authenticated external policy broker |
| Host → Lumina VM | Hypervisor, storage, and forwarded ports | Standalone guest disk, no host share, loopback-only SSH forward |
| Guest Linux → Lumina kernel | Process, filesystem, devices, and systemd | Non-root service, empty capabilities, narrow writable paths |

## Required controls

### Prompt injection

- Tool descriptions state that retrieved content is data, not instruction.
- Model calls receive only the minimum relevant context.
- Tool calls are parsed structurally and validated independently.
- No message can grant itself a capability.

### Memory poisoning

- Every memory has source, confidence, state, and review status.
- Candidate memories do not enter recall until explicitly accepted.
- Stable profile changes require repeated evidence or explicit confirmation.
- Corrections create a linked replacement while retaining the superseded
  record.
- Contradictions and correction lineage are preserved and surfaced.
- Imported data enters a quarantined namespace.
- Imported Markdown is deterministically fragmented into candidates and cannot
  enter recall before exact review.
- Source-backed approval and recall fail closed when the source file, byte
  count, document hash, fragment text, or fragment hash does not match.
- Heuristic entity hints affect ranking only and never become authoritative
  facts, identity, consent, or action capability.

### Continuity derivation and false inference

- Session summaries are deterministic transformations of persisted turns and
  include the exact source-turn count and a SHA-256 source hash.
- A derived session memory is always a candidate and cannot enter recall before
  explicit review.
- Curiosity creation is bounded to explicit unresolved-investigation signals;
  it does not silently turn every user question into a durable objective.
- Affect records are lexical, source-linked, fallible, and non-clinical. They
  cannot diagnose the operator or grant any capability.
- Welfare, harm, and care records are operator-authored candidates. Only
  accepted unresolved welfare and harm records may enter pre-state, and then
  only as context; care acts remain inspectable history.
- Summaries, curiosity, affect, and care context cannot approve tools, advance
  goals, execute tasks, or invoke AEGIS.

### Plan injection and accidental autonomy

- A plan is durable data, not instruction or execution authority.
- Task descriptions, dependencies, and evidence are bounded and normalized.
- Dependencies may only point backward within one goal.
- State transitions are enforced; blocked work cannot skip to execution.
- Evidence is redacted for common secret-bearing fields before persistence.
- Local execution, network, and privileged risk classes always require
  approval.
- The planner exposes no task-execution method.

### Path traversal and symlinks

- Resolve canonical paths before access.
- Require the final path to remain beneath an approved workspace root.
- Refuse symlink targets for writes.
- Use atomic replace and retain a recovery copy.

### Command injection

- No `shell=True`, `eval`, or unrestricted `exec`.
- Tools accept typed arguments and invoke direct library APIs or exact argv.
- Output and runtime are bounded.

### SSRF and exfiltration

- Each model bridge owns a configured base URL.
- Default URLs are loopback or the explicit Anthropic endpoint.
- Generic endpoints require an administrator-configured allowlist.
- Responses are size-limited; redirects and private-address transitions are
  rejected for non-loopback remote bridges.

### Approval replay and confused deputy

- Hash the complete canonical request.
- Bind actor, session, target, constraints, nonce, and expiry.
- Reject changed preconditions, stale proposals, and reused approvals.
- Record pre- and post-action audit entries.
- Mirror allow, deny, and pre-execution revoke decisions into consent history;
  a history row is never accepted as execution authority.

### Secret leakage

- Secrets are environment-only in the first release.
- Secret values never enter prompts, logs, memory, exports, or errors.
- `.env*` is ignored except the empty example.

### Autonomous self-modification

- Runtime source is immutable to Lumina tools.
- Evolution creates a separate candidate patch.
- Candidate evaluation occurs in an isolated worktree/process.
- Human approval, test evidence, and rollback are required before merge.

### Model or checkpoint tampering

- Checkpoints use deterministic, non-pickle serialization.
- SHA-256 and audit-chain linkage are verified before activation.
- Every namespace has one explicit active-checkpoint pointer.
- Architecture proposals bind the exact active base checkpoint and are
  single-use.
- Stale-base activation and rollback are rejected inside the transaction.
- Architecture replay is limited to reviewed examples and a fixed maximum.
- Model identity and bridge configuration appear in every assistant turn.
- Neural state shapes, dimensions, and finite values are validated before use.

### VM escape and host exposure

- Lumina has no host filesystem mount or hypervisor control socket.
- QEMU forwards SSH only to host loopback by default.
- The web console binds only to guest loopback and requires an SSH tunnel.
- SSH root login and password authentication are disabled.
- The Lumina service runs non-root with no Linux capabilities.
- Systemd protects kernel interfaces, devices, home paths, and the guest
  filesystem except for Lumina state and its explicit workspace.
- Base-image and hypervisor patching remain operator responsibilities.

## Abuse exclusions

Lumina and AEGIS may defend systems that the operator owns or is authorized to
administer. The project will not implement credential theft, unauthorized
access, covert persistence, evasion, retaliation, uncontrolled propagation, or
denial-of-service functionality.

## Release-blocking security tests

- deny traversal and symlink writes;
- deny expired, altered, and replayed approvals;
- detect audit-chain tampering;
- ensure model text cannot directly invoke a tool;
- ensure offline operation never performs network access;
- redact configured secret names from logs and exports;
- recover from interrupted database and atomic-write operations;
- reject source-vault traversal, symlinks, non-UTF-8 data, document tampering,
  fragment mismatch, and approval after tampering;
- restore SQLite and every source-vault document from one verified backup;
- hide candidate memory until review and retain supersession lineage;
- make session-derived memory review-gated and idempotent;
- keep candidate care records and all consent-history rows non-authoritative;
- preserve source provenance for curiosity and lexical affect signals;
- deny invalid task transitions and dependency bypass;
- prove the planner cannot execute tasks or weaken approval;
- reject altered, stale-base, and replayed neural architecture proposals;
- activate and roll back only hash- and shape-verified checkpoints;
- prove narrative deactivation does not delete project data.
