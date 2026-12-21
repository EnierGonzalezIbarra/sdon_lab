# Task brief: TASK-LE-001 — Phase 1: architecture decision + interface freeze (gate G1)

**Task ID:** TASK-LE-001-architecture-contracts
**Owner agent:** A0 (lead architect/integrator); review slots: A1/A2/A5 (mismatches route
back to A0 as ADR amendments — CONTRACTS.md §0)
**Dependencies:** TASK-LE-000-baseline (G0 PASS, re-verified 2026-12-21)
**Status:** COMPLETE — 2026-12-21

## Base

- HEAD `416e0a4…`, branch `task-le-optical-link-engineering`.
- Prior A0 session (suspended) had drafted `docs/decisions/ADR-003-optical-engineering-domain.md`
  (status Accepted) but ended before writing the binding contract. This session adopted the
  ADR after reviewing it against the plan, and completed the freeze.

## Deliverables (all A0-owned)

1. `docs/decisions/ADR-003-optical-engineering-domain.md` — reviewed & adopted:
   independent `engineering/` domain; additive `labctl linkcalc`; three concepts separated;
   stdlib+PyYAML validation (no pip/jsonschema on host); fail-closed adapters;
   course values stay course values. Ownership table §4 is binding.
2. `engineering/CONTRACTS.md` — FROZEN binding contract:
   - §1 package map + exclusive ownership + forbidden-import rules (no gnpy/docker at
     import time; no fiber-variant branches; no new deps)
   - §2 versioning (ENGINE_VERSION 1.0.0; schema versions 1; FORMULA_ID/MODEL_VERSION/
     CONVENTIONS per model module)
   - §3 canonical units + conversion names + rejection rules (dBm≠dB; bool rejection)
   - §4 data model: fiber profile / component profile / scenario YAML shapes; basis enum
     (course_input for exam values); provenance record shape + citation rules
   - §5 result semantics: statuses (feasible/infeasible/indeterminate ×
     evaluated/not_evaluated/assumption); power-budget decomposition; three splice
     policies (explicit_count / course_reel_rate / discrete_reel_count); signed dispersion
     (440 + 2.35 conventions documented); PMD rules (uniform/RSS, no arithmetic sum);
     reach = min of EVALUATED constraints; compensation modes; repeater gain-budget vs
     QoT labelling + shortfall flagging; result provenance envelope; canonical JSON
   - §6 wavelength resolution rules (exact/interval/linear; never extrapolate/substitute)
   - §7 frozen public API signatures
   - §8 error taxonomy (errors.py frozen, rule-class prefixes; CLI exit-code mapping)
   - §9 capability-report shape + fail-closed CapabilityDenied
   - §10 invariants (determinism, no-branch grep, protected hashes, no unrecorded defaults)
   - §11 test conventions (offline; run_all.sh; golden tolerance policy)
3. `engineering/optical_engineering/__init__.py` — frozen A0 file: ENGINE_VERSION only.
4. `engineering/optical_engineering/errors.py` — frozen A0 file: exception taxonomy.
5. `engineering/ARCHITECTURE.md` — boundaries, data flow, decision tree, limitations.

## G1 acceptance checks (A0 confirmed)

- Schemas/contracts versioned and reviewed against plan §4–§6 ✔
- A1/A2/A3/A4/A5/A6 non-overlapping writable paths (ADR-003 §4 = CONTRACTS §1) ✔
- No open design issue can cause incompatible units or FEC semantics:
  units frozen §3; FEC frozen §5.2 (ambiguous ⇒ both interpretations, indeterminate) ✔
- Analytical op has no runtime dependency on GNPy/Docker: CONTRACTS §1/§10.1,
  ADR-003 §1.2 ✔
- Ambiguity representation decided: missing/not_evaluated/assumption/explicit-error
  (CONTRACTS §5.1, §8; no silent defaults — §10.5) ✔

## Handoff

Next: TASK-LE-002 (A1 schema-catalogue) and TASK-LE-003 (A2 analytical-engine) may run in
parallel — disjoint paths, both bound by CONTRACTS.md. Then TASK-LE-004 goldens (A5
derives independently), TASK-LE-005 (A3) ∥ TASK-LE-006 (A4), TASK-LE-007 (A5 campaign),
TASK-LE-008 (A6 docs), TASK-LE-009 (A0 final acceptance).
