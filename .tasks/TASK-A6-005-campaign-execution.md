# Task brief: TASK-A6-005 — Campaign 1 EXECUTION (Phase 10, gate G10)

**Task ID:** TASK-A6-005
**Owner agent:** A6 (continuation — you built the runner and the protocol)
**Authorization:** USER approved campaign-1 Option B (BD-1/BD-2 funded, built,
merged, contract-integration proven: bd_support() = both deltas present on
bc62481). A0 pre-approves: pilot calibration gates; the FULL E3 grid is
authorized by the user's Option B ruling — do not stop to re-ask after the pilot.

## Scope (PROTOCOL.md rev 2, CATALOG v2)

Run campaign 1 in order: EXP-P10-000 (E0, 3 reps) → EXP-P10-001 (E1 layers
a/b1/b2/d) → EXP-P10-002 (E2) → EXP-P10-003 (E3: pilot 3 seeds × 5 arms FIRST —
calibration only; then full grid, levels {6,9}, 5 arms) → EXP-P10-004 (E4, 5
runs) → EXP-P10-006 (E6). Single command per run:
`python3 experiments/campaign/run_campaign.py --catalog <ID> --seed <seed>`.

## Operational requirements

1. Worktree /workspaces/sdon_lab-wt/phase9-a6, branch `a6-campaign-exec`
   (from bc62481 — contains A5's BDs + your build). Commit progress there.
2. Lab: load OVS kernel modules if the host rebooted since last session
   (`scripts/host/load-ovs-kernel-modules.sh`), `scripts/labctl doctor`,
   `scripts/labctl up`. Release any stranded ledger requests first
   (`labctl orchestrate release`) — the Phase 9 pilot left 2 live reservations.
3. Every run: run-store create → collect → manifest → reanalyze → finalize.
   FAILED runs keep everything + reason (your Phase 8/9 precedent). Never edit
   a sealed dir. Reanalysis via --derive-to.
4. Estimated wall-time ~9–11 h total. If a run fails for an infra reason,
   follow your pilot precedent: seal FAILED, root-cause, fix, new run id.
   Do NOT abandon the host mid-campaign without sealing.
5. No orchestrator/ or adapters/ edits (read-only; if a BD surface misbehaves
   under real load, seal the failure and report — A0 rules on A5 follow-ups).
6. Prometheus: honest-empty stays (BD-4 not funded).

## Deliverables

- evidence/runs/ campaign dirs (host-local, gitignored per policy) — all runs.
- evidence/phase10/ committed: campaign report (per-experiment results tables,
  pass/fail vs criteria, deviations, checksums state), analysis outputs with
  provenance sidecars, pilot calibration record, console logs, A7-reproduction
  run (EXP-P10-000 seed 1) + its sealed dir id.
- Host left UP for A7 review (A7 reproduces ≥1 run independently); note this
  in your handoff.

## Acceptance (G10 draft — A0 + A7 confirm)

- [ ] All catalog-IN experiments executed per protocol; every run sealed.
- [ ] Derived metrics via versioned scripts; provenance sidecars complete.
- [ ] E3 pilot calibrated before the full grid; calibration recorded.
- [ ] FAILED runs (if any) preserved with root causes.
- [ ] A7-reproduction run sealed and named in the handoff.

## Handoff to A0

Report: per-experiment result summary (headline numbers only — full tables in
evidence/phase10/), run ids (sealed states), deviations, host state, and the
A7-reproduction target (catalog ID + seed + sealed run id).