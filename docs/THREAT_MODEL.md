# Lumina Threat Model

## Protected assets

- conversation and memory data;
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

### Secret leakage

- Secrets are environment-only in the first release.
- Secret values never enter prompts, logs, memory, exports, or errors.
- `.env*` is ignored except the empty example.

### Encryption at rest for exported backups

- `.luminabackup` archives may be sealed with AES-256-GCM
  (`lumina_runtime.crypto`), keyed from an operator passphrase via
  PBKDF2-HMAC-SHA256 with a per-backup random salt and nonce.
- The optional `cryptography` dependency (the `crypto` extra) is required;
  encryption fails closed with a clear error rather than silently writing
  plaintext when it is absent.
- A wrong passphrase, a truncated envelope, or any tampered header or
  ciphertext byte is rejected by AEAD tag verification; the failure mode is
  always an explicit error, never partial or unauthenticated plaintext.
- Passphrases are never persisted by Lumina and are accepted only through
  `LUMINA_BACKUP_PASSPHRASE` (preferred) or an explicit `--passphrase` flag;
  neither path writes the passphrase to the database, audit log, or export.
- The automatic pre-restore safety copy inherits the restore passphrase, so
  restoring an encrypted backup cannot silently leave an unencrypted copy of
  the prior state on disk.
- Scope: this protects data that leaves the runtime's managed home directory
  (removable media, off-host copies, sync folders). It does not encrypt the
  live, continuously written `new-light-nexus.db` file in place — that would
  require an encrypted VFS or host/volume-level disk encryption, which
  remains an operator responsibility. Multi-user identity is a separate,
  still-open part of this gap (see docs/GAP_AUDIT_0.3.md rank 17).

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
- hide candidate memory until review and retain supersession lineage;
- deny invalid task transitions and dependency bypass;
- prove the planner cannot execute tasks or weaken approval;
- reject altered, stale-base, and replayed neural architecture proposals;
- activate and roll back only hash- and shape-verified checkpoints;
- prove narrative deactivation does not delete project data;
- reject a wrong passphrase, tampered bytes, and a missing passphrase for an
  encrypted backup, and never return unauthenticated plaintext.
