# Task brief: TASK-A6-007 — Campaign erratum (A7 F-A7-10/11/12; addendum-style)

**Task ID:** TASK-A6-007
**Owner agent:** A6 (continuation — your campaign reports; A7's re-verification
found three wording issues. No number moves. Fix before Phase 11 so the paper
methods never inherit the mischaracterization.)

## The three corrections (A7 TASK-A7-003, merged 4ce0781; full text in
`evidence/phase10-review/TASK-A7-003-REMEDIATION-REVERIFICATION.md`)

1. **F-A7-10 (Low — wording)**: §E3-correction + `analysis/e3-r2/derivation-note.json`
   describe the 6 non-feasible gen-2 evals as "genuine candidate rejections
   (normal k=3 physics)". A7's ledger re-check shows they are actually
   `feasible=NULL` cold-worker `HTTP 500 (raw_snr_tot)` errors on the FIRST
   request (warmup a000) of two freshly restarted sessions (s1009, s1011); the
   same 3 candidate paths re-evaluated `feasible=1` ~1 s later; both requests
   RELEASED/ACTIVE, 0 blocked rows, zero aggregate impact. Relabeling a known
   deviation violates the report's own "never relabeled" standard, and the
   cause is undisclosed in the gen-2 context (the line-245 disclosure is
   E6-only). Fix: ADDENDUM (erratum) — correct characterization + pointer to
   A7's finding; do NOT rewrite the original sentences (addendum-style, same
   discipline as the F-10.7 correction).
2. **F-A7-11 (Info)**: "21-char margin" claim is wrong — actual margin is 19
   (64−45); 21 = chars removed by compaction. Erratum note where the claim
   appears (commit messages are immutable history — erratum in the report,
   not in git log).
3. **F-A7-12 (Info)**: the run-window deviations paragraph mentions only the
   23:06Z restart; the ~20:57Z restart (killed first s1009 attempt → second
   unsealed debris dir) is log-recorded only. "Two power windows" = three
   driver sessions. Erratum note.

## Deliverables

- Erratum addendum in `evidence/phase10/CAMPAIGN-REPORT.md` (one section
  covering all three, each with: original wording → corrected characterization
  → source: A7 TASK-A7-003 finding id + section). Same erratum line in
  `FINDINGS.md` register if the register tracks report corrections.
- `analysis/e3-r2/derivation-note.json`: add an `erratum` key (JSON append —
  the file is a derived artifact, not a sealed dir; keep all original keys
  untouched). If you prefer a sidecar `derivation-note.erratum.json` instead,
  that's equally acceptable — your call, document it.
- Suites green before commit (nothing should break — wording only).

## Constraints

- Worktree /workspaces/sdon_lab-wt/phase9-a6, branch `a6-erratum` from
  a0-orchestration HEAD 4ce0781. Commit there. No merge/push.
- Sealed dirs untouched; original report sentences untouched (addendum only).
- Everything else read-only. No lab needed.

## Acceptance

- [ ] Erratum section covers all three findings with correct characterizations.
- [ ] derivation-note erratum recorded (append or sidecar).
- [ ] Originals preserved verbatim (git diff shows additions only in the
      corrected locations).
- [ ] Suites green.

## Handoff to A0

Report: erratum locations + the exact corrected wording used. Then STOP —
A0 tags the campaign-final commit and dispatches Phase 11 (A7).