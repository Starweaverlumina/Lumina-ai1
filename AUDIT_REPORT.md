# Lumina Runtime — Full Audit Report

Date: 2026-07-28
Scope: `src/lumina_runtime/**`, `tests/**`, `docs/**`, `PROJECT_LEDGER.md`, `README.md`
Method: independent re-verification of build/test claims, plus a manual security and
correctness review of every source module against `docs/THREAT_MODEL.md`'s required
controls and the ledger's "tested"/"verified" claims. Every finding below was read in
the actual source and, where practical, reproduced with a standalone script — this is
not a lint pass.

## 1. Build and test verification

| Claim (PROJECT_LEDGER.md) | Result |
|---|---|
| `python3 -m unittest discover -s tests -v` → 78/78 passed | **Confirmed**, but only once optional ML extras (`pip install -e '.[ml]'`) are installed. Without them, 5 tests error with `SpecialistUnavailable` (numpy/scikit-learn missing) — this matches the documented optional-dependency behavior, not a defect. CI (`.github/workflows/ci.yml`) does install `.[ml]`, so the 78/78 figure is accurate for the environment that actually gates merges. |
| `python3 -m compileall -q src tests` | Confirmed passing. |
| `node --check src/lumina_runtime/ui/app.js` | Confirmed passing. |

## 2. Findings, ranked by severity

| # | Severity | File:line | Summary |
|---|---|---|---|
| 1 | **High** | `src/lumina_runtime/state.py:222-239`, `src/lumina_runtime/runtime.py:184-196` | Negated "don't remember"/"never save" phrasing is stored anyway, as an already-accepted (non-reviewed) memory. |
| 2 | **High** | `src/lumina_runtime/specialists.py:256-257` | Cox model accepts non-converged fits silently (`and` should be `or`). |
| 3 | **High** | `src/lumina_runtime/bridges/http.py:38,62,101-102` | DNS-rebind TOCTOU between endpoint policy validation and the actual request. |
| 4 | **Medium** | `src/lumina_runtime/db.py:453-471`, `server.py:100-103` | `list_turns`/`/api/turns` has no workspace-ownership check, unlike every sibling endpoint. |
| 5 | **Medium** | `src/lumina_runtime/memory.py:113` | `recall()` hardcodes a 5000-row fetch cap regardless of caller `limit`; memories beyond that (by `updated_at`) become permanently unreachable at scale. |
| 6 | **Medium** | `src/lumina_runtime/runtime.py:59-60`, `ctm.py`, `state.py:108-114` | CTM tick count depends on the process-lifetime `FiberAtlas`'s accumulated history from unrelated prior turns, so "deterministic" only holds per fixed atlas state, not across a real session — and the determinism eval never exercises this shared-atlas path. |
| 7 | **Low-Medium** | `src/lumina_runtime/utils.py:95-111` | `redact_secrets` filters by dict key name only; it does not scan string values, so a secret under a non-secret-named key or embedded in free text is not redacted, despite the strength of the "never enter logs/memory/exports" claim. |
| 8 | **Low** | `src/lumina_runtime/aegis.py:315-323` | AEGIS receipt replay raises an unwrapped `FileExistsError` instead of a handled `AegisError` with an audit entry (functionally blocked, but unobserved/inconsistent with every other rejection path in the file). |
| 9 | **Low** | `src/lumina_runtime/server.py:246-267` | Origin/CSRF check only applies `if origin:` is present; header-less cross-site GETs to read-only `/api/*` endpoints bypass it (same-origin policy still blocks response reading, so not directly exploitable for exfiltration). |
| 10 | **Low** | `src/lumina_runtime/utils.py:21-24` | `utc_now()` truncates to whole seconds; several `db.py` list queries order by that timestamp with no tiebreaker, so same-second row ordering is unspecified. |
| 11 | **Low** | `src/lumina_runtime/fractal.py:363-391` | Documented as "Mandelbrot-style compression" but the per-shell iteration fixes `c` and varies `z` from the input — that's a Julia-set iteration, not Mandelbrot. Cosmetic/terminology only. |
| 12 | **Informational** | `src/lumina_runtime/tools.py:76-86` | `resolve_write` on a bare `".."` path segment collapses to the parent directory itself; fails safe downstream (`IsADirectoryError`/`FileExistsError`) but is an unhandled edge case in otherwise well-tested traversal hardening. |
| 13 | **Informational** | `src/lumina_runtime/specialists.py:241-247` | Cox partial likelihood has no tie-handling (Breslow/Efron) for simultaneous event times — acceptable for the module's stated bounded-research scope, but undocumented as a limitation. |

## 3. Detail on the two most serious findings

### #1 — Negated memory phrases are stored anyway, without review

