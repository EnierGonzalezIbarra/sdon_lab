#!/usr/bin/env bash
# phase5_suite.sh — Phase 5 integration + robustness suite (TASK-A3-002, gate G5).
#
# ONE COMMAND, NON-ZERO ON FAILURE (smoke.sh pattern):
#   ./scripts/labctl adapter test        (or: ./adapters/onos/phase5_suite.sh)
#
# PRECONDITION: the compose stack is up with both lab OARs ACTIVE
#   (`./scripts/labctl up`; `labctl doctor` PASS). The suite verifies this and
#   refuses otherwise. It wipes + regenerates evidence/phase5/ on every run
#   (failed runs: preserve by copying out before re-running — the suite itself
#   never hides a failure).
#
# SECTIONS (evidence/phase5/NN-*):
#   00-preconditions  stack + OARs ACTIVE (refuse otherwise)
#   01-baseline       adapter up; baseline dumps; device-registration observation
#   02-app-inventory  ALL app ids/states + Karaf CLI surface (REST AND CLI)
#   03-integration    path request -> PROVISIONED; emulator AND ONOS verified
#   04-idempotent     same request twice -> no duplicate state
#   05-cancel         cancel -> emulator cleared + ONOS record consistent
#   06-timeout        blackhole fault -> bounded FAILED + clean rollback
#                     (+ mid_fail variant: partial state rolled back)
#   07-southbound     emulator REST refused -> clean failure + rollback
#   08-restart        ONOS container restart -> adapter reconciles (runbook §9)
#   09-events         audit trail copy (JSON lines: ts + cid + reason)
#   10-leak           adapter down -> no bridges/container/veths remain
#   11-teardown       labctl down -> stack gone; final leak surface
#
# Upstream-bug workarounds exercised here (encoded in lab_adapter.py, not
# rediscovered): REST /rules 500 (in-process switch_table reads), mirror-rule
# sweep on release, amp name mapping, /setgain dead code (in-process gain).
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"
COMPOSE="docker compose"
EV="evidence/phase5"
NB="http://127.0.0.1:8090/api/v1"
EMU="http://127.0.0.1:8080"
ONOS="http://127.0.0.1:8181"
AUTH="-u onos:rocks"
LABCTL="./scripts/labctl"
PASS=0; FAIL=0
ONOS_CID="$($COMPOSE ps -q onos 2>/dev/null)"

mkdir -p "$EV"
# Fresh run: wipe prior evidence (documented above) EXCEPT COMMANDS.md (the
# reproduction doc, committed) + truncate the events file so each run's audit
# trail is self-contained (the adapter appends). The suite never hides a
# failure — copy anything out before re-running.
find "$EV" -mindepth 1 -maxdepth 1 ! -name COMMANDS.md -exec rm -rf {} +
: > runtime/emulator/events.jsonl 2>/dev/null || true

log()  { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }
pass() { PASS=$((PASS+1)); printf 'PASS: %s\n' "$1"; }
fail() { FAIL=$((FAIL+1)); printf 'FAIL: %s\n' "$1"; }
check() { # check <name> <cmd...>
  local name="$1"; shift
  if "$@" >/dev/null 2>&1; then pass "$name"; else fail "$name"; fi
}
capture() { # capture <file> <cmd...> — RAW stdout to <file> (machine-readable:
             # jq-parseable JSON, diff-able text); transcript ($ cmd, stderr,
             # exit code) to <file>.transcript for the audit trail.
  local f="$1"; shift
  { printf '$ %s\n' "$*"; } > "$f.transcript"
  "$@" > "$f" 2>>"$f.transcript"
  printf '[exit %d]\n' "$?" >> "$f.transcript"
}
jqget() { curl -sf --max-time 10 "$@"; }
wait_state() { # wait_state <cid> <expected-state> <timeout_s>
  local cid="$1" want="$2" tmo="$3" i rec st
  for ((i=0; i<tmo; i+=2)); do
    rec=$(curl -sf --max-time 5 "$NB/paths/$cid" 2>/dev/null) || { sleep 2; continue; }
    st=$(printf '%s' "$rec" | jq -r '.state')
    if [[ "$st" == "$want" ]]; then printf '%s' "$rec"; return 0; fi
    case "$st" in FAILED|CANCELLED) [[ "$want" == "$st" ]] && { printf '%s' "$rec"; return 0; } ;; esac
    sleep 2
  done
  printf '%s' "${rec:-'{\"error\":\"no response\"}'}"
  return 1
}
rules_of() { jq -S '.emulator.rules' "$1"; }

