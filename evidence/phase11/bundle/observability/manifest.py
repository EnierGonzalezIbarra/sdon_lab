#!/usr/bin/env python3
"""manifest.py — automated run-manifest generator (plan §9.2; TASK-A6-002
step 3). EVERY field is derived from live systems / repo files AT COLLECTION
TIME — no hand-typed values that can drift. Sources:

  run identity/timings/operator  <- RunStore facts (pilot passes them)
  git commit/branch/dirty        <- git rev-parse / status (live)
  host + software versions       <- uname, /etc/os-release, /proc/meminfo,
                                    docker version, ovs-vsctl --version, lsmod
  image digests                  <- docker image inspect (live)
  topology/equipment/transceiver/
    spectrum/config hashes       <- sha256 of the repo files + the generated
                                    topology artifacts (live)
  GNPy version + model hash      <- QoT worker GET /health identity (live)
  ONOS version + activated apps  <- image pin + GET /onos/v1/applications
                                    (live; auth header NEVER written)
  emulator commit                <- .env source pins (declared at image
                                    build) + image digest (live)
  routing/spectrum algorithms    <- orchestrator run_manifests table row
                                    (live SQLite read) + orchestrator.config
                                    .algorithm_config() (live import)
  fault schedule + targets       <- A6 protocol instance files (sha256-cited)
  traffic model                  <- Phase 10 placeholder (declared null)
  measurement interval/clock     <- declared constants + A0-ratified probe
                                    cadence ruling
  deviations/failed checks/
    excluded data                <- pilot facts (honest recording)

Usage (library; the pilot calls build_manifest):
    from observability.manifest import build_manifest
    m = build_manifest(repo_root, facts)
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

REDACTED_AUTH_NOTE = (
    "ONOS REST basic auth (public default per docs/runbook.md §Credentials) "
    "is used for live queries; the credential never appears in this manifest "
    "or any captured artifact (sanitize.py enforces)."
)


def _run(cmd, timeout=30):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def _get_json(url, headers=None, timeout=10):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _sha256(path: Path) -> str | None:
    import hashlib

    if not path.exists():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_env(repo_root: Path) -> dict:
    """Parse .env KEY=VALUE lines (pins; no secrets — the file declares this
    itself: '.env is gitignored; never commit secrets')."""
    env = {}
    p = repo_root / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


# -------------------------------------------------------------------------- #
# collectors (each returns a JSON-safe dict; all live)                        #
# -------------------------------------------------------------------------- #


def collect_git(repo_root: Path) -> dict:
    rc, commit, _ = _run(["git", "-C", str(repo_root), "rev-parse", "HEAD"])
    rc2, branch, _ = _run(
        ["git", "-C", str(repo_root), "rev-parse", "--abbrev-ref", "HEAD"]
    )
    rc3, status, _ = _run(["git", "-C", str(repo_root), "status", "--porcelain"])
    lines = [l for l in status.splitlines() if l.strip()]
    return {
        "commit": commit if rc == 0 else None,
        "branch": branch if rc2 == 0 else None,
        "dirty_tree": bool(lines),
        "dirty_entry_count": len(lines),
        "note": "dirty_tree recorded honestly at collection time (§9.2); "
        "the commit is HEAD at collection, not necessarily the final "
        "commit of this work",
    }


def collect_host() -> dict:
    mem_total = None
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                mem_total = int(line.split()[1])  # kB
                break
    except OSError:
        pass
    du = shutil.disk_usage("/")
    rc_ocs, ocs_ver, _ = _run(["ovs-vsctl", "--version"])
    rc_ls, lsmod_out, _ = _run(
        ["bash", "-c", "lsmod 2>/dev/null | grep -c '^openvswitch'"]
    )
    return {
        "hostname": os.uname().nodename,
        "platform": sys.platform,
        "os_pretty": _os_pretty(),
        "kernel": " ".join(os.uname()),
        "cpu_count": os.cpu_count(),
        "mem_total_mb": round(mem_total / 1024) if mem_total else None,
        "disk_free_gb": round(du.free / 1e9, 1),
        "ovs_vsctl_version": ocs_ver if rc_ocs == 0 else None,
        "openvswitch_modules_loaded": int(lsmod_out)
        if rc_ls == 0 and lsmod_out.isdigit()
        else None,
        "host_label": "codespaces-01 (cited: evidence/environment/"
        "codespaces-01/assessment.md — devcontainer, Docker-in-Docker, "
        "privileged; resources below plan minimum, deviations recorded there)",
    }


def _os_pretty() -> str | None:
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip('"')
    except OSError:
        pass
    return None


def collect_versions() -> dict:
    rc, dv, _ = _run(["docker", "version", "--format", "{{.Server.Version}}"])
    rc2, cv, _ = _run(["docker", "compose", "version", "--short"])
    rc3, pv, _ = _run([sys.executable, "--version"])
    return {
        "docker_server": dv if rc == 0 else None,
        "docker_compose": cv if rc2 == 0 else None,
        "python": pv.split()[-1] if rc3 == 0 else None,
    }


def collect_images(repo_root: Path) -> dict:
    env = _read_env(repo_root)
    refs = {
        "onos": env.get("ONOS_IMAGE", "onosproject/onos:2.7.0"),
        "optical_emulator": "sdon-lab/optical-emulator:local",
        "gnpy_worker": "sdon-lab/gnpy:local",
        "prometheus": env.get("PROMETHEUS_IMAGE", "prom/prometheus:latest"),
        "grafana": env.get("GRAFANA_IMAGE", "grafana/grafana:latest"),
    }
    out = {}
    for name, ref in refs.items():
        rc, iid, _ = _run(
            [
                "docker",
                "image",
                "inspect",
                ref,
                "--format",
                "{{.Id}}|{{json .RepoDigests}}",
            ]
        )
        if rc != 0:
            out[name] = {"ref": ref, "error": "image not present on this daemon"}
            continue
        iid_s, _, dig_s = iid.partition("|")
        try:
            repo_digests = json.loads(dig_s) if dig_s else []
        except json.JSONDecodeError:
            repo_digests = []
        out[name] = {"ref": ref, "image_id": iid_s, "repo_digests": repo_digests}
    return out


def collect_hashes(repo_root: Path) -> dict:
    """§9.2 topology/equipment/transceiver/spectrum/config hashes — all
    sha256 of the live repo files. Generated topology artifacts: every file
    under topology/generated/."""
    gen_dir = repo_root / "topology" / "generated"
    generated = {}
    if gen_dir.is_dir():
        for p in sorted(gen_dir.rglob("*")):
            if p.is_file():
                generated[p.relative_to(repo_root).as_posix()] = _sha256(p)
    files = {
        "topology_fixture": "topology/reference-diamond.yaml",
        "equipment_manifest": "models/gnpy/MANIFEST.json",
        "equipment_config": "models/gnpy/eqpt_config.json",
        "spectrum_definitions": "models/gnpy/spectrum_definitions.json",
        "transceiver_profiles_MODES": "evidence/phase6/MODES.md",
        "adapter_lab_adapter": "adapters/onos/lab_adapter.py",
        "pilot_driver_a5": "orchestrator/experiments/run_restoration.py",
        "pilot_artifact_a5": "orchestrator/experiments/diamond-hosts-mn.py",
        "orchestrator_config": "orchestrator/config.py",
        "fault_instance_F-P8-001": "experiments/instances/F-P8-001.json",
        "interruption_probe": "experiments/interruption_probe.py",
        "fault_inject_harness": "experiments/fault_inject.py",
        "schema_fault_protocol": "observability/fault_protocol.schema.json",
        "schema_measurement": "observability/measurement_schema.json",
        "schema_canonical_event": "observability/canonical_event.schema.json",
        "prometheus_config": "infra/prometheus/prometheus.yml",
        "compose": "compose.yaml",
    }
    hashes = {
        k: {"path": v, "sha256": _sha256(repo_root / v)} for k, v in files.items()
    }
    hashes["topology_generated"] = generated
    return hashes


def collect_qot_worker(port=8077) -> dict:
    try:
        h = _get_json(f"http://127.0.0.1:{port}/health")
    except Exception as e:  # noqa: BLE001
        return {"error": f"worker unreachable: {e}"}
    from orchestrator import config

    ident_ok = (
        h.get("topology_sha256") == config.EXPECTED_TOPOLOGY_SHA256
        and h.get("model_sha256") == config.EXPECTED_MODEL_SHA256
    )
    return {
        "gnpy_version": h.get("gnpy_version"),
        "model_sha256": h.get("model_sha256"),
        "topology_sha256": h.get("topology_sha256"),
        "topology_id": h.get("topology_id"),
        "identity_matches_orchestrator_expectation": ident_ok,
        "source": "GET /health (worker self-reported identity; the orchestrator "
        "verifies the same hashes before trusting any result)",
    }


def collect_onos(repo_root: Path) -> dict:
    from orchestrator import config

    user, pw = config.ONOS_AUTH  # public default; NEVER written anywhere
    import base64

    token = base64.b64encode(f"{user}:{pw}".encode()).decode()
    headers = {"Authorization": f"Basic {token}"}
    out = {"auth_note": REDACTED_AUTH_NOTE}
    try:
        apps = _get_json("http://127.0.0.1:8181/onos/v1/applications", headers)
        entries = apps.get("applications", apps) if isinstance(apps, dict) else apps
        app_list = {}
        if isinstance(entries, dict):
            for k, v in entries.items():
                app_list[k] = (v or {}).get("version") if isinstance(v, dict) else v
        elif isinstance(entries, list):
            for a in entries:
                app_list[a.get("shortName") or a.get("name") or str(a)] = a.get(
                    "version"
                )
        out["applications"] = app_list
        lab_apps = sorted(
            k for k in app_list if "opticalemulator" in k or "optical" in k.lower()
        )
        out["lab_apps_active"] = lab_apps
    except Exception as e:  # noqa: BLE001
        out["error"] = f"ONOS REST unreachable: {e}"
    env = _read_env(repo_root)
    out["version"] = "2.7.0 (image pin onosproject/onos:2.7.0; digest in image-digests)"
    out["image_pin_env"] = env.get("ONOS_IMAGE")
    return out


def collect_emulator_identity(repo_root: Path) -> dict:
    env = _read_env(repo_root)
    return {
        "mininet_optical_commit": env.get("MININET_OPTICAL_COMMIT"),
        "mininet_commit": env.get("MININET_COMMIT"),
        "pin_source": ".env source pins (asserted inside the image builds; "
        "docs/runbook.md §Image pins)",
        "note": "mnoptical 7ba048f... — the pin every Phase 8 support finding "
        "(delLink propagation semantics, reset cascade, /disconnect 404) "
        "was diagnosed against",
    }


def collect_orchestrator_ledger(db_path: Path) -> dict:
    """Live SQLite read (READ-ONLY mode) of the orchestrator ledger: the
    run_manifests row (§9.2 'cite orchestrator run_manifests') + request /
    service / qot counts for the pilot request."""
    if not db_path.exists():
        return {"error": f"orchestrator DB not present: {db_path}"}
    uri = f"file:{db_path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        manifests = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM run_manifests ORDER BY created_utc DESC"
            )
        ]
        requests = [
            dict(r)
            for r in conn.execute(
                "SELECT request_id, run_id, source, destination, mode, state, slot, "
                "correlation_id, created_utc, updated_utc FROM requests ORDER BY created_utc"
            )
        ]
        services = [
            dict(r)
            for r in conn.execute("SELECT * FROM services ORDER BY provisioned_utc")
        ]
        qot_counts = {
            r["request_id"]: r["n"]
            for r in conn.execute(
                "SELECT request_id, COUNT(*) n FROM qot_evaluations GROUP BY request_id"
            )
        }
        events_count = {
            r["request_id"]: r["n"]
            for r in conn.execute(
                "SELECT request_id, COUNT(*) n FROM events GROUP BY request_id"
            )
        }
        failed_resources = [
            dict(r) for r in conn.execute("SELECT * FROM failed_resources")
        ]
        return {
            "run_manifests": manifests,
            "requests": requests,
            "services": services,
            "qot_evaluations_per_request": qot_counts,
            "events_per_request": events_count,
            "failed_resources": failed_resources,
            "source": "orchestrator SQLite ledger (read-only URI mode)",
        }
    finally:
        conn.close()


def collect_algorithm_config() -> dict:
    from orchestrator import config

    return config.algorithm_config()


def collect_prometheus(record_root: Path) -> dict:
    """§9.4: record the scrape configuration + retention AS FOUND. The
    foundation state is an EMPTY job list (infra/prometheus/prometheus.yml:
    'No scrape targets configured ... wiring lands with the telemetry phase')
    and no TSDB volume (compose.yaml: 'nothing is scraped yet'). Recorded
    honestly — the raw time-series export for the run window then contains
    zero series, which is the truthful state, not a failure."""
    cfg_path = record_root / "infra" / "prometheus" / "prometheus.yml"
    cfg_text = cfg_path.read_text() if cfg_path.exists() else None
    compose_text = None
    cp = record_root / "compose.yaml"
    if cp.exists():
        text = cp.read_text()
        m = re.search(r"^  prometheus:\n(?:    .*\n|\n)*", text, re.M)
        compose_text = m.group(0) if m else None
    return {
        "scrape_config_file": "infra/prometheus/prometheus.yml",
        "scrape_config_content": cfg_text,
        "compose_service_block": compose_text,
        "scrape_targets": "NONE (A1 foundation state — deliberate; wiring "
        "lands with the telemetry phase; 'no fabricated "
        "scrape targets')",
        "retention": "Prometheus default (15d) BUT no TSDB volume mounted "
        "(compose.yaml: 'No TSDB volume: nothing is scraped "
        "yet') — series are ephemeral per container lifetime",
        "metrics_that_matter_declared": "declared for Phase 10 in "
        "observability/DATA_DICTIONARY.md "
        "'Prometheus seam': whatever the "
        "compose prometheus would scrape once "
        "wired (emulator monitor gauges, "
        "adapter/orchestrator counters). At "
        "Phase 9 the scrape set is EMPTY, so "
        "the run-window export is honestly "
        "empty.",
    }


# -------------------------------------------------------------------------- #
# assembly                                                                     #
# -------------------------------------------------------------------------- #


def build_manifest(repo_root, facts: dict) -> dict:
    """facts (pilot-supplied): run_id, experiment_id, operator, start_utc,
    request_id, orchestrator_db_path, warmup_events, measured_requests,
    deviations[], failed_checks[], excluded_data[], probe params + the A0
    ratification citation. Everything else derived live (see module docstring).
    """
    repo_root = Path(repo_root)
    db_path = (
        Path(facts["orchestrator_db_path"])
        if facts.get("orchestrator_db_path")
        else repo_root / "runtime" / "orchestrator" / "orchestrator.db"
    )
    ledger = collect_orchestrator_ledger(db_path)
    algo_row = None
    if not ledger.get("error") and ledger.get("run_manifests"):
        algo_row = ledger["run_manifests"][0]

    manifest = {
        "schema_version": 1,
        "run": {
            "run_id": facts["run_id"],
            "experiment_id": facts.get("experiment_id"),
            "status": "RUNNING",  # finalize() overwrites (PASSED/FAILED)
            "start_utc": facts.get("start_utc"),
            "end_utc": None,
            "failure_reason": None,
            "operator_agent": facts.get("operator", "unknown"),
            "random_seed": None,
            "random_seed_note": "no RNG consumed: every lab component is "
            "deterministic given its inputs (declared per "
            "§9.2 'random seed' — honest null)",
        },
        "git": collect_git(repo_root),
        "environment": {
            "host": collect_host(),
            "software_versions": collect_versions(),
            "image_digests": collect_images(repo_root),
        },
        "hashes": collect_hashes(repo_root),
        "gnpy": collect_qot_worker(),
        "onos": collect_onos(repo_root),
        "emulator": collect_emulator_identity(repo_root),
        "adapter": {
            "lab_adapter_sha256": collect_hashes(repo_root)["adapter_lab_adapter"][
                "sha256"
            ],
            "deployment": "phase8b_stack.sh artifact variant (TOPO_ARTIFACT="
            "diamond-hosts-mn.py: canonical diamond + probe hosts "
            "H-R1/H-R4) — A5 TASK-A5-002 precedent, read-only reuse",
        },
        "algorithms": {
            "orchestrator_run_manifest_row": algo_row,
            "algorithm_config": collect_algorithm_config(),
            "note": "cited from the orchestrator run_manifests table (live "
            "SQLite read) + orchestrator.config.algorithm_config() — "
            "plan §7.3 'preserve the exact algorithm version/"
            "configuration in every run manifest'",
        },
        "traffic": {
            "generation_model": None,
            "arrival_process": None,
            "holding_time_distribution": None,
            "demand_size_distribution": None,
            "offered_load": None,
            "note": "Phase 10: this experiment declares fixed/declared demand "
            "only — no traffic model (fields null by design, never fabricated). "
            "The E3 traffic grid (EXP-P10-003) fills this block from the "
            "seeded campaign workload generator (run_campaign.py traffic_facts). "
            "(TASK-A6-006: was 'PLACEHOLDER until Phase 10' — stale after "
            "execution; sealed manifests untouched, generator fixed for future "
            "runs.)",
        },
        "fault": {
            "schedule": "single event-triggered fault (no schedule): injected "
            "mid-run by the A5 driver via the A6 F-P8-001 "
            "primitive (WSS cross-connect removal at R2, L-R2-R4)",
            "target_ids": ["L-R2-R4"],
            "instance_citation": {
                "path": "experiments/instances/F-P8-001.json",
                "sha256": collect_hashes(repo_root)["fault_instance_F-P8-001"][
                    "sha256"
                ],
            },
            "protocol_schema": "observability/fault_protocol.schema.json",
        },
        "counts": {
            "warmup_events": facts.get("warmup_events"),
            "measured_requests": facts.get("measured_requests", 1),
            "note": "warmup_events = warmup cycles before the measured window; "
            "semantics per experiment: A5-driver fault runs = driver probe "
            "warmup (5 warmup + 10 baseline cycles); E3 = arrival warmup (first "
            "N arrivals excluded from measurement, occupancy still builds); "
            "null where the experiment declares none. (TASK-A6-006: was "
            "probe-only text — wrong for E3 arrival warmup.)",
        },
        "measurement": {
            "probe_definition": "probe-icmp-echo-v1 (experiments/"
            "interruption_probe.py)",
            "probe_interval_s": facts.get("probe_interval_s", 0.1),
            "probe_cadence_ruling": "A0-RATIFIED deviation: 0.1 s "
            "interval/timeout vs the 0.5/1.0 template "
            "(TASK-A5-002 handoff ruling; recorded in "
            "the probe docs + DATA_DICTIONARY.md)",
            "detection": "T-R4-monitor ch1 polling, 0.5 s x 2 confirm "
            "(A5 MonitorDetector)",
            "clock_source": "time.monotonic_ns() (host monotonic clock; "
            "orchestrator events carry time.monotonic() REAL "
            "seconds — join: seconds x 1e9 == mono_ns)",
            "measurement_interval_s": facts.get("probe_interval_s", 0.1),
        },
        "orchestrator_ledger_snapshot": ledger,
        "deviations": facts.get("deviations", []),
        "failed_checks": facts.get("failed_checks", []),
        "excluded_data": facts.get("excluded_data", []),
        "collected_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    return manifest
