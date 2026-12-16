# evidence/phase4-addendum/ — TASK-A2-003 regression re-run (ROADM insertion-loss schema fix)

Purpose: prove NO behavioral change after closing the plan §3.2 ROADM
insertion-loss schema gap (A0 ruling TASK-A2-003). The fixture's
`roadm_model.insertion_loss_db` provenance record was made explicit
(rationale now cites `evidence/phase4/00-mode-declaration.md` finding 5);
`to_mnoptical.py` now READS the field from the fixture instead of
hardcoding it. The declared value stays **0.0 dB** (SYNTHETIC lab
assumption) — physical behavior must be identical, and it is.

Phase 4 evidence (`evidence/phase4/`) is NOT modified by this addendum.

## Mechanism

`smoke-rerun.sh` here is a byte-identical copy of `evidence/phase4/smoke.sh`
(verified with `cmp` at run time), run from this directory so all outputs
land under `evidence/phase4-addendum/` (the script derives its evidence
root from its own location). Same phases, same assertions, same runtime
and artifacts as the committed Phase 4 run.

```bash
evidence/phase4-addendum/smoke-rerun.sh 2>&1 | tee evidence/phase4-addendum/smoke-run.log
```

## Results (2026-12-16, smoke-run.log)

- SMOKE RESULT: **PASS — 16/16** checks (phases 0/A/B/C).
- Runtime `diamond_runtime.py all`: **PHASE4 RESULT: PASS — 21/21 asserts**.
- Physics identical to the Phase 4 run, digit for digit: gOSNR **26.799 dB**
  at T-R4 (create == recreate), impairment **−32.451 → −36.451 → −32.451 dB**
  (EDFA 16.0 → 12.0 → 16.0 dB), link-down/up ping reaction unchanged.
- iperf v2 throughput 11.2 Gbits/sec this run (range across runs:
  11.2–14.6; run-to-run variance of the shared-netns dataplane).
- `01-lifecycle/run-start.json` carries the NEW fixture sha256
  `f639873f8662c982c07ea357632845e7585e09a69015f4e4f972dd4b5a9fdfae`
  (the run loaded the regenerated artifact).
- Leak surfaces clean after runtime stop (04-leak/); `.env` absent →
  `labctl down` skipped with NOTE (same as Phase 4; compose teardown is
  A1-proven).

## Fixture + artifact identity (old → new)

| File | old sha256 | new sha256 |
|---|---|---|
| `topology/reference-diamond.yaml` | `99f43c45e2bc51d3b50d0934f441a376f132e3fe5eeb66a070417c5d65b8c9c7` | `f639873f8662c982c07ea357632845e7585e09a69015f4e4f972dd4b5a9fdfae` |
| `topology/generated/mininet-optical/reference-diamond-mn.py` | `73a566ff67b4889034c372308a497ef9c1dcab85b675e9a06682d840baf53148` | `abcd7f399bac9a4e0690cc139f5b3f11e4a004b1470494634f6305b7d0904810` |
| `topology/generated/mininet-optical/reference-diamond-graph.json` | `c37e4763410e9f9d4235162b5bc4021a51bce3ffc04824a7f5d81d3a310eb5a4` | `15c8572a9eb74cda43832b947b100ea37d1e8c5c54d0320a1dbe7d7ce42a228b` |
| `topology/generated/gnpy/reference-diamond.network.provenance.json` | `c32fe51845e7c02ae684492d0410147d582376bc18187eac486b0ef0828d52fe` | `ff28be2cc2f3340fed6186c4e3dd567f19af1d0c5080393389cb08b73c0038a0` |
| `topology/generated/onos/reference-diamond-inventory.json` | `900ae81ca6512321515f5e65ad842c61e86a63298c48a8c9902e239b1c60d939` | `c484360f08d1a4f816132e19f5431e30d2fc6cf0f3f9e6cfba971f0fc8233936` |

`topology/generated/gnpy/reference-diamond.network.json` is UNCHANGED (the
pure GNPy network representation carries no source-identity block by design;
the sidecar above does). Fixture change is provenance text + comments only —
no structural/schema change (`schema_version` stays 1).

## Runtime note (forced touch, reported to A0)

`emulation/diamond_runtime.py` pins `SOURCE_SHA256` as a module constant for
evidence output. The fixture hash change made it stale, so it was updated
here (data-only change; zero logic change) — the brief's read-only clause
required reporting it, which the TASK-A2-003 handoff does. Durable fix
proposed: derive it from the loaded artifact (which carries `SOURCE_SHA256`)
instead of hardcoding; A0 decision.
