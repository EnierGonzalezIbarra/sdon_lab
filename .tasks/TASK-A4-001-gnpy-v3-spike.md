# Task brief: TASK-A4-001 — GNPy v3 QoT/BER feasibility spike

**Task ID:** TASK-A4-001
**Owner agent:** A4 (QoT/GNPy) — subagent, own git worktree + branch `spike/a4-gnpy`
**Why it is needed:** Plan Phase 1B / gate G1 and §1.4. The orchestrator's admission control
depends on a proven, deterministic, machine-readable GNPy v3 integration contract. The plan
forbids assuming `oopt-gnpy-api` compatibility and requires comparing integration options
before ADR-002 is written.

## Dependencies / inputs

- Host: codespaces-01 (read `evidence/environment/codespaces-01/assessment.md` first).
  4 vCPU / 15.6 GiB RAM — keep containers modest.
- Verified in preflight: `pip install gnpy==3.0.0` imports cleanly in `python:3.11-slim`.
- Upstream facts established by A0 at briefing time (re-verify, do not trust blindly):
  - Git tags: `v3.0` (commit ee1f924dc1e9d078553dfe280b70d31a1ac7a31f) and `v3.0.1` exist;
    PyPI has 3.0.0 and 3.0.1. The plan says "GNPy v3.0 as the initial candidate"; you must
    decide 3.0.0 vs 3.0.1, pin the exact tag/commit, and record the decision + rationale.
  - Example data ships inside the package at `gnpy/example-data/`
    (CLI `gnpy-example-data` prints the dir). Key files: `meshTopologyExampleV2.json` +
    `meshTopologyExampleV2_services.json`, `eqpt_config.json`, `edfa_example_network.json`,
    `initial_spectrum1.json`, CORONET topologies, Sweden_OpenROADM examples.
  - Console scripts: `gnpy-path-request`, `gnpy-transmission-example`, `gnpy-example-data`.
    `gnpy-path-request` options include `-o FILE.(json|csv)`, `-bi` (bidirectional demands),
    `-sa` (spectrum policy — "first_fit only for now"), `--redesign-per-request`.
  - `oopt-gnpy-api` HTTP service lists API v1.0.x compatible with GNPy 2.14 — per plan §1.4
    it is NOT assumed compatible with v3; evaluate direct Python API vs CLI subprocess vs
    project-owned worker in ADR-002.
- Plan file: `sdon_ai_agent_handoff_plan.md` — sections 1.4, 1B, 6, 8 (TASK-A4-001), 5.2.

## Files owned

In YOUR worktree: `qot/` (worker + schemas + tests), `models/gnpy/` (spike configs),
`adapters/gnpy/` (spike drafts), `evidence/spikes/gnpy-v3/`,
`docs/decisions/ADR-002-gnpy-integration.md` (draft), and a lockfile proposal
(`qot/requirements.lock.txt` or uv lock — record resolved versions + hashes).
Do NOT touch `compose.yaml`, `scripts/preflight-ubuntu.sh`, or other agents' paths.

## Implementation steps

