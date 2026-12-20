# TASK-A7-004 — Phase 11 report (gate G11): analysis pipeline + evidence matrix + reproducibility package

**Agent:** A7 · **Branch:** `a7-phase11` (base: tag `campaign1-final` = commit
`a1492977b8ca671ea8c49b9add9f26594a1a11da`) · **Date:** 2026-12-20 ·
**G11: PASS — 32/32 bundle-vs-report checks match** (`derived/g11-comparison.md`).
Everything offline; the live lab was never touched (run evidence read from
read-only copies in the bundle).

Commits on `a7-phase11`: `4a7e139` (chunk A: bundle skeleton + tooling) →
`a5d87ff` (.sealed fix + rebuild) → `03e116b` (chunk B: pipeline + datasets +
figures + G11 gate) → this chunk C (package docs + matrix + report + finalize).

## 1. Deliverable 11.1 — analysis pipeline

`experiments/phase11/analysis/p11_analysis.py` (copied into the bundle at
`pipeline-scripts/`). Reads ONLY the saved evidence bundle
(`evidence/phase11/bundle/`): run dirs, A6's analysis outputs, console
records. Never live lab state. Outputs under `bundle/derived/`:

- **datasets/** — `outcomes-merged.csv` (13,971 request-level rows / 205 E3
  dirs, full history incl. invalidated/lineage; row-count equality vs source
  dirs verified), `selection-summary.csv` (path/modulation per arm×phase),
  `qot-distributions.json` (OSNR/Q-margin per arm + E0 physics),
  `ber-distributions.json` (pre-FEC BER where modelled: E0 + E6 sweep only),
  `latency-distributions.json`, `fault-timeline.csv` (F-P8-001 ×5 runs),
  `utilization-summary.csv` + `utilization-by-arm.json`, `run-inventory.csv`
  (all 223 dirs), `ABSENCES.md`.
- **selection.json** — E3 cell selection re-derived bundle-only (sealed +
  README PASSED + not invalidated; earliest valid stamp per identity):
  **150 identities (5 arms × 30 seeds), set-equal to e3-r2's run_ids**
  (cross-check recorded inside selection.json).
- **g11-e0/ g11-e3/ g11-e4/ g11-e6/** — A6's versioned scripts (TASK-A6-004)
  reused UNMODIFIED via subprocess over bundle dirs (`--derive-to` bundle
  outputs; sealed dirs untouched; provenance sidecars kept). E3 needs
  `PYTHONPATH=campaign-code` (workload import) — recorded in the reuse log.
- **figures/** — 8 code-generated SVGs (labels, units, legends, source run
  IDs, CI notes; no manual edits). **Boundary declared:** matplotlib/numpy
  are NOT installed and no new deps were added without an A0 ruling →
  stdlib SVG via `pipeline-scripts/svgplot.py`.
- **g11-comparison.json/.md** — the G11 gate table (below).

Honest-absence declarations (no fabrication): CPU/RAM telemetry NOT collected
in campaign 1 (no scrape targets; only the p9-pilot honest empty-series
record exists) → `ABSENCES.md`; throughput = carried Erlangs; pre-FEC BER
modelled only for E0/E6; Q-margin NOT on E3 request rows (0/9,916 — F7 is
OSNR-only); E4 path-stretch null (DD §2.3).

Script semantics note: `e0_repeatability.py` exits rc=1 when not all fields
are identical — that is DATA, not failure (the one mismatch is
`setup_latency_s`, wall-clock F-10.1); the pipeline treats rc as data and the
gate asserts the mismatch set equals exactly `["setup_latency_s"]`.

## 2. Deliverable 11.2 — paper evidence matrix

`evidence/phase11/EVIDENCE-MATRIX.md` — all 9 article sections (testbed
architecture; optical network model; QoT method; RWA/admission; experimental
setup; results; restoration; reproducibility; limitations) mapped to bundle
paths, repo paths at tag, commit chain, image digests, run IDs. Followable
without this conversation. Completeness: every row is either a preserved
artifact or a declared absence; every hash cited was verified against git /
the bundle before writing (commit chain `2f8d947 → 621d3ef → aa2a052 →
a149297`; E4 run stamps; Wilson UB `0.002554430720181488`; suite 48/48 per
merge `4ce0781`).

## 3. Deliverable 11.3 — reproducibility package

`evidence/phase11/bundle/` (dir name chosen over the brief's
`release-bundle/` suggestion — documented here; the brief allows a sibling
name). Built by `pipeline-scripts/build_bundle.py`; **57 MB, 5,355 files
checksummed** in bundle-wide `SHA256SUMS` (`sha256sum -c` → INTEGRITY-OK).

**Size decision (measured before building, per brief):** the full run store
is 3.8 GB, but ~4.03 GB of it is 220 `manifest.yaml` files — cumulative
append-only-ledger snapshots re-dumped per dir. Actual evidence payload:
14 MB / 5,568 files. Therefore: **FULL dirs** (with manifest.yaml) for the 9
small runs (E0×3, E1×5, E2×1); **PAYLOAD-ONLY** for the 214 E3/E4/E6 dirs
(keeping raw/ derived/ logs/ inputs/ environment/ snapshots/ plots/ README
SHA256SUMS sanitize-report.json `.sealed`); each payload-only dir's own
checksums stay verifiable, and the `manifest.yaml` lines refer to the working
tree at tag `campaign1-final` (canonical location of the excluded bulk
manifests). Nothing edited/redacted/dropped from included files. Documented
in bundle README + builder docstring.

Bundle contents (plan §11.3 items 1–10): tagged commit recorded (IMAGE-PINS
+ README); version locks + image digests (`version-locks/`: IMAGE-PINS.md
with per-run authoritative digests + runbook §4 build provenance, env.example,
phase2 digests, hashed requirements locks); topology+equipment
(`topology-equipment/`); catalog + workload/fault definitions
(`campaign-code/` CATALOG v2 + PROTOCOL + workload.py; `fault-definitions/`
F-P8-001…005 + MANIFEST; `adapter-onos/`; `qot-method/` contract/schema/
worker/tests); raw evidence (all 223 run dirs, per the decision above);
derived datasets + scripts (`derived/`, `pipeline-scripts/`,
`analysis-scripts/`); figures/tables (`derived/figures/`, `derived/datasets/`);
bundle-wide SHA256SUMS; clean-host reproduction guide
(`REPRODUCTION-GUIDE.md` — offline A–C path + heavy lab path D);
license/attribution inventory (`LICENSE-ATTRIBUTION.md`).

**Sanitizer (run-store policy, run at finalize):**
`observability/sanitize.py --check` → **10 findings, ALL code-level, zero
credential material in any capture**: ONOS's PUBLIC default (`onos:rocks`,
documented public in docs/runbook.md §Credentials) in shell-script/test
lines, one empty password field in a code fixture, one explicitly synthetic
test string, and the sanitizer's own pattern-table self-matches. All 223 run
dirs (the actual captures) carry clean per-dir `sanitize-report.json` from
their sealed finalize. `--check` is read-only (verified by diff). The bundle
mirrors the tag byte-for-byte — redacting tool code would break fidelity and
reproducibility; documented in bundle README. A publication archivist should
re-scan anyway (guide §E). No secrets/private host details present;
`.env` (credentials section) deliberately NOT copied — only `.env.example`.

**Publication/Zenodo:** noted as USER decision in bundle README + guide §E;
NOT actioned.

## 4. G11 gate — headline figures reproduced FROM THE BUNDLE

Reproduction scripts read bundle contents only; expected values from the
bundle's own A6 analysis outputs + CAMPAIGN-REPORT.md citations. Full table:
`derived/g11-comparison.md` (32 rows). Headlines:

| Figure | Bundle-recomputed | Report expects | Result |
|---|---|---|---|
| E0 repeatability | physics fields exact-equal across s1–s3; OSNR 21.90556317230515 dB, gSNR 21.72431839679117 dB; sole mismatch `setup_latency_s` (1.1038–1.1133 s) | physics identical; setup_latency wall-clock noise (F-10.1) | ✓ |
| E3 blocking, five arms | 0/1500 pooled each; Wilson UB 0.002554430720181488; carried 9.00/9.00 Erlangs; p50 2.43 s | all five arms 0%; 9.00/9.00; p50 2.43 s | ✓ (bit-equal to e3-r2 block) |
| E4 restoration | median 38,050.989 ms; 5/5 success; p95 = max (n=5) | median 38 051 ms ±100 ms probe quantization; 5/5 | ✓ |
| E6 residuals | OSNR −5.620 dB, gSNR −5.075 dB (1 canonical matched pair; 12 unmatched keys recorded) | −5.620 / −5.075 dB | ✓ |

**Host/runtime variation:** none expected or observed — every gate
computation is offline and deterministic (same scripts + same input bytes →
same outputs; no clock values in derived artifacts). Verified
2026-12-20: a clean-room run (`--bundle . --out /tmp/...`, `python3 -B`)
reproduced `g11-comparison.md`/`.json` and all 8 SVGs **byte-identically**;
the only legitimate diffs are `*.provenance.json` sidecars recording the
absolute output path / script location (environment facts; every input sha256
matches). Re-running the LAB (out of scope; pins bound it) would introduce
host variation — documented in the gate JSON's `host_variation_note`.

## 5. License inventory summary

`bundle/LICENSE-ATTRIBUTION.md`: repo carries **no LICENSE file** at tag
(lab-internal code unlicensed as preserved — authors must choose before
publication). Third-party pins with **verify** marks (evidence records
versions + image digests, not license texts): ONOS 2.7.0 (Apache-2.0 —
verify), GNPy 3.0.1 + oopt-gnpy-libyang 0.0.14 (hashed lock; verify),
Mininet/Mininet-Optical (BSD-style/fork terms — verify), OVS (Apache-2.0 —
verify), Prometheus v3.17.0 / Grafana v13.4.0 (Apache-2.0 / AGPL-3.0 —
verify), Ubuntu 24.04 base, Python 3.12 (PSF). All datasets synthetic (no
vendor data, no third-party datasets); no diagrams shipped (paper-side
render of plan §1.1 mermaid).

## 6. Must-knows — carried into every deliverable (checklist)

| Must-know | Where it lands |
|---|---|
| E4 p95 = max at n=5 (distributional ref only) | gate row; fig-e4 note; matrix §9; bundle README #1 |
| E3 envelope censored-below at 6/9 Erlangs (no discrimination power) | fig-e3 note; matrix §9; bundle README #2 |
| raw_snr_tot deviation ×3 contexts (cold-worker transient) | bundle README #3; matrix §9 |
| gen-1 sp×ll superseded-in-part (banner rule) | bundle README #4; matrix §9 |
| ledger generation filter via wire-id prefix | bundle README #5 |
| earliest-VALID dedup (dir count ≠ identity count) | selection.json rule; README #6 |
| qk-ll ids at exactly 64 chars | bundle README #7; matrix §3 |
| F-A7-10 corrected wording (6 cold-worker HTTP 500s, NOT physics rejections) | bundle README #3; matrix §9 |

## 7. What G11 cannot close without USER input

1. **Publication plans** — Zenodo DOI / archive target is the USER's call
   (noted, never actioned).
2. **License verification + repo LICENSE choice** — the "verify" marks and
   the absent repo LICENSE need an author decision before any publication.
3. Nothing else: G11 itself is fully closed by the 32/32 table + clean-room
   byte-identity proof.

## 8. Final state

Branch `a7-phase11`, tree clean after this commit. No merge/push performed
(per brief). Untouched: `a7-reverify` @ `ee6327c`, `a7-review` @ `2d152d3`,
tag `campaign1-final`. The lab remains UP and untouched; RESUME.md cold-path
not needed.
