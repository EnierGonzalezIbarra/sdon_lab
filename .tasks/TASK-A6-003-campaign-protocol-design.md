# Task brief: TASK-A6-003 — Experimental campaign protocol DESIGN (Phase 10, part 1 — NO execution)

**Task ID:** TASK-A6-003
**Owner agent:** A6 (continuation — you own experiments/ and built the run-store the
campaign will use)
**Why it is needed:** Plan Phase 10: "A6 designs and executes; A7 reviews; A0 approves
protocol before execution." THIS TASK IS DESIGN ONLY — produce the protocol for A0 +
user approval. Execution is a separate dispatch after approval. Do NOT run campaign
experiments, do NOT create run directories under evidence/runs/.

## Dependencies / inputs

1. Plan file: "## Phase 10" (E0-E7 experiments + gate G10) — and note the plan's own
   guidance: "The first scientific campaign should focus on a small number of
   well-controlled questions rather than many loosely specified demonstrations."
2. Your run-store API (evidence/phase9/run-store-api.md) + DATA_DICTIONARY §2
   (campaign metric definitions: offered load/Erlangs, blocking categories +
   denominator, path stretch, provisioning/restoration latency start-end semantics).
3. The ACTUAL lab capabilities and constraints (this is the crux of the design —
   every protocol claim must be implementable on what exists):
   - Topology: diamond R1-R2-R3-R4, exactly 2 loop-free routes (via-r2 canonical +
     via-r3 alternate), 8 × 50 GHz slots (191.35-191.70 THz), 1 slot/lightpath,
     guard-band policy contiguous_raster_no_extra (A5's declaration).
   - Adapter: SINGLE-LIGHTPATH serialization (one provisioning at a time); route
     variants via-r2/via-r3; QoT worker serialised (~2-4 ms/eval); fault modes
     (timeout/sb_down/mid_fail) + A6's injection primitives (type 1 WSS cut, type 2
     setgain, type 3 node reset).
   - Orchestrator: admission pipeline (K=3 declared, effective 2 routes), policies
     qot_aware_k + shortest_path, first_fit slot policy ONLY (least-loaded NOT
     implemented — plan E3 asks for it; design must either scope it out or specify a
     minimal implementation task), modes allowlist from MODES.md (5 modes),
     declared min_osnr policy override mechanism (A5's ruling: declared overrides
     recorded in run manifests).
   - Restore: A5's restoration pipeline (detect 500 ms debounce, probe-verified
     interruption, no-preemption, via-r3 failover).
4. G10 requirements: every approved experiment startable from a single catalog ID +
   seed; automatic complete evidence directory (your run-store); derived metrics via
   versioned scripts; A7 must independently reproduce ≥1 run.

## Files owned

`experiments/campaign/` (new: protocol doc + catalog), small additions to
`experiments/README.md` (catalog ID registration). READ-ONLY: everything else.

## Design deliverables (all in experiments/campaign/PROTOCOL.md + CATALOG.yaml)

1. **Experiment selection + justification**: propose the CORE set (plan says small
   number of well-controlled questions). For each proposed experiment: the plan's
   question, the lab's actual capability mapping (what exists vs what needs building),
   and an explicit IN/OUT/SIMPLIFIED decision with reasons. Realistic candidates to
   weigh (your judgment, evidence-based):
   - E0 baseline/repeatability (mostly proven by Phase 4/6/9 pilots — formalize as
     catalog runs?);
   - E1 impairment-aware routing (2 routes exist; type-2 impairment primitive exists;
     both routing policies exist — strongest candidate);
   - E2 modulation adaptation (5 modes exist; feasibility boundary via impairment
     sweep — feasible);
   - E3 contention/blocking (MOST complex: seeded arrivals + holding times + warm-up
     + replications + least-loaded policy that does NOT exist + single-lightpath
     serialization caps concurrency at 8 slots; decide honestly whether the lab can
     support a credible E3 now, a SIMPLIFIED version, or defer);
   - E4 restoration (single cut proven in Phase 8b; distribution across links/loads
     = more runs — feasible but costly);
   - E6 model consistency (GNPy vs mnoptical cross-comparison — offline-capable,
     cheap, scientifically valuable);
   - E5/E7: likely OUT for the first campaign — say so with reasons.
2. **Catalog**: stable IDs (EXP-P10-<n> or your scheme registered in
   experiments/README.md), one line per experiment: question, factors + levels,
   seeds (declared, reproducible), run counts, expected duration class, capability
   dependencies.
3. **Per-experiment protocol**: inputs (fixed paths/demands/modes), sweep parameters
   with controlled increments, measurement points (bind EVERY metric to a DATA_DICTIONARY
   §2 definition), blocking-category breakdown rules (E3), pass/fail criteria per run,
   evidence layout (run-store calls), analysis script bindings (versioned, under your
   ownership), and the A7-reproduction story (which run, from what catalog ID + seed).
4. **Traffic/workload model** (fills the manifest's null traffic fields): arrival
   process + holding-time model + offered-load unit (Erlangs where supported) +
   warm-up policy — declared ONCE, reused; the DATA_DICTIONARY §2.1 definitions are
   your starting point. If E3 is in scope, this must be concrete (seeded Poisson
   acceptable per plan).
5. **Build deltas**: anything the protocol needs that does NOT exist yet (e.g.
   least-loaded slot policy, multi-service concurrent provisioning beyond single-
   lightpath, traffic generator) — listed as explicit pre-execution build tasks with
   owned paths, or the protocol scopes them OUT. A0 rules on each.
6. **Reproducibility**: single-command start per catalog ID + seed; run-store create
   → collect → manifest → reanalyze → finalize; FAILED runs keep everything; the
   honest-empty Prometheus story (or wire targets as a build delta — your call).
7. **Risks/limitations paragraph** per the plan's E6 output requirement and generally.

## Acceptance

- [ ] PROTOCOL.md + CATALOG.yaml complete; every experiment maps to REAL capabilities
      (name any build delta explicitly — no phantom capabilities).
- [ ] Small, well-controlled core set (plan guidance) — justified selection.
- [ ] Every metric bound to a DATA_DICTIONARY definition.
- [ ] Seeds/arrivals/holding models declared concretely.
- [ ] A7-reproduction story identified (specific run + catalog ID + seed).
- [ ] NO execution performed; no evidence/runs/ writes; tests still green.

## Commit / branch

New branch `a6-campaign-design` from current `a0-orchestration` HEAD (A0 sets up the
worktree state before dispatch). No merge/push.

## Handoff to A0

Report: proposed catalog (IDs + questions + IN/OUT/SIMPLIFIED), build deltas needing
A0 rulings, workload model summary, A7-reproduction run, estimated execution
footprint (host time), risks. A0 + user approve BEFORE any execution dispatch.