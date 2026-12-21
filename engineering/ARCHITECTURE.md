# ARCHITECTURE.md — optical link-engineering subsystem

- **Status:** Frozen at TASK-LE-001 (gate G1), 2026-12-21. Owner: A0.
- **Binding contract:** `engineering/CONTRACTS.md` (interfaces, units, results, errors).
- **Domain decision:** `docs/decisions/ADR-003-optical-engineering-domain.md`.
- **Spec authority:** `AI_AGENT_PLAN_OPTICAL_LINK_ENGINEERING.md` §3–§6.

## 1. What this subsystem is

A standalone, **data-driven analytical link-engineering** domain: power budgets,
attenuation/dispersion/PMD reach, signed dispersion compensation, and repeater
planning for course/exam optical-link designs — plus **capability-reported,
optional** bridges into the lab's existing simulators (GNPy, Mininet-Optical).

It is deliberately NOT part of the SDON topology/QoT stack:

```
            ┌────────────────────────── engineering/ (NEW, offline) ─────────────────────────┐
            │                                                                                 │
 YAML ──► schemas ──► catalog/profile/scenario ──► calculation core ──► results ──► CLI/report│
 (data)   (versioned)   (validated, hashed,         (pure, generic,       (typed,    (labctl  │
            JSON Schemas) wavelength-resolved)       profile-driven)      provenance) linkcalc)│
                          │                                    │                                │
                          │ prof hashes                        │ analytical verdict            │
                          ▼                                    ▼                                │
            ┌──────────────────────────────┐      ┌──────────────────────────────┐             │
            │ adapters/ (OPTIONAL, A4)     │      │ existing SDON lab (PROTECTED)│             │
            │  gnpy.py  (pinned 3.0.1)     │      │  topology/ v1 (reference-   │             │
            │  mnoptical.py (pinned 7ba048f)│     │  diamond, pinned GNPy model │             │
            │  → CapabilityReport,         │      │  set), qot/worker, orchestrator│           │
            │    fail-closed on mismatch   │      │  — untouched by this work    │           │
            └──────────────────────────────┘      └──────────────────────────────┘             │
            └─────────────────────────────────────────────────────────────────────────────────┘
```

## 2. Three concepts, kept separate (plan §3.2)

1. **Fiber/component profile** — reusable physics description (standard, variant,
   wavelength coverage, spectral properties, provenance). `course-g652b-1310` is a
   profile; it is not a 6 km link.
2. **Engineering scenario** — one design: route graph, operating point, component
   counts/policies, reserves, FEC treatment, assumptions. References profiles by id.
3. **Simulation model mapping** — version-specific translation into a simulator
   representation with an explicit capability verdict. Analytical usability of a
   profile implies NOTHING about simulator representability (G.652B@1310 nm stays
   analytical-only until an O-band path is proven; plan §6.2, §11).

## 3. Data-driven extensibility (plan §3.3–§3.4)

The calculation engine consumes **resolved numeric values**, never profile identity.
There are no `if fiber_type == "..."` branches anywhere in formulas (A5 enforces by
grep + golden matrix). Adding capability follows the decision tree:

| Change | Work required |
|---|---|
| New fiber/vendor variant using existing fields | **Profile YAML + tests only** — zero calculation-code change |
| Existing model + new optional parameter | Schema extension (compatible) + docs + tests; older profiles keep validating |
| New physical phenomenon | New model behind `models/interfaces.py`, registered in `models/__init__.py`, golden-tested |
| Simulator cannot represent a profile | Adapter returns explicit `unsupported` capability report; analytics unaffected |

## 4. Data flow (one calculation)

1. `labctl linkcalc budget <scenario.yaml>` (A3) → `load_scenario(path)` (A1).
2. Scenario validation: schema rules + route graph + profile references (A1).
   Profile hashes captured here; scenario SHA-256 recorded (plan §4.3).
3. Wavelength resolution: each edge's fiber profile resolved at the scenario
   wavelength (A1 `resolve_fiber_properties`); resolution trace (exact/interval/
   linear, contributing points) recorded in the result. Out-of-coverage ⇒ typed
   error, never extrapolation, never window substitution.
4. Calculation (A2): pure functions over resolved values + scenario policies
   (splice policy, FEC treatment, reserves, budgets). Results carry status
   (`feasible|infeasible|indeterminate`), per-model `evaluated|not_evaluated`,
   full intermediate values, warnings, assumptions.
5. Provenance (A1 `provenance.py`): scenario hash, profile hashes, engine/model
   versions, UTC timestamp, units — embedded in every result.
6. Report (A3): JSON (canonical, deterministic) or Markdown; presentation rounding
   only; ambiguity warnings surfaced (FEC ambiguous ⇒ both interpretations;
   proposed-amplifier shortfalls; assumed connector counts).
7. Simulators (A4, optional, explicit): capability report per scenario/profile;
   `supported` mappings may generate simulator input; anything else is refused
   with reasons. Never silent coercion to SSMF or another band.

## 5. Boundaries with the protected lab (plan §2)

- `topology/` schema v1, `reference-diamond.yaml`, converters, `models/gnpy/**`,
  `qot/**`, `orchestrator/**`, `observability/**`, `emulation/**`, `adapters/**`
  are in the baseline no-touch register
  (`engineering/evidence/implementation/baseline.md` §2). This subsystem adds
  no dependency on them and changes none of them.
- The ONLY existing file this work modifies is `scripts/labctl` — additive
  `linkcalc` case; every existing subcommand's behaviour is unchanged and
  hash-verified at baseline.
- Analytical operation requires **no Docker, no ONOS, no GNPy, no Mininet-Optical**
  (host Python has no gnpy/mnoptical and no pip; stdlib + PyYAML only).

## 6. Evidence and verification model

- Every result records inputs/profiles/models/assumptions (CONTRACTS.md §5.9);
  reproducibility = byte-identical canonical JSON excluding the declared
  `timestamp_utc` field (plan §9.8).
- Test pyramid (plan §9): schema/catalog negatives → math unit tests → golden
  course/exam fixtures (A5-derived independently) → property/sensitivity sweeps →
  scenario/graph tests → regression (protected hashes + existing suites) →
  simulator integration only for declared-supported combinations.
- Evidence lives in `engineering/evidence/implementation/`; task records in
  `.tasks/TASK-LE-*.md`. Failed runs are preserved, never edited.

## 7. Known limitations (declared, not hidden)

1. v1 route enumeration covers simple enumerated paths + splitter branches; no
   routing optimization (plan §4.5 defers it).
2. PMD: single-coefficient or declared-RSS combinations only; no polarization-mode
   dispersion dynamics; no acceptance threshold in exam data ⇒ `not_evaluated`.
3. EDFA planning is a gain-budget estimate, not a physical QoT validation
   (`evidence_class: gain_budget_estimate`); noise/output constraints checked only
   when the profile provides them.
4. 3R regenerators are idealized planning abstractions (plan §6.4), not
   bit-accurate electrical models.
5. Course conventions (440 coefficient, 2.35 Gaussian factor, splice-count policies)
   are course-specific and documented as such — not universal physics (plan §12.3).
6. GNPy/Mininet-Optical mappings are capability-gated; the pinned C-band/SSMF
   baseline is never loosened to admit exam fibers (plan §12.1).
