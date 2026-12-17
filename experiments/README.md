# experiments/ — Phase 8 fault protocol + injection harness (TASK-A6-001) + Phase 9 pilot (TASK-A6-002)

Owner: A6 (Phase 8 part 1; Phase 9 pilot TASK-A6-002). Everything here is
injection + measurement + schema + the evidence pilot — **no restoration
logic** (that is A5's TASK-A5-002; the Phase 9 pilot REUSES it read-only).

## Contents

| Path | What |
|---|---|
| `instances/F-P8-00{1..5}.json` | Fault protocol instances (one per injection), validated against `observability/fault_protocol.schema.json` |
| `samples/` | Measurement-record samples (validator positive case): `F-P8-001.measurement.json` (Phase 8 shape, WITHOUT `t_provision_completed`) + `F-P8-001.measurement.p9.json` (Phase 9 shape WITH it — the pair is the backward-compatibility proof). `samples/canonical/` = canonical event samples (validator positive case). |
| `fault_inject.py` | The injection harness (types 1–4; subcommands `all`, `probe`, `type4`, `selfcheck`) |
| `interruption_probe.py` | `probe-icmp-echo-v1` — the defined dataplane probe for "service interruption duration" |
| `p9_pilot.py` | The Phase 9 pilot run (gate G9): re-runs A5's phase8b happy restoration THROUGH the evidence subsystem (`observability/run_store.py`), producing one sealed run dir under `evidence/runs/`. Preconditions fail hard (never skip); FAILED runs are preserved with status + reason. |
| `campaign/PROTOCOL.md` | Phase 10 campaign protocol (TASK-A6-003 design; **REVISION 2 = TASK-A6-004, Option B scope — BUILD COMPLETE, no execution under the build task**): capability baseline (every claim cited), E0-E7 IN/OUT decisions, per-experiment protocols, workload model (E[hold]=15 s measured revision), build deltas BD-1..BD-4, G10 reproducibility, risks. Option A text kept as documented fallback. |
| `campaign/CATALOG.yaml` | Machine-readable catalog v2 (authoritative for IDs, levels, seeds, run counts): `EXP-P10-000..007`, workload model, statistics rules, A7-reproduction story. Stdlib-parseable (`observability/yamlmini.py` subset); schema-validated by `campaign/validate_catalog.py`. |
| `campaign/run_campaign.py` | The G10 single-command campaign runner (one run per catalog ID + seed): preconditions (fail hard; BD-1/BD-2 preflight) → RunStore create → collect → derived analysis → manifest (+ traffic facts) → finalize. FAILED runs keep everything + reason. |
| `campaign/workload.py` | Seeded traffic generator (stdlib `random.Random(seed)`; Poisson arrivals + exponential holding, E[hold]=15 s revision) + the fixed blocking counting rule + run statistics. `--selfcheck`. |
| `campaign/make_variant_model.py` | Variant topology artifacts for the E1/E2 sweeps (canonical fixture → declared impairment deltas, both direction fibers; delta record + sha256 pair). `--selfcheck`. |
| `campaign/e1_sweep_executor.py` | In-container offline QoT sweep executor (`docker compose run gnpy`; same `build_evaluator` constructor as the live worker). |
| `campaign/analysis/` | Versioned deterministic analysis scripts (e0/e1/e2/e3/e4/e6 + `common.py`): CSV/JSON outputs, provenance sidecars, no clock values — sealed-dir-alone reproduction (A7). |
| `campaign/tests/` | Campaign unit tests (workload determinism + sampler counts, variant artifacts, analysis on synthetic fixtures + byte-identical reanalysis, catalog schema, runner pure helpers). Wired into `tests.sh` step 5. |
| `tests.sh` | The ONE-COMMAND test suite (validator positive + negative, harness selfcheck, probe selfcheck, campaign unit tests; stdlib-only, no lab; non-zero on failure). The Phase 9 suite (`observability/tests.sh`) runs this inside it. |

## Fault types → mechanisms (plan §Phase 8)

| # | Type | Instance | Surface | Mechanism |
|---|---|---|---|---|
| 1 | Fiber/span cut | F-P8-001 (target L-R2-R4) | in_process_mn | ROADM WSS cross-connect rule removal + re-propagation (`net['R2'].connect(1,2,channels=[1],action='remove')` + `turn_on`). **Optical-level**: the gOSNR monitor responds (signal disappears). NOT L2 `ip link set down` — A2 documented L2 events do not reach optical reception (`evidence/phase4/02-faults/fault-linkdown.json`). A literal fiber removal (`mn delLink`) is empirically NOT an optical cut at this pin — propagation is rule/reference-driven (`probe` subcommand, support finding). |
| 2 | EDFA impairment | F-P8-002 (A-R1-R2, −4 dB) | in_process_mn | Declared gain change via the A2-proven mechanism: `spanamp.mock_amp_gain_adjust(gain)` + terminal `turn_on()` re-propagation. REST `/setgain` is dead code at this pin (HTTP 500; `setgainCmd` dereferences nonexistent attributes) and the adapter's `set_gain()` has no HTTP surface. Precedent numbers: −32.451 → −36.451 dB power, gOSNR 26.799 → 24.541 (`evidence/phase4/02-faults/fault-impairment.json`). |
| 3 | ROADM / terminal unavailability | F-P8-003 (ROADM R2), F-P8-005 (terminal T-R4) | in_process_mn | Node reset (`net['R2'].reset()` == REST `/reset?node=R2` code path). **Support finding: IMPLEMENTED**, with documented pin artifacts: (a) a reset CASCADES downstream — resetting R2 clears R4's switch_table **and** T-R4's rx association (`model.rx_to_channel → {}`; rules-only recovery leaves the receiver unconfigured → blocked → dataplane down — diagnosed 2026-12-17); recovery reinstalls downstream rules **and** re-associates the receiver (`net['T-R4'].connect(ethPort=1, wdmPort=2, channel=1)`); (b) a node crash/power-off simulation is NOT available (no node-down primitive; `/disconnect` handler absent — HTTP 404). Terminal variant: reset clears the rx association; recovery = rx re-association, fallback = full release+recreate (the run records which path was used). |
| 4 | Control-channel interruption | F-P8-004 | adapter_nb | Adapter TEST-ONLY `POST /api/v1/faults {"mode":"sb_down"}` (egress rewired to `127.0.0.1:9`, genuine TCP refused — no simulated sleeps). **Kept separate from optical faults**: optical propagation continues (direct emulator REST monitor keeps reporting gOSNR ~26.799 during the fault); only the adapter↔emulator control path breaks. Clear: `{"mode":"none"}`. |

## Experiment IDs (reserved; Phase 9 owns the full run directory)

- Fault instance IDs: `F-P8-<n>` (n = 001..999), reserved for Phase 8. Current:
  F-P8-001..005 (see table above).
- Experiment IDs: `EXP-P8-<n>`, reserved for Phase 8. Current assignment:
  - `EXP-P8-001` Type-1 span-cut injection run (evidence `01-type1-span-cut/`)
  - `EXP-P8-002` Type-2 EDFA impairment run (`02-type2-edfa-gain/`)
  - `EXP-P8-003` Type-3 node-unavailability runs (`03-type3-node-unavailable/`)
  - `EXP-P8-004` Type-4 control-channel run (`04-type4-control-channel/`)
  - `EXP-P8-005` Type-1 support-finding probe (delLink semantics; writes into `01-type1-span-cut/`)
- Experiment IDs: `EXP-P10-<nn>`, registered for the Phase 10 campaign
  (TASK-A6-003 design; **REVISION 2 = TASK-A6-004 Option B scope — build
  complete, NO execution under the build task**; execution is a separate
  dispatch and preflights the BD-1/BD-2 surfaces). nn maps 1:1 to plan
  experiments E0-E7:
  - `EXP-P10-000` E0 baseline/repeatability — **IN** (also the A7-reproduction target, seed 1)
  - `EXP-P10-001` E1 impairment-aware routing — **IN (Option B: full live policy comparison**; layers a/b1/b2/d; layer c retired; b2/d gated on BD-2)
  - `EXP-P10-002` E2 modulation adaptation — **IN** (feasibility boundary + mode-choice; blocking leg is E3 scope)
  - `EXP-P10-003` E3 contention/blocking — **IN (Option B: full routing × spectrum grid**; levels {6, 9} Erlangs; A=6 reference arm + A=9 4-cell grid; E[hold]=15 s revision; gated on BD-1+BD-2)
  - `EXP-P10-004` E4 fiber cut/restoration — **IN** (single proven cut, 5 physical runs; expansion = BD-3)
  - `EXP-P10-005` E5 amplifier impairment — **OUT** (no end-to-end impairment surface; revisit condition in catalog)
  - `EXP-P10-006` E6 model consistency/sensitivity — **IN** (offline-capable cross-model comparison)
  - `EXP-P10-007` E7 scale-out — **OUT** (fixed fixture behind the identity-hash chain; plan defers)
  Authoritative definitions: `campaign/CATALOG.yaml`; rationale:
  `campaign/PROTOCOL.md`. Run-id convention: `p10-e<nn>-s<seed>-<UTC stamp>`.
- Run-directory convention — **IMPLEMENTED by Phase 9** (TASK-A6-002):
  completed runs live under `evidence/runs/<run_id>/` with the full §9.1
  layout (auto-derived manifest, environment/inputs/snapshots/logs, raw/
  canonical events, versioned derived/, SHA256SUMS, sealed). API:
  `observability/run_store.py`; contract: `observability/DATA_DICTIONARY.md`
  §4. The Phase 8 `evidence/phase8/NN-<name>/` captures stay as-is (history);
  the Phase 9 pilot ingests A5's driver output into a run dir verbatim.
  Experiment IDs for the pilot: `p9-pilot-001` (run ids
  `p9-pilot-<UTC stamp>`).

## Running the harness (SEQUENCING IS HARD)

Two mn nets cannot coexist: OVS bridge names (R1..R4, T-R1..T-R4) live in the
shared host netns, and the net lifecycle's `mn -c` deletes ALL OVS bridges.
The live mn net is owned by the adapter process. Therefore:

```bash
# 0. environment (from repo root)
cp .env.example .env                      # if not already done
./scripts/labctl up                       # compose stack (OVS modules: scripts/host/load-ovs-kernel-modules.sh after a devcontainer restart)
./scripts/labctl adapter up               # live stack (baseline capture happens HERE)

# 1. Type 4 (control channel) — against the LIVE adapter stack:
python3 experiments/fault_inject.py type4 --evidence-root evidence/phase8

# 2. Bring the adapter down (removes orphaned lab bridges/veths):
./scripts/labctl adapter down

# 3. Types 1-3 + support probe — inside the emulator image context:
docker run --rm --privileged --network host \
  -v /var/run/openvswitch:/var/run/openvswitch \
  -v "$PWD/topology:/lab/topology:ro" \
  -v "$PWD/emulation:/lab/emulation:ro" \
  -v "$PWD/observability:/lab/observability:ro" \
  -v "$PWD/experiments:/lab/experiments:ro" \
  -v "$PWD/evidence/phase8:/lab/evidence-phase8" \
  -e PHASE8_IMAGE_IDENTITY="$(docker images --no-trunc --format '{{.ID}}' sdon-lab/optical-emulator:local)" \
  --entrypoint python3 sdon-lab/optical-emulator:local \
  /lab/experiments/fault_inject.py all --evidence-root /lab/evidence-phase8 --hold-s 10
# ... same image context, subcommand `probe` for the delLink support finding:
#   /lab/experiments/fault_inject.py probe --evidence-root /lab/evidence-phase8

# 4. Restore the live stack:
./scripts/labctl adapter up
./scripts/labctl adapter status
```

Env overrides: `FAULT_INJECT_EMULATION_DIR` (default `<repo>/emulation`; in the
container set `/lab/emulation`), `FAULT_INJECT_OBSERVABILITY_DIR` (default
`<repo>/observability`), `PHASE8_MN_ARTIFACT` / `PHASE4_FIXTURE` (A2 runtime
overrides, inherited).

## Interruption probe (probe-icmp-echo-v1) — declaration for A5

**Chosen tool: ping** (Phase 4 used ping + iperf v2; the plan says choose one).
Why: per-probe timing without a server process, stdlib-parseable output, and
the loss/recovery points ARE the interruption boundaries (iperf v2 gives
aggregate throughput windows — coarser boundaries — and needs a daemon).

- **Path:** ICMP echo `H-R1 (10.0.0.1) → H-R4 (10.0.0.4)` across the reference
  lightpath dataplane (terminal eth port 1 of T-R1 / T-R4 — the Phase 4
  packet-side scaffolding, same hosts/addresses as `emulation/diamond_runtime.py`).
- **One probe** = one `ping -c 1 -W <timeout_s> <dst>`; the send timestamp is
  recorded BEFORE the command as a dual pair (`mono_ns` + `utc`).
- **Defaults:** `count=20`, `interval_s=0.5`, `timeout_s=1.0`,
  `loss_threshold=3`. **Cadence (A0-ratified deviation):** restoration runs
  use 0.1 s interval/timeout (A5 driver default, A0-ratified at the
  TASK-A5-002 handoff) — a failed ping consumes its full `-W` timeout, so
  at 1.0 s a sub-2 s restoration outage can fall below the ≥3-loss
  qualification floor. Definition + qualification UNCHANGED; params declared
  per record (`probe.params`) + per run (manifest `measurement.
  probe_cadence_ruling`; `DATA_DICTIONARY.md` §3.2).
- **Measurement points:** per-probe `{seq, t_mono_ns, t_utc, ok, rtt_ms}`.
  Interruption start = first lost probe of the first QUALIFYING episode
  (≥ `loss_threshold` consecutive losses; sub-threshold blips are noise).
  Recovery = first successful probe after that episode.
  `service_interruption_duration_ms = recovery_mono_ns − first_loss_mono_ns`
  (monotonic only; UTC pairs recorded for correlation).
- **A5 invocation:**
  - importable: `from interruption_probe import probe_net, summarize` →
    `probe_net(net, count=..., interval_s=..., stop_event=...)` on any live mn
    net object (the harness runs it in a background thread across the
    inject→clear window so loss onset AND recovery land in one stream);
  - standalone CLI: `python3 experiments/interruption_probe.py --count 20`
    (builds the harness-style net; requires the adapter DOWN).
- **Caveat for A5:** the packet-side hosts (H-R1..H-R4) exist only in
  harness-style nets — the ADAPTER's net has no hosts. If A5's restoration
  tests must probe the adapter stack, either extend the adapter scaffolding
  (A5's call; report the missing surface to A0 rather than patching adapters/)
  or run the probe in a harness-style net.

## Upstream quirks this harness encodes (A2 bug list, mn-optical@7ba048f)

1. REST `/rules?node=X` → HTTP 500 → rules read in-process (`model.switch_table`).
2. REST `/setgain` dead code → `mock_amp_gain_adjust` + `turn_on` (type 2).
3. `connect()` always installs a mirror rule; `delete_switch_rule` refuses
   rules whose in_port carries no live signal → mirror orphans survive
   removals (dead entries; the full release sweep cleans them — A2 `lightpath_release`).
4. Amp names carry direction prefixes: canonical `A-R1-R2` is live as
   `R1-R2-A-R1-R2` (harness uses the live name; adapter's `amp_name_map`
   accepts both forms but has no HTTP surface).
5. `/disconnect` route exists but `restDisconnectHandler` is absent → HTTP 404.
6. `mn delLink` does not cut optical propagation (rule/reference-driven model)
   → type 1 uses WSS cross-connect removal (support finding evidence in
   `01-type1-span-cut/90-support-finding-delLink.json`).

## Tests (one command)

```bash
./experiments/tests.sh
```

Validator positive (all instances + samples), validator negative (invalid
instance MUST be rejected), harness selfcheck (no lab), probe logic selfcheck,
Phase 10 campaign unit tests (stdlib; tmpdir fixtures; no lab).
Exit non-zero on any failure. Lab runs are the evidence runs (commands in
`evidence/phase8/COMMANDS.md`).
