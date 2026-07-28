# Project Lumina Engineering Ledger

## Identity

- Project: Lumina Runtime
- Ledger version: 1.0
- Updated: 2026-07-28
- Requested scope: A finished local-first personal AI and coding partner
  integrating verified Project Lumina, CTM, Symbiote/Guardian, research-model,
  and AEGIS concepts.
- Intended destination: the operator's GitHub account and a verified local
  release package.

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
| LUM-013 | Reproducible core/security/model evaluations | verified | Isolated security tier 10/10; limitations included in report |
| LUM-014 | GitHub branch, commit, and draft PR | blocked | No installed repository; `gh` unavailable |
| LUM-015 | Secret-resistant source release | tested | Manifest/ZIP verification and tamper rejection pass |
| LUM-016 | Branch-aware Inverted Fractal Ball | tested | Seven radial shell spokes, phase retention, exact fiber certificate, non-merging atlas, CTM ambiguity handoff |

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

## Tests

| Test suite | Result | Evidence | Date |
|---|---|---|---|
| Python unit/integration/security discovery | 78 / 78 passed | `PYTHONPATH=src python3 -m unittest discover -s tests -v` | 2026-07-28 |
| Isolated Lumina security evaluation | 11 / 11 passed | `lumina eval --tier security` | 2026-07-28 |
| Python bytecode compile | passed | `python3 -m compileall -q src tests` | 2026-07-28 |
| Web console JavaScript parse | passed | `node --check src/lumina_runtime/ui/app.js` | 2026-07-28 |
| Patch whitespace validation | passed | `git diff --check` | 2026-07-28 |
| Source release verification | passed | Per-file SHA-256, safe paths, manifest exactness, tamper test | 2026-07-28 |

The live Ollama, Anthropic, and generic endpoints have not been exercised.
No local Ollama executable or model weights are installed in the build
environment. No comparative ChatGPT, Claude, or Claude Code run has occurred.

## Missing or reconstructed material

| Item | Classification | Why | Impact |
|---|---|---|---|
| Old-phone ~80,000-line corpus | MISSING, owner-accepted | Suspected motherboard failure | Rebuild from verified requirements |
| Guardian 1.0.0 archive | MISSING | Only manifest and release notes recovered | Reimplement and independently test |
| User-authored CTM variants | MISSING | Conversation evidence only | No paper-accuracy claim |
| GitHub target | MISSING | Connector returns no installed repositories | Local checkpoints until connected |

## Release checkpoint

- Architecture, kernel, memory, persona, bridges, Guardian, branch-aware
  Inverted Fractal Ball, CTM-inspired deliberation, specialist lab, tools,
  consent, audit, AEGIS adapter, CLI, web console, backup/recovery,
  evaluations, and release packaging are present.
- Automated result: 78/78 tests plus 11/11 isolated security evaluations.
- Live-model blocker: install and start Ollama with a compatible local model,
  or explicitly configure an optional provider.
- Comparative blocker: same-task runs against named assistant products have
  not been authorized or captured.
- Publication blocker: connect a GitHub repository or provide a repository
  identifier and authenticated push path. Until then, local Git and verified
  Library/release checkpoints are canonical.
