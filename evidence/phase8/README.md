# evidence/phase8/ — TASK-A6-001 (Phase 8 part 1) evidence index

All runs 2026-12-17 (UTC), branch `a6-fault-protocol` @ 2b49ba7.
Verbatim commands: `COMMANDS.md`. Schemas/validator: `observability/`
(harness + protocol docs: `experiments/README.md`).

| Dir | Contents | Experiment |
|---|---|---|
| `00-environment/` | environment metadata, live-stack baseline (monitor + state), upstream surface probes (setgain-500, disconnect-404, WSS-rule-removal reversibility, ROADM-reset cascade) | — |
| `00-run/` | harness run-level captures (run-start, canonical-verify, final-state, teardown, summary) + logs/archived captures of the failed harness iterations (runs 1-5, failures preserved) | — |
| `01-type1-span-cut/` | Type 1 span cut F-P8-001: baseline / inject / during / clear-after / measurement + the delLink support-finding probe (`90-support-finding-delLink.json`) | EXP-P8-001, EXP-P8-005 |
| `02-type2-edfa-gain/` | Type 2 EDFA impairment F-P8-002: −4 dB on A-R1-R2 (Phase 4 precedent reproduced: −32.451→−36.451, gOSNR −2.258) | EXP-P8-002 |
| `03-type3-node-unavailable/` | Type 3 F-P8-003 (ROADM R2 reset + cascade artifact + rx re-association recovery) and F-P8-005 (terminal T-R4 reset, natural recovery) | EXP-P8-003 |
| `04-type4-control-channel/` | Type 4 F-P8-004: adapter TEST-ONLY /faults sb_down — separation proof (direct emulator monitor keeps reporting during the fault) | EXP-P8-004 |
| `05-validator/` | validator runs: positive suite + negative case (invalid instance MUST be rejected) + `tests.sh` output (one-command suite) | — |
| `06-teardown/` | leak-surface verification: harness teardown surface empty; live stack restored bit-for-bit to baseline | — |

Every type run emitted a measurement record (`NN-*-04-measurement.json`)
validating against `observability/measurement_schema.json`.