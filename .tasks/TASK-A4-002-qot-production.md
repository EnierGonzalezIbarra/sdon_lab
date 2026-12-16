# Task brief: TASK-A4-002 — Production QoT model set + worker (Phase 6)

**Task ID:** TASK-A4-002
**Owner agent:** A4 (continuation — you built the spike worker, contract, lock, and the
10-test suite; Phase 6 is "Owner: A4" per the plan)
**Why it is needed:** Plan Phase 6 / gate G6. The spike proved the mechanism; Phase 6
productionizes it: versioned+hashed model set, declared modulation modes, the plan's exact
request/response contract, snapshot stability, and the full §6.5 validation suite against
the production worker on the FINAL canonical topology.

## Dependencies / inputs

- Plan file: "## Phase 6" (§6.1 model inputs, §6.2 modulation modes, §6.3 worker contract
  with the exact request/response examples, §6.4 dynamic state + CLI caveat, §6.5
  validation suite items 1-10, gate G6).
- Your spike output (merged): `qot/` (contract.py, worker.py, worker_http.py, schema,
  hashed locks), `models/gnpy/` (spike configs + provenance README),
  `evidence/spikes/gnpy-v3/` (all spike evidence; your §6.5-mapped tests live in
  `qot/tests/test_qot_validation_suite.py`).
- A2's FINAL topology (merged, post schema-fix): `topology/reference-diamond.yaml` +
  `topology/generated/gnpy/reference-diamond.network.json` + the provenance sidecar +
  `topology/SCHEMA.md`. Use the CURRENT committed artifacts at your branch point (the
  fixture hash changed during the schema fix — cite the new one).
- Host: read `evidence/environment/codespaces-01/assessment.md`. 4 vCPU; keep footprint
  modest. Do NOT start ONOS or mn containers (A3 is concurrently on Phase 5 in another
  worktree — disjoint paths by construction; do not touch adapters/ or onos/).

## Files owned

In YOUR worktree: `qot/` (you own your spike code — evolve it; keep the locked deps),
`models/gnpy/` (production model set), `evidence/phase6/`, tests under `qot/tests/`.
READ-ONLY: everything else (topology/, adapters/, infra/, compose.yaml, docs/runbook.md,
scripts/, evidence/spikes/, evidence/phase2..5/, plan, .tasks/). If a topology artifact is
insufficient for your model set, report to A0 — do not regenerate it yourself.

## Implementation steps (plan Phase 6, expanded)

1. Baseline: your spike env/lock still installs clean (`qot/requirements.lock.txt` +
   test lock); `import gnpy` + CLI checks; record versions. Re-run your spike test suite
   as a regression baseline before changes.
2. Model set (§6.1), all versioned + hashed (SHA-256 manifest under `models/gnpy/`):
   - GNPy equipment library reference = pinned 3.0.1 example data (cite
     evidence/spikes/gnpy-v3/inputs/SHA256SUMS.txt hashes; do not copy-fork upstream
     files unless the schema needs it — reference + hash).
   - Topology JSON = the generated canonical network artifact (cite A2's artifact hash;
     your model set references it, never duplicates it).
   - Service request templates (R1→R4 primary + alternative-route templates; the two
     principal routes exist in the fixture).
   - Spectrum definitions (the fixture's fixed grid: 8 × 50 GHz, declared C-band window —
     cite the fixture, do not restate numbers by hand).
   - Simulation parameters (documented, default-vs-override table).
   - Transceiver modes + receiver profiles (§6.2 below).
   - Output schema + test fixtures (your contract schema, extended per step 4).
3. Modulation modes (§6.2): declare TWO modes minimum — QPSK and a higher-order mode
   (16-QAM preferred; if the pinned baseline/example data lacks a cited 16-QAM profile,
   introduce it as a clearly-labelled SYNTHETIC study assumption per §6.2/§3.3 rules and
   say so). Each mode: explicit baud rate, bit rate, roll-off, minimum spacing, launch/
   channel power constraints, required performance criteria — values copied from a cited
   equipment profile or labelled synthetic. `detailed_rx` per §6.2 (k1, k2, BER-threshold
   linear, rx-ref-channel-power-dbm, snr_trx_db_0.1nm, snr_prx_db_0.1nm) — reuse your
   spike's provenance approach (upstream fixture-verbatim baseline + labelled synthetic
   HS variant); remember ADR-002 §5.1: rx-ref-channel-power-dbm is documented-but-
   unconsumed in 3.0.1 — state that, don't fake consumption.
