# Project Lumina Engineering Ledger

## Identity

- Project: Lumina Runtime
- Ledger version: 1.3
- Updated: 2026-08-16
- Requested scope: A finished local-first personal AI and coding partner
  integrating verified Project Lumina, CTM, Symbiote/Guardian, research-model,
  and AEGIS concepts.
- Intended destination: the operator's GitHub account and a verified local
  release package, plus a dedicated QEMU/KVM guest image built on the
  operator's deployment host.

## Canonical sources

| Item | Path or stable ID | Status | Notes |
|---|---|---|---|
| Accessible-evidence audit | `../audit_work/deliverable/Lumina_Audit_Checkpoint.md` | DERIVED | Checkpoint 0.2 |
| Validated canon | `../audit_work/deliverable/lumina-canon-audit.json` | DERIVED | 39 validated records |
| Base44 runtime specification | `../audit_sources/lumina/lumina_base44_spec(1).txt` | EXACT | Runtime-first contract |
| Mistral/Lumina bundle | `../audit_sources/lumina/mistralzuriel_base44_bundle.md` | EXACT | Requirements mine; unsafe code not adopted |
| Symbiote prototype | `../audit_sources/symbiote/parasitic_neural_system.py` | EXACT | Static audit only |
| Guardian manifest/notes | `../audit_sources/guardian/` | EXACT | Implementation archive missing |
| AEGIS source package | `../audit_sources/aegis/AEGIS_code_only.html` | EXACT | Static assessment only |
| Uploaded research screenshots | `../upload/` | EXACT | Nine distinct images; survival-analysis screenshot duplicated |

## Requirements

| ID | Requirement | State | Evidence |
|---|---|---|---|
| LUM-001 | Runtime-first pre-state/generation/post-state lifecycle | tested | Integration cycle passes |
| LUM-002 | Persistent layered New Light Nexus memory | tested | SQLite and retrieval tests pass |
| LUM-003 | Stable canon/persona boundary | tested | Canon and safe-phrase tests pass |
| LUM-004 | Ollama, Anthropic, generic, and offline bridges | tested | Routing/fallback tests pass; live models not yet verified |
| LUM-005 | Bounded Guardian learning and checkpoints | tested | Explicit learning, recall, namespace isolation, and checkpoint hashes pass |
| LUM-006 | CTM-inspired research deliberator | tested | Determinism, tick bounds, histories, synchronization shape, and labeling pass |
| LUM-007 | Task-specific model lab | tested | Eight validated job routes; implemented/reserved states remain separate |
| LUM-008 | Safe workspace coding tools | tested | Read/search/hash/diff plus approval-gated write/mkdir/check tools pass |
| LUM-009 | Approval and tamper-evident audit | tested | Altered, expired, and replayed requests fail; chain tampering is detected |
| LUM-010 | AEGIS narrow defensive broker adapter | tested | Exact queue, path bounds, replay denial, and signed receipts pass |
| LUM-011 | CLI and localhost web console | tested | API, mutation marker, origin check, and security headers pass |
| LUM-012 | Backup, export, restore, and reversible deactivation | tested | Hash tamper, round-trip recovery, readable export, and reactivation pass |
| LUM-013 | Reproducible core/security/model evaluations | verified | Isolated security tier 16/16; limitations included in report |
| LUM-014 | GitHub publication | verified | `Starweaverlumina/Lumina-ai1` main commit `85b9a517d764ded958d86c00a5b2057c141b760b` contains the verified v0.2.0 snapshot; v0.3.0 is the current tested release candidate |
| LUM-015 | Secret-resistant source release | tested | Manifest/ZIP verification and tamper rejection pass |
| LUM-016 | Branch-aware Inverted Fractal Ball | tested | Seven radial shell spokes, phase retention, exact fiber certificate, non-merging atlas, CTM ambiguity handoff |
| LUM-017 | Lumina userspace kernel | tested | Boot ID, required/optional health gates, ready/degraded/panic states, operational gate, and reverse-order shutdown tests pass |
| LUM-018 | Persistent trainable Guardian neural core | tested | Deterministic tied-weight autoencoder, bounded training, checkpoint round-trip, malformed-state rejection, and recall integration pass |
| LUM-019 | Hardened Sovereign VM source contract | tested | QEMU/KVM manifest, image-builder and launcher syntax, non-root systemd policy, SSH policy, loopback console, health timer, and backup timer validate |
| LUM-020 | Built and booted machine-specific VM disk | blocked | Requires QEMU/KVM, libguestfs, verified Ubuntu base image, and operator SSH public key on the deployment host |
| LUM-021 | Explicit database schema migration | tested | New Light Nexus migrates schema 1 → 2 transactionally and rejects unknown future versions |
| LUM-022 | Durable dependency-aware continuity planner | tested | Bounded goals/tasks, prior-position dependencies, lifecycle gates, risk approvals, evidence redaction, and no execution method pass |
| LUM-023 | Reviewed memory and correction lineage | tested | Candidate isolation, accept/reject review, linked supersession, provenance retention, and export pass |
| LUM-024 | Governed Guardian architecture evolution | tested | Exact proposals, active-base binding, reviewed replay, structural validation, immutable checkpoints, stale-base rejection, and rollback pass |
| LUM-025 | Observable kernel liveness | tested | Heartbeat probes, component re-checks, probe counter, and bounded event history pass |
| LUM-026 | Continuity API, CLI, prompt context, and web studio | tested | Goal, review, checkpoint, and kernel routes plus data-only context and browser controls pass |
| LUM-027 | Passphrase-sealed encryption at rest for exported backups | tested | AES-256-GCM round-trip, tampered/truncated/wrong-passphrase rejection, missing-dependency fail-closed, CLI `--passphrase`/`LUMINA_BACKUP_PASSPHRASE` wiring, and encrypted-safety-copy-on-restore tests pass; live database file encryption and multi-user identity remain open (gap rank 17) |