# ============================================================ 00-preconditions
S="$EV/00-preconditions"; mkdir -p "$S"
log "== 00 preconditions =="
capture "$S/onos-apps.txt" curl -sf $AUTH "$ONOS/onos/v1/applications"
if [[ -z "$ONOS_CID" ]] || ! curl -sf $AUTH --max-time 5 "$ONOS/onos/v1/applications" >/dev/null; then
  fail "precondition: compose stack up (ONOS REST authenticated)"
  log "run './scripts/labctl up' first — aborting"
  exit 1
fi
pass "precondition: ONOS REST authenticated"
for app in org.onosproject.drivers.opticalemulator.roadm org.onosproject.emulatorConfig.app; do
  st=$(curl -sf $AUTH "$ONOS/onos/v1/applications" | jq -r ".applications[] | select(.name==\"$app\") | .state")
  if [[ "$st" == "ACTIVE" ]]; then pass "precondition: $app ACTIVE"; else fail "precondition: $app state=$st"; fi
done
sudo -n ovs-vsctl show >/dev/null 2>&1 && pass "precondition: host OVS reachable" \
  || { fail "precondition: host OVS unreachable"; exit 1; }
capture "$S/ovs-bridges-baseline.txt" sudo -n ovs-vsctl --no-heading list-br
# Brief step 1: ONOS version/build metadata (digest-pinned image identity).
{
  echo "# ONOS version/build metadata (captured by suite section 00)"
  echo; echo "## Pinned image reference (.env):"
  grep '^ONOS_IMAGE' .env
  echo; echo "## Resolved image identity:"
  IMG=$(docker compose images -q onos 2>/dev/null | head -1)
  docker image inspect "$IMG" --format 'Id: {{.Id}}{{range .RepoDigests}} RepoDigest: {{.}}{{end}}' 2>/dev/null || echo "(image inspect failed)"
  echo; echo "## Bundle-level proof: see 02-app-inventory/karaf-bundles.txt (org.onosproject.* 2.7.0)"
} > "$S/onos-version-metadata.txt" 2>&1

# ================================================================ 01-baseline
S="$EV/01-baseline"; mkdir -p "$S"
log "== 01 adapter baseline =="
$LABCTL adapter down >/dev/null 2>&1 || true   # fresh container = current code
capture "$S/adapter-up.txt" $LABCTL adapter up
check "adapter up (health + emulator REST)" test "$(curl -sf --max-time 5 "$NB/health" | jq -r .ok)" = true
capture "$S/state-baseline.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
# Wait for the device-registration observation (recorded as-is, whatever the
# restsb experiment yields).
i=0
while ! grep -q DEVICE_OBSERVATION runtime/emulator/events.jsonl 2>/dev/null && ((i<120)); do
  sleep 2; i=$((i+2))
done
check "device registration observed (bounded wait)" grep -q DEVICE_OBSERVATION runtime/emulator/events.jsonl
capture "$S/onos-devices-after-registration.json" curl -sf $AUTH "$ONOS/onos/v1/devices"
capture "$S/onos-netcfg-baseline.json" curl -sf $AUTH "$ONOS/onos/v1/network/configuration"
capture "$S/emu-nodes.json" curl -sf "$EMU/nodes"
capture "$S/emu-links.json" curl -sf "$EMU/links"
capture "$S/monitor-T-R4-baseline.json" curl -sf "$EMU/monitor?monitor=T-R4-monitor"
# Baseline assertions: no cross-connects, no signal.
if [[ "$(rules_of "$S/state-baseline.json" | jq '[.[] | length] | add')" == "0" ]]; then
  pass "baseline: no ROADM rules installed"
