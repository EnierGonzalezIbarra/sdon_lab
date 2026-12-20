# TASK-A7-003 — F-10.7 remediation re-verification (G10 closure)

**Verifier:** A7 (independent; report-don't-fix). **Date:** 2026-12-20.
**Scope:** worktree `/workspaces/sdon_lab-wt/phase10-a7`, branch `a7-reverify`
@ d2caf92 (contains A6 merge 621d3ef). Read-only everywhere else; sealed-dir
immutability untouched; no merge/push performed.
**Method:** own tooling only (`evidence/phase10-review/tools/`, reproduced
below) — none of A6's scripts (`e3_blocking.py`, `e3-r2-select.py`,
`sealed_cells.py` were not used for any computation). Lab NOT required: every
check is offline (run dirs, ledger DB via read-only URI, driver log, git).
**Ledger state:** `phase9-a6/runtime/orchestrator/orchestrator.db` — same file
as TASK-A7-002, opened read-only; WAL empty, no rotation; 70,267 total evals
(2026-12-17T11:28:34Z .. 2026-12-20T01:10:46Z). Unchanged since my G10 review.

## Verdicts per criterion

| # | Criterion (brief) | Verdict |
|---|---|---|
| 1 | Recompute corrected sp×ll arm from raw rows, own tooling | **PASS** |
| 2 | Invalidation rule: 33 gen-1 dirs excluded; other arms unchanged | **PASS** |
| 3 | Id fix: spot-checks + suite + synthetic 66-char fails preflight | **PASS-with-findings** (F-A7-11, Info) |
| 4 | Ledger re-check (gen-2, read-only) | **PASS-with-findings** (F-A7-10, Low) |
| 5 | Addendum integrity: no silent deletions | **PASS** |
| 6 | Deviation honesty: (a) double-write (b) operator labels | **PASS-with-findings** (F-A7-12, Info) |

**G10: PASS-with-findings.** Every corrected number was independently
reproduced exactly (criterion 1: bit-level agreement on all aggregates;
criterion 2: selection and other-arm aggregates identical). The three findings
are characterization/disclosure-level and move no number; none blocks closure.
Phase 11 must-know items at the end.

## 1. Recomputation of the corrected arm (criterion 1) — PASS

Own tool: `tools/TASK-A7-003-e3r2-recompute.py` (+ its full output
`TASK-A7-003-recompute-output.txt`). It selects the 30 gen-2 sp×ll cells
itself (earliest valid sealed dir per cell identity, invalidated gen-1
generation excluded), recomputes blocked/total, carried Erlangs, run-level
mean/sd, Wilson bound and latency percentiles from the raw rows of those dirs,
and compares against `analysis/e3-r2/` field by field.

| Metric | A7 recomputation | e3-r2 | Match |
|---|---|---|---|
| runs / pooled blocked | 30 runs, 0/1500 | 30, 0/1500 | ✓ |
| run-level mean / sd | 0.0 / 0.0 | 0.0 / 0.0 | ✓ exact |
| Wilson (pooled) | [0.0, 0.002554430720181488] | identical | ✓ bit-level |
| carried Erlangs | 9.000000 (offered 9.0) | 9.0 | ✓ |
| latency group mean | 2.440169066666667 | identical | ✓ |
| latency p50 | 2.4342449999999998 | identical | ✓ |
| latency p95 | 2.4889213333333333 | identical | ✓ |
| latency p99 | 2.5174695 | identical | ✓ |
| blocking-breakdown | 30/30 rows × 14 fields | 0 mismatches | ✓ |
| rollup sp×ll rows | 2,100 of 10,500 | field-level 0 mismatches | ✓ |
| curves (all 5 groups) | n_runs 30, pooled 1500/0, mean/sd/Wilson/load/carried | all OK; run_ids identical | ✓ |

A6's stated claim ("carries 9.00/9.00 Erlangs, sd 0.0000, Wilson
[0.0, 0.002554], p50 2.43 s") confirmed on every item. Latency CSV values
agree within ≤1e-9; all JSON aggregates agree exactly.

## 2. Invalidation rule (criterion 2) — PASS

- `console/invalidated-cells.txt`: **exactly 33 entries**, all e003 sp×ll,
  set-equal to the 33 sealed gen-1 sp×ll dirs (30 full cells + 3 pilot dups).
  The 2 unsealed gen-1 killed dirs are correctly NOT listed; no other-arm
  entries exist.
- Own earliest-valid selection (sealed + manifest PASSED + not invalidated,
  earliest stamp per cell identity): **150/150 identities identical** to
  e3-r2's selection; de-dup exercised on 15 duplicate identities.
