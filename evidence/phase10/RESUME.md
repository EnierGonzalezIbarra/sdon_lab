# RESUME.md — Campaign 1 resume protocol (TASK-A6-005, 2h-window amendment)

**Constraint (A0 relay):** this machine is never up for more than 2 hours at a
time. The campaign runs in ≤2 h power windows and resumes cleanly across
restarts. The E3 full grid alone is ~5.5 h ≈ 3 windows.

## Starting a window

```bash
cd /workspaces/sdon_lab-wt/phase9-a6
bash evidence/phase10/console/campaign1-driver.sh   # background it; log:
#   evidence/phase10/console/campaign-driver.log
```

The driver is **safe to kill at any moment** (power window end, crash, server
restart). Every cell seals independently through the run-store; nothing lives
only in the driver process. On kill: the in-flight cell leaves an **unsealed**
dir under `evidence/runs/` (preserved, never counted) and re-runs next window
with a new run id. Duplicates are the only cost.

## What the driver does at start (boot recovery preamble)

1. `scripts/host/load-ovs-kernel-modules.sh` (idempotent; devcontainer restarts
   kill the OVS daemons — known signature).
2. Branch on host state (observed signatures):
   - **Warm** — all 5 compose containers up AND ONOS REST answers: cold-start
     doctor/up are skipped. (`labctl doctor`'s port-free checks are the
     COLD-start gate; they fail against the lab's own running stack by design.)
   - **Warm but ONOS dead** — containers up, ONOS 503/unhealthy: the known
     post-kill karaf/atomix volume corruption; a plain restart never fixes it
     (verified 2x) → straight to `labctl reset` + `up` (fresh volume).
   - **Cold** — machine rebooted, containers gone: `labctl doctor` (HALT gate)
     → `labctl up`; any healthcheck failure goes straight to the same
     `reset` + `up` fallback (a doomed wait-spin only burns window time).
3. `scripts/labctl adapter up`.
4. Ledger cleanup, then a hard gate: documented §7.6 `reconcile` first (the
   ONLY path for orphan reservations whose request died mid-flight — `cli
   release` returns rc=1 "no service row" on reservation-only rows; see
   FINDINGS.md F-10.3), then the runner's tested `reset_live_state()`
   (release-all + clear failed-resource marks). The preamble HALTs unless
   ZERO live rows remain — stranded reservations risk spectrum conflicts
   inside runs. (`labctl reset` does NOT touch the ledger DB — append-only
   evidence survives.)

## Resume rule (manifest-authoritative)

A cell is **done** iff its run dir under `evidence/runs/` has `manifest.yaml`
with `run.status == "PASSED"`. Unsealed dirs and FAILED runs never count —
they re-run next window. No ad-hoc marker files (the old `.e0-done` marker is
retired; the leftover file is inert).

Check what is sealed / what is left:

```bash
python3 evidence/phase10/console/sealed_cells.py   # one cell key per line
```

Cell keys: `e000 <seed>` (seeds 1-3), `e001 1`, `e002 1`,
`e004 <seed>` (seeds 1-5), `e006 1`, and
`e003 <seed> <level> <routing> <spectrum>` (levels {6,9}; A=6 is the
reference arm only, A=9 the full 4-cell grid — CATALOG v2).

**Full inventory:** E0×3 + E1 + E2 + E3 150 cells (seeds 1001-1030 × 5 arms)
+ E4×5 + E6 = 161 cells. As of this amendment's commit: 34 sealed (E0×3, E1,
E2, E3×29 = seeds 1001-1005 complete + 1006×4); 127 remain (121 E3 + E4×5 +
E6 ≈ 5.5-6 h of run time ≈ 3 windows).

## Pilot cells count toward the full grid

CATALOG v2 full grid = seeds 1001-1030 × 5 arms (150 cells). The 15 pilot
cells (seeds 1001-1003) are the same cell identities — under the resume rule
they are NOT re-run by the full-grid loop. (The pre-amendment driver did
re-run them once; those duplicate sealed dirs exist and are harmless — for
final analysis, de-duplicate by cell key, keeping the EARLIEST sealed dir per
cell. That is the rule the campaign aggregate actually executed and declared
in CAMPAIGN-REPORT §E3; deterministic categories were verified identical
between the dup copies, so the choice moves no blocking number.)

## Invalidated generation — TASK-A6-006 resume amendment

The generation-1 E3 arm `shortest_path×least_loaded` (33 sealed dirs: 30
seeds + 3 pilot dups, stamps 2026-12-17/18) is INVALIDATED: its request ids
were built `{run_id}-a{i:03d}` = 66 chars, over the QoT contract's 64-char
cap (`qot/contract.py` REQUEST_ID_PATTERN) — all 35,139 ledger evals died
pre-physics and admission reclassified them BLOCKED_QOT (F-10.7; A7 G10
review F-A7-1; A0 ruled harness artifact — the arm has no valid measurement).
The sealed dirs stay untouched (immutable history, never deleted or edited).
`console/invalidated-cells.txt` lists them; `sealed_cells.py --exclude-dir`
(passed automatically by `campaign1-driver.sh` while the file exists) keeps
them out of the resume count. The 30 cells re-ran under the fixed id
convention (compact arm slug + full stamp; every generated id preflighted
against the contract regex before anything is sent — `run_campaign.py`
`E3_ARM_SLUG` / `preflight_request_ids`). The corrected aggregate lives in
`analysis/e3-r2/` (earliest VALID dir per cell key, invalidated generation
explicitly excluded; generation-1 `analysis/e3/` untouched, superseded-in-
part per CAMPAIGN-REPORT addendum).

## FAILED cells

A cell whose run sealed FAILED re-runs automatically next window (only PASSED
counts). Root-cause FAILED dirs before relying on the retry (brief §4); the
FAILED dirs are preserved evidence, never edited.

## Session-independence (verified against CATALOG v2)

No experiment's statistics assume one unbroken session:

- E3: `reset_between_replications: yes` (release-all + clear failed marks);
  per-run warm-up (20) + measured window (50 requests); RNG re-seeded per run
  from the declared seed (`seed_policy`: common random numbers across cells,
  no cross-run session state). Analysis unit = the RUN (run-level proportions
  with Wilson intervals on pooled counts; run-level mean/sd across
  replications) — `analysis/e3_blocking.py` + CATALOG `intervals`.
- E4: "5 independent physical runs, fresh stack each" (CATALOG replication).
- E0: 3 independent repetitions ("system deterministic — repetition tests
  lab-state repeatability"). E1/E2/E6: deterministic single-run experiments.

Windowed execution is therefore fully compatible with every declared analysis.
