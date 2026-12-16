#!/usr/bin/env bash
# TASK-A2-002 smoke test (Phase 4 / gate G4): re-runnable emulation lifecycle
# + leak smoke on the canonical reference-diamond topology.
#
# Exits non-zero if ANY assertion fails. Phases:
#   0. preflight + BASELINE leak capture (host surfaces must be clean first)
#   A. labctl emulation up -> live dumps (G4 machine-readable topology +
#      port mapping evidence) -> labctl emulation down (self-verifying)
#   B. full validation one-shot: emulation/diamond_runtime.py all
#      (lightpath create -> monitor -> release -> recreate on same slot;
#       fault tests: link down/up + amplifier-gain impairment/restore;
#       packet tests: ping + iperf) — every assert must pass
#   C. POST-RUN leak verification (runtime stopped): netns / lab veths /
#      OVS bridges / containers all clean; then 'labctl down' when .env
#      exists (G4: clean after runtime stop AND labctl down)
#
# On success everything is torn down. On failure, leftover state is left for
# inspection and a cleanup hint is printed (the runtime's own finally-block
# usually already swept; 'labctl emulation down' + the printed veth sweep
# are the manual fallback).
#
# Prerequisites: docker daemon; host OVS daemons running (ovsdb-server AND
# ovs-vswitchd — devcontainer-restart quirk documented in
# evidence/phase4/00-mode-declaration.md); emulator image built (labctl build).
set -u
set -o pipefail  # 'if labctl ... | tee' must test labctl's status, not tee's
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
LABCTL="$REPO/scripts/labctl"
IMG="sdon-lab/optical-emulator:local"
EMU="sdon-lab-emulation"
EV="$HERE"
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf 'PASS: %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf 'FAIL: %s\n' "$1"; }

mkdir -p "$EV/01-lifecycle" "$EV/03-packet" "$EV/04-leak" "$EV/05-topology"

# ---------------------------------------------------------------- preflight --
printf '=== SMOKE PHASE 0: preflight ===\n'
if ! sudo -n ovs-vsctl show >/dev/null 2>&1; then
  printf 'FAIL: host OVS unreachable — start ovsdb-server AND ovs-vswitchd\n'
  printf '      (sudo service openvswitch-switch start; if only ovsdb comes\n'
  printf '       up, start ovs-vswitchd manually — see 00-mode-declaration.md)\n'
  exit 2
fi
ok "host OVS reachable"
docker image inspect "$IMG" >/dev/null 2>&1 || { printf 'FAIL: image %s missing (labctl build)\n' "$IMG"; exit 2; }
ok "emulator image present"
if docker ps -q --filter "name=^${EMU}$" | grep -q .; then
  printf 'FAIL: stale emulation container %s — run: labctl emulation down\n' "$EMU"
  exit 2
fi

# Baseline leak capture (G4 surfaces, host side).
capture_leak() {  # $1 = label
  local f="$EV/04-leak/$1"
  {
    printf '# leak capture: %s (%s)\n' "$1" "$(date -u +%FT%TZ)"
    printf '## sudo ip netns list\n'; sudo -n ip netns list 2>&1
    printf '## ip -o link show type veth (lab-named)\n'
    ip -o link show type veth 2>/dev/null | grep -E ':(R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)' || true
    printf '## sudo ovs-vsctl list-br\n'; sudo -n ovs-vsctl list-br 2>&1
    printf '## docker ps -a (lab containers)\n'
    docker ps -a --format '{{.Names}} {{.Status}}' | grep -E 'sdon-lab|emulation' || true
  } > "$f" 2>&1
  printf 'captured %s\n' "$f"
}
capture_leak "00-baseline.txt"

# Baseline must be clean (no lab veths / bridges / netns / containers).
base_veths=$(ip -o link show type veth 2>/dev/null | grep -cE ':(R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)' || true)
base_brs=$(sudo -n ovs-vsctl list-br 2>/dev/null | grep -cE '^(R[1-4]|T-R[1-4])$' || true)
if [[ "${base_veths:-0}" != "0" || "${base_brs:-0}" != "0" ]]; then
  printf 'FAIL: baseline dirty (%s lab veths, %s lab bridges) — clean up\n' "$base_veths" "$base_brs"
  printf '      hint: labctl emulation down; then sweep lab veths:\n'
  printf '      for v in $(ip -o link | awk -F": " '"'"'$2 ~ /^(R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)/ {print $2}'"'"' | cut -d@ -f1); do sudo ip link del "$v"; done\n'
  exit 2
fi
ok "baseline clean (no lab veths/bridges/netns/containers)"

# ------------------------------------------------------- Phase A: labctl ----
printf '\n=== SMOKE PHASE A: labctl emulation stack + live dumps ===\n'
if "$LABCTL" emulation up 2>&1 | tee "$EV/01-lifecycle/labctl-up.log"; then
  ok "labctl emulation up (REST ready)"
else
  bad "labctl emulation up"
fi
"$LABCTL" emulation status 2>&1 | tee "$EV/01-lifecycle/labctl-status.log" || bad "labctl emulation status"

for what in topology ports monitors signal rules all; do
  if "$LABCTL" emulation dump "$what" > "$EV/05-topology/dump-$what.json" 2>"$EV/05-topology/dump-$what.err"; then
    ok "labctl emulation dump $what"
  else
    bad "labctl emulation dump $what (see dump-$what.err)"
  fi
done

