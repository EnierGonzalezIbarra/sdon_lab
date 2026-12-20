# Task brief: TASK-A7-004 — Phase 11: analysis pipeline + evidence matrix + reproducibility package (gate G11)

**Task ID:** TASK-A7-004
**Owner agent:** A7 (continuation — plan §Phase 11: "Owner: A7, with A0").
This is the FINAL phase. G11 = you reproduce the selected headline figures from
the release bundle; paper methods must be writable from preserved data with no
guessed parameters.

## Base

Worktree /workspaces/sdon_lab-wt/phase10-a7, NEW branch `a7-phase11` from tag
`campaign1-final` (commit a149297 — erratum merged, comment-fix landed). Work
ONLY there. Report under `evidence/phase11/`. No merge/push. ≤2 h power
windows apply; everything here is OFFLINE (no lab needed — if you disagree,
cold-path recovery per RESUME.md and leave the lab UP).

## 11.1 Analysis pipeline (plan §11.1)

Scripts that read ONLY the saved evidence bundle (run dirs + analysis dirs +
manifests — never live lab state) and produce, code-generated (no manual plot
edits; labels, units, legends, SOURCE RUN IDs on every plot; CIs/uncertainty
bands where appropriate):

- request-level outcome dataset; blocking breakdowns; path/modulation selection
  summaries; OSNR/GSNR/Q-margin distributions; estimated pre-FEC BER
  distributions where modelled; setup-latency distributions + percentiles;
  restoration-time distributions; resource utilization over time; fault-event
  timelines; GNPy-vs-mnoptical model comparison; CPU/RAM/throughput observations
  WHERE COLLECTED (if not collected for campaign 1, declare the absence
  honestly — do not fabricate).

Reuse the existing versioned scripts (experiments/campaign/analysis/*,
observability/analysis/*) — extend/wrap, don't reimplement; every output keeps
provenance sidecars. Plots: matplotlib is acceptable IF already available in
the environment (check; if not, produce data-tables + ASCII/SVG summaries and
declare the plotting-env boundary — no new deps without A0 ruling).

## 11.2 Paper evidence matrix (plan §11.2)

Build the actual matrix: each article section (testbed architecture; optical
network model; QoT method; RWA/admission algorithm; experimental setup;
results; restoration; reproducibility; limitations) → concrete evidence paths +
commits + image digests + run ids. The matrix is a document in evidence/phase11/
that a co-author could follow without reading this conversation.

## 11.3 Reproducibility package (plan §11.3)

Release bundle under `evidence/phase11/release-bundle/` (or a sibling dir you
define — document the choice):

1. tagged source commit: `campaign1-final` (a149297) — record `git rev-parse`;
2. complete version lock + image digests (the pins: ONOS 2.7.0, mnoptical, mn
   2.3.1b4, GNPy 3.0.1, emulator + gnpy images — from .env/pins/docs; record
   digests, not just tags);
3. topology + equipment configuration (fixture + generated artifacts + hashes);
4. experiment catalog + workload/fault definitions (CATALOG v2 + PROTOCOL rev 2
   + erratum-aware);
5. raw evidence for included runs — evidence/runs/ is gitignored HOST-LOCAL:
   your call + documented: include ALL campaign run dirs in the bundle archive,
   or headline runs in-full + checksum manifest for the rest. Measure sizes
   first (du -sh) and decide; the plan says "raw evidence for included runs" —
   whatever you include, the bundle's checksums cover it;
6. derived datasets + scripts; 7. generated figures/tables; 8. checksums
   (SHA256SUMS over the whole bundle); 9. clean-host reproduction guide
   (docs/runbook.md exists — write the bundle-specific guide: what to clone,
   what to build, what to run, expected outputs, known host-variation notes);
10. license/attribution inventory (ONOS, Mininet, Mininet-Optical, GNPy,
    Prometheus/Grafana, Python deps — third-party code/datasets/diagrams).

NO secrets, private host details, or unlicensed vendor data — run the run-store
sanitizer over the bundle before finalizing (your subsystem; reuse it).
Publication/Zenodo DOI = USER decision: note it in the bundle README, do not
publish.

## G11 acceptance (your own gate)

Reproduce the SELECTED headline figures FROM THE BUNDLE (not the working tree):
recommended set — E0 repeatability (physics-identical claim), E3 blocking
curves (all five arms 0% + Wilson), E4 restoration distribution (median
38.1 s), E6 cross-model residuals. Your reproduction scripts read bundle
contents only; compare vs the campaign report's numbers. Document any
unavoidable host/runtime variation.

## Must-knows (carry into every output)

From your TASK-A7-003 + the erratum (80b1518): E4 p95=max on n=5 (distributional
reference only); E3 envelope CENSORED-BELOW at 6/9 Erlangs (0% = no policy
discrimination power; future campaigns need higher load); raw_snr_tot deviation
now in 3 contexts (E2, E6, gen-2 ×6 — cold-worker transient, benign); gen-1
sp×ll numbers SUPERSEDED-IN-PART (never cite without banner); ledger is
append-only across generations — re-derivations filter by wire-id prefix;
dedup = earliest VALID dir per identity (dir count ≠ identity count); qk-ll ids
sit at exactly 64 (one char from cap); F-A7-10 corrected wording (the 6
non-feasible gen-2 evals are cold-worker HTTP 500s, NOT physics rejections).

## Handoff to A0

Report: bundle layout + size decision; headline-figure reproduction results
(bundle-vs-report comparison table); evidence-matrix completeness; license
inventory summary; anything G11 cannot close without USER input (e.g.
publication plans). Then STOP.