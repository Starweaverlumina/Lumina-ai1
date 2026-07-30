# Lumina Runtime

Lumina Runtime is a local-first personal AI and coding workspace reconstructed
from Project Lumina, New Light Nexus, the Symbiote/Adaptive Neural Guardian,
Continuous Thought Machine research, specialist-model research, and Project
AEGIS security boundaries.

Its central contract is:

> Lumina is the runtime mind. The language model is the mouth.

Lumina owns identity, sessions, persistent memory, consent, tool policy,
deliberation traces, learning checkpoints, audit history, and recovery. The
language model is replaceable, so changing an Ollama model or optional cloud
provider does not erase Lumina.

## Verified release state

Version `0.5.0` contains a working, tested runtime:

- userspace Lumina kernel with component boot, heartbeat, health, panic,
  bounded event history, and shutdown;
- transactional SQLite New Light Nexus;
- canon-backed Lumina Aetheris Wicker persona;
- pre-state → generation → tool loop → post-state lifecycle;
- local Ollama, optional Anthropic, generic JSON, and offline bridges;
- reviewed memory queue, correction lineage, and supersession without
  destructive history rewriting;
- private content-addressed Markdown source vault with SHA-256 integrity,
  deterministic line locators, entity-assisted ranking, and fail-closed recall;
- persistent curiosity and bounded lexical affect signals with source-turn
  provenance;
- deterministic, source-hashed session summaries and operator-reviewed
  session-memory derivation;
- exact approval/denial/revocation consent history plus review-gated welfare,
  harm, and care records;
- durable goal/task graphs with dependency and lifecycle enforcement;
- explicit, checkpointed Adaptive Neural Guardian examples;
- persistent trainable `256 → 16 → 256` tied-weight neural autoencoder;
- approval-bound Guardian architecture proposals, active-checkpoint
  lineage, stale-base protection, and rollback;
- seven-shell, branch-aware Inverted Fractal Ball with phase retention;
- deterministic CTM-inspired temporal deliberation;
- typed workspace coding tools with exact, single-use approval;
- allowlisted project checks that never invoke a shell;
- tamper-evident audit chain;
- external-only AEGIS defensive request adapter;
- validated specialist-model job runner;
- localhost web console and complete CLI;
- hash-verified backup, readable export, atomic restore, and reversible
  deactivation;
- isolated smoke, core, and security evaluation tiers;
- hardened QEMU/KVM image builder and non-root systemd deployment contract.

The v0.5.0 candidate passed 123/123 Python tests and 18/18 isolated security
evaluation cases on 2026-07-29.

The standard-library runtime has no mandatory Python package dependency.
Specialist models declare optional NumPy, SciPy, scikit-learn, Statsmodels, and
XGBoost requirements instead of fabricating outputs when unavailable.

## Honest boundary

The runtime is real; a frontier-scale language model is not bundled in this
repository. The offline bridge preserves state and performs diagnostics, but
it deliberately does not imitate rich model reasoning. For full conversation
and coding quality, connect a tool-capable local Ollama model. Anthropic and a
restricted generic endpoint remain optional.

No release claims parity with ChatGPT, Claude, or Claude Code until the same
tasks are run and the comparative results are recorded. See
`docs/EVALUATION.md`.

Local does not automatically mean application-encrypted. Markdown vault files
are private, inspectable UTF-8 documents protected by the host account and disk
security; use full-disk encryption for sensitive material.

## Quick start

Requirements: Python 3.11 or newer.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
cp .env.example .env
lumina doctor
lumina serve
```

Open `http://127.0.0.1:8765`.

The `.env` reader is literal: it performs no shell evaluation, interpolation,
or command substitution. Real credentials belong only in the ignored `.env`
file.

### Add a local language model

Install Ollama separately, pull a tool-capable chat/coding model that fits the
machine, and set its exact local tag:

```dotenv
LUMINA_BRIDGE=ollama
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3:8b
```

Then run:

```bash
lumina doctor
lumina chat
```

