#!/usr/bin/env python3
"""Generate models/gnpy/eqpt_config.json — the PRODUCTION QoT equipment model.

TASK-A4-002 (Phase 6). Evolves models/gnpy/make_eqpt_spike.py (kept untouched:
the canonical topology fixture's provenance records cite the spike file's hash
df18f400..., so eqpt_config_spike.json must not change).

Provenance chain (executable):
  base = <gnpy install>/example-data/eqpt_config.json   (GNPy 3.0.1 bundled example;
         sha256 fba37c8c... recorded in evidence/spikes/gnpy-v3/inputs/SHA256SUMS.txt)
  + one project-owned transceiver block `sdon-lab-trx` with the production mode
    set (plan 6.2). Every value is either copied from a cited source or labelled
    SYNTHETIC (plan 3.3 / 6.2). See models/gnpy/README.md for the per-mode table.

All Edfa/Fiber/Roadm/Span sections are copied verbatim from the bundled example
so official-example behaviour is preserved; only the Transceiver list is extended.
"""

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def example_data_dir() -> Path:
    out = subprocess.run(
        [
            sys.executable,
            "-c",
            "import gnpy.tools.cli_examples as m; print(m._examples_dir)",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return Path(out.stdout.strip())


# ---------------------------------------------------------------------------
# Provenance of the detailed_rx analytical constants
# ---------------------------------------------------------------------------
# CITED (verbatim, pinned GNPy 3.0.1 release test fixture
#   tests/data/trx/eqpt_config_with_detailed_rx.json at tag v3.0.1, commit
#   fd32bf544310ac76172224bf2c2054a7d4e6d87a):
#   k1=0.5, k2=0.5, BER-threshold=0.068, rx-ref-channel-power-dbm=-10.0
#   (QPSK-32GBd-RX snr refs: snr_trx_db_0.1nm=10, snr_prx_db_0.1nm=70)
# CAVEAT (ADR-002 5.1/7.5): rx-ref-channel-power-dbm is documented in GNPy but
#   NOT consumed anywhere in 3.0.1. It is carried here for schema completeness;
#   do not rely on it for power calibration.
#
# SYNTHETIC study variants (labelled everywhere, plan 3.3/6.2):
# - QPSK-32GBd-RX-HS: same cited k1/k2/BER-threshold, raised snr refs
#   (30/76) so line impairments stay visible in q_margin.
# - QAM16-32GBd-RX: higher-order mode. k1/k2/BER-threshold reused verbatim from
#   the cited fixture baseline (the ideal-transceiver BER model constants used
#   lab-wide; NOT vendor-calibrated 16-QAM data). Receiver SNR refs tightened by
#   exactly the mode OSNR-requirement delta (16-11 = 5 dB) relative to the
#   QPSK-RX-HS synthetic profile (snr_trx 30->25, snr_prx 76->71): a 16-QAM
#   receiver is assumed to need 5 dB more received SNR than the QPSK-HS study
#   assumption. Whole profile: SYNTHETIC study assumption, not vendor data.
# - rx-channel-power-min/max-dbm (-35/+5): SYNTHETIC wide study windows.
# - QPSK/QAM16 OSNR requirements (11/16 dB): SYNTHETIC study values (as in the
#   spike model set).
# - bit_rate values: arithmetic of the declared constellation/baud
#   (QPSK 2 bit/sym, 16-QAM 4 bit/sym, x 32 GBd) — not vendor claims.

FIXTURE_DETAILED_RX = {  # verbatim pinned v3.0.1 release test fixture
    "BER-threshold": 0.068,
    "rx-ref-channel-power-dbm": -10.0,
    "k1": 0.5,
    "k2": 0.5,
    "snr_prx_db_0.1nm": 70,
    "snr_trx_db_0.1nm": 10,
}

RX_HO_TRX_SNR = {  # SYNTHETIC: QPSK-RX-HS refs minus the 5 dB OSNR-req delta
    "snr_prx_db_0.1nm": 71,
    "snr_trx_db_0.1nm": 25,
}


def _mode(fmt, osnr, bit_rate, cost, detailed_rx=None):
    m = {
        "format": fmt,
        "baud_rate": 32000000000.0,
        "OSNR": osnr,
        "bit_rate": bit_rate,
        "roll_off": 0.15,
        "tx_osnr": 40,
        "min_spacing": 37500000000.0,
        "cost": cost,
    }
    if detailed_rx is not None:
        m["rx-channel-power-min-dbm"] = -35.0
        m["rx-channel-power-max-dbm"] = 5.0
        m["detailed_rx"] = detailed_rx
    return m


SDON_LAB_TRX = {
    "type_variety": "sdon-lab-trx",
    "frequency": {"min": 191325000000000.0, "max": 196100000000000.0},
    "mode": [
        _mode("QPSK-32GBd", 11.0, 64000000000.0, 1),
        _mode(
            "QPSK-32GBd-RX",
            11.0,
            64000000000.0,
            1,
            detailed_rx=dict(FIXTURE_DETAILED_RX),
        ),
        _mode(
            "QPSK-32GBd-RX-HS",
            11.0,
            64000000000.0,
            1,
            detailed_rx=dict(
                FIXTURE_DETAILED_RX,
                **{"snr_prx_db_0.1nm": 76, "snr_trx_db_0.1nm": 30},
            ),
        ),
        _mode("QAM16-32GBd", 16.0, 128000000000.0, 2),
        _mode(
            "QAM16-32GBd-RX",
            16.0,
            128000000000.0,
            2,
            detailed_rx=dict(FIXTURE_DETAILED_RX, **RX_HO_TRX_SNR),
        ),
    ],
}


def main() -> None:
    base_path = example_data_dir() / "eqpt_config.json"
    base = json.loads(base_path.read_text())
    trx = [t for t in base["Transceiver"] if t["type_variety"] != "sdon-lab-trx"]
    base["Transceiver"] = trx + [SDON_LAB_TRX]
    out = HERE / "eqpt_config.json"
    out.write_text(json.dumps(base, indent=2) + "\n")
    print(f"wrote {out} (base: {base_path})")


if __name__ == "__main__":
    main()
