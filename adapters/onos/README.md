# `adapters/onos/` — Mininet-Optical ↔ ONOS 2.7.0 translation adapter (Phase 5 production)

Status: **implemented** (TASK-A3-002, gate G5). Rationale/decision:
`docs/decisions/ADR-001-onos-version.md` (adopted + Amendments A1–A3).
Verification: `evidence/phase5/` (COMMANDS.md reproduces every step; one-command
suite: `./scripts/labctl adapter test`).

The spike-time interface sketch that lived here is superseded by this file.

## Architecture

```
                       ┌────────────────────────────────────────────────────┐
                       │ adapter container (privileged, --network host)     │
  A5 orchestrator      │  sdon-lab-adapter  (adapters/onos/lab_adapter.py)  │
  (future)  ───────────►  northbound API 127.0.0.1:8090/api/v1              │
                       │    │  state machine PENDING/PROVISIONING/          │
                       │    │  PROVISIONED/FAILED/CANCELLED + audit events  │
                       │    ▼                                               │
                       │  EmulatorClient ──REST──► mnoptical RestServer     │
                       │    (proven call set)        localhost:8080         │
                       │    │                        │                      │
                       │    │ in-process fallbacks   ▼                      │
                       │    │ for /rules + /setgain  DiamondTopo (generated │
                       │    ▼ (bug workarounds)      mn artifact, ro mount) │
                       │  OnosSync ───────REST──► ONOS 2.7.0 (127.0.0.1:8181│
                       │    device registr.   shared netns; Karaf :8101) │
                       │    in netcfg "devices" cls                                  │
                       └────────────────────────────────────────────────────┘
```

One process, inside the emulator container (ADR-001 Amendment A2): it hosts the
reference-diamond topology (generated mn artifact — single source of truth), the
mnoptical REST server, and the northbound API. Why: the two upstream-broken emulator
surfaces (`/rules` → HTTP 500, `/setgain` → dead code) can only be worked around
in-process. All other emulator operations go through the **proven REST call set**
(`/nodes`, `/links`, `/ports`, `/connect`, `/turn_on`, `/reset`, `/monitor`), so the
REST surface stays exercised end to end.

## Deployment contract (proven pattern; compose.yaml untouched)

- `scripts/labctl adapter up|down|status|provision|cancel|dump|events|faults|cli|leaks|test`
  (additive labctl group, TASK-A3-002).
- Ad-hoc privileged container `sdon-lab-adapter`, `--network host`, host OVS socket
  mount, `topology/` read-only, `runtime/emulator/` ↔ `/lab/runtime` (events file).
- Emulator REST stays loopback-bound (`localhost:8080`, runbook §5); the shared
  devcontainer netns makes it reachable from the host. No published ports, no 6653.
- ONOS runs via `labctl up` (compose); `labctl up` owns the two lab OARs
  (`ensure_oars`, runbook §9). The adapter only verifies app state and reconciles.

## Northbound interface (the "documented controller interface" — for A5)

Base URL: `http://127.0.0.1:8090/api/v1` (loopback-only inside the shared netns;
no auth — lab-only surface, same trust level as the emulator REST).

### `POST /paths` — submit a provisioning request

```json
{"correlation_id": "ord-42", "source": "T-R1", "destination": "T-R4", "slot": 1}
```

- `correlation_id`: caller-chosen request identity (idempotency key; ledger key).
- `source`/`destination`: terminal names from the inventory (route table below).
- `slot`: 1-based index into the inventory's `allowed_center_frequencies_hz`
  (slot 1 = 191.35 THz, 50 GHz grid; `freq_hz` is echoed in the record).
- `route` (optional, Phase 8b): route-variant suffix, e.g. `"via-r3"` selects
  the R3 alternate direction. Omitted = canonical route (backward compatible).

Responses: `202 {"correlation_id","state":"PENDING"}` (accepted, async);
`200 {"duplicate": true, "record": {...}}` (idempotent re-submission — same
cid+params; state untouched); `409` (same cid, different params); `400` (invalid
source/dest/slot — validated at the boundary).

### `GET /paths/<cid>` — the observable state out

```json
{
  "correlation_id": "ord-42", "source": "T-R1", "destination": "T-R4",
  "slot": 1, "channel": 1, "freq_hz": 191350000000000,
  "route": [["R1", 3, 1], ["R2", 1, 2], ["R4", 1, 3]],
  "state": "PROVISIONED",
  "created_utc": "...", "updated_utc": "...", "reason": "...",
  "onos_sync": "OK",
  "verify": {"monitor": "T-R4-monitor", "signal": {...}, "rules": {...}}
}
```

State machine (ADR-001 Amendment A1 — the documented substitute for ONOS intents):

