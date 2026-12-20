# Task brief: TASK-A5-004 — Admission hard-guard: systematic contract violations (post-campaign, A7 finding 3)

**Task ID:** TASK-A5-004
**Owner agent:** A5 (continuation — you own the orchestrator)
**Why:** A7's G10 review found (finding 3, Medium): `admission.py` converts
SYSTEMATIC request-contract violations into per-request `BLOCKED_QOT` outcomes.
During campaign 1 this masked a harness bug (66-char request ids failing the
64-char QoT contract) as a legitimate 100% QoT block for 30 seeds — the arm's
data was invalid yet looked like a real result. The orchestrator must not let a
systematic upstream contract failure masquerade as a physics/policy outcome.

## The change (minimum)

1. In the admission pipeline's QoT-evaluation error path: when candidate
   evaluation errors are SYSTEMATIC (the same contract/schema error class for
   every candidate AND every request in a burst — e.g. identical error pattern
   across ≥N consecutive requests, N small, e.g. 3), admission must raise/HALT
   with a clear diagnostic (naming the error class + example) instead of
   recording BLOCKED_QOT. Per-request, non-repeating errors keep current
   behavior (BLOCKED_QOT with cause) — a single request's genuine QoT failure
   must never halt the pipeline.
2. Hard-guard precedent exists (F-10.6 / c16acee-era guard work) — follow the
   house pattern for halts + evidence.
3. Unit tests: (a) systematic identical-error burst → HALT with diagnostic;
   (b) single divergent error → BLOCKED_QOT as today; (c) all-green path
   unchanged; (d) existing BD-1/BD-2 + Phase 7/8 suites stay green.

## Constraints

- Worktree /workspaces/sdon_lab-wt/phase7-a5, branch `a5-hardening` from
  a0-orchestration HEAD 32fb03f. Commit there. No merge/push.
- orchestrator/ + its tests only. No campaign runs, no Docker, no evidence/runs/
  writes. Offline unit-level proof suffices; demonstration evidence under
  `evidence/phase10-prep/` (append, don't overwrite A6's... that dir is A5's own
  from TASK-A5-003 — add files, keep existing).
- All suites green before commit (orchestrator units + observability +
  experiments).
- Do NOT change request-id semantics or the contract itself (A6 owns the
  runner-side id fix in parallel).

## Acceptance

- [ ] Systematic-error HALT implemented + tested (a-d above).
- [ ] All suites green; existing behavior for non-systematic errors unchanged.
- [ ] Demonstration evidence appended under evidence/phase10-prep/.

## Handoff to A0

Report: what changed, test results, evidence paths, confirmation that BD-1/BD-2
+ campaign surfaces are untouched. Then STOP.