`state.py:222-226`:
```python
remember = re.search(
    r"\b(?:remember|save|do not forget)(?:\s+that)?\s+(.+)",
    normalized, re.IGNORECASE,
)
```
This matches the substring `remember`/`save` anywhere a word boundary precedes it —
including immediately after "don't ", "never ", "please don't ". The captured group
becomes a `MemoryCandidate` with `confidence=0.98`, `requires_review=False`
(`state.py:230-239`), which `runtime.respond()` (`runtime.py:184-196`) unconditionally
passes to `memory.remember(...)`. `memory.py:88` maps `requires_review=False` directly
to `review_status="accepted"` — i.e. committed to permanent memory with **no consent
gate**, the opposite of what the user asked for. Reproduced:

```
"Please don't remember that I told you about my medication."
  -> stored as accepted memory: "I told you about my medication" (confidence 0.98)
"Never remember that I mentioned my ex's name."
  -> stored as accepted memory: "I mentioned my ex's name" (confidence 0.98)
```

This directly contradicts `docs/THREAT_MODEL.md`'s "Memory poisoning" control
("Stable profile changes require repeated evidence or explicit confirmation") and the
README's framing that "Lumina owns identity, sessions, persistent memory, consent...".
There is no `tests/test_state.py` and `tests/test_runtime.py` never exercises
`_memory_candidates`, so this path is untested despite `PROJECT_LEDGER.md` marking
LUM-002 ("Persistent layered New Light Nexus memory") as `tested`.

**Suggested fix direction**: require the regex to reject a preceding negation token
(`don't|do not|never|please don't|won't`) within a few words of the trigger verb, and/or
default `requires_review=True` for regex-extracted candidates so a human confirms before
they become `accepted`.

### #2 — Cox survival model accepts non-converged fits

`specialists.py:256-257`:
```python
if not result.success and not math.isfinite(float(result.fun)):
    raise RuntimeError(f"Cox optimization failed: {result.message}")
```
Both conditions must hold to raise. In practice, BFGS hitting `maxiter` without
converging (`success=False`) almost always still returns a *finite* objective value —
that's the normal failure mode, not a NaN/inf blowup. So the guard essentially never
fires, and unconverged coefficients are silently accepted as "trained". Reproduced by
capping `maxiter=1` against the same fixture data `tests/test_specialists.py` uses:
```
success: False, fun: 3.2997634327758076, message: "Maximum number of iterations has been exceeded."
-> no exception raised; unconverged coefficients [1.01] accepted as the fitted model
```
`lab.py` then reports `"trained": True` and returns a `relative_risk` computed from
these unconverged coefficients with no signal to the caller. Real survival data (small
samples, near-collinearity, near-separation — all routine) can trigger this silently.

**Suggested fix**: `if not result.success:` alone (or `or` instead of `and`).

## 4. Threat-model control verdicts (`docs/THREAT_MODEL.md` "Required controls")

