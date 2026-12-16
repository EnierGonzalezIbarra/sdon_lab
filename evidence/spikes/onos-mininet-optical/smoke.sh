#!/usr/bin/env bash
# TASK-A3-001 smoke test: pinned ONOS 2.7.0 + pinned Mininet-Optical wiring.
#
# Re-runnable. Exits non-zero if any assertion fails.
# On success it tears everything down (containers, mn state). On failure it
# LEAVES containers running for inspection and prints the hint.
#
# Prerequisites:
#   - docker daemon; OVS running on this host (ovs-vsctl works)
#   - emulator container stack installed once (see COMMANDS.md section 4b):
#     mininet + mininet-optical at pin 7ba048f4b91413baf1e0e916fa4d2bc3d963bea7
#     inside container "a3-mnoptical-spike". If missing, this script exits 2.
#   - OAR artifacts present next to this script:
#     05-onos-emulator-integration/artifacts/opticalemulator-roadm.oar
#     05-onos-emulator-integration/artifacts/emulatorConfig-app-1.0-SNAPSHOT.oar
#
# Credentials: only the documented ONOS default onos/rocks.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ONOS_IMG="onosproject/onos:2.7.0"          # digest sha256:bc844aa... (see 01-onos-inventory)
EMULATOR="a3-mnoptical-spike"
ONOS="a3-onos-spike"
PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); echo "PASS: $1"; }
bad()  { FAIL=$((FAIL+1)); echo "FAIL: $1"; }
hint() { echo "HINT: containers left running for inspection: $EMULATOR $ONOS"; }

cleanup_success() {
  # Keep the emulator container (its install is the expensive prerequisite for
  # re-runs); only stop the runner + mn state and remove the ONOS container.
  docker exec "$EMULATOR" pkill -f a3-serve.py 2>/dev/null || true
  docker exec "$EMULATOR" bash -c 'mn -c' >/dev/null 2>&1 || true
  docker rm -f "$ONOS" >/dev/null 2>&1 || true
  echo "cleanup done (emulator container kept for re-runs)"
}

# --- 1. emulator container -------------------------------------------------
if ! docker ps --format '{{.Names}}' | grep -qx "$EMULATOR"; then
  docker run -d --name "$EMULATOR" --privileged --network host \
    -v /var/run/openvswitch:/var/run/openvswitch ubuntu:24.04 sleep infinity >/dev/null
  echo "emulator container started (stack must be pre-installed; see COMMANDS.md 4b)"
fi
if ! docker exec "$EMULATOR" python3 -c 'import mnoptical' 2>/dev/null; then
  echo "ERROR: mnoptical not installed in $EMULATOR. Run the one-time setup in"
  echo "       COMMANDS.md section 4b first (pep8->python3-pep8 patch + PEP668 opt-out)."
  exit 2
fi
ok "emulator stack present (mnoptical importable)"

# --- 2. ONOS container (host network: the pattern oe-config requires) ------
docker rm -f "$ONOS" >/dev/null 2>&1 || true
docker run -d --name "$ONOS" --network host "$ONOS_IMG" >/dev/null
READY=0
for _ in $(seq 1 40); do
  [ "$(curl -s -o /dev/null -w '%{http_code}' -u onos:rocks \
        http://127.0.0.1:8181/onos/v1/applications 2>/dev/null)" = "200" ] && READY=1 && break
  sleep 5
done
[ "$READY" = 1 ] && ok "ONOS 2.7.0 REST ready" || { bad "ONOS REST never became ready"; hint; exit 1; }