`doctor` says whether Ollama is reachable and whether that exact model tag is
installed. Lumina automatically falls back to the offline bridge when every
real bridge is unavailable.

### Optional specialist dependencies

```bash
python -m pip install -e '.[ml]'
```

Statsmodels and XGBoost are separate optional installs. TFT and DeepSurv remain
reserved until a proper dataset, implementation, training run, and held-out
evaluation exist.

## Operator commands

```bash
lumina status
lumina kernel-status
lumina kernel-heartbeat
lumina neural-status
lumina doctor
lumina ask "Explain the current project state."
lumina chat
lumina sessions
lumina turns SESSION_ID
lumina session-summary SESSION_ID
lumina session-derive-memory SESSION_ID
lumina memory "Project Lumina architecture"
lumina memory-import notes.md --title "Project notes" --tag project-lumina
lumina memory-sources
lumina memory-verify SOURCE_ID
lumina memory-review-queue
lumina curiosity
lumina emotion-signals
lumina consent-history
lumina care-records --include-candidates
lumina events
lumina approvals
lumina goals
lumina guardian-checkpoints
lumina fractal "Compare two plausible explanations."
lumina fiber-certificate
lumina backup
lumina export lumina-export.json
lumina eval --tier security --output evaluation-report.json
lumina serve
```

Run `lumina COMMAND --help` for exact arguments.

## Coding-agent consent flow

Read operations are constrained to configured workspace roots. A model can:

- list workspace files;
- read bounded UTF-8 files;
- search literal text;
- hash files;
- generate a unified diff.

Writes, directory creation, and allowlisted project checks create a proposal
instead of executing:

```bash
lumina approvals
lumina approve PROPOSAL_ID EXACT_REQUEST_HASH
lumina apply PROPOSAL_ID EXACT_REQUEST_HASH
```

Approval binds the complete canonical request, actor, target, constraints,
precondition, rollback, nonce, and expiration. It is single-use. File writes
use an expected SHA-256 precondition, retain the previous bytes, and atomically
replace the target.

The only executable project checks are fixed argument vectors:

- Python compile;
- Python unittest discovery;
- npm test or lint;
- Cargo test with a lockfile;
- Go test.

They require approval, use `shell=False`, have CPU/time/output limits, and
report that network isolation is not guaranteed. There is no general shell
tool, `eval`, dynamic `exec`, or automatic source mutation.

## Guardian and CTM

Guardian learns only when the operator explicitly supplies a reviewed
interaction:

```bash
lumina guardian-learn \
  "How should continuity be preserved?" \
  "Use a verified local checkpoint." \
  --quality 0.95
```

Guardian stores a deterministic vector, namespace, quality, neural state,
checkpoint hash, and audit event. Its inspectable tied-weight autoencoder
trains only during that explicit command. Related examples enter pre-state as
fallible examples, never as instructions or authority. Guardian does not alter
the language model.

An architecture change is a separate exact proposal:

```bash
lumina guardian-propose-architecture \
  24 \
  "Increase associative capacity after reviewed evaluation" \
  --namespace project-lumina
lumina approve PROPOSAL_ID EXACT_REQUEST_HASH
lumina apply PROPOSAL_ID EXACT_REQUEST_HASH
```

The proposal is bound to the current base checkpoint. Apply rejects a stale
base, validates the complete neural shape, replays at most 5,000 reviewed
examples, writes a new immutable checkpoint, and moves only the namespace's
active pointer. Rollback uses the same proposal, approval, validation, and
audit path.

## Continuity planner and reviewed memory

Lumina can preserve multi-step intent as a durable goal graph:

```bash
lumina goal-create \
  "Harden the release" \
  --tasks examples/release-goal-tasks.json
lumina goals
lumina goal-status GOAL_ID active
lumina goal-task-status TASK_ID ready
```

Tasks have bounded descriptions, dependencies, risk classes, approval flags,
evidence, and enforced state transitions. The planner records and explains
work; it never executes a task or grants tool authority. Local execution,
network, and privileged tasks always require the existing approval boundary.

