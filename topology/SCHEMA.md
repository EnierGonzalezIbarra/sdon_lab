# Canonical topology schema (schema_version: 1)

Task: TASK-A2-001 (Phase 3, gate G3). Owner: A2, branch `a2-topology`.

The canonical topology file (`topology/reference-diamond.yaml`) is the **single source
of truth**. Everything downstream — the GNPy network JSON, the Mininet-Optical topology
script, the ONOS-facing inventory — is **generated** from it (`labctl topology generate`).
The three target topologies are never maintained by hand (plan §3).

## 1. File layout

| Path | Role |
|---|---|
| `topology/SCHEMA.md` | this document |
| `topology/reference-diamond.yaml` | the canonical fixture (schema_version 1, topology_id `diamond-v1`), with inline §3.3 provenance records |
| `topology/provenance-baseline.json` | machine-readable citation of the pinned GNPy baseline hashes (mirrors `evidence/spikes/gnpy-v3/inputs/SHA256SUMS.txt`) |
| `topology/converters/` | loader + validator (`canonical.py`) and the three target converters + ONOS structural validator + CLI |
| `topology/validate_gnpy_load.py` | GNPy load-verification script (runs inside the `sdon-lab/gnpy:local` image) |
| `topology/generated/gnpy/` | generated GNPy artifacts (tracked) |
| `topology/generated/mininet-optical/` | generated Mininet-Optical artifacts (tracked; the emulator container sees `topology/` at `/lab/topology:ro`) |
| `topology/generated/onos/` | generated ONOS-facing inventory (tracked) |
| `topology-tests/` | pytest suite: validation negative matrix, cross-target ID equivalence, regeneration drift |

## 2. Schema (field by field)

Units are explicit in every field name (plan §3.2). Ambiguous units are rejected by
`labctl topology validate`.

### 2.1 Identity

| Field | Type | Meaning |
|---|---|---|
| `schema_version` | int | schema version of THIS document layout (currently `1`) |
| `topology_id` | str | stable topology identifier (`diamond-v1`); embedded in every generated artifact |
| `kind` | str | descriptive topology class |
| `description` | str | human description; must state synthetic status where applicable |

Identifiers (`topology_id`, node/link/terminal/transceiver/amplifier `id`s) must match
`^[A-Za-z0-9][A-Za-z0-9_-]*$` — the "representable target names" rule (§3.4): names end
up as Mininet switch names, GNPy element uid components and ONOS device IDs, none of
which tolerate arbitrary characters.

### 2.2 `nodes:` — ROADM sites

| Field | Type | Meaning |
|---|---|---|
| `id` | str | site/ROADM node ID (`R1`..`R4`) |
| `type` | str | `roadm` (only type in schema v1) |
| `site_label` | str | human site label |
| `ports.degrees` | list of `{link, port}` | **ROADM degree-to-fiber mapping**: each fiber link this ROADM connects to, with the ROADM's port number for it |
| `ports.add_drop` | list of `{terminal, port}` | add/drop attachment: terminal connected at this port |

