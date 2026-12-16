# Sensitivity study summary (TASK-A4-001 step 5)

Path: trx Lannion_CAS -> roadm Lannion_CAS -> east edfa in Lannion_CAS to Stbrieuc -> fiber (Lannion_CAS -> Stbrieuc)-F056 -> east edfa in Stbrieuc to Rennes_STA -> fiber (Stbrieuc -> Rennes_STA)-F057 -> west edfa in Rennes_STA to Stbrieuc -> roadm Rennes_STA -> trx Rennes_STA
Mode: QPSK-32GBd-RX-HS (SYNTHETIC HS receiver)

| scenario | osnr_db | gsnr_db | pre_fec_ber | q_margin_db | received_power_dbm | feasible |
|---|---|---|---|---|---|---|
| baseline | 25.16 (+0) | 24.29 (+0) | 5.922e-06 (+0) | 9.362 (+0) | -20 (+0) | True |
| fiber_loss_plus_0.1dB_per_km | 23.1 (-2.052) | 22.92 (-1.366) | 7.576e-06 (+1.654e-06) | 9.254 (-0.1077) | -20 (-3.553e-15) | True |
| fiber_loss_plus_1dB_per_km | -27.91 (-53.06) | -27.91 (-52.2) | null | null | -31.08 (-11.08) | False |
| edfa_nf_plus_2dB | 23.52 (-1.638) | 22.9 (-1.385) | 7.604e-06 (+1.682e-06) | 9.252 (-0.1093) | -20 (-3.553e-15) | True |

restore check passed: True

Mutations applied:
- fiber_loss_plus_0.1dB_per_km: {"element": "fiber (Lannion_CAS -> Stbrieuc)-F056", "loss_db_per_km_before": 0.2, "loss_db_per_km_after": 0.30000000000000004, "span_km": 60.0}
- fiber_loss_plus_1dB_per_km: {"element": "fiber (Lannion_CAS -> Stbrieuc)-F056", "loss_db_per_km_before": 0.2, "loss_db_per_km_after": 1.2000000000000002, "span_km": 60.0}
- edfa_nf_plus_2dB: {"element": "east edfa in Lannion_CAS to Stbrieuc", "nf1_db_before": 5.958106623963912, "nf1_db_after": 7.958106623963912, "nf2_db_before": 6.822680637119323, "nf2_db_after": 8.822680637119323}
- edfa_nf_plus_2dB: {"element": "east edfa in Stbrieuc to Rennes_STA", "nf1_db_before": 6.291600683685861, "nf1_db_after": 8.29160068368586, "nf2_db_before": 6.5916006836858605, "nf2_db_after": 8.591600683685861}
- edfa_nf_plus_2dB: {"element": "west edfa in Rennes_STA to Stbrieuc", "nf1_db_before": 6.291600683685861, "nf1_db_after": 8.29160068368586, "nf2_db_before": 6.5916006836858605, "nf2_db_after": 8.591600683685861}