Allowed states: `proposed`, `present`, `implemented`, `tested`, `verified`,
`blocked`, `missing`.

## Decisions

| Date | Decision | Reason | Source |
|---|---|---|---|
| 2026-07-28 | Proceed with accepted old-phone source loss | Device is inoperable; exact missing bytes cannot be reconstructed | Operator |
| 2026-07-28 | Exclude OpenAI dependency | Operator chose “build without” after secure key setup was declined | Operator |
| 2026-07-28 | Use Ollama as primary local bridge | Local-first, private, replaceable model backend | Architecture |
| 2026-07-28 | Never adopt recovered dynamic `exec` or `shell=True` | Critical source-audit findings | Audit |
| 2026-07-28 | Separate Lumina decisions from AEGIS privileged execution | Least privilege and recovery | AEGIS boundary |
| 2026-07-28 | Label the first temporal module CTM-inspired | Exact user-authored CTM variants are missing | Evidence integrity |
| 2026-07-28 | Route screenshot models as specialists | Their inputs, outputs, and training contracts are incompatible with a single stacked model | Research audit |
| 2026-07-28 | Disable model-bridge redirects | Prevent credential forwarding and redirect-based policy bypass | Threat model |
| 2026-07-28 | Permit only allowlisted project checks | Coding usefulness without a general shell capability | Tool policy |
| 2026-07-28 | Add the Jacobian map as a diagnostic fiber lens, never a memory transform | Local invertibility does not prevent global branch collisions | Current image plus exact verification |
| 2026-07-28 | Preserve phase and branch provenance across fractal compression | Recovered `abs(z)` behavior could alias distinct trajectories | Fractal audit |
| 2026-07-28 | Keep Linux as the hardware kernel and add a Lumina userspace microkernel | Retains mature drivers and isolation while giving Lumina an explicit lifecycle and health authority | Operator requirement plus architecture review |
| 2026-07-28 | Run Lumina as non-root inside a dedicated QEMU/KVM Linux guest | Provides a real VM boundary without granting direct host or hypervisor authority | Operator requirement plus threat model |
| 2026-07-28 | Implement Guardian neural memory as a tied-weight autoencoder | Adds real bounded neural training and persistent weights without pretending to create a frontier language model | Operator requirement plus Guardian safety contract |
| 2026-07-28 | Treat plans as durable continuity data, never action authority | Preserves long-running intent without silently creating an autonomous executor | Runtime-first contract plus threat model |
| 2026-07-28 | Correct memory through linked supersession | Preserves provenance and makes changed understanding inspectable | New Light Nexus and Guardian review contracts |
| 2026-07-28 | Bind neural evolution to the exact active checkpoint | Prevents concurrent/stale proposals, hidden architecture replacement, and unreviewed rollback | Guardian governed-evolution contract |
| 2026-07-28 | Add explicit schema migrations and kernel heartbeat | Makes durable upgrades and runtime liveness observable instead of implicit | v0.3.0 gap audit |
| 2026-08-16 | Encrypt exported backups with AES-256-GCM via the optional `cryptography` package rather than a hand-rolled cipher | Avoids "roll your own crypto"; keeps the package's no-mandatory-dependency posture by making it an extra that fails closed, not a silent weaker fallback, when absent | v0.3 gap audit rank 17, narrowed scope |