# --- 3. install both OARs (idempotent) -------------------------------------
# NOTE (smoke run 1/2 findings): on a fresh ONOS the base optical apps
# (restsb, optical-model, drivers.optical) sit in state INSTALLED and only
# cascade to ACTIVE when the driver OAR is installed; and an install POST made
# too early after REST-ready can fail. Hence: captured retries, then wait for
# the cascade. (Discovered empirically; see smoke-run-1/2.log.)
for oar in opticalemulator-roadm emulatorConfig-app-1.0-SNAPSHOT; do
  docker cp "$HERE/05-onos-emulator-integration/artifacts/$oar.oar" "$ONOS:/tmp/$oar.oar" >/dev/null
  for attempt in 1 2 3 4 5 6; do
    RESP="$(curl -s -u onos:rocks -X POST -H 'Content-Type: application/json' \
      -d "{\"url\":\"file:///tmp/$oar.oar\",\"activate\":true}" \
      http://127.0.0.1:8181/onos/v1/applications)"
    echo "$RESP" | grep -q ACTIVE && break
    echo "install attempt $attempt for $oar did not report ACTIVE: $RESP"
    sleep 10
  done
done
APPS_OK=0
for _ in $(seq 1 12); do
  APPS_OK="$(curl -s -u onos:rocks http://127.0.0.1:8181/onos/v1/applications | python3 -c "
import json, sys
a = {x['name']: x['state'] for x in json.load(sys.stdin)['applications']}
need = ['org.onosproject.drivers.opticalemulator.roadm',
        'org.onosproject.emulatorConfig.app',
        'org.onosproject.restsb', 'org.onosproject.optical-model',
        'org.onosproject.drivers.optical']
print(1 if all(a.get(n) == 'ACTIVE' for n in need) else 0)")"
  [ "$APPS_OK" = 1 ] && break
  sleep 5
done
[ "$APPS_OK" = 1 ] \
  && ok "both OARs ACTIVE on ONOS 2.7.0 (base optical apps cascaded ACTIVE too)" \
  || { bad "OAR installation / activation"; hint; exit 1; }

# --- 4. persistent simplelink topology + REST server -----------------------
# NOTE (smoke run 3 finding): mininet's cleanup() runs
#   rm -f /tmp/vconn* /tmp/vlogs* /tmp/*.out /tmp/*.log   (mininet/clean.py:71)
# so ANY mn invocation (mn -c, any example script) deletes /tmp/*.log — do not
# keep state files there. Runner log goes to /opt/mininet-optical/ instead, and
# readiness is checked over HTTP, not via the log.
if ! docker exec "$EMULATOR" pgrep -f a3-serve.py >/dev/null 2>&1; then
  docker cp "$HERE/03-connectivity/a3-serve.py" "$EMULATOR:/opt/mininet-optical/a3-serve.py" >/dev/null
  docker exec -d -e SHELL=/bin/bash "$EMULATOR" \
    bash -c 'cd /opt/mininet-optical && python3 a3-serve.py > /opt/mininet-optical/a3-serve.log 2>&1'
fi
READY_HTTP=0
for _ in $(seq 1 20); do
  curl -s --max-time 3 http://127.0.0.1:8080/nodes 2>/dev/null | grep -q '"t1"' && READY_HTTP=1 && break
  sleep 3
done
[ "$READY_HTTP" = 1 ] \
  && ok "simplelink topology running (REST on localhost:8080)" \
  || { bad "topology runner did not become ready (see /opt/mininet-optical/a3-serve.log in $EMULATOR)"; hint; exit 1; }

# --- 5. assert emulator REST responds --------------------------------------
NODES="$(curl -s --max-time 5 http://127.0.0.1:8080/nodes)"
echo "$NODES" | python3 -c "import json,sys; d=json.load(sys.stdin); sys.exit(0 if 't1' in d['nodes'] else 1)" \
  && ok "emulator REST /nodes returns live topology" || { bad "emulator REST"; hint; exit 1; }

# --- 6. integration: oe-config (in-ONOS CLI) reads emulator state ----------
ASKPASS="$(mktemp)"; printf '#!/bin/sh\necho rocks\n' > "$ASKPASS"; chmod +x "$ASKPASS"
OE_OUT="$(SSH_ASKPASS="$ASKPASS" SSH_ASKPASS_REQUIRE=force setsid -w ssh \
  -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
  -o HostKeyAlgorithms=+ssh-rsa -o PreferredAuthentications=password,keyboard-interactive \
  -o ConnectTimeout=15 -p 8101 onos@127.0.0.1 'oe-config show-nodes' </dev/null 2>/dev/null)"
rm -f "$ASKPASS"
echo "$OE_OUT" | grep -q 't1' \
  && ok "ONOS 2.7.0 oe-config reads live Mininet-Optical state (shared-netns pattern)" \
  || { bad "oe-config show-nodes did not return emulator nodes"; hint; exit 1; }

# --- 7. device visibility (expected: 0, the documented incompatibility) ----
DEVN="$(curl -s -u onos:rocks http://127.0.0.1:8181/onos/v1/devices \
  | python3 -c "import json,sys; print(len(json.load(sys.stdin).get('devices',[])))")"
echo "INFO: ONOS /v1/devices count = $DEVN (expected 0: restsb cannot poll the emulator's"
echo "      REST dialect -> see ADR-001 / COMMANDS.md 7e; not treated as smoke failure)"

cleanup_success
echo "SMOKE RESULT: $PASS passed, $FAIL failed"
[ "$FAIL" = 0 ] || exit 1
exit 0
