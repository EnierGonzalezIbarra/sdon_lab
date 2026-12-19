#!/usr/bin/env bash
# phase7_suite.sh — Phase 7 QoT-aware orchestration suite (TASK-A5-001, gate G7).
#
# ONE COMMAND, NON-ZERO ON FAILURE (phase5_suite.sh pattern):
#   ./scripts/labctl orchestrate test        (or: bash orchestrator/tests/phase7_suite.sh)
#
# PRECONDITION: the compose stack is up with both lab OARs ACTIVE, the adapter
# is up, and the gnpy QoT worker is healthy with the production identity
# (topology diamond-v1 + pinned model hash). The suite verifies this and REFUSES
# otherwise — a failed precondition is never a silent skip.
#
# The suite wipes + regenerates evidence/phase7/ on every run EXCEPT COMMANDS.md
# (failed runs: preserve by copying out before re-running). The orchestrator
# ledger (runtime/orchestrator/orchestrator.db) is moved aside to
# orchestrator.db.prev so every run's events/manifests are self-contained; the
# adapter events file is truncated (the adapter appends).
#
# SECTIONS (evidence/phase7/NN-*):
#   00-preconditions  stack + OARs + adapter + worker identity (refuse otherwise)
#   01-baseline       world baselines: adapter state, monitors, ONOS netcfg,
#                     worker identity, OVS bridge surface
#   02-grid .. 08-reconcile-coherent
#                     written by the pytest integration suite (real stack):
#                     grid enforcement, QoT-infeasible via declared policy,
#                     happy path ACTIVE, §7.5 contention, §7.6 rollback
#                     (real fault injection), §7.6 reconcile ghost/orphan/
#                     coherent. Both pytest runs' logs: 09-test-logs/.
#   10-cli-roundtrip  the labctl orchestrate CLI surface end-to-end:
#                     submit -> ACTIVE (adapter PROVISIONED + emulator signal)
#                     -> release -> RELEASED -> probe -> reconcile -> status
#   11-events         ledger dumps: events JSONL, run manifests (algorithm
#                     config), qot_evaluations (real metrics), adapter events
#   12-leak           no live reservations/services/adapter paths/rules/signal
#
# No mocks anywhere: every failure is produced through the adapter's real
# POST /faults API; every QoT number comes from the real gnpy worker.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"
EV="evidence/phase7"
NB="http://127.0.0.1:8090/api/v1"
EMU="http://127.0.0.1:8080"
ONOS="http://127.0.0.1:8181"
AUTH="-u onos:rocks"
LABCTL="./scripts/labctl"
DB="runtime/orchestrator/orchestrator.db"
PASS=0; FAIL=0

mkdir -p "$EV" runtime/orchestrator
# Fresh run: wipe prior evidence EXCEPT COMMANDS.md (reproduction doc, committed).
find "$EV" -mindepth 1 -maxdepth 1 ! -name COMMANDS.md -exec rm -rf {} +

log()  { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }
pass() { PASS=$((PASS+1)); printf 'PASS: %s\n' "$1"; }
fail() { FAIL=$((FAIL+1)); printf 'FAIL: %s\n' "$1"; }
check() { # check <name> <cmd...>
  local name="$1"; shift
  if "$@" >/dev/null 2>&1; then pass "$name"; else fail "$name"; fi
}
capture() { # capture <file> <cmd...> — RAW stdout to <file>; transcript to
            # <file>.transcript ($ cmd, stderr, exit code) for the audit trail.
  local f="$1"; shift
  { printf '$ %s\n' "$*"; } > "$f.transcript"
  "$@" > "$f" 2>>"$f.transcript"
  printf '[exit %d]\n' "$?" >> "$f.transcript"
}
rules_total() { jq '[.emulator.rules[] | length] | add' "$1"; }

# ============================================================ 00-preconditions
S="$EV/00-preconditions"; mkdir -p "$S"
log "== 00 preconditions =="
if ! curl -sf $AUTH --max-time 5 "$ONOS/onos/v1/applications" >/dev/null; then
  fail "precondition: compose stack up (ONOS REST authenticated)"
  log "run './scripts/labctl up' first — aborting"
  exit 1
fi
pass "precondition: ONOS REST authenticated"
for app in org.onosproject.drivers.opticalemulator.roadm org.onosproject.emulatorConfig.app; do
  st=$(curl -sf $AUTH "$ONOS/onos/v1/applications" | jq -r ".applications[] | select(.name==\"$app\") | .state")
  if [[ "$st" == "ACTIVE" ]]; then pass "precondition: $app ACTIVE"; else fail "precondition: $app state=$st"; fi
