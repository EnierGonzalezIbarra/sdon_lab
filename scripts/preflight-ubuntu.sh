#!/usr/bin/env bash
# preflight-ubuntu.sh - non-destructive qualification of an Ubuntu host for the
# Docker-only ONOS + GNPy + Mininet-Optical SDON lab.
# Does not install host packages or modify persistent host configuration.
set -Eeuo pipefail

SCRIPT_VERSION="1.0.2"
ONOS_IMAGE="${ONOS_IMAGE:-onosproject/onos:2.7.0}"
GNPY_VERSION="${GNPY_VERSION:-3.0.0}"
MININET_OPTICAL_REPO="${MININET_OPTICAL_REPO:-https://github.com/mininet-optical/mininet-optical.git}"
MININET_OPTICAL_REF="${MININET_OPTICAL_REF:-master}"
OUT_DIR="${PREFLIGHT_OUT_DIR:-./preflight-results}"
QUICK=0
ONOS_NAME="sdon-preflight-onos-$$"
TMP_NS="sdonpf$$"
TMP_VETH="sdonpfv$$"
RESULTS=()
FAILURES=0
SKIPS=0
WARNINGS=0

usage() {
  cat <<EOF
Usage: $0 [--quick] [--output DIR] [--help]

Runs independent checks before building the SDON lab.
  --quick       Skip disposable Mininet-Optical source install/import test.
  --output DIR  Write reports to DIR (default: ./preflight-results).

Environment overrides:
  ONOS_IMAGE                 ONOS image (default: $ONOS_IMAGE)
  GNPY_VERSION               PyPI GNPy version (default: $GNPY_VERSION)
  MININET_OPTICAL_REPO       Git repository URL
  MININET_OPTICAL_REF        Git branch/tag/commit (default: $MININET_OPTICAL_REF)
  PREFLIGHT_OUT_DIR          Report directory (overridden by --output)

The script may pull Docker images and create temporary containers. Host network
namespace tests require sudo. It does not install packages or change host config.
EOF
}
while (($#)); do
  case "$1" in
    --quick) QUICK=1; shift ;;
    --output) [[ $# -ge 2 ]] || { echo "--output requires a directory" >&2; exit 2; }; OUT_DIR="$2"; shift 2 ;;
    --help|-h) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

mkdir -p "$OUT_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
REPORT="$OUT_DIR/preflight-$STAMP.txt"
JSON="$OUT_DIR/preflight-$STAMP.json"
exec > >(tee "$REPORT") 2>&1

log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }
pass() { RESULTS+=("PASS|$1|$2"); log "PASS: $1 - $2"; }
fail() { RESULTS+=("FAIL|$1|$2"); FAILURES=$((FAILURES+1)); log "FAIL: $1 - $2"; }
skip() { RESULTS+=("SKIP|$1|$2"); SKIPS=$((SKIPS+1)); log "SKIP: $1 - $2"; }
warn() { RESULTS+=("WARN|$1|$2"); WARNINGS=$((WARNINGS+1)); log "WARN: $1 - $2"; }
run_check() {
  local name="$1"; shift
  log "Running: $name"
  if "$@"; then pass "$name" "command succeeded"; else fail "$name" "command failed (exit $?)"; fi
}
cleanup() {
  if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
    docker rm -f "$ONOS_NAME" >/dev/null 2>&1 || true
  fi
  if command -v ip >/dev/null 2>&1 && [[ $EUID -eq 0 ]]; then
    ip netns del "$TMP_NS" >/dev/null 2>&1 || true
    ip link del "$TMP_VETH" >/dev/null 2>&1 || true
  elif command -v sudo >/dev/null 2>&1; then
    sudo ip netns del "$TMP_NS" >/dev/null 2>&1 || true
    sudo ip link del "$TMP_VETH" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

log "SDON Ubuntu preflight v$SCRIPT_VERSION"
log "Report: $REPORT"
log "ONOS image: $ONOS_IMAGE | GNPy: $GNPY_VERSION | Mininet-Optical ref: $MININET_OPTICAL_REF"

# OS identity
if [[ -r /etc/os-release ]]; then
  . /etc/os-release
  log "OS: ${PRETTY_NAME:-unknown}"
  if [[ "${ID:-}" == ubuntu ]]; then pass "Ubuntu host" "${PRETTY_NAME:-Ubuntu}"; else fail "Ubuntu host" "expected Ubuntu; detected ${PRETTY_NAME:-unknown}"; fi
else
  fail "Ubuntu host" "/etc/os-release unavailable"
fi
ARCH="$(dpkg --print-architecture 2>/dev/null || uname -m)"
log "Architecture: $ARCH | Kernel: $(uname -r)"
[[ "$ARCH" == amd64 ]] && pass "Architecture" "$ARCH" || warn "Architecture" "$ARCH (reference target is amd64; validate all images and dependencies)"

# Required local commands
for cmd in bash curl git python3 ip lsmod modprobe; do
  if command -v "$cmd" >/dev/null 2>&1; then pass "Host command: $cmd" "$(command -v "$cmd")"; else fail "Host command: $cmd" "not installed"; fi
done

# Docker daemon + Compose
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  pass "Docker Engine" "daemon reachable"
  docker version --format 'Docker server: {{.Server.Version}}' 2>/dev/null || true
else
  fail "Docker Engine" "docker missing or daemon inaccessible; ensure user has Docker access"
fi
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  pass "Docker Compose" "$(docker compose version --short 2>/dev/null || docker compose version)"
else
  fail "Docker Compose" "Compose v2 plugin unavailable"
fi
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  if docker run --rm hello-world >/dev/null 2>&1; then pass "Disposable Docker container" "hello-world ran successfully"; else fail "Disposable Docker container" "could not pull/run hello-world"; fi
else skip "Disposable Docker container" "Docker daemon unavailable"; fi

# Cache sudo authorization once so the namespace check can run without a surprise
# prompt halfway through the test. This does not change host configuration.
if [[ $EUID -ne 0 ]] && command -v sudo >/dev/null 2>&1; then
  if sudo -v; then pass "sudo authorization" "privilege available for temporary network checks";
  else warn "sudo authorization" "could not obtain sudo; namespace check may be skipped"; fi
fi

# Linux namespace/veth capability. Temporary objects are removed by trap.
if command -v ip >/dev/null 2>&1 && command -v sudo >/dev/null 2>&1; then
  if sudo -n true >/dev/null 2>&1 || [[ $EUID -eq 0 ]]; then
    SUDO=""; [[ $EUID -eq 0 ]] || SUDO="sudo"
    if $SUDO ip netns add "$TMP_NS" && $SUDO ip link add "$TMP_VETH" type veth peer name "${TMP_VETH}p" && $SUDO ip link set "${TMP_VETH}p" netns "$TMP_NS"; then
      pass "Linux network namespace + veth" "temporary namespace and veth pair created"
    else fail "Linux network namespace + veth" "kernel capability or privilege unavailable"; fi
  else
    skip "Linux network namespace + veth" "sudo requires interactive authentication; rerun with sudo or configure sudo access"
  fi
else fail "Linux network namespace + veth" "iproute2 or sudo unavailable"; fi

# Open vSwitch host dependency
if command -v ovs-vsctl >/dev/null 2>&1; then
  pass "Open vSwitch tools" "$(ovs-vsctl --version 2>/dev/null | head -n1)"
  if lsmod 2>/dev/null | grep -q '^openvswitch'; then pass "OVS kernel module" "loaded";
  elif [[ -d /sys/module/openvswitch ]]; then pass "OVS kernel module" "present in /sys/module";
  else fail "OVS kernel module" "not loaded/present; script will not load it"; fi
  # The OVSDB socket is root-owned on standard installs; use the same
  # non-interactive privilege pattern as the namespace check.
  OVS_AUTH=""
  if [[ $EUID -ne 0 ]] && command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1; then OVS_AUTH="sudo -n"; fi
  if $OVS_AUTH ovs-vsctl show >/dev/null 2>&1; then pass "OVS daemon/database" "ovs-vsctl show succeeded"; else fail "OVS daemon/database" "ovs-vsctl exists but cannot contact OVSDB"; fi
else fail "Open vSwitch tools" "ovs-vsctl missing; install/configure OVS before lab build"; fi

# GNPy: clean Python container, independent of ONOS and emulator.
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  log "Installing GNPy in a disposable Python container (may take several minutes)"
  if docker run --rm python:3.11-slim sh -lc "python -m pip install --no-cache-dir 'gnpy==$GNPY_VERSION' >/tmp/gnpy-install.log 2>&1 && python -c 'import gnpy; print(gnpy.__file__)'"; then
    pass "GNPy isolated install/import" "gnpy==$GNPY_VERSION installed and imported in Python 3.11"
  else fail "GNPy isolated install/import" "pip install or import failed; inspect Docker output above (container is removed)"; fi
else skip "GNPy isolated install/import" "Docker daemon unavailable"; fi

# ONOS: disposable controller container and authenticated REST readiness.
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1 && command -v curl >/dev/null 2>&1; then
  log "Pulling and starting disposable ONOS container; first startup can take several minutes"
  if docker pull "$ONOS_IMAGE" && docker run -d --name "$ONOS_NAME" -p 127.0.0.1:18181:8181 "$ONOS_IMAGE" >/dev/null; then
    ready=0
    for _ in $(seq 1 120); do
      if curl -fsS -u onos:rocks http://127.0.0.1:18181/onos/v1/applications >/dev/null 2>&1; then ready=1; break; fi
      sleep 2
    done
    if [[ $ready -eq 1 ]]; then
      pass "ONOS isolated startup + REST" "authenticated /onos/v1/applications responded"
      docker image inspect "$ONOS_IMAGE" --format 'ONOS image ID: {{.Id}}' 2>/dev/null || true
    else
      fail "ONOS isolated startup + REST" "REST endpoint did not become ready within 240 seconds; inspect docker logs $ONOS_NAME"
      docker logs "$ONOS_NAME" 2>&1 | tail -n 60 || true
    fi
  else fail "ONOS isolated startup + REST" "image pull or container start failed"; fi
else skip "ONOS isolated startup + REST" "Docker daemon or curl unavailable"; fi

# Mininet-Optical: install upstream source in a disposable privileged container.
if [[ $QUICK -eq 1 ]]; then
  skip "Mininet-Optical isolated source install" "--quick requested; full preflight required before suitability decision"
elif command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  log "Building/testing Mininet-Optical in disposable privileged Ubuntu container"
  # sudo: upstream makefile invokes sudo (absent in bare ubuntu:24.04).
  # PEP 668: Ubuntu 24.04 marks system Python externally managed; the makefile
  # calls `sudo pip`, which strips PIP_BREAK_SYSTEM_PACKAGES env vars, so the
  # EXTERNALLY-MANAGED marker itself is removed (standard container practice;
  # the container-local system Python is the intended install target here).
  MN_CMD="set -e; export DEBIAN_FRONTEND=noninteractive; apt-get update -qq; apt-get install -y -qq git make sudo python3 python3-pip python3-dev build-essential iproute2 iputils-ping openvswitch-switch; rm -f /usr/lib/python3.*/EXTERNALLY-MANAGED; git clone --depth 1 --branch '$MININET_OPTICAL_REF' '$MININET_OPTICAL_REPO' /opt/mininet-optical; cd /opt/mininet-optical; make depend; make install; python3 -c 'import mnoptical; print(mnoptical.__file__)'"
  if docker run --rm --privileged --network host ubuntu:24.04 bash -lc "$MN_CMD"; then
    pass "Mininet-Optical isolated source install" "make depend/install and import mnoptical succeeded"
  else
    fail "Mininet-Optical isolated source install" "container build/install/import failed; inspect output above"
  fi
else skip "Mininet-Optical isolated source install" "Docker daemon unavailable"; fi

# Resource observations (advisory only)
MEM_GB="$(awk '/MemTotal/ {printf "%.1f", $2/1024/1024}' /proc/meminfo 2>/dev/null || echo unknown)"
CPU_COUNT="$(nproc 2>/dev/null || echo unknown)"
DISK_AVAIL="$(df -BG . | awk 'NR==2 {gsub("G","",$4); print $4}')"
log "Resources: CPUs=$CPU_COUNT RAM_GiB=$MEM_GB free_disk_GiB=$DISK_AVAIL"
if [[ "$MEM_GB" != unknown ]] && awk -v m="$MEM_GB" 'BEGIN{exit !(m>=8)}'; then pass "RAM recommendation" "$MEM_GB GiB (>=8 GiB baseline)"; else warn "RAM recommendation" "$MEM_GB GiB; 8 GiB minimum and 16 GiB recommended"; fi

STATUS="PRELIMINARILY_SUITABLE"
if ((FAILURES > 0 || SKIPS > 0)); then STATUS="NOT_QUALIFIED"; fi
log "Summary: status=$STATUS failures=$FAILURES skips=$SKIPS warnings=$WARNINGS"

# Write JSON without requiring jq.
python3 - "$JSON" "$STATUS" "$FAILURES" "$SKIPS" "$WARNINGS" "$SCRIPT_VERSION" "${RESULTS[@]}" <<'PYJSON'
import json, sys, datetime
path, status, failures, skips, warnings, version, *rows = sys.argv[1:]
items=[]
for row in rows:
    state, name, detail = (row.split('|', 2) + ['',''])[:3]
    items.append({'status':state, 'check':name, 'detail':detail})
with open(path, 'w') as f:
    json.dump({'script_version':version,'generated_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
               'overall_status':status,'failures':int(failures),'skips':int(skips),'warnings':int(warnings),
               'checks':items}, f, indent=2)
    f.write('\n')
PYJSON
log "Text report: $REPORT"
log "JSON report: $JSON"
if [[ "$STATUS" == PRELIMINARILY_SUITABLE ]]; then
  log "PRELIMINARY RESULT: host passed all executed mandatory checks. Continue to the ONOS/Mininet-Optical compatibility spike; do not treat this as proof of integrated lab operation."
  exit 0
else
  log "RESULT: host is not qualified. Resolve FAIL/SKIP results and rerun the full script."
  exit 1
fi
