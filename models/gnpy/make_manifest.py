#!/usr/bin/env python3
"""Generate models/gnpy/MANIFEST.json — SHA-256 manifest of the production model set.

TASK-A4-002 (plan 6.1: "All files must be versioned and hashed per run").

The manifest:
  - hashes every model-set file in this directory (except itself);
  - records the pinned external references (GNPy pin, bundled baseline, canonical
    topology fixture + generated artifacts) and VERIFIES the on-disk ones at
    generation time — a mismatch is a hard error, never a silent re-pin;
  - is deterministic (no timestamps): same inputs -> byte-identical manifest.

Run:  .venv/bin/python models/gnpy/make_manifest.py
"""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]

GNPY_PIN = {
    "version": "3.0.1",
    "git_tag": "v3.0.1",
    "commit": "fd32bf544310ac76172224bf2c2054a7d4e6d87a",
    "wheel_sha256": "c091907db2cd44787684c1ddcf6d9dcd53e25fb1b4cdba51041cf2a1f9345b49",
    "source": "docs/decisions/ADR-002-gnpy-integration.md section 2; qot/requirements.lock.txt",
}

# Recorded hashes that MUST match the files on disk at generation time.
# (evidence/spikes/gnpy-v3/inputs/SHA256SUMS.txt + topology provenance sidecar
# + ADR-002 are the citation chain.)
EXPECTED = {
    "topology/reference-diamond.yaml": "f639873f8662c982c07ea357632845e7585e09a69015f4e4f972dd4b5a9fdfae",
    "topology/generated/gnpy/reference-diamond.network.json": "29a0edd42363338fdbc4c40855f3a2b63d2478078eede7b45b52267e677e0278",
    "topology/generated/gnpy/reference-diamond.network.provenance.json": "ff28be2cc2f3340fed6186c4e3dd567f19af1d0c5080393389cb08b73c0038a0",
    "models/gnpy/eqpt_config_spike.json": "df18f400bc4b8d0d1faf2de097d274208df5118b78a2ca7dbcfaa3d6ae7f4eb4",
}

# Local model-set files: role + origin for the manifest.
FILES = {
    "eqpt_config.json": (
        "production equipment model (sdon-lab-trx mode set)",
        "generated: make_eqpt.py (pinned GNPy 3.0.1 baseline verbatim + labelled project transceiver)",
    ),
    "make_eqpt.py": ("deterministic eqpt generator", "project-owned (TASK-A4-002)"),
    "service_templates.json": (
        "R1->R4 primary + alternative-route request templates (plan 6.3 format)",
        "project-owned; cites fixture + generated-artifact hashes",
    ),
    "spectrum_definitions.json": (
        "fixed-grid spectrum definitions (cites the fixture)",
        "project-owned reference; fixture is source of truth",
    ),
    "simulation_parameters.md": (
        "simulation parameter default-vs-override table (plan 6.1)",
        "project-owned (TASK-A4-002)",
    ),
    "README.md": (
        "model-set documentation incl. mode provenance declarations",
        "project-owned",
    ),
    "make_manifest.py": ("this generator", "project-owned (TASK-A4-002)"),
    "eqpt_config_spike.json": (
        "HISTORICAL spike eqpt (cited by topology fixture provenance)",
        "TASK-A4-001; do not modify",
    ),
    "make_eqpt_spike.py": ("HISTORICAL spike generator", "TASK-A4-001; do not modify"),
    "service_spike.json": (
        "HISTORICAL spike GNPy service sheet (CLI cross-check)",
        "TASK-A4-001; do not modify",
    ),
}

