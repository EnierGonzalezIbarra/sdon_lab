# AI-Agent Execution Plan: Extensible Optical Link Engineering for the SDON Lab

**Plan type:** Implementation and verification handoff for a multi-agent software-development workflow  
**Target repository:** `sdon_lab/` from `snapshot.zip`  
**Primary outcome:** Add a standards-driven optical link-engineering subsystem for analytical link budgets, reach calculations, dispersion compensation and repeater planning, while preserving the existing ONOS, Mininet-Optical and GNPy research lab.  
**Design priority:** New fiber types, ITU-T recommendations, vendor cable profiles and future physical models must be addable through data files and narrow adapters, not by rewriting the lab's existing topology or QoT subsystems.

---

## 1. Mission and definition of done

Extend the current lab so a student or researcher can reproduce the optical-link calculations in the uploaded course material and exam examples, and then selectively run compatible cases through the existing physical/network simulation stack.

The work must deliver four distinct capabilities:

1. **Analytical engineering calculations** — power budgets, received power, margin, attenuation-limited reach, chromatic-dispersion-limited reach, PMD estimates, dispersion compensation and repeater planning.
2. **Reusable fiber/component catalogues** — versioned, validated, provenance-backed definitions for fiber variants and passive/active optical components.
3. **Simulation integration** — optional conversion of an engineering scenario into GNPy and/or Mininet-Optical representations when the relevant model and wavelength band are actually supported.
4. **Reproducible evidence** — automated regression tests, golden exam cases, sensitivity tests, manifests, hashes and reports that make assumptions and model limitations explicit.

### Definition of done

The extension is complete when:

- The existing SDON lab still validates, regenerates and passes its existing tests without behavioral changes to the reference diamond.
- A standalone analytical CLI can execute without Docker, ONOS, Mininet-Optical or a running GNPy worker.
- The analytical engine reproduces the course's worked examples and both uploaded exam variants, with documented handling of ambiguities and numerical inconsistencies in the source material.
- Adding a new fiber profile that uses already-supported physical properties requires only a new profile data file and tests; it does not require changes to the calculation engine.
- Adding a fiber standard with genuinely new physical behavior can be done through a documented model/plugin interface without changing unrelated calculations.
- Unsupported GNPy/Mininet-Optical mappings are rejected or clearly reported as unsupported; the system never silently substitutes a different fiber or wavelength band.
- Every reported result records its input scenario hash, fiber/component profile hashes, calculation-model version, assumptions and provenance.
- Unit, integration, regression, negative, property/sensitivity and (where possible) simulation tests are green.

## 2. Current repository facts and boundaries

The implementation agents must begin from the repository in `snapshot.zip`, not from assumptions or an earlier summary.

### 2.1 Existing subsystems to preserve

| Existing path | Current responsibility | Required treatment |
|---|---|---|
| `topology/SCHEMA.md` | Canonical SDON topology schema v1 | Preserve as the SDON topology contract; do not turn it into a general link-budget schema. |
| `topology/converters/canonical.py` | Topology loading, validation and pinned GNPy baseline constraints | Do not weaken pinned fiber/EDFA validation to admit exam values. |
| `topology/converters/to_gnpy.py` | Canonical topology to GNPy conversion | Extend only through an explicit adapter/capability layer, not by silently changing schema-v1 semantics. |
| `topology/converters/to_mnoptical.py` | Canonical topology to Mininet-Optical | Keep the existing diamond generation behavior stable. |
| `topology/converters/to_onos.py` | Canonical topology to ONOS inventory | No changes required for analytical calculations. |
| `topology/reference-diamond.yaml` | Reference four-ROADM topology | Must remain byte-identical unless a separately reviewed change is essential. |
| `models/gnpy/` | Pinned GNPy 3.0.1 model set, generators and manifest | Preserve the pinned baseline and its provenance. Add new model profiles separately. |
| `qot/worker.py`, `qot/contract.py` | Stateful GNPy QoT evaluation and result contract | Do not overload this worker with textbook link-budget calculations or APD receiver assumptions. |
| `emulation/diamond_runtime.py`, `adapters/onos/` | Mininet-Optical emulation and ONOS adapter | Keep operational and optical-network-control behavior separate from the calculator. |
| `orchestrator/` | QoT-aware routing/admission/orchestration | Do not make this the owner of engineering calculations. |
| `observability/` | Event, manifest and evidence support | Reuse relevant patterns where practical; do not force analytical outputs into unrelated event contracts. |
| `scripts/labctl` | User-facing command dispatcher | Add a separate, additive `linkcalc` command group. |

### 2.2 Existing model limitations that must remain visible

The current canonical topology schema is deliberately narrow:

- It is schema version 1 and describes ROADM-based SDON topologies.
- The production reference fixture uses the pinned GNPy model set, including SSMF-centered assumptions.
- The converter has hard-coded compatibility checks for the pinned SSMF parameters and allowed fiber varieties.
- The existing topology contract requires one EDFA per link and supports the C band only.
- The existing GNPy transceiver model is coherent/QPSK/QAM-oriented, not a calibrated 2.5/10 Gbps direct-detection APD model.
- The reference topology's GNPy and Mininet-Optical models are not a passive PON tree with 1:8 splitters.

**Non-negotiable boundary:** The new engineering subsystem must not loosen these constraints simply to make a G.652B, G.655, O-band, APD or PON example fit. It must represent these use cases in its own input model, and only pass a case to a simulator when the adapter can demonstrate a valid mapping.

### 2.3 Existing command and test conventions

Current relevant entry points include:

```bash
./scripts/labctl topology validate topology/reference-diamond.yaml
./scripts/labctl topology generate --target gnpy
./scripts/labctl topology generate --target mininet-optical
./scripts/labctl topology generate --target onos
```

The topology validation tests live in `topology-tests/`. Other subsystem suites are organized under their owning package and invoked by shell scripts. The new test suite should follow that organization and should not require starting the whole Docker stack for ordinary unit tests.

Before changes, inspect and run the repository's current documented checks, including the topology test suite and available project test scripts. Record which checks were actually runnable in the current environment.

---

## 3. Architecture decision: add a separate engineering domain

### 3.1 Proposed package and data layout

Add a new top-level `engineering/` area. Exact filenames may be adjusted by the lead agent, but responsibilities and boundaries must remain equivalent to this layout:

```text
engineering/
├── README.md
├── ARCHITECTURE.md
├── SCHEMA.md
├── optical_engineering/
│   ├── __init__.py
│   ├── cli.py
│   ├── errors.py
│   ├── units.py
│   ├── catalog.py
│   ├── profile.py
│   ├── scenario.py
│   ├── graph.py
│   ├── results.py
│   ├── provenance.py
│   ├── budget.py
│   ├── reach.py
│   ├── repeaters.py
│   ├── compensation.py
│   ├── report.py
│   └── models/
│       ├── __init__.py
│       ├── attenuation.py
│       ├── chromatic_dispersion.py
│       ├── pmd.py
│       └── interfaces.py
├── schemas/
│   ├── fiber-profile.schema.json
│   ├── component-profile.schema.json
│   └── link-scenario.schema.json
├── profiles/
│   ├── fibers/
│   │   ├── course-g652b-1310.yaml
│   │   ├── course-g655-1550.yaml
│   │   └── course-g652-1300.yaml
│   └── components/
│       ├── splitter-1x8-course.yaml
│       ├── connector-course.yaml
│       ├── splice-course.yaml
│       ├── edfa-course-example.yaml
│       └── regenerator-3r-idealized.yaml
├── scenarios/
│   ├── course/
│   └── exams/
├── tests/
│   ├── unit/
│   ├── catalog/
│   ├── scenarios/
│   ├── golden/
│   ├── properties/
│   ├── integration/
│   └── fixtures/
└── evidence/
    └── implementation/
```