else
  fail "baseline: ROADM rules present before any request"
fi
if [[ "$(jq '.osnr | length' "$S/monitor-T-R4-baseline.json")" == "0" ]]; then
  pass "baseline: T-R4 monitor shows no signal"
else
  fail "baseline: T-R4 monitor shows signal before any request"
fi

# =========================================================== 02-app-inventory
S="$EV/02-app-inventory"; mkdir -p "$S"
log "== 02 app inventory + CLI surface =="
capture "$S/apps-full.json" curl -sf $AUTH "$ONOS/onos/v1/applications"
jq -r '.applications[] | "\(.name)\t\(.state)\t\(.version // "-")"' "$S/apps-full.json" > "$S/apps-table.tsv"
capture "$S/karaf-bundles.txt" $LABCTL adapter cli "bundle:list"
capture "$S/karaf-oe-config-show-nodes.txt" $LABCTL adapter cli "oe-config show-nodes"
capture "$S/karaf-oe-config-show-links.txt" $LABCTL adapter cli "oe-config show-links"
capture "$S/karaf-oe-config-show-ports-T-R1.txt" $LABCTL adapter cli "oe-config show-ports T-R1"
capture "$S/karaf-help-optical.txt" bash -c "$LABCTL adapter cli 'help' | grep -iE 'optical|emulator|device|oe-config' || true"
# CLI registration surface: oe-config reads the EMULATOR side from inside ONOS
# (proves the shared-netns REST path ONOS<->emulator); ONOS-side device state
# is the REST surface above (documented gap: no native ONOS device CLI at 2.7).
check "CLI: oe-config show-nodes lists diamond nodes" grep -qE 'R1.*R2.*R3.*R4|T-R1' "$S/karaf-oe-config-show-nodes.txt"
check "CLI: bundle:list shows lab OARs" grep -qi 'emulator' "$S/karaf-bundles.txt"

# =============================================================== 03-integration
S="$EV/03-integration"; mkdir -p "$S"
log "== 03 integration: T-R1 -> T-R4 slot 1 =="
CID="int-03"
capture "$S/request.json" bash -c "curl -sf --max-time 10 -X POST -H 'Content-Type: application/json' -d '{\"correlation_id\":\"$CID\",\"source\":\"T-R1\",\"destination\":\"T-R4\",\"slot\":1}' '$NB/paths'"
REC=$(wait_state "$CID" PROVISIONED 180); rc=$?
printf '%s\n' "$REC" | jq . > "$S/record-final.json" 2>/dev/null || printf '%s\n' "$REC" > "$S/record-final.json"
if (( rc == 0 )); then pass "integration: reached PROVISIONED"; else fail "integration: did not reach PROVISIONED (state: $(printf '%s' "$REC" | jq -r '.state' 2>/dev/null))"; fi
capture "$S/state-after.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
capture "$S/events.json" bash -c "curl -sf --max-time 10 '$NB/events?limit=100' | jq ."
# Emulator-level verification (NOT HTTP-200-based):
if curl -sf --max-time 5 "$EMU/monitor?monitor=T-R4-monitor" | jq -e '.osnr | length > 0' >/dev/null; then
  pass "integration: emulator receiver sees the signal (REST /monitor)"
else
  fail "integration: emulator receiver shows no signal"
fi
capture "$S/monitor-T-R4-after.json" curl -sf "$EMU/monitor?monitor=T-R4-monitor"
RULES_R=$(rules_of "$S/state-after.json" | jq -S '{R1: .R1, R2: .R2, R4: .R4}')
if [[ "$(printf '%s' "$RULES_R" | jq '[.[] | length] | add')" != "0" ]]; then
  pass "integration: ROADM cross-connect rules installed (in-process switch_table; REST /rules 500 workaround)"