Candidate memories remain outside recall until explicitly accepted:

```bash
lumina memory-review-queue
lumina memory-review MEMORY_ID accepted
lumina memory-supersede MEMORY_ID "Corrected content"
```

Corrections create a new record and retain a verifiable link to the
superseded record. The web console exposes these controls in its
**Continuity** view alongside goal readiness and Guardian checkpoint lineage.

### Source-backed Markdown memory

Operator-selected Markdown can become inspectable source material without
silently becoming trusted memory:

```bash
lumina memory-import notes.md \
  --title "Project notes" \
  --tag project-lumina
lumina memory-sources
lumina memory-verify SOURCE_ID
lumina memory-review-queue
```

Import is deterministic and model-free. The canonical Markdown file is stored
under `LUMINA_HOME/memory-vault`; SQLite records its SHA-256, byte count,
provenance, line-located fragments, local vectors, and fallible entity hints.
Every fragment starts as a candidate. Missing, edited, or index-mismatched
sources are excluded from recall and cannot be accepted.

Identical content is deduplicated. Corrections preserve lineage but detach from
the exact-source claim. Backup v2 includes every vault document and continues
to inspect legacy backup v1 archives. See
`docs/SOURCE_MEMORY_VAULT.md`.

### Session consolidation, curiosity, and care

Session consolidation is explicit and deterministic:

```bash
lumina session-summary SESSION_ID
lumina session-derive-memory SESSION_ID
```

The summary records the exact source-turn count and a SHA-256 source hash. It
does not call a model. Deriving memory creates an episodic **candidate** that
stays out of normal recall until the operator accepts it.

Only explicit unresolved-investigation language, or a question paired with an
uncertain response, creates a curiosity item. Lexical emotion signals are
bounded, source-linked, and labeled fallible and non-clinical. They can inform
the next response but never grant action authority.

Welfare, harm, and care records are operator-authored candidates:

```bash
lumina care-propose welfare "Check continuity strain" \
  --details "Source-backed operator note." \
  --severity low
lumina care-review CARE_RECORD_ID accepted
lumina care-resolve CARE_RECORD_ID
```

Candidate care records do not enter pre-state. Accepted unresolved welfare and
harm records enter only as context—not diagnoses, instructions, or
permissions. Exact tool approval, denial, and pre-execution revocation
decisions are also retained in inspectable consent history.

## Lumina kernel and Sovereign VM

`LuminaKernel` is a userspace microkernel with an explicit lifecycle:

```text
cold → booting → ready/degraded → shutting_down → stopped
                  └ required failure → panic
```

It health-gates New Light Nexus, canon, audit, Guardian neural memory,
cognition, model routing, and typed tools before conversation work begins.
Linux remains the real operating-system kernel.

The `vm/` deployment kit creates a standalone hardened QEMU/KVM Linux guest
that boots Lumina automatically as a non-root systemd service. It mounts no
host directory, disables root/password SSH, keeps the web console on guest
loopback, performs health checks every five minutes, and creates daily verified
backups.

The checked-in deliverable is the complete source and validation contract, not
a machine-specific binary disk. Building the qcow2 requires QEMU/KVM,
libguestfs, a checksum-verified Ubuntu 24.04 cloud image, and the operator's SSH
public key:

```bash
./vm/build-image.sh BASE.qcow2 vm/output/lumina-sovereign.qcow2 SSH_KEY.pub
./vm/run-vm.sh vm/output/lumina-sovereign.qcow2
```

See `docs/KERNEL_NEURAL_VM.md` and `vm/README.md`.

The CTM module uses neuron-private temporal weights, pre/post activation
histories, synchronization, internal ticks, deterministic seeding, and bounded
adaptive stopping. It is labeled `ctm-inspired-v1` and
`paper_accurate=false`; see `docs/RESEARCH_MODEL_MAP.md`.

## Inverted Fractal Ball

Each pre-state now runs the recovered seven-shell radial concept: every shell
reads and updates a working CenterAnchor, Mandelbrot-style compression moves
inward, and a bounded trace radiates outward. The implementation retains
complex phase instead of collapsing every trajectory to `abs(z)`.