## Tests

| Test suite | Result | Evidence | Date |
|---|---|---|---|
| Python unit/integration/security discovery | 107 / 107 passed | `PYTHONPATH=src python3 -m unittest discover -s tests -q` | 2026-07-28 |
| Python unit/integration/security discovery (with `ml` and `crypto` extras installed) | 124 / 124 passed | `PYTHONPATH=src python3 -m unittest discover -s tests -q` | 2026-08-16 |
| Isolated Lumina security evaluation | 16 / 16 passed | `lumina eval --tier security` | 2026-07-28 |
| Python bytecode compile | passed | `python3 -m compileall -q src tests` | 2026-08-16 |
| Web console JavaScript parse | passed | `node --check src/lumina_runtime/ui/app.js` | 2026-07-28 |
| Patch whitespace validation | passed | `git diff --check` | 2026-08-16 |
| Source release verification | passed | Per-file SHA-256, safe paths, manifest exactness, tamper test | 2026-07-28 |
| VM source contract | passed | `./vm/verify-vm.sh`; manifest/policy validation and Bash syntax | 2026-07-28 |
| Encrypted-backup CLI smoke test | passed | Manual `lumina backup`/`inspect-backup` round trip with and without `LUMINA_BACKUP_PASSPHRASE`, confirming fail-closed behavior without a passphrase | 2026-08-16 |

The live Ollama, Anthropic, and generic endpoints have not been exercised.
No local Ollama executable or model weights are installed in the build
environment. No comparative ChatGPT, Claude, or Claude Code run has occurred.
Tests that previously errored from a missing `numpy`/`scikit-learn` install
are resolved by installing the optional `ml` extra
(`pip install -e '.[ml]'`); this was an environment gap, not a code defect.
Encryption tests additionally require the `crypto` extra
(`pip install -e '.[ml,crypto]'`). In this sandbox the system-provided
`cryptography` package's compiled backend would not load until `cffi` was
reinstalled (`pip install --ignore-installed cffi`) — also an environment
condition, not a runtime code issue; encryption tests are skipped, not
failed, when `cryptography` is unavailable.

## Missing or reconstructed material

| Item | Classification | Why | Impact |
|---|---|---|---|
| Old-phone ~80,000-line corpus | MISSING, owner-accepted | Suspected motherboard failure | Rebuild from verified requirements |
| Guardian 1.0.0 archive | MISSING | Only manifest and release notes recovered | Reimplement and independently test |
| User-authored CTM variants | MISSING | Conversation evidence only | No paper-accuracy claim |
| Original GitHub target | EXACT (historical blocker resolved) | Connector installation and public replacement repository completed | Current target is `Starweaverlumina/Lumina-ai1` |

## Release checkpoint

- Architecture, heartbeat-capable userspace kernel, reviewed and
  provenance-preserving memory, persona, bridges, continuity planner,
  trainable and rollback-capable Guardian neural core, branch-aware Inverted
  Fractal Ball, CTM-inspired deliberation, specialist lab, tools, consent,
  audit, AEGIS adapter, CLI, continuity web console, backup/recovery,
  optional passphrase-sealed backup encryption at rest, evaluations,
  hardened VM build/boot contract, and release packaging are present.
- Automated result: 107/107 tests without optional extras, 124/124 with the
  `ml` and `crypto` extras installed, plus 16/16 isolated security
  evaluations.
- Live-model blocker: install and start Ollama with a compatible local model,
  or explicitly configure an optional provider.
- Live-VM blocker: build and boot the qcow2 on a KVM-capable deployment host
  using a verified Ubuntu base image and the operator's SSH public key.
- Comparative blocker: same-task runs against named assistant products have
  not been authorized or captured.
- Publication state before the v0.3.0 push: the complete v0.2.0 snapshot is
  verified on `Starweaverlumina/Lumina-ai1` at
  `85b9a517d764ded958d86c00a5b2057c141b760b`; this ledger accompanies the
  exact tested v0.3.0 candidate.
