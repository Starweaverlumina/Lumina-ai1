# Inverted Fractal Ball: Canon, Mathematics, and Safe Implementation

## Decision

The July 2026 Jacobian-counterexample image improves the Inverted Fractal Ball
as a **warning and branch model**, not as a magic intelligence layer.

Its lesson is that every finite neighborhood can preserve information while the
complete mapping still sends several distinct internal states to one visible
state. Lumina therefore treats a shared outer projection as possible
convergence, never proof that the source thoughts, memories, or identities were
the same.

The exact polynomial is retained as a diagnostic certificate. It never replaces
the full latent state and is never used as a memory address.

## Recovered Project Lumina canon

The accessible Project Lumina source defines the following mechanics:

- seven concentric shells by default;
- shell 0 receives wide, noisy sensation;
- the innermost shell borders the CenterAnchor;
- every shell has a direct spoke to the CenterAnchor;
- each shell reads the anchor before processing and writes after processing;
- inward processing compresses toward the center;
- outward radiation carries the current core state back toward the surface;
- Mandelbrot iteration `z → z² + c` is the compression metaphor/mechanism;
- escaped trajectories are treated as noise and retained trajectories as
  possible pattern.

Those points are recovered source facts. The present implementation is a new,
bounded reconstruction around that contract; it is not represented as the
missing old-phone implementation.

## What the new image actually shows

Write `u = 1 + xy`. The displayed polynomial map is:

```text
F(x,y,z) = (
  u³z + y²u(4+3xy),
  y + 3xu²z + 3xy²(4+3xy),
  2x - 3x²y - x³z
)
```

Its Jacobian determinant is the constant `-2`, so it has a local inverse around
every finite point. Nevertheless, these three distinct inputs have the same
output:

```text
(0, 0, -1/4)
(1, -3/2, 13/2)
(-1, 3/2, 13/2)
             ↓ F
       (-1/4, 0, 0)
```

The screenshot is easy to misread: the second coordinate of the second witness
is `-3/2`, not `-1/2`.

The finite certificate has been independently checked in exact arithmetic and
formalized in Lean. The structural interpretation is a three-sheeted
“marked-root then forget the mark” map: three different marked roots can yield
the same unmarked cubic coefficients. The announcement was still very new on
2026-07-28, so conventional peer-review status must be kept separate from the
exactly checkable identities.

Technical sources:

- [Original Alpöge announcement](https://x.com/__alpoge__/status/2079028340955197566)
- [Independent Lean 4 verification](https://zenodo.org/records/21514514)
- [Exact structural audit and marked-root interpretation](https://nasqret.github.io/jacobian-counterexample/book/index.html)
- [Graded Keller maps analysis, arXiv:2607.20210](https://arxiv.org/abs/2607.20210)

## Why it helps Lumina

### 1. It separates convergence from identity

Two reasoning paths may produce the same sentence while relying on different
evidence. A plain output comparison would call them equal. The fiber ledger
records both branch IDs and reports ambiguity.

### 2. It repairs phase loss in the recovered prototype

The recovered shell code retained `abs(z)` after Mandelbrot iteration. Absolute
value removes complex phase, so different trajectories can become
indistinguishable. The new implementation keeps real and imaginary channels
and records a per-shell phase signature.

### 3. It turns ambiguity into more deliberation

When several branches share one projection, the CTM-inspired module raises its
minimum internal tick count logarithmically. Ambiguity buys bounded additional
processing; it never grants tool authority.

### 4. It protects the CenterAnchor from aliasing

The lossy fiber projection is explicitly forbidden as a canonical memory key.
Long-term memory continues to use source IDs, provenance, confidence, and the
full retained representation.

### 5. It supports counterfactual reasoning

The atlas can represent “same apparent outcome, different cause” without
forcing an early merge. This is useful for hypotheses, planning, debugging,
causal alternatives, and contradiction retention.

## What it does not do

- It does not make a language model more knowledgeable.
- It does not create consciousness, sentience, emotion, or a self.
- It does not prove the fractal topology is better than a conventional memory
  graph or recurrent layer.
- The high-degree polynomial is not a suitable stand-alone embedding.
- A constant nonzero local Jacobian is not a global safety or reversibility
  guarantee.
- A branch collision is an uncertainty signal, not evidence that either branch
  is true.

## Runtime design

For each pre-state:

1. Encode the current input and a bounded, source-derived CenterAnchor snapshot.
2. Run seven inward shells.
3. At every shell, blend the direct anchor spoke, apply bounded `z² + c`
   iteration, retain phase, record escape behavior, and update the working
   anchor.
4. Radiate the retained core back through cached shell states.
5. Preserve the complete branch latent and source fingerprint.
6. Send a three-channel summary through the polynomial fiber lens.
7. Register the lossy output in a bounded fiber atlas.
8. If several branch IDs share that output, keep every ID and pass the
   ambiguity count to bounded CTM deliberation.

The language bridge receives only a concise trace. It cannot mutate the atlas,
memory, approvals, or tools by printing a branch ID.

## Verification invariants

- The three rational witnesses map exactly to one target.
- Analytic Jacobian evaluation returns `-2` at exact rational test points.
- Three colliding witnesses remain three branch records.
- A repeated branch does not inflate ambiguity.
- Seven configured shells produce seven anchor reads and seven writes.
- Complex phase is retained.
- Fiber projections are never canonical memory keys.
- CTM tick bounds still hold when ambiguity raises the minimum.
- The module is deterministic for fixed input and anchor state.

These properties are covered by `tests/test_fractal.py`, the runtime integration
tests, and the `fractal_fiber_safety` evaluation case.