| Control | Verdict | Evidence |
|---|---|---|
| No `shell=True`/`eval`/unrestricted `exec` | **PASS** | `tools.py:637-690` uses fixed argv lists, `shell=False`; no `eval`/dynamic `exec` found anywhere in `src/`. |
| Path traversal / symlink protection | **PASS** (minor edge case, #12) | `tools.py:65-94,150-152`, re-checked at execution time, covered by `tests/test_tools.py`. |
| Command injection / resource limits | **PASS** | `tools.py:666-712`, `resource.setrlimit`, timeout + `os.killpg`, output capped. |
| SSRF / exfiltration controls | **PARTIAL** (#3) | Redirects disabled and size-limited (tested), but DNS-rebind TOCTOU undermines the "private-address transitions rejected" guarantee for non-pinned remote hosts. |
| Approval replay / confused deputy | **PASS** | `approval.py:166-251,324-330`; atomic status transitions, exact-hash binding, expiry; `tests/test_audit_approval.py`. |
| Secret leakage | **PARTIAL** (#7) | `.env` handling and header-only credential use are sound; redaction is name-based only. |
| Audit-chain tamper evidence | **PASS** | `audit.py:78-120`, verified by `tests/test_audit_approval.py`. |
| AEGIS envelope/replay/escape rejection | **PASS** (minor gap, #8) | `aegis.py:226-237,280-296,341-369`. |
| Web console origin/headers/token | **PASS** (narrow gap, #9) | `server.py:251-296,368-373`, `tests/test_server.py`. |
| Model output cannot itself grant a tool call | **PASS** | Tool calls only accepted as structured objects from each bridge's function-call API (`anthropic.py`, `ollama.py`, `generic.py`); every consequential call still requires a fresh approved, exact-hash proposal (`tools.py:179-215`). |
| Memory poisoning safeguards ("explicit confirmation required") | **FAIL** (#1) | See detail above — negated phrases are stored as accepted memory with no review step. |

## 5. Documentation vs. implementation

- README's "deterministic CTM-inspired temporal deliberation" bullet is accurate only
  holding the shared `FiberAtlas` state fixed; the nuance that ambiguity from *unrelated*
  prior turns changes tick counts is stated later in the README but not in the headline
  claim, and the determinism eval (`evals.py`) doesn't test the atlas-coupled path
  actually used in production (see finding #6).
- The "ambiguity" signal that feeds CTM ticks is, empirically, partly driven by
  quantization noise in the 32→3 dimensional fiber projection (~1.7% collision rate on
  unrelated random inputs in a spot check), not exclusively by genuine convergence of
  related reasoning paths — though the module's own metadata (`"experimental": True`,
  `"consciousness_evidence": False`) already hedges this honestly.
- No overt "consciousness"/novel-research overclaiming was found in the runtime code
  itself; `fractal.py`, `ctm.py`, `runtime.py`, `persona.py`, and
  `config/lumina-canon.json` all explicitly disclaim consciousness/sentience, consistent
  with the README's "Non-negotiable boundaries" section. The exact-Jacobian-collision
  certificate in `fractal.py` was independently re-verified (exact `Fraction` arithmetic
  and numeric finite-difference checks) and is accurate as described.
- `PROJECT_LEDGER.md`'s "tested" labels for LUM-002 (memory) and LUM-006 (CTM) are true
  narrowly — the SQLite layer and isolated-instance CTM determinism are tested — but read
  as covering the whole feature, when the two most serious defects found here
  (memory-candidate extraction, atlas-coupled CTM determinism) sit in exactly the
  untested parts of those features.

## 6. What already holds up well

- `tests/test_specialists.py`/`tests/test_lab.py` check real numeric outputs (exact
  Bayesian posteriors to 8 decimal places, correct AR continuation, correct outlier
  ranking) rather than tautological "doesn't crash" assertions.
- Approval/audit/AEGIS/tool-sandbox code is consistently the most carefully written and
  most thoroughly tested part of the codebase; only narrow, low-severity gaps were found
  there.
- No `shell=True`, `eval`, or unrestricted `exec` anywhere in the runtime.
- The project's public disclaimers (no consciousness claim, `paper_accurate=false` on
  CTM, "not a magic intelligence layer" on the fractal module) match what the code
  actually does — this is one of the more honestly self-documented research-adjacent
  codebases audited.

## 7. Recommended priority order

1. Fix the negated-memory storage bug (#1) — user-facing privacy/consent defect.
2. Fix the Cox convergence check (#2) — silent incorrect output from a "tested" model.
3. Pin the resolved IP into the actual HTTP connection, or re-validate post-connect
   peer address, to close the DNS-rebind TOCTOU (#3).
4. Add `workspace_id` scoping to `list_turns` (via a join through `sessions`) (#4).
5. Address #5–#13 as routine hardening; none are release-blocking on their own.

(Findings #1 and #2 above were fixed and merged into this branch after this report was
written; see the commit history. Findings #3–#13 remain open. Section 8 below covers a
follow-up audit of a separate commit that landed on `main` afterward.)

## 8. Follow-up audit — "feat: add Lumina kernel neural core and sovereign VM" (85b9a51)

This commit landed directly on `main` after the audit above and was not reviewed until
now. It adds a userspace `LuminaKernel` state machine (`kernel.py`), a real trainable
neural network bolted onto Guardian (`neural.py`), and a "sovereign VM" deployment kit
(`vm/`: QEMU/KVM image builder, systemd units, SSH hardening config). Reviewed the same
way as the original audit: read the real code, reproduce claims where practical, no
lint-level nitpicks.

### Findings, ranked by severity

| # | Severity | File:line | Summary |
|---|---|---|---|
| 14 | **Critical** | `runtime.py:363` (`apply_proposal`), `:333` (`approve_proposal`), `:306` (`guardian_learn`) | None of these call `kernel.require_operational()` — only `create_session`/`respond` do. A kernel in `PANIC` (e.g. because the audit-chain health check fails) still executes already-approved tool actions and approvals. |
| 15 | **Critical** | `neural.py:41,203-247`; `guardian.py:166` | A crafted/corrupted Guardian checkpoint with `hidden_dimensions=0` and empty weight arrays passes shape validation (`from_state`) but leaves the loaded object internally inconsistent; the next `.encode()` call raises an uncaught `IndexError`, crashing **every** subsequent chat turn (Guardian `recall()` runs on every `respond()` call). Reproduced end-to-end. |
| 16 | **High** | `kernel.py:212-217` (`require_operational`) | Checks only the kernel's *cached* `self._state`, never re-probes. A required-component failure that occurs after boot (e.g. audit-chain tampering discovered mid-session) does not block new requests until something else happens to call `status(probe=True)`. Reproduced: tampered an audit row after boot, `rt.audit.verify()` correctly returned `False`, but `rt.respond(...)` still succeeded and kernel state stayed `READY`. |
| 17 | **High** | `guardian.py:274-308,156-211`; `server.py:186-199` | No cap on stored Guardian examples. `learn_interaction` recomputes a centroid over *all* stored examples every call, and `recall()` (run on every chat turn) does a full neural forward pass per stored example. Measured: per-call cost grows superlinearly with table size (400 calls, 33s total, rising average latency). Reachable via `/api/guardian/learn` with no rate limit and up to 200,000 characters per field — a real resource-exhaustion path that degrades every future conversation turn. |
| 18 | **Medium** | `kernel.py:149-207,244-261`; `server.py:93-94` | `GET /api/status` probes live model-bridge endpoints (real HTTP calls, up to 2s timeout each) while holding the kernel's global lock. The server is a `ThreadingHTTPServer`, so a slow/hanging bridge can stall `require_operational()` for concurrent `respond()` calls on other threads. |
| 19 | **Medium** | `guardian.py:332-347,95-100` | Checkpoint load failure (corrupt or tampered) and "no checkpoint yet" are indistinguishable; on failure, a brand-new neural core is silently constructed and persisted over the old one, with no audit event — verification failure quietly discards state instead of blocking activation. |
| 20 | **Low** | `cli.py:266-267` | `lumina kernel-status` always exits 0 regardless of reported state (unlike `doctor`, which correctly returns 1 on failure). `vm/systemd/lumina.service` uses it as `ExecStartPre`; it currently still gates correctly, but only incidentally (an unhandled boot exception happens to produce exit code 1), not because the command itself signals failure. |
| 21 | **Low** | `release.py:95-99` | Source-release packaging excludes secrets only by hardcoded directory (`vm/secrets/*`) or extension (`*.img`/`*.qcow2`); a key saved directly under `vm/` with an unrecognized name/extension would still be packaged. |

### VM deployment kit: PASS

Verified against its own claims — no host filesystem mount (`vm/run-vm.sh`, no
`-virtfs`), SSH hardening closes both password *and* keyboard-interactive auth
(`vm/config/90-lumina-sshd.conf`), non-root execution with an empty capability set and
`ReadWritePaths` limited to exactly the two documented paths (`vm/systemd/lumina.service`),
no baked-in secrets (`vm/config/lumina.env` is config-only, only the SSH *public* key is
injected). Shell scripts (`build-image.sh`, `run-vm.sh`, `verify-vm.sh`) use
`set -euo pipefail`, proper quoting, `mktemp -d` with trap-based cleanup, no `eval`, no
curl-pipe-to-shell. This part of the commit does what it says.

### Kernel health-gate claim: does not fully hold

KERNEL_NEURAL_VM.md states "a required component health failure prevents conversational
work." Traced and reproduced: true only for a failure present at process boot. A
failure arising after boot doesn't block new requests until something incidentally
re-probes (#16), and tool *execution* (`apply_proposal`) is never gated at all (#14) —
the more consequential surface is the one with no gate.

### Recommended priority order for this section

1. Gate `apply_proposal`/`approve_proposal`/`guardian_learn` behind
   `kernel.require_operational()` (#14).
2. Make `NeuralCore.from_state` reject inconsistent `hidden_dimensions`/array-length
   combinations instead of accepting them, and catch `IndexError` alongside
   `TypeError`/`ValueError` around checkpoint loading so a bad checkpoint degrades
   Guardian instead of crashing every turn (#15).
3. Make `require_operational()` probe (or accept a cheap freshness check) instead of
   trusting a boot-time cache indefinitely (#16).
4. Cap stored Guardian examples (or move centroid maintenance off the hot path) and
   rate-limit `/api/guardian/learn` (#17).
5. #18–#21 are routine hardening, not release-blocking on their own.

(Findings #14 and #15 were fixed and merged into this branch after this report was
written: `guardian_learn`/`set_session_status`/`approve_proposal`/`apply_proposal` now
call `kernel.require_operational()` — `deny_proposal` and `shutdown` were deliberately
left ungated, since denial only reduces risk and shutdown needs its own broader
reachability; and `AssociativeNeuralCore.__init__` no longer treats an explicit
`hidden_dimensions=0` the same as "unset," so a checkpoint with that shape is now
rejected with `ValueError` at load time instead of corrupting the live object, with
`GuardianService._load_neural_core` also gaining a belt-and-suspenders shape check so
any future inconsistency degrades to "no neural core" instead of crashing `recall()`.
See the regression tests in `tests/test_runtime.py`, `tests/test_neural.py`, and
`tests/test_guardian_ctm.py`, and the commit history. Findings #16–#21 remain open.)
