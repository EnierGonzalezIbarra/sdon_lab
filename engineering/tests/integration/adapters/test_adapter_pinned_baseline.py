"""Pinned-baseline regression tests for the simulator adapters (gate G6).

TASK-LE-006 forbids editing the protected model/topology files. These tests
re-hash every file listed in ``engineering/evidence/implementation/
baseline-hashes.txt`` and assert the recorded baseline values — proving the
adapters (and their tests) never modified the pinned set.

Also checks the MANIFEST's own internal consistency: it declares the
eqpt_config sha256, which must equal the actual file hash (the capability
evidence cross-checks both).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from optical_engineering.adapters.gnpy import (
    EQPT_CONFIG_PATH,
    MANIFEST_PATH,
    REFERENCE_TOPOLOGY_PATH,
    load_pinned_model_set,
)
from optical_engineering.provenance import sha256_file

REPO_ROOT = Path(__file__).resolve().parents[4]
BASELINE_HASHES_PATH = (
    REPO_ROOT / "engineering" / "evidence" / "implementation" / "baseline-hashes.txt"
)

#: The three hashes frozen at baseline-capture time (also recorded in
#: baseline-hashes.txt; asserted here explicitly so a regenerated baseline
#: file cannot silently bless a changed protected file).
FROZEN_BASELINE = {
    "models/gnpy/MANIFEST.json": "a87cadede0ae6ad4a6af86a7731ad1535792b451d092144079ced619db45af63",
    "models/gnpy/eqpt_config.json": "7b2b6ee29b70c9820905becd732440d2a69fd3f0788775e31c6a34c01ff8d217",
    "topology/reference-diamond.yaml": "f639873f8662c982c07ea357632845e7585e09a69015f4e4f972dd4b5a9fdfae",
}


def _parse_baseline_hashes() -> dict[str, str]:
    hashes: dict[str, str] = {}
    for line in BASELINE_HASHES_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        digest, relpath = line.split(None, 1)
        hashes[relpath.strip()] = digest.strip()
    return hashes


def test_baseline_hash_file_exists_and_is_nontrivial():
    assert BASELINE_HASHES_PATH.is_file()
    hashes = _parse_baseline_hashes()
    assert len(hashes) >= 10, "baseline hash file looks truncated"


@pytest.mark.parametrize("relpath,expected", sorted(FROZEN_BASELINE.items()))
def test_protected_files_match_frozen_baseline(relpath, expected):
    path = REPO_ROOT / relpath
    assert path.is_file(), f"protected file missing: {relpath}"
    assert sha256_file(path) == expected, (
        f"PROTECTED FILE CHANGED: {relpath} — TASK-LE-006 forbids editing "
        f"the pinned model set / canonical topology"
    )


#: Paths in scope for the TASK-LE-006 baseline guarantee (the pinned model
#: set + canonical topology + their generated artifacts). Other baseline-listed
#: files (scripts/, qot/, ...) are owned by other tasks; drift there is a
#: workspace fact to report, not an A4 regression.
A4_PROTECTED_PREFIXES = ("models/gnpy/", "topology/")


def test_baseline_listed_protected_files_still_match():
    hashes = _parse_baseline_hashes()
    in_scope = {
        relpath: expected
        for relpath, expected in hashes.items()
        if relpath.startswith(A4_PROTECTED_PREFIXES)
    }
    assert in_scope, "baseline file lists no in-scope protected files"
    changed = []
    for relpath, expected in in_scope.items():
        path = REPO_ROOT / relpath
        if not path.is_file():
            changed.append(f"{relpath}: MISSING")
        elif sha256_file(path) != expected:
            changed.append(f"{relpath}: hash changed")
    assert not changed, (
        f"A4-protected baseline drift detected: {changed} — TASK-LE-006 "
        f"forbids editing the pinned model set / topology"
    )


def test_manifest_internally_pins_eqpt_config_sha256():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    declared = {
        entry["path"]: entry["sha256"]
        for entry in manifest["files"]
        if isinstance(entry, dict) and "path" in entry and "sha256" in entry
    }
    assert "models/gnpy/eqpt_config.json" in declared
    actual = sha256_file(EQPT_CONFIG_PATH)
    assert actual == declared["models/gnpy/eqpt_config.json"], (
        "eqpt_config.json does not match the sha256 declared by MANIFEST.json "
        "— the pinned set is internally inconsistent"
    )


def test_adapter_evidence_hashes_equal_baseline():
    pinned = load_pinned_model_set()
    assert pinned.manifest_sha256 == FROZEN_BASELINE["models/gnpy/MANIFEST.json"]
    assert pinned.eqpt_sha256 == FROZEN_BASELINE["models/gnpy/eqpt_config.json"]
    assert (
        pinned.reference_topology_sha256
        == FROZEN_BASELINE["topology/reference-diamond.yaml"]
    )


def test_manifest_gnpy_pin_matches_contract():
    pinned = load_pinned_model_set()
    gnpy_block = pinned.manifest.get("gnpy", {})
    assert gnpy_block.get("version") == "3.0.1"
    assert gnpy_block.get("git_tag") == "v3.0.1"
    assert str(gnpy_block.get("commit", "")).startswith("fd32bf5")