# Upstream-cited artifacts NOT vendored (cite + hash only, plan 3.3).
CITED_UPSTREAM = {
    "artifact": "tests/data/trx/eqpt_config_with_detailed_rx.json",
    "source": "GNPy v3.0.1 release test fixture (tag v3.0.1, commit fd32bf544310ac76172224bf2c2054a7d4e6d87a)",
    "role": "verbatim source of the detailed_rx constants in QPSK-32GBd-RX (k1, k2, BER-threshold, snr refs, rx-ref-channel-power-dbm); see models/gnpy/README.md",
    "not_vendored": True,
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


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


def main() -> None:
    # 1. Verify pinned on-disk references (hard error on drift).
    for rel, expected in sorted(EXPECTED.items()):
        actual = sha256_file(REPO / rel)
        if actual != expected:
            raise SystemExit(
                f"PIN MISMATCH: {rel}\n  expected {expected}\n  actual   {actual}\n"
                "Refusing to write a manifest over drifted inputs."
            )

    # 2. Verify the bundled baseline eqpt matches the recorded spike hash.
    base = example_data_dir() / "eqpt_config.json"
    base_sha = sha256_file(base)
    if base_sha != "fba37c8cf1f70347934d6404767fadeba6ee8bff4fe4bf15b60f52c3c76e5734":
        raise SystemExit(
            f"PIN MISMATCH: bundled GNPy eqpt_config.json\n  expected fba37c8c...\n  actual   {base_sha}"
        )

    # 3. Hash the local model-set files.
    files = []
    for name in sorted(FILES):
        role, origin = FILES[name]
        files.append(
            {
                "path": f"models/gnpy/{name}",
                "sha256": sha256_file(HERE / name),
                "role": role,
                "origin": origin,
            }
        )

    manifest = {
        "manifest_version": 1,
        "model_set": "SDON-lab production GNPy QoT model set (plan 6.1, TASK-A4-002)",
        "gnpy": GNPY_PIN,
        "files": files,
        "references": [
            {
                "path": rel,
                "sha256": expected,
                "role": role,
            }
            for rel, expected, role in [
                (
                    "topology/reference-diamond.yaml",
                    EXPECTED["topology/reference-diamond.yaml"],
                    "canonical topology fixture (source of truth for spectrum grid + structure)",
                ),
                (
                    "topology/generated/gnpy/reference-diamond.network.json",
                    EXPECTED["topology/generated/gnpy/reference-diamond.network.json"],
                    "GNPy topology artifact the worker loads (referenced, never duplicated)",
                ),
                (
                    "topology/generated/gnpy/reference-diamond.network.provenance.json",
                    EXPECTED[
                        "topology/generated/gnpy/reference-diamond.network.provenance.json"
                    ],
                    "provenance sidecar of the generated artifact",
                ),
                (
                    "models/gnpy/eqpt_config_spike.json",
                    EXPECTED["models/gnpy/eqpt_config_spike.json"],
                    "historical spike eqpt (hash cited by the fixture provenance records)",
                ),
                (
                    "<gnpy install>/example-data/eqpt_config.json",
                    base_sha,
                    "pinned GNPy 3.0.1 bundled example eqpt (baseline of eqpt_config.json; also in evidence/spikes/gnpy-v3/inputs/SHA256SUMS.txt as fba37c8c...)",
                ),
            ]
        ],
        "cited_upstream_not_vendored": CITED_UPSTREAM,
        "transceiver_modes": [
            {
                "trx_type": "sdon-lab-trx",
                "mode": "QPSK-32GBd",
                "detailed_rx": None,
                "provenance": "OSNR-only; OSNR requirement SYNTHETIC",
            },
            {
                "trx_type": "sdon-lab-trx",
                "mode": "QPSK-32GBd-RX",
                "detailed_rx": "cited",
                "provenance": "detailed_rx verbatim pinned v3.0.1 release test fixture (see cited_upstream_not_vendored)",
            },
            {
                "trx_type": "sdon-lab-trx",
                "mode": "QPSK-32GBd-RX-HS",
                "detailed_rx": "synthetic",
                "provenance": "cited k1/k2/threshold + SYNTHETIC raised snr refs (sensitivity study)",
            },
            {
                "trx_type": "sdon-lab-trx",
                "mode": "QAM16-32GBd",
                "detailed_rx": None,
                "provenance": "OSNR-only; OSNR requirement SYNTHETIC",
            },
            {
                "trx_type": "sdon-lab-trx",
                "mode": "QAM16-32GBd-RX",
                "detailed_rx": "synthetic",
                "provenance": "SYNTHETIC higher-order profile (no cited 16-QAM profile in pinned baseline; plan 3.3/6.2 labelling)",
            },
        ],
        "caveats": [
            "rx-ref-channel-power-dbm is documented-but-unconsumed in GNPy 3.0.1 (ADR-002 5.1); carried for schema completeness only.",
            "BER-threshold 0.068 is the pinned release test fixture value (assumed test threshold per plan 3.3), not a vendor FEC code.",
        ],
    }

    out = HERE / "MANIFEST.json"
    out.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"wrote {out}")
    print(f"  files hashed: {len(files)}; references verified: {len(EXPECTED) + 1}")


if __name__ == "__main__":
    main()
