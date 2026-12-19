# Task brief: TASK-A6-006 — F-10.7 remediation (G10 correction, A0-ruled)

**Task ID:** TASK-A6-006
**Owner agent:** A6 (continuation — your campaign ran; A7's review caught a real
error in your headline. This is not a blame task: your honest-failure machinery
worked — the invalid arm was sealed, the mechanism was recorded for review, and
A7's ledger-based refutation is exactly what the evidence discipline was for.)

## A0 ruling (verified independently by A0, not just A7's word)

The E3 arm `A9|shortest_path|least_loaded` 100% QoT block is a **harness
artifact**: request ids are built as `{arm-slug-with-stamp}-a{i:03d}`
(run_campaign.py:514/621); the sp×ll arm's ids are **66 chars**, violating the
64-char contract (`qot/contract.py` REQUEST_ID_PATTERN `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`).
All 35,139 ledger evals died pre-physics; admission swallowed per-candidate
errors as BLOCKED_QOT. The qotk×ll sibling is exactly 64 chars and passes.
Your recorded BD-2 mechanism was inferred from comments, not the ledger — A7's
ledger evidence wins. The arm has **no valid measurement**.

## Remediation (in order)

1. **Fix the request-id convention** in run_campaign.py: ids must satisfy the
   contract with margin (target ≤56 chars for the longest arm slug + suffix).
   Your choice of shortening (compact slug, shorter stamp, etc.) — document it.
   The fix must not change any OTHER arm's request semantics; other arms' data
   stays valid as-is.
2. **Preflight length validation** (A7 finding 2): the runner validates EVERY
   generated request id against the contract regex BEFORE sending anything;
   fail hard pre-flight, never mid-run.
3. **Re-run the 30 sp×ll cells** (seeds 1001-1030) via the resume-capable
   driver (~1.2 h + preamble; fits one power window). The 30 invalid sealed
   dirs STAY (immutable history) — mark them invalidated-in-report, never
   delete or edit sealed dirs. New dirs get fresh ids.
4. **Re-derive E3 aggregates** with the de-dup rule extended: earliest VALID
   dir per cell key; the invalidated sp×ll generation is explicitly excluded
   (document the exclusion + reason in the report and the derived provenance).
5. **Correct CAMPAIGN-REPORT.md + FINDINGS.md**: the headline "one arm blocks
   100% on QoT (F-10.7)" becomes the corrected result; F-10.7 entry gets an
   addendum (original finding + A7 refutation + A0 ruling + remediation) —
   CORRECTION, not deletion. Same for the E3 results table (new numbers or
   "unmeasured-then-remeasured" state, whichever the re-run yields).
6. **Cleanup bundle** (A7 findings 5/6/8/9): reanalyze.py E3-outcomes coverage
   (extend or document the boundary); manifest note text staleness +
   `operator_agent` parameterized (sealed-run manifests stay untouched — fix
   the generator for future runs); PROTOCOL §9 limitations updated with the
   post-campaign lessons (id-contract failure mode, pilot-review red flag);
   RESUME.md de-dup prose fixed to match the executed earliest-dir rule.

## Out of scope (ruled separately)

- A7 finding 3 (admission swallowing systematic contract violations) = A5
  post-campaign hardening task — do NOT touch orchestrator/ (same rule as the
  campaign).
- Any re-run of the other four arms (their data is valid).

## Constraints

- Worktree /workspaces/sdon_lab-wt/phase9-a6, branch `a6-f107-fix` (from
  dec6b47 — contains A7's review). Commit there. No merge/push.
- Sealed-dir immutability absolute; resume protocol applies (≤2 h windows);
  lab cold-path recovery per RESUME.md if rebooted; leave lab UP when done.
- All suites green before commit (experiments incl. campaign tests — extend
  tests for the id-convention fix + preflight validation).

## Acceptance

- [ ] Id convention fixed + preflight validation tested (unit test proves the
      66-char case would now fail pre-flight).
- [ ] 30 sp×ll cells re-run + sealed; invalidated originals marked, not edited.
- [ ] E3 aggregates re-derived with documented exclusion; report + findings
      corrected (addendum style).
- [ ] Cleanup bundle done; suites green.

## Handoff to A0

Report: the new id convention + margin, preflight test evidence, re-run sealed
dir ids, corrected E3 headline numbers (per-arm block rates), what changed in
the report/findings, cleanup results, host state. Then STOP — A7 re-verifies
the correction before G10 closes.