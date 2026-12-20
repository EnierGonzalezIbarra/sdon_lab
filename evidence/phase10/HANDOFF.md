# HANDOFF — TASK-A6-005 Campaign 1 execution → A0 (for A7 review)

**Campaign 1 COMPLETE: 161/161 cells sealed PASSED.** Full tables:
`evidence/phase10/CAMPAIGN-REPORT.md`; findings register:
`evidence/phase10/FINDINGS.md` (F-10.1 … F-10.7); resume protocol:
`evidence/phase10/RESUME.md`. Branch `a6-campaign-exec`; audit trail
`evidence/phase10/console/campaign-driver.log`.

## Per-experiment headlines

| exp | question | headline | canonical run id(s) |
|---|---|---|---|
| E0 | repeatability | PASS — identical in every physics field across seeds 1-3; only setup_latency wall-jitters (F-10.1) | `p10-e000-s1-20261217T140103Z` (A7 target), `…s2-20261217T140105Z`, `…s3-20261217T140107Z` |
| E1 | route choice / boundary | PASS w/ finding — both routes feasible at all swept levels; divergence at 8 dB predicted; live b2 via-r3 BLOCKED_QOT vs expected ACTIVE (F-10.2) | `p10-e001-s1-20261217T141416Z` (+4 FAILED preserved, root causes in report) |
| E2 | adaptive modes | PASS — 6/6 adaptive-vs-first-feasible checks match; QPSK-32GBd `raw_snr_tot` deviation recorded | `p10-e002-s1-20261217T141422Z` |
| E3 | blocking grid (150 cells) | PASS — 4 arms 0% blocked; A9 shortest_path×least_loaded **100% QoT-blocked** (deterministic, mechanism in F-10.7, A0 ruling requested) | 150 dirs (seeds 1001-1030 × 5 arms; set + sha256 in analysis provenance) |
| E4 | fiber cut & restoration | PASS — 5/5 success, median total 38.1 s | `p10-e004-s1-20261218T032853Z` … s5 |
| E6 | cross-model gnpy↔mn | PASS after 3 fix iterations (F-10.6) — matched pair residual OSNR −5.62 dB / gSNR −5.07 dB; mn reads bit-identical to Phase-8 pilot baseline | **`p10-e006-s1-20261219T181958Z`** (canonical; 3 lineage dirs preserved) |

Campaign-level aggregates: `evidence/phase10/analysis/{e0,e3,e4}/` (E1/E2/E6
analysis is in-run). E3 de-dup: earliest sealed dir per cell identity;
deterministic categories verified identical between duplicate copies.

## Sealed states & store

- 188 run dirs = 161 identities (all sealed PASSED) + 27 lineage dirs:
  15 E3 pilot dups, 5 killed-in-flight (unsealed, preserved), 4 E1 FAILED,
  3 E6 lineage (F-10.6). Nothing edited post-seal; reanalysis only via
  `--derive-to`.
- Checksums: SHA256SUMS + sanitize-report in all 183 finalized dirs (the 5
  unsealed killed dirs have none by design). Provenance sidecars on every
  derived artifact.

## Deviations

F-10.1 … F-10.7 (register) + QPSK-32GBd `raw_snr_tot` impairment deviation
(E2/E6; preserved, excluded from matching, never relabeled). **A0 rulings
requested:** F-10.3 (`cli release` cannot release reservation-only rows —
§7.6 `reconcile` is the repair path) and F-10.7 (E3 sp×least_loaded
candidate-set semantics — orchestrator/ untouched under real load per rule).

## Session independence — explicit confirmation

**No experiment's statistics assume one unbroken session.** E3: per-run
reset + re-seeded RNG + run-level Wilson analysis; E4: fresh stack per run;
E0: independent repetitions; E1/E2/E6 deterministic. The campaign survived
7 window kills + one ~38 h machine stop with zero data loss (manifest-
authoritative resume; killed dirs preserved unsealed and re-run).

## Host state (left for A7)

UP and idle: adapter healthy (8090 → 200), 6 containers up, ONOS healthy,
ledger reconciled + released (zero live rows at handoff), no driver running.
Branch tip: E6 fix commits `66f5815` / `c0254b8` / `1fcc640` + this evidence
commit. Unit suite 40/40 OK. If the host reboots before A7: the driver
preamble (RESUME.md) or `labctl doctor` → `up` (→ `reset`+`up` on the known
karaf/atomix corruption) recovers it; a cold `labctl doctor` is the gate.

## A7 reproduction target

**`EXP-P10-000` seed 1 → `p10-e000-s1-20261217T140103Z`.**
Single command: `python3 experiments/campaign/run_campaign.py --catalog
EXP-P10-000 --seed 1`; compare derived metrics to the sealed dir (all
physics fields deterministic; setup_latency is wall-clock, F-10.1).

A6 stops here — campaign execution complete, host handed over.

## Addendum (TASK-A6-006, 2026-12-20) — superseded-in-part

The E3 headline row above ("4 arms 0% blocked; A9 shortest_path×least_loaded
**100% QoT-blocked** ... A0 ruling requested") and the F-10.7 ruling request
are **superseded-in-part**: A7's G10 review refuted the result — the 100%
block is a harness artifact (66-char request ids violate the 64-char QoT
contract; all 35,139 arm evals died pre-physics; F-A7-1, ledger-verified) —
and A0 ruled + TASK-A6-006 remediated it (id-convention fix + preflight
validation + 30-cell re-run + re-derivation in `analysis/e3-r2/`).

**Corrected result: the arm blocks 0%; all five E3 arms block 0% at the
declared load envelope.** Full detail: CAMPAIGN-REPORT.md §E3-correction,
FINDINGS.md F-10.7 addendum, `analysis/e3-r2/derivation-note.json`,
RESUME.md §Invalidated-generation. All other experiments' headline rows are
unaffected (their data was never invalidated; no other arm re-ran).
