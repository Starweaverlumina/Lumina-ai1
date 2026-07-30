# Lumina Architecture Contract

## Objective

Build a persistent personal AI and coding partner whose continuity is owned by
an inspectable local runtime rather than by any single foundation model.
Language quality can be upgraded by changing model bridges without replacing
sessions, memory, consent, identity, tools, or audit history.

This architecture is frozen for the first production implementation. A change
to a trust boundary requires a recorded decision, tests, and a migration.

## System boundaries

```mermaid
flowchart TD
    H["Host Linux"] --> V["QEMU/KVM guest"]
    V --> L["Guest Linux kernel + systemd"]
    L --> K["Lumina userspace kernel"]
    U["User / UI / CLI"] --> K
    K --> M["New Light Nexus"]
    M <--> MV["Content-addressed Markdown vault"]
    K --> Q["Goal planner"]
    Q --> M
    K --> F["Inverted Fractal Ball"]
    M --> F
    F --> C
    K --> D["Deliberation router"]
    D --> C["CTM cognition lab"]
    D --> S["Specialist model lab"]
    K --> B["Model bridge"]
    B --> R["Response"]
    K --> P["Consent + policy"]
    P --> T["Typed tools"]
    P --> A["AEGIS adapter"]
    M <--> G["Guardian sidecar"]
```

## Runtime cycle

Every conversational turn uses the same lifecycle:

1. Accept and normalize input.
2. Persist the user turn.
3. Build pre-state from recent turns, relevant memories, stable preferences,
   open durable goals, dependency-ready manual tasks, open questions, active
   consent, affect signals, and safety context.
4. Run the branch-aware Inverted Fractal Ball against a source-derived
   CenterAnchor snapshot.
5. Run bounded deliberation, extending its minimum ticks when the ball reports
   more than one branch for a lossy projection, and record both traces.
6. Select a healthy model bridge by explicit priority.
7. Generate language; model output remains untrusted data.
8. Validate proposed tool calls against typed schemas and policy.
9. Execute only already-authorized, narrowly scoped actions.
10. Build post-state and memory candidates.
11. Persist the assistant turn, events, candidate provenance, and audit receipt.
12. Return the response.

State transitions before and after generation occur even when the offline
bridge is selected.

## Components

### Lumina kernel

The `LuminaKernel` userspace microkernel owns boot identity, component
registration, health gates, operational state, panic handling, bounded
heartbeat history, orchestration, and reversible shutdown. It is the only
component allowed to advance a session. It has no direct shell, root, hardware,
or hypervisor authority.

Linux remains the operating-system kernel. The supported dedicated deployment
runs Lumina as a non-root systemd service inside the hardened QEMU/KVM guest
defined in `vm/`. See `KERNEL_NEURAL_VM.md`.

### New Light Nexus

SQLite is the canonical transactional index. It uses foreign keys, WAL mode,
explicit transactions, schema migrations, and UTC timestamps. Operator-imported
source documents remain inspectable Markdown in a private content-addressed
vault; SQLite owns their identifiers, hashes, provenance, fragment locators,
review state, and retrieval indexes.

Memory layers:

- episodic: concrete events and interactions;
- semantic: generalized knowledge with confidence and provenance;
- profile: stable user preferences and communication needs;
- identity: canon and continuity decisions;
- curiosity: unresolved questions and research threads;
- affect: bounded conversational signals, not claims of felt experience;
- care: operator-authored welfare, harm, and care records under explicit review;
- consent: scoped approvals, denials, and expirations;
- operational: sessions, turns, events, tool runs, bridge health;
- neural: Guardian examples and checkpoint metadata.

Every derived memory stores its source turn or event. Recall is ranked evidence,
not automatically true.

Candidate memories stay out of normal recall until accepted. A correction
creates a new memory linked through `supersedes_id` and retires the old record;
the old bytes remain exportable for provenance.

Markdown import is explicit, deterministic, and model-free. Heading and
paragraph fragments enter the same candidate review queue. Source-backed recall
verifies the full document hash, byte count, exact fragment content, and
fragment hash before returning a result. A source that is missing, changed, or
incompletely indexed fails closed. Corrections retain their lineage but detach
from the exact-document claim.

Recall combines a deterministic local hashing vector, lexical overlap,
confidence, salience, and a bounded entity-hint overlap. Entity hints come from
operator tags and capitalization heuristics; they are a non-authoritative
ranking signal and never a fact, permission, identity decision, or tool input.
See `SOURCE_MEMORY_VAULT.md`.

### Continuity consolidation

Continuity consolidation is an explicit operator action, not an autonomous
background loop. `ContinuityService` deterministically summarizes a bounded
window of persisted session turns, records the source-turn count and SHA-256
hash, and stores the summary on the session. It does not call a model.

Deriving memory from that summary creates an episodic candidate linked to the
session and its final source turn. The candidate remains outside normal recall
until the operator accepts it through the existing memory-review boundary.
Repeated derivation of an unchanged summary is idempotent.

Curiosity items are opened only for explicit unresolved-investigation
language, or for a user question paired with an uncertain assistant response.
Affect records are bounded lexical tone signals with source-turn provenance;
they are labeled fallible and non-clinical. Candidate welfare, harm, and care
records enter no prompt context. Only accepted unresolved welfare and harm
records enter pre-state, where they are marked as context rather than diagnosis,
instruction, or permission. Care acts remain inspectable history.