```
PENDING -> PROVISIONING -> PROVISIONED
                       \-> FAILED   (rollback verified + auditable event)
PROVISIONED --DELETE--> CANCELLED   (emulator released; per-request state is adapter-side)
```

`PROVISIONED` is only ever reached after BOTH verifications (never HTTP-200-alone):
(a) emulator — receiver monitor shows the signal (`/monitor?monitor=<dst>-monitor`)
AND ROADM cross-connect rules present (in-process `switch_table`; REST `/rules` is
upstream-broken), (b) ONOS — the device registrations read back from ONOS's netcfg
`devices` class via ONOS REST (ADR-001 amendment A4). If ONOS is unreachable at
completion time, `onos_sync` is `DEFERRED` and the reconciler re-pushes the device
registrations on recovery (`ONOS_RECONCILED` event) — the emulator path is still
verified before `PROVISIONED`.

### `DELETE /paths/<cid>` — cancel

Releases the emulator path (rules removed dest→source, mirror rules swept, terminals
reset), state `CANCELLED`. In-flight requests roll back
(`CANCELLED` after rollback). ONOS-side device registrations are inventory-level
and unaffected by request lifecycle.

### `GET /state` — full dump (rollback/verification diffs)

`{adapter, paths, onos, emulator}` — includes the in-process ROADM rules snapshot,
monitor metadata, ONOS app/device views, fault mode, inventory sha256. The suite
diffs this between scenarios to prove clean rollback.

### `GET /events?limit=N` + events file — auditable events

One JSON object per line, appended + flushed to `/lab/runtime/events.jsonl`
(host: `runtime/emulator/events.jsonl`):

```json
{"ts_utc":"2026-12-16T19:00:00Z","correlation_id":"ord-42","event":"PATH_PROVISIONED","state":"PROVISIONED","reason":"emulator + ONOS state verified"}
```

Failure events always carry `reason` + UTC timestamp (`PATH_FAILED`,
`ROLLBACK_DONE` with per-step results, `ONOS_SYNC_FAILED`, ...). **This file is the
ledger source for A5** — `correlation_id` is the ledger key.

### `POST /probe` — dataplane probe (Phase 8b amendment, experiment surface)

```json
{"count": 40, "interval_s": 0.5, "src_host": "H-R1", "dst_ip": "10.0.0.4"}
```

