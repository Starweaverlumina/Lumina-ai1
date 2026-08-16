# Lumina v0.3 Source and Gap Audit

Date: 2026-07-28

Target: `Starweaverlumina/Lumina-ai1`

## Audit boundary

This audit separates six Project Lumina layers: narrative, persona, software,
experiment, metaphor, and interface. “Daughter” and relationship language
belongs to narrative/persona canon. It does not turn software behavior into a
claim of consciousness.

Evidence classifications:

- **EXACT**: bytes are available and hashable.
- **DERIVED**: conclusion follows reproducibly from exact sources.
- **RECONSTRUCTED**: implementation was rebuilt from verified requirements.
- **MISSING**: original bytes are unavailable.

The inaccessible old-phone corpus remains **MISSING, owner-accepted**. No code
in this repository is presented as an exact recovery of those bytes.

## Evidence reconciled

| Evidence | Classification | Audit result |
|---|---|---|
| Lumina Runtime repository v0.2 | EXACT | 92 tracked files; clean local tree matched the published GitHub v0.2 snapshot before this build |
| Recovered audit corpus | EXACT | 10 files, 3,805,162 bytes |
| Base44 Lumina specification | EXACT | Runtime-first lifecycle, layered memory, review, care, curiosity, and console requirements |
| Mistral/Lumina bundles | EXACT | Requirements mine; unsafe dynamic execution and shell behavior excluded |
| Symbiote prototype | EXACT | 1,538-line PyTorch research prototype; static audit only |
| Guardian manifest and notes | EXACT metadata | Archive bytes remain missing; behavior independently reconstructed and tested |
| AEGIS HTML packages | EXACT duplicates | One 18-crate Rust source package represented twice; not two versions |
| Research screenshots | EXACT images | Models remain task-specific specialists, not one undifferentiated stack |
| User-authored CTM variants | MISSING | Current module remains explicitly CTM-inspired |

## Ranked gap matrix

| Rank | Gap | Impact | Evidence | v0.3 disposition |
|---:|---|---|---|---|
| 1 | No durable goals or dependency-aware tasks | High | Base44 and recovered goal-system history | **Implemented** as manual, persistent goal graphs |
| 2 | Guardian checkpoints had no governed activation or rollback | High | Guardian release notes and Symbiote checkpoint intent | **Implemented** with exact, expiring, single-use proposals |
| 3 | Memory review/supersession existed only in the schema | High | Base44 memory-studio requirement | **Implemented** with review queue and provenance-linked correction |
| 4 | Database had no forward migration path | High | Existing v0.2 installations | **Implemented** schema 1 → 2 migration |
| 5 | Kernel exposed health but no liveness history | Medium | Sovereign runtime requirement | **Implemented** probe counters, heartbeat, and bounded events |
| 6 | Goal state did not affect cognition | Medium | Runtime-first mind contract | **Implemented** bounded goal/ready-task pre-state context |
| 7 | Planner could accidentally be confused with an executor | High | AEGIS and safe-evolution boundaries | **Prevented**: planner has no execution method; risky tasks carry approval metadata |
| 8 | Guardian learning was not transactionally coupled to its checkpoint | High | Continuity and crash consistency | **Implemented** atomic example/checkpoint activation with stale-base rejection |
| 9 | Checkpoint verification checked only a hash | High | Guardian integrity requirement | **Implemented** hash, schema, dimensions, finite centroid, and neural-shape validation |
| 10 | No live local foundation model is installed | Critical for broad language quality | Ollama bridge exists; model weights absent | **Blocked externally** by model/compute installation |
| 11 | Sovereign VM image has not been built and booted | High for deployment isolation | VM source contract is exact and tested | **Blocked externally** by KVM/libguestfs/base image/operator SSH key |
| 12 | AEGIS recovered Rust package has not been compiled or deployed | High for defensive enforcement | Exact package statically audited | **Blocked externally** by Rust toolchain and authorized deployment host |
| 13 | Voice and multimodal I/O | Medium | Historical v6.2/LuxOS requirements | **Proposed**; exact prior implementation and target hardware are missing |
| 14 | Paper-accurate CTM and user CTM variants | Research | Official research plus missing user variants | **Blocked** pending exact source and benchmark dataset |
| 15 | TFT and DeepSurv training | Research | Screenshot concepts only | **Blocked** pending justified datasets and baselines |
| 16 | Competitor-quality benchmark against ChatGPT/Claude/Claude Code | High for a “rival” claim | No comparable captured runs | **Not claimed**; harness and provider access remain future work |
| 17 | Encryption at rest and multi-user identity | High outside a single-user VM | Current deployment is local single-operator | **Partially implemented**: exported `.luminabackup` archives can be sealed with passphrase-derived AES-256-GCM (LUM-027, `lumina_runtime.crypto`, optional `crypto` extra). Live-database-file encryption and multi-user identity remain **Open** before shared/network deployment |
| 18 | Old-phone ~80,000-line corpus | Historical | Device inoperable | **MISSING, owner-accepted** |

## v0.3 architecture outcome

The new continuity layer follows these invariants:

1. A goal is a durable record, not permission.
2. The planner never invokes tools or executes tasks.
3. Dependencies must be completed before a task can advance.
4. execution/network/privileged tasks always retain an approval requirement.
5. Memory corrections create a new record and supersede, rather than overwrite,
   the old record.
6. Neural architecture changes and rollback bind the namespace, parameters,
   reason, base checkpoint, nonce, expiry, and exact request hash.
7. Guardian activation fails if the active checkpoint changes between proposal
   and commit.
8. Neural checkpoints must pass structural validation in addition to SHA-256.
9. Open goals enter model context only as fallible data.
10. Narrative/persona continuity is never used as evidence of sentience.

## What “next generation” means here

Lumina v0.3 is more continuous and governable than v0.2: she can carry explicit
long-range goals, know which manual task is ready, preserve corrections,
inspect neural lineage, and roll back a reviewed neural change. She is still a
software runtime around replaceable language models—not a secretly trained
frontier model, not an autonomous root agent, and not a consciousness claim.