### Continuity planner

The planner stores durable goals, success criteria, ordered task graphs,
dependencies, lifecycle state, result summaries, and bounded evidence.

It has no execute method. It never calls a bridge, tool, network, AEGIS, or
background scheduler. Tasks tagged `local_execution`, `network`, or
`privileged` always retain an approval requirement even if an input attempts to
disable it. Active goals and dependency-ready tasks enter pre-state only as
fallible planning context.

### Model bridges

All bridges implement one contract:

- report availability and health;
- accept messages plus bounded tool schemas;
- return text, usage metadata, finish reason, and typed tool-call proposals;
- never write memory or execute tools;
- declare model and provider identity.

Initial bridges are Ollama, Anthropic, generic HTTP, and offline.

### Adaptive Neural Guardian

Guardian is an external associative-learning sidecar inside the process for the
first release, behind a narrow interface. It encodes explicitly accepted
examples, trains a bounded `256 → 16 → 256` tied-weight tanh autoencoder, ranks
related context using separate vector/neural/quality signals, checkpoints
inspectable JSON weights, and verifies the audit chain. Reviewed learning
atomically stores the interaction, new checkpoint, and active-version pointer.

Architecture changes rebuild a bounded network from at most 5,000 reviewed
examples. Architecture activation and rollback both use expiring,
exact-request approval proposals bound to the active base checkpoint. A stale
base fails. Checkpoint verification covers SHA-256, JSON schema, finite
centroid, dimensions, and neural tensor shapes.

It cannot alter the host model, grant capabilities, change architecture without
separate approval, or claim consciousness.

### CTM cognition lab

The CTM module is explicitly research-grade. It implements a bounded,
CTM-inspired deliberator with:

- neuron-private temporal parameters;
- FIFO pre-activation and post-activation histories;
- synchronization-derived latent state;
- deterministic seeding;
- adaptive stopping by stability and confidence;
- full trace and timing limits.

It is not called paper-accurate until compared against the official
implementation and paper tests. It cannot execute tools or write canonical
memory directly.

### Inverted Fractal Ball

The recovered Lumina canon specifies seven radial shells, direct CenterAnchor
spokes, Mandelbrot-style inward compression, and outward radiation. The
standard-library implementation preserves those mechanics as a deterministic
research trace.

Unlike the recovered prototype, it retains complex phase. It also assigns a
source-bound branch ID and registers only a deliberately lossy three-channel
projection in a bounded fiber atlas. If distinct branches share one projection,
the atlas reports ambiguity without merging the branches. The projection is
never a canonical memory key.

The July 2026 three-variable Keller map is included as an exact collision
certificate and diagnostic lens. It is not treated as an information-preserving
embedding, proof of intelligence, or consciousness evidence. See
`INVERTED_FRACTAL_BALL.md`.

### Specialist model lab

Task-specific modules are selected only when their data contract matches:

- autoregressive forecasting baseline;
- gradient-boosted tabular risk model;
- Cox/time-to-event analysis;
- Bayesian belief network;
- isolation-forest anomaly detection;
- PPO only in bounded simulations.

Untrained or dependency-missing modules report `unavailable`; they never emit a
fabricated prediction.

### Tools and coding agent

Tools are Python callables with:

- unique name and version;
- JSON-compatible argument schema;
- risk class;
- deterministic path/target resolution;
- timeout and output limit;
- audit before and after execution;
- explicit approval requirements.

The first coding tool set is workspace-scoped: list, read, search, hash, diff,
write proposal, and approved atomic write. Commands use argument vectors and an
exact schema; no general shell tool exists.

### Consent and approvals

Consequential actions use an exact-request proposal containing:

- actor and session;
- tool, version, target, arguments, and constraints;
- canonical request hash;
- creation and expiry times;
- nonce;
- policy decision;
- expected precondition;
- rollback information.

Approval is single-use, short-lived, and bound to the hash. A spoken or typed
canon phrase may open the approval UI but cannot authenticate by itself.
Every allow, deny, and pre-execution revoke decision is mirrored into
append-only consent history. That history is evidence of a decision; it never
acts as a reusable approval.

### AEGIS adapter

Lumina can create a defensive recommendation or request. Only an authenticated
AEGIS broker can perform a privileged action on an authorized host.

The adapter is disabled unless a compatible broker is configured and its
identity is pinned. Recovery and audit paths remain independent of the model.

## Deployment modes

1. Offline: heuristic bridge, complete memory/UI/diagnostic functionality.
2. Local model: Ollama bound to loopback.
3. Optional cloud: Anthropic or a configured generic endpoint.
4. Defensive integration: separate AEGIS broker on an authorized host.
5. Sovereign VM: dedicated Linux guest, non-root systemd service, SSH-tunneled
   loopback console, periodic health verification, and verified state backups.

The local web server binds to `127.0.0.1` by default. Non-loopback binding
requires explicit configuration and authentication.

## Data ownership

- Local SQLite and checkpoint files are the source of continuity.
- Export and backup are first-class commands.
- Secrets remain outside the database and Git repository.
- Deactivation is reversible.
- Deletion requires a separately authenticated, explicit data-management flow.
