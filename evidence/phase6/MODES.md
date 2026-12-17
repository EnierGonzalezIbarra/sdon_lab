# MODES.md — declared modulation modes (TASK-A4-002, plan §6.2)

Production equipment model: `models/gnpy/eqpt_config.json`
(sha256 `7b2b6ee29b70c9820905becd732440d2a69fd3f0788775e31c6a34c01ff8d217`,
transceiver type `sdon-lab-trx`). Full provenance chain: executable generator
`models/gnpy/make_eqpt.py` + `models/gnpy/MANIFEST.json` +
`models/gnpy/README.md` (mode table). This file is the declaration record.

## Declared modes (minimum two required: QPSK + 16-QAM — both declared)

| mode | format | bit rate | OSNR req. (0.1 nm) | detailed_rx | provenance class |
|---|---|---|---|---|---|
| `QPSK-32GBd` | QPSK, 32 GBd | 64 Gb/s (arithmetic: 2 bit/sym × 32 GBd) | 11 dB | — (OSNR-only) | OSNR req. SYNTHETIC study value |
| `QPSK-32GBd-RX` | QPSK, 32 GBd | 64 Gb/s | 11 dB | **cited** | detailed_rx verbatim from pinned GNPy v3.0.1 release test fixture |
| `QPSK-32GBd-RX-HS` | QPSK, 32 GBd | 64 Gb/s | 11 dB | SYNTHETIC | cited constants + SYNTHETIC raised receiver SNR refs (sensitivity study) |
| `QAM16-32GBd` | 16-QAM, 32 GBd | 128 Gb/s (arithmetic: 4 bit/sym × 32 GBd) | 16 dB | — (OSNR-only) | OSNR req. SYNTHETIC study value |
| `QAM16-32GBd-RX` | 16-QAM, 32 GBd | 128 Gb/s | 16 dB | **SYNTHETIC** | declared higher-order receiver-aware mode (see sourcing statement) |

Common to all modes: baud 32 GHz, roll-off 0.15, min spacing 37.5 GHz,
tx_osnr 40 dB; receiver-aware modes carry rx power window −35…+5 dBm
(SYNTHETIC wide study windows).

## detailed_rx parameters

`QPSK-32GBd-RX` (CITED — verbatim from GNPy v3.0.1 release test fixture
`tests/data/trx/eqpt_config_with_detailed_rx.json`, tag v3.0.1, commit
`fd32bf544310ac76172224bf2c2054a7d4e6d87a`):

| key | value |
|---|---|
| k1 | 0.5 |
| k2 | 0.5 |
| BER-threshold | 0.068 (linear) |
| snr_trx_db_0.1nm | 10 |
| snr_prx_db_0.1nm | 70 |
| rx-ref-channel-power-dbm | −10.0 |

`QPSK-32GBd-RX-HS` (SYNTHETIC): same cited k1/k2/BER-threshold; receiver SNR
refs raised to snr_trx=30 / snr_prx=76 so line impairments remain visible in
q_margin on margin-rich routes (sensitivity-study mode).

`QAM16-32GBd-RX` (SYNTHETIC): cited k1/k2/BER-threshold reused verbatim (the
ideal-transceiver BER model constants used lab-wide; NOT vendor-calibrated
16-QAM data). Receiver SNR refs tightened by exactly the mode OSNR-requirement
delta (16 − 11 = 5 dB) relative to `QPSK-32GBd-RX-HS`: snr_trx=25,
snr_prx=71 — i.e. "a 16-QAM receiver is assumed to need 5 dB more received
SNR than the QPSK-HS study assumption". rx window −35…+5 dBm (SYNTHETIC).

## 16-QAM sourcing statement (plan §3.3 / §6.2)

The pinned GNPy 3.0.1 baseline and example data contain **no cited 16-QAM
receiver profile** (bundled transceivers use unnamed "mode N" formats; the only
detailed_rx profile in the pinned release is the test fixture cited above).
`QAM16-32GBd-RX` is therefore introduced as a **clearly labelled SYNTHETIC
study assumption**. No synthetic value is presented anywhere as vendor data.
The canonical topology fixture's `supported_modes` list (4 modes, no QAM16-RX
variant) predates this model set; updating it is A0-gated (contradiction
recorded in `contract-diff.md` and the ADR-002 amendment text).

## Caveats (stated, not faked)

1. **rx-ref-channel-power-dbm is documented-but-unconsumed in GNPy 3.0.1**
   (ADR-002 §5.1/§7.5). It is carried in every detailed_rx profile for schema
   completeness only; the worker does not fake its consumption and no result
   depends on it.
2. **BER-threshold 0.068** is the pinned release test fixture value — an
   *assumed test threshold* per plan §3.3, not a vendor FEC code. Tests that
   need a stricter feasibility separation declare their own assumed threshold
   (e.g. 1e-12 in the §6.5 item-4 controlled case) and label it as such.
3. **pre_fec_ber provenance** (ADR-002 §5.1): GNPy 3.0.1 computes BER inside
   `calc_feasibility` but does not export it. The worker recomputes it with the
   pinned model function `gnpy.core.science_utils.ber_lin_ideal_transceiver`
   applied to GNPy's own intermediate state (`raw_snr_tot − total_penalty`),
   replicating upstream's dB-scale call exactly to stay consistent with
   q_margin. It is null in OSNR-only modes and whenever the recomputation is
   not possible — never fabricated.
4. **Mixed receiver models in one spectrum** (candidate detailed + active
   OSNR-only or vice versa) are rejected explicitly (QoTInputError): GNPy 3.0.1
   picks the receiver-aware branch only if NO carrier lacks detailed_rx.

## Mode-ordering declaration (§6.5 item 4)

Admission iterates configured modes in order; a higher-order mode is rejected
with a typed reason (`Q_MARGIN_NEGATIVE`, or `RX_POWER_OUT_OF_RANGE` /
`RECEIVER_MODEL_UNDEFINED`) while a lower-order mode remains feasible whenever
the configured receiver feasibility requires it. On the canonical diamond the
declared modes are all margin-rich (q_margin 3.8–9.1 dB), so the suite proves
the rejection behaviour with a controlled case: a 16-QAM variant carrying the
stricter ASSUMED BER test threshold 1e-12 (labelled per plan §3.3) is rejected
on the controlled long route while lower-order `QPSK-32GBd-RX-HS` stays
feasible, and first-feasible admission then selects the lower-order mode
(`test_higher_order_mode_rejected_before_lower_order`). The direction check
(16-QAM synthetic profile strictly worse than QPSK-HS on identical paths) runs
on the production modes themselves.