1. Set up: confirm you are in your own worktree on branch `spike/a4-gnpy`.
2. Environment: create a Python 3.11+ environment (uv is available on the host; or a
   `python:3.12-slim` container to match the lab's containerized approach). Install the
   chosen GNPy version; resolve and LOCK all dependencies (exact versions + hashes). Record
   Python, NumPy, SciPy, NetworkX versions. Verify `import gnpy` and CLI availability.
3. Official example run: using the pinned GNPy's bundled example data, run a path-request
   scenario (`gnpy-path-request <topology> <services> --equipment <eqpt> -o <out.json>`) and
   a transmission example (`gnpy-transmission-example <topology> --show-channels -o <out.json>`).
   Preserve the exact input files (copy into your evidence dir) and their SHA-256.
4. Receiver-aware mode: add/extend one transceiver mode with `detailed_rx` (k1, k2,
   BER-threshold linear, rx-ref-channel-power-dbm, snr_trx_db_0.1nm, snr_prx_db_0.1nm) per
   plan §6.2 and the GNPy JSON docs (docs/json.rst in the pinned tag). Validate the output
   contains receiver-aware BER / Q-margin fields. If valid receiver data cannot be sourced,
   define a clearly-labelled synthetic profile and say so.
5. Sensitivity checks (plan §1B step 6 / §6.5 items 2-3): increase one fiber's attenuation
   and confirm QoT degrades; increase an amplifier noise figure and confirm computed noise
   performance degrades. Capture before/after JSON.
6. Dynamic-state question (plan §6.4): determine how currently-active channels/spectrum are
   represented when evaluating an additional request. Test the exact mechanism you will
   propose for the orchestrator (e.g. initial spectrum file + `--redesign-per-request`, or
   direct library calls with a network state carrying active channels). Document what works
   and what the CLI cannot do (its allocation is first-come/first-served, not an online
   optimizer).
7. Integration option comparison for ADR-002: implement the SAME single-path QoT evaluation
   three ways where feasible — (a) direct Python API call in-process, (b) CLI subprocess with
   JSON parse, (c) a minimal project-owned worker stub (HTTP or local service) — measure
   latency/robustness, and recommend one. The typed result contract must follow plan §6.3
   (schema_version, request_id, candidate_path, mode, feasible, osnr_db, gsnr_db,
   pre_fec_ber, q_margin_db, received_power_dbm, rejection_reasons, gnpy_version,
   model_sha256, raw_result_file). Fields GNPy does not produce MUST be null, never invented.
8. Determinism: run the identical input twice; diff the outputs; document numerical stability
   (plan §6.5 item 1).
9. Write `docs/decisions/ADR-002-gnpy-integration.md` (draft): chosen GNPy version + commit,
   dependency lock summary, integration comparison table, recommendation, CLI caveats,
   receiver-parameter provenance plan, known limitations.
10. Evidence under `evidence/spikes/gnpy-v3/`: inputs with SHA-256, all JSON/CSV outputs,
    COMMANDS.md, logs, sensitivity diffs, determinism diff.
11. Regression tests: small pytest suite under `qot/tests/` covering items 3-8 above at smoke
    level (known-input run produces schema-valid output; sensitivity direction; determinism;
    missing receiver params -> explicit error or OSNR-only mode, never fabricated BER).
12. Commit everything on your branch. Do NOT merge.

## Commands to execute (minimum)

- `uv`/`pip` environment creation + `gnpy-path-request`, `gnpy-transmission-example` runs
- JSON schema validation of outputs (jsonschema or hand-rolled checks)
- pytest run of your qot/tests suite

## Expected outputs

- ADR-002 draft + locked dependency set + typed QoT contract proposal + evidence bundle +
  passing smoke tests.

## Automated tests

`pytest qot/tests/` must pass; document the exact command and result.

## Acceptance criteria (from plan G1, this task's slice)

- [ ] GNPy pinned to exact tag/commit; dependency lock with hashes recorded.
- [ ] Official example path-request + transmission run produce machine-readable output
      (JSON) preserved with input hashes.
- [ ] `detailed_rx` receiver mode validated: BER/Q-margin fields present (or explicit,
      documented OSNR-only mode — never fabricated BER).
- [ ] Sensitivity directions confirmed for fiber attenuation and amplifier NF.
- [ ] Active-channel/spectrum state representation for dynamic admission determined and
      documented (including CLI limitations).
- [ ] Integration option comparison + recommendation written (ADR-002 draft).
- [ ] Identical inputs -> stable outputs (determinism documented).
- [ ] Smoke test suite passes; every claim backed by captured output.

## Evidence to retain

All inputs/outputs/hashes, logs, diffs, versions, COMMANDS.md. Preserve failures.

## Known risks / unresolved questions

- GNPy v3 changed spectrum indexing and receiver-aware feasibility vs v2 — examples/docs at
  the pinned tag are authoritative, not v2-era tutorials.
- 3.0.0 vs 3.0.1 choice must be justified (check the 3.0.1 changelog).
- matplotlib/networkx version floors in setup.cfg may conflict with a slim container; resolve
  in the lock, record anything surprising.

## Commit / branch

`spike/a4-gnpy` in your worktree. A0 merges after review.

## Handoff notes to A0

Report: chosen version+commit, lock summary, recommended integration (a/b/c), the QoT result
contract as implemented, CLI/state caveats for A5, and anything contradicting the plan.