The package may be imported as `engineering.optical_engineering`. It must not import GNPy at module import time. GNPy and Mininet-Optical dependencies belong only to their optional adapters/integration tests.

### 3.2 Separate three concepts

Do not conflate these objects:

1. **Fiber standard/profile:** a reusable description of a fiber type or product variant, including its wavelength-dependent properties and provenance.
2. **Engineering scenario:** one particular link/network design, including transmitter, receiver, route, component counts, operating wavelength, bit rate and assumptions.
3. **Simulation model mapping:** a version-specific translation from a profile/scenario into a particular simulator's representation, with an explicit capability verdict.

A G.652B profile is not itself a 6 km exam link. A 6 km exam link is a scenario that references a profile and sets the exercise's input values. A profile being analytically usable does not imply GNPy can faithfully simulate it.

### 3.3 Use profile data, not fiber-specific code branches

The calculation engine must consume normalized properties. It must not contain branches such as:

```python
if fiber_type == "G652B":
    dispersion = 2.0
elif fiber_type == "G655":
    dispersion = 5.0
```

Instead, it resolves the scenario's selected profile at the requested wavelength and receives validated parameter values. The same formula is applied to any profile that provides the required properties.

### 3.4 Future extension rule

Adding a new fiber standard or vendor variant must follow this decision tree:

- **Existing model + existing fields:** add a validated profile YAML file and tests. No calculation-engine code change.
- **Existing model + new optional parameter:** extend the profile schema compatibly, update documentation and tests, and preserve older profiles.
- **New physical phenomenon or calculation:** implement a new model behind a stable model interface, add independent validation/golden tests, and register the model explicitly.
- **Simulator cannot represent the profile:** analytics remain available; the simulator adapter returns an explicit unsupported/mismatch report. Never coerce it to SSMF or a different band.

---

## 4. Domain and data-model requirements

### 4.1 Fiber profile schema

The profile schema must be versioned independently from `topology/SCHEMA.md`.

Each fiber profile must have at least:

| Field | Requirement |
|---|---|
| `profile_schema_version` | Version of the engineering profile schema. |
| `profile_id` | Stable unique identifier, e.g. `course-g652b-1310`. |
| `display_name` | Human-readable name. |
| `standard.organization` | e.g. ITU-T, IEC or manufacturer. |
| `standard.recommendation` | e.g. G.652, G.655; nullable for non-standard product profiles. |
| `standard.variant` | e.g. G.652B, G.652D, G.655; do not infer from the family name. |
| `fiber_class` | e.g. single-mode, multimode step-index, multimode graded-index, specialty. |
| `wavelength_coverage_nm` | Declared valid range; resolution must fail outside it. |
| `spectral_properties` | Attenuation and chromatic dispersion as wavelength-indexed values/ranges/curves, not global constants. |
| `pmd_coefficient` | Value, unit, statistical/maximum basis and source, when available. |
| `effective_area_m2` | Optional where relevant to nonlinear models. |
| `nonlinear_parameters` | Optional model inputs such as nonlinear coefficient, with units and provenance. |
| `validity_conditions` | Temperature, cable condition, measurement method, wavelength and other stated conditions. |
| `provenance` | Source type, title/URL or document identifier, revision/date, page/table, extraction note, access date, and SHA-256 where applicable. |
| `limitations` | Explicitly states missing, assumed or unverified values. |
| `extensions` | Namespaced optional metadata for future model-specific properties. |

The schema should support a parameter being a **typical value**, **maximum**, **minimum**, **range**, **measured value** or **course exercise input**. Do not treat these as interchangeable.

### 4.2 Wavelength resolution

Implement a resolver with explicit rules:

- Exact data point at requested wavelength: use it.
- A value valid across a declared wavelength interval: use it only inside that interval.
- A curve with bracketing points: interpolate only when the profile declares the interpolation method (initially linear interpolation is sufficient for tabulated data).
- Requested wavelength outside profile coverage: fail with a typed error.
- Never extrapolate silently.
- Never substitute the nearest telecom window or a different fiber family.

The resolution result must preserve the source values, interpolation method and contributing points so it can be recorded in the calculation report.

### 4.3 Provenance rules

Use these source categories explicitly:

- `standard` — official recommendation/specification; cite exact revision and clause/table.
- `datasheet` — manufacturer-specific product datasheet; identify manufacturer, product and revision.
- `paper` — peer-reviewed or other technical publication; cite exact work and table/figure.
- `course_material` — value stated in the uploaded university material or exam.
- `synthetic` — intentionally invented study value; visibly label it synthetic.
- `measurement` — value derived from a documented measurement campaign.

**Important:** The exam's G.652B/G.655 numeric inputs are course exercise values. They must be stored as such, not represented as verified normative ITU-T limits. An ITU-T recommendation identifier alone does not prove every numeric field is a normative limit.

Each calculation result must include:

- scenario SHA-256;
- profile IDs and SHA-256 values;
- component profile IDs and hashes;
- engine version and selected model versions;
- resolved spectral values and interpolation metadata;
- assumptions and warnings;
- UTC calculation timestamp;
- input and output units.

### 4.4 Component profiles

The component catalogue must be data-driven as well. Initially model:

- connectors: insertion loss per mated connection;
- splices: insertion loss per splice;
- passive splitters: split ratio and insertion loss per output port;
- EDFAs: operating band, gain range, target gain, noise figure, saturation/output constraints where available;
- 3R regenerators: regeneration capability, supported rates/wavelength bands and explicitly idealized/reset assumptions;
- optional attenuators, filters, ROADMs and dispersion-compensation fiber in later tasks.

For splitters, support both an explicit measured/datasheet insertion loss and an ideal theoretical split loss. If a scenario/profile provides the explicit insertion loss, use that value. Do not add theoretical split loss on top of the explicit insertion loss.

For EDFAs, gain alone is insufficient for a physical QoT claim. Record band, noise figure and output constraints. If only gain arithmetic is performed, label the output as a gain-budget estimate, not a full amplifier feasibility validation.

### 4.5 Engineering scenario schema

Scenarios must be separate from the current ROADM canonical topology. The first schema version should be capable of representing a route as a graph so that the PON splitter example does not force a point-to-point-only model.

At minimum, represent:

- scenario identity, purpose and description;
- source and destination endpoints;
- transmitter power, wavelength, spectral width and bit rate;
- receiver sensitivity and required BER;
- nodes/components along a route;
- directed route edges with fiber profile ID and length;
- connector counts/loss references;
- splice counts/loss references or an explicitly selected reel-derived mode;
- splitter nodes and output ports;
- margins/penalties/coding gain, each as a separately named quantity;
- optional repeater/EDFA/3R placement;
- calculation policy (course-compatible approximation or discrete component accounting);
- declared assumptions and source references.