else
  fail "integration: no ROADM rules after provisioning"
fi
# Document the upstream bug at runtime (evidence the workaround is needed):
capture "$S/rules-rest-500.txt" curl -s -o /dev/null -w 'HTTP %{http_code}\n' "$EMU/rules?node=R1"
# ONOS-side verification: the adapter's ONOS-native state = the 4 ROADM device
# registrations in ONOS's netcfg "devices" class (custom subject classes are
# impossible on 2.7.0 via REST — ADR-001 amendment A4). Read back via ONOS REST;
# also the canonical snapshot later sections diff against (no zombie state).
capture "$S/onos-device-configs.json" curl -sf $AUTH "$ONOS/onos/v1/network/configuration/devices"
NREG=$(jq '[keys[] | select(test("^rest:127\\.0\\.0\\.1:900[1-4]$"))] | length' "$S/onos-device-configs.json")
if [[ "$NREG" == "4" ]]; then
  pass "integration: ONOS netcfg devices class holds all 4 registered ROADM subjects (ONOS REST readback)"
else
  fail "integration: expected 4 registered device subjects, found $NREG"
fi
capture "$S/apps-after.json" curl -sf $AUTH "$ONOS/onos/v1/applications"

# ================================================================= 04-idempotent
S="$EV/04-idempotent"; mkdir -p "$S"
log "== 04 idempotent re-submission =="
# NOTE: JSON body and HTTP code captured separately (-w would pollute the JSON).
curl -s --max-time 10 -o "$S/request-dup.json" -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -d "{\"correlation_id\":\"$CID\",\"source\":\"T-R1\",\"destination\":\"T-R4\",\"slot\":1}" "$NB/paths" > "$S/request-dup.http"
if jq -e '.duplicate == true' "$S/request-dup.json" >/dev/null 2>&1 && [[ "$(cat "$S/request-dup.http")" == "200" ]]; then
  pass "idempotent: duplicate request recognised (HTTP 200, no new state)"
else
  fail "idempotent: duplicate not recognised (http=$(cat "$S/request-dup.http" 2>/dev/null))"
fi
capture "$S/state-after-dup.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
if diff <(rules_of "$EV/03-integration/state-after.json") <(rules_of "$S/state-after-dup.json") >/dev/null; then
  pass "idempotent: emulator rules unchanged"
else
  fail "idempotent: emulator rules changed on re-submission"
fi
NPROV_BEFORE=$(grep -c 'PATH_PROVISIONING' "$EV/03-integration/events.json" 2>/dev/null || echo 0)
capture "$S/events-after-dup.json" bash -c "curl -sf --max-time 10 '$NB/events?limit=100' | jq ."
NPROV_AFTER=$(jq '[.events[] | select(.event=="PATH_PROVISIONING")] | length' "$S/events-after-dup.json")
if [[ "$NPROV_AFTER" == "$NPROV_BEFORE" ]]; then
  pass "idempotent: no duplicate provisioning cycle"
else
  fail "idempotent: provisioning re-ran ($NPROV_BEFORE -> $NPROV_AFTER)"
fi

# ================================================================== 05-cancel
S="$EV/05-cancel"; mkdir -p "$S"
log "== 05 cancellation =="
capture "$S/cancel-response.json" bash -c "curl -sf --max-time 15 -X DELETE '$NB/paths/$CID'"
if jq -e '.state == "CANCELLED"' "$S/cancel-response.json" >/dev/null 2>&1; then
  pass "cancel: CANCELLED"
else
  fail "cancel: unexpected response"
fi
capture "$S/state-after-cancel.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
if diff <(rules_of "$EV/01-baseline/state-baseline.json") <(rules_of "$S/state-after-cancel.json") >/dev/null; then
  pass "cancel: emulator rules back to baseline (diff clean)"
else
  fail "cancel: emulator rules differ from baseline"
fi
capture "$S/monitor-T-R4-after-cancel.json" curl -sf "$EMU/monitor?monitor=T-R4-monitor"
if jq -e '.osnr == {}' "$S/monitor-T-R4-after-cancel.json" >/dev/null 2>&1; then
  pass "cancel: receiver signal cleared"
