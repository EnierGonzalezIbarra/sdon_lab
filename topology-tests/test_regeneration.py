"""Regeneration drift test (G3): regenerating every target from the tracked
fixture must produce BYTE-IDENTICAL artifacts to the tracked ones. If a tracked
artifact was hand-edited (or a generator became non-deterministic), this test
FAILS — that is the drift the gate requires to be caught.
"""

import filecmp
import shutil
import tempfile
from pathlib import Path

from conftest import REPO_ROOT
from canonical import load_topology, validate_topology

from cli import TARGETS, main as cli_main  # noqa: E402  (topology/converters on sys.path via conftest)

TRACKED = {
    "gnpy": REPO_ROOT / "topology" / "generated" / "gnpy",
    "mininet-optical": REPO_ROOT / "topology" / "generated" / "mininet-optical",
    "onos": REPO_ROOT / "topology" / "generated" / "onos",
}


def _regenerate_all(out_root: Path) -> dict[str, list[Path]]:
    doc = load_topology(REPO_ROOT / "topology" / "reference-diamond.yaml")
    errors = validate_topology(doc)
    assert errors == [], f"fixture must be valid before regeneration: {errors}"
    emitted = {}
    for target, (_module, default_rel) in TARGETS.items():
        dest = out_root / target
        import importlib

        module = importlib.import_module(_module)
        emitted[target] = module.generate(
            doc, REPO_ROOT / "topology" / "reference-diamond.yaml", dest
        )
    return emitted


def test_regeneration_is_byte_identical_to_tracked_artifacts():
    with tempfile.TemporaryDirectory() as tmp:
        emitted = _regenerate_all(Path(tmp))
        mismatches = []
        for target, paths in emitted.items():
            for p in paths:
                rel = p.relative_to(Path(tmp))
                tracked = TRACKED[target] / rel.name
                assert tracked.exists(), f"tracked artifact missing: {tracked}"
                if not filecmp.cmp(p, tracked, shallow=False):
                    mismatches.append(str(rel))
        assert not mismatches, (
            f"REGENERATION DRIFT: regenerated artifacts differ from tracked ones: {mismatches}. "
            "Either the fixture changed (regenerate + re-commit) or a tracked artifact was "
            "hand-edited (regenerate it)."
        )


def test_generation_is_deterministic_across_runs():
    """Two fresh generations in different dirs must be byte-identical (no
    timestamps, stable ordering)."""
    with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
        a = _regenerate_all(Path(t1))
        b = _regenerate_all(Path(t2))
        for target in a:
            for pa, pb in zip(a[target], b[target]):
                assert filecmp.cmp(pa, pb, shallow=False), (
                    f"non-deterministic output for {target}"
                )


def test_cli_generate_outside_repo_exits_zero():
    """Regression: `labctl topology generate --out-dir <outside repo>` must
    succeed — the print step used to crash with ValueError on relative_to()
    (A0 review, 2026-12-16)."""
    with tempfile.TemporaryDirectory() as tmp:
        rc = cli_main(
            [
                "generate",
                "--target",
                "onos",
                "--source",
                str(REPO_ROOT / "topology" / "reference-diamond.yaml"),
                "--out-dir",
                tmp,
            ]
        )
        assert rc == 0
        assert (Path(tmp) / "reference-diamond-inventory.json").exists()


def test_stale_artifact_drift_is_detected():
    """Prove the drift test can FAIL: copy tracked artifacts to a temp dir,
    corrupt one, and confirm a byte comparison against a fresh regeneration
    reports it (i.e. the mechanism has teeth)."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        shutil.copytree(TRACKED["onos"], tmp / "onos")
        victim = tmp / "onos" / "reference-diamond-inventory.json"
        victim.write_text(victim.read_text() + "\n// hand edit\n", encoding="utf-8")
        emitted = _regenerate_all(tmp / "fresh")
        fresh = emitted["onos"][0]
        assert not filecmp.cmp(fresh, victim, shallow=False), (
            "corrupted artifact compared equal to fresh output — drift detection broken"
        )
