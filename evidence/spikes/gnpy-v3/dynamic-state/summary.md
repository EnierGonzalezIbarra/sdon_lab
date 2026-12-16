# Dynamic-state determination (TASK-A4-001 step 6, plan §6.4)

**Question:** when evaluating an *additional* request, how are the currently
active channels / spectrum represented, and what can the CLI not do?

## Mechanism that works (proposed for the orchestrator): worker `active_spectrum`

The QoT worker (`qot/worker.py`) accepts an optional `active_spectrum` list —
the channels currently carrying traffic on the candidate path. It merges those
carriers with the candidate carrier into **one** initial spectrum and runs a
single propagation, so GNPy's nonlinear-interference (NLI) computation sees the
true occupancy. The network is **not** redesigned (it was designed once on the
SI reference); only propagation reflects the live load. This is the brief's
"direct library calls with a network state carrying active channels" option.

### Evidence (`run_dynamic_state.py`, 2-span path trx Lannion_CAS -> trx Rennes_STA, 125 km, mode QPSK-32GBd-RX-HS)

| scenario | active carriers | candidate GSNR (dB) | OSNR-ASE (dB) | pre_fec_ber | q_margin (dB) | NLI metric (dB) |
|---|---|---|---|---|---|---|
| alone | none | 24.287 | 25.156 | 5.92e-6 | 9.362 | 31.70 |
| plus_one_active | 193.2 THz | 24.130 (-0.157) | 25.156 | 6.08e-6 | 9.351 | 30.90 |
| plus_three_active | 193.0/193.2/193.3 THz | 23.904 (-0.383) | 25.156 | 6.31e-6 | 9.334 | 29.92 |

Reading:
- **GSNR degrades monotonically with occupancy** (NLI grows as more adjacent
  channels are added) — the candidate's feasibility margin correctly reflects
  the live load.
- **OSNR-ASE is occupancy-independent** (constant 25.156 dB) — amplified
  spontaneous emission does not depend on how many channels share the fiber,
  confirming the degradation is purely nonlinear, as physics requires.
- BER and q_margin move accordingly (small, because this path is still
  margin-rich; the direction is correct).

A 10 km single-span variant was also run (kept in the session record): the
mechanism works there too but NLI is too small to move GSNR, which is why the
2-span path is used for the visible demonstration.

## What the CLI cannot do

1. **`gnpy-path-request` has NO spectrum/state input.** Its only spectrum-related
   option is `-sa/--spectrum_policy`, and the only supported value is
   `first_fit` (verified via `--help` and source: `planning()` ->
   `pth_assign_spectrum(FIRST_FIT)`). Allocation is **first-come/first-served**
   over the request list; there is no way to inject "these channels are already
   live" and evaluate one more request against that occupancy. It is a batch
   planner, not an online evaluator.
2. **`gnpy-transmission-example --spectrum FILE`** loads a predefined spectrum
   (`load_initial_spectrum`) and propagates it as a **batch full-spectrum load**
   (verified: `cli-spectrum-run.json`, label `0-32.00G`, exit 0). It can send a
   whole spectrum A->B, but it is not a per-request online evaluation and does
   not model "add one request to a live occupancy" — it replaces the spectrum
   wholesale.
3. Neither CLI entry point exposes the worker's `active_spectrum` merge, so the
   online "evaluate one more channel against current state" use case is only
   reachable through the direct API (integration option (a)) or the project
   worker (option (c)).

## Conclusion

For the orchestrator's online admission control, use the **worker** (option
(a)/(c)) with `active_spectrum` carrying the currently-active channels. The
CLI is suitable for batch planning and for reproducing official-example
behaviour, but cannot represent live spectrum state for incremental requests.