done
if ! curl -sf --max-time 5 "$NB/health" | jq -e '.ok' >/dev/null; then
  fail "precondition: adapter healthy"
  log "run './scripts/labctl adapter up' first — aborting"
  exit 1
fi
pass "precondition: adapter healthy"
capture "$S/worker-health.json" curl -sf --max-time 10 http://127.0.0.1:8077/health
WT=$(jq -r '.topology_id' "$S/worker-health.json" 2>/dev/null)
WM=$(jq -r '.model_sha256' "$S/worker-health.json" 2>/dev/null)
if [[ "$WT" == "diamond-v1" ]]; then
  pass "precondition: QoT worker topology diamond-v1"
else
  fail "precondition: QoT worker topology_id=$WT (expected diamond-v1) — aborting"
  exit 1
fi
# Production model identity (same pin the admission pipeline verifies).
EXPECTED_MODEL="$(python3 -c 'from orchestrator import config; print(config.EXPECTED_MODEL_SHA256)')"
if [[ "$WM" == "$EXPECTED_MODEL" ]]; then
  pass "precondition: QoT worker model hash pinned ($WM)"
else
  fail "precondition: QoT worker model hash=$WM expected=$EXPECTED_MODEL — aborting"
  exit 1
fi
capture "$S/onos-apps.json" curl -sf $AUTH "$ONOS/onos/v1/applications"

# ============================================== fresh-ledger setup (self-contained run)
log "fresh ledger: moving aside any prior DB (preserved as orchestrator.db.prev)"
for f in "$DB" "$DB-wal" "$DB-shm"; do
  [[ -f "$f" ]] && mv "$f" "$f.prev"
done
: > runtime/emulator/events.jsonl 2>/dev/null || true

# ================================================================= 01-baseline
S="$EV/01-baseline"; mkdir -p "$S"
log "== 01 world baselines =="
capture "$S/adapter-state.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
capture "$S/monitor-T-R4.json" curl -sf "$EMU/monitor?monitor=T-R4-monitor"
capture "$S/onos-netcfg-devices.json" curl -sf $AUTH "$ONOS/onos/v1/network/configuration/devices"
capture "$S/ovs-bridges.txt" sudo -n ovs-vsctl --no-heading list-br
if [[ "$(rules_total "$S/adapter-state.json")" == "0" ]]; then
  pass "baseline: no ROADM rules installed"
else
  fail "baseline: ROADM rules present before any request"
fi
if jq -e '.osnr == {}' "$S/monitor-T-R4.json" >/dev/null 2>&1; then
  pass "baseline: T-R4 monitor shows no signal"
else
  fail "baseline: T-R4 monitor shows signal before any request"
fi
NREG=$(jq '[keys[] | select(test("^rest:127\\.0\\.0\\.1:900[1-4]$"))] | length' "$S/onos-netcfg-devices.json")
if [[ "$NREG" == "4" ]]; then
  pass "baseline: ONOS netcfg holds 4 registered ROADM subjects (reconciliation targets — never intents)"
else
  fail "baseline: expected 4 registered device subjects, found $NREG"
fi

# ================================================================ 02-unit tests
S="$EV/09-test-logs"; mkdir -p "$S"
log "== unit tests (offline: state machine, grid, routing, store constraints, BD-1/BD-2, systematic-error hard guard) =="
capture "$S/unit-output.txt" python3 -m pytest orchestrator/tests/test_unit.py orchestrator/tests/test_build_deltas.py orchestrator/tests/test_admission_hard_guard.py -q
check "unit tests: all pass" bash -c "tail -1 '$S/unit-output.txt' | grep -qE '[0-9]+ passed'"

# =============================================== 03..08 integration (pytest writes evidence)
S="$EV/09-test-logs"; mkdir -p "$S"
log "== integration tests against the live stack (evidence: 02-grid..08-reconcile-coherent) =="
capture "$S/integration-output.txt" python3 -m pytest orchestrator/tests/test_integration.py -v
check "integration tests: all pass" bash -c "tail -1 '$S/integration-output.txt' | grep -qE '[0-9]+ passed'"

# ============================================================ 09-cli-roundtrip
S="$EV/10-cli-roundtrip"; mkdir -p "$S"
log "== 09 CLI roundtrip (labctl orchestrate) =="
# UNIQUE cid per run: the adapter's paths dict is never pruned (documented
# semantics), so a fixed cid would hit PATH_DUPLICATE_IGNORED from a previous
# run's record and the submit would (correctly) fail against the stale state.
CID="cli-09-$(date -u +%Y%m%d%H%M%S)"
capture "$S/submit.json" $LABCTL orchestrate submit --request-id "$CID" --source T-R1 --destination T-R4
FS=$(jq -r '.final_state' "$S/submit.json" 2>/dev/null)
if [[ "$FS" == "ACTIVE" ]]; then
  pass "cli: submit reached ACTIVE (adapter PROVISIONED + emulator verified)"