The graph model should permit multiple routes and branches. Version 1 only needs route enumeration sufficient for the supplied examples; advanced routing optimization can be deferred.

---

## 5. Calculation-engine requirements

All functions must be deterministic, pure where practical, typed, unit-explicit and independently testable.

### 5.1 Unit handling

Use SI/internal canonical values and explicit unit-bearing field names. At minimum support:

- dBm and dB;
- dB/km;
- km and m;
- nm;
- ps/(nm·km);
- ps/√km for PMD coefficient (or an internally canonical equivalent with a clearly tested conversion);
- bit/s, Mbps, Gbps;
- ps, ns;
- Hz where required by simulator adapters.

Implement and test conversions such as dBm↔mW and wavelength↔frequency. Do not add raw dBm and dB values as though they were the same quantity. Reject NaN, infinity, booleans-as-numbers, negative physical lengths and invalid units.

### 5.2 Power budget

Provide a component-by-component power-budget function. A suitable decomposition is:

```text
fiber_loss_db       = Σ(span_length_km × resolved_fiber_attenuation_db_per_km)
fiber_aging_db      = Σ(span_length_km × fiber_aging_db_per_km)
connector_loss_db   = Σ(connector_count × connector_loss_each_db)
splice_loss_db      = Σ(splice_count × splice_loss_each_db)
splitter_loss_db    = Σ(selected splitter output insertion losses)
other_passive_db    = Σ(other passive component losses)
physical_loss_db    = sum(all physical path losses)
received_power_dbm  = transmitter_power_dbm - physical_loss_db
raw_power_margin_db = received_power_dbm - receiver_sensitivity_dbm
```

Keep these quantities distinct:

- **physical loss** — losses actually in the optical path;
- **fiber aging allowance** — course/design reserve or a modeled additional coefficient;
- **equipment aging allowance** — system reserve, not fiber attenuation;
- **ISI penalty** — separate penalty/reserve;
- **safety margin** — separate reserve;
- **FEC coding gain** — if positive gain, it improves effective sensitivity;
- **FEC penalty** — if the user explicitly says it is a penalty, it reduces margin.

The engine must not guess whether an ambiguous `FEC = 2 dB` is coding gain or penalty. Require a policy such as `fec_treatment: coding_gain` or `fec_treatment: penalty`, and emit a warning if the source did not define it.

Report:

- physical loss breakdown;
- received optical power;
- raw receiver margin;
- individual design reserves;
- final residual margin;
- feasibility and reason.

### 5.3 Splice accounting policies

Support two explicit splice policies:

1. `explicit_count`: use a scenario-supplied integer count and per-splice loss.
2. `course_reel_rate`: reproduce the course approximation `alpha_splice_db_per_km = splice_loss_each_db / reel_length_km`, then include it in the per-km attenuation coefficient.

Optionally support a physically discrete reel-count policy:

```text
number_of_reels = ceil(route_length_km / reel_length_km)
number_of_splices = max(0, number_of_reels - 1)
```

Do not silently switch between these methods. The exact discrete policy can create piecewise reach results, so report the selected policy and calculated count. Where the course example uses a continuous approximation, preserve it in the golden test even if a discrete construction model is also offered.

### 5.4 Chromatic dispersion

Implement both:

- accumulated chromatic dispersion: `D_total_ps_per_nm = Σ(D_i × L_i)`;
- approximate pulse broadening under the course's Gaussian convention: `sigma_chromatic_ps = abs(D_total_ps_per_nm) × delta_lambda_nm / 2.35`.

Implement the course maximum-reach equation with explicit documented units:

```text
Lmax_dispersion_km = 440 / (bit_rate_gbps × delta_lambda_nm × abs(D_ps_per_nm_km))
```

This form is valid for the course's stated convention/units. Keep the coefficient and assumptions in the model documentation; do not hide the unit conversion inside unexplained constants.

For links containing multiple fiber types (e.g. SMF + DCF), accumulate **signed** dispersion before taking the absolute value. Do not add absolute dispersion segment-by-segment, because that would make compensation impossible.

Allow an explicit maximum pulse-broadening/dispersion budget. If none is provided, return the calculated impairment without inventing a pass/fail threshold.

### 5.5 PMD

Implement first-order PMD delay estimate:

```text
pmd_delay_ps = pmd_coefficient_ps_sqrt_km × sqrt(length_km)
```

For mixed spans, document and validate the combination rule. A conservative independent-span approximation may be used only if clearly declared; do not silently combine PMD coefficients as a simple arithmetic sum.

PMD must be reported separately from chromatic dispersion. If a maximum permitted PMD delay or system-specific threshold is not supplied, the result must be `not_evaluated` for PMD feasibility, not `pass`.

### 5.6 Reach and limiting impairment

Calculate independently:

- attenuation-limited maximum reach;
- chromatic-dispersion-limited maximum reach;
- PMD-limited reach only when a threshold and valid model are supplied;
- any future modal/nonlinear/repeater constraints through registered model interfaces.

Then determine the maximum unregenerated reach as the minimum of the **evaluated** constraints. Preserve the per-constraint values and state which one limits the design.

If a constraint is missing or unevaluated, do not silently treat it as infinite physical reach; report it as unevaluated and state what additional input is needed.

### 5.7 Dispersion compensation

Implement a compensation calculator using signed accumulated dispersion:

```text
D_total = Σ(D_i × L_i)
```

It should solve for a target DCF length or a target residual dispersion where a feasible solution exists. Include a pulse-width-budget mode consistent with T2.3 Problem 5.

### 5.8 Repeater planning

Produce separate recommendations for:

- optical amplifier spacing/gain based on power budget;
- electrical 3R regeneration spacing based on accumulated dispersion and any other modeled impairments.

Do not claim that an EDFA resets chromatic dispersion. Do not claim that an idealized 3R node is a fully calibrated signal-level model.

The repeater output must include:

- segment-by-segment distances;
- estimated span losses;
- required gain at each amplifier;
- selected amplifier profile, gain limits and margin;
- 3R positions and the impairment reset assumptions;
- any violation of amplifier band, gain, output power or noise constraints;
- a clear distinction between a textbook gain-budget estimate and a validated GNPy QoT result.

---

## 6. Simulation integration requirements

### 6.1 Adapter pattern

Implement optional adapters with a shared capability-report interface. Each adapter should answer:

- Can this fiber profile be represented by the target simulator and pinned version?
- Is the requested wavelength band supported by the available equipment model?
- Are all required fiber properties available and convertible?
- Are connectors, splices, splitters, EDFAs and regenerators represented faithfully, approximately or not at all?
- Which properties are dropped, approximated or unsupported?
- Is the simulation suitable for qualitative study, quantitative calculation or neither?

An adapter must fail closed for a material mismatch. For example, a 1310 nm profile must not be sent into the current C-band-only reference topology and described as a valid O-band result.

### 6.2 GNPy adapter

The GNPy adapter is optional and version-specific. It must:

- target the pinned GNPy 3.0.1 model explicitly unless a separately reviewed version upgrade is performed;
- preserve `models/gnpy/MANIFEST.json` and existing equipment files;
- use a separate generated equipment/profile output for new supported models;
- map only fields whose meaning and units are validated;
- record the GNPy version, model manifest hash and mapping report;
- distinguish a successful JSON/model load from a physically valid representation;
- never fabricate APD BER, direct-detection receiver sensitivity or unsupported O-band behavior from coherent transceiver fields.