- Other four arms: e3-r2 dirs byte-identical to `analysis/e3` selection —
  **120/120 dirs**, breakdown 0 mismatches (120 dirs), curves groups identical
  **4/4**, latency groups identical **4/4**. The "byte-identical selection"
  claim holds.
- Inventory cross-check: sp×ll has 70 dirs total = gen-1 (33 sealed + 2
  unsealed) + gen-2 (33 sealed + 2 unsealed). Matches report §E3-correction.

## 3. Id fix (criterion 3) — PASS-with-findings

Own tool: `tools/TASK-A7-003-ids-preflight.py`.

- Campaign suite run myself: `python3 -m unittest discover -s
  experiments/campaign/tests` → **Ran 48 tests, OK** (48/48 ✓).
- Synthetic 66-char gen-1-style id (`{61-char run id}-a000`): **rejected** by
  `preflight_request_ids` — the exact F-10.7 case now fails pre-flight ✓.
- `checked_request_id` rejects 65-char ids; boundary verified: 64 OK / 65
  rejected against `qot.contract.REQUEST_ID_PATTERN`.
- All five arms generate **45-char** ids, regex-valid (compact slugs
  qk-ff/qk-ll/sp-ff/sp-ll + full stamp).
- Real-id audit: **2,913 ids** sampled from all 30 gen-2 dirs plus one dir per
  other arm: **0 bad**; lengths {45, 61, 63, 64} — the other arms keep their
  gen-1-style ids, all ≤64 (qk-ll sits exactly at 64, F-A7-2's boundary note
  still stands; the new preflight now guards any future construction).
- "Preflight at all 8 construction sites" claim verified: 7
  `checked_request_id` call sites (each preflights internally) + 1 E3 bulk
  preflight covering every `n_arrivals` id (the per-submit rebuild at
  run_campaign.py:700 is the same deterministic construction, covered by the
  site at :632) = 8 preflighted construction points. Correct as stated.
- **F-A7-11 (Info):** merge-commit/docstring claim "21-char margin to the hard
  cap" — actual margin is 64−45 = **19** chars; 21 is the number of chars
  removed by slug compaction (run id 61→40). Cosmetic doc inaccuracy, no
  functional impact.

## 4. Ledger re-check (criterion 4) — PASS-with-findings

Own tool: `tools/TASK-A7-003-ledger-recheck.py` (read-only URI open; joins
sealed dir name → wire-id prefix — gen-2 uses the compact `-sp-ll-` slug, so
dir-name matching alone fails — → internal per-request `run_id` →
`qot_evaluations`).

**Gen-2 sp×ll (35 dirs: 33 sealed + 2 unsealed kill debris):**

| Check | A6 claim | A7 independent | Match |
|---|---|---|---|
| evals | 7,068 | 7,068 | ✓ |
| over-cap ids | 0 | 0 | ✓ |
| regex-invalid | 0 | 0 | ✓ |
| max id length | 45 | 45 | ✓ |
| feasible | 7,062 | 7,062 | ✓ |
| non-feasible | "6 genuine candidate rejections (normal k=3 physics)" | 6 — but see F-A7-10 | counts ✓ / characterization ✗ |
| contract violations | 0 | 0 | ✓ |
| blocked requests | 0 | 0 (0 BLOCKED_QOT rows in rollup) | ✓ |

Supporting counts: 2,355 wire requests = 2,355 internal run ids; states
RELEASED 2,354 + CANDIDATES_COMPUTED 1 (the known s1011-212237Z-a030 kill
debris, unsealed dir, excluded from all aggregates); reservations 4,708;
services 2,353. The 2 requests without services rows are both kill debris
(s1009-194241Z-a013 — released by the §7.6 stranded-state reconciliation;
s1011-212237Z-a030 — mid-flight when killed). Benign.

**Gen-1 control (35 dirs):** 35,139 evals, ALL over-cap (max id length 66),
ALL regex-invalid, `feasible` NULL in 35,139 / NOT NULL in 0 — my detector
reproduces the F-10.7 mechanism exactly, independent of A6. Ledger unchanged
since TASK-A7-002 (no rotation) — noted per the brief.

