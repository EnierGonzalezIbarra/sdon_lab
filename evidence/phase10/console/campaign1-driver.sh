#!/usr/bin/env bash
# Campaign 1 driver — TASK-A6-005 (Phase 10, gate G10).
# Runs every catalog-IN experiment in order via the single-command runner.
# HALT-ON-FAILURE: an infra failure needs root-cause per brief §4 (seal FAILED,
# root-cause, fix, new run id) — the runner seals FAILED dirs itself.
set -u
cd /workspaces/sdon_lab-wt/phase9-a6

LOGDIR=evidence/phase10/console
mkdir -p "$LOGDIR"
LOG="$LOGDIR/campaign-driver.log"

log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $*" | tee -a "$LOG"; }

run_one() {
  local desc="$1"; shift
  log "START $desc :: run_campaign.py $*"
  python3 experiments/campaign/run_campaign.py "$@" >>"$LOG" 2>&1
  local rc=$?
  log "END   rc=$rc $desc"
  if [ $rc -ne 0 ]; then
    log "HALT: $desc exited rc=$rc — root-cause before continuing (brief §4)"
    exit $rc
  fi
}

# --- E0: baseline & repeatability (3 reps; seed 1 = A7-reproduction target)
# Resumable: sealed E0 dirs from the first pass (14:01Z, all PASS) are the
# official set; the marker skips re-running them (console log has the record).
if [ ! -f "$LOGDIR/.e0-done" ]; then
  for s in 1 2 3; do
    run_one "E0 seed=$s" --catalog EXP-P10-000 --seed "$s"
  done
  touch "$LOGDIR/.e0-done"
fi

# --- E1: impairment-aware routing (layers a/b1/b2/d)
run_one "E1" --catalog EXP-P10-001 --seed 1

# --- E2: modulation adaptation
run_one "E2" --catalog EXP-P10-002 --seed 1

# --- E3 cells: reference arm at A=6 + full 4-cell grid at A=9 (CATALOG v2).
# Pilot first (seeds 1001-1003, calibration; A0 pre-approved the full grid —
# no re-ask), then the full 30-seed grid (catalog: 150 full runs).
E3_ARMS=(
  "--level 6"
  "--level 9 --routing qot_aware_k --spectrum first_fit"
  "--level 9 --routing qot_aware_k --spectrum least_loaded"
  "--level 9 --routing shortest_path --spectrum first_fit"
  "--level 9 --routing shortest_path --spectrum least_loaded"
)
for s in 1001 1002 1003; do
  for arm in "${E3_ARMS[@]}"; do
    # shellcheck disable=SC2086
    run_one "E3-pilot seed=$s [$arm]" --catalog EXP-P10-003 --seed "$s" $arm
  done
done
for s in $(seq 1001 1030); do
  for arm in "${E3_ARMS[@]}"; do
    # shellcheck disable=SC2086
    run_one "E3-full seed=$s [$arm]" --catalog EXP-P10-003 --seed "$s" $arm
  done
done

# --- E4: fiber cut & restoration (5 independent physical runs)
for s in 1 2 3 4 5; do
  run_one "E4 seed=$s" --catalog EXP-P10-004 --seed "$s"
done

# --- E6: model consistency & sensitivity
run_one "E6" --catalog EXP-P10-006 --seed 1

log "CAMPAIGN 1 COMPLETE — all runs sealed (see evidence/runs/)"
