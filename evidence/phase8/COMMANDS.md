# evidence/phase8/COMMANDS.md — verbatim commands for the Phase 8 part-1 runs

Task: TASK-A6-001 (fault protocol + injection harness + measurement schema).
Branch `a6-fault-protocol` @ 2b49ba7. All runs 2026-12-17 (UTC).
Evidence convention: raw captures under NN-<name>/ as JSON + this file records
the verbatim commands. Failures are preserved, not re-run away (see §harness
iterations).

## 0. Environment (00-environment/)

```bash
cp .env.example .env                      # (env file was absent; created per brief step 1)
./scripts/labctl up                       # compose stack healthy (onos/emulator/gnpy/prom/grafana)
./scripts/labctl adapter up               # adapter up; NB 127.0.0.1:8090, emulator REST 127.0.0.1:8080
# environment metadata capture:
{ docker --version; docker images --digests | grep -E "optical-emulator|onos|gnpy";
  sudo -n ovs-vsctl --version | head -1; sudo -n ovs-vsctl list-br;
  uname -r; lsmod | grep -E "^openvswitch|^nsh|^nf_conncount";
  git log --oneline -1; git branch --show-current; docker ps --format '{{.Names}} {{.Status}}'; } \
  > evidence/phase8/00-environment/environment.txt
```

Baseline (live adapter stack, reference lightpath T-R1→T-R4 slot 1,
correlation_id p8probe-021002, state PROVISIONED):

```bash
curl -sf -X POST -H 'Content-Type: application/json' \
  -d '{"correlation_id":"p8probe-021002","source":"T-R1","destination":"T-R4","slot":1}' \
  http://127.0.0.1:8090/api/v1/paths
# -> {"correlation_id":"p8probe-021002","state":"PENDING"} ... state=PROVISIONED
curl -sf "http://127.0.0.1:8080/monitor?monitor=T-R4-monitor" \
  > evidence/phase8/00-environment/live-stack-baseline-monitor.json
# ch1: gOSNR 26.79895683611416 dB, power 0.0005686675778657097 W (-32.451 dBm),
#      OSNR 27.525864226621874 dB @ 191.35 THz  (== Phase 4 precedent)
curl -sf http://127.0.0.1:8090/api/v1/state > .../live-stack-baseline-state.json (summary)
```

## 0b. Upstream surface probes (00-environment/upstream-surface-probes/)

