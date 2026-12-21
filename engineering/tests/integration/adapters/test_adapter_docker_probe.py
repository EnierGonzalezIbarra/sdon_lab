"""Optional Docker probe for the simulator images (TASK-LE-006 gate G6).

These tests are OPTIONAL: they skip with a precise environment reason when
Docker or a pinned image is absent (the package must import and the offline
suite must pass on a simulator-free host). They NEVER run a simulation —
TASK-LE-006 delivers capability adapters only, and every delivered mapping
is denied (``require_mapping`` raises ``CapabilityDenied``), so there is no
sanctioned execution path to exercise.

What they DO verify, when the environment is present:

1. the gnpy image's RUNTIME version matches the contract pin 3.0.1 (the
   capability evidence is MANIFEST-driven; a runtime mismatch would be a
   material finding, never coerced);
2. the emulator image imports mnoptical/mininet, and its runtime version
   metadata is honestly NOT the git pin (the pin lives in .env.example /
   the contract — the adapter records that as the pin source, never a
   runtime-derived version).
"""

from __future__ import annotations

import shutil
import subprocess

import pytest

GNPY_IMAGE = "sdon-lab/gnpy:local"
EMULATOR_IMAGE = "sdon-lab/optical-emulator:local"
GNPY_PIN = "3.0.1"


def _image_present(image: str) -> bool:
    result = subprocess.run(
        ["docker", "image", "inspect", image],
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result.returncode == 0


def _run_in_image(image: str, code: str) -> str:
    result = subprocess.run(
        ["docker", "run", "--rm", image, "python3", "-c", code],
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, (
        f"probe failed in {image}:\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )
    return result.stdout


@pytest.fixture(scope="module")
def docker_env():
    """Skip gate: precise reasons, never a silent pass."""
    if shutil.which("docker") is None:
        pytest.skip(
            "docker CLI not installed on this host — optional simulator probe "
            "blocked (environment reason, not a test pass)"
        )
    try:
        result = subprocess.run(
            ["docker", "info"], capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        pytest.skip(f"docker daemon unreachable ({exc!r}) — probe blocked")
    if result.returncode != 0:
        pytest.skip(
            "docker daemon not running — optional simulator probe blocked "
            "(environment reason, not a test pass)"
        )


def test_gnpy_image_runtime_matches_contract_pin(docker_env):
    if not _image_present(GNPY_IMAGE):
        pytest.skip(
            f"image {GNPY_IMAGE} not present on this host — gnpy runtime probe "
            "blocked (environment reason; the capability evidence is "
            "MANIFEST-driven and does not require the image)"
        )
    stdout = _run_in_image(
        GNPY_IMAGE,
        "from importlib.metadata import version; print('PROBE:' + version('gnpy'))",
    )
    observed = next(
        (
            line.split(":", 1)[1]
            for line in stdout.splitlines()
            if line.startswith("PROBE:")
        ),
        None,
    )
    assert observed is not None, f"could not read gnpy version from {GNPY_IMAGE}"
    assert observed == GNPY_PIN, (
        f"runtime/image mismatch: {GNPY_IMAGE} reports gnpy {observed!r} but the "
        f"contract pin is {GNPY_PIN!r} — material finding, never coerced; the "
        f"capability evidence stays MANIFEST-driven (models/gnpy/MANIFEST.json)"
    )


def test_emulator_image_importable_and_pin_not_runtime_derivable(docker_env):
    if not _image_present(EMULATOR_IMAGE):
        pytest.skip(
            f"image {EMULATOR_IMAGE} not present on this host — emulator probe "
            "blocked (environment reason)"
        )
    stdout = _run_in_image(
        EMULATOR_IMAGE,
        "import mnoptical, mininet  # noqa: F401\n"
        "import importlib.metadata as md\n"
        "try:\n"
        "    print('PROBE-VERSION:' + md.version('mininet_optical'))\n"
        "except md.PackageNotFoundError:\n"
        "    print('PROBE-VERSION:UNRESOLVED')\n",
    )
    version_line = next(
        line for line in stdout.splitlines() if line.startswith("PROBE-VERSION:")
    )
    runtime_version = version_line.split(":", 1)[1]
    # Honest finding: the emulator's runtime metadata does NOT encode the git
    # pin 7ba048f (git-installed, version 0.0.0). The adapter's pin source is
    # therefore .env.example MININET_OPTICAL_COMMIT + the contract — never a
    # runtime-derived version. (Asserted, not assumed.)
    assert runtime_version != "7ba048f", (
        "unexpected: runtime metadata now encodes the git pin — the adapter's "
        "pin-source note should be revisited (A4 handoff)"
    )
    # No simulation was run by this probe (capability-only task).
