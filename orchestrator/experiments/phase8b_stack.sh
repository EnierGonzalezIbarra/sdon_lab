#!/usr/bin/env bash
# phase8b_stack.sh — Phase 8b experiment stack launcher (TASK-A5-002).
#
# Mirrors scripts/labctl's adapter_up/adapter_down recipe (read-only there),
# with TWO additions for the failover experiment:
#   1. TOPO_ARTIFACT override -> orchestrator/experiments/diamond-hosts-mn.py
#      (canonical diamond + probe hosts H-R1/H-R4; design option (b));
#   2. docker cp of A6's experiments/interruption_probe.py -> /opt, so the
#      adapter's /api/v1/probe endpoint (failover-verification surface) can
#      run probe-icmp-echo-v1 in-process.
#
# Usage: phase8b_stack.sh up|down|status
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
RUNTIME="$REPO_ROOT/runtime"

ADAPTER_CONTAINER="sdon-lab-adapter"
ADAPTER_IMAGE="sdon-lab/optical-emulator:local"
ADAPTER_NB="http://127.0.0.1:8090"
ADAPTER_EVENTS="$RUNTIME/emulator/events.jsonl"

log() { echo "phase8b-stack: $*"; }
die() { log "ERROR: $*" >&2; exit 1; }

adapter_running() {
  docker ps -q --filter "name=^${ADAPTER_CONTAINER}$" | grep -q .
}

wait_health() {
  local i
  for i in $(seq 1 72); do
    if curl -sf --max-time 5 "$ADAPTER_NB/api/v1/health" >/dev/null 2>&1 \
      && curl -sf --max-time 5 http://127.0.0.1:8080/nodes >/dev/null 2>&1; then
      # Probe-host presence check (the phase8b artifact's whole point).
      local state
      state=$(curl -sf --max-time 10 "$ADAPTER_NB/api/v1/state" 2>/dev/null || true)
      if [[ "$state" == *'"H-R1"'* && "$state" == *'"H-R4"'* ]]; then
        log "adapter: healthy after ~$((i * 5))s (probe hosts present)"
        return 0
      fi
      log "adapter: healthy but probe hosts MISSING from /state (wrong artifact?)"
      return 1
    fi
    sleep 5
  done
  return 1
}

up() {
  docker image inspect "$ADAPTER_IMAGE" >/dev/null 2>&1 \
    || die "image $ADAPTER_IMAGE missing — run 'labctl build'"
  sudo -n ovs-vsctl show >/dev/null 2>&1 \
    || die "host OVS unreachable — run scripts/host/load-ovs-kernel-modules.sh + start ovs daemons"
  # The canonical adapter and the phase8b adapter share ports/bridges: one
  # adapter at a time. Replace any running canonical adapter.
  if adapter_running; then
    log "stopping existing adapter container (canonical or phase8b)"
    docker stop -t 45 "$ADAPTER_CONTAINER" >/dev/null 2>&1 || true
    docker rm -f "$ADAPTER_CONTAINER" >/dev/null 2>&1 || true
  fi
  docker create --name "$ADAPTER_CONTAINER" \
    --privileged --network host \
    -e SHELL=/bin/bash \
    -e "TOPO_ARTIFACT=/opt/diamond-hosts-mn.py" \
    -v /var/run/openvswitch:/var/run/openvswitch \
    -v "$REPO_ROOT/topology:/lab/topology:ro" \
    -v "$RUNTIME/emulator:/lab/runtime" \
    --entrypoint python3 "$ADAPTER_IMAGE" /opt/lab_adapter.py >/dev/null \
    || die "docker create failed"
  docker cp "$REPO_ROOT/adapters/onos/lab_adapter.py" "$ADAPTER_CONTAINER:/opt/lab_adapter.py" >/dev/null \
    || die "docker cp lab_adapter.py failed"
  docker cp "$SCRIPT_DIR/diamond-hosts-mn.py" "$ADAPTER_CONTAINER:/opt/diamond-hosts-mn.py" >/dev/null \
    || die "docker cp diamond-hosts-mn.py failed"
  docker cp "$REPO_ROOT/experiments/interruption_probe.py" "$ADAPTER_CONTAINER:/opt/interruption_probe.py" >/dev/null \
    || die "docker cp interruption_probe.py failed (A6 probe module — read-only source)"
  docker start "$ADAPTER_CONTAINER" >/dev/null || die "docker start failed"
  wait_health || {
    log "adapter: NOT healthy — last logs:"
    docker logs --tail 30 "$ADAPTER_CONTAINER" 2>&1 || true
    die "phase8b adapter up failed"
  }
  log "adapter: up (northbound $ADAPTER_NB/api/v1, emulator REST http://127.0.0.1:8080, events $ADAPTER_EVENTS, artifact diamond-hosts-mn.py)"
}

down() {
  if adapter_running; then
    # Graceful: SIGTERM -> adapter runs mn cleanup (bridges/veths removed).
    docker stop -t 45 "$ADAPTER_CONTAINER" >/dev/null 2>&1 || \
      log "WARN docker stop timed out — removing (check leaks)"
  fi
  docker rm -f "$ADAPTER_CONTAINER" >/dev/null 2>&1 || true
  # Safety nets (same as labctl adapter_down): orphaned lab bridges + veths.
  local brs
  brs=$(sudo -n ovs-vsctl --no-heading list-br 2>/dev/null | grep -E '^(R[1-4]|T-R[1-4])$' || true)
  if [[ -n "$brs" ]]; then
    log "removing orphaned lab bridges: $(echo "$brs" | tr '\n' ' ')"
    for b in $brs; do sudo -n ovs-vsctl --if-exists del-br "$b" >/dev/null 2>&1 || true; done
  fi
  local veths
  veths=$(ip -o link 2>/dev/null | awk -F'[:@]' '$2 ~ /[ ](R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)/ { sub(/^ /, "", $2); print $2 }' | sort -u)
  if [[ -n "$veths" ]]; then
    log "removing orphaned lab veths: $(echo "$veths" | tr '\n' ' ')"
    for v in $veths; do sudo -n ip link del "$v" >/dev/null 2>&1 || true; done
  fi
  local leftovers=0
  brs=$(sudo -n ovs-vsctl --no-heading list-br 2>/dev/null | grep -E '^(R[1-4]|T-R[1-4])$' || true)
  [[ -n "$brs" ]] && { log "WARN lab OVS bridges remain: $brs"; leftovers=1; }
  docker ps -q --filter "name=^${ADAPTER_CONTAINER}$" | grep -q . \
    && { log "WARN container still running"; leftovers=1; }
  [[ "$leftovers" == "1" ]] && die "phase8b down: leftover state detected"
  log "phase8b adapter: down complete — no lab bridges/container remain"
}

status() {
  adapter_running || { log "$ADAPTER_CONTAINER not running"; return 1; }
  docker ps --filter "name=^${ADAPTER_CONTAINER}$" --format 'table {{.Names}}\t{{.Status}}'
  curl -sf --max-time 5 "$ADAPTER_NB/api/v1/health" && echo || true
}

case "${1:-}" in
  up) up ;;
  down) down ;;
  status) status ;;
  *) die "usage: $0 up|down|status" ;;
esac
