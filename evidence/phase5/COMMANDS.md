# evidence/phase5/ — TASK-A3-002 (Phase 5 / gate G5) reproduction commands

Every file under this tree was produced by the commands below (or by
`./scripts/labctl adapter test`, which runs the same flow). Branch
`a3-onos-integration`; stack: `labctl up` (compose, digest-pinned ONOS 2.7.0 +
prebuilt optical-emulator image); adapter: `adapters/onos/lab_adapter.py` in the
ad-hoc privileged container `sdon-lab-adapter` (shared-netns pattern; compose.yaml
untouched).

## 0. Preconditions (host + stack)

```bash
lsmod | grep '^openvswitch' || scripts/host/load-ovs-kernel-modules.sh
cp .env.example .env                      # digest pins (runbook step 1)
./scripts/labctl doctor                   # PASS expected (32 checks)
./scripts/labctl up                       # compose up + idempotent OAR ensure
./scripts/labctl status                   # all services healthy
```

Note (preserved failure): the first doctor run of the day FAILED once inside
preflight's isolated Mininet-Optical source check on a transient Ubuntu mirror
sync error (`Packages.gz` size mismatch, "Mirror sync in progress?"); the retry
PASSED 32/32 with no host change. Both preflight reports are retained under
`runtime/preflight/` (gitignored) — the failure was infrastructure, not host
qualification.

## 1. One-command suite (integration + 5 robustness scenarios + rollback + leak)

```bash
./scripts/labctl adapter test        # = adapters/onos/phase5_suite.sh
```

Non-zero exit on any FAIL. Wipes + regenerates `evidence/phase5/` each run.
Sections map 1:1 to the numbered directories below.

## 2. Individual steps (what the suite runs, in order)

```bash
# --- adapter lifecycle ---
./scripts/labctl adapter up          # create+start sdon-lab-adapter; waits for
                                     # northbound health AND emulator REST /nodes
./scripts/labctl adapter status      # container + health + path-state summary

# --- app inventory (REST + CLI) ---
curl -sf -u onos:rocks http://127.0.0.1:8181/onos/v1/applications | jq .
./scripts/labctl adapter cli 'bundle:list'
./scripts/labctl adapter cli 'oe-config show-nodes'     # emulator reads FROM ONOS
./scripts/labctl adapter cli 'oe-config show-links'
./scripts/labctl adapter cli 'oe-config show-ports T-R1'

# --- integration: one request -> verified both sides ---
curl -sf -X POST -H 'Content-Type: application/json' \
     -d '{"correlation_id":"int-03","source":"T-R1","destination":"T-R4","slot":1}' \
     http://127.0.0.1:8090/api/v1/paths
curl -sf http://127.0.0.1:8090/api/v1/paths/int-03 | jq .          # state machine
curl -sf http://127.0.0.1:8080/monitor?monitor=T-R4-monitor | jq . # emulator signal
curl -sf http://127.0.0.1:8090/api/v1/state | jq .emulator.rules   # cross-connects
curl -sf -u onos:rocks \
     http://127.0.0.1:8181/onos/v1/network/configuration/devices | jq 'keys'  # 4 registered ROADM subjects (ONOS-native state)
curl -s  -o /dev/null -w '%{http_code}\n' \
     'http://127.0.0.1:8080/rules?node=R1'                          # 500 (bug 1)

# --- idempotent re-submission ---
curl -s -X POST -H 'Content-Type: application/json' \
     -d '{"correlation_id":"int-03","source":"T-R1","destination":"T-R4","slot":1}' \
     http://127.0.0.1:8090/api/v1/paths          # -> {"duplicate": true, ...}

# --- cancellation ---
curl -sf -X DELETE http://127.0.0.1:8090/api/v1/paths/int-03 | jq .

# --- fault injection (TEST-ONLY) + bounded failures + rollback diffs ---
curl -sf -X POST -H 'Content-Type: application/json' -d '{"mode":"timeout"}' \
     http://127.0.0.1:8090/api/v1/faults
curl -s  -X POST -H 'Content-Type: application/json' \
     -d '{"correlation_id":"to-06","source":"T-R1","destination":"T-R4","slot":1}' \
     http://127.0.0.1:8090/api/v1/paths
curl -sf http://127.0.0.1:8090/api/v1/paths/to-06 | jq .           # FAILED + rollback
curl -sf -X POST -H 'Content-Type: application/json' -d '{"mode":"none"}' \
     http://127.0.0.1:8090/api/v1/faults
# (mid_fail / sb_down variants: same shape, modes "mid_fail" / "sb_down")

# --- controller restart + reconciliation (runbook §9 semantics) ---
docker restart "$(docker compose ps -q onos)"
# wait for authenticated REST 200, then:
grep -E 'ONOS_DOWN|ONOS_RECOVERED|ONOS_RECONCILED' runtime/emulator/events.jsonl
curl -sf -u onos:rocks \
     http://127.0.0.1:8181/onos/v1/network/configuration/devices | jq 'keys'  # intact across restart (volume + reconciler re-push)

# --- audit events ---
cat runtime/emulator/events.jsonl              # ts + correlation_id + reason lines
curl -sf 'http://127.0.0.1:8090/api/v1/events?limit=500' | jq .

# --- teardown + leak verification (Phase 4 leak-surface pattern) ---
./scripts/labctl adapter down
./scripts/labctl adapter leaks                 # bridges / netns / lab veths / containers
./scripts/labctl down                          # full stack teardown
sudo ovs-vsctl list-br                         # no lab bridges remain
```

## 3. Directory map

| Dir | Contents |
|---|---|
| `00-preconditions/` | ONOS apps at start, OVS bridge baseline |
| `01-baseline/` | adapter up log, baseline state dump, device-registration observation, ONOS devices/netcfg baseline, emulator nodes/links/monitor baseline |
| `02-app-inventory/` | FULL app id/state table, Karaf CLI captures (bundle:list, oe-config show-*), optical/device CLI exploration |
| `03-integration/` | request/response, final record, state+events, monitor/rules verification, `/rules` 500 capture, ONOS record readback, apps after |
| `04-idempotent/` | duplicate request, state/rules diff, provisioning-cycle count |
| `05-cancel/` | cancel response, rules-vs-baseline diff, monitor cleared, ONOS record |
| `06-timeout/` | fault on/off, bounded FAILED record + rollback steps, baseline diff, mid_fail partial-rollback |
| `07-southbound/` | sb_down FAILED record, baseline diff, zombie-state check |
| `08-controller-restart/` | provisioned record, restart log, ONOS healthy wait, reconcile events, record + emulator diff, devices/apps after |
| `09-events/` | events.jsonl copy + API capture (audit trail) |
| `10-leak/` | adapter down + leak surface (containers/bridges/veths/netns) |
| `11-teardown/` | labctl down + final leak surface |
| `SUMMARY.txt` | PASS/FAIL counts + RESULT |

## 4. Notes

- Upstream-bug workarounds exercised (encoded in `lab_adapter.py`, NOT
  rediscovered): REST `/rules` 500 → in-process `switch_table`; `/setgain` dead
  code → in-process gain + name mapping; mirror-rule sweep on release (dest→source
  order); mn `/tmp` deletion → events under `/lab/runtime`. Full table:
  `adapters/onos/README.md`.
- Credentials: only the ONOS image's documented public default onos/rocks;
  emulator REST has no auth. No secrets committed.
- Failures are preserved: the suite never deletes a FAIL capture; re-running
  regenerates the tree (copy out anything you want to keep first).
