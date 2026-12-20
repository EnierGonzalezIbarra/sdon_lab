# Task brief: TASK-A6-002 — Observability, event logging, evidence preservation (Phase 9)

**Task ID:** TASK-A6-002
**Owner agent:** A6 (continuation — you own `experiments/` + `observability/` per plan
§2.1 and built the fault protocol/schemas; Phase 9 is yours, schema approval A0/A7 —
A0 approves here, A7 reviews at Phase 11).
**Why it is needed:** Plan Phase 9 / gate G9. "Evidence capture is a core subsystem,
not a final documentation task." G9: a completed run can be understood and reanalysed
WITHOUT the agent conversation or shell history; checksums verify; every reported
metric has a raw record + data-dictionary definition.

## Dependencies / inputs (read first)

1. Plan file: "## Phase 9" (§9.1 run directory layout, §9.2 manifest fields, §9.3
   event format, §9.4 raw vs derived, §9.5 data dictionary, gate G9).
2. Your Phase 8 part-1 deliverables (consume + extend): `observability/` schemas +
   `validate_schemas.py`, `experiments/README.md` (you reserved the run-dir stub and
   EXP-P8 ID space — build on them), `experiments/interruption_probe.py`.
3. Existing event stores to NORMALIZE (read-only — do not modify their emitters):
   - orchestrator `events` table (SQLite; fields: run_id, request_id, previous_state,
     new_state, reason, utc_timestamp, monotonic_timestamp, correlation_id —
     `orchestrator/store.py`, evidence/phase7/11-events/events.jsonl export);
   - adapter `runtime/emulator/events.jsonl` ({ts_utc, correlation_id, event, state,
     reason} — adapters/onos/README.md);
   - measurement records (`observability/measurement_schema.json`) + A6 fault events.
4. Inputs from A5's Phase 8b handoff (A0 rulings, recorded in the plan ledger):
   - measurement schema may gain an OPTIONAL `t_provision_completed` field (control-
     plane provisioning completion, distinct from window-gated t_service_restored) —
     you own the schema now; add it optional + document semantics + update the
     validator; do NOT break existing records (optional field, schema stays
     backward-compatible).
   - probe cadence deviation (0.1 s) is A0-RATIFIED — record that ruling in the
     probe documentation.
5. The compose stack includes prometheus + grafana services (A1 foundation) — §9.4
   requires recording their scrape configuration + retention AND exporting raw time
   series for the run window (Grafana screenshots alone are not data).
6. `docs/runbook.md`, `evidence/environment/codespaces-01/assessment.md` (host).

## Files owned

`observability/` (extend your schemas + new modules), `experiments/` (extend),
`evidence/runs/` (run directories produced by your subsystem), `evidence/phase9/`
(your task evidence). READ-ONLY: `orchestrator/`, `adapters/`, `qot/`, `topology/`,
`emulation/`, `compose.yaml`, `infra/`, `docs/runbook.md`, `scripts/labctl`,
`evidence/phase*/` (historical). If a normalizer needs an emitter change, report to
A0 — do not edit other agents' code.

## Implementation steps

1. Baseline: your tests.sh still green; note current schemas/hashes.
2. Run-directory subsystem (`observability/run_store.py` or similar, stdlib):
   - `evidence/runs/<run_id>/` creation following §9.1 layout EXACTLY (manifest.yaml,
     README.md, environment/, inputs/, logs/, snapshots/, raw/, derived/, plots/,
     report.md, SHA256SUMS).
   - Immutability rule enforced: raw logs/exports written once at run completion;
     reopening an existing run dir FAILS (or opens read-only) — declare + test.
   - Collection helpers: snapshot capture (ONOS topology before/after via REST,
     emulator state dumps, reservations.sqlite copy), log capture (compose logs,
     container logs, command transcripts), environment capture (host.json,
     software-versions.json, image-digests.json, application-inventory.json — the
     lab already produces most of these in Phase 2/5 evidence; reuse the patterns).
3. Manifest generator: automated (§9.2 fields) — run ID, experiment ID, start/end
   UTC, random seed, operator/agent id; git commit + dirty-tree status + branch;
   host/software versions + image digests; topology/equipment/transceiver/spectrum/
   config hashes (cite existing manifests: models/gnpy/MANIFEST.json, fixture hash);
   GNPy version + model hash; ONOS version + activated apps + emulator commit +
   adapter versions; routing/spectrum algorithm names+versions+parameters (cite
   orchestrator run_manifests); traffic model fields (placeholder until Phase 10);
   fault schedule + target IDs (cite A6 protocol instances); measurement interval +
   clock source (mono_ns = time.monotonic_ns — declare); known deviations/failed
   checks/excluded data. NO hand-typed values that can drift — derive from the live
   systems at collection time.
4. Canonical event schema (§9.3): JSONL, one object per line, minimum fields
   (schema_version, timestamp_utc, monotonic_ns, run_id, request_id, trace_id,
   component, event, state, topology_sha256, details). Implement:
   - a schema + validator (extend validate_schemas.py);
   - NORMALIZERS: orchestrator events + adapter events + measurement records →
     canonical event stream(s) under raw/ (lossless field mapping documented in the
     data dictionary; adapter rows with correlation_id "-" join via ts_utc proximity
     per your Phase 8 join table — keep that rule);
   - trace_id semantics: define it (suggest: per-request trace grouping orchestrator
     + adapter + probe events; document the join key chain).
