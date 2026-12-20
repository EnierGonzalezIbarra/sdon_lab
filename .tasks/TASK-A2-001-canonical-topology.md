# Task brief: TASK-A2-001 — Canonical topology + optical equipment model (Phase 3)

**Task ID:** TASK-A2-001
**Owner agent:** A2 (canonical model) — subagent, own git worktree + branch `a2-topology`
**Why it is needed:** Plan Phase 3 / gate G3. The canonical model is the single source of
truth that generates the GNPy network, the Mininet-Optical topology, and the ONOS-facing
inventory. Everything downstream (emulation G4, controller integration G5, RWA G7) consumes
these generated representations. Never maintain three topologies by hand.

## Dependencies / inputs

- Plan file `sdon_ai_agent_handoff_plan.md` — read in full: "## Phase 3" (§3.1 topology
  fixture, §3.2 schema, §3.3 provenance, §3.4 generation + validation), "### Acceptance
  gate G3", and "### TASK-A2-001" in §8. Also skim Phase 4 (§ "Important limitations") so
  your generated mn representation sets Phase 4 up instead of boxing it in.
- Already merged (read-only references):
  - `docs/runbook.md` + `scripts/labctl` (A1, Phase 2/G2 PASSED): labctl is the command
    surface; you ADD a `topology` subcommand group beneath it (plan §3.4 mandates exactly
    `labctl topology validate <file>` and `labctl topology generate --target {gnpy|mininet-optical|onos}`).
    A1's labctl structure: `cmd_*` functions + a `case` dispatcher near the end; follow
    its conventions (logging, exit codes, evidence capture).
  - `compose.yaml`: `./topology:/lab/topology:ro` is already mounted into the emulator
    container at `/lab/topology` — generated mn artifacts must land under `topology/` so
    Phase 4 can run them in-container without compose changes. Do NOT modify compose.yaml.
  - `models/gnpy/` (A4): `eqpt_config_spike.json` (baseline = pinned GNPy 3.0.1 release
    test fixture verbatim + clearly-labelled SYNTHETIC high-sensitivity variant),
    `service_spike.json`, `make_eqpt_spike.py`, README with provenance notes.
  - `evidence/spikes/gnpy-v3/inputs/SHA256SUMS.txt`: SHA-256 of the pinned GNPy example
    data (your equipment baseline must cite these hashes; GNPy pinned 3.0.1 = commit
    fd32bf544310ac76172224bf2c2054a7d4e6d87a, tag v3.0.1).
  - `qot/` (A4): the worker/lock you may use to LOAD-validate the generated GNPy
    topology (READ-ONLY code; consume it, don't edit).
  - `evidence/spikes/onos-mininet-optical/`: A3's mn example runs (`simplelink.py`),
    oe-config transcripts, and `adapters/onos/README.md` (ONOS port model basis).
- Host: read `evidence/environment/codespaces-01/assessment.md`; if `lsmod | grep
  openvswitch` is empty run `scripts/host/load-ovs-kernel-modules.sh`. 4 vCPU / 15.6 GiB;
  no heavy parallel builds.

## Files owned

In YOUR worktree: `topology/` (canonical schema + `reference-diamond.yaml` + generated
artifacts under `topology/generated/`), `models/` extensions for provenance records
(keep A4's `models/gnpy/` content intact; add your provenance files alongside),
`scripts/labctl` TOLOGY-SUBCOMMAND EXTENSION ONLY (you own the additive change; do not
refactor A1's existing subcommands), `topology-tests/` or tests under your owned paths,
`evidence/phase3/`, `docs/` notes for your schema.
READ-ONLY: `qot/`, `infra/`, `adapters/`, `compose.yaml`, `docs/runbook.md` (A1's; cite
don't edit), `scripts/preflight-ubuntu.sh`, `scripts/host/`, `evidence/spikes/`, plan,
`.tasks/`. Report blockers to A0 instead of editing read-only files.

## Implementation steps

1. Set up: confirm branch `a2-topology`; verify `scripts/labctl doctor` passes (full mode)
   before building on the foundation.
2. Schema: implement the canonical topology schema per plan §3.2 — every field from the
   list, units explicit in field names (`length_km`, `loss_db_per_km`,
   `dispersion_ps_nm_km`, `frequency_hz`, `baud_rate_hz`, `gain_db`, `noise_figure_db`),
   schema version + topology ID, parameter provenance block per §3.3 (parameter/value/unit/
   source_type/source_url/source_revision/uncertainty). Choose YAML for the canonical file
   (plan's example uses .yaml) and document the schema in `topology/SCHEMA.md`.
3. Provenance: equipment baseline = pinned GNPy 3.0.1 example data (cite SHA256SUMS.txt
   hashes); EVERY override recorded in a project-owned provenance file. Fiber/EDFA/ROADM/
   transceiver parameters follow the §3.3 record format. Do NOT invent k1/k2/receiver-OSNR/
   FEC-threshold/BER values and call them realistic: reuse A4's labelled synthetic receiver
   profile where receiver data is needed, and state the sensitivity-study pointer (A4's
   evidence/spikes/gnpy-v3/sensitivity/). Pre-FEC BER threshold must name its FEC mode or
   be labelled an assumed test threshold.
4. Fixture `topology/reference-diamond.yaml` per §3.1: ROADM sites R1-R4, ≥1 terminal/
   transceiver per site; spans R1-R2 80 km, R2-R4 80 km, R1-R3 100 km, R3-R4 100 km,
   R2-R3 40 km (label these SYNTHETIC experiment inputs in the provenance block); the two
   principal R1→R4 routes intentionally different; fixed grid: 8 × 50 GHz slots in a
   declared C-band range, single slot per lightpath, roll-off + guard-band policy declared.
5. Converters (in `scripts/labctl` topology group or `topology/converters/` called by it):
   - `--target gnpy`: GNPy network JSON (topology + fiber/EDFA params) consumable by the
     pinned GNPy 3.0.1 (`gnpy-path-request`/worker load). Validate by LOADING it (CLI load
     or qot worker in a python:3.12 env per A4's lock — no host-native installs).
   - `--target mininet-optical`: mn topology script (python, using mnoptical API) + any
     config the emulator needs, placed under `topology/generated/mininet-optical/` (the
     container sees `topology/` at `/lab/topology:ro`). Must start the matching graph in
     the emulator container at smoke level (plan G3: "Mininet-Optical starts with the
     matching graph"; full dataplane validation is Phase 4/G4 — do not over-build).
   - `--target onos`: ONOS-facing inventory/config representation (device/link/port IDs
     consistent with the canonical model; base the port model on A3's
     adapters/onos/README.md + the historical driver's device-description shape).
     Structural validation is in scope; live ONOS loading is G5 territory — if cheap,
     demonstrate loadability, but do not build the Phase 5 adapter.
   - Every generated artifact embeds source topology version + SHA-256 (plan §3.4).
6. Validation (`labctl topology validate`): catch all §3.4 cases — duplicate IDs, dangling
   endpoints, invalid port maps, asymmetric directional links where bidirectionality is
   required, unsupported spectrum frequencies/slot widths, amplifier placement errors,
   invalid units/ranges, missing provenance, unrepresentable target names/ports. Each rule
   gets at least one negative test (mutation that must FAIL validation).
7. Equivalence tests: node/link/port IDs match across all three targets; regeneration test
   that fails if tracked generated artifacts differ (plan §3.4). pytest or plain asserts —
   follow repo conventions; runnable via one documented command.
8. G3 evidence under `evidence/phase3/`: schema doc, fixture + SHA-256, all generated
   artifacts, load-verification logs (GNPy load, mn start smoke in emulator container,
   ONOS representation validation), validation negative-case matrix output, equivalence +
   regeneration test output, COMMANDS.md. Cleanup after container work (no leaked
   containers/netns/bridges; verify + capture).
9. Commit on `a2-topology`. Do NOT merge/push.

## Commands to execute (minimum)

- `./scripts/labctl topology validate topology/reference-diamond.yaml`
- `./scripts/labctl topology generate --target gnpy|mininet-optical|onos`
- GNPy load check (CLI or worker), mn smoke start in the emulator image/container
- your test suite (regeneration + equivalence + validation negatives)

## Expected outputs

Schema + SCHEMA.md, reference-diamond.yaml with provenance, three converters, generated
artifacts (tracked), labctl topology subcommands, test suite, G3 evidence bundle.

## Automated tests

- `labctl topology validate` negative matrix (each §3.4 rule has a failing mutation test).
- Regeneration test (artifact drift ⇒ non-zero exit).
- Cross-target ID equivalence test.

## Acceptance criteria (plan G3 + this task's slice)

- [ ] One source topology generates all three targets; IDs match across them.
- [ ] GNPy representation LOADS in pinned 3.0.1 (log captured).
- [ ] Mininet-Optical representation STARTS with the matching graph in the emulator
      container (smoke; capture dump).
- [ ] ONOS-facing representation structurally valid and ID-consistent.
- [ ] All units explicit; provenance complete (no invented physical parameters; synthetic
      labels where required); SHA-256 of fixture + generated artifacts recorded.
- [ ] Validation catches every §3.4 class (negative tests).
- [ ] Regeneration drift test passes; cleanup verified; every claim backed by output.

## Evidence to retain

All logs, hashes, dumps, test outputs, negative-case matrix. Preserve failures.

## Known risks / unresolved questions

- mnoptical API semantics (bidirectionality, port mapping) are error-prone per the plan —
  test, don't assume; Phase 4 will go deeper, so keep your mn generator explicit about
  what it asserts vs defers.
- The emulator REST binds loopback inside its container; run mn checks from inside the
  emulator container (shared-netns pattern, A1 runbook).
- Don't publish ports; don't run ONOS unless the loadability demo is genuinely cheap.

## Commit / branch

`a2-topology` in your worktree. A0 merges after review.

## Handoff notes to A0

Report: schema summary, fixture SHA-256, generated-artifact list + hashes, G3 criterion-by-
criterion status with evidence paths, test results, labctl additions, anything contradicting
the plan or needing an A0 decision.