# COMMANDS.md — Phase 9 evidence subsystem + pilot run (TASK-A6-002, gate G9)

Owner: A6. Branch: `a6-observability`. Reproduction sequence for the Phase 9
evidence-capture subsystem and its pilot run. Verbatim commands only — the
run directories under `evidence/runs/` are generated evidence (repo policy
68ef688: generated evidence stays on the host; code, schemas, this record,
and the phase9 outputs stay in Git).

## 0. Environment (from the repo root)

```bash
cp .env.example .env                          # if not already done (pins; gitignored)
bash scripts/host/load-ovs-kernel-modules.sh  # OVS kernel modules + daemons (idempotent;
                                              # devcontainer restarts kill them — brief hard rule)
./scripts/labctl up                           # compose foundation stack
./scripts/labctl status                       # all services healthy; ONOS REST + QoT worker live
```

**Honest environment record (this session, 2026-12-17):** the first `labctl up`
of this worktree came up with ONOS **unhealthy** (boot failure; labctl DIAG:
"known signature not matched"). Recovery = the labctl-documented path:
`./scripts/labctl reset && ./scripts/labctl up` → all five services healthy.
Also: `runtime/` was root-owned after container activity (PermissionError on
`runtime/orchestrator` mkdir — pilot iteration 2 root cause); repaired with
`sudo chown -R vscode:vscode runtime/` (runtime state is scratch, not code).

## 1. Offline test suites (no lab; stdlib-only; non-zero on failure)

```bash
./experiments/tests.sh        # Phase 8 backward-compat: validator pos+neg, harness, probe
./observability/tests.sh      # Phase 9: Phase 8 suite + run-store selfcheck + sanitize
                              # battery + normalizer losslessness + reanalysis smoke
                              # (incl. the pre-seal derivation regression)
```

Outputs captured for this record: `observability-tests-output.txt`,
`run-store-selfcheck.txt`, `validator-positive.txt`, `validator-negative.txt`,
`sanitize-demo.txt` (this directory).

## 2. The pilot run (gate G9 proof)

```bash
./scripts/labctl up                                    # precondition (hard-fail, never skip)
python3 experiments/p9_pilot.py                        # the pilot (run-id p9-pilot-<UTC stamp>)
```

What it does (all transcripts land in the run dir's `logs/commands/`):
preconditions (OVS modules, .env, ONOS REST authenticated, QoT worker health +
identity, images) → `RunStore.create` → environment/inputs/snapshots(before) →
`phase8b_stack.sh up` (A5 precedent) → A5 driver cases `reset` / `baseline` /
`run` IN-PROCESS (read-only reuse; `EVIDENCE_ROOT` redirected to
`runtime/p9-pilot-staging/`; stdout captured) → snapshots(after) + container/
compose logs → ingestion + normalization (three stores + probe + pilot events
→ `raw/canonical-events.jsonl`, every row schema-validated) → Prometheus
record + honest run-window export → stack teardown → versioned reanalysis
(`observability/analysis/reanalyze.py`, fills `derived/` + provenance
sidecars) → manifest (auto-derived) → `report.md` → `finalize` (sanitize +
SHA256SUMS + seal).

**Pilot run id (this session): `p9-pilot-20261217T113130Z`**
Run dir: `evidence/runs/p9-pilot-20261217T113130Z/` (host-local; generated evidence).

**Post-run lab state (honest end state of the PASSED run):** the pilot's
restored service `p9p-happy-20261217T113130Z` is left ACTIVE in the ledger
(2 live reservations, via-r3 path) — the run's result, not cleaned up by the
pilot. A subsequent fresh run must release it first:
`./scripts/labctl orchestrate release --request-id p9p-happy-<stamp>` (A5
suite step-04 precedent) or the driver `reset` case will refuse on live
reservations by design.

### Failed iterations (preserved — Phase 8 runs 1-5 precedent)

| Run dir | Root cause |
|---|---|
| `p9-pilot-20261217T112617Z` | pilot bug: `manifest.collect_images` unpacked `_run()`'s 3-tuple as 4 values (ValueError at capture_environment). Fixed before retry. |
| `p9-pilot-20261217T112704Z` | lab state: `runtime/` root-owned → orchestrator Store mkdir PermissionError (A5 driver `reset` rc=1). Repaired (chown); also exposed the pre-seal reanalysis bug (row below). |
| `p9-pilot-20261217T112827Z` | operator SIGTERM mid-`run` case after the pre-seal reanalysis bug was found (`reanalyze.py` refused unsealed runs — hard checksum gate without SHA256SUMS). Fixed + pre-seal regression test added; stranded ledger request released via the sanctioned `labctl orchestrate release` (A5 suite step-04 precedent). Partial driver output preserved at `raw/a5-driver-partial/`. |

Each is sealed `FAILED` with its `failure_reason` in `manifest.yaml` and a
`report.md` — failure evidence is kept, never deleted.

## 3. Reanalysis from the run directory ALONE (gate G9)

```bash
RUN=evidence/runs/p9-pilot-20261217T113130Z
sha256sum -c $RUN/SHA256SUMS --quiet            # integrity (excludes SHA256SUMS + .sealed)
python3 observability/analysis/reanalyze.py $RUN --verify-only
python3 observability/analysis/reanalyze.py $RUN --derive-to evidence/phase9/pilot-reanalysis/
```

The `--derive-to` pass re-derives `request-results.csv` + `run-summary.json`
(+ provenance sidecars: analysis-script path+sha256, every raw input
filename+sha256 — §9.4) from the SEALED run dir without touching it. Output
captured in `pilot-reanalysis/` (this directory) — that is the G9 reanalysis
proof: a completed run understood and reanalysed without the agent
conversation or shell history.

## 4. Subsystem docs (in Git, this directory + observability/)

- `run-store-api.md` — the run-store API summary for the Phase 10 campaign
- `schema-normalizer-matrix.md` — schemas + normalizers + trace_id join chain
- `observability/DATA_DICTIONARY.md` — §9.5 field definitions (every reported
  metric has a raw record + a dictionary definition)
- `observability/README.md`, `experiments/README.md` — module docs