First integration target should be a G.655/C-band scenario if the pinned model can be extended and validated. G.652B at 1310 nm should remain analytical-only until a suitable and tested O-band model path is proven.

### 6.3 Mininet-Optical adapter

The current Mininet-Optical lab is designed around optical transport/ROADM emulation. Do not assume it has a native, quantitatively faithful PON splitter or APD receiver model.

The adapter must identify available emulation primitives and prototype a splitter/branch representation only if the semantics can be tested. If not, leave PON as an analytical engineering scenario and document that Mininet-Optical does not validate the splitter budget.

### 6.4 3R simulation semantics

The initial 3R element may be an idealized engineering abstraction with explicit input/output assumptions. It can reset a modeled accumulated impairment in a planning calculation, but it must not be represented as a vendor-calibrated regenerator or bit-accurate electrical waveform simulation.

---

## 7. AI-agent operating model

Use one lead/integration agent and specialist agents with exclusive file ownership. The lead agent must freeze interfaces before parallel implementation and merge only after tests.

### 7.1 Agent roles

| Agent | Role | Primary ownership |
|---|---|---|
| **A0 — Lead architect/integrator** | Owns scope, ADRs, task graph, branch/worktree coordination, interface freeze, integration and final acceptance. Does not independently rewrite specialist modules. | `engineering/ARCHITECTURE.md`, ADRs, integration points and final review. |
| **A1 — Domain schema/catalogue** | Designs profile/component/scenario schemas, validators, profile resolver and provenance contracts. | `engineering/schemas/`, `engineering/profiles/`, `catalog.py`, `profile.py`, `scenario.py`, schema tests. |
| **A2 — Analytical engine** | Implements units, link budget, dispersion, PMD, reach, compensation and repeater planning. | `engineering/optical_engineering/units.py`, model modules, `budget.py`, `reach.py`, `compensation.py`, `repeaters.py`. |
| **A3 — CLI/reporting** | Adds scenario commands, JSON/Markdown reports, result manifests and additive `labctl linkcalc` integration. | `engineering/optical_engineering/cli.py`, `report.py`, `scripts/labctl`, CLI tests. |
| **A4 — Simulation adapters** | Evaluates GNPy/Mininet-Optical mappings and implements only mappings proven valid. | `engineering/optical_engineering/adapters/`, optional adapter integration tests, model mapping documentation. |
| **A5 — Independent verification** | Designs golden, negative, property, regression and end-to-end test matrices; independently checks formulas and source ambiguities. | `engineering/tests/`, independent verification reports and findings. Must not approve its own implementation. |
| **A6 — Documentation/evidence** | Writes usage, catalog-authoring guide, model limitations, reproducibility instructions and evidence index. | `engineering/README.md`, `SCHEMA.md`, evidence reports and examples. |

### 7.2 Collaboration and file ownership rules

- A0 creates a task board and freezes the domain interfaces before A1/A2 parallel implementation.
- A1 owns profile/schema files. A2 consumes the frozen dataclasses/contracts and does not alter schemas unilaterally.
- A3 does not modify the calculator's mathematics. It invokes the public API and formats results.
- A4 may not edit existing pinned `models/gnpy/eqpt_config.json`, `topology/reference-diamond.yaml` or topology-v1 constraints without an explicit ADR and independent review.
- A5 writes independent tests from the requirements and course material; it must not weaken assertions merely to make implementation pass.
- A6 documents actual behavior only. Unsupported or untested claims must be labelled as limitations.
- Do not have two agents edit the same file concurrently. Use separate branches/worktrees when available; otherwise sequence tasks.
- No agent may delete existing evidence, historical task files or known failing test output. Preserve failed runs and explain them.
- No agent may change a golden expected value without a source citation, explicit rationale and A0 approval.

### 7.3 Standard task handoff

Every agent task must contain:

1. Task ID, owner and dependencies.
2. Exact files allowed to change.
3. Source requirements / formulas / data provenance.
4. Interface assumptions.
5. Implementation steps.
6. Automated tests and commands.
7. Acceptance criteria.
8. Evidence paths.
9. Known limitations and unresolved questions.
10. Commit/branch and handoff summary.

---

## 8. Phased execution plan and gates

Do not skip gates. The lead agent can parallelize only tasks whose contracts and file ownership are already frozen.

### Phase 0 — Repository audit and immutable baseline

**Owner:** A0, with A5 independently recording verification.  
**Goal:** Establish what is present and working before any change.

Steps:

1. Unpack/use the target repository and record the repository root, commit/hash if available, Python version, operating system and available Docker/GNPy capabilities.
2. Run `git status` and preserve unrelated user modifications; never reset or clean the workspace destructively.
3. Inspect current `topology/SCHEMA.md`, `topology/converters/canonical.py`, all topology converters, `models/gnpy/README.md`, GNPy manifests, `qot/worker.py`, `scripts/labctl`, and current tests.
4. Run the existing topology validation and topology test suite.
5. Discover and run the existing available test scripts for QoT, orchestration, adapters and observability. Record unavailable tests with exact reason; do not pretend they passed.
6. Capture SHA-256 hashes of `topology/reference-diamond.yaml`, current generated topology artifacts, `models/gnpy/MANIFEST.json` and pinned equipment files.
7. Run the existing regeneration/determinism test and retain output.
8. Create `engineering/evidence/implementation/baseline.md` and `baseline-hashes.txt`.

**Acceptance gate G0:**

- Existing behavior and hashes are recorded.
- Existing test results are recorded as PASS/FAIL/BLOCKED, with commands.
- Protected files are listed in an explicit no-touch register.
- A0 has confirmed no proposed task requires changing the existing topology-v1 semantics.

### Phase 1 — Architecture decision and interface freeze

**Owner:** A0. **Review:** A1, A2, A5.

Steps:

1. Write an ADR defining the independent `engineering/` domain and explaining why it is not part of the SDON topology schema.
2. Approve the versioned fiber profile, component profile, scenario and result contracts.
3. Approve internal units and model interfaces.
4. Decide how unknown/ambiguous parameters are represented: missing, `not_evaluated`, `assumption`, or explicit error. Do not silently use defaults for physical values.
5. Freeze the calculation function signatures and result schema before specialist agents implement them.
6. Define the GNPy and Mininet-Optical capability-report shape.
7. Agree that analytical operation has no runtime dependency on GNPy or Docker.

Suggested public API shape (names may be adapted, semantics must be preserved):

```python
load_fiber_profile(profile_id: str) -> FiberProfile
validate_scenario(document: dict) -> ValidatedScenario
resolve_fiber_properties(profile: FiberProfile, wavelength_nm: float) -> ResolvedFiberProperties
calculate_power_budget(scenario: ValidatedScenario) -> PowerBudgetResult
calculate_dispersion(scenario: ValidatedScenario) -> DispersionResult
calculate_pmd(scenario: ValidatedScenario) -> PMDResult
calculate_reach(scenario: ValidatedScenario) -> ReachResult
plan_repeaters(scenario: ValidatedScenario) -> RepeaterPlan
calculate_compensation(scenario: ValidatedScenario) -> CompensationResult
```

