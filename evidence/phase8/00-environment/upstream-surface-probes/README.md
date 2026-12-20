# Upstream-surface probes (live adapter stack, 2026-12-17)

Raw captures from the LIVE adapter stack (adapter up, reference lightpath
p8probe-021002 PROVISIONED, T-R1→T-R4 slot 1). These probe the emulator REST
surfaces directly and document the support findings the Phase 8 harness relies
on. Verbatim commands in ../COMMANDS.md §probes.

## Baseline (live stack)

- `live-stack-baseline-monitor.json` (parent dir): T-R4-monitor ch1 —
  gOSNR 26.79895683611416 dB, power 0.0005686675778657097 W (−32.451 dBm),
  OSNR 27.525864226621874 dB @ 191.35 THz. Matches Phase 4 precedent exactly.
- `live-stack-baseline-state.json` (parent dir): adapter /state summary —
  rules R1 {(1,1):3,(3,1):1}, R2 {(1,1):2,(2,1):1}, R3 {}, R4 {(1,1):3,(3,1):1};
  fault_mode none; path p8probe-021002 PROVISIONED.

## Surface probes

- `setgain-500.html`: `GET /setgain?amplifier=A-R1-R2&gain=16` → HTTP 500.
  REST /setgain is DEAD CODE at mnoptical@7ba048f (setgainCmd dereferences
  reset_propagation_struct / output_port_node1 /
  port_to_optical_signal_power_out — none exist in the package; source FIXME:
  "doesn't seem to work"). ⇒ Type 2 cannot inject via REST; in-process
  mock_amp_gain_adjust is the working mechanism (F-P8-002).
- `disconnect-404.html`: `GET /disconnect?node=R2&port1=1&port2=2&channels=1`
  → HTTP 404. The route exists in rest.py but restDisconnectHandler is absent
  from dataplane.py (no node implements it). ⇒ no link-removal surface via
  /disconnect.
- `02a`–`02d`: WSS cross-connect removal on the live net —
  `GET /connect?node=R2&port1=1&port2=2&channels=1&action=remove` +
  `GET /turn_on?node=T-R1` ⇒ monitor `{"osnr":{}}` (signal GONE — optical
  monitor RESPONDS; 02b), R2 rules reduced to the orphan mirror (02c),
  0 badfeed block flows at T-R4 (02d). `03a`–`03c`: reinstall + turn_on ⇒
  monitor bit-identical to baseline, rules == baseline. ⇒ the Type-1 mechanism
  (rule removal + re-propagation) is reversible and monitor-observable ON THE
  LIVE STACK too (the harness re-proves it in its own net).
- `04a`–`04c`: `GET /reset?node=R2` + turn_on ⇒ monitor `{"osnr":{}}` (04b);
  rules: R2 {} AND R4 {} (04c) — CASCADE ARTIFACT: Link.reset() resets the
  downstream node (dst R4). R1 rules survived. ⇒ Type-3 (ROADM unavailability)
  IS supported via reset, with the documented cascade; recovery must reinstall
  downstream rules.
- `05-*`: reinstall R2 (1,1)→2, R2 (2,1)→1, R4 (1,1)→3, R4 (3,1)→1 + turn_on
  ⇒ monitor bit-identical to baseline (diff-verified), rules == baseline.
  ⇒ full recovery proven on the live stack.
