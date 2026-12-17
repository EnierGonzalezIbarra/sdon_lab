#!/usr/bin/env bash
# Campaign 1 driver — TASK-A6-005 (Phase 10, gate G10), AMENDED for 2h power
# windows (A0 relay): every start runs a boot-recovery preamble, then resumes
# from the SEALED-RUN record (manifest-authoritative via sealed_cells.py —
# never ad-hoc markers). Safe to kill at any moment: each cell seals
# independently through the run-store; a killed mid-cell run leaves an
# unsealed dir (preserved, never counts) and re-runs next window with a new
# run id. HALT-ON-FAILURE: an infra failure needs root-cause per brief §4.
set -u
cd /workspaces/sdon_lab-wt/phase9-a6
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

LOGDIR="$HERE"
mkdir -p "$LOGDIR"
LOG="$LOGDIR/campaign-driver.log"

log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $*" | tee -a "$LOG"; }

# ---------------------------------------------------------------- preamble --
# Boot recovery (runbook cmd_up recovery; labctl DIAG reset fallback).
wait_healthy() {  # $1 = max seconds; the 5 compose services Up+healthy
  local secs=$1 t=0 n
  while [ "$t" -lt "$secs" ]; do
    n=$(docker ps --filter "name=sdon-lab-" --format '{{.Status}}' | grep -c "healthy" || true)
    [ "$n" -ge 5 ] && return 0
    sleep 10
    t=$((t + 10))
  done
  return 1
}

preamble() {
  log "== boot recovery preamble =="
  bash scripts/host/load-ovs-kernel-modules.sh >>"$LOG" 2>&1 \
    || { log "HALT: OVS kernel module load failed"; exit 1; }
  ./scripts/labctl doctor >>"$LOG" 2>&1 \
    || { log "HALT: labctl doctor failed — host not qualified this window"; exit 1; }
  # up failure OR unhealthy-after-up -> documented recovery (labctl DIAG):
  # reset (fresh ONOS karaf/atomix volume — killed containers corrupt it;
  # restart does NOT fix, verified twice) then up again.
  if ! ./scripts/labctl up >>"$LOG" 2>&1 || ! wait_healthy 60; then
    log "stack unhealthy after up (known post-restart signature: corrupted ONOS volume state) — recovery: reset + up"
    ./scripts/labctl reset >>"$LOG" 2>&1
    docker rm sdon-lab-adapter >/dev/null 2>&1 || true
    ./scripts/labctl up >>"$LOG" 2>&1 || { log "HALT: recovery up failed"; exit 1; }
    wait_healthy 300 || { log "HALT: stack still unhealthy after reset+up"; exit 1; }
  fi
  ./scripts/labctl adapter up >>"$LOG" 2>&1 \
    || log "WARN: adapter up failed — run preconditions will catch it"
  # Release stranded ledger state FIRST (brief §2; Phase 9 pilot precedent):
  # reuse the runner's tested reset_live_state (release-all via documented
  # CLI + clear failed-resource marks + verify zero live).
  log "releasing stranded ledger state (reset_live_state)"
  python3 -c "
import json, sys
sys.path.insert(0, 'experiments/campaign')
import run_campaign as rc
print(json.dumps(rc.reset_live_state()))" >>"$LOG" 2>&1 \
    || log "WARN: reset_live_state failed — first run's own reset will retry"
  log "== preamble done =="
}

# ------------------------------------------------------------------- runs ---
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

# Resume: skip any cell whose run dir sealed PASSED (manifest-authoritative).
# Snapshot at start is fine — sealing happens on disk by the runner; a restart
# re-scans. Nothing lives only in this process across cells.
preamble
DONE_CELLS=$(python3 "$HERE/sealed_cells.py" 2>>"$LOG") \
  || { log "HALT: sealed-cell scan failed"; exit 1; }
log "sealed cells at start: $(printf '%s\n' "$DONE_CELLS" | grep -c . || true)"

cell_done() { printf '%s\n' "$DONE_CELLS" | grep -Fxq "$1"; }

run_cell() {  # run_cell <key> <desc> <runner args...>
  local key="$1" desc="$2"; shift 2
  if cell_done "$key"; then
    log "SKIP (sealed): $desc"
    return 0
  fi
  run_one "$desc" "$@"
}

# --- E0: baseline & repeatability (3 reps; seed 1 = A7-reproduction target)
for s in 1 2 3; do
  run_cell "e000 $s" "E0 seed=$s" --catalog EXP-P10-000 --seed "$s"
done

# --- E1: impairment-aware routing (layers a/b1/b2/d)
run_cell "e001 1" "E1" --catalog EXP-P10-001 --seed 1

# --- E2: modulation adaptation
run_cell "e002 1" "E2" --catalog EXP-P10-002 --seed 1

# --- E3 cells: reference arm at A=6 + full 4-cell grid at A=9 (CATALOG v2).
# Pilot seeds first (1001-1003; calibration record; A0 pre-approved the full
# grid — no re-ask), then the full 30-seed floor (1001-1030 x 5 arms = 150
# cells). Resume skips sealed cells — pilot cells COUNT toward the 150-cell
# total (same cell identity: seed x level x routing x spectrum); no re-runs.
E3_ARM_KEYS=(
  "6 qot_aware_k first_fit"
  "9 qot_aware_k first_fit"
  "9 qot_aware_k least_loaded"
  "9 shortest_path first_fit"
  "9 shortest_path least_loaded"
)
E3_ARM_ARGS=(
  "--level 6"
  "--level 9 --routing qot_aware_k --spectrum first_fit"
  "--level 9 --routing qot_aware_k --spectrum least_loaded"
  "--level 9 --routing shortest_path --spectrum first_fit"
  "--level 9 --routing shortest_path --spectrum least_loaded"
)
for s in 1001 1002 1003; do
  for i in 0 1 2 3 4; do
    # shellcheck disable=SC2086
    run_cell "e003 $s ${E3_ARM_KEYS[$i]}" "E3-pilot seed=$s arm=$i" \
      --catalog EXP-P10-003 --seed "$s" ${E3_ARM_ARGS[$i]}
  done
done
for s in $(seq 1001 1030); do
  for i in 0 1 2 3 4; do
    # shellcheck disable=SC2086
    run_cell "e003 $s ${E3_ARM_KEYS[$i]}" "E3-full seed=$s arm=$i" \
      --catalog EXP-P10-003 --seed "$s" ${E3_ARM_ARGS[$i]}
  done
done

# --- E4: fiber cut & restoration (5 independent physical runs)
for s in 1 2 3 4 5; do
  run_cell "e004 $s" "E4 seed=$s" --catalog EXP-P10-004 --seed "$s"
done

# --- E6: model consistency & sensitivity
run_cell "e006 1" "E6" --catalog EXP-P10-006 --seed 1

log "CAMPAIGN 1 COMPLETE — all cells sealed (see evidence/runs/)"
