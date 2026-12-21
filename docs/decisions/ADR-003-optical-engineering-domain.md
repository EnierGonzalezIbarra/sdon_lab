# ADR-003: Independent optical link-engineering domain (`engineering/`)

- Status: **Accepted** (interface freeze for TASK-LE-001, gate G1)
- Date: 2026-12-21
- Author: A0 (lead architect/integrator)
- Scope: where optical link-engineering calculations (power budgets, reach,
  dispersion, PMD, compensation, repeater planning) live, and how they relate
  to the existing SDON topology / GNPy / Mininet-Optical subsystems.
- Binding contract: `engineering/CONTRACTS.md` (same directory as this ADR's
  package; created by A0 in the same task).

## 1. Decision

Add a **new top-level `engineering/` package** (`engineering.optical_engineering`)
implementing a standalone, profile-driven analytical link-engineering subsystem,
dispatched through an **additive** `labctl linkcalc` command group. The
subsystem:

1. Is **data-driven**: fiber standards, vendor variants and component
   definitions are versioned YAML profile files validated against schemas.
   Adding a profile that uses already-supported physical models requires only
   a profile file + tests — **no calculation-code branches** (no
   `if fiber_type == "G652B"` anywhere in formulas).
2. Is **independent at import time** of Docker, ONOS, Mininet-Optical and
   GNPy. The analytical core imports only the Python standard library +
   PyYAML (both already used by the lab). `jsonschema` is NOT available on the
   host, so validation is hand-rolled following the repo's existing
   `list[str]` rule-class convention (`topology/converters/canonical.py`).
3. Keeps **three concepts separate**: fiber standard/profile (reusable physics
   description), engineering scenario (one design: route, components,
   operating point), and simulator model mapping (version-specific translation
   with an explicit capability verdict).
4. Reaches simulators **only through additive adapters** that emit a
   machine-readable capability report and fail closed on material mismatch.
   Analytical results are never labelled simulator results and vice versa.

## 2. Why not extend the existing subsystems

| Alternative | Rejection reason |
|---|---|
| Extend `topology/SCHEMA.md` (v1) with budget fields | v1 is the ROADM/SDON topology contract with pinned GNPy baseline checks (SSMF/NZDF/LOF, C band, one EDFA per link). Loosening it to admit 1310 nm / APD / PON / exam values would break the protected reference-diamond semantics (plan §2.2, §12.1). |
| Put calculations in `qot/worker.py` | The worker is a stateful GNPy QoT evaluator with a typed result contract; plan §2.1 forbids overloading it with textbook budgets or APD assumptions. |
| Put calculations in `orchestrator/` | Orchestrator owns QoT-aware routing/admission; it must not own engineering math (plan §2.1). |
| Reuse `topology/reference-diamond.yaml` as scenario store | It is byte-protected (`f639873f…`); exam scenarios are a different domain object. |

## 3. Consequences

- **Protected**: every file in the baseline no-touch register
  (`engineering/evidence/implementation/baseline.md` §2) stays unchanged,
  except `scripts/labctl` which receives an additive `linkcalc` case that
  changes no existing subcommand's behaviour.
- **Course values are course values**: exam G.652B/G.655 numbers are stored
  with `provenance.source_type: course_material`; an ITU-T recommendation
  identifier never upgrades a course exercise value to a normative limit.
- **Ambiguity is data, not silence**: FEC treatment, splice policy, connector
  counts and PMD thresholds are explicit scenario fields or typed
  `not_evaluated` results; ambiguous exam inputs produce warnings, never
  silent defaults.
- **Cost if wrong**: if a future compliance-grade profile is needed, it is
  added as a new profile file with standard/datasheet provenance — the engine
  is unaffected. If a genuinely new physical model is needed, it lands behind
  the registered model interface (plan §3.4 decision tree).

## 4. Ownership (frozen, non-overlapping)

| Agent | Writable paths |
|---|---|
| A0 (lead) | `docs/decisions/ADR-003-*`, `engineering/CONTRACTS.md`, `engineering/ARCHITECTURE.md`, `.tasks/TASK-LE-*`, `engineering/evidence/implementation/*-report*` entries, integration merges |
| A1 schema-catalogue | `engineering/schemas/`, `engineering/profiles/`, `engineering/scenarios/` (data), `optical_engineering/{catalog,profile,scenario,graph,provenance}.py`, `engineering/tests/catalog/`, `engineering/tests/fixtures/profiles/` |
| A2 analytical-engine | `optical_engineering/{units,results,budget,reach,compensation,repeaters}.py`, `optical_engineering/models/`, `engineering/tests/unit/` |
| A3 cli-reporting | `optical_engineering/{cli,report}.py`, additive `linkcalc` case in `scripts/labctl`, `engineering/tests/cli/` |
| A4 simulation-adapters | `optical_engineering/adapters/`, `engineering/tests/integration/adapters/`, `engineering/evidence/implementation/simulator-capability-matrix.json` |
| A5 independent-verification | `engineering/tests/{golden,properties,scenarios}/`, `engineering/tests/fixtures/golden/`, `engineering/tests/run_all.sh`, verification reports |
| A6 documentation-evidence | `engineering/README.md`, `engineering/SCHEMA.md`, `engineering/PROFILES.md`, evidence index reports |

`optical_engineering/errors.py` and `__init__.py` are **contract files owned by
A0** (frozen taxonomy + version constants); specialists import them and never
edit them. An interface mismatch discovered by any specialist is reported to
A0 for an ADR/interface change — never patched unilaterally in another
agent's file.
