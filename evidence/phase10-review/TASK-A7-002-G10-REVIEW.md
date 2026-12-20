# TASK-A7-002 — G10 campaign review + independent reproduction

**Reviewer:** A7 (INDEPENDENT VERIFIER — built none of the campaign code).
**Date:** 2026-12-19. **Worktree:** `/workspaces/sdon_lab-wt/phase10-a7`, branch
`a7-review` (base 7aee8b8 = merge 2f8d947 + this task's docs).
**Scope:** gate G10 review of Campaign 1 (Phase 10): 161/161 sealed cells,
188 run dirs in A6's worktree (`/workspaces/sdon_lab-wt/phase9-a6/evidence/runs/`).
Everything read-only except this report dir + my reproduction's fresh run dir.

---

## Verdicts per G10 criterion

| # | Criterion | Verdict |
|---|---|---|
| 1 | Independent reproduction ≥1 run (E0 seed 1) | **PASS** |
| 2 | Independent reanalysis ≥1 sealed run + own-tooling recomputation | **PASS-with-findings** (F-A7-1, F-A7-5) |
| 3 | Protocol compliance spot-checks (≥3 runs) | **PASS-with-findings** (F-A7-6, minor) |
| 4 | Statistics review (Wilson / run-level units / de-dup / arm claims) | **PASS-with-findings** (F-A7-1 invalidates one arm's data; method itself correct) |
| 5 | F-10.7 mechanism judgment | **FAIL** — recorded mechanism is wrong; the 100%-blocked arm is a harness artifact (F-A7-1/2/3/4) |
| 6 | Limitations paragraph honesty | **PASS-with-findings** (honest for its time; misses post-execution lessons, F-A7-8) |

**Overall recommendation:** G10 closure should NOT proceed until A0 rules on
F-A7-1 (the campaign headline overclaims: the E3 "100% QoT-blocked" result is a
request-ID-length artifact, not a policy-interaction measurement). Reproduction
mechanics, evidence integrity, checksums, statistics machinery, and the other
four arms' results are sound.

---

## 1. Independent reproduction (criterion 1) — PASS

**Command (the single documented one, run in MY worktree):**
`python3 experiments/campaign/run_campaign.py --catalog EXP-P10-000 --seed 1`
→ `RUN PASSED: evidence/runs/p10-e000-s1-20261219T183512Z` (fresh id; A6's dirs
untouched). Lab was already UP at arrival (host had rebooted ~1.5 h prior;
containers up 13–31 min, adapter `/api/v1/health` ok, ONOS reachable, adapter
state clean `paths: {}`) — no cold-path recovery needed; verified per RESUME.md
semantics instead of re-running it.

**Seal + checksums:** `.sealed` marker present; `sha256sum -c SHA256SUMS` OK
(both my dir and the target `p10-e000-s1-20261217T140103Z`). Bulk check:
**183/183 finalized dirs verify** (the 5 killed-in-flight dirs have none, by
design — matches the report's inventory exactly: 188 p10 dirs = 161 identities
+ 27 lineage; +4 p9-pilot dirs = 192 on disk).

**Field-by-field comparison vs the sealed target** (own tooling: PyYAML +
flat-key diff, `/tmp/opencode/a7-compare-e000.py`):

- `raw/e0-submit.json`: **27 fields EXACT, 0 unexpected diffs.** Every physics
  field bit-identical: final_state ACTIVE; route R1-R2-R4; mode
  sdon-lab-trx/QPSK-32GBd-RX; slot 1; osnr_db 21.90556317230515; gsnr_db
  21.72431839679117; pre_fec_ber 0.010004065133007996; q_margin_db
  3.86422521907568; received_power_dbm -20.0; qot_result_raw block (candidate
  path, feasible=true, gnpy_version 3.0.1, model_sha256
  7b2b6ee2…217) identical.
- Expected-differ only: `request_id` (embeds run id) and `setup_latency_s`
  (1.1116 vs 1.1001 — wall clock, F-10.1 as documented).
- `manifest.yaml`: **1 diff** — the `deviations` string (embeds the run-specific
  request_id). Everything else equal: experiment_id, random_seed=null + note,
  status PASSED, operator label, gnpy model/topology sha256, full
  algorithm_config, traffic block, git-state recording (honest in both: target
  dirty_tree=True at collection; my repro clean at 7aee8b8).
- **Derived-artifact determinism:** re-ran the versioned
  `experiments/campaign/analysis/e0_repeatability.py` on the three sealed target
  dirs → output **byte-identical** to the sealed
  `evidence/phase10/analysis/e0/repeatability-report.json`. The sealed report's
  claim verified: all physics fields `identical: true` across seeds 1-3; the
  only mismatch is setup_latency_s (1.103833/1.111630/1.113251 — wall jitter).

Conclusion: E0's exact-equality claim holds under independent reproduction, in
a different worktree, on a different (fresh) ledger DB, after a host reboot.

## 2. Independent reanalysis + recomputation (criterion 2) — PASS-with-findings

**Target:** the recommended E3 100%-QoT-blocked arm. Chosen dir:
`p10-e003-s1001-a9-shortest-path-least-loaded-20261217T142308Z` (earliest dir
of the duplicate pair — the de-dup rule's choice; checksums verified).

- `observability/analysis/reanalyze.py --derive-to /tmp/...`: checksum gate
  PASS, derives from the sealed dir alone — **but yields 0 request rows for
  E3 runs**: reanalyze.py is built on the fault-run schema
  (canonical-events.jsonl/measurement.json), not E3's outcomes.csv. E3
  sealed-dir-alone reanalysis therefore relies on the run's own derived/
  artifacts + the versioned analysis scripts (F-A7-5, minor — G10's "derived
  metrics through versioned scripts" is still satisfied via
  e3_blocking.py + provenance sidecars).
- **Own-tooling recomputation** (`/tmp/opencode/a7-e3-recompute.py`; stdlib
  csv/math only, Wilson implemented from the standard formula, z=1.959964 —
  no A6 analysis code): read every canonical run's `raw/outcomes.csv` and
  recomputed, per arm, pooled blocked/requests, category breakdown, run-level
  mean/sd, Wilson-pooled interval:
  - A6|qot_aware_k|first_fit: 0/1500, mean 0.0, sd 0.0, Wilson [0, 0.0025544…]
  - A9|qot_aware_k|first_fit: 0/1500 (same)
  - A9|qot_aware_k|least_loaded: 0/1500 (same)
  - A9|shortest_path|first_fit: 0/1500 (same)
  - A9|shortest_path|least_loaded: **1500/1500, all category `qot`, zero
    spectrum, run-sd 0.0, Wilson [0.99744…, 1.0]**
  - **All five arms match the campaign aggregates to <1e-9** (pooled counts,
    categories, run-level mean/sd, Wilson bounds). 20 warmup + 50 measured
    rows asserted in all 150 canonical dirs.
- Per-run cross-check: the chosen dir's own `derived/blocking-breakdown.csv`
  (50/50 blocked, qot=50, carried 0.0, warmup_excluded 20) matches my
  per-run recomputation; campaign rollup carries all 70 rows incl. warmup
  (honest recording, per protocol).

**But** the ledger evidence (criterion 5 below) shows this arm's data is a
harness artifact: the statistics are computed correctly FROM invalid
measurements.

## 3. Protocol compliance spot-checks (criterion 3) — PASS-with-findings

Runs checked (6, across 5 experiments; PROTOCOL.md rev 2 / CATALOG v2):
E0 target + E0 repro, E1 `p10-e001-s1-20261217T141416Z`, E3
`p10-e003-s1001-a9-shortest-path-least-loaded-…142308Z`, E3
`p10-e003-s1001-a6-qot-aware-k-first-fit-…141426Z`, E4
`p10-e004-s1-20261218T032853Z`, E6 `p10-e006-s1-20261219T181958Z`.

- **Declared seeds/levels:** E3 seeds 1001-1030 × 5 arms confirmed via the
  aggregate run_ids + per-run cell.json (λ=0.4/0.6, A=6/9, E[hold]=15 s,
  warmup 20, measured 50); E0 seeds 1-3; E4 s1-s5; E1/E2/E6 seed 1. ✓
- **Warm-up + measured windows:** 20 warmup + 50 measured rows in every
  canonical E3 dir (asserted programmatically); phase column present; manifest
  `counts` block records both. ✓
- **Manifest completeness:** random_seed — E3: declared arrival seed + note
  ("workload RNG seed (stdlib random.Random(1001))"); E0/E1/E4/E6: null + note
  ("no RNG consumed… run-identity label", pilot precedent) — matches the
  catalog's per-experiment declarations. algorithm_config: complete in all
  (policy/grid/modes/cost formula, collected after per-cell patching). Git
  state: branch/commit/dirty_tree honestly recorded in every manifest checked
  (E1/E4/E6/target-E0 recorded dirty_tree=True at collection — honest, §9.2).
  ✓
- **Blocking-category rules:** one terminal state per request; categories
  mutually exclusive; sum = total (sp×ll: qot 1500 = total 1500; 0%-arms: no
  blocks; zero `unknown` categories anywhere — matches "unknown-category
  findings: 0"). Warmup rows excluded from measured stats but kept in the
  rollup. ✓
- **E[hold]=15 s Erlang-invariance:** λ = A/E[hold] exactly in every E3
  manifest (9/15=0.6, 6/15=0.4); workload.json hold samples: mean 14.43 s at
  n=70 (consistent with Exp(mean 15), truncated at 1 s, integer seconds —
  declared model mean, sampling noise honest). ✓
- **FAILED/lineage preservation:** E1 ×4 FAILED dirs carry root causes exactly
  as reported (sweep-executor import, libyang uid, yamlmini, analysis-before-
  manifest ordering); E6 lineage 033939Z FAILED → 180713Z hollow PASSED →
  181138Z FAILED (guard fired) → 181958Z PASSED canonical — matches F-10.6
  item-for-item. ✓
- Minor (F-A7-6): stale/incorrect note TEXT in places (traffic block of
  fixed-request runs still says "PLACEHOLDER until Phase 10"; E3 manifest
  `counts.note` describes the A5 driver's *probe* warmup rather than E3 arrival
  warmup; `operator_agent` hardcodes "A6 (TASK-A6-004)" even for A7-run
  reproductions — the git block disambiguates). Numbers all correct; text
  only.

## 4. Statistics review (criterion 4) — PASS-with-findings

- **Wilson intervals:** method correct (score interval, pooled counts, z≈1.96 —
  my independent implementation matches the aggregates to <1e-9; e.g. 0/1500 →
  upper 0.0025544 = z²/(n+z²)). Labeling honest: "Wilson on pooled counts is
  labeled pooled", with the run-level unit_note present. ✓
- **Run-level units:** each RUN is the experimental unit; no request-level
  pseudo-replication anywhere I looked (run-level mean/sd across 30 replications;
  pooled Wilson explicitly labeled). Matches plan §10.1. ✓
- **De-dup rule (earliest dir per cell key):** verified for all 15 pilot
  duplicate identities (seeds 1001-1003 × 5 arms): the aggregate's run_id sets
  use the EARLIEST sealed dir per identity, and duplicate copies are
  category-identical (programmatic check over (phase, terminal_state, category)
  multisets — all 15 pairs identical). Note: RESUME.md's prose suggests "e.g.
  the latest stamp" while the executed rule is earliest — the executed rule is
  the one declared in CAMPAIGN-REPORT/HANDOFF and is what the aggregates use;
  harmless inconsistency in RESUME.md's wording. The 5 killed-in-flight dirs
  are correctly excluded (manifest-authoritative resume rule). ✓
- **0%/100% arm claims:** the four 0% arms are validly measured (0/1500 each,
  verified). The 100% arm is **not** (F-A7-1: every request died on a
  request-ID contract violation before QoT physics was consulted).
- **E4 n=5 distribution honesty:** distribution artifact declares n=5 everywhere;
  summary note honest ("5 independent physical runs (fresh stack each); no RNG
  consumed"). p95 on n=5 equals max — statistically weak tail, but declared;
  Phase 11 must treat it as a distributional reference, not a tail estimate. ✓
- **E0 exact-equality claim:** verified (byte-identical report + my
  reproduction; only setup_latency differs). ✓
- Exclusion criteria predeclared (integrity failure / driver crash) and
  applied consistently (FAILED + killed dirs kept, never counted). ✓

## 5. F-10.7 mechanism judgment (criterion 5) — FAIL: recorded mechanism wrong; missed design flaw

F-10.7 as recorded: "shortest_path × least_loaded = 1500/1500 BLOCKED_QOT…
Mechanism established from READ-ONLY code… under least_loaded the candidate
evaluation set/ranking diverges such that zero candidates are QoT-feasible,
while first_fit on the same route admits 100%."

**The phenomenon is recorded accurately; the mechanism is wrong.** The
append-only orchestrator ledger (A6 worktree
`runtime/orchestrator/orchestrator.db`, read-only queries) carries the actual
evidence — per-request `qot_evaluations` rows with reason strings:

- **A9|shortest_path|least_loaded: 2,343 requests, 35,139 QoT evaluations —
  35,139/35,139 (100%) failed with**
  `qot_error: QoT request contract violation: ['request_id must match
  ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ (used as a file name when raw results are
  persisted)']`. Zero feasible. Across ALL 30 seeds (+ pilot dups + killed
  partials) — fully deterministic, exactly as observed.
- Root cause: the arm's request ids are **66 characters** (run-id
  `p10-e003-s1001-a9-shortest-path-least-loaded-20261217T142308Z` + `-a000`
  suffix) vs the QoT contract's 64-char maximum (`qot/contract.py:67`,
  enforced at :173). Arm request-id lengths: A6|qotk|ff 61, A9|qotk|ff 61,
  **A9|qotk|least_loaded 64 (exactly at the limit — passes)**, A9|sp|ff 63,
  **A9|sp|ll 66 (fails)**. Only this one arm crosses the boundary.
- Causal chain in `orchestrator/admission.py` (read-only): `_select()` →
  `self.qot.build_request(...)` raises the contract violation → caught by
  `except (QoTError, ValueError)` per candidate → recorded as qot_error,
  `continue` → no entries for any mode → `any_feasible=False`,
  `any_slot_free=True` → terminal `BLOCKED_QOT` "no candidate passed QoT +
  declared policy" (admission.py:584-589). The slot policy never influenced
  QoT feasibility; on an empty grid `least_loaded_slot` provably returns slot 1
  (strict `>` keeps the lowest frequency on ties — identical to first_fit),
  so even the "candidate evaluation set diverges" story has no code path.
- Cross-arm control (ledger): all other arms have **zero** contract violations
  (the only other eval errors are the documented QPSK-32GBd `raw_snr_tot`
  worker-500 deviations — 6 + 9 evals in the two qotk×first_fit arms — which
  did not block admission).

**Judgment:** F-10.7 is NOT a sound policy-interaction finding. The
100%-blocked cell never measured routing × spectrum interaction at all: every
request died on request-id validation before any physics was evaluated. Its
"1500/1500 qot" numbers are a harness artifact of the run-id naming convention
(PROTOCOL §7) colliding with the QoT request contract. A6's recorded mechanism
was a code-reading inference that missed the ledger evidence sitting one query
away (the run manifests even snapshot ledger counts).

Design flaws A6 missed (for A0 ruling; nothing patched — read-only rule
respected):

1. **No request-id length validation anywhere.** The runner preflights the
   BD-1/BD-2 surfaces but not id lengths; the run-id convention + `-aNNN`
   suffix can violate the QoT contract, and A9|qotk|least_loaded sits exactly
   at 64 chars — one character from the same failure. A naming-convention
   change or a contract-limit check in the runner preflight would have caught
   this at build time.
2. **Admission swallows systematic contract violations as per-candidate
   continues**, converting a harness error into the BLOCKED_QOT terminal state.
   C13's honest-labeling principle ("spectrum exhaustion vs QoT never asked")
   is defeated at aggregate level: the terminal reason reads as a physics
   verdict. The codebase already has the precedent for a hard guard
   (F-10.6's hollow-read guard, c0254b8): a systematic error class should fail
   the request/run loudly, not be reclassified.
3. **Pilot variance review did not flag it.** Seeds 1001-1003 × sp×ll all
   blocked 100% while sp×ff on the SAME route blocked 0% — a red flag that
   should have triggered investigation before the full 30-seed grid ran
   ("Calibration outcome: no variance red flags" — the variance *was* the
   signal: sd=0 at 100% next to a 0% sibling).

Consequences: (a) the campaign headline "four arms block 0%; one arm blocks
100% on QoT (F-10.7)" overclaims — the correct statement is "four arms
validly measured 0% blocking; the sp×least_loaded cell failed to execute
(harness artifact) and its blocking numbers measure nothing"; (b) the E3
question "how do routing × spectrum policies interact" is **unanswered for the
sp×ll cell** — no valid measurement exists; a re-run with fixed ids/naming
would be needed; (c) the other four arms' results stand.

## 6. Limitations paragraph review (criterion 6) — PASS-with-findings

The declared limitations source is PROTOCOL.md §9 (CATALOG E6:
"limitations_paragraph: mandatory output … doubles as the campaign limitations
source — PROTOCOL §9"). Coverage of the brief's checklist:

- single demand pair — §9.2 ✓ ("E3 conclusions hold for R1↔R4 only")
- 8-slot ceiling — §9.3 ✓ (loss-system/Erlang-B-like character declared)
- serialization — §9.5 ✓ (queueing in setup latency; pacing delays recorded)
- Docker-in-Docker variability — §9.9 ✓ (OVS daemon kills, BTF workaround)
- probe quantization — §9.6 ✓ (±100 ms, A0-ratified)

Honesty: the §9 items I could cross-check against the evidence are accurate
(W1 degeneracy resolution via BD-2, in-driver patching disclosure, variant-
model identity chain, Poisson/exponential declared as assumptions, E[hold]=15 s
as a lab-feasibility split). Nothing overstated among the items present.

Gaps (F-A7-8): §9 was written pre-execution and does not incorporate
post-execution knowledge — most importantly it contains nothing about the
request-id/contract boundary trap (nobody knew it until this review), nor the
reanalyze.py E3-schema gap, nor the E4 n=5 tail weakness, nor the pilot-review
process gap (F-A7-4). Also note the E6 run itself carries no separate
limitations artifact — the requirement is met structurally via PROTOCOL §9
(declared location), which is acceptable but means the "paragraph" is a
protocol-section, not a run output.

---

## Numbered findings

| ID | Severity | Finding |
|---|---|---|
| F-A7-1 | **High** | F-10.7's 100%-QoT-blocked E3 arm is a harness artifact: all 35,139 ledger QoT evals for the arm failed the 64-char request-id contract (arm ids are 66 chars); zero physics evaluated. Campaign headline overclaims; sp×ll cell has no valid measurement. Needs A0 ruling + CAMPAIGN-REPORT/FINDINGS correction. |
| F-A7-2 | Medium | Design flaw: no request-id length validation in the run-id convention / runner preflight; A9\|qotk\|least_loaded ids are exactly at the 64-char limit (one char from the same failure). |
| F-A7-3 | Medium | Design flaw: `admission.py` swallows systematic QoT contract violations as per-candidate continues → BLOCKED_QOT terminal state, defeating honest labeling at aggregate level (hard-guard precedent exists: F-10.6/c0254b8). |
| F-A7-4 | Medium | Process: pilot variance review passed an arm that blocked 100% while its same-route sibling blocked 0% (sd=0-at-100% is the red flag); should have been investigated before the full grid. |
| F-A7-5 | Low | `observability/analysis/reanalyze.py` does not cover the E3 outcomes schema (derives 0 request rows from E3 dirs); E3 sealed-dir-alone reanalysis depends on the run's own derived/ + versioned analysis scripts. G10 wording still satisfied. |
| F-A7-6 | Low | Stale manifest note text: "PLACEHOLDER until Phase 10" traffic note on fixed-request Phase-10 runs; E3 `counts.note` describes probe warmup instead of arrival warmup; `operator_agent` hardcoded "A6 (TASK-A6-004)" even for A7 reproductions (git block disambiguates). Numbers all correct. |
| F-A7-7 | Low | E4 p95 on n=5 equals max — declared, acceptable; Phase 11 must treat as distributional reference, not tail estimate. |
| F-A7-8 | Low | Limitations source (PROTOCOL §9) predates execution; misses the post-campaign lessons above. E6 "mandatory output" met structurally via §9 rather than a run artifact. |
| F-A7-9 | Info | RESUME.md prose suggests de-dup "e.g. the latest stamp" while the executed (and declared-in-report) rule is earliest-dir; executed rule verified correct. Target E0 run recorded dirty_tree=True (1 entry, honestly recorded, file unidentified). |

## Reproduction comparison (summary table)

| Field | Target 140103Z | Repro 183512Z | Result |
|---|---|---|---|
| final_state | ACTIVE | ACTIVE | EXACT |
| route | R1-R2-R4 | R1-R2-R4 | EXACT |
| mode | sdon-lab-trx/QPSK-32GBd-RX | same | EXACT |
| slot | 1 | 1 | EXACT |
| osnr_db | 21.90556317230515 | 21.90556317230515 | EXACT |
| gsnr_db | 21.72431839679117 | 21.72431839679117 | EXACT |
| pre_fec_ber | 0.010004065133007996 | 0.010004065133007996 | EXACT |
| q_margin_db | 3.86422521907568 | 3.86422521907568 | EXACT |
| received_power_dbm | -20.0 | -20.0 | EXACT |
| gnpy_version / model_sha256 | 3.0.1 / 7b2b6ee2… | same | EXACT |
| setup_latency_s | 1.11163 | 1.100107 | wall-clock (F-10.1, expected) |
| request_id | …140103Z-svc | …183512Z-svc | run-id embedded (expected) |
| checksums | verify | verify | OK (183/183 bulk too) |
| derived report | — | byte-identical re-run | OK |

## Anything blocking G10 closure

1. **F-A7-1** — A0 must rule on F-10.7 before G10 closes: the campaign's E3
   headline as written ("one arm blocks 100% on QoT", F-10.7 mechanism) is
   invalid and must be corrected in CAMPAIGN-REPORT.md/FINDINGS.md; decide
   whether the sp×ll cell is re-run (fixed ids) or declared unmeasured.
   Non-blocking for everything else: reproduction, integrity, checksums,
   statistics machinery, four-arm results, E0/E1/E2/E4/E6 headlines.

## Lab state at handoff (required: UP for Phase 11)

- 6 containers UP, healthy; adapter `/api/v1/health` ok; ONOS reachable;
  emulator reachable. No campaign driver running.
- My reproduction's ledger (my worktree `runtime/orchestrator/orchestrator.db`):
  0 live rows (1 released service, 2 released reservations). Adapter holds one
  CANCELLED historical record of the released repro path (by design — adapter
  keeps path records; rollback verified, onos_sync OK). A6's ledger untouched
  (read-only queries only).
- My reproduction's sealed dir: `evidence/runs/p10-e000-s1-20261219T183512Z`
  (my worktree, host-local, gitignored).

## What I did NOT check (declared)

- Test suites not re-run (A0 verified suites green at merge 2f8d947; out of
  scope per brief).
- E2/E6 deep reanalysis (compliance spot-checks only; F-10.6 lineage verified
  at manifest level).
- Prometheus honest-empty story (BD-4 not funded; declared).
- The 5 killed-in-flight dirs' partial outcomes beyond existence/state checks.
