# evidence/phase7/ — TASK-A5-001 (Phase 7 / gate G7) reproduction commands

Every file under this tree was produced by the commands below (or by
`./scripts/labctl orchestrate test`, which runs the same flow). Branch
`a5-orchestrator`; the orchestrator runs on the HOST with system `python3`
(3.12) and talks to the adapter / gnpy worker / emulator over HTTP — compose.yaml
is untouched. Stack preconditions: `labctl up` + `labctl adapter up`.

## 0. Preconditions (host + stack + worker identity)

```bash
./scripts/labctl up                       # compose stack + lab OARs ACTIVE
./scripts/labctl adapter up               # Phase 5 adapter (northbound :8090)
curl -sf http://127.0.0.1:8077/health | jq .   # gnpy worker: topology diamond-v1
                                               # + pinned model sha256 (the suite
                                               # REFUSES to run on a stale worker)
```

## 1. One-command suite (unit + integration + CLI roundtrip + leak)

```bash
./scripts/labctl orchestrate test        # = orchestrator/tests/phase7_suite.sh
```

Non-zero exit on any FAIL. Wipes + regenerates `evidence/phase7/` each run
(EXCEPT this COMMANDS.md). The orchestrator ledger is moved aside to
`runtime/orchestrator/orchestrator.db.prev` so each run's events/manifests are
self-contained; the adapter events file is truncated. Failed runs: preserve by
copying out before re-running — the suite never hides a failure.

## 2. Individual steps (what the suite runs, in order)

```bash
# --- unit tests (offline: NO stack needed) ---
python3 -m pytest orchestrator/tests/test_unit.py -q
#   state machine edges (incl. CANDIDATES_COMPUTED -> BLOCKED_QOT/BLOCKED_SPECTRUM
#   and the never-HTTP-200-alone structure: ACTIVE only from PROVISIONING),
#   fixed-grid maths + off-grid rejection (plan §6.3 example 193.1 THz),
#   K=min(K,available) semantics, first-fit + continuity, declared cost
#   formula incl. nulls-semantic margin term, UNIQUE(link,slot) double-
#   reservation guard + released-frees-slot, policy nulls-semantic,
#   snapshot hash vs qot.contract, mode allowlist == evidence/phase6/MODES.md.

# --- integration tests (LIVE stack; each writes its own evidence dir) ---
python3 -m pytest orchestrator/tests/test_integration.py -v
#   02-grid            off-grid demand -> BLOCKED_INVALID (ADR-002 §14.7)
#   03-qot-infeasible  declared policy (min_osnr_db 25.0 > real 21.9) ->
#                      BLOCKED_QOT with REAL-metric reasons; manifest records
#                      the effective policy override
#   04-happy           submit -> ACTIVE (adapter PROVISIONED + emulator signal
#                      + full §7.1 event chain) -> release -> RELEASED
#   05-contention      §7.5: two requests barrier-synchronised at the
#                      reservation step; exactly one ACTIVE, one BLOCKED_SPECTRUM
#                      (holder identified); no duplicate slot assignment; the
#                      loser never reaches the adapter
#   06-rollback        §7.6: REAL fault injection (adapter POST /faults
#                      mid_fail) -> PROVISION_FAILED -> cleanup recorded ->
#                      RELEASED; emulator back to baseline (no partial state)
#   07-reconcile-ghost  DB ACTIVE vs world lost (out-of-band adapter DELETE) ->
#                      DEGRADED -> RESTORING -> re-provision with a NEW cid ->
#                      RESTORED
#   07-reconcile-orphan live adapter path unknown to the DB -> cancelled
#                      (admission is the only sanctioned lifecycle)
#   08-reconcile-coherent clean ledger + clean world -> no-op, verdict coherent

# --- CLI surface (labctl orchestrate = passthrough to orchestrator/cli.py) ---
./scripts/labctl orchestrate submit --request-id cli-09 --source T-R1 --destination T-R4
./scripts/labctl orchestrate release --request-id cli-09
./scripts/labctl orchestrate probe          # worker identity + real per-mode table
./scripts/labctl orchestrate reconcile      # §7.6 restart reconciliation
./scripts/labctl orchestrate status         # ledger dump

# --- world cross-references (by correlation_id == request_id) ---
curl -sf http://127.0.0.1:8090/api/v1/paths/cli-09 | jq .            # adapter state
curl -sf 'http://127.0.0.1:8080/monitor?monitor=T-R4-monitor' | jq . # emulator signal
curl -sf http://127.0.0.1:8090/api/v1/state | jq .                   # rules + onos view
curl -sf -u onos:rocks \
     http://127.0.0.1:8181/onos/v1/network/configuration/devices | jq 'keys'
     # ONOS-native state = the 4 registered ROADM subjects (A0-ratified:
     # reconciliation targets netcfg registrations, NEVER intents — none exist)

# --- ledger dumps (SQLite: runtime/orchestrator/orchestrator.db) ---
sqlite3 runtime/orchestrator/orchestrator.db \
  'SELECT request_id,previous_state,new_state,reason FROM events ORDER BY id'
sqlite3 runtime/orchestrator/orchestrator.db \
  'SELECT mode,slot,feasible,rejection_reasons_json FROM qot_evaluations'
```