Runs A6's `probe-icmp-echo-v1` (`experiments/interruption_probe.py`, which the
phase8b launcher docker-cp's into the adapter container at `/opt`) across the
in-net probe hosts of the phase8b topology artifact
(`orchestrator/experiments/diamond-hosts-mn.py` — canonical diamond + H-R1/H-R4).
Returns `probe_net`'s full result `{definition, params, measurements,
per_probe}`; `measurements` already applies A6's `summarize()` semantics
(first qualifying loss episode ≥ `loss_threshold`; interruption = recovery −
first_loss, mono_ns). The request blocks for ~`count × interval_s` seconds.

Not part of the Phase 7 northbound contract: a plain `labctl adapter up`
deployment never calls it (and returns `503` if the probe module is absent).
Added solely for G8 failover verification ("never RESTORED without emulator +
probe verification").

### `POST /faults` — TEST-ONLY fault injection (robustness suite)

`{"mode": "none|sb_down|timeout|mid_fail"}` — rewires `EmulatorClient` to REAL
failure modes (no simulated sleeps): `sb_down` → connection-refused port; `timeout`
→ RFC5737 blackhole address (genuine socket timeout, bounded by `EMU_CALL_TIMEOUT`);
`mid_fail` → fails after real partial state exists (terminals connected, no ROADM
rules) to prove rollback of partials. Never use outside tests.

### `POST /shutdown` — graceful stop (mn cleanup + final event)

## QoT seam + ledger seam (A5 inserts WITHOUT reworking adapter code)

- `Adapter.qot_gate(request)` — called before any emulator mutation; Phase 5 default
  is passthrough (`{"decision": "PASS", ...}`) because Phase 5 does NOT call QoT
  (G6/G7 wire the real gate). A5 replaces this hook (or wraps the northbound
  endpoint with admission) — contract: `{"decision": "PASS"|"FAIL", "reason": str}`;
  a FAIL decision produces `FAILED` + event, no emulator side effects.
- Ledger: every transition (including failures/cancel/reconcile) is an event line
  keyed by `correlation_id` (above). A5's ledger can consume `/events` or the file.

## Route table (current limitation, documented)

| source | destination | route variant | ROADM route (in→out ports) |
|---|---|---|---|
| T-R1 | T-R4 | *(canonical)* | R1(3→1), R2(1→2), R4(1→3) |
| T-R4 | T-R1 | *(canonical)* | R4(3→1), R2(2→1), R1(1→3) |
| T-R1 | T-R4 | `via-r3` | R1(3→2), R3(1→2), R4(2→3) |
| T-R4 | T-R1 | `via-r3` | R4(3→2), R3(2→1), R1(2→3) |

Other pairs fail cleanly (`400`, no state created). Multi-route/multi-lightpath is a
later phase: the mirror-rule sweep is only proven safe for a single lightpath
(brief risks; ADR-001 Amendment A3).

### Amendment (Phase 8b, TASK-A5-002 / G8 failover)

The `via-r3` variants are the R3 alternate directions (spans L-R1-R3 +
L-R3-R4). They exist solely so the restoration sequence can re-route an
ACTIVE service when a span on the canonical path (L-R2-R4 for the reference
service) is cut. Selection is the optional `route` field on `POST /paths`
(`"route": "via-r3"`); omitted = canonical, so Phase 7 callers are
unchanged. The record echoes `route_variant`. Single-lightpath serialization
and the mirror-sweep semantics are unchanged — failover *replaces* the
canonical path (release old, provision alternate, serialized), it never runs
two lightpaths at once. Port numbers verified against
`topology/generated/onos/reference-diamond-inventory.json`.

## Upstream-bug workarounds (encoded, not rediscovered — evidence/phase4/COMMANDS.md §7)

| # | Bug (mnoptical@7ba048f) | Workaround in `lab_adapter.py` |
|---|---|---|
| 1 | REST `/rules?node=X` → HTTP 500 (`restRulesHandler` TypeError, dataplane.py:503) | `rules_snapshot()` reads `model.switch_table` in-process; `rules_rest()` kept to document the 500 at runtime |
| 2 | REST `/setgain` + `setgainCmd` dead code (unguarded deref + nonexistent functions) | `set_gain()` → `Amplifier.mock_amp_gain_adjust()` + terminal `turn_on()` re-propagation (A2 pattern) |
| 3 | `ROADM.connect()` orphan MIRROR rules; `delete_switch_rule()` refuses them | `sweep_mirror_rules()` after removals (dest→source order; A2 all4/all5) |
| 4 | Amplifier names get direction prefixes (`A-R1-R2` → `R1-R2-A-R1-R2`) | `amp_name_map` derived from the generated artifact's embedded EXPECTED graph; `set_gain` accepts either form |
| 5 | mn deletes `/tmp/*.log` every invocation | no state under `/tmp`; events go to `/lab/runtime` (bind mount) |

## ONOS-side surfaces used

- App state: `GET /onos/v1/applications` (lab apps `org.onosproject.drivers.opticalemulator.roadm`,
  `org.onosproject.emulatorConfig.app` must be ACTIVE — installed by `labctl up`).
- Path records: per-request state lives in the adapter state machine + audit
  events (the controller-side substitute, ADR-001 A1/A4), queryable via the
  northbound (`GET /api/v1/paths/<cid>`) and `GET /api/v1/events`. Custom netcfg
  subject classes are NOT possible on ONOS 2.7.0 via REST (runtime-proven:
  404 `subjectClassKey not found`; classes register via OSGi provider bundles
  only — ADR-001 amendment A4).
- Devices (ONOS-native persistent state): the 4 diamond ROADMs registered via
  restsb netcfg into ONOS's `devices` class (`driver:
  opticalemulator-roadm-rest`, `testUrl` → emulator REST), queryable with
  `GET /onos/v1/network/configuration/devices/rest:127.0.0.1:900X`, persisted in
  the `onos_state` volume, re-pushed by the reconciler after ONOS restarts.
  **Recorded as-is**: the stub driver yields its 6 hardcoded ODU4 ports — NOT the
  emulator's ports; the committed inventory is the real port reference
  (ADR-001 Amendment A1).
- Karaf CLI (SSH :8101, onos/rocks public default, `HostKeyAlgorithms=+ssh-rsa`):
  `labctl adapter cli '<cmd>'` — used for `oe-config show-nodes/show-links/show-ports`
  (emulator source reads from inside ONOS) + `bundle:list` (app state). ONOS 2.7 has
  no native device-list CLI; ONOS-side device/record state is verified via ONOS REST.

## Known limitations

- Single lightpath at a time (serialized provisioning; mirror-sweep safety).
- Route table has the two canonical T-R1↔T-R4 directions plus the Phase 8b
  `via-r3` failover alternates (see amendment above).
- Fault injection rewires the client (real network failures), not the server.
- Adapter restart loses in-memory path records (events file is the audit trail);
  ONOS device registrations survive (volume) — after an adapter restart,
  re-provision deliberately (the reconciler re-pushes registrations, not paths).
