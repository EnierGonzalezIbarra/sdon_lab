# FINDINGS — Campaign 1 (Phase 10, TASK-A6-005)

Unexpected states recorded as observed, never relabeled (brief §4).
A0 rules on A5 follow-ups; `orchestrator/` + `adapters/` are READ-ONLY
under real load — nothing here was patched.

## F-10.1 — E0 setup_latency wall jitter (2026-12-17, seeds 1-3)

E0's three repetitions are identical in every physics field; the only
cross-seed difference is `setup_latency_s` (wall-clock, ±10 ms jitter).
Reading: lab-state repeatability holds; setup_latency is timing noise, not
a system signal. (Recorded at commit dbbda5c; this file is the central
register going forward.)

## F-10.2 — E1 b2 via-r3 BLOCKED_QOT (2026-12-17, seed 1)

E1 layer b2: via-r3 expected ACTIVE per the protocol's expected-outcome
table; observed BLOCKED_QOT. Recorded, not relabeled — the run sealed
PASSED (p10-e001-s1-20261217T141416Z) with the observation inside its
evidence.

## F-10.3 — release CLI cannot release reservation-only rows (2026-12-17, window 3)

`orchestrator/cli.py release --request-id <rid>` returns rc=1 ("no service
row") when the request died between reservation creation and service
creation: a killed run leaves reservation rows (state `reserved`) with NO
service row, and `cmd_release` bails before touching reservations.
Observed: 2 stranded reservations (L-R1-R2 / L-R2-R4, slot 1, 191.35 THz)
from killed run
`p10-e003-s1010-a6-qot-aware-k-first-fit-20261217T193448Z-a001` (request
state PROVISIONING at kill time).

Documented repair path (used, verified 2026-12-17T20:04Z): §7.6 restart
reconciliation `python3 orchestrator/cli.py reconcile` →
`_reconcile_midflight` releases the orphan (action kind
`midflight_released`); live reservations 2 → 0. Its `onos_netcfg` check
reports errors while ONOS is down — ledger repair is independent of that.

The campaign driver preamble now runs reconcile + reset_live_state and
HALTs unless zero live rows remain (stranded reservations risk spectrum
conflicts inside runs). A0 ruling on an A5 follow-up (a release path for
reservation-only rows) is requested; not patched here (READ-ONLY under
load).

## F-10.4 — environment-level kills beyond window boundaries (2026-12-17)

Three process-killing events during campaign 1 execution:

1. ~18:21Z — opencode server restart (killed the then-running driver;
   machine up, containers Exited 255).
2. ~19:23Z — window-end machine reboot (EXPECTED under the ≤2h power-window
   constraint; A0 confirmed).
3. ~20:30Z — Docker daemon stopped/restarted WITHOUT a machine reboot (A0
   host-state check: boot 19:39Z, continuous uptime 53+ min; all 6 lab
   containers Exited(255); the nohup'd campaign driver died with them).
   Anomalous — the first daemon-level kill not explained by a window reboot.

Impact on evidence: none — the resume protocol (manifest-authoritative
sealed cells; unsealed in-flight dirs preserved and re-run) covers every
kill signature. Cost per event: one in-flight cell re-run + preamble
recovery (~15 min cold path).

Action: none taken against the host (environment property, not a campaign
bug). If daemon flapping recurs, A0 to investigate the host; the campaign
needs no changes beyond restarting the driver per RESUME.md.

## F-10.5 — cold-FS inventory scans need marker counting, not manifest parsing (2026-12-17T23:52Z reboot)

After a machine reboot the post-boot filesystem is sluggish (cold page
cache): a `sealed_cells.py` scan over ~120 run dirs exceeded a 30 s timeout
(observed 00:00Z; the scan itself is correct — re-run with generous timeout
returns cleanly, rc=0). A0 guidance: for FAST inventory checks on a cold FS,
count `.sealed` markers directly (`test -f`) — instant.

Dir count ≠ cell count: at the 23:52Z reboot, 120 of 124 dirs carried
`.sealed`, but sealed CELLS were 101 — the dir total includes 15 pilot
duplicate identities (seeds 1001-1003 run twice pre-amendment) and 4
FAILED E1 dirs (sealed, status FAILED — never counted by the PASSED-only
resume scanner). The manifest-based scanner remains the authoritative
cell-level resume source; only interactive/short-timeout checks should use
the marker fast path. (A0's "41 cells remaining" used 161-120; the
authoritative remainder was 161-101 = 60: E3 54 + E4×5 + E6.)

## F-10.6 — E6 sealed hollow once: mn session never lit the lightpath (2026-12-19)

E6's mn session was the campaign's last never-load-tested TASK-A6-004 code
path, and it failed three times before producing real data:

1. `p10-e006-s1-20261218T033939Z` FAILED — PROCEDURE.md write crashed
   (`rs.path` does not mkdir; fixed `66f5815`).
2. `p10-e006-s1-20261219T180713Z` sealed **PASSED but HOLLOW** — the session
   built the mn net but read an EMPTY monitor (`raw: {}`, null osnr/gosnr):
   `build_net` does NOT establish the lightpath, and the script omitted
   `net.start()` + `dr.lightpath_create(net)` (the pilot `cmd_all` sequence —
   "without it every read hits an empty net, the run-4 failure mode").
   Preserved sealed as evidence, never edited; the host-side hollow-read
   guard (ch1 osnr None → CampaignError) was added in `c0254b8` so this can
   never seal PASSED again.
3. `p10-e006-s1-20261219T181138Z` FAILED — guard fired correctly (no hollow
   PASS), but the session crashed in `lightpath_create` (`Terminal.txChannel`
   unset — `net.start()` missing) and its crash teardown leaked 18 lab veths,
   so the adapter-up restore collided (`RTNETLINK answers: File exists`) and
   left the host adapter-DOWN. Repaired with the documented `labctl adapter
   down` sweep (orphan bridge/veth removal); crash-safe teardown fixed in
   `1fcc640`.
4. **Canonical run: `p10-e006-s1-20261219T181958Z` PASSED with real data** —
   mn ch1 OSNR 27.526 dB / gOSNR 26.799 dB, bit-for-bit identical to the
   Phase-8 pilot fixture baseline
   (`evidence/phase8/02-type2-edfa-gain/type2-03-clear-after.json`).

Reading: pilot-proven primitive sequences must be copied verbatim, not
re-derived from the library surface. No A0 follow-up needed (fixes
committed); the hollow dir stays sealed-PASSED in the store — the canonical
E6 run id for A7/handoff is `181958Z`.

## F-10.7 — E3 arm A9|shortest_path|least_loaded blocks 100% on QoT (2026-12-17 grid, confirmed 2026-12-19)

One cell of the A=9 grid blocks every request while the other four block
none: `shortest_path × least_loaded` = 1500/1500 requests BLOCKED_QOT
("no candidate passed QoT + declared policy", `orchestrator/admission.py`
BLOCKED_QOT return), across all 30 seeds (run-level sd 0.0000 — fully
deterministic). The other arms (A6 reference + A9 qot_aware_k × {first_fit,
least_loaded} + A9 shortest_path × first_fit) block 0/1500 each.

Mechanism established from READ-ONLY code (no patch — orchestrator/ rule):
the block category is `qot`, NOT `spectrum` (free slots exist); same route
(R1-R2-R4) and slot grid as the passing `shortest_path × first_fit` arm.
`admission.py`'s BD-2 comment documents that shortest_path with no route
preference keeps the pre-BD-2 canonical-only selectable set — under
least_loaded the candidate evaluation set/ranking diverges such that zero
candidates are QoT-feasible, while first_fit on the same route admits 100%.

Reading: this is a measured policy-interaction result at/over capacity
(E3's declared question — "how do routing × spectrum policies interact"),
recorded as observed; every run sealed PASSED on its own criteria
(integrity + warm-up + leak check). Whether the candidate-set semantics
are intended A5 behavior is an **A0 ruling** (same posture as F-10.3);
no A6-side action — the grid numbers stand as measured.

### F-10.7 ADDENDUM (TASK-A6-006, 2026-12-20) — A7 refutation, A0 ruling, remediation

**A7 G10 review refutation (F-A7-1, ledger-verified; A0 independently
verified):** the mechanism recorded above is WRONG. A7's read-only ledger
query showed every one of the arm's 35,139 QoT evaluations failed the 64-char
request-id contract — arm ids were 66 chars (`{run_id}-a{i:03d}`, run id 61
chars + 5-char suffix, vs `qot/contract.py` REQUEST_ID_PATTERN cap 64) — and
zero physics was evaluated (feasible recorded NULL, not 0). Admission
reclassified the per-candidate errors as BLOCKED_QOT, producing a
legitimate-looking 100%-blocked arm. The qotk×least_loaded sibling sits at
exactly 64 chars — one char from the same failure. A0 ruling: **harness
artifact; the arm has no valid measurement; the campaign headline overclaims.**

**Remediation (TASK-A6-006, A0-ruled):** (1) new id convention — compact arm
slug (`qk-ff`/`qk-ll`/`sp-ff`/`sp-ll`) + FULL timestamp stamp (run-dir names
keep the full slug; the stamp keeps re-run generations collision-free in the
append-only ledger); longest arm now 45 chars (target ≤56; 21-char margin to
the hard cap). (2) Preflight — EVERY generated request id is validated
against the contract regex before anything is sent, wired at all 8 id
construction sites; the unit suite proves the 66-char generation-1 case now
fails pre-flight (48/48 OK). (3) The 33 invalidated gen-1 dirs stay sealed
and untouched (immutable history); `console/invalidated-cells.txt` +
`sealed_cells.py --exclude-dir` exclude them from resume. (4) The 30 cells
re-ran across two power windows (a 23:06Z machine restart killed one
mid-cell; the manifest-authoritative resume re-ran it; all rc=0, no HALT).
(5) Re-derivation: `analysis/e3-r2/` — earliest VALID dir per cell identity,
invalidated generation explicitly excluded (rule + reasons in
`analysis/e3-r2/derivation-note.json`; the other four arms' 120 dirs are a
byte-identical selection to `analysis/e3/`).

**Corrected result:** the arm blocks **0/1500 (0%)** — carried 9.00/9.00
erlangs, run-level sd 0.0000, Wilson [0.0, 0.00255], setup latency p50 2.43 s
(newly measurable: gen-1's sp×ll admitted nothing, so it had no latency
data). Statistically indistinguishable from its same-route sibling
sp×first_fit. **Corrected E3 headline: all five arms block 0% at the
declared load envelope.** Ledger verification of gen-2: 7,068 evals, 0
over-cap ids, 0 regex-invalid (max id length 45), zero contract violations.

The original finding text above is preserved unmodified (historical record);
its "Reading" paragraph and mechanism are superseded by this addendum. A0's
open ruling on F-10.3 is unaffected. The orchestrator-side lesson (systematic
contract violations must HALT, never masquerade as BLOCKED_QOT) became A5's
hard-guard (TASK-A5-004, merged on a0-orchestration 453d47d); the campaign
runner's interaction with it is documented in PROTOCOL §9.1 item 15.

### F-10.7 ERRATUM (TASK-A6-007, 2026-12-20) — wording corrections (A7 F-A7-10/11/12)

Three wording-level corrections to the addendum above and to CAMPAIGN-REPORT
§E3-correction (A7 TASK-A7-003 re-verification, merged 4ce0781; G10
PASS-with-findings; **no number moves**). Full text with
original→corrected→source: CAMPAIGN-REPORT §E3-erratum. (1) The 6
non-feasible gen-2 ledger evals cited in the report's ledger verification
(and in `analysis/e3-r2/derivation-note.json`) are `feasible=NULL`
cold-worker HTTP 500 (`raw_snr_tot`) errors on the FIRST request (warmup
a000) of two freshly restarted sessions (s1009, s1011), self-recovered
~1 s later — not "genuine candidate rejections (normal k=3 physics)"
(F-A7-10). (2) The id-convention margin is **19 chars (64−45)**, not 21 —
21 = chars removed by slug compaction; the addendum above and two code
comments carry the old figure (git history immutable; comments left as-is
per TASK-A6-007 read-only scope) (F-A7-11). (3) The re-run spanned **three
driver sessions** across two mid-campaign machine restarts (~20:57Z killed
the first s1009 attempt; ~23:06Z killed s1011 mid-cell) — "two power
windows" undercounted the restarts (F-A7-12).
