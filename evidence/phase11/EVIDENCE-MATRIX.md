# Paper evidence matrix (TASK-A7-004 deliverable 11.2, plan §11.2)

Every article section mapped to concrete evidence: bundle-relative paths
(`evidence/phase11/bundle/…` at branch `a7-phase11`), repo paths at tag
`campaign1-final` (= commit `a1492977b8ca671ea8c49b9add9f26594a1a11da`),
commit chain, image digests, and run IDs. Nothing here is guessed: each
item is either a preserved artifact or a declared absence.

**Commit chain (all in this repo):**
`2f8d947` campaign-1 merge (A0) → `621d3ef` A6 F-10.7 remediation merge →
`aa2a052` erratum merge (TASK-A6-007) → `a149297` comment-only erratum
(F-A7-11) = **tag `campaign1-final`**. A7 verification lineage:
`2d152d3` (TASK-A7-002 G10 review), `ee6327c` (TASK-A7-003
re-verification, G10 PASS-with-findings). Phase 11 work: `a7-phase11`
branch (this task).

**Image digests (per-run authoritative record, every manifest's
`image_digests`; transcribed in `version-locks/IMAGE-PINS.md`):**
gnpy_worker `sdon-lab/gnpy:local` = `sha256:0fd483473bbd1a94…`;
optical_emulator `sdon-lab/optical-emulator:local` =
`sha256:98a09763fdf1c4e1…`; onos 2.7.0 =
`onosproject/onos@sha256:bc844aaafd64e6…`; prometheus v3.17.0 =
`sha256:a6f2ddb4d32d7831…`; grafana v13.4.0 =
`sha256:0dcf4655bb133fe9…`; docker_server 29.10.2-1, docker_compose
2.40.3, python 3.12.3. Build provenance: `evidence/phase2/02-builds/`
(repo at tag) + `version-locks/phase2-digests.txt`.

## 1. Testbed architecture