else
  fail "cancel: receiver signal still present"
fi
capture "$S/onos-devices-after-cancel.json" curl -sf $AUTH "$ONOS/onos/v1/network/configuration/devices"
if diff <(jq -S . "$EV/03-integration/onos-device-configs.json") <(jq -S . "$S/onos-devices-after-cancel.json") >/dev/null; then
  pass "cancel: no zombie ONOS state (netcfg devices class unchanged)"
else
  fail "cancel: ONOS devices class changed after cancel"
fi

# ================================================================== 06-timeout
S="$EV/06-timeout"; mkdir -p "$S"
log "== 06 timeout (blackhole fault) + mid-provision failure =="
capture "$S/fault-on.json" bash -c "curl -sf --max-time 10 -X POST -H 'Content-Type: application/json' -d '{\"mode\":\"timeout\"}' '$NB/faults'"
T0=$(date +%s)
# NOTE: JSON body and HTTP code captured separately (-w would pollute the JSON).
curl -s --max-time 10 -o "$S/request.json" -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -d "{\"correlation_id\":\"to-06\",\"source\":\"T-R1\",\"destination\":\"T-R4\",\"slot\":1}" "$NB/paths" > "$S/request.http"
REC=$(wait_state "to-06" FAILED 90); rc=$?
T1=$(date +%s); ELAPSED=$((T1-T0))
printf '%s\n' "$REC" | jq . > "$S/record-final.json" 2>/dev/null || printf '%s\n' "$REC" > "$S/record-final.json"
if (( rc == 0 )) && [[ "$ELAPSED" -lt 80 ]]; then
  pass "timeout: FAILED within bounded wait (${ELAPSED}s)"
else
  fail "timeout: no bounded FAILED (rc=$rc elapsed=${ELAPSED}s)"
fi
if jq -e '.rollback' "$S/record-final.json" >/dev/null 2>&1; then
  pass "timeout: rollback steps recorded"
else
  fail "timeout: no rollback record"
fi
# fault-off BEFORE the state capture: with the blackhole fault active, /state
# itself needs ~30s (state_dump probes the emulated REST); after fault-off it
# is fast and the emulator state is exactly what rollback left.
capture "$S/fault-off.json" bash -c "curl -sf --max-time 10 -X POST -H 'Content-Type: application/json' -d '{\"mode\":\"none\"}' '$NB/faults'"
capture "$S/state-after.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
if diff <(rules_of "$EV/01-baseline/state-baseline.json") <(rules_of "$S/state-after.json") >/dev/null; then
  pass "timeout: emulator back to baseline (no partial state)"
else
  fail "timeout: partial state left behind"
fi
# mid_fail variant: failure AFTER real partial state (terminals connected) ->
# rollback must undo the partials.
capture "$S/fault-midfail-on.json" bash -c "curl -sf --max-time 10 -X POST -H 'Content-Type: application/json' -d '{\"mode\":\"mid_fail\"}' '$NB/faults'"
curl -s --max-time 10 -o "$S/request-midfail.json" -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -d "{\"correlation_id\":\"mf-06\",\"source\":\"T-R1\",\"destination\":\"T-R4\",\"slot\":1}" "$NB/paths" > "$S/request-midfail.http"
REC=$(wait_state "mf-06" FAILED 60)
printf '%s\n' "$REC" | jq . > "$S/record-midfail.json" 2>/dev/null || true
capture "$S/state-after-midfail.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
if diff <(rules_of "$EV/01-baseline/state-baseline.json") <(rules_of "$S/state-after-midfail.json") >/dev/null; then
  pass "mid_fail: partial state fully rolled back"
else
  fail "mid_fail: partial state left behind"
fi
capture "$S/fault-midfail-off.json" bash -c "curl -sf --max-time 10 -X POST -H 'Content-Type: application/json' -d '{\"mode\":\"none\"}' '$NB/faults'"