**Acceptance gate G1:**

- Schemas and public contracts are reviewed and versioned.
- A1/A2/A3/A4/A5 have non-overlapping file ownership.
- No open design issue can cause different agents to implement incompatible units or FEC semantics.

### Phase 2 — Fiber/component catalogue and profile validation

**Owner:** A1. **Independent review:** A5.

Steps:

1. Implement schema files and a deterministic profile loader/validator.
2. Implement wavelength-range checking and explicit interpolation behavior.
3. Implement provenance validation and profile hash generation.
4. Implement component profile loading for connectors, splices, splitters, EDFAs and idealized 3R elements.
5. Add initial profiles from the exam/course inputs. Give them names that identify them as course inputs, not authoritative standard limits.
6. Add negative cases for missing source, bad units, impossible ranges, unsupported wavelength, ambiguous variant, malformed spectral curve and duplicate identifiers.
7. Add a profile-authoring guide describing how to add a new fiber without writing Python code.

Initial profile files should be separate entries for at least:

- course G.652 at 1300 nm (T2.3 Problem 1);
- course G.652B at 1310 nm (exam B);
- course G.655 at 1550 nm (exam B and V / T2.3 Problem 4);
- course G.653 at 1550 nm (T2.3 Problem 2);
- course SMF with positive dispersion and DCF with negative dispersion (T2.3 Problem 5).

Do not assume a single `G.652` profile is interchangeable with `G.652B`, `G.652D` or another vendor-specific variant.

**Acceptance gate G2:**

- All profile/component files validate against a versioned schema.
- Profile resolution is wavelength-aware and rejects extrapolation.
- Profile hashes and provenance are emitted deterministically.
- A new profile can be added with data only when it uses already-supported model fields.

### Phase 3 — Analytical calculation core

**Owner:** A2. **Independent verification:** A5.

Implementation order:

1. `units.py`: conversions, typed quantities or validated unit-bearing primitives.
2. `models/attenuation.py`: fiber, connector, splice, splitter and other passive losses.
3. `budget.py`: received power, power budget, reserves, residual margin and feasibility.
4. `models/chromatic_dispersion.py`: accumulated signed dispersion, course broadening and reach formulas.
5. `models/pmd.py`: PMD estimate and threshold handling.
6. `reach.py`: compare evaluated constraints and identify limiting impairment.
7. `compensation.py`: signed SMF/DCF compensation and residual dispersion.
8. `repeaters.py`: power amplifier plan and 3R regeneration placement.
9. `results.py`: stable typed outputs, warnings, reasons and provenance.

Requirements:

- Do not add dependencies without an ADR and concrete benefit.
- Do not import GNPy from the analytical core.
- Do not return boolean `feasible=true` if a required impairment was not evaluated; use explicit statuses such as `feasible`, `infeasible`, `indeterminate` and per-model `not_evaluated`.
- Preserve full-precision internal calculations; round only in presentation.
- Results must expose formula IDs/version and each intermediate value needed to independently reproduce the answer.

**Acceptance gate G3:**

- Unit tests pass without Docker/GNPy.
- Golden formula tests pass within documented numeric tolerances.
- Input and output units are unambiguous.
- Ambiguous FEC, PMD thresholds and splice accounting produce explicit assumptions/warnings.

### Phase 4 — Golden course/exam scenarios

**Owner:** A5 creates expected values; A1 creates data files; A2 fixes implementation only after independent review.

Create one machine-readable scenario per exercise part, not a single combined file with hidden parameter overrides.

Required scenarios and golden checks:

#### T2.3 Problem 1 — 60 km, G.652, 155 Mbps, 2nd/3rd window

Inputs from the presentation:

- G.652 course profile;
- `D(1300 nm) = 3 ps/(nm·km)`;
- `D(1550 nm) = 20 ps/(nm·km)`;
- laser spectral width 3 nm;
- bit rate 155 Mbps.

Golden checks using the course equation:

- 1300 nm dispersion reach: approximately **315 km**.
- 1550 nm dispersion reach: approximately **47 km**.
- At 50 km, maximum bit rate at 1300 nm: approximately **0.977 Gbps**.

**Source inconsistency to preserve:** the exercise statement says 60 km, while its part-b worked solution uses 50 km. Store the part-a link length and part-b calculation length separately, identify the discrepancy in the scenario/report, and do not silently “correct” the presentation. A separate 60 km part-b calculation should yield approximately 0.815 Gbps.

#### T2.3 Problem 2 — 50 km, G.653, STM-4

Inputs:

- transmitter -3 dBm; receiver sensitivity -38 dBm;
- G.653 at 1550 nm; attenuation 0.35 dB/km;
- fiber aging 0.05 dB/km;
- dispersion 3 ps/(nm·km); spectral width 2 nm;
- bit rate 622 Mbps;
- 2 km reels, 0.1 dB/splice;
- 2 connectors at 0.7 dB each;
- equipment aging 3 dB, ISI 1 dB, safety margin 1 dB.

Golden course checks:

- splice count `50/2 - 1 = 24` under the course's stated convention;
- fiber loss 20.0 dB;
- splice loss 2.4 dB;
- connector loss 1.4 dB;
- total allocated loss/reserves 28.8 dB;
- excess power margin 6.2 dB;
- dispersion reach approximately **117.9 km**.

Use a `course_reel_rate` or an explicitly documented course-count policy so the result reproduces the presentation.

#### T2.3 Problem 3 — raise previous link to 2.5 Gbps

Golden checks:

- dispersion reach approximately **29.3 km** for 2 nm spectral width and 3 ps/(nm·km);
- a 50 km segment is not feasible on dispersion under the course model;
- the report should present the course alternatives: an intermediate 3R regenerator or a narrower laser (the slides state below 1 nm).

Do not claim the narrower-laser alternative is sufficient without recalculating using the exact selected spectral width.

#### T2.3 Problem 4 and Exam V Problem 2 — 700 km G.655 backbone

Inputs:

- 2.5 Gbps, 1550 nm, Δλ = 0.1 nm;
- PT = 0 dBm, receiver sensitivity = -35 dBm;
- fiber loss 0.35 dB/km; aging 0.05 dB/km;
- G.655 chromatic dispersion 5 ps/(nm·km);
- 2 km reels, 0.1 dB/splice;
- 2 connectors at 0.7 dB each;
- equipment aging 3 dB, ISI 1 dB, safety margin 1 dB.

Golden checks:

- equivalent course splice attenuation = 0.05 dB/km;
- total course attenuation coefficient = 0.45 dB/km;
- attenuation-limited reach approximately **63.5 km**;
- chromatic-dispersion reach **352 km**;
- limiting impairment = **attenuation**;
- 350 km half-route gain calculation = **135.9 dB** under the course's connector/equipment assumptions.

**Source arithmetic discrepancy to preserve and flag:** the slide proposes two 30 dB plus three 25 dB amplifiers, whose sum is 135 dB, which is 0.9 dB below the computed 135.9 dB requirement. The tool must flag the proposed combination as short by 0.9 dB before any further engineering margin; it must not mark it as sufficient.

#### T2.3 Problem 5 — SMF + DCF dispersion compensation

Inputs:

- SMF dispersion = +17 ps/(nm·km);
- DCF dispersion = -80 ps/(nm·km);
- bit rate = 10 Gbps;
- Δλ = 0.2 nm;
- maximum pulse broadening = 1/4 bit period.

