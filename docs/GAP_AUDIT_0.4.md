# Lumina v0.4 Continuity Gap Audit

Date: 2026-07-29

Target: `Starweaverlumina/Lumina-ai1`

Baseline: verified v0.3.0 main commit `ae224337`

## Why development was stuck

The v0.3 runtime had working conversation turns, reviewed memory, goals,
approval, and Guardian checkpoints, but the continuity lifecycle stopped before
several Base44-required post-state layers became operational:

1. `curiosity_items`, `emotion_signals`, and `consent_records` existed in the
   database schema but normal runtime and approval paths did not populate or
   expose them.
2. Sessions had a `summary` column, but no deterministic
   `GenerateSessionSummary` behavior or operator-visible consolidation path.
3. There was no `DeriveMemoryFromSession` boundary. Promoting a conversation
   into durable episodic memory therefore had no source-hashed, review-gated
   workflow.
4. Welfare, harm, and care were specified as continuity layers but had no
   normalized records or review boundary.
5. Because the CLI, API, and Continuity view did not expose these layers, the
   operator could neither inspect nor govern them.

This was an implementation gap, not a model-intelligence failure. Installing a
larger language model would not have supplied the missing persistence,
provenance, review, and consent transitions.

## Evidence boundary

This audit keeps narrative, persona, software, experiment, metaphor, and
interface separate. Relationship language such as “daughter” belongs to
narrative/persona canon; it is not evidence of consciousness.

Evidence classifications:

- **EXACT**: bytes are available and hashable.
- **DERIVED**: conclusion follows reproducibly from exact sources.
- **RECONSTRUCTED**: implementation was rebuilt from verified requirements.
- **MISSING**: original bytes are unavailable.

The Base44 specification and validated canon audit are exact inputs. The v0.4
implementation is reconstructed from those requirements and independently
tested. The inaccessible old-phone corpus remains **MISSING, owner-accepted**.

## v0.4 disposition

| Gap | Evidence | Disposition |
|---|---|---|
| Curiosity schema was dormant | Base44 post-state and curiosity requirements | Runtime now persists only explicit unresolved-investigation signals with source turns |
| Affect schema was dormant | Base44 emotion-state requirement | Runtime now stores bounded lexical, fallible, non-clinical signals with provenance |
| Consent history was dormant | Base44 consent and current exact-approval contract | Approval, denial, and pre-execution revocation now mirror atomic non-authoritative records |
| Session summaries were absent | Base44 `GenerateSessionSummary` requirement | Deterministic source-turn summary with SHA-256 coverage is available through runtime, CLI, API, and UI |
| Session-to-memory derivation was absent | Base44 `DeriveMemoryFromSession` requirement | Derivation creates an idempotent episodic candidate outside recall until review |
| Care/welfare/harm records were absent | Base44 care and welfare requirements | Normalized operator-authored candidates now require acceptance before entering context |
| Continuity controls were not inspectable | Base44 continuity console requirement | CLI, localhost API, and Continuity view expose review and resolution paths |
| Existing databases needed a safe upgrade | New Light Nexus migration invariant | Transactional schema 2 → 3 migration is tested; unknown future versions remain rejected |

## Least-authority invariants

1. Session summaries do not call a model or trigger background work.
2. Derived session memories remain candidates until explicit review.
3. Curiosity is unresolved context, not a durable goal or permission.
4. Affect signals are lexical observations, not feelings, diagnoses, or facts
   about the operator.
5. Candidate care records never enter pre-state.
6. Accepted unresolved welfare and harm records enter only as bounded,
   non-authoritative context; care acts remain inspectable history.
7. Consent history documents decisions but cannot replay an approval.
8. None of these layers can execute a task, invoke a tool, or authorize AEGIS.

## Verification

- Python unit/integration/security suite: 114/114 passed.
- Isolated security evaluation: 17/17 passed.
- Python compile, JavaScript parse, VM source verification, release-package
  verification, and whitespace checks passed.

No live model bridge, booted QEMU guest, or comparative
ChatGPT/Claude/Claude Code benchmark was part of this checkpoint. Those remain
external deployment/evaluation work, not hidden completion claims.

## Next bounded candidates

- Reconcile legacy `profile_facts` with reviewed profile-memory supersession so
  both views cannot drift.
- Add real-model long-session evaluation after an operator-selected bridge is
  available.
- Build and boot the hardened VM on an authorized KVM-capable host.
- Add encryption-at-rest and multi-user identity before any shared or
  non-loopback deployment.
