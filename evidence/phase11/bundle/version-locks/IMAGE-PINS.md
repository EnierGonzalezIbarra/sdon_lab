# Version locks & image digests (plan §11.3 item 2)

**Source commit:** tag `campaign1-final` → commit
`a1492977b8ca671ea8c49b9add9f26594a1a11da` (tag object
`e2bcb9135a2ec4723822b603162c3fbe81d66db9`).

## Runtime images — per-run record (authoritative)

Recorded by the run-store in EVERY run's `manifest.yaml`
(`image_digests` block); canonical values below transcribed from
`runs/p10-e003-s1001-a9-shortest-path-least-loaded-20261219T191001Z/manifest.yaml`
(the gen-2 corrected-arm dir; identical block in all 223 manifests):

| Component | Reference | Image ID (sha256) |
|---|---|---|
| gnpy_worker | `sdon-lab/gnpy:local` | `0fd483473bbd1a9471e2917ff3777a4c2a7275693cb201daba6baf6fa745350c` |
| optical_emulator | `sdon-lab/optical-emulator:local` | `98a09763fdf1c4e12fc078dd7f80039cde75399dad062c604130c73ed7d50ccc` |
| onos | `onosproject/onos@sha256:bc844a…` (2.7.0) | `bc844aaafd64e6b3834c7043bad83fa1eecc6afb6984e9b4887c12e1a307a7c2` |
| prometheus | `prom/prometheus@sha256:a6f2dd…` (v3.17.0) | `a6f2ddb4d32d78318cb4b13444db5bc15121785be19b74599ae1067a9a20761c` |
| grafana | `grafana/grafana@sha256:0dcf46…` (v13.4.0) | `0dcf4655bb133fe9f477dadc16c89b28d3da234b4598221ea693c391ac0d68b2` |
| docker_compose | — | `2.40.3` |
| docker_server | — | `29.10.2-1` |
| python (host analysis) | — | `3.12.3` |

## Built images — build provenance (docs/runbook.md §4, captured 2026-12-16)

| Built image | Identity | Build log (repo at tag) |
|---|---|---|
| `sdon-lab/optical-emulator:local` | from-scratch build 3: manifest list `sha256:ec760734…`, config `sha256:701e061d…`, config Created `2026-12-16T03:39:15Z`; current G2-rebuild tag `sha256:98a09763…` — same config Created ⇒ identical content | `evidence/phase2/02-builds/emulator-build.log` |
| `sdon-lab/gnpy:local` | from-scratch build: manifest list `sha256:258cb3f6…`, config Created `2026-12-16T03:41:29Z`; current G2-rebuild tag `sha256:0f250892…` — same config Created ⇒ identical content | `evidence/phase2/02-builds/gnpy-build.log` |

Note: the run manifests' `gnpy_worker` image_id (`0fd48347…`) is the
per-run record and is authoritative for the runs; the runbook §4 table
records the G2-era tag digests and this daemon's image-identity quirk
(Engine 29.10.2 BuildKit export — see runbook §4 note). Both records are
preserved; neither was edited.

Pulled-image digests file: `version-locks/phase2-digests.txt`
(= `evidence/phase2/01-images/digests.txt` at tag).

## Python dependency locks (QoT worker)

`version-locks/requirements.lock.txt` — uv-compiled, `--generate-hashes`,
installed with `pip --require-hashes` (infra/gnpy/Dockerfile):
sha256 `218df467842f1281e4edebeb7cfc17abac30eff90ee6675642b6ab5046db3fc1`
(matches the Dockerfile record and
`evidence/spikes/gnpy-v3/logs/lockfile-sha256.txt`). Key pins:
`gnpy==3.0.1`, `oopt-gnpy-libyang==0.0.14`.
Test deps: `version-locks/requirements-test.lock.txt`
sha256 `ff3824672f9d10e9b229f7133d94b085b67ccfc1dced9c70ab45c4fa182b6e30`.

## Phase 11 analysis environment (this bundle)

- Python 3.12.3, **stdlib only** — matplotlib/numpy are NOT installed and
  are NOT required (declared boundary: no new deps without A0 ruling;
  figures are code-generated SVG via `pipeline-scripts/svgplot.py`).
- All analysis scripts are deterministic (no clock values in derived
  artifacts; sorted keys; fixed field order — `analysis-scripts/common.py`),
  so a clean host reproduces `derived/` byte-identically from the bundle.

## Environment pin file

`version-locks/env.example` — every image reference digest-pinned
(no secrets; `.env` itself is gitignored and NOT part of this bundle).