Golden checks:

- bit period = 100 ps;
- permitted broadening = 25 ps;
- SMF length ≈ **17.3 km** (the slide rounds the design value to 20 km);
- DCF length ≈ **3.7 km**;
- signed accumulated dispersion approximately cancels.

The report must preserve the distinction between the algebraic result (17.3 km) and the slide's rounded design suggestion (20 km).

#### Exam B / Exam V Problem 1 — 6 km PON access path

Inputs:

- 6 km G.652 fiber at 1300 nm, 0.4 dB/km;
- laser 0 dBm; receiver sensitivity -30 dBm;
- 7 connectors × 0.6 dB;
- 6 splices × 0.2 dB;
- 2 splitter outputs, each with stated insertion loss 9 dB;
- system margin 2 dB;
- FEC marked 2 dB, with treatment ambiguous in the exam.

Golden physical-loss checks:

- fiber = 2.4 dB;
- connectors = 4.2 dB;
- splices = 1.2 dB;
- splitters = 18.0 dB;
- physical total = **25.8 dB**;
- received power = **-25.8 dBm**;
- raw power budget = **30 dB**.

Run at least two explicit FEC interpretations:

- FEC treated as a 2 dB additional penalty: residual after FEC and 2 dB system margin = **0.2 dB**.
- FEC treated as a 2 dB coding gain: residual after coding gain and 2 dB system margin = **4.2 dB**.

The scenario/report must flag that the exam text does not clarify which convention is intended. It must not pick one silently.

#### Exam B Problem 2 — 10 Gbps G.652B vs G.655

Use the exam inputs:

- PT = -3 dBm; receiver sensitivity = -25 dBm;
- bit rate = 10 Gbps; Δλ = 0.1 nm;
- G.652B at 1310 nm: 0.4 dB/km and D = 2 ps/(nm·km);
- G.655 at 1550 nm: 0.3 dB/km and D = 5 ps/(nm·km);
- fiber aging 0.05 dB/km;
- 5 km cable reels and 0.1 dB/splice;
- two connectors at 0.7 dB each (the exam does not specify the number; this is a declared assumption to mirror the course two-terminal examples);
- equipment aging 3 dB, ISI 1 dB, safety margin 1 dB.

For the course's average splice-loss-per-km method:

| Output | G.652B | G.655 |
|---|---:|---:|
| Equivalent splice attenuation | 0.02 dB/km | 0.02 dB/km |
| Total attenuation coefficient | 0.47 dB/km | 0.37 dB/km |
| Attenuation reach | ≈ 33.2 km | ≈ 42.2 km |
| Chromatic-dispersion reach | 220 km | 88 km |
| Limiting impairment | Attenuation | Attenuation |

The scenario must carry an explicit `assumed_connector_count: 2` note. Also test sensitivity at 0 and 4 connectors so the impact of the unspecified quantity is visible.

PMD values in the exam are 0.2 ps/√km for G.652B and 0.1 ps/√km for G.655. Report the estimated PMD delay at the attenuation reach, but do not make PMD a pass/fail constraint without a stated allowable PMD/pulse-width budget.

**Acceptance gate G4:** All listed cases have machine-readable fixtures, golden tests, human-readable reports and source/assumption notes. A5 independently recomputes the expected values.

### Phase 5 — CLI and reports

**Owner:** A3. **Review:** A0/A5.

Add commands to `scripts/labctl` without changing existing command semantics:

```bash
./scripts/labctl linkcalc validate engineering/scenarios/exams/exam-b-pon-6km.yaml
./scripts/labctl linkcalc budget engineering/scenarios/exams/exam-b-pon-6km.yaml
./scripts/labctl linkcalc reach engineering/scenarios/exams/exam-b-10g-dual-fiber.yaml
./scripts/labctl linkcalc repeaters engineering/scenarios/course/t23-problem-4-g655-700km.yaml
./scripts/labctl linkcalc compensate engineering/scenarios/course/t23-problem-5-smf-dcf.yaml
./scripts/labctl linkcalc all engineering/scenarios/exams/exam-v-g655-700km.yaml --format json
```

These are target interfaces, not existing commands. The CLI may use a dedicated Python entry point but must be dispatched by `labctl`.

CLI requirements:

- non-zero exit status for invalid scenario/profile or failed required calculation;
- machine-readable JSON output for automation;
- readable table/Markdown output for students;
- optional report output path;
- deterministic JSON fields/order where practical;
- include assumptions/warnings, not just final numbers;
- no Docker requirement for analytical commands;
- clear distinction between computation errors and engineering infeasibility.

**Acceptance gate G5:** CLI tests pass in a clean environment with no running stack. Existing `labctl` commands continue to behave identically.

### Phase 6 — Simulation capability and adapters

**Owner:** A4. **Review:** A0/A5.

Steps:

1. Inventory exact support in the pinned GNPy 3.0.1 version for the desired wavelength bands and fiber fields. Cite upstream model definitions and the project's pinned equipment/model manifests.
2. Implement a capability report for each profile/scenario and each target adapter.
3. Prototype one G.655 scenario in GNPy only if band, spectral properties, amplifier data and required metrics can be mapped correctly.
4. Test whether the output can be compared with the analytical result for attenuation/dispersion-related properties, and document why any metrics differ.
5. Investigate Mininet-Optical's available optical elements for splitter branching and 3R behavior. Do not claim quantitative PON power validation if the emulation element cannot represent the insertion loss and branch semantics.
6. Keep G.652B at 1310 nm analytical-only unless a genuine O-band simulation path is implemented and verified.
7. Add integration tests only for supported combinations. Unsupported combinations must have negative tests proving they fail with useful explanations.

**Acceptance gate G6:**

- Every adapter produces a machine-readable capability/mapping report.
- At least one supported end-to-end simulation path works if the pinned simulator supports it.
- Unsupported wavelength bands/components are rejected explicitly.
- Existing GNPy and ONOS baselines remain unchanged unless the ADR-approved mapping requires additive configuration.

### Phase 7 — System-level test campaign

**Owner:** A5. **Execution:** A2/A3/A4 as needed. **Approval:** A0.

Run the test matrix in Section 9 and publish a signed-off evidence report.

**Acceptance gate G7:** All mandatory tests pass; any blocked simulator tests have an exact environment limitation and are not represented as passing. No critical or high-severity open defect remains in formulas, units, data provenance or simulator mapping.

### Phase 8 — Documentation, examples and final handoff

**Owner:** A6. **Review:** A0/A5.

Deliver:

- `engineering/README.md`: installation-free analytical quick start and examples;
- `engineering/ARCHITECTURE.md`: subsystem boundaries and data flow;
- `engineering/SCHEMA.md`: schemas, units, resolver rules and validation;
- `engineering/PROFILES.md` or equivalent: how to add a new fiber/component profile;
- formula reference with source/course convention and validity limits;
- simulator capability matrix;
- examples for every course/exam scenario;
- implementation evidence index and test report;
- maintenance notes for adding new standards/recommendations.

The final handoff must state what works analytically, what is simulator-backed, what is an idealized approximation and what remains unsupported.

**Acceptance gate G8:** A new developer can add a supported fiber profile from the guide, run validation and execute a scenario without modifying calculation code.