4. Contract reconciliation (§6.3): the plan's example REQUEST carries `topology_id`,
   `topology_sha256`, `active_services_snapshot_sha256`, `source`, `destination`,
   `candidate_path`, `spectrum{center_frequency_hz,slot_width_hz}`, `transceiver_mode`,
   `directionality`. Compare with your spike request schema; implement the plan's fields
   (or document precise deviations with rationale in ADR-002 amendment). Response schema
   stays your §6.3 contract (nulls semantic, never fabricated). Add units + metric
   definitions references to the schema documentation (plan requirement).
5. Dynamic state (§6.4): your `active_spectrum` mechanism is the stateful worker the plan
   requires ("A4 must either implement a stateful GNPy worker ... or prove a correct
   state-refresh strategy using the CLI" — you chose the worker; productionize it). Add
   the snapshot-stability test: SAME active-service snapshot → SAME result (hash-compare
   raw outputs). Define the `active_services_snapshot_sha256` semantics (what is hashed,
   over which canonical serialization) and document it.
6. Validation suite (§6.5 items 1-10): map EVERY item to a test running against the
   PRODUCTION worker on the FINAL topology (your spike suite mapped 1-10 already — extend
   it: reference-route stability on the canonical fixture, sensitivity directions, mode
   ordering rejection, rx-power violation, BER-threshold direction both ways, removed-link
   unselectable, invalid/missing receiver params → explicit error or OSNR-only, schema
   validation, model-hash metadata). Item 4 (higher-order rejected before lower-order when
   receiver feasibility requires) is new relative to your spike — implement it.
7. Worker hardening as needed for production use (error semantics, bounded payloads,
   concurrency note — your spike serialises by lock; keep that and document it). No new
   dependencies without justification (lock stays hashed).
8. Evidence under `evidence/phase6/`: model-set manifest + hashes, mode declarations with
   provenance, contract diff (spike→production), snapshot-stability runs, full suite
   output, COMMANDS.md. Preserve failures.
9. Commit on your branch. No merge/push.

## Commands to execute (minimum)

- lock install + import checks; your test suite (before + after)
- worker HTTP runs on the canonical topology (both routes, both modes)
- snapshot-stability + sensitivity runs

## Expected outputs

Production model set (hashed), two declared modes, reconciled contract, snapshot-stable
stateful worker, full §6.5 suite green, G6 evidence.

## Automated tests

`qot/tests/` full suite green (one documented command); §6.5 items 1-10 each traceable to
a named test.

## Acceptance criteria (plan G6 + this task's slice)

- [ ] Worker returns deterministic, typed, machine-readable results for known paths on
      the FINAL canonical topology.
- [ ] All output metrics have clear definitions + provenance (schema docs + §6.1 manifest).
- [ ] Tests confirm expected response to controlled impairments (§6.5 items 1-10, named).
- [ ] Two modulation modes declared with explicit parameters + provenance (cited or
      labelled synthetic); detailed_rx fields present per §6.2 (with the 3.0.1
      rx-ref-power caveat stated).
- [ ] Same active-service snapshot → same result (proven, hashed).
- [ ] Contract matches plan §6.3 request/response (or deviations documented in ADR-002
      amendment); no fabricated metrics; nulls semantic.
- [ ] Locks stay hashed; no unjustifyed new deps; cleanup verified.

## Evidence to retain

Manifests, hashes, runs, diffs, suite outputs. Preserve failures.

## Known risks / unresolved questions

- 16-QAM profile sourcing: if no cited profile exists in the pinned baseline, synthetic
  labelling is the compliant path (§3.3/§6.2) — do not dress synthetic values as vendor
  data.
- A2's schema fix changes the fixture hash mid-flight: cite the version present at your
  branch point; if you need a regeneration mid-task, STOP and report to A0.
- Concurrency: serialised evaluation is your documented design; A5 (Phase 7) must respect
  it — note it in the handoff.

## Commit / branch

New branch `a4-qot-production` from current `a0-orchestration` HEAD (post schema-fix) in
a NEW worktree created by A0. A0 merges after review.

## Handoff notes to A0

Report: G6 criterion-by-criterion status + evidence paths, model-set manifest summary,
mode declarations, contract reconciliation result, snapshot-stability proof, suite results
(items 1-10 → test names), concurrency note for A5, contradictions/decisions needed.