#!/usr/bin/env bash
# phase8b_suite.sh — Phase 8b failure-restoration suite (TASK-A5-002, G8 part 2).
#
# ONE COMMAND, NON-ZERO ON FAILURE (phase7_suite.sh pattern):
#   bash orchestrator/tests/phase8b_suite.sh
#
# PRECONDITION: the compose stack is up (ONOS + gnpy worker). The suite
# manages the adapter ITSELF: canonical adapter for the Phase 7 acceptance
# re-run, then the phase8b artifact adapter (diamond-hosts-mn.py + A6 probe
# module) for the restoration cases. A failed precondition is never a skip.
#
# EVIDENCE: evidence/phase8b/<runstamp>/{baseline,run,restore-failed}/ +
# COMMANDS.md (regenerated). FAILED RUNS ARE PRESERVED — no wiping; every
# run gets its own runstamp directory (A6 runs 1-5 precedent).
#
# SECTIONS:
#   00-preconditions  stack + worker + ONOS (refuse otherwise)
#   01-phase7         Phase 7 suite re-run UNMODIFIED (backward-compat
#                     acceptance; also moves the orchestrator DB aside, so
#                     the phase8b cases start on a fresh ledger)
#   02-phase8b-adapter  swap in the phase8b adapter + reset marks
#   03-baseline .. 06-restore-failed
#                     driver cases: happy restoration (full sequence +
#                     probe + no-preemption), release, second service,
#                     RESTORE_FAILED clean-state demo
#   07-leak           no live reservations/services/adapter paths/signal
#   08-teardown       phase8b adapter down (bridge/veth cleanup) + canonical
#                     adapter restored for the rest of the lab
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"
EV="evidence/phase8b"
NB="http://127.0.0.1:8090/api/v1"
EMU="http://127.0.0.1:8080"
ONOS="http://127.0.0.1:8181"
AUTH="-u onos:rocks"
LABCTL="./scripts/labctl"
DRIVER="python3 orchestrator/experiments/run_restoration.py"
STACK="orchestrator/experiments/phase8b_stack.sh"
PASS=0; FAIL=0
RS="$(date -u +%Y%m%dT%H%M%SZ)"
RID1="p8b-happy-$RS"
RID2="p8b-rf-$RS"
S="$EV/$RS"
mkdir -p "$S"

log()  { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }
pass() { PASS=$((PASS+1)); printf 'PASS: %s\n' "$1"; }
fail() { FAIL=$((FAIL+1)); printf 'FAIL: %s\n' "$1"; }
capture() { # capture <file> <cmd...> — RAW stdout to <file>; transcript beside
              # it; RETURNS the command's exit code
  local f="$1"; shift
  { printf '$ %s\n' "$*"; } > "$f.transcript"
  "$@" > "$f" 2>>"$f.transcript"
  local rc=$?
  printf '[exit %d]\n' "$rc" >> "$f.transcript"
  return $rc
}

# ============================================================ 00-preconditions
log "== 00 preconditions =="
if ! curl -sf $AUTH --max-time 5 "$ONOS/onos/v1/applications" >/dev/null; then
  fail "precondition: compose stack up (ONOS REST authenticated)"
  log "run './scripts/labctl up' first — aborting"
  exit 1
fi
pass "precondition: ONOS REST authenticated"
if ! curl -sf --max-time 5 http://127.0.0.1:8077/health >/dev/null 2>&1; then
  fail "precondition: gnpy QoT worker reachable (:8077/health)"
  exit 1
fi
pass "precondition: QoT worker reachable"

# ============================================================ 01-phase7
# Backward-compat acceptance: the Phase 7 suite MUST still pass UNMODIFIED
# against the extended adapter code (route table + probe endpoint are
# additive; the canonical deployment never calls /probe).
log "== 01 phase7 acceptance (suite re-run, unmodified) =="
"$STACK" down >/dev/null 2>&1 || true   # in case a previous phase8b adapter lingers
capture "$S/01-phase7-adapter-up.log" $LABCTL adapter up
if ! curl -sf --max-time 5 "$NB/health" >/dev/null 2>&1; then
  fail "phase7: canonical adapter up"
  exit 1
fi
pass "phase7: canonical adapter up"
capture "$S/01-phase7-suite.log" bash orchestrator/tests/phase7_suite.sh
if [ "$?" -eq 0 ] && grep -q "RESULT: PASS" "$S/01-phase7-suite.log" 2>/dev/null; then
  pass "phase7: suite re-run passed (backward compatible)"