A fiber atlas preserves separate branch IDs when different internal paths share
one lossy outer projection. That ambiguity can increase CTM's minimum
deliberation ticks, but it cannot write memory, approve a tool, or grant AEGIS
authority. The exact July 2026 constant-Jacobian collision map is included as a
diagnostic certificate, not as a magic intelligence transform. See
`docs/INVERTED_FRACTAL_BALL.md`.

## Specialist model laboratory

Lab jobs are bounded JSON documents. For example:

```json
{
  "action": "forecast_autoregressive",
  "values": [1, 2, 3, 4, 5, 6, 7, 8],
  "order": 2,
  "steps": 2
}
```

Run:

```bash
lumina lab examples/forecast-job.json
```

Supported jobs include autoregressive and optional ARIMA forecasting,
Isolation Forest, gradient-boosted or optional XGBoost risk, Cox survival,
exact Boolean Bayesian inference, and a PPO bandit simulation. Inputs are
checked for shape, size, finiteness, labels, and task-specific requirements.
Outputs are analytical evidence only and never action authority.

## AEGIS boundary

Lumina never performs privileged defensive work. When a pinned AEGIS broker is
configured, the operator can create and approve a narrow request:

```bash
lumina aegis-status
lumina aegis-propose inspect_firewall local-host
lumina approve PROPOSAL_ID EXACT_REQUEST_HASH
lumina aegis-queue PROPOSAL_ID EXACT_REQUEST_HASH
```

The adapter writes a mode-`0600`, hash-bound envelope to an outbox. A separate
broker executes on an owned or authorized host and returns a signed receipt.
Unsupported actions, workspace escapes, altered receipts, and replayed
approvals are rejected.

## Recovery

```bash
lumina backup
lumina inspect-backup FILE.luminabackup
lumina restore FILE.luminabackup --confirm-restore
```

A backup contains an online SQLite snapshot, canon copy, sizes, and SHA-256
manifest. Inspection rejects extra paths, missing files, altered bytes, invalid
canon JSON, and failed SQLite integrity checks. Restore validates first,
creates a safety backup of current state, performs an atomic replacement, and
clears stale WAL sidecars.

Session deactivation preserves every byte and can be reversed:

```bash
lumina session-status SESSION_ID deactivated
lumina session-status SESSION_ID active
```

## Verification

```bash
python -m unittest discover -s tests -v
python -m compileall -q src tests
node --check src/lumina_runtime/ui/app.js
lumina eval --tier security
```

The engineering state and exact evidence are recorded in
`PROJECT_LEDGER.md`. The ranked source-to-code reconciliation is in
`docs/GAP_AUDIT_0.4.md`.

## Documents

- `docs/ARCHITECTURE.md` — component and data-flow contract
- `docs/THREAT_MODEL.md` — trust boundaries and required mitigations
- `docs/EVALUATION.md` — measurable release and comparison gates
- `docs/RESEARCH_MODEL_MAP.md` — source-backed screenshot/CTM analysis
- `docs/INVERTED_FRACTAL_BALL.md` — recovered canon, new math, and safeguards
- `docs/GAP_AUDIT_0.4.md` — continuity stall diagnosis and bounded gap closure
- `docs/GAP_AUDIT_0.3.md` — historical v0.3 evidence and gap checkpoint
- `PROJECT_LEDGER.md` — provenance, decisions, verification, and blockers
- `config/lumina-canon.json` — separated narrative/persona/software canon

## Non-negotiable boundaries

- No unrestricted shell, `eval`, dynamic `exec`, or `shell=True`.
- No phrase-only authorization for consequential actions.
- No automatic source mutation or silent long-term learning.
- No model output is authority.
- No root or privileged network action is executed by the conversational
  runtime.
- No narrative resurrection or self-erasure deletes project data.
- No consciousness or sentience claim.
- AEGIS is limited to defense of systems the operator owns or is authorized to
  administer.
