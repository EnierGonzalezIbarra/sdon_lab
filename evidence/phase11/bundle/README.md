# Phase 11 reproducibility bundle — Campaign 1 (sdon_lab)

Built 2026-12-20 by A7 (TASK-A7-004) from tag **`campaign1-final`**
(commit `a1492977b8ca671ea8c49b9add9f26594a1a11da`). Plan §11.3 release
bundle: everything a reader needs to reproduce the paper's figures and
methods from preserved evidence — **no guessed parameters, no live lab
state, no secrets**.

## Contents

| Path | What |
|---|---|
| `runs/` | all 223 campaign run dirs (see size decision below) |
| `analysis-scripts/` | A6's versioned analysis scripts (TASK-A6-004; reused unmodified) |
| `campaign-code/` | run_campaign.py, workload.py, CATALOG.yaml (v2), PROTOCOL.md, tests |
| `qot-method/` | the QoT contract/worker/schema + hashed dependency locks |
| `observability/` | run-store, sanitizer, schemas, DATA_DICTIONARY |
| `adapter-onos/` | ONOS adapter (description + code + Phase 5 suite) |
| `fault-definitions/` | F-P8-001…005 instances + MANIFEST (E4 uses F-P8-001) |
| `models-gnpy/` | eqpt config, spectrum definitions, service templates, simulation parameters (provenance) |
| `topology-equipment/` | canonical topology/equipment/transceiver/workload inputs (same as every run's `inputs/`) |
| `version-locks/` | IMAGE-PINS.md, env.example, phase2 digests, requirements locks |
| `evidence-phase10/` | CAMPAIGN-REPORT.md (correction + erratum banners intact), FINDINGS.md, RESUME.md, HANDOFF.md, A6 analysis dirs (e0/e3/e3-r2/e4), console (driver log, invalidated-cells.txt) |
| `pipeline-scripts/` | this task's tooling (build_bundle.py, p11_analysis.py, svgplot.py) |
| `derived/` | Phase 11 outputs: datasets, 8 SVG figures, selection, G11 gate |
| `SHA256SUMS` | bundle-wide checksums (finalize step) |
| `REPRODUCTION-GUIDE.md` | clean-host reproduction (offline) |
| `LICENSE-ATTRIBUTION.md` | third-party inventory (verify marks for publication) |

## Size decision (measured before building — plan §11.3 "documented size decision")

The full run store is **3.8 GB**, but **4.03 GB of it is 220
`manifest.yaml` files** — cumulative append-only-ledger snapshots (same
ledger state re-dumped per dir). The actual evidence payload is **14 MB /
5,568 files**. Therefore:

- **FULL dirs** (with manifest.yaml): the 9 small runs (E0×3, E1×5, E2×1;
  ≤356 KB each) — the sealed-manifest format is represented end-to-end.
- **PAYLOAD-ONLY dirs**: all E3/E4/E6 dirs (raw/ derived/ logs/ inputs/
  environment/ snapshots/ plots/ README SHA256SUMS sanitize-report.json
  .sealed). Each dir's own SHA256SUMS + sanitize-report are kept, so the
  payload stays verifiable against the sealed record; the `manifest.yaml`
  line in those checksum files refers to the working tree at tag
  `campaign1-final` (the canonical location of the excluded bulk manifests).
- Nothing was edited, redacted, or dropped from any included file.

## Counts (bundle truth)

- 223 run dirs: 9 full + 214 payload-only; 216 carry `.sealed`
  (7 unsealed: 5 killed gen-1 dirs + 2 gen-2 kill debris — preserved,
  excluded from all aggregates by the selection rule).
- E3 selection: **150 identities** (5 arms × 30 seeds) — earliest valid
  sealed dir per identity; set-equal to e3-r2's run_ids (verified in
  `derived/selection.json`).
- Merged request-level outcomes: **13,971 rows** (205 dirs, full history).
- Gate G11: **32/32 checks match** (`derived/g11-comparison.md`).
- 8 code-generated figures (`derived/figures/`), stdlib SVG (matplotlib/
  numpy absent — declared boundary; no manual plot edits).

## Sanitizer status (run-store policy, run at finalize)

`python3 observability/sanitize.py --check .` → 10 findings, ALL
code-level, zero credential material in any capture: ONOS's PUBLIC default
(`onos:rocks`, documented public in docs/runbook.md §Credentials) in
shell-script/test-fixture lines, one empty password field in a code
fixture, an explicitly synthetic test string (`SUP3R-SYNTHETIC-SECRET`), and the
sanitizer's own pattern-table self-matches. All 223 run dirs (the actual
captures) carry clean `sanitize-report.json` from their sealed finalize.
The bundle mirrors the tag byte-for-byte — redacting tool code would
break both fidelity and reproducibility. A publication archivist should
re-scan anyway (REPRODUCTION-GUIDE.md §E).

## Known limitations & corrections (must-knows for paper authors)

1. **E4 p95 = max at n=5** (F-A7-7): distributional reference only, not a
   tail estimate. Median 38,050.989 ms; probe quantization ±100 ms.
2. **E3 envelope is censored-below**: the grid never reached a blocking
   regime at 6/9 Erlangs — the all-zero comparison has no
   policy-discrimination power at this load. 0% is a real result AND a
   scope limitation; future campaigns need higher offered load.
3. **`raw_snr_tot` worker deviation appears in 3 contexts** (E2, E6 sweep,
   gen-2 sp×ll ×6 cold-worker transients per F-A7-10 as corrected by the
   TASK-A6-007 erratum): recurring infra deviation, benign self-recovery
   verified each time.
4. **Gen-1 sp×ll numbers are superseded-in-part**: never cite the gen-1
   "100% blocked" headline without the CAMPAIGN-REPORT correction banner;
   the 35,139 contract-violating ledger evals remain as historical
   evidence of the F-10.7 artifact.
5. **Ledger re-derivations must filter by generation** via wire-id prefix
   (gen-2 compact `-sp-ll-` slug; gen-1 full slug) — sealed-dir-name
   matching fails for gen-2.
6. **De-dup rule**: earliest VALID dir per cell identity (invalidated
   gen-1 excluded); gen-2 contains 3 pilot-dup dirs, so dir count ≠
   identity count.
7. **Other arms keep gen-1-style request ids** (qk-ll sits at exactly 64
   chars — one from the contract cap); the preflight (TASK-A6-006) now
   guards all future construction.
8. **CPU/RAM/throughput telemetry: not collected** in campaign 1 (no
   scrape targets) — `derived/datasets/ABSENCES.md` declares this;
   spectrum-slot utilization is the resource evidence.

## Publication (USER decision — never actioned by the lab)

Archiving with a persistent identifier (e.g. Zenodo DOI) and citing the
exact archived version is the authors' call. Resolve the "verify" marks in
LICENSE-ATTRIBUTION.md first.
