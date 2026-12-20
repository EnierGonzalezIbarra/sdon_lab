# Task brief: TASK-A7-003 — F-10.7 remediation re-verification (G10 closure)

**Task ID:** TASK-A7-003
**Owner agent:** A7 (continuation — your G10 review caught the F-10.7 artifact;
A0 ruled, A6 remediated. Your job: verify the correction independently before
G10 closes. Same rules as TASK-A7-002: independence, report-don't-fix.)

## What A6 claims (verify each, don't trust)

Branch `a6-f107-fix` merged at `621d3ef` (your worktree is on it):

1. **Id fix**: compact arm slugs (qk-ff/qk-ll/sp-ff/sp-ll) + full stamp; longest
   generated id 45 chars (21-char margin); preflight validates EVERY id against
   `qot.contract.REQUEST_ID_PATTERN` at all 8 construction sites; suite proves
   the 66-char gen-1 case now fails pre-flight (48/48 campaign tests).
2. **Re-run**: 30/30 sp×ll cells re-run sealed (stamps 2026-12-19T19:10Z →
   2026-12-20T01:07Z, two power windows, manifest-driven resume); 33 gen-1
   sp×ll dirs invalidated via `evidence/phase10/console/invalidated-cells.txt`
   (never deleted/edited); selector `console/e3-r2-select.py` refuses unless
   exactly 150 identities, all PASSED.
3. **Ledger**: 7,068 gen-2 sp×ll evals — 0 over-cap ids, 0 regex-invalid,
   7,062 feasible, 6 genuine candidate rejections, 0 contract violations.
4. **Corrected headline**: ALL FIVE arms 0/1500 blocked; sp×ll corrected arm
   carries 9.00/9.00 Erlangs, sd 0.0000, Wilson [0.0, 0.002554], p50 2.43 s;
   other four arms' selections byte-identical to analysis/e3 (120/120 dirs).
5. **Addenda**: corrections are addendum-style — originals preserved, nothing
   deleted (CAMPAIGN-REPORT §E3-correction, FINDINGS F-10.7 addendum,
   HANDOFF, derivation-note).
6. **Honest deviations**: (a) A0's relaunch double-wrote log events (cosmetic,
   manifest-driven resume unaffected); (b) 20 dirs carry operator label
   "A6 (TASK-A6-004)" (env not inherited) vs your 13 "A6 (TASK-A6-006)" —
   sealed manifests immutable, git block disambiguates.

## Your verification tasks (independent tooling — not A6's scripts)

1. **Recompute the corrected arm yourself**: from the RAW rows of the 30
   gen-2 sp×ll dirs (raw/outcomes.csv or equivalent — your choice of tooling:
   your own awk/python/jq, NOT e3_blocking.py or the selector), recompute
   blocked/total, carried Erlangs, run-level mean/sd, Wilson bound, latency
   percentiles. Compare vs analysis/e3-r2/ to stated precision.
2. **Verify the invalidation rule**: exactly 33 gen-1 sp×ll dirs excluded;
   no other arm's dirs excluded; the other four arms' aggregates in e3-r2
   match analysis/e3 (selection byte-identical claim).
3. **Id fix spot-checks**: sample generated ids from ≥3 gen-2 dirs (all four
   arms) — lengths + regex; run the campaign suite (48/48) yourself; confirm
   the pre-flight actually fails on a synthetic 66-char id.
4. **Ledger re-check** (read-only): your TASK-A7-002 ledger queries, re-run on
   gen-2 dirs — violation count, feasible counts. (You know the DB location;
   if the ledger rotated/changed since, note it.)
5. **Addendum integrity**: `git diff 2f8d947..621d3ef -- evidence/phase10/` —
   confirm originals preserved (additions/modifications only, no silent
   deletions of the original F-10.7 text or headline).
6. **Deviation honesty**: confirm (a) and (b) are as described and cosmetic.

## Verdict

G10: PASS / PASS-with-findings / FAIL, per criterion. If PASS: G10 closes and
Phase 11 (final independent verification + statistics + bias/limitations
review) is next — flag anything Phase 11 must treat specially (e.g. E4 p95=max
on n=5; the corrected E3 envelope finding: the grid NEVER reached a blocking
regime at 6/9 Erlangs — the load envelope is below capacity for this
topology; that's a real result AND a scope limitation for future campaigns).

## Constraints

- Worktree /workspaces/sdon_lab-wt/phase10-a7, branch `a7-reverify` (at
  621d3ef). Report under `evidence/phase10-review/` (your dir). Commit there.
- READ-ONLY everywhere else; sealed-dir immutability absolute; no merge/push.
- Lab NOT required (all offline analysis); if you need it for a spot-check,
  cold-path recovery per RESUME.md; leave it UP if you bring it up.
- ≤2 h power windows apply.

## Handoff to A0

Report: verdict + numbered findings + your recomputation table + anything
Phase 11 must know. Then STOP.