| Required | Evidence |
|---|---|
| Architecture diagram | Source diagram: `sdon_ai_agent_handoff_plan.md` §1.1 (mermaid flowchart, repo at tag) — paper-side render. Component set confirmed by run evidence: orchestrator + ONOS + GNPy worker + Mininet-Optical emulator + SQLite ledger + Prometheus/Grafana (no scrape targets, §9 below). |
| Component/version matrix | `version-locks/IMAGE-PINS.md` (per-run digests + build provenance + versions) |
| Topology export | `topology-equipment/topology-generated/` (canonical diamond R1–R4; identical copy inside every run dir's `inputs/`) |
| Adapter description | `adapter-onos/README.md` + `adapter-onos/lab_adapter.py` (ONOS REST adapter; `lab_adapter_sha256` recorded per-run in manifests) |

## 2. Optical network model

| Required | Evidence |
|---|---|
| Fiber/EDFA/ROADM/transceiver profiles | `topology-equipment/equipment/`, `topology-equipment/transceiver-profiles/` (sdon-lab-trx QPSK-32GBd / -RX), `models-gnpy/eqpt_config.json` |
| Parameter provenance | `models-gnpy/simulation_parameters.md`, `models-gnpy/make_eqpt.py` (generator), `models-gnpy/MANIFEST.json`; per-run `inputs/` copies |
| GNPy configs | `models-gnpy/spectrum_definitions.json` (50 GHz × 8 slots, start 191.35 THz), `models-gnpy/service_templates.json`; per-evaluation model identity: `qot_result_raw.model_sha256` + `gnpy_version: 3.0.1` in `runs/p10-e000-s*/raw/e0-submit.json` |

## 3. QoT method

| Required | Evidence |
|---|---|
| Detailed receiver parameters | `models-gnpy/eqpt_config.json` + `simulation_parameters.md`; transceiver profiles (above) |
| BER threshold source | declared in `qot-method/contract.py` + `models-gnpy/simulation_parameters.md` (thresholds not guessed: preserved) |
| GNPy outputs | `runs/*/raw/qot-results/` (E3 per-eval), `runs/p10-e006-s1-20261219T181958Z/raw/qot-sweep/{baseline,requests,sensitivity-fiber-loss}.json` (E6), `runs/p10-e000-s*/raw/e0-submit.json` (`qot_result_raw`) |
| Validation tests | `qot-method/tests/` + `qot-method/requirements-test.lock.txt` (sha256 `ff382467…`); campaign suite 48/48 (TASK-A7-003, commit `ee6327c` report); `adapter-onos/phase5_suite.sh` |
| Contract itself | `qot-method/contract.py` (`REQUEST_ID_PATTERN`, 64-char cap — the F-10.7 boundary), `qot-method/qot_result_schema.json` |

## 4. RWA/admission algorithm

| Required | Evidence |
|---|---|
| Algorithm version | `phase7-a5-v2` (per-run manifest `algorithm_config.algorithm_version`); K=3 semantics, cost formula verbatim in every manifest's `algorithm_config` |
| Pseudocode/implementation | `campaign-code/run_campaign.py` (admission path; `preflight_request_ids` + `checked_request_id` — 8 preflighted construction points, verified TASK-A7-003 `ee6327c`) |
| Configuration | `campaign-code/CATALOG.yaml` (v2: grid {6,9} Erlangs × arms, REVISION 2 justifications); per-run `algorithm_config` (sealed-dir-alone) |
| Reservation-state traces | per-run `raw/outcomes.csv` + `raw/release-log.csv` + `raw/qot-results/` + `raw/leak-check.json` (all 205 E3 dirs); full ledger (requests/services/reservations) in run `manifest.yaml` — bulk manifests live in the working tree at tag `campaign1-final` (size decision, bundle README); 9 full-dir examples carry manifests in-bundle |

## 5. Experimental setup

| Required | Evidence |
|---|---|
| Workload model | `campaign-code/workload.py` + `CATALOG.yaml` `workload_model` (campaign-p10-v1, stdlib `random.Random(seed)`); per-run `raw/workload.json` + `inputs/traffic-workload.yaml` |
| Seeds | E3: 1001–1030 (30/arm, paired across grid); E0: s1–s3; E4: s1–s5; E6: s1 |
| Offered load | A=6 Erlangs (declared-default reference arm) / A=9 Erlangs (4-cell grid); E[hold]=15 s (REVISION 2, measured-justified, CATALOG) |
| Fault schedule | `fault-definitions/F-P8-001.json` (span cut L-R2-R4, the E4 fault) + F-P8-002…005 + MANIFEST.json; E4 run order in `derived/datasets/fault-timeline.csv` |
| Host resources | **Declared absence**: not collected (`derived/datasets/ABSENCES.md`; no scrape targets — p9-pilot honest empty-series record only) |

## 6. Results

| Required | Evidence |
|---|---|
| Raw request/event data | `runs/*/raw/outcomes.csv` (205 E3 dirs; merged: `derived/datasets/outcomes-merged.csv`, 13,971 rows); `runs/*/raw/qot-results/`, `release-log.csv`, `leak-check.json` |
| Analysis scripts | `analysis-scripts/` (A6, reused unmodified) + `pipeline-scripts/` (Phase 11) — provenance sidecars on every derived artifact (script + input sha256) |
| Plots | `derived/figures/fig-{e0-repeatability,e3-blocking,e3-latency,e3-carried,e4-restoration,e6-residuals,qot-distributions,utilization}.svg` (code-generated; labels/units/legends/source run IDs/CI notes) |
| Uncertainty intervals | Wilson pooled bounds (E3, n=1500/arm — `derived/g11-e3/blocking-curves.json`); E4: no CI claimed at n=5 (declared, F-A7-7); E0: exact equality (no CI needed) |
| Headline numbers | `derived/g11-comparison.md` — 32/32 bundle-vs-report checks: E3 five arms 0/1500 (Wilson UB 0.002554430720181488), carried 9.00/9.00, p50 2.43 s; E4 median 38,050.989 ms, 5/5; E6 −5.620/−5.075 dB; E0 physics exact |
| Report history | `evidence-phase10/CAMPAIGN-REPORT.md` (correction + erratum banners intact), `FINDINGS.md` (F-10.1…F-10.7 + addendum) |

## 7. Restoration

| Required | Evidence |
|---|---|
| Fault traces | `runs/p10-e004-s{1..5}-*/raw/e4-timeline.json` (5 dirs: `20261218T032853Z`, `033515Z`, `033621Z`, `033727Z`, `033833Z`); merged `derived/datasets/fault-timeline.csv`; `raw/a5-driver/{baseline,run}/` |
| ONOS state transitions | `runs/p10-e004-s*/raw/reset-state.json` + `logs/commands/` + driver log `evidence-phase10/console/campaign-driver.log` |
| Emulator state | `runs/p10-e004-s*/raw/a5-driver/` (stack lifecycle) + `snapshots/` |
| Traffic interruption probes | `intervals_ms.interruption_probe` per run (e4-timeline.json; quantization ±100 ms, DD §3.2); detection/provisioning intervals likewise |
| Path stretch | **Declared null**: driver did not report it (`path_stretch_note`, DD §2.3 — never fabricated) |

## 8. Reproducibility

| Required | Evidence |
|---|---|
| Git commit | tag `campaign1-final` = `a149297…` (above); bundle built from it |
| Image digests | `version-locks/IMAGE-PINS.md` + per-manifest `image_digests` (9 full dirs in-bundle) |
| Dependency locks | `version-locks/requirements.lock.txt` (sha256 `218df467…`, gnpy==3.0.1) + `requirements-test.lock.txt` (`ff382467…`) + `env.example` |
| Run manifests | 9 full dirs in-bundle; remaining 214: `manifest.yaml` lines in each dir's SHA256SUMS → working tree at tag (size decision, bundle README) |
| Checksums | bundle-wide `SHA256SUMS` (5,358 files, `sha256sum -c` verified) + per-dir SHA256SUMS + per-dir sanitize-report.json |
| Replay instructions | `REPRODUCTION-GUIDE.md` (offline clean-host path; deterministic reproduction expected — same scripts + same bytes) |

## 9. Limitations

| Required | Evidence |
|---|---|
| Emulator/physics model limitations | E6: single canonical matched pair, 12 unmatched keys recorded (`runs/p10-e006-s1-20261219T181958Z/derived/unmatched-keys.json`); residuals = model-scope differences (−5.620 dB OSNR / −5.075 dB gSNR), not error bars |
| Synthetic parameters | `models-gnpy/simulation_parameters.md` (all synthetic; no vendor data) |
| Protocol boundaries | `campaign-code/PROTOCOL.md` + CATALOG decision_justification fields; BD-1/BD-2/BD-3 boundaries |
| Measured-vs-computed distinction | QoT = computed (GNPy); blocking/utilization/restoration = measured in emulator; `ABSENCES.md` (CPU/RAM/BER/Q-margin coverage); E0 setup_latency = wall-clock run-recorded only (F-10.1) |
| Statistical limits | E4 n=5 (p95=max, F-A7-7); E3 envelope censored-below at 6/9 Erlangs (no policy-discrimination power — must-know #2); E6 n=1 canonical pair |
| Artifact history | F-10.7 (66-char id artifact) + correction banner + erratum (F-A7-10 corrected wording: 6 non-feasible gen-2 evals = cold-worker `raw_snr_tot` HTTP 500 transients, self-recovered, zero aggregate impact — NOT "genuine candidate rejections"); gen-1 sp×ll superseded-in-part |