# ================================================================ 07-southbound
S="$EV/07-southbound"; mkdir -p "$S"
log "== 07 southbound disconnect (emulator REST refused) =="
capture "$S/fault-on.json" bash -c "curl -sf --max-time 10 -X POST -H 'Content-Type: application/json' -d '{\"mode\":\"sb_down\"}' '$NB/faults'"
curl -s --max-time 10 -o "$S/request.json" -w '%{http_code}\n' -X POST -H 'Content-Type: application/json' -d "{\"correlation_id\":\"sbd-07\",\"source\":\"T-R1\",\"destination\":\"T-R4\",\"slot\":1}" "$NB/paths" > "$S/request.http"
REC=$(wait_state "sbd-07" FAILED 60)
printf '%s\n' "$REC" | jq . > "$S/record-final.json" 2>/dev/null || printf '%s\n' "$REC" > "$S/record-final.json"
if jq -e '.state == "FAILED"' "$S/record-final.json" >/dev/null 2>&1; then
  pass "southbound: clean FAILED (connection refused)"
else
  fail "southbound: unexpected state"
fi
capture "$S/state-after.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
if diff <(rules_of "$EV/01-baseline/state-baseline.json") <(rules_of "$S/state-after.json") >/dev/null; then
  pass "southbound: emulator back to baseline"
else
  fail "southbound: state differs from baseline"
fi
# No zombie ONOS state for the failed request:
capture "$S/onos-devices-after-sbd07.json" curl -sf $AUTH "$ONOS/onos/v1/network/configuration/devices"
if diff <(jq -S . "$EV/03-integration/onos-device-configs.json") <(jq -S . "$S/onos-devices-after-sbd07.json") >/dev/null; then
  pass "southbound: no zombie ONOS state (netcfg devices class unchanged)"
else
  fail "southbound: ONOS devices class changed after failed request"
fi
capture "$S/fault-off.json" bash -c "curl -sf --max-time 10 -X POST -H 'Content-Type: application/json' -d '{\"mode\":\"none\"}' '$NB/faults'"

# ============================================================ 08-restart
S="$EV/08-controller-restart"; mkdir -p "$S"
log "== 08 controller restart + reconciliation =="
CID="rs-08"
capture "$S/request.json" bash -c "curl -sf --max-time 10 -X POST -H 'Content-Type: application/json' -d '{\"correlation_id\":\"$CID\",\"source\":\"T-R1\",\"destination\":\"T-R4\",\"slot\":2}' '$NB/paths'"
REC=$(wait_state "$CID" PROVISIONED 180)
printf '%s\n' "$REC" | jq . > "$S/record-provisioned.json" 2>/dev/null || true
capture "$S/state-pre-restart.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
capture "$S/onos-devices-pre-restart.json" curl -sf $AUTH "$ONOS/onos/v1/network/configuration/devices"
log "restart ONOS container (docker restart; volumes kept — runbook §9 semantics)"
capture "$S/restart.txt" docker restart "$ONOS_CID"
T0=$(date +%s)
while true; do
  curl -sf $AUTH --max-time 5 "$ONOS/onos/v1/applications" >/dev/null 2>&1 && break
  (( $(date +%s) - T0 > 300 )) && { fail "restart: ONOS not healthy within 300s"; break; }
  sleep 5
done
[[ $(( $(date +%s) - T0 )) -le 300 ]] && pass "restart: ONOS REST healthy again ($(( $(date +%s) - T0 ))s)"
# Adapter must notice + reconcile (events ONOS_DOWN / ONOS_RECOVERED / ONOS_RECONCILED).
i=0
while ! grep -q ONOS_RECONCILED runtime/emulator/events.jsonl && ((i<90)); do sleep 3; i=$((i+3)); done
check "restart: adapter reconciled (ONOS_RECONCILED event)" grep -q ONOS_RECONCILED runtime/emulator/events.jsonl
check "restart: ONOS_DOWN observed" grep -q ONOS_DOWN runtime/emulator/events.jsonl
capture "$S/state-post-restart.json" bash -c "curl -sf --max-time 10 '$NB/state' | jq ."
capture "$S/onos-devices-post-restart.json" curl -sf $AUTH "$ONOS/onos/v1/network/configuration/devices"
if diff <(jq -S . "$S/onos-devices-pre-restart.json") <(jq -S . "$S/onos-devices-post-restart.json") >/dev/null; then
  pass "restart: ONOS device registrations intact (persisted volume and/or re-pushed by reconciler)"