**F-A7-10 (Low): the 6 non-feasible evals are mischaracterized.** All 6 are
`feasible=NULL` rows with reason `qot_error: worker HTTP 500: {"error":
"AttributeError: 'Transceiver' object has no attribute 'raw_snr_tot'"}` — the
known QPSK-32GBd deviation (status-list item 8), NOT "genuine candidate
rejections (normal k=3 physics)" as stated in CAMPAIGN-REPORT §E3-correction
and repeated in `analysis/e3-r2/derivation-note.json`. Full mechanism
(reconstructed from the ledger): the 6 rows are the first evaluation round of
the 3 candidates for the FIRST request (warmup a000) of two freshly restarted
driver sessions — s1009 (errors at 21:16:18–19Z, session started 21:16:16Z)
and s1011 (session started 00:07:16Z). Each request's same 3 candidate paths
were re-evaluated ~1 s later with `feasible=1` (cold-worker transient,
self-recovering); both requests reached RELEASED and appear in the rollup as
warmup/ACTIVE/accepted. Zero blocked rows, zero aggregate impact (criterion-1
exact recompute confirms). Issues: (a) a worker crash is not a physics
candidate rejection — `feasible=NULL` is the same signature as gen-1's
contract violations; (b) the report's own standard for this deviation is
"recorded, preserved, … never relabeled" (status-list item 8), and relabeling
it here violates that standard; (c) the true cause is undisclosed in the gen-2
context — the report's raw_snr_tot disclosure (line ~245) is E6-only. No
number moves; recommend Phase 11 record the true nature and A0 note the
wording.

## 5. Addendum integrity (criterion 5) — PASS

`git diff 2f8d947..621d3ef -- evidence/phase10/`: 20 files changed,
+26,729/−10, **zero deleted files**. All 10 deleted lines inventoried; each
is a disclosed replacement:

- **FINDINGS.md:** purely additive. Original F-10.7 text preserved verbatim
  (the lone −/+ pair is an EOF-newline fix); addendum appended below it.
