#!/usr/bin/env python3
"""Generate models/gnpy/eqpt_config_spike.json for TASK-A4-001.

Provenance chain (executable):
  base = <gnpy install>/example-data/eqpt_config.json   (GNPy 3.0.1 bundled example;
         sha256 recorded in evidence/spikes/gnpy-v3/inputs/SHA256SUMS.txt)
  + one project-owned transceiver block `sdon-lab-trx` (SYNTHETIC study values,
    labelled as such in models/gnpy/README.md and in this file's generator).

All Edfa/Fiber/Roadm/Span sections are copied verbatim from the bundled example so
that official-example behavior is preserved; only the Transceiver list is extended.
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


# Project-owned transceiver block.
#
# PROVENANCE of the detailed_rx analytical constants in QPSK-32GBd-RX: copied
# verbatim from the pinned GNPy 3.0.1 release test fixture
#   https://github.com/Telecominfraproject/oopt-gnpy/blob/v3.0.1/tests/data/trx/eqpt_config_with_detailed_rx.json
#   (tag v3.0.1, commit fd32bf544310ac76172224bf2c2054a7d4e6d87a):
#   k1=0.5, k2=0.5, BER-threshold=0.068, snr_trx_db_0.1nm=10,
#   snr_prx_db_0.1nm=70, rx-ref-channel-power-dbm=-10.0
# These are upstream reference values for a noisy-receiver coherent profile
# (lax BER threshold); they are NOT vendor-calibrated data for this lab.
#
# QPSK-32GBd-RX-HS is a SYNTHETIC study variant ("high sensitivity"): same
# k1/k2/BER-threshold, raised snr_trx_db_0.1nm=30 / snr_prx_db_0.1nm=76, so
# that line impairments remain visible in q_margin (with the fixture values the
# receiver noise dominates the total SNR). Labelled SYNTHETIC everywhere.
#
# rx-channel-power-min/max-dbm ranges are SYNTHETIC study values (wide, to keep
# graded sensitivity studies out of the hard range violation; range behaviour
# is tested separately). QPSK-32GBd / QAM16-32GBd OSNR requirements are
# SYNTHETIC study values.
SDON_LAB_TRX = {
    "type_variety": "sdon-lab-trx",
    "frequency": {"min": 191325000000000.0, "max": 196100000000000.0},
    "mode": [
        {
            "format": "QPSK-32GBd",
            "baud_rate": 32000000000.0,
            "OSNR": 11.0,
            "bit_rate": 64000000000.0,
            "roll_off": 0.15,
            "tx_osnr": 40,
            "min_spacing": 37500000000.0,
            "cost": 1,
        },
        {
            "format": "QPSK-32GBd-RX",
            "baud_rate": 32000000000.0,
            "OSNR": 11.0,
            "bit_rate": 64000000000.0,
            "roll_off": 0.15,
            "tx_osnr": 40,
            "min_spacing": 37500000000.0,
            "cost": 1,
            "rx-channel-power-min-dbm": -35.0,
            "rx-channel-power-max-dbm": 5.0,
            "detailed_rx": {
                "BER-threshold": 0.068,
                "rx-ref-channel-power-dbm": -10.0,
                "k1": 0.5,
                "k2": 0.5,
                "snr_prx_db_0.1nm": 70,
                "snr_trx_db_0.1nm": 10,
            },
        },
        {
            "format": "QPSK-32GBd-RX-HS",
            "baud_rate": 32000000000.0,
            "OSNR": 11.0,
            "bit_rate": 64000000000.0,
            "roll_off": 0.15,
            "tx_osnr": 40,
            "min_spacing": 37500000000.0,
            "cost": 1,
            "rx-channel-power-min-dbm": -35.0,
            "rx-channel-power-max-dbm": 5.0,
            "detailed_rx": {
                "BER-threshold": 0.068,
                "rx-ref-channel-power-dbm": -10.0,
                "k1": 0.5,
                "k2": 0.5,
                "snr_prx_db_0.1nm": 76,
                "snr_trx_db_0.1nm": 30,
            },
        },
        {
            "format": "QAM16-32GBd",
            "baud_rate": 32000000000.0,
            "OSNR": 16.0,
            "bit_rate": 128000000000.0,
            "roll_off": 0.15,
            "tx_osnr": 40,
            "min_spacing": 37500000000.0,
            "cost": 2,
        },
    ],
}


def main() -> None:
    base_path = example_data_dir() / "eqpt_config.json"
    base = json.loads(base_path.read_text())
    trx = [t for t in base["Transceiver"] if t["type_variety"] != "sdon-lab-trx"]
    base["Transceiver"] = trx + [SDON_LAB_TRX]
    out = HERE / "eqpt_config_spike.json"
    out.write_text(json.dumps(base, indent=2) + "\n")
    print(f"wrote {out} (base: {base_path})")


if __name__ == "__main__":
    main()