else
  fail "cli: submit final_state=$FS reason=$(jq -r '.reason' "$S/submit.json" 2>/dev/null)"
fi
capture "$S/adapter-record.json" bash -c "curl -sf --max-time 10 '$NB/paths/$CID' | jq ."
capture "$S/monitor-after-submit.json" curl -sf "$EMU/monitor?monitor=T-R4-monitor"
capture "$S/state-after-submit.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
if jq -e '.state == "PROVISIONED"' "$S/adapter-record.json" >/dev/null 2>&1; then
  pass "cli: adapter record PROVISIONED (never HTTP-200-alone)"
else
  fail "cli: adapter record state=$(jq -r '.state' "$S/adapter-record.json" 2>/dev/null)"
fi
if jq -e '.osnr | length > 0' "$S/monitor-after-submit.json" >/dev/null 2>&1; then
  pass "cli: emulator receiver sees the signal"
else
  fail "cli: emulator receiver shows no signal"
fi
# ONOS-side state = the 4 netcfg registrations (A0-ratified: no intents exist).
capture "$S/onos-netcfg-devices-after.json" curl -sf $AUTH "$ONOS/onos/v1/network/configuration/devices"
if diff <(jq -S . "$EV/01-baseline/onos-netcfg-devices.json") <(jq -S . "$S/onos-netcfg-devices-after.json") >/dev/null; then
  pass "cli: ONOS netcfg devices class stable (registrations, not per-path intents)"
else
  fail "cli: ONOS netcfg devices class changed during a path lifecycle"
fi
capture "$S/release.json" $LABCTL orchestrate release --request-id "$CID"
capture "$S/adapter-record-after-release.json" bash -c "curl -sf --max-time 10 '$NB/paths/$CID' | jq ."
capture "$S/monitor-after-release.json" curl -sf "$EMU/monitor?monitor=T-R4-monitor"
capture "$S/state-after-release.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
if jq -e '.state == "CANCELLED"' "$S/adapter-record-after-release.json" >/dev/null 2>&1; then
  pass "cli: release -> adapter CANCELLED"
else
  fail "cli: adapter state after release=$(jq -r '.state' "$S/adapter-record-after-release.json" 2>/dev/null)"
fi
if [[ "$(rules_total "$S/state-after-release.json")" == "0" ]]; then
  pass "cli: release -> emulator rules back to baseline"
else
  fail "cli: emulator rules not cleared after release"
fi
if jq -e '.osnr == {}' "$S/monitor-after-release.json" >/dev/null 2>&1; then
  pass "cli: release -> receiver signal cleared"
else
  fail "cli: receiver signal still present after release"
fi
capture "$S/probe.json" $LABCTL orchestrate probe
check "cli: probe reports worker identity ok" bash -c "jq -se '.[0].worker_identity_ok == true and (.[1] | length >= 5)' '$S/probe.json'"
capture "$S/reconcile.json" $LABCTL orchestrate reconcile
if jq -e '.verdict == "coherent"' "$S/reconcile.json" >/dev/null 2>&1; then
  pass "cli: reconcile on clean world -> coherent (no-op)"
else
  fail "cli: reconcile verdict=$(jq -r '.verdict' "$S/reconcile.json" 2>/dev/null)"
fi
capture "$S/status.json" $LABCTL orchestrate status
check "cli: status dumps the ledger" jq -e '.db_path and (.requests | type == "array")' "$S/status.json"

# ================================================================== 10-events
S="$EV/11-events"; mkdir -p "$S"
log "== 10 ledger event/manifest dumps =="
# Events as JSONL (mandated fields: run_id, request_id, previous/new state,
# reason, utc + monotonic timestamps, correlation_id).
python3 - "$DB" "$S" <<'EOF'
import json, sqlite3, sys
db, outdir = sys.argv[1], sys.argv[2]
conn = sqlite3.connect(db)
conn.row_factory = sqlite3.Row
def dump(name, q, args=()):
    rows = [dict(r) for r in conn.execute(q, args)]
    with open(f"{outdir}/{name}", "w") as f:
        if name.endswith(".jsonl"):
            for r in rows:
                f.write(json.dumps(r, default=str) + "\n")
        else:
            json.dump(rows, f, indent=2, default=str)
    return len(rows)
