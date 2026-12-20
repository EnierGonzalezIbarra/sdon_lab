# Clean-host reproduction guide (plan §11.3 item 9)

Everything below is OFFLINE — no lab, no containers, no network needed
for parts A–C.

## A. Verify bundle integrity

```sh
cd <bundle>/            # the directory containing this guide
sha256sum -c SHA256SUMS --quiet && echo INTEGRITY-OK
```

Any mismatch = the bundle was modified after finalization (the run dirs
were sealed and never edited; `derived/` is regenerable — see B).

## B. Reproduce the analysis + gate G11 from the bundle alone

Requirements: Python ≥ 3.8, stdlib only (no pip installs).

```sh
python3 -B pipeline-scripts/p11_analysis.py --bundle . --out /tmp/p11-out
```

(`-B` = don't write `__pycache__` into the verified bundle; without it the
bundle gains untracked bytecode and its SHA256SUMS list no longer describes
the directory.)

Then compare:

```sh
diff /tmp/p11-out/g11-comparison.md derived/g11-comparison.md   # expect: no output
```

Expected result: **32/32 checks match** (E0 repeatability, E3 five arms
0/1500 + Wilson + carried + latency, E4 median 38,050.989 ms + 5/5
success, E6 residuals −5.620/−5.075 dB). `derived/` in this bundle was
produced by the same command (`--out derived`); byte-identical
reproduction is expected because every script is deterministic (no clock
values; sorted keys; fixed field order). Verified 2026-12-20: a
clean-room run (`--out /tmp/...`) reproduced `g11-comparison.md`/`.json`
and all 8 SVGs byte-identically; the only legitimate differences are in
`*.provenance.json` sidecars, which record the absolute output path and
the script location (environment facts, not content — every input sha256
matches).

Figures: `derived/figures/*.svg` — code-generated (labels, units,
legends, source run IDs, CI notes); never manually edited. Regeneration
is part of B (the pipeline rewrites them into `--out`).

Credential scan (expect exit 0):

```sh
python3 observability/sanitize.py --check .
```

## C. Re-run individual experiment analyses (optional)

The original versioned analysis scripts (A6, TASK-A6-004) are in
`analysis-scripts/`; they accept run dirs directly. Example (E3 over the
bundle's selected 150 dirs — selection recorded in `derived/selection.json`):

```sh
export PYTHONPATH=$PWD/campaign-code     # e3_blocking imports workload
python3 -B analysis-scripts/e3_blocking.py \
  $(python3 -c "import json; s=json.load(open('derived/selection.json')); \
print(' '.join('runs/'+v['dir'] for v in s['selected'].values()))") \
  --derive-to /tmp/e3-check
```

Outputs carry provenance sidecars (script + every input sha256) per
DATA_DICTIONARY §3.8. Do NOT write into `runs/` — run dirs are sealed
evidence copies; use `--derive-to`.

## D. Re-run the lab experiments (heavy — only if a new campaign is wanted)

NOT part of bundle reproduction. The lab state at tag `campaign1-final`
is documented in `evidence-phase10/` (CAMPAIGN-REPORT.md, RESUME.md,
HANDOFF.md) and the repo's docs/runbook.md + labctl scripts. Requirements:
the pinned images (version-locks/IMAGE-PINS.md), `cp .env.example .env`,
a host per the runbook. Campaign 1 took ~53 h wall-clock across ≤2 h
power windows (three driver sessions, two mid-campaign machine restarts —
all recorded in `evidence-phase10/console/campaign-driver.log`).

## E. Publication (USER decision — never actioned by the lab)

If publication plans allow, archive this bundle with a persistent
identifier (e.g. Zenodo DOI) and cite the exact archived version in the
paper. Resolve LICENSE-ATTRIBUTION.md "verify" marks first. No secrets or
private host details are present (sanitizer-checked), but the archivist
should re-scan anyway.
