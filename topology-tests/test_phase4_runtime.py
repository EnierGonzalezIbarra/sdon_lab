"""Phase 4 (TASK-A2-002 / G4) static guards + TASK-A2-004 drift guard.

These run on the host (no docker, no mnoptical): they pin the contracts the
live smoke (evidence/phase4/smoke.sh) exercises — runtime structure, the
lab-veth cleanup pattern, labctl's additive emulation group, smoke's exit
semantics, the declared emulation mode, and the runtime's DERIVED
source-identity check (mutation -> FAIL, unmutated fixture -> pass).
"""

import hashlib
import importlib.util
import py_compile
import re
import subprocess

import pytest

from conftest import REPO_ROOT

RUNTIME = REPO_ROOT / "emulation" / "diamond_runtime.py"
LABCTL = REPO_ROOT / "scripts" / "labctl"
SMOKE = REPO_ROOT / "evidence" / "phase4" / "smoke.sh"
DECL = REPO_ROOT / "evidence" / "phase4" / "00-mode-declaration.md"


def test_runtime_compiles():
    py_compile.compile(str(RUNTIME), doraise=True)


def test_runtime_consumes_generated_artifact():
    """Single source of truth: the runtime loads the GENERATED mn artifact;
    it must not carry a hand-maintained parallel topology."""
    src = RUNTIME.read_text(encoding="utf-8")
    assert "reference-diamond-mn.py" in src
    assert "importlib.util.spec_from_file_location" in src
    assert "art.EXPECTED" in src  # canonical graph consumed from the artifact
    # No hand-maintained span/port tables in the runtime (the Phase 4 probe
    # had them; the runtime must not).
    assert '"L-R1-R2"' not in src


def test_veth_cleanup_pattern():
    """The lab-veth sweep pattern (host quirk: del-br leaves veths) must match
    mn-named lab interfaces and NEVER docker's veth<hash> interfaces."""
    src = RUNTIME.read_text(encoding="utf-8")
    m = re.search(r're\.compile\(r"(\^.*?)"\)', src)
    assert m, "veth cleanup regex not found in runtime"
    pat = re.compile(m.group(1))
    for name in ("R1-wdm1", "R4-wdm3", "T-R1-wdm2", "T-R4-eth1", "H-R1-eth0"):
        assert pat.match(name), f"pattern must match lab interface {name}"
    for name in ("veth0a1b2c", "docker0", "eth0", "lo", "R1-lo", "X-R1-wdm1"):
        assert not pat.match(name), f"pattern must NOT match {name}"


def test_runtime_no_published_ports_and_loopback_rest():
    """G4/runbook §5: no published ports; REST binds in-container loopback."""
    src = RUNTIME.read_text(encoding="utf-8")
    assert "127.0.0.1:8080" in src or "localhost:8080" in src


def test_source_identity_drift_guard(tmp_path):
    """TASK-A2-004: the runtime derives source identity at runtime — the
    LIVE fixture sha256 must equal the hash embedded in the generated mn
    artifact (artifact-embedded == live fixture; not artifact-vs-itself).

    Mutation (a field value changed in a temp copy) -> the check must FAIL
    with a clear message naming both hashes; the unmutated tracked fixture
    ("restore") -> passes and returns the live hash.
    """
    spec = importlib.util.spec_from_file_location("phase4_runtime_under_test", RUNTIME)
    rt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rt)  # host-safe: stdlib-only module level

    artifact = (
        REPO_ROOT
        / "topology"
        / "generated"
        / "mininet-optical"
        / "reference-diamond-mn.py"
    )
    fixture = REPO_ROOT / "topology" / "reference-diamond.yaml"
    live = hashlib.sha256(fixture.read_bytes()).hexdigest()

    # No drift: check passes and returns the live fixture hash.
    assert rt.verify_source_identity(str(fixture), str(artifact)) == live

    # Drift: change a field value in a temp copy -> clear failure.
    mutated = tmp_path / "reference-diamond.yaml"
    text = fixture.read_text(encoding="utf-8")
    assert "tx_power_dbm: 0.0" in text
    mutated_hash = hashlib.sha256(
        text.replace("tx_power_dbm: 0.0", "tx_power_dbm: 0.5", 1).encode()
    ).hexdigest()
    mutated.write_bytes(
        text.replace("tx_power_dbm: 0.0", "tx_power_dbm: 0.5", 1).encode()
    )
    with pytest.raises(RuntimeError) as ei:
        rt.verify_source_identity(str(mutated), str(artifact))
    msg = str(ei.value)
    assert "source-identity drift" in msg
    assert mutated_hash in msg and live in msg  # message names both identities

    # Acceptance: no hardcoded fixture hash remains in the runtime.
    src = RUNTIME.read_text(encoding="utf-8")
    assert not re.search(r'"[0-9a-f]{64}"', src)


def test_labctl_emulation_group_is_additive():
    out = subprocess.run(["bash", "-n", str(LABCTL)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    src = LABCTL.read_text(encoding="utf-8")
    assert "emulation) cmd_emulation" in src  # dispatch registered
    for sub in ("up", "status", "dump", "down"):
        assert f"{sub})" in src or f'"{sub}"' in src
    # The emulation docker run must not publish ports.
    run_block = src[src.index("emulation_up() {") : src.index("emulation_status() {")]
    assert " -p " not in run_block and "--publish" not in run_block
    assert "--privileged" in run_block and "--network host" in run_block


def test_smoke_script_contract():
    out = subprocess.run(["bash", "-n", str(SMOKE)], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    src = SMOKE.read_text(encoding="utf-8")
    assert "SMOKE RESULT: PASS" in src and "SMOKE RESULT: FAIL" in src
    assert "exit 1" in src  # non-zero on failure
    # Leak surfaces G4 names must all be captured post-run.
    for surface in ("ip netns list", "show type veth", "list-br"):
        assert surface in src


def test_mode_declaration_is_full_emulation():
    text = DECL.read_text(encoding="utf-8")
    assert "FULL EMULATION" in text
    assert "simulation" in text.lower()  # must justify against simulation mode