if "$LABCTL" emulation down 2>&1 | tee "$EV/01-lifecycle/labctl-down.log"; then
  ok "labctl emulation down (self-verified clean)"
else
  bad "labctl emulation down"
fi

# ------------------------------------------- Phase B: full validation run ----
printf '\n=== SMOKE PHASE B: diamond_runtime.py all (lifecycle+faults+packet) ===\n'
RAW="$EV/01-lifecycle/all-run.raw.log"
cd "$REPO"
docker run --rm --name "$EMU-smoke" --privileged --network host \
  -e SHELL=/bin/bash \
  -v /var/run/openvswitch:/var/run/openvswitch \
  -v "$REPO/topology:/lab/topology:ro" \
  -v "$REPO/emulation:/lab/emulation:ro" \
  --entrypoint bash "$IMG" \
  -c 'timeout -k 15 900 python3 -u /lab/emulation/diamond_runtime.py all 2>&1; echo "RUNTIME_EXIT=$?"' \
  > "$RAW" 2>&1
rc=$?
tail -n 3 "$RAW" | sed 's/^/  /'
if [[ $rc -eq 0 ]] && grep -q '^PHASE4 RESULT: PASS' "$RAW"; then
  ok "runtime all: PASS (asserts below)"
else
  bad "runtime all: FAIL (exit $rc; see $RAW)"
fi
grep '^ASSERT' "$RAW" | sed 's/^/  /' || true

# Extract JSON evidence blocks from the raw log.
python3 - "$RAW" "$EV" <<'PYEOF'
import json, os, re, sys
raw, ev = sys.argv[1], sys.argv[2]
text = open(raw).read()
blocks = re.findall(r"===PHASE4-([A-Za-z0-9_-]+)-BEGIN===\n(.*?)\n===PHASE4-\1-END===",
                    text, re.S)
outdir = {
    "baseline-topology": "05-topology", "baseline-ports": "05-topology",
    "baseline-monitors": "01-lifecycle",
    "lifecycle-during": "01-lifecycle", "lifecycle-monitor": "01-lifecycle",
    "lifecycle-released": "01-lifecycle", "lifecycle-recreated": "01-lifecycle",
    "lifecycle-result": "01-lifecycle",
    "fault-linkdown": "02-faults", "fault-linkup": "02-faults",
    "fault-impairment": "02-faults", "fault-impairment-restored": "02-faults",
    "packet-iperf": "03-packet",
    "pre-teardown-surface": "04-leak", "veth-cleanup": "04-leak",
    "post-teardown-surface": "04-leak", "summary": "01-lifecycle",
    "run-start": "01-lifecycle", "final-state": "01-lifecycle",
}
os.makedirs(f"{ev}/02-faults", exist_ok=True)
for name, body in blocks:
    d = outdir.get(name, "01-lifecycle")
    path = f"{ev}/{d}/{name}.json"
    try:
        json.loads(body)  # validate before writing
    except Exception as e:
        print(f"  extract WARN: {name}: invalid JSON ({e}) — written raw")
    with open(path, "w") as f:
        f.write(body + "\n")
    print(f"  extracted {name} -> {path}")
PYEOF

# --------------------------------------------- Phase C: post-run leaks ------
printf '\n=== SMOKE PHASE C: post-run leak verification ===\n'
capture_leak "10-after-runtime-stop.txt"
post_veths=$(ip -o link show type veth 2>/dev/null | grep -cE ':(R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)' || true)
post_brs=$(sudo -n ovs-vsctl list-br 2>/dev/null | grep -cE '^(R[1-4]|T-R[1-4])$' || true)
post_nss=$(sudo -n ip netns list 2>/dev/null | grep -cE '^(R[1-4]|T-R[1-4]|H-R[1-4])' || true)
post_ctrs=$(docker ps -a --format '{{.Names}}' | grep -cE "^${EMU}" || true)
[[ "${post_veths:-0}" == "0" ]] && ok "no lab veths after runtime stop" || bad "lab veths remain: $post_veths"
[[ "${post_brs:-0}" == "0" ]]  && ok "no lab OVS bridges after runtime stop" || bad "lab bridges remain: $post_brs"
[[ "${post_nss:-0}" == "0" ]]  && ok "no lab netns after runtime stop" || bad "lab netns remain: $post_nss"
[[ "${post_ctrs:-0}" == "0" ]] && ok "no emulation containers after runtime stop" || bad "containers remain: $post_ctrs"

# G4: also clean after 'labctl down' (when the compose stack env exists).
if [[ -f "$REPO/.env" ]]; then
  if "$LABCTL" down 2>&1 | tee "$EV/04-leak/labctl-down.log"; then
    ok "labctl down (compose stack)"
    capture_leak "20-after-labctl-down.txt"
  else
    bad "labctl down"
  fi
else
  printf 'NOTE: no .env — skipping labctl down (emulation-only verification)\n'
fi

# ---------------------------------------------------------------- summary ---
printf '\n=== SMOKE SUMMARY: %d PASS / %d FAIL ===\n' "$PASS" "$FAIL"
if [[ $FAIL -gt 0 ]]; then
  printf 'SMOKE RESULT: FAIL\n'
  printf 'HINT: inspect %s; manual cleanup: labctl emulation down; then\n' "$EV"
  printf '      for v in $(ip -o link | awk -F": " '"'"'$2 ~ /^(R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)/ {print $2}'"'"' | cut -d@ -f1); do sudo ip link del "$v"; done\n'
  exit 1
fi
printf 'SMOKE RESULT: PASS\n'
exit 0