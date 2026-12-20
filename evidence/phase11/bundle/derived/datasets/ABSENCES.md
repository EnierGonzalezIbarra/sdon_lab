# Collected-quantity absences (plan §11.1 "where collected")

- **CPU / RAM / host metrics: NOT collected during campaign 1.** No p10 run
  dir carries metrics files; Prometheus had no scrape targets configured
  (the only metrics artifacts in the run store are the two p9-pilot
  `available-series.json` / `export-window.json` pairs from 2026-12-17,
  which honestly record the empty series — "recorded not faked"). Resource
  evidence for this campaign is therefore SPECTRUM-SLOT utilization
  (utilization-summary.csv, DATA_DICTIONARY §2.2), not host CPU/RAM.
- **Throughput:** carried Erlangs per arm (g11-e3/blocking-curves.json,
  `carried_load_erlangs_mean`) is the campaign's throughput measure; no
  network-layer throughput telemetry exists.
- **Pre-FEC BER:** modelled only where a QoT evaluation ran — E0 (3
  submits) and the E6 sweep scenarios (ber-distributions.json). E3 request
  rows carry no BER field (outcomes.csv schema).
- **Q-margin:** NOT recorded on E3 request rows (0/9,916 measured rows;
  the E3 arms run QPSK-32GBd, whose request rows record OSNR only).
  Q-margin exists where a full QoT evaluation ran: E0 (e0-submit.json,
  per seed) and the E6 sweep — see qot-distributions.json /
  ber-distributions.json. Never imputed.
- **Path-stretch for restoration:** the E4 driver did not report it
  (`path_stretch: null`, DD §2.3 binding — never fabricated).