## 3. Directory map

| Dir | Contents |
|---|---|
| `00-preconditions/` | ONOS apps, worker health (identity hashes), adapter health |
| `01-baseline/` | adapter state, monitor/rules/netcfg baselines, OVS bridge surface |
| `02-grid/` | off-grid rejection result + event chain (pytest) |
| `03-qot-infeasible/` | BLOCKED_QOT result, real-metric evaluations, manifest policy (pytest) |
| `04-happy/` | ACTIVE result, adapter record, monitor, DB rows, event chain (pytest) |
| `05-contention/` | winner/loser, live reservations on the contested slot, cleanup (pytest) |
| `06-rollback/` | PROVISION_FAILED -> RELEASED, cleanup actions, rules-after (pytest) |
| `07-reconcile-ghost/` | restore report with new cid, DB after (pytest) |
| `07-reconcile-orphan/` | orphan-cancel report (pytest) |
| `08-reconcile-coherent/` | no-op report (pytest) |
| `09-test-logs/` | pytest unit + integration outputs (transcripts) |
| `10-cli-roundtrip/` | submit/release/probe/reconcile/status JSON + world cross-refs |
| `11-events/` | events JSONL, qot_evaluations, run manifests, requests/services/reservations, adapter events + CLI cross-ref |
| `12-leak/` | ledger live-state query, adapter state, monitor, fault mode |
| `13-teardown/` | adapter down, compose down, host leak surface (containers / OVS bridges / veths) |
| `SUMMARY.txt` | PASS/FAIL counts + RESULT |

## 5. Teardown (after the suite passed)

```bash
bash orchestrator/tests/teardown_capture.sh
# doctor baseline (captured; with the stack already up its port-in-use
# checks are expected to "fail" — that IS the running stack), then
# labctl adapter down -> labctl down, each followed by host leak-surface
# checks: no adapter container, no lab OVS bridges, no lab veths.
# Final DB check (python3, no sqlite3 CLI needed):
python3 -c "import sqlite3; c=sqlite3.connect('runtime/orchestrator/orchestrator.db'); \
print([c.execute(q).fetchone()[0] for q in (
  \"SELECT COUNT(*) FROM reservations WHERE state IN ('reserved','active','quarantined')\",
  \"SELECT COUNT(*) FROM services WHERE state IN ('active','degraded')\",
  \"SELECT COUNT(*) FROM requests WHERE state NOT IN ('RELEASED','RESTORED','BLOCKED_INVALID','BLOCKED_NO_ROUTE','BLOCKED_QOT','BLOCKED_SPECTRUM')\")])"
# -> [0, 0, 0]
```

## 4. Notes

- **No mocks anywhere.** Failures are produced only through the adapter's real
  `POST /faults` API (`mid_fail` = failure after real partial state). QoT numbers
  are the real gnpy worker's; the QoT-infeasible demo uses a DECLARED policy
  threshold (min_osnr_db 25.0) that the real evaluation violates (real osnr
  21.9 dB) — the diamond is margin-rich, so nothing is fabricated.
- **Nulls-semantic**: OSNR-only modes (q_margin/ber null) are never asked for
  q_margin/BER; policy thresholds apply only to metrics the worker produced.
- **KNOWN WORKER LIMITATION (reported to A0)**: mode `sdon-lab-trx/QPSK-32GBd`
  (non-RX) returned HTTP 500 (`'Transceiver' object has no attribute
  'raw_snr_tot'`) on first invocation after worker startup during development;
  later probes passed. Any such error is recorded as a `qot_error` row in
  `qot_evaluations` (evidence preserved) and the pipeline continues to the next
  mode — it is never silently retried away.
- Reconciliation targets: the 4 ROADM device registrations in ONOS netcfg +
  adapter `/state` + emulator dumps — NEVER intents (none exist; A0-ratified).
- Credentials: only the ONOS image's documented public default onos/rocks.
  No secrets committed.
- Failures are preserved: the suite never deletes a FAIL capture; re-running
  regenerates the tree (copy out anything you want to keep first).
