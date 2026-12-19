# Task brief: TASK-A7-002 — Phase 10 campaign review + independent reproduction (gate G10)

**Task ID:** TASK-A7-002
**Owner agent:** A7 — INDEPENDENT VERIFIER. You did not build any of this. Your
value is independence: verify by re-running and re-reading, never by trusting
the reports. Do not fix anything you find — report it.

## Context

The sdon_lab campaign 1 (Phase 10) executed 161 sealed runs across experiments
E0/E1/E2/E3/E4/E6 (A6 built the subsystem and the runner; A5 built the
orchestrator + the two build deltas BD-1/BD-2). A0 merged everything at
`2f8d947`. Your worktree: `/workspaces/sdon_lab-wt/phase10-a7`, branch
`a7-review`. Read first:

- `sdon_ai_agent_handoff_plan.md` — §Phase 10 (esp. gate G10), §Phase 11 preview
- `evidence/phase10/CAMPAIGN-REPORT.md` + `HANDOFF.md` + `FINDINGS.md` + `RESUME.md`
- `experiments/campaign/PROTOCOL.md` + `CATALOG.yaml` (the approved protocol, rev 2)
- `evidence/phase9/run-store-api.md` (the evidence subsystem contract)

## G10 requirements you must verify (plan §7)

1. **Independent reproduction ≥1 run** — the A7 target: `EXP-P10-000` seed 1,
   sealed dir `evidence/runs/p10-e000-s1-20261217T140103Z`. Reproduce via the
   single documented command:
   `python3 experiments/campaign/run_campaign.py --catalog EXP-P10-000 --seed 1`
   (in YOUR worktree or a fresh checkout — do NOT write into A6's run dirs).
   E0 is deterministic in all physics fields: expect exact equality of
   route/mode/slot/QoT metrics vs the sealed run. Host may need cold-path
   recovery first (RESUME.md / docs/runbook.md; the machine has been rebooted
   many times). Your reproduction gets its OWN new run id — compare, don't
   overwrite.
2. **Independent reanalysis ≥1 sealed run** — pick any sealed run of your
   choosing (recommend the E3 100%-blocked arm,
   `p10-e003-*-a9-shortest-path-least-loaded-*`): verify checksums, then
   rederive from the sealed dir alone (`observability/analysis/reanalyze.py
   --derive-to <your dir>`), and independently recompute the headline numbers
   from the raw rows (your own script or jq/awk — not A6's analysis code) and
   confirm they match the campaign aggregates.
3. **Protocol compliance** — spot-check ≥3 runs against PROTOCOL.md rev 2:
   declared seeds/levels, warm-up + measured windows, manifest completeness
   (random_seed, algorithm_config, git state), blocking-category rules,
   E[hold]=15 s Erlang-invariance claim.
4. **Statistics review** — E3: Wilson intervals on pooled counts, run-level
   units (not request-level pseudo-replication), the de-dup rule (earliest dir
   per cell key; duplicates verified category-identical), the 0%/100% arm
   claims. E4: n=5 distribution honesty. E0: exact-equality claim.
5. **F-10.7 mechanism review** — the A9|shortest_path|least_loaded 100% QoT
   block: read `orchestrator/admission.py` + `routing.py` (BD-2 surfaces)
   READ-ONLY and judge whether the recorded mechanism is sound, or whether
   there is a design flaw A6 missed. Report your judgment; A0 rules.
6. **Bias/limitations review** — the plan's E6-output requirement: is the
   campaign's limitations paragraph honest and complete (single demand pair,
   8-slot ceiling, serialization, Docker-in-Docker variability, probe
   quantization)? Flag anything overstated.

**Location note:** `evidence/runs/` is gitignored host-local evidence and lives
per-worktree — the campaign's 188 sealed dirs are in **A6's worktree**:
`/workspaces/sdon_lab-wt/phase9-a6/evidence/runs/`. Read them by absolute path
for reanalysis/comparison; your OWN reproduction run will create a fresh dir in
YOUR worktree's evidence/runs/ (that's fine — compare, don't overwrite).

## Constraints

- READ-ONLY on everything except your own outputs: `evidence/phase10-review/`
  (your report + your reproduction's sealed dir lives in evidence/runs/ with a
  fresh id — that's the only allowed write outside your report dir... actually:
  run the reproduction with the runner's normal behavior; its run dir is
  evidence/runs/<fresh-id>/ which is gitignored host-local evidence — fine) +
  your branch commits.
- Do not merge, do not push, do not "fix" code. Findings go in your report.
- The lab must be UP for the reproduction (cold-path recovery per RESUME.md);
  leave it UP when done (A0 needs it for Phase 11).
- 2-hour power windows apply to THIS machine: keep your reproduction work in
  chunks; the E0 reproduction is minutes, not hours.

## Acceptance

- [ ] Reproduction run sealed, compared field-by-field vs the A7 target.
- [ ] Independent reanalysis + independent recomputation of ≥1 sealed run.
- [ ] Compliance/statistics/F-10.7/limitations reviews written up.
- [ ] Verdict per G10 criterion: PASS / PASS-with-findings / FAIL, with reasons.

## Handoff to A0

Report: verdict + findings list (numbered), reproduction comparison result,
F-10.7 judgment, anything that should block G10 closure. Commit your report on
a7-review. No merge/push.