Port numbers are positive integers, unique per node. The generator emits Mininet links
with exactly these port numbers and the smoke test asserts the live mapping matches
(port mapping is a known mn integration-error source — plan Phase 4 "Important
limitations"; we test, not assume).

### 2.3 `terminals:` — optical terminals + transceivers

| Field | Type | Meaning |
|---|---|---|
| `id` | str | terminal ID (`T-R1`..`T-R4`) |
| `node` | str | the ROADM site it attaches to |
| `wdm_port` | int | terminal port number of its line-side (wdm) port (eth/packet port is 1 by mn convention; unused at Phase 3 smoke level) |
| `transceivers[].id` | str | transceiver ID (`XPN-R1-1`..`) |
| `transceivers[].equipment_profile` | str | `type_variety` in the pinned GNPy equipment config (`sdon-lab-trx`, A4 model set) |
| `transceivers[].supported_modes` | list | modulation modes this transceiver supports (names from the equipment profile) |
| `transceivers[].default_mode` | str | mode used when none specified |
| `transceivers[].tx_power_dbm` | float | launch power per channel (dBm) |

At least one terminal per site (plan §3.1).

### 2.4 `links:` — fiber spans (the optical links)

| Field | Type | Meaning |
|---|---|---|
| `id` | str | link ID (`L-R1-R2` etc.) |
| `directionality` | str | `bidirectional` only in schema v1 (one Mininet `OpticalLink`; two directed GNPy element chains — see §4.1). `unidirectional` requires a paired reverse link and is rejected in v1 |
| `endpoints` | list of `{node, port}` | exactly two; must match the `ports` declared on both nodes (cross-consistency is validated) |
| `fiber.fiber_type` | str | GNPy fiber `type_variety` (`SSMF` in this fixture) |
| `fiber.length_km` | float | span length, km |
| `fiber.loss_db_per_km` | float | fiber attenuation, dB/km |
| `fiber.dispersion_ps_nm_km` | float | chromatic dispersion, ps/(nm·km) |
| `fiber.dispersion_slope_ps_nm2_km` | float | dispersion slope, ps/(nm²·km) — see provenance (GNPy SSMF model has no slope term; recorded 0.0 as a labelled model limitation) |
| `fiber.effective_area_m2` | float | effective area, m² |
| `fiber.pmd_coef` | float | PMD coefficient (GNPy units, s/√km-scale as shipped by the baseline) |
| `fiber.connector_loss_in_db` / `connector_loss_out_db` | float | connector/splice margins at each end, dB |
| `amplifier.id` | str | amplifier ID (`A-R1-R2` etc.) |
| `amplifier.type` | str | `edfa` (only type in schema v1) |
| `amplifier.edfa_variety` | str | GNPy Edfa `type_variety` from the pinned baseline |
| `amplifier.gain_db` | float | target gain, dB |
| `amplifier.gain_range_db` | [min, max] | allowed gain range, dB (from the pinned baseline variety) |
| `amplifier.noise_figure_model` | str | NF model description (baseline `variable_gain` nf_min/nf_max) |
| `amplifier.operating_band` | str | `C` only in schema v1 |

Exactly one amplifier per link (placement rule; validated). Design rule enforced by the
validator: `gain_db == length_km × loss_db_per_km` (single line-compensating EDFA per
span; recorded as a synthetic design rule in provenance).

### 2.5 `roadm_model:` — ROADM assumptions

| Field | Meaning |
|---|---|
| `insertion_loss_db` | express-path insertion loss assumed for emulation (dB). **Explicit required field** (plan §3.2; A0 ruling TASK-A2-003): schema v1 declares ONE uniform value applied to all ROADM sites — per-site/per-device granularity is deferred until a fixture needs it. The mn-optical generator READS this field at generation time (no hidden generator default); the value carries a §3.3 provenance record (currently 0.0 dB, SYNTHETIC lab assumption — the mn-optical `Roadm` default of 17 dB puts the reference lightpath out of budget; rationale: `evidence/phase4/00-mode-declaration.md` finding 5). |
| `equalization` | equalization assumption (`none`, `fixed` or `adaptive`). Equalization is ALSO an explicit field — `none` means, stated explicitly: no equalization is modelled at this level (no per-span equalization tilt, no VOA target tuning beyond the insertion-loss model). |

Both fields are required (validator: number >= 0 / enum) and both carry
provenance records (`REQUIRED_PROVENANCE`). These are emulation-level
assumptions, clearly labelled SYNTHETIC in provenance. The GNPy target does
NOT apply them as overrides — GNPy ROADMs use the pinned baseline defaults
(`Roadm` config section), which is the cited baseline behaviour.

### 2.6 `spectrum:` — fixed grid

| Field | Type | Meaning |
|---|---|---|
| `grid` | str | `fixed` (flex-grid deferred until fixed-grid RWA is correct — plan §3.1) |
| `band` | str | `C` |
| `band_range_hz` | [f_min, f_max] | declared C-band window the grid lives in (Hz) |
| `slot_width_hz` | int | slot width, Hz |
| `channel_spacing_hz` | int | raster spacing, Hz (must equal `slot_width_hz` in v1) |
| `slot_count` | int | number of slots in the grid |
| `start_frequency_hz` | int | center frequency of the first slot, Hz |
| `last_frequency_hz` | int | center frequency of the last slot, Hz (must equal `start + (slot_count-1)×spacing`) |
| `baud_rate_hz` | int | symbol rate, Hz (symbol/baud rate) |
| `roll_off` | float | raised-cosine roll-off factor, [0, 1) |
| `slots_per_lightpath` | int | 1 in schema v1 (single slot per lightpath — plan §3.1) |
| `guard_band_policy` | str | declared policy text (raster-based; occupied BW = baud×(1+roll-off) must fit the slot) |

Validator range checks: all frequencies/slot widths positive, inside `band_range_hz`,
raster-consistent; `slots_per_lightpath == 1`; `roll_off ∈ [0, 1)`.

### 2.7 `traffic:` — endpoints and service rates

| Field | Meaning |
|---|---|
| `endpoints` | transceiver IDs usable as demand endpoints (must exist in `terminals`) |
| `service_rates_bps` | map mode → supported service rate in bit/s (copied from the cited equipment profile; provenance record required) |

### 2.8 `provenance:` — §3.3 records (inline)

Top-level `provenance:` block:

- `baseline`: pinned GNPy revision + the SHA-256 manifest path + per-file hashes
  (mirrors `evidence/spikes/gnpy-v3/inputs/SHA256SUMS.txt` and the A4 model set).
- `records`: list of §3.3-format records, one per physical parameter (or parameter group
  with an explicit `scope`):

```yaml
- parameter: attenuation_db_per_km     # schema field name, e.g. loss_db_per_km
  scope: all links                     # where the record applies
  value: 0.2
  unit: dB/km
  source_type: gnpy_example            # gnpy_example | datasheet | standard | paper | synthetic
  source_url: <repo path or upstream URL>
  source_revision: <pin, required for external sources>
  uncertainty: <free text, always required>
```

**Coverage rule (validated):** every physical parameter listed in
`canonical.py:REQUIRED_PROVENANCE` must have a matching record (scope+parameter), with
all fields present; `source_type` must be in the enum; non-synthetic records must carry
`source_url` + `source_revision`; synthetic records must carry an `uncertainty`
description. **No invented k1/k2/receiver-OSNR/FEC-threshold/BER values**: receiver data
comes only from A4's labelled model set (`models/gnpy/eqpt_config_spike.json`, cited by
hash); the pre-FEC BER threshold there names its source (pinned GNPy v3.0.1 test
fixture) — see `models/gnpy/README.md`. Sensitivity-study pointer:
`evidence/spikes/gnpy-v3/sensitivity/` (A4).

## 3. Validation (`labctl topology validate <file>`)

Implements every plan §3.4 class, each with a negative test in `topology-tests/`:

| # | Rule class | Example caught |
|---|---|---|
| 1 | duplicate IDs | two nodes with id `R1` |
| 2 | missing/dangling endpoints | link endpoint node not declared; degree/add_drop reference unknown link/terminal |
| 3 | invalid port maps | port ≤ 0, duplicate port on a node, endpoint port ≠ node's declared degree port |
| 4 | asymmetric directional links | `directionality: unidirectional` without paired reverse (rejected in v1) |
| 5 | unsupported spectrum | slot outside band, slot_width ≠ spacing, slots_per_lightpath ≠ 1, roll_off out of range |
| 6 | amplifier placement errors | missing/extra amplifier, gain outside the variety range, gain ≠ length×loss (declared design rule), unknown variety, band ≠ C |
| 7 | invalid units/ranges | non-numeric values, length ≤ 0 or > 1000 km, loss ≤ 0, unknown fiber type |
| 8 | missing provenance | required parameter without a §3.3 record; record missing fields; unknown source_type |
| 9 | unrepresentable target names/ports | IDs with spaces/special characters; non-integer ports |

`labctl topology generate` validates BEFORE generating and refuses to emit artifacts
for an invalid source.

## 4. Target conversions

### 4.1 GNPy (`--target gnpy`)

Output: `topology/generated/gnpy/reference-diamond.network.json` — the legacy/GNPy-JSON
network format consumed by the pinned GNPy 3.0.1 (`gnpy.tools.json_io.load_network`,
same path the `gnpy-path-request` CLI and the QoT worker use).

- Element convention follows the pinned example networks
  (`evidence/spikes/gnpy-v3/inputs/meshTopologyExampleV2.json`, sha256 `2f0fe7d6…`):
  ROADMs are `Roadm` elements (baseline default variety), each site has a `Transceiver`
  element, and **each bidirectional physical span is modelled as two directed fiber
  elements** (`fiber L-R1-R2 (R1->R2)` / `fiber L-R1-R2 (R2->R1)`), each with its own
  direction EDFA — exactly the pinned example convention (24 fibers = 12 physical pairs
  × 2 directions there). This keeps every route traversable in both directions.
- Fiber params: `length`/`length_units: km`/`loss_coef` + baseline SSMF variety
  (dispersion/effective_area/pmd come from the pinned `Fiber.SSMF` config entry;
  connector losses 0.0 = pinned `Span` defaults).
- EDFA elements carry the canonical variety + `gain_target` from the canonical model.
- **Source topology version + SHA-256**: GNPy's loader validates the file against the
  gnpy-network-topology YANG model and REJECTS unknown top-level keys (verified
  empirically 2026-12-16; libyang error captured in evidence). The required embedding
  therefore lives in the sidecar `reference-diamond.network.provenance.json` (same
  directory, same generation run): `{source_topology: {topology_id, schema_version,
  sha256}, generated_by, gnpy_pin}`. The network JSON itself stays byte-loadable.
- Load verification: `topology/validate_gnpy_load.py` runs inside `sdon-lab/gnpy:local`
  (pinned GNPy 3.0.1 + A4 lock): `load_equipments_and_configs` → `load_network` →
  `designed_network` (the same design step `gnpy-path-request` performs once). Log
  captured under `evidence/phase3/04-gnpy-load/`.

### 4.2 Mininet-Optical (`--target mininet-optical`)

Outputs (both under `topology/generated/mininet-optical/`):

- `reference-diamond-mn.py` — standalone mn topology script (mnoptical API, pinned
  mininet-optical `7ba048f`): 4 `ROADM` switches + 4 `Terminal` switches (one
  transceiver each, named with the canonical transceiver ID), 5 bidirectional
  `OpticalLink`s with explicit `port1=`/`port2=` equal to the canonical port map,
  per-span EDFA tuple `('A-…', {'target_gain': length_km×loss dB})`. No packet-side
  hosts at this level (Phase 4 adds them per the chosen emulation mode — plan Phase 4
  step 1 says "required by the chosen emulation mode"; G3 needs the matching optical
  graph only). `controller=None` (A0 ruling: optical topologies run without an SDN
  controller; runbook §5).
- `reference-diamond-graph.json` — machine-readable graph description (same data the
  script embeds; used by the equivalence tests).

The script **self-verifies at smoke level**: it starts the network, dumps the live
topology (nodes, classes, live port numbers, link endpoints/ports, transceivers) as
JSON, and asserts it against the embedded expected graph — node set, link set (5, each
ONE bidirectional `OpticalLink`, not two unidirectional links), endpoint pairs, live
port numbers, span lengths and amplifier gains. Any mismatch ⇒ non-zero exit. This is
the "test, don't assume" requirement for bidirectionality/port mapping (plan Phase 4).
Modes: default = start→dump→verify→stop (G3 smoke); `--serve` additionally starts the
mnoptical REST server and keeps running (Phase 4 hook; REST binds loopback inside the
container — runbook §5). The script writes no state under `/tmp` (mn deletes `/tmp/*.log`
on every invocation).

Smoke execution: one-off privileged container from the BUILT
`sdon-lab/optical-emulator:local` image (never rebuilt), host OVS socket mounted,
`topology/` mounted at `/lab/topology:ro` (same pattern as compose.yaml). Dump +
verification captured under `evidence/phase3/05-mn-smoke/`; cleanup verified in
`evidence/phase3/09-cleanup/`.

### 4.3 ONOS (`--target onos`)

Output: `topology/generated/onos/reference-diamond-inventory.json` — the ONOS-facing
inventory representation: devices (4 ROADMs as `Device.Type.ROADM`, 4 terminals),
links (5, with input/output port annotations), ports carrying the canonical degree/
add-drop map, spectrum constraints from the grid. Port model basis: A3's
`adapters/onos/README.md` + the historical driver's device-description shape verified
present in ONOS 2.7.0 (`OchPortHelper.ochPortDescription`, `DefaultDeviceDescription`,
`Device.Type.ROADM` — A3 spike COMMANDS.md §3). Source topology version + SHA-256
embedded directly (no schema constraint on this file).

Structural validation is in scope for G3 (live ONOS loading is Phase 5/G5):
`topology/converters/validate_onos_inventory.py <inventory.json> <canonical.yaml>`
re-hashes the fixture, checks device/link/port/transceiver IDs against the canonical
model (exact match, no orphans, no gaps), port numbers against the canonical port map,
and required link annotations. Wired into the pytest suite + `evidence/phase3/06-onos-validate/`.

## 5. Determinism / regeneration

All generators are deterministic (no timestamps, stable key order, fixed formatting).
`labctl topology generate` re-emits byte-identical artifacts from an unchanged fixture;
`topology-tests/test_regeneration.py` regenerates into a temp dir and fails on any
byte difference vs the tracked artifacts (drift ⇒ non-zero). Every artifact embeds the
source `topology_id`, `schema_version` and the fixture's SHA-256.

## 6. Commands

```bash
./scripts/labctl topology validate topology/reference-diamond.yaml
./scripts/labctl topology generate --target gnpy
./scripts/labctl topology generate --target mininet-optical
./scripts/labctl topology generate --target onos
python3 -m pytest topology-tests/ -v          # full test suite (one command)
```

Host prerequisites: `python3-yaml`, `python3-pytest` (apt; recorded in
`evidence/phase3/00-setup/`). Container prerequisites: the two pre-built lab images
(runbook §Image pins) — nothing is rebuilt by this task.
