#!/usr/bin/env bash
# teardown_capture.sh — Phase 7 final teardown + leak-surface evidence
# (TASK-A5-001 step: "teardown: adapter down + labctl down; leak check").
#
# Run AFTER the suite passed (stack must be up). Captures under
# evidence/phase7/13-teardown/ + the doctor baseline. Non-zero on failure.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"
EV="evidence/phase7/13-teardown"
LABCTL="./scripts/labctl"
PASS=0; FAIL=0
mkdir -p "$EV"

log()  { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }
pass() { PASS=$((PASS+1)); printf 'PASS: %s\n' "$1"; }
fail() { FAIL=$((FAIL+1)); printf 'FAIL: %s\n' "$1"; }
check() { local name="$1"; shift; if "$@" >/dev/null 2>&1; then pass "$name"; else fail "$name"; fi; }
capture() {
  local f="$1"; shift
  { printf '$ %s\n' "$*"; } > "$f.transcript"
  "$@" > "$f" 2>>"$f.transcript"
  printf '[exit %d]\n' "$?" >> "$f.transcript"
}

# Baseline qualification (task step 1): host doctor. Doctor is a PRE-UP
# preflight; with the stack already running its "port already listening"
# checks legitimately fail (the healthy stack owns those ports). Any OTHER
# failure line is a real problem.
log "== doctor baseline =="
capture "$REPO_ROOT/evidence/phase7/00-preconditions/doctor.txt" $LABCTL doctor || true
OTHER_FAILS=$(grep '^FAIL' "$REPO_ROOT/evidence/phase7/00-preconditions/doctor.txt" | grep -vc 'already listening' || true)
if [[ "$OTHER_FAILS" == "0" ]]; then
  pass "doctor: no failures beyond expected port-in-use (stack already up)"
else
  fail "doctor: $OTHER_FAILS unexpected failure line(s) — see doctor.txt"
fi

log "== adapter teardown =="
capture "$EV/adapter-down.txt" $LABCTL adapter down
capture "$EV/leak-surface-adapter.txt" $LABCTL adapter leaks
check "leak: no adapter container" bash -c "! docker ps -a --format '{{.Names}}' | grep -q '^sdon-lab-adapter$'"
check "leak: no lab OVS bridges" bash -c "! sudo -n ovs-vsctl --no-heading list-br 2>/dev/null | grep -qE '^(R[1-4]|T-R[1-4])$'"

log "== full stack teardown =="
capture "$EV/labctl-down.txt" $LABCTL down
capture "$EV/containers-after.txt" docker ps -a --format '{{.Names}} {{.Status}}'
capture "$EV/leak-surface-final.txt" bash -c "sudo -n ovs-vsctl --no-heading list-br 2>/dev/null; true"
check "teardown: compose stack gone" bash -c "! docker ps --format '{{.Names}}' | grep -q '^sdon-lab-'"
check "teardown: no lab OVS bridges" bash -c "! sudo -n ovs-vsctl --no-heading list-br 2>/dev/null | grep -qE '^(R[1-4]|T-R[1-4])$'"
check "teardown: no lab veths" bash -c "[[ \"\$(ip -o link show type veth 2>/dev/null | grep -Ec '[ ](R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)' || true)\" == 0 ]]"

{
  printf 'PHASE 7 TEARDOWN — %s\n' "$(date -u +%FT%TZ)"
  printf 'PASS: %d\nFAIL: %d\n' "$PASS" "$FAIL"
  if (( FAIL == 0 )); then printf 'RESULT: PASS\n'; else printf 'RESULT: FAIL\n'; fi
} | tee "$EV/SUMMARY.txt"
(( FAIL == 0 )) || exit 1
exit 0
