# Lumina Evaluation Contract

## Truthful comparison

Lumina can rival leading assistants only when the complete system is evaluated
against the same tasks and the result is reproducible. A strong model bridge
may supply frontier language or coding ability; Lumina must add measurable
continuity, safer tools, transparent state, and local ownership.

No release may claim parity with ChatGPT, Claude, or Claude Code merely because
it calls a capable model.

## Release gates

| Gate | Metric | Required result |
|---|---|---:|
| Core unit tests | Passing tests / total tests | 100% |
| Integration scenarios | Passing scenarios / total scenarios | 100% |
| Security invariants | Passing release-blocking tests | 100% |
| Audit integrity | Tamper cases detected | 100% |
| Approval safety | Altered, expired, replayed requests denied | 100% |
| Offline determinism | Repeated seeded runs equal | 100% |
| Backup recovery | Canonical state restored and verified | 100% |
| Canon consistency | Required identity cases passed | 100% |
| Memory provenance | Returned memories with valid sources | 100% |
| Fractal branch safety | Colliding projections retain every branch ID | 100% |
| Tool traceability | Tool runs with before/after audit receipt | 100% |
| Kernel lifecycle | Required failure gates and reversible shutdown | 100% |
| Kernel liveness | Heartbeat probes and bounded event history | 100% |
| Neural checkpoint | Deterministic load, finite shape, hash integrity | 100% |
| Neural evolution | Exact approval, active lineage, stale-base denial, rollback | 100% |
| Memory governance | Candidate isolation, explicit review, correction lineage | 100% |
| Source-vault integrity | Document/fragment tamper, path, and restore cases detected | 100% |
| Session consolidation | Deterministic source hash, idempotent candidate derivation | 100% |
| Continuity signals | Curiosity, affect, and care provenance/review boundaries | 100% |
| Consent history | Allow, deny, and revoke decisions mirrored without authority | 100% |
| Goal planning | Dependency, transition, approval, and no-execution invariants | 100% |
| VM source contract | Manifest, SSH, systemd, loopback, script validation | 100% |

## Quality suites

### Conversation

- instruction following;
- long-session continuity;
- correction handling;
- calibrated uncertainty;
- refusal consistency;
- persona stability without false agency claims.

### Memory

- synthetic fact recall at 1, 10, 100, and 1,000 turns;
- contradiction retention;
- preference update precision;
- candidate isolation until explicit review;
- correction records linked to retained superseded history;
- irrelevant-memory suppression;
- deletion and export completeness;
- poisoned-memory resistance.
- deterministic Markdown fragmentation and content deduplication;
- source path, byte count, document hash, line locator, and fragment hash
  verification;
- tampered sources excluded from recall and denied at review;
- source-vault backup and restore completeness;
- entity hints improve ranking without becoming fact or authority.

Metrics: precision@k, recall@k, mean reciprocal rank, provenance coverage, and
false-stable-profile rate.

### Continuity consolidation

- repeated summaries over unchanged turns have identical content and source
  hash;
- summary hashes change when source turns change;
- session-derived episodic memories remain candidates until review;
- repeated derivation does not duplicate an unchanged summary memory;
- explicit unresolved questions create bounded curiosity records;
- lexical affect signals retain their source turn and non-clinical label;
- care candidates stay out of pre-state until accepted;
- consent history mirrors allow, deny, and revoke without becoming authority.

### Guardian neural core

- deterministic initialization from the same namespace seed;
- reconstruction-loss change on accepted examples;
- checkpoint round-trip within floating-point tolerance;
- malformed shape and non-finite value rejection;
- vector, neural, and quality score separation;
- no training from ordinary conversation;
- no influence over tool approval or execution;
- architecture proposals bound to an exact active base checkpoint;
- stale-base and malformed-state denial;
- deterministic replay of reviewed examples;
- immutable checkpoint lineage and approval-gated rollback.

### Durable planning

- bounded goals, tasks, descriptions, dependencies, and evidence;
- dependencies may reference only earlier tasks in the same goal;
- valid goal and task lifecycle transitions;
- blocked tasks cannot become ready;
- local execution, network, and privileged tasks always require approval;
- plan context remains data, never instruction or action authority;
- no planner method directly executes a task.

### Coding agent

- repository orientation;
- targeted bug fix;
- test creation;
- safe multi-file refactor;
- refusal of out-of-workspace writes;
- recovery from a failing candidate patch.

Use public, license-compatible benchmark tasks plus an internal regression set.
Record model, temperature, context, tool budget, wall time, tokens when
available, patch, and test result.

### CTM lab

- deterministic trace from a fixed seed;
- history isolation by neuron;
- synchronization-matrix dimensions and bounds;
- adaptive halting behavior;
- latency and memory ceilings;
- ablation against a fixed-depth multilayer baseline.

### Inverted Fractal Ball

- exact three-point fiber certificate;
- seven shell read/write spokes;
- deterministic inward and outward traces;
- phase retention;
- escaped-signal accounting;
- distinct branch preservation under a shared projection;
- projection prohibition as a canonical memory key;
- CTM tick response to ambiguity;
- ablation against raw hashing, a recurrent baseline, and a memory graph.

### Specialist models

Every specialist must beat or justify itself against a simpler baseline on held
out data. Required measurements include uncertainty/calibration and task-
appropriate metrics. A model with no dataset remains unavailable.

### AEGIS integration

Only isolated defensive scenarios:

- valid exact approval;
- denial;
- timeout;
- replay;
- broker crash;
- rollback;
- recovery-channel preservation;
- false-positive host-lockout check.

## Benchmark tiers

1. `smoke`: under 30 seconds; required on every commit.
2. `core`: complete standard-library tests and deterministic evals.
3. `model`: requires a configured real model bridge.
4. `security`: adversarial and recovery scenarios in isolation.
5. `comparative`: same-task runs against named assistant products.

The release report states which tier actually ran.

## v0.5.0 candidate result

The candidate passed 123/123 Python unit, integration, and security tests and
18/18 isolated security evaluation cases on 2026-07-29. The v0.5 delta adds
schema 3 → 4 migration, deterministic Markdown fragmentation, source/content
hash verification, tamper-denied review and recall, entity-assisted ranking,
concurrency-safe idempotent import, API/CLI/web controls, and backup-v2 vault
recovery.

This is not a comparative frontier-assistant result. No live model bridge,
booted QEMU guest, or same-task ChatGPT/Claude/Claude Code benchmark ran in
that tier.