else
  fail "phase7: suite re-run — see $S/01-phase7-suite.log"
fi

# ============================================================ 02-phase8b-adapter
log "== 02 phase8b adapter (artifact swap) =="
capture "$S/02-phase8b-adapter-up.log" bash "$STACK" up
if ! curl -sf --max-time 5 "$NB/health" >/dev/null 2>&1; then
  fail "phase8b: adapter up with probe-host artifact"
  log "last logs:"; docker logs --tail 30 sdon-lab-adapter 2>&1 || true
  exit 1
fi
if ! curl -sf --max-time 10 "$NB/state" | jq -e '(.emulator.nodes | tostring) | test("H-R1")' >/dev/null 2>&1; then
  fail "phase8b: probe hosts present in topology"
else
  pass "phase8b: adapter up with probe hosts (H-R1/H-R4)"
fi
capture "$S/02-reset.log" $DRIVER --runstamp "$RS" reset
if [ "$?" -eq 0 ]; then
  pass "phase8b: reset (fresh-state guard)"
else
  fail "phase8b: reset (fresh-state guard)"; cat "$S/02-reset.log"
fi

# ============================================================ 03-baseline (happy)
log "== 03 baseline: service under test via FULL Phase 7 pipeline =="
capture "$S/03-baseline.log" $DRIVER --runstamp "$RS" baseline --request-id "$RID1"
if grep -q "^BASELINE PASS" "$S/03-baseline.log"; then
  pass "baseline: service ACTIVE + probe up (full admission pipeline)"
else
  fail "baseline: see $S/03-baseline.log"
fi

# ============================================================ 04-run (happy restoration)
log "== 04 run: fault -> detect -> restore via R3 -> probe recovery -> switch =="
capture "$S/04-run.log" $DRIVER --runstamp "$RS" run --request-id "$RID1"
if grep -q "^RUN PASS" "$S/04-run.log"; then
  pass "run: restoration sequence complete (evidence $S/run/)"
else
  fail "run: see $S/04-run.log + $S/run/"
fi
# Measurement record validity (also validated inside the driver; re-assert).
# NOTE: validate_schemas.py --file mode prints only errors (silent on
# success) — the exit code is the verdict.
if [ -f "$S/run/measurement.json" ]; then
  capture "$S/04-validator.log" python3 observability/validate_schemas.py \
    --file "$S/run/measurement.json" \
    --schema observability/measurement_schema.json
  if [ "$?" -eq 0 ]; then
    pass "run: measurement record validates against the A6 schema"
  else
    fail "run: measurement record — see $S/04-validator.log"
  fi
else
  fail "run: no measurement.json produced"
fi

# Release the happy service (frees slot 1 + the via-r3 reservations).
capture "$S/04-release.json" $LABCTL orchestrate release --request-id "$RID1"
if jq -e '.request_id' "$S/04-release.json" >/dev/null 2>&1; then
  pass "release: happy service released"
else
  fail "release: see $S/04-release.json"
fi

# ============================================================ 05-baseline (restore-failed svc)
log "== 05 baseline: second service (restore-failed case) =="
capture "$S/05-baseline.log" $DRIVER --runstamp "$RS" baseline --request-id "$RID2"
if grep -q "^BASELINE PASS" "$S/05-baseline.log"; then
  pass "baseline(2): service ACTIVE"
else
  fail "baseline(2): see $S/05-baseline.log"
fi

# ============================================================ 06-restore-failed
log "== 06 restore-failed: compound fault -> RESTORE_FAILED with clean state =="
capture "$S/06-restore-failed.log" $DRIVER --runstamp "$RS" run-restore-failed --request-id "$RID2"
if grep -q "^RESTORE-FAILED PASS" "$S/06-restore-failed.log"; then
  pass "restore-failed: RESTORE_FAILED + zero zombie reservations"
else
  fail "restore-failed: see $S/06-restore-failed.log + $S/restore-failed/"
fi

# ============================================================ 07-leak
log "== 07 leak check (pre-teardown) =="
capture "$S/07-ledger.json" python3 - <<'PYEOF'
import json, sys
sys.path.insert(0, ".")
from orchestrator import config
from orchestrator.store import Store