---

## 9. Extensive test strategy

Testing must be layered. A passing CLI smoke test is not sufficient.

### 9.1 Schema/catalog tests

- valid profile, component and scenario files;
- missing/duplicate IDs;
- unsupported schema versions;
- missing provenance or invalid source category;
- invalid units or unit/value mismatch;
- NaN, infinity, boolean numeric values;
- negative fiber length/attenuation or invalid splitter ratio;
- impossible wavelength ranges;
- out-of-range wavelength request;
- non-monotonic spectral sample sequence;
- interpolation not declared;
- no silent extrapolation;
- unknown fiber profile and unknown component profile;
- same profile loaded twice yields identical resolved values and hash.

### 9.2 Mathematical unit tests

- dBm↔mW round trips;
- attenuation additivity in dB;
- fiber loss scales linearly with length for constant attenuation;
- dBm received power calculation;
- splitter explicit insertion loss is not double-counted with ideal split loss;
- chromatic dispersion sign handling and cumulative cancellation;
- course pulse-broadening equation;
- PMD square-root distance behavior;
- reach calculation chooses the smallest evaluated physical constraint;
- unknown constraints remain `not_evaluated`;
- exact threshold and just-over/just-under boundary cases;
- repeater gain and segment arithmetic;
- FEC coding-gain and penalty modes produce distinct expected outputs.

### 9.3 Golden tests

Every scenario in Phase 4 must have golden values in a separately reviewed fixture. Expected values must not be copied from the implementation under test.

Use reasonable tolerances and explain them. For textbook examples, retain enough precision to detect mistakes while allowing small floating-point differences.

### 9.4 Property and sensitivity tests

At minimum, verify these invariants over a useful parameter range:

- increasing fiber attenuation cannot increase attenuation-limited reach;
- increasing connector/splice/splitter loss cannot increase received power or residual margin;
- increasing transmitter power cannot reduce power margin;
- a more sensitive receiver (more negative dBm threshold) cannot reduce the available power budget;
- increasing spectral width cannot improve chromatic-dispersion reach under the same model;
- increasing absolute chromatic dispersion cannot improve reach;
- a signed DCF segment can reduce residual accumulated dispersion;
- changing the fiber profile changes outputs only through the changed profile properties;
- reordering independent passive losses does not change their total path loss;
- adding a 3R regenerator only resets the impairment types explicitly declared by its model;
- changing a non-limiting parameter must not incorrectly change the selected limiting impairment.

Property tests may be implemented with deterministic parameter sweeps if adding Hypothesis is not justified. If a property-testing dependency is added, pin it and keep the ordinary test environment reproducible.

### 9.5 Scenario/network tests

- linear point-to-point path;
- two splitters in series;
- splitter branches with different output losses;
- two alternative paths with different losses;
- mixed fiber types in series;
- multiple wavelength windows;
- explicit connector/splice inventory;
- course reel-rate and discrete reel-count methods;
- a route with EDFA(s) and 3R boundary(ies);
- invalid graph: dangling node, cycle where disallowed, duplicate edge or path endpoint mismatch.

### 9.6 Regression tests

Before and after the extension:

- run `./scripts/labctl topology validate topology/reference-diamond.yaml`;
- run `topology-tests/` in the repository's normal environment;
- rerun topology generation and check for no unexpected drift;
- compare `topology/reference-diamond.yaml` and generated artifact hashes to Phase 0;
- verify `models/gnpy/MANIFEST.json` and pinned model hashes have not changed unexpectedly;
- run the existing QoT/orchestration/adapter/observability suites that are available;
- ensure analytical tests run with Docker stopped and GNPy imports unavailable.

A change to any protected artifact requires an ADR, explanation, before/after evidence and explicit A0 approval.

### 9.7 Simulator integration tests

For every claimed supported mapping:

- validate generated simulator input;
- load/run the simulator version actually pinned;
- capture stdout/stderr and exit code;
- capture profile/model hashes;
- compare comparable metrics with the analytical result;
- state expected discrepancy sources (e.g. noise, amplifier gain, ROADM losses, model simplification);
- test a deliberately unsupported wavelength/profile and assert a clear rejection.

Do not require the simulator to reproduce every textbook equation exactly. The objective is to establish a known mapping and quantify differences, not to force agreement by changing model parameters without evidence.

### 9.8 Reproducibility tests

- same input files + same code/model versions produce byte-identical canonical JSON result, excluding explicitly declared timestamp fields;
- result manifest includes all profile/scenario hashes;
- modifying one profile value changes its hash and result metadata;
- stale/missing catalog version fails clearly;
- a report can be regenerated from stored input/result JSON without re-running GNPy;
- no result uses an unrecorded default.

---

## 10. Required evidence and artifacts

Store evidence under `engineering/evidence/implementation/` or a versioned run directory. At minimum:

```text
engineering/evidence/implementation/
├── baseline.md
├── baseline-hashes.txt
├── architecture-decisions.md
├── schema-validation.txt
├── golden-test-report.txt
├── property-test-report.txt
├── regression-test-report.txt
├── simulator-capability-matrix.json
├── simulator-integration-report.md
├── final-test-matrix.md
├── limitations.md
└── SHA256SUMS
```

Each execution evidence bundle should include:

- date/time in UTC;
- repository commit/hash;
- Python/runtime version;
- exact command;
- exit code;
- stdout/stderr or retained logs;
- scenario and profile hashes;
- test count/pass/fail/skip/block status;
- known warnings and deviations.

Do not edit failed logs to make them look successful. A remediation run should create new evidence and reference the original failure.

---

## 11. Proposed capability matrix for the initial release

The extension should make its coverage explicit. The expected first release is:

| Capability | Analytical engine | GNPy | Mininet-Optical |
|---|---|---|---|
| G.652 at 1300 nm course example | Required | Unsupported until O-band model proven | Not required |
| G.652B at 1310 nm exam case | Required | Unsupported until O-band model proven | Not required |
| G.653 at 1550 nm course case | Required | Conditional on validated profile mapping | Not required |
| G.655 at 1550 nm exam/backbone case | Required | Target optional integration | Target optional integration only if semantics are valid |
| Connector/splice loss accounting | Required | Map only if model has validated representation | Emulation-specific/limited |
| 1:8 splitter cascade | Required | Conditional; do not assume | Conditional; do not assume native quantitative support |
| EDFA gain planning | Required at engineering-budget level | Target optional physical QoT integration | Existing emulator amplifier support may be useful, but validate actual behavior |
| 3R repeater placement | Required as a planning model | Not automatically equivalent to a true electrical regenerator | Not assumed to be bit-accurate |
| SMF + DCF signed compensation | Required analytically | Optional only after a validated DCF model is available | Not required |
| PMD estimate | Required when profile data exists | Conditional on GNPy parameter mapping | Not required |

This matrix is a target/limitation declaration, not a claim that all simulator integrations already work.

---

## 12. Risks, design cautions and stop conditions

### 12.1 Do not weaken the current SDON model

If an agent proposes removing pinned baseline checks, permitting arbitrary wavelength bands in the canonical topology, relaxing EDFA gain limits or changing the reference diamond to make an exam fixture validate, stop and ask A0 for an ADR. The correct solution is normally a new engineering profile or a dedicated simulator adapter.