On the LIVE adapter stack (see that dir's README.md for interpretation):

```bash
EMU=http://127.0.0.1:8080; NB=http://127.0.0.1:8090/api/v1
# dead surfaces (Type-2 / link-removal support findings):
curl -s -o setgain-500.html    -w "HTTP %{http_code}\n" "$EMU/setgain?amplifier=A-R1-R2&gain=16"     # HTTP 500
curl -s -o disconnect-404.html -w "HTTP %{http_code}\n" "$EMU/disconnect?node=R2&port1=1&port2=2&channels=1"  # HTTP 404
# WSS rule removal (Type-1 mechanism preview, reversible):
curl -sf "$EMU/connect?node=R2&port1=1&port2=2&channels=1&action=remove"   # -> OK      (02a)
curl -sf "$EMU/turn_on?node=T-R1" >/dev/null
curl -sf "$EMU/monitor?monitor=T-R4-monitor"                                # -> {"osnr":{}} (02b: monitor RESPONDS)
curl -sf "$NB/state" | jq '.emulator.rules'                                  # R2 reduced to mirror (02c)
curl -sf "$EMU/connect?node=R2&port1=1&port2=2&channels=1"                   # -> OK (reinstall) (03a)
curl -sf "$EMU/turn_on?node=T-R1" >/dev/null
curl -sf "$EMU/monitor?monitor=T-R4-monitor"                                  # == baseline bit-for-bit (03b, diff-verified)
# ROADM reset (Type-3 preview, cascade artifact):
curl -sf "$EMU/reset?node=R2"                                                 # -> OK (04a)
curl -sf "$EMU/turn_on?node=T-R1" >/dev/null
curl -sf "$EMU/monitor?monitor=T-R4-monitor"                                  # {"osnr":{}} (04b)
curl -sf "$NB/state" | jq '.emulator.rules'                                   # R2 {} AND R4 {} — cascade (04c)
# full recovery:
curl -sf "$EMU/connect?node=R2&port1=1&port2=2&channels=1"
curl -sf "$EMU/connect?node=R2&port1=2&port2=1&channels=1"
curl -sf "$EMU/connect?node=R4&port1=1&port2=3&channels=1"
curl -sf "$EMU/connect?node=R4&port1=3&port2=1&channels=1"
curl -sf "$EMU/turn_on?node=T-R1" >/dev/null
curl -sf "$EMU/monitor?monitor=T-R4-monitor" > 05-after-r2reset-monitor.json  # == baseline (diff-verified)
```

## 1. Type 4 — control-channel interruption (04-type4-control-channel/) — EXP-P8-004

Adapter UP (live stack). Harness subcommand (stdlib HTTP; the instance's
command_sequence is executed verbatim against the adapter NB):

```bash
python3 experiments/fault_inject.py type4 --evidence-root evidence/phase8 --hold-s 10
# POST /api/v1/faults {"mode":"sb_down"}  -> inject (FAULT_SET event)
# captures: adapter /state (fault_mode, emu_rest :9, monitors_error = genuine
#           connection refused), DIRECT emulator monitor during sb_down
#           (gOSNR 26.799 — optical propagation CONTINUES: separation proof),
#           events tail (FAULT_SET rows), then {"mode":"none"} -> clear.
# RESULT: PASS (all 5 criteria; see type4-04-measurement.json criteria_results)
```

## 2. Types 1-3 + support probe (01/02/03 dirs) — EXP-P8-001..003, 005

SEQUENCING (hard): the adapter must be DOWN — two mn nets cannot coexist
(shared host netns bridge names R1..R4/T-R1..T-R4) and the harness net
lifecycle's `mn -c` deletes ALL OVS bridges.

```bash
./scripts/labctl adapter down      # "adapter: down complete — no lab bridges/container remain"
# verify: sudo -n ovs-vsctl list-br -> (empty); no lab veths

# harness run (types 1-3 in ONE net lifetime; inside the emulator image context):
docker run --rm --privileged --network host \
  -v /var/run/openvswitch:/var/run/openvswitch \
  -v "$PWD/topology:/lab/topology:ro" \
  -v "$PWD/emulation:/lab/emulation:ro" \
  -v "$PWD/observability:/lab/observability:ro" \
  -v "$PWD/experiments:/lab/experiments:ro" \
  -v "$PWD/evidence/phase8:/lab/evidence-phase8" \
  -e PHASE8_IMAGE_IDENTITY="sdon-lab/optical-emulator:local 98a09763fdf1" \
  --entrypoint python3 sdon-lab/optical-emulator:local \
  /lab/experiments/fault_inject.py all --evidence-root /lab/evidence-phase8 --hold-s 10

# delLink support finding (Type-1; own net lifetime — delLink is irreversible):
# same docker run line, subcommand:
#   /lab/experiments/fault_inject.py probe --evidence-root /lab/evidence-phase8

./scripts/labctl adapter up && ./scripts/labctl adapter status   # restore live stack
```

RESULTS (run 6 = the evidence run; `00-run/harness-run-6.log`):

- **Type 1 span cut (F-P8-001) — PASS (5/5 criteria).** WSS cross-connect
  removal at R2 + re-propagation ⇒ T-R4-monitor ch1 GONE during fault
  (`{"osnr":{}}` — the gOSNR monitor RESPONDS); background probe recorded a
  real interruption window (first_loss→recovery, ~10 s hold); after clear:
  monitor bit-for-bit == baseline, rules == baseline, ping RC=0.
  (`01-type1-span-cut/`)
- **Type 2 EDFA impairment (F-P8-002) — PASS (4/4 criteria).** −4 dB on
  live amp `R1-R2-A-R1-R2`: power −32.451 → −36.451 dB (drop exactly 4.0),
  gOSNR 26.799 → 24.541 (drop 2.258 — matches the Phase 4 precedent to the
  third decimal); ping stayed UP during the fault (impairment ≠ cut);
  restored: power −32.451, gain 16.0 == original. (`02-type2-edfa-gain/`)
- **Type 3 node unavailable (F-P8-003 ROADM R2 / F-P8-005 terminal T-R4) —
  PASS.** Support finding: IMPLEMENTED via reset, with the documented cascade
  artifact (rules + T-R4 rx association; recovery path recorded in the
  evidence as `rules_reinstall_plus_rx_reassociation`; receiver back to
  failedChannels=[] and ping up). Terminal variant recovered via the NATURAL
  path (rx re-association; fallback not needed). (`03-type3-node-unavailable/`)
- **Type 4 control channel (F-P8-004) — PASS (5/5 criteria), run against the
  live adapter stack (§1).** (`04-type4-control-channel/`)
- **Type-1 support probe (delLink) — finding captured.** `net.delLink` does
  NOT cut optical propagation at mnoptical@7ba048f (monitors keep reporting;
  packet side dies) — the WSS cross-connect removal is the optical-level cut
  surface that monitors observe. (`01-type1-span-cut/90-support-finding-delLink.json`)
- Teardown leak-free: harness post-teardown surface empty (no bridges/veths);
  live stack restored afterward (baseline monitor bit-for-bit;
  `06-teardown/teardown-verification.json`).

Harness code iterations (runs 1-5) are preserved under `00-run/`
(`harness-run-2.log` … `harness-run-6.log`, archived captures) — see the
"Harness iterations" section below for each failure and its fix.

## 3. Validator + selfchecks (05-validator/)

```bash
./experiments/tests.sh > evidence/phase8/05-validator/tests-sh-output.txt 2>&1
# 1/4 validator positive (5 instances + sample)  2/4 validator negative
# (invalid instances MUST be rejected)           3/4 harness selfcheck
# 4/4 probe logic selfcheck                      -> TESTS: PASS, exit 0
python3 observability/validate_schemas.py --negative > evidence/phase8/05-validator/validator-negative.txt
```

## Harness iterations (failures preserved per brief)

- Run 1 of `fault_inject.py all` (2026-12-17 ~02:25 UTC) crashed BEFORE any
  injection: `AttributeError: 'str' object has no attribute 'write'` —
  `_pre_checks(dr, net, ev, label)` called with swapped args
  (`_pre_checks(dr, net, "type1", ev)`). Code bug, not a lab failure; fixed
  (signature reordered), teardown of run 1 verified leak-free
  (post-teardown OVS bridges: []; lab veths: none). The crashed run's stdout
  log was not preserved (overwritten by the re-run redirect); the traceback
  is recorded in the task commit history.
- Run 2 (~02:3x UTC) crashed MID type-1 after inject+during captures were
  written: `AssertionError` in `mininet.node.Node.sendCmd` — the background
  probe thread (pinging H-R1 every 0.5 s) raced the main thread's
  `dr.ping_wait(net, "H-R1", ...)` after clear; mn `Node.cmd` is per-node
  serial (`assert self.shell and not self.waiting`). The same crash then
  propagated into the `finally` teardown (`net.stop()` died on the wedged
  H-R1 shell), so `mn -c` never ran and 8 lab bridges leaked (verified with
  `ovs-vsctl list-br`; cleaned before run 3). Two fixes: (a) the probe thread
  is now stopped/joined BEFORE any further H-R1 node command in both
  type-1 and type-3-ROADM; (b) teardown wraps `net.stop()` in try/except so
  the `mn -c` fallback always runs (`cmd_all` + `cmd_probe`). Full run-2
  stdout preserved: `00-run/harness-run-2.log`.
- Run 3 (~02:4x UTC) died at net BUILD (before any injection):
  `RTNETLINK answers: File exists` on `ip link add name R1-wdm1 ...` —
  run-2's crashed teardown had leaked 18 lab veths onto the host
  (verified: `ip -o link | grep -E '(R[1-4]|T-R[1-4]|H-R[1-4])-(wdm|eth)'`).
  Two fixes in the harness: (a) `scrub_lab_veths()` runs after `cleanup()`
  before every build (the A2 helper `diamond_runtime.cleanup_lab_veths()`
  additionally requires the literal 'veth' in the `ip -o link` line, which
  named lab veths lack — 'R2-wdm1@R1-wdm1: ...' — so it misses these;
  diamond_runtime is read-only for A6, so the harness owns its own scrub);
  (b) teardown now uses the harness scrub for its post-check too. Run-3 log:
  `00-run/harness-run-3.log`.
- Run 4 (~03:0x UTC) completed all four type runs but FAILED 0/4 criteria —
  root cause: `cmd_all` never called `lightpath_create`; the harness ran
  every type against an EMPTY net (baseline monitors all `{}`, baseline
  rules all `{}` — see `01-type1-span-cut/type1-00-baseline.json`). Code
  bug, not a lab failure. Fix: `cmd_all` now provisions the reference
  lightpath after canonical verify and ABORTS (exit 2, `precondition-failed`
  evidence) if the baseline has no signal — a run without a real baseline is
  worse than no run. Run-4 log: `00-run/harness-run-4.log`.
- Run 5 (~03:1x UTC) completed all four type runs: 3/4 PASS. Type 1, 2, and
  terminal-3 all green (type-2 numbers reproduce the Phase 4 precedent
  exactly: power −32.451 → −36.451 → −32.451 dB, gOSNR drop 2.258 dB).
  Type-3 ROADM (F-P8-003) failed PF-4: after clear, monitor + rules were
  back to baseline but the T-R4 receiver kept failedChannels=[(1, 2)] and
  ping stayed down. Diagnosis (live in-container experiment,
  /scratch/diag-type3.py): the reset CASCADE also clears T-R4's rx
  association (`model.rx_to_channel → {}`), so rules-only recovery leaves
  the receiver unconfigured → `receiver_callback` success=False → terminal
  `block()` → dataplane down. Fix: recovery now re-associates the receiver
  (`net['T-R4'].connect(ethPort=1, wdmPort=2, channel=1)`) — verified:
  "receiving … Success! gOSNR 26.798957" → unblock → ping up. F-P8-003's
  clear_method command_sequence updated to match. Run-5 log:
  `00-run/harness-run-5.log`.
- Run 6: the evidence run (commands above).