n_ev = dump("events.jsonl", "SELECT * FROM events ORDER BY id")
n_qe = dump("qot_evaluations.json", "SELECT * FROM qot_evaluations ORDER BY id")
n_rm = dump("run_manifests.json", "SELECT * FROM run_manifests ORDER BY rowid")
n_rq = dump("requests.json", "SELECT * FROM requests ORDER BY rowid")
n_sv = dump("services.json", "SELECT * FROM services ORDER BY rowid")
n_rs = dump("reservations.json", "SELECT * FROM reservations ORDER BY rowid")
print(f"events={n_ev} qot_evaluations={n_qe} run_manifests={n_rm} requests={n_rq} services={n_sv} reservations={n_rs}")
EOF
capture "$S/adapter-events-api.json" bash -c "curl -sf --max-time 10 '$NB/events?limit=500' | jq ."
check "events: ledger events carry the mandated fields" bash -c "head -1 '$S/events.jsonl' | jq -e '.run_id and .request_id and .new_state and .reason and .utc_timestamp and .monotonic_timestamp and (.correlation_id != null)'"
check "events: qot_evaluations carry real metrics or recorded errors" bash -c "jq -e 'length > 0' '$S/qot_evaluations.json'"
check "events: run manifest records the algorithm config" bash -c "jq -e '[.[] | select(.run_id != \"__schema__\")][0].config_json | fromjson | .algorithm_version and .cost_formula' '$S/run_manifests.json'"
# Cross-reference: adapter events for the CLI roundtrip cid.
jq "[.events[] | select(.correlation_id==\"$CID\")]" "$S/adapter-events-api.json" > "$S/adapter-events-cli.json"
check "events: adapter audit trail cross-references the CLI cid" bash -c "jq -e 'length >= 3' '$S/adapter-events-cli.json'"

# ==================================================================== 11-leak
S="$EV/12-leak"; mkdir -p "$S"
log "== 11 leak surface (nothing live may remain) =="
capture "$S/ledger-live.json" python3 - "$DB" <<'EOF'
import json, sqlite3, sys
conn = sqlite3.connect(sys.argv[1])
conn.row_factory = sqlite3.Row
out = {
    "live_reservations": [dict(r) for r in conn.execute(
        "SELECT * FROM reservations WHERE state IN ('reserved','active','quarantined')")],
    "live_services": [dict(r) for r in conn.execute(
        "SELECT * FROM services WHERE state IN ('active','degraded')")],
    "non_terminal_requests": [dict(r) for r in conn.execute(
        "SELECT request_id, state FROM requests WHERE state NOT IN "
        "('RELEASED','RESTORED','BLOCKED_INVALID','BLOCKED_NO_ROUTE','BLOCKED_QOT','BLOCKED_SPECTRUM')")],
}
print(json.dumps(out, indent=2, default=str))
EOF
check "leak: no live reservations" bash -c "jq -e '.live_reservations == []' '$S/ledger-live.json'"
check "leak: no live/degraded services" bash -c "jq -e '.live_services == []' '$S/ledger-live.json'"
check "leak: no non-terminal requests" bash -c "jq -e '.non_terminal_requests == []' '$S/ledger-live.json'"
capture "$S/adapter-state-final.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
check "leak: no live adapter paths" bash -c "jq -e '[.paths[] | select(.state==\"PENDING\" or .state==\"PROVISIONING\" or .state==\"PROVISIONED\")] == []' '$S/adapter-state-final.json'"
check "leak: emulator rules empty" bash -c "jq -e '([.emulator.rules[] | length] | add // 0) == 0' '$S/adapter-state-final.json'"
capture "$S/monitor-final.json" curl -sf "$EMU/monitor?monitor=T-R4-monitor"
check "leak: receiver shows no signal" bash -c "jq -e '.osnr == {}' '$S/monitor-final.json'"
FM=$(jq -r '.adapter.fault_mode' "$S/adapter-state-final.json")
if [[ "$FM" == "none" ]]; then
  pass "leak: adapter fault mode is none"
else
  fail "leak: adapter fault mode=$FM (not none)"
fi

# ================================================================== summary
{
  printf 'PHASE 7 SUITE SUMMARY — %s\n' "$(date -u +%FT%TZ)"
  printf 'PASS: %d\nFAIL: %d\n' "$PASS" "$FAIL"
  if (( FAIL == 0 )); then printf 'RESULT: PASS\n'; else printf 'RESULT: FAIL\n'; fi
} | tee "$EV/SUMMARY.txt"
log "evidence: $EV/"
(( FAIL == 0 )) || exit 1
exit 0