st = Store(config.DEFAULT_DB_PATH)
live = st.list_live_reservations()
svcs = [s for s in st.list_services() if s["state"] in ("active", "degraded")]
print(json.dumps({"live_reservations": live, "live_services": svcs}, indent=2, default=str))
sys.exit(1 if (live or svcs) else 0)
PYEOF
if [ "$?" -eq 0 ]; then pass "leak: no live reservations/services"; else fail "leak: ledger state remains — see $S/07-ledger.json"; fi
PROV=$(curl -sf --max-time 10 "$NB/state" | jq '[.paths[] | select(.state=="PROVISIONED")] | length')
if [ "$PROV" = "0" ]; then pass "leak: no PROVISIONED adapter paths"; else fail "leak: $PROV PROVISIONED adapter path(s)"; fi
MON=$(curl -sf --max-time 5 "$EMU/monitor?monitor=T-R4-monitor" | jq '.osnr | length')
if [ "$MON" = "0" ]; then pass "leak: destination monitor silent (no signal)"; else fail "leak: monitor shows $MON channel(s)"; fi

# ============================================================ 08-teardown
log "== 08 teardown =="
capture "$S/08-phase8b-down.log" bash "$STACK" down
if grep -q "down complete" "$S/08-phase8b-down.log"; then
  pass "teardown: phase8b adapter down, no lab bridges/veths/container remain"
else
  fail "teardown: see $S/08-phase8b-down.log"
fi
capture "$S/08-canonical-adapter-up.log" $LABCTL adapter up
if curl -sf --max-time 5 "$NB/health" >/dev/null 2>&1; then
  pass "teardown: canonical adapter restored for the rest of the lab"
else
  fail "teardown: canonical adapter not healthy after restore"
fi

# ============================================================ COMMANDS.md
cat > "$EV/COMMANDS.md" <<EOF
# Phase 8b evidence — reproduction commands (run stamp $RS)

Suite (one command, from the repo root; stack must be up via \`labctl up\`):

    bash orchestrator/tests/phase8b_suite.sh

Individual steps (same order the suite runs them):

    # 1. Phase 7 acceptance (suite re-runs it UNMODIFIED; canonical adapter):
    ./scripts/labctl adapter up
    bash orchestrator/tests/phase7_suite.sh

    # 2. phase8b adapter (canonical artifact + probe hosts H-R1/H-R4 + A6
    #    probe module docker-cp'd to /opt for the /api/v1/probe endpoint):
    bash orchestrator/experiments/phase8b_stack.sh up
    python3 orchestrator/experiments/run_restoration.py --runstamp $RS reset

    # 3. baseline: service under test through the FULL Phase 7 pipeline:
    python3 orchestrator/experiments/run_restoration.py --runstamp $RS baseline --request-id $RID1

    # 4. happy restoration (probe window -> type-1 cut -> detect -> recompute
    #    -> QoT via-r3 -> reserve -> provision -> verify -> probe recovery ->
    #    switch -> release failed-path reservations -> fault clear +
    #    no-preemption check):
    python3 orchestrator/experiments/run_restoration.py --runstamp $RS run --request-id $RID1

    # 5. release + second service + RESTORE_FAILED clean-state demo:
    ./scripts/labctl orchestrate release --request-id $RID1
    python3 orchestrator/experiments/run_restoration.py --runstamp $RS baseline --request-id $RID2
    python3 orchestrator/experiments/run_restoration.py --runstamp $RS run-restore-failed --request-id $RID2

    # 6. validate any measurement record:
    python3 observability/validate_schemas.py --file evidence/phase8b/$RS/run/measurement.json --schema observability/measurement_schema.json

    # 7. teardown:
    bash orchestrator/experiments/phase8b_stack.sh down
    ./scripts/labctl adapter up

Fault injection (A6's proven type-1 sequence, used by the driver):

    curl -sf "http://127.0.0.1:8080/connect?node=R2&port1=1&port2=2&channels=1&action=remove"
    curl -sf "http://127.0.0.1:8080/turn_on?node=T-R1"
    # clear (reinstall, bit-for-bit baseline):
    curl -sf "http://127.0.0.1:8080/connect?node=R2&port1=1&port2=2&channels=1"
    curl -sf "http://127.0.0.1:8080/turn_on?node=T-R1"

Evidence layout: evidence/phase8b/$RS/{baseline,run,restore-failed}/ hold
adapter/emulator dumps (before/during/after), probe raw data (per_probe),
restore results, measurement records + validator output, clean-state dumps.
Failed runs are PRESERVED (unique runstamp per suite run; nothing is wiped).
EOF

# ============================================================ summary
log "== summary: $PASS passed, $FAIL failed (run stamp $RS) =="
[ "$FAIL" -eq 0 ] || exit 1
log "PHASE 8B SUITE: ALL CHECKS PASSED"
exit 0