- **CAMPAIGN-REPORT.md:** status-list item 7 (2 lines) replaced by a pointer
  to the addendum; the original finding text remains intact in FINDINGS.md;
  covered by the correction banner ("otherwise exactly as written at handoff
  (addendum style; nothing deleted)").
- **RESUME.md:** (2 lines) de-dup wording corrected "latest stamp" → "EARLIEST
  sealed dir per cell" — exactly my A7-002 finding F-A7-9; amendment section
  added.
- **campaign1-driver.sh:** (2 lines) original `DONE_CELLS` invocation preserved
  in the else-branch; new `--exclude-dir` branch added (resume amendment).
- **sealed_cells.py:** (3 lines) usage line extended into the RESUME AMENDMENT
  docstring (functional tooling, not evidence).

Original E3 headline ("four arms block 0%; one arm blocks 100% on QoT") and
the 1500/1500 table row are preserved under the "Superseded-in-part" banner.
HANDOFF.md purely additive. Criterion met: no silent deletion of the original
F-10.7 text or headline.

## 6. Deviation honesty (criterion 6) — PASS-with-findings

**(a) Double-written log events — confirmed cosmetic.** In the relaunch window
(from the 23:50:45Z boot recovery, 2,630 lines) every driver event is written
exactly twice: START 40 lines/20 unique, END 40/20, SKIP 312/156 unique, RUN
PASSED 20/20. Resume protocol unaffected, verified end-to-end:

- start scan: "sealed cells at start: 141"; resume amendment fired ("33 sealed
  dirs excluded from resume");
- exactly 20 cells re-run — E3-full seeds 1011–1030 arm=4 — all rc=0 / RUN
  PASSED;
- ends "CAMPAIGN 1 COMPLETE — all cells sealed" (01:10:49Z);
- SKIP enumeration exact: 156 unique labels = 141 sealed identities + 15
  pilot-dup entries — the same accounting model as the report's own gen-1 line
  ("175 SKIPs = 160 sealed cells + 15 pilot dup identities"); 141 + 20 = 161 ✓.

**Session timeline (own reconstruction from log + dir stamps + ledger):**
three driver sessions across two mid-campaign machine restarts —
S1 19:10:01Z (start 131 sealed; sealed 8 full cells + 3 pilot-dup dirs → 139);
machine restart ~20:57Z (boot recovery 20:57:51Z) killed the first s1009
attempt (unsealed 194241Z debris; its stranded ledger state released
21:10:57Z); S2 21:16:16Z (start 139; re-ran s1009 + s1010 → 141; started s1011
21:22:37Z, killed by the 23:06Z restart → unsealed 212237Z debris); S3
00:07:16Z (start 141; ran s1011–s1030 → 161, COMPLETE 01:10:49Z). 33 sealed
gen-2 dirs = 30 full cells + 3 pilot-dup re-runs; both debris dirs preserved,
excluded from aggregates, counted in the 223-dir inventory.

**(b) Operator labels — confirmed as described.** 13 sealed gen-2 dirs carry
"A6 (TASK-A6-006)" (seeds 1001–1010 full + 3 pilot dups) and 20 carry "A6
(TASK-A6-004)" (seeds 1011–1030; the relaunch did not inherit the env) —
matches A6's 20/13 claim. The 20 relaunch dirs carry the disclosed default
label, but their manifests' git block disambiguates (branch `a6-f107-fix`,
commit 2cd428a, dirty_tree honestly recorded). Sealed manifests immutable —
nothing edited.

**F-A7-12 (Info): one restart not in the report's deviation paragraph.** The
"Run-window deviations (honest record)" paragraph mentions only the 23:06Z
restart; the ~20:57Z machine restart (which killed the first s1009 attempt —
the second unsealed debris dir) is recorded only in the driver log + the
preserved debris. "Two power windows" corresponds to three driver sessions
across two mid-campaign machine boots (20:57:51Z, 23:50:45Z). Everything is
logged and accounted for and the resume protocol handled both restarts
correctly — disclosure-completeness note only.

## Numbered findings

(F-A7-1 … F-A7-9 live in `TASK-A7-002-G10-REVIEW.md`; numbering continues.)

| ID | Severity | Finding |
|---|---|---|
| F-A7-10 | **Low** | The 6 non-feasible gen-2 ledger evals are `feasible=NULL` cold-worker HTTP 500 errors (`raw_snr_tot` deviation) on the first request of two restarted sessions, self-recovered by retry ~1 s later; both requests ACTIVE, zero aggregate impact. Characterized as "6 genuine candidate rejections (normal k=3 physics)" in §E3-correction + derivation-note.json — a relabeling of a known deviation, against the report's own "never relabeled" standard, and the true cause is undisclosed in the gen-2 context. No number moves. |
| F-A7-11 | Info | Doc inaccuracy: "21-char margin to the hard cap" — actual margin 19 (64−45); 21 = chars removed by compaction. Cosmetic. |
| F-A7-12 | Info | Report's deviation paragraph omits the ~20:57Z machine restart (first s1009 attempt killed; debris preserved, logged). "Two power windows" = three driver sessions. Resume unaffected. |

## Phase 11 must-know

1. **E4 p95 = max on n=5** (A7-002 F-A7-7): distributional reference only,
   not a tail estimate.
2. **Corrected E3 envelope:** the grid NEVER reached a blocking regime at 6/9
   Erlangs for any arm — the load envelope is below capacity for this
   topology. That is a real result AND a scope limitation: the all-zero
   comparison has no policy-discrimination power at this load; treat the 0%
   figures as censored-below, not as evidence of equal policy performance.
   Future campaigns need higher offered load to exercise the blocking regime.
3. **`raw_snr_tot` deviation now appears in three contexts** (E2, E6 sweep,
   gen-2 sp×ll cold-worker ×6 per F-A7-10): a recurring infra deviation with
   verified-benign recovery (retry succeeds, no aggregate impact). Phase 11's
   bias/limitations review should list it.
4. **Gen-1 sp×ll numbers are superseded-in-part:** never cite the gen-1 "100%
   blocked" figure or the gen-1 sp×ll arm without the correction banner; the
   35,139 contract-violating evals remain in the ledger as historical evidence
   of the artifact (my control scan reproduces them exactly).
5. **Ledger is append-only and unchanged** since A7-002 (70,267 evals). Any
   re-derivation must filter by generation via wire-id prefix (gen-2 compact
   `-sp-ll-` slug; gen-1 full slug) — sealed-dir-name matching fails for
   gen-2.
6. **De-dup rule:** earliest VALID dir per cell identity (invalidated gen-1
   excluded); gen-2 contains 3 pilot-dup dirs, so dir count ≠ identity count
   (223 dirs vs 161 identities + lineage). Verified: aggregates identical
   under the rule.
7. **Other four arms keep gen-1-style ids** (qk-ll exactly 64 chars — one char
   from the cap, F-A7-2); the new preflight guards all future construction
   (8 preflighted construction points verified).

## Tooling (own; reproduced under `evidence/phase10-review/tools/`)

| File | Criterion | Notes |
|---|---|---|
| `TASK-A7-003-e3r2-recompute.py` | 1, 2 | own selection + recomputation vs `analysis/e3-r2/` and `analysis/e3/`; full output in `TASK-A7-003-recompute-output.txt` |
| `TASK-A7-003-ids-preflight.py` | 3 | suite runner + synthetic/boundary preflight tests + 2,913-id audit |
| `TASK-A7-003-ledger-recheck.py` | 4 | read-only ledger audit; gen-1 control section prints one line per violation row (2,345 lines — verbose by design, counts captured) |

All read-only; `python3 <tool>` from anywhere (paths absolute inside). DB
opened via `file:...?mode=ro` URI; no write path exists in any tool.