5. Sanitization (`observability/sanitize.py` or in-run_store): strip/never-write
   credentials, tokens, secrets (§9.3) — ONOS REST uses basic auth; HTTP traces
   sanitized before saving; validator check: no Authorization/basic-auth headers or
   password fields in any captured file (test with a synthetic secret).
6. Raw vs derived (§9.4): derived artifacts generated by VERSIONED analysis scripts
   (script path + hash recorded); each derived artifact records raw input filenames
   + checksums; SHA256SUMS generation for every run dir + verification during
   collection; failed/aborted runs preserved with explicit status + failure reason
   (your Phase 8 runs 1-5 precedent — the run-store must be able to record a FAILED
   run honestly).
7. Prometheus: record scrape config + retention (from compose.yaml — read-only
   reference); implement raw time-series export for the run window (Prometheus HTTP
   API range query → raw/metrics/*.json); declare which metrics matter (at minimum
   anything the compose prometheus scrapes).
8. Data dictionary (`observability/DATA_DICTIONARY.md`): units + definitions for
   EVERY field the plan §9.5 lists, sourced from existing docs (do not reinvent):
   OSNR reference bandwidth 0.1 nm + signal/noise vs generalized (ADR-002/contract),
   GSNR definition per GNPy 3.0.1, pre-FEC BER threshold + FEC/profile provenance
   (MODES.md — assumed thresholds labelled), Q-margin calc + sign convention,
   spectrum slot width/frequency/guard band (fixture + A5's guard-band declaration),
   offered load unit (Erlangs — declare for Phase 10), blocking categories +
   denominator (declare), path stretch definition (declare), provisioning latency
   start/end + restoration latency start/end (cite A5's t_* semantics + the
   window-gating caveat + optional t_provision_completed you add in step 2 of the
   A5-input list above).
9. Pilot run (G9 proof): execute ONE completed run through the subsystem — suggest
   re-running the Phase 8b happy restoration (or a Phase 7 happy-path service
   lifecycle) AS a recorded run: manifest auto-filled, canonical events normalized,
   snapshots + logs + SHA256SUMS complete, report.md written, then a REANALYSIS
   pass: from the run dir alone (no shell history), derive the run-summary.json +
   request-results.csv via versioned analysis scripts and verify checksums. The
   reanalysis scripts live in observability/analysis/ (versioned).
10. Evidence under `evidence/phase9/`: subsystem docs, validator positive+negative,
    sanitization test, immutability test, pilot run dir (its own SHA256SUMS +
    reanalysis outputs), COMMANDS.md. Preserve failures.
11. Tests: extend experiments/tests.sh (or new tests.sh under observability/) —
    one command, non-zero on failure. Commit on your branch. No merge/push.

## Acceptance criteria (plan G9 + this task's slice)

- [ ] Run directories created per §9.1 layout; immutability enforced + tested.
- [ ] Manifest auto-derived (no drift-prone hand-typed values); §9.2 fields complete.
- [ ] Canonical event schema + validators; normalizers lossless for orchestrator,
      adapter, and measurement sources; join rules documented.
- [ ] Sanitization: no credentials/secrets in any captured artifact (tested).
- [ ] SHA256SUMS generated + verified for the pilot run; derived artifacts record
      raw inputs + checksums; failed runs recordable with honest status.
- [ ] Prometheus scrape config recorded + raw time-series export implemented.
- [ ] Data dictionary covers ALL §9.5 items with sourced definitions (incl. the
      window-gating caveat + t_provision_completed semantics).
- [ ] Pilot run reanalysable from its directory alone (documented, demonstrated).
- [ ] Existing schemas backward-compatible (t_provision_completed optional; your
      Phase 8 validator + tests still green).

## Evidence to retain

All validator/test outputs, pilot run dir, reanalysis artifacts. Preserve failures.

## Known risks / notes

- Do not modify other agents' emitters — normalizers adapt (read their stores via
  the documented interfaces: SQLite events table, adapter REST/JSONL, measurement
  records).
- evidence/runs/ is NEW territory; historical evidence/phase*/ stays immutable.
- The pilot run may reuse A5's phase8b harness (read-only) — its stack scripts
  (orchestrator/experiments/phase8b_stack.sh) are the precedent for a scripted
  reproducible experiment; if you need a variation, build yours under your owned
  paths and cite theirs.
- Host: OVS module check before any stack work; devcontainer restarts kill OVS
  daemons.

## Commit / branch

New branch `a6-observability` from current `a0-orchestration` HEAD in a NEW worktree
created by A0. A0 merges after review.

## Handoff notes to A0

Report: G9 criterion status + evidence paths; run-store API summary (for Phase 10
campaign execution); manifest field coverage; canonical schema + normalizer matrix;
sanitization results; pilot run reanalysis result; data dictionary coverage list;
schema-compat confirmation; anything Phase 10 (A6+A7, A0-approved protocol) needs.