else
  fail "restart: ONOS devices class changed across restart"
fi
if diff <(rules_of "$S/state-pre-restart.json") <(rules_of "$S/state-post-restart.json") >/dev/null; then
  pass "restart: emulator optical path intact across ONOS restart"
else
  fail "restart: emulator state changed across ONOS restart"
fi
capture "$S/onos-devices-post.json" curl -sf $AUTH "$ONOS/onos/v1/devices"
capture "$S/apps-post.json" curl -sf $AUTH "$ONOS/onos/v1/applications"
# Clean up the provisioned path (cancel) so teardown starts from baseline.
capture "$S/cancel.json" bash -c "curl -sf --max-time 15 -X DELETE '$NB/paths/$CID'"

# ================================================================== 09-events
S="$EV/09-events"; mkdir -p "$S"
log "== 09 audit events =="
cp runtime/emulator/events.jsonl "$S/events.jsonl" 2>/dev/null || true
capture "$S/events-api.json" bash -c "curl -sf --max-time 10 '$NB/events?limit=500' | jq ."
check "events: file non-empty + JSON lines" bash -c "test -s '$S/events.jsonl' && head -1 '$S/events.jsonl' | jq -e .correlation_id"
check "events: failure events carry reason + UTC ts" bash -c "grep '\"event\":\"ROLLBACK_DONE\"' '$S/events.jsonl' | head -1 | jq -e '.reason and .ts_utc'"

# ==================================================================== 10-leak
S="$EV/10-leak"; mkdir -p "$S"
log "== 10 adapter teardown + leak surface =="
capture "$S/adapter-down.txt" $LABCTL adapter down
capture "$S/leak-surface.txt" $LABCTL adapter leaks
check "leak: no adapter container" bash -c "! docker ps -a --format '{{.Names}}' | grep -q '^sdon-lab-adapter$'"
check "leak: no lab OVS bridges" bash -c "! sudo -n ovs-vsctl --no-heading list-br 2>/dev/null | grep -qE '^(R[1-4]|T-R[1-4])$'"
check "leak: no lab veths" bash -c "[[ \"\$(ip -o link show type veth 2>/dev/null | grep -Ec '[ ](R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)' || true)\" == 0 ]]"

# ================================================================= 11-teardown
S="$EV/11-teardown"; mkdir -p "$S"
log "== 11 full teardown (labctl down) =="
capture "$S/labctl-down.txt" $LABCTL down
capture "$S/containers-after.txt" docker ps -a --format '{{.Names}} {{.Status}}'
capture "$S/leak-surface-final.txt" sudo -n ovs-vsctl --no-heading list-br; true
check "teardown: compose stack gone" bash -c "! docker ps --format '{{.Names}}' | grep -q '^sdon-lab-'"
check "teardown: no lab OVS bridges" bash -c "! sudo -n ovs-vsctl --no-heading list-br 2>/dev/null | grep -qE '^(R[1-4]|T-R[1-4])$'"

# ================================================================== summary
{
  printf 'PHASE 5 SUITE SUMMARY — %s\n' "$(date -u +%FT%TZ)"
  printf 'PASS: %d\nFAIL: %d\n' "$PASS" "$FAIL"
  if (( FAIL == 0 )); then printf 'RESULT: PASS\n'; else printf 'RESULT: FAIL\n'; fi
} | tee "$EV/SUMMARY.txt"
log "evidence: $EV/"
(( FAIL == 0 )) || exit 1
exit 0