### 12.2 Do not misrepresent course values as standards compliance

The exam gives example values for G.652B/G.655 and other fiber types. Treat them as course inputs. If the project later wants compliance-grade profiles, source the relevant ITU-T recommendation revision or vendor datasheet and model the specified limits/conditions correctly.

### 12.3 Do not hide formula conventions

The coefficient 440 in the course dispersion-reach equation embeds unit/convention assumptions. The factor 2.35 in pulse broadening reflects the course's Gaussian-width convention. Document these and test the unit contract. Do not present them as universal physical constants.

### 12.4 Do not assume missing exam data

- The 10 Gbps exam does not state the connector count; two connectors are an explicit, changeable assumption.
- The PON question does not define whether the 2 dB FEC value is gain or penalty.
- The exam gives PMD coefficients but not a complete PMD acceptance threshold.
- The course's 700 km EDFA example has a 0.9 dB discrepancy between computed required aggregate gain and the suggested five-amplifier sum.
- The course's 60 km statement and 50 km calculation in T2.3 Problem 1 differ.

These ambiguities must be surfaced in scenario input and reports.

### 12.5 Model boundaries

A textbook analytical budget, a GNPy QoT result and a Mininet-Optical emulation observation are different evidence types. Reports must identify which produced each metric. Never combine them into a single unlabeled “simulation result.”

### 12.6 Stop conditions

Stop implementation and request an A0 decision when:

- a change would modify protected reference topology behavior;
- a standards value cannot be traced to a credible source;
- two agents disagree on unit semantics or formula convention;
- a simulator adapter would require a silent or material approximation;
- a test is proposed to be skipped or weakened without a documented reason;
- a new dependency materially changes environment reproducibility;
- a golden result conflicts with the source presentation and the discrepancy cannot be represented explicitly.

---

## 13. Recommended agent task queue

The following task IDs can be copied into the repository's `.tasks/` directory, following its existing task-handoff style.

| Task ID | Owner | Dependencies | Deliverable |
|---|---|---|---|
| `TASK-LE-000-baseline` | A0/A5 | None | Baseline report, protected-file list, baseline hashes and test results. |
| `TASK-LE-001-architecture-contracts` | A0/A1/A2/A5 | LE-000 | ADR, schema/API contract, units and result semantics frozen. |
| `TASK-LE-002-profile-catalog` | A1 | LE-001 | Versioned fiber/component profiles, loaders, wavelength resolver and provenance validator. |
| `TASK-LE-003-calculation-core` | A2 | LE-001, LE-002 interface | Pure calculation models for budget, dispersion, PMD, reach, compensation and repeaters. |
| `TASK-LE-004-golden-scenarios` | A1/A5 | LE-002, LE-003 | Machine-readable course/exam scenarios and independently derived golden outputs. |
| `TASK-LE-005-cli-reporting` | A3 | LE-003, LE-004 | Additive `labctl linkcalc` CLI, JSON and readable reports. |
| `TASK-LE-006-simulator-capabilities` | A4 | LE-001, LE-002 | Capability report, supported mapping prototypes and unsupported-case tests. |
| `TASK-LE-007-system-test-campaign` | A5 | LE-003 through LE-006 | Full golden/property/negative/regression/integration test campaign. |
| `TASK-LE-008-documentation-evidence` | A6 | LE-002 through LE-007 | Profile authoring guide, architecture, formula references and evidence package. |
| `TASK-LE-009-final-independent-review` | A0/A5 | LE-008 | Final acceptance report, open limitations and handoff. |

### Suggested execution order

```text
LE-000
  |
LE-001
  |-------------------------|
LE-002                  A5 test design
  |
LE-003
  |
LE-004
  |-------------------------|
LE-005                  LE-006 (can be parallel)
  |-------------------------|
LE-007
  |
LE-008
  |
LE-009
```

The simulator adapter work may proceed in parallel with CLI work after the domain/profile interface is frozen. Do not parallelize profile-schema changes and calculation-core assumptions before LE-001 is approved.

---

## 14. Final acceptance checklist

### Architecture and extensibility

- [ ] New `engineering/` subsystem exists and is independent of the current SDON topology schema.
- [ ] Existing topology schema v1 and reference diamond retain their original behavior.
- [ ] Fiber properties are data-driven and wavelength-aware.
- [ ] Adding a new fiber using existing model properties requires no calculator code change.
- [ ] New physics can be added through a documented model interface.
- [ ] Profile and component provenance is validated and hashed.
- [ ] Unsupported wavelengths/profiles are rejected rather than silently approximated.

### Analytical functionality

- [ ] Power budgets include fiber, connector, splice, splitter and reserve breakdowns.
- [ ] FEC treatment is explicit and ambiguous exam input is surfaced.
- [ ] Course dispersion equation is implemented with documented units.
- [ ] Signed dispersion accumulation and DCF compensation work.
- [ ] PMD estimates are calculated and are not marked pass without a threshold.
- [ ] Attenuation/dispersion/PMD reach constraints are independent and comparable.
- [ ] EDFA and 3R placement are separate planning decisions.

### Validation

- [ ] All T2.3 Problems 1–5 have golden scenarios.
- [ ] Both uploaded exam PDFs have machine-readable scenarios.
- [ ] Known source discrepancies are preserved and flagged.
- [ ] Negative, property, sensitivity, boundary and graph tests pass.
- [ ] Current SDON regression tests pass.
- [ ] Simulator tests run only for declared-supported model combinations.
- [ ] Same inputs/models produce reproducible results and provenance.

### Handoff

- [ ] `labctl linkcalc` is documented and works without Docker.
- [ ] Fiber-profile authoring guide exists.
- [ ] Formula/model limitations and simulator capability matrix are published.
- [ ] Evidence files and checksums are present.
- [ ] A5 has completed an independent review.
- [ ] A0 has recorded final acceptance and remaining limitations.

---

## 15. Source material to use during implementation

The agent team must treat the supplied course sources as the basis for reproducing course-specific conventions and examples:

- `T2.1. Propagacion FO (teoría)(1).ppt` — fiber fundamentals, attenuation, chromatic dispersion, PMD, pulse broadening and bandwidth relationships.
- `T2.2. Sistemas Opticos (método)(1).ppt` — optical system design criteria, transmitter/receiver parameters, power budget, repeater sections and bandwidth constraints.
- `T2.3. Calculo Enlace (ejercicios)(1).ppt` — worked examples 1–5, including G.652/G.653/G.655 reach, 700 km repeater design and SMF/DCF compensation.
- `B-(imprimir 7 copias)(1).pdf` — exam dated 30 November 2026: 6 km PON link and 10 Gbps G.652B/G.655 comparison.
- `V-(imprimir 12 copias)(1).pdf` — exam dated 4 November 2026: 6 km PON link and 700 km G.655 backbone design.

When a course slide, exam statement and a general standards document differ, preserve the course exercise as a course-input fixture and document the discrepancy. Do not silently replace the course's conventions with a different convention.

---

**Final implementation principle:** make the analytical engine generic and profile-driven; keep the existing SDON topology and GNPy model set protected; make simulator support an explicit adapter capability rather than an assumption. This gives the lab room to add G.652 variants, G.655, G.653, multimode fibers, DCF, vendor-specific cable profiles and future standards without redesigning the entire system.
