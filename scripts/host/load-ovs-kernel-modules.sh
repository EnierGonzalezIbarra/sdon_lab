#!/usr/bin/env bash
# load-ovs-kernel-modules.sh — load the Open vSwitch kernel modules on
# codespaces-01 (GitHub Codespace devcontainer, kernel 6.8.0-1073-azure).
#
# Why this exists: the host kernel's BTF validation rejects the stock modules
# (nf_conncount, nsh, openvswitch) with -EINVAL ("BPF: Invalid name_offset" /
# "failed to validate module ... BTF"). BTF is debug metadata only; the script
# loads copies with the .BTF/.BTF.ext sections stripped. See
# evidence/environment/codespaces-01/assessment.md, deviation 3.
#
# The module load does NOT survive a Codespace VM restart: run this script
# (or `labctl doctor`, which will call it) after every restart, before any
# Mininet-Optical/emulation work.
#
# Requirements: sudo, zstd, binutils (objcopy), kmod; package
# linux-modules-$(uname -r) installed. Diagnostic/host-prep tool: it changes
# only the live kernel module state and the OVS daemons, no persistent config.
set -Eeuo pipefail

KDIR="/lib/modules/$(uname -r)/kernel"
WORK="${WORK_DIR:-/tmp/ovs-kmod-load}"
# Order matters: openvswitch depends on nsh and nf_conncount.
STRIPPED_MODULES=(net/netfilter/nf_conncount net/nsh/nsh net/openvswitch/openvswitch)
PLAIN_MODULES=(nf_nat nf_conntrack libcrc32c)

log() { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }

if lsmod | grep -q '^openvswitch'; then
  log "openvswitch already loaded; nothing to do"
  exit 0
fi

# ovs-vswitchd holds a stale datapath connection across a module reload; stop
# it first (ovs-ctl stop) and start it again at the end.
if [[ -e /var/run/openvswitch/ovs-vswitchd.pid ]]; then
  log "stopping running ovs-vswitchd before module reload"
  sudo /usr/share/openvswitch/scripts/ovs-ctl stop || true
  sleep 1
fi

mkdir -p "$WORK"
rm -f "$WORK"/*.ko "$WORK"/*.ko.zst 2>/dev/null || true
for m in "${STRIPPED_MODULES[@]}"; do
  b="$(basename "$m")"
  src="$KDIR/$m.ko.zst"
  if [[ ! -f "$src" ]]; then
    log "ERROR: $src missing — install linux-modules-$(uname -r) first" >&2
    exit 1
  fi
  zstd -q -d -f "$src" -o "$WORK/$b.ko"
  objcopy --remove-section .BTF --remove-section .BTF.ext "$WORK/$b.ko" "$WORK/$b-nobtf.ko"
  sudo insmod "$WORK/$b-nobtf.ko"
  log "loaded $b (BTF-stripped copy of $src)"
done

for m in "${PLAIN_MODULES[@]}"; do
  sudo modprobe "$m" 2>/dev/null || log "note: modprobe $m failed (may be built-in or unneeded)"
done

lsmod | grep -E '^openvswitch|^nsh|^nf_conncount'

# Ensure the OVS daemons are running (needed for ovs-vsctl / Mininet-Optical).
if sudo ovs-vsctl show >/dev/null 2>&1; then
  log "OVS daemons already responsive"
else
  log "starting OVS daemons"
  sudo /usr/share/openvswitch/scripts/ovs-ctl start
  sleep 2
  sudo ovs-vsctl show >/dev/null
fi

# Readiness probe: the first port-add right after a cold module load can
# transiently fail with EINVAL, so create+delete a throwaway bridge and require
# a real dataplane attachment (ofport > 0), retrying briefly. Mininet-Optical
# bridge creation depends on this being green.
probe="ovsready-$$"
ready=0
for _ in 1 2 3 4 5; do
  if sudo ovs-vsctl --may-exist add-br "$probe" >/dev/null 2>&1; then
    ofport="$(sudo ovs-vsctl --if-exists get Interface "$probe" ofport 2>/dev/null | tail -n1)"
    if [[ "$ofport" =~ ^[0-9]+$ ]] && ((ofport > 0)); then ready=1; fi
  fi
  sudo ovs-vsctl --if-exists del-br "$probe" >/dev/null 2>&1 || true
  if ((ready)); then break; fi
  sleep 2
done
if ((ready)); then
  log "OK: openvswitch kernel module loaded, OVS daemons responsive, dataplane probe passed"
else
  log "ERROR: dataplane probe failed after retries — check /var/log/openvswitch/ovs-vswitchd.log" >&2
  exit 1
fi
