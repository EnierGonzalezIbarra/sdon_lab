#!/usr/bin/env python3
"""p9_pilot.py — Phase 9 pilot run (gate G9 proof; TASK-A6-002 step 9).

Executes ONE completed run through the evidence-capture subsystem: a re-run
of A5's Phase 8b HAPPY RESTORATION (baseline admission -> type-1 span cut ->
detect -> QoT recompute via-r3 -> reserve -> provision -> verify -> probe
recovery -> switch -> fault clear + no-preemption check) AS A RECORDED RUN:

  evidence/runs/<run_id>/  with §9.1 layout: auto-derived manifest, env +
  input captures, before/after snapshots, command transcripts, container
  logs, normalized canonical events (raw/), verbatim A5 driver output,
  Prometheus scrape-config record + run-window export, versioned derived
  artifacts (observability/analysis/reanalyze.py), report.md, SHA256SUMS,
  sealed. FAILED runs are preserved with an explicit status + reason.

The A5 driver (orchestrator/experiments/run_restoration.py) is REUSED
READ-ONLY: imported in-process with its EVIDENCE_ROOT module constant
redirected to a staging dir under runtime/ (its own code is never edited);
its output is ingested verbatim into raw/. Stack lifecycle follows A5's
phase8b precedent (phase8b_stack.sh up/down; `labctl up` is a PRECONDITION —
a failed precondition is never a skip).

PRECONDITIONS (checked, transcripted, non-zero on failure):
  * OVS kernel modules (scripts/host/load-ovs-kernel-modules.sh, idempotent —
    brief hard rule; devcontainer restarts kill the OVS daemons)
  * .env present (pins)
  * compose stack up: ONOS REST authenticated + QoT worker /health
  * images present: sdon-lab/optical-emulator:local, sdon-lab/gnpy:local

Usage (from the repo root):
  ./scripts/labctl up                      # precondition (A1 lifecycle)
  python3 experiments/p9_pilot.py          # the pilot run
  python3 experiments/p9_pilot.py --run-id p9-pilot-<custom>
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import traceback
import urllib.parse
import urllib.request
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "observability"))

import manifest as manifest_mod  # noqa: E402
import run_store  # noqa: E402
import yamlmini  # noqa: E402
from run_store import RunStore, RunStoreError  # noqa: E402

from orchestrator import config  # noqa: E402

EMU = "http://127.0.0.1:8080"
ADAPTER_NB = "http://127.0.0.1:8090/api/v1"
ONOS = "http://127.0.0.1:8181"
QOT = "http://127.0.0.1:8077"
ADAPTER_CONTAINER = "sdon-lab-adapter"
STAGING = REPO / "runtime" / "p9-pilot-staging"
DRIVER_SRC = REPO / "orchestrator" / "experiments" / "run_restoration.py"
STACK_SH = REPO / "orchestrator" / "experiments" / "phase8b_stack.sh"

EXPERIMENT_ID = "p9-pilot-001"
EXPERIMENT_NOTE = (
    "G9 pilot: re-run of the A5 Phase 8b happy restoration "
    "(TASK-A5-002, evidence/phase8b/20261217T031735Z) as a recorded run "
    "through the Phase 9 evidence subsystem. Driver: "
    "orchestrator/experiments/run_restoration.py (read-only reuse; "
    "EVIDENCE_ROOT redirected to runtime/p9-pilot-staging/, output ingested "
    "verbatim into raw/a5-driver/)."
)


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _since_iso(start_utc: str) -> str:
    """RFC3339 -> docker --since value."""
    return start_utc


def sh(argv, timeout=600):
    """Run a command; return (rc, stdout, stderr)."""
    p = subprocess.run(
        argv, capture_output=True, text=True, timeout=timeout, cwd=str(REPO)
    )
    return p.returncode, p.stdout, p.stderr


def http_json(url, auth=False, timeout=10):
    headers = {}
    if auth:
        import base64

        token = base64.b64encode(
            f"{config.ONOS_AUTH[0]}:{config.ONOS_AUTH[1]}".encode()
        ).decode()
        headers["Authorization"] = f"Basic {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


class Pilot:
    def __init__(self, run_id: str, root: Path):
        self.run_id = run_id
        self.root = root
        self.stamp = run_id.rsplit("-", 1)[-1]
        self.request_id = f"p9p-happy-{self.stamp}"
        self.start_utc = _utc_now()
        self.rs: RunStore | None = None
        self.seq = 0
        self.facts: dict = {
            "deviations": [],
            "failed_checks": [],
            "excluded_data": [],
        }
        self.staging = STAGING / self.stamp

    # -- transcripted command runner ---------------------------------------- #

    def cmd(self, name, argv, timeout=600):
        """Run + transcript into logs/commands/NN-name.transcript."""
        self.seq += 1
        rc, out, err = sh(argv, timeout=timeout)
        body = "$ " + " ".join(str(a) for a in argv) + f"\n[exit {rc}]\n" + out
        if err:
            body += "\n--- stderr ---\n" + err
        self.rs.write(f"logs/commands/{self.seq:02d}-{name}.transcript", body)
        return rc, out, err

    # -- preconditions -------------------------------------------------------- #

    def preconditions(self):
        checks = []

        # 1. OVS kernel modules (brief hard rule; idempotent loader script)
        rc, out, err = sh(
            [str(REPO / "scripts" / "host" / "load-ovs-kernel-modules.sh")], timeout=300
        )
        checks.append(
            ("ovs-kernel-modules", rc == 0, f"rc={rc} loader script (idempotent)")
        )
        # 2. .env present
        checks.append(("env-file", (REPO / ".env").exists(), ".env (pins)"))
        # 3. compose stack: ONOS REST authenticated
        try:
            apps = http_json(f"{ONOS}/onos/v1/applications", auth=True)
            n_apps = len(apps.get("applications", apps) or [])
            checks.append(
                ("onos-rest", True, f"ONOS REST authenticated ({n_apps} app entries)")
            )
        except Exception as e:  # noqa: BLE001
            checks.append(
                (
                    "onos-rest",
                    False,
                    f"ONOS REST unreachable: {e} — run './scripts/labctl up'",
                )
            )
        # 4. QoT worker health
        try:
            h = http_json(f"{QOT}/health")
            checks.append(
                ("qot-worker", True, f"worker /health: gnpy {h.get('gnpy_version')}")
            )
        except Exception as e:  # noqa: BLE001
            checks.append(
                (
                    "qot-worker",
                    False,
                    f"worker unreachable: {e} — run './scripts/labctl up'",
                )
            )
        # 5. images present
        for img in ("sdon-lab/optical-emulator:local", "sdon-lab/gnpy:local"):
            rc, _, _ = sh(["docker", "image", "inspect", img])
            checks.append((f"image:{img}", rc == 0, f"rc={rc}"))

        failed = [c for c in checks if not c[1]]
        detail = "\n".join(
            f"{'PASS' if c[1] else 'FAIL'}: {c[0]} — {c[2]}" for c in checks
        )
        if self.rs is None:
            print(detail)
        else:
            self.rs.record_command(
                0,
                "preconditions",
                ["experiments/p9_pilot.py (preconditions)"],
                1 if failed else 0,
                detail + "\n",
            )
        if failed:
            raise SystemExit(
                "PRECONDITIONS FAILED:\n"
                + detail
                + "\nRun './scripts/labctl up' first (a failed precondition is never a skip)."
            )
        print("PRECONDITIONS: PASS")

    # -- environment + inputs -------------------------------------------------- #

    def capture_environment(self):
        self.rs.write_json("environment/host.json", manifest_mod.collect_host())
        self.rs.write_json(
            "environment/software-versions.json",
            {
                **manifest_mod.collect_versions(),
                "ovs": manifest_mod.collect_host().get("ovs_vsctl_version"),
                "captured_utc": _utc_now(),
            },
        )
        self.rs.write_json(
            "environment/image-digests.json", manifest_mod.collect_images(REPO)
        )
        # application inventory: compose services + ONOS apps + lab OARs
        rc, cps, _ = sh(["docker", "compose", "ps", "--format", "json"])
        compose_services = []
        if rc == 0:
            for line in cps.splitlines():
                if line.strip():
                    try:
                        j = json.loads(line)
                        compose_services.append(
                            {
                                "service": j.get("Service"),
                                "state": j.get("State"),
                                "health": (j.get("Health") or ""),
                                "publishers": j.get("Publishers"),
                            }
                        )
                    except json.JSONDecodeError:
                        compose_services.append({"raw": line})
        onos_apps = {}
        try:
            apps = http_json(f"{ONOS}/onos/v1/applications", auth=True)
            entries = apps.get("applications", apps)
            if isinstance(entries, dict):
                onos_apps = {
                    k: (v or {}).get("version") if isinstance(v, dict) else v
                    for k, v in entries.items()
                }
        except Exception:  # noqa: BLE001
            onos_apps = {"error": "ONOS REST unreachable at capture time"}
        self.rs.write_json(
            "environment/application-inventory.json",
            {
                "captured_utc": _utc_now(),
                "compose_services": compose_services,
                "onos_applications": onos_apps,
                "lab_oars_active": sorted(
                    k
                    for k in onos_apps
                    if isinstance(k, str) and "opticalemulator" in k
                ),
                "local_images": {
                    "optical_emulator": "sdon-lab/optical-emulator:local",
                    "gnpy_worker": "sdon-lab/gnpy:local",
                },
                "note": "ONOS auth is the documented PUBLIC default (runbook "
                "§Credentials); the credential itself is never written "
                "(sanitize.py enforces at finalize).",
            },
        )
        self.rs.write_json(
            "environment/prometheus-scrape-config.json",
            manifest_mod.collect_prometheus(REPO),
        )

    def capture_inputs(self):
        rs = self.rs
        rs.write(
            "inputs/experiment.yaml",
            yamlmini.dumps(
                {
                    "experiment_id": EXPERIMENT_ID,
                    "description": EXPERIMENT_NOTE,
                    "cases": ["reset", "baseline", "run"],
                    "request_id": self.request_id,
                    "driver": "orchestrator/experiments/run_restoration.py (read-only; EVIDENCE_ROOT redirected)",
                    "stack": "orchestrator/experiments/phase8b_stack.sh up/down (A5 precedent)",
                    "probe": {
                        "definition": "probe-icmp-echo-v1",
                        "count": 400,
                        "interval_s": 0.1,
                        "timeout_s": 0.1,
                        "loss_threshold": 3,
                        "cadence_ruling": "A0-ratified (TASK-A5-002 handoff)",
                    },
                    "expected_outcome": "restoration restored; probe-verified interruption; "
                    "no-preemption reversion; measurement record validates",
                }
            ),
        )
        rs.copy_into(
            "inputs/topology.yaml", REPO / "topology" / "reference-diamond.yaml"
        )
        gen = REPO / "topology" / "generated"
        if gen.is_dir():
            for p in sorted(gen.rglob("*")):
                if p.is_file():
                    rs.copy_into(
                        f"inputs/topology-generated/{p.relative_to(gen).as_posix()}", p
                    )
        rs.copy_into(
            "inputs/equipment/MANIFEST.json", REPO / "models" / "gnpy" / "MANIFEST.json"
        )
        rs.copy_into(
            "inputs/equipment/eqpt_config.json",
            REPO / "models" / "gnpy" / "eqpt_config.json",
        )
        rs.copy_into(
            "inputs/equipment/spectrum_definitions.json",
            REPO / "models" / "gnpy" / "spectrum_definitions.json",
        )
        rs.copy_into(
            "inputs/transceiver-profiles/MODES.md",
            REPO / "evidence" / "phase6" / "MODES.md",
        )
        rs.write(
            "inputs/traffic-workload.yaml",
            yamlmini.dumps(
                {
                    "status": "PLACEHOLDER — Phase 10 owns traffic generation",
                    "offered_load": None,
                    "arrival_process": None,
                    "holding_time_distribution": None,
                    "demand_size_distribution": None,
                    "note": "Pilot = single admitted service + fault + restoration; "
                    "no traffic model consumed. Fields reserved per §9.2, "
                    "null — never fabricated (DATA_DICTIONARY.md §2.1).",
                }
            ),
        )
        inst = REPO / "experiments" / "instances" / "F-P8-001.json"
        rs.copy_into("inputs/fault-schedule-F-P8-001.json", inst)
        rs.write(
            "inputs/fault-schedule.yaml",
            yamlmini.dumps(
                {
                    "schedule": "event-triggered (no time schedule): injected mid-run "
                    "by the A5 driver via the A6 F-P8-001 primitive",
                    "fault_id": "F-P8-001",
                    "fault_type": "span_cut",
                    "target_ids": ["L-R2-R4"],
                    "instance_citation": "inputs/fault-schedule-F-P8-001.json "
                    "(experiments/instances/F-P8-001.json, sha256 in manifest)",
                    "protocol_schema": "observability/fault_protocol.schema.json",
                }
            ),
        )

    # -- snapshots -------------------------------------------------------------- #

    def onos_snapshot(self, name):
        out = {
            "captured_utc": _utc_now(),
            "source": "ONOS 2.7 REST (authenticated; credential never written)",
        }
        for key, path in (
            ("links", "/onos/v1/topology/links"),
            ("devices", "/onos/v1/topology/devices"),
            ("intents", "/onos/v1/intents"),
        ):
            try:
                out[key] = http_json(f"{ONOS}{path}", auth=True)
            except Exception as e:  # noqa: BLE001
                out[key] = {"error": str(e)}
        self.rs.write_json(f"snapshots/{name}", out)

    def capture_snapshots(self, phase):
        self.onos_snapshot(f"onos-topology-{phase}.json")
        try:
            state = http_json(f"{ADAPTER_NB}/state")
        except Exception as e:  # noqa: BLE001
            state = {"error": str(e)}
        self.rs.write_json(
            f"snapshots/emulator-state-{phase}.json",
            {
                "captured_utc": _utc_now(),
                "source": "adapter NB GET /api/v1/state (the adapter's observable "
                "emulator state dump: paths, adapter, fault mode)",
                "state": state,
            },
        )
        db = Path(config.DEFAULT_DB_PATH)
        if db.exists():
            self.rs.copy_into("snapshots/reservations.sqlite", db)
        else:
            self.facts["deviations"].append(
                f"snapshots/reservations.sqlite absent at '{phase}' capture "
                f"(orchestrator DB not yet created)"
                if phase == "before"
                else "orchestrator DB missing at after-capture (UNEXPECTED)"
            )

    # -- A5 driver (read-only reuse) ---------------------------------------------- #

    def load_driver(self):
        spec = importlib.util.spec_from_file_location("a5_run_restoration", DRIVER_SRC)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        # redirect its evidence root — its own code is NEVER edited
        mod.EVIDENCE_ROOT = self.staging
        return mod

    def run_driver_case(self, name, argv_extra):
        """Run one A5 driver case in-process with stdout captured."""
        rc_box = {}
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                rc_box["rc"] = self.driver.main(["--runstamp", self.stamp] + argv_extra)
        except SystemExit as e:
            rc_box["rc"] = int(e.code or 0)
        except Exception:  # noqa: BLE001
            rc_box["rc"] = 1
            buf.write("\n" + traceback.format_exc())
        out = buf.getvalue()
        self.rs.record_command(
            self.seq + 1,
            f"a5-driver-{name}",
            [
                sys.executable,
                str(DRIVER_SRC.relative_to(REPO)),
                "--runstamp",
                self.stamp,
            ]
            + argv_extra
            + [
                f"(in-process; EVIDENCE_ROOT redirected to {self.staging.relative_to(REPO)})"
            ],
            rc_box.get("rc", 1),
            out,
        )
        self.seq += 1
        print(f"A5 DRIVER {name}: rc={rc_box.get('rc')}")
        for line in out.splitlines()[-6:]:
            print(f"  | {line}")
        return rc_box.get("rc", 1)

    # -- ingestion ------------------------------------------------------------------ #

    def ingest(self):
        rs = self.rs
        staging_run = self.staging / self.stamp / "run"
        # verbatim A5 driver output
        if self.staging.exists():
            for p in sorted(self.staging.rglob("*")):
                if p.is_file():
                    rs.copy_into(
                        f"raw/a5-driver/{p.relative_to(self.staging).as_posix()}", p
                    )
        # measurement record (verbatim)
        meas_src = staging_run / "measurement.json"
        if meas_src.exists():
            rs.copy_into("raw/measurement.json", meas_src)
        # orchestrator ledger (read-only) -> requests.jsonl + qot-results/
        db = Path(config.DEFAULT_DB_PATH)
        if db.exists():
            conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            try:
                reqs = [
                    dict(r)
                    for r in conn.execute("SELECT * FROM requests ORDER BY created_utc")
                ]
                rs.write(
                    "raw/requests.jsonl",
                    "".join(json.dumps(r, sort_keys=True) + "\n" for r in reqs),
                )
                qots = [
                    dict(r)
                    for r in conn.execute("SELECT * FROM qot_evaluations ORDER BY id")
                ]
                by_req = {}
                for q in qots:
                    by_req.setdefault(q["request_id"], []).append(q)
                for rid, rows in by_req.items():
                    rs.write_json(
                        f"raw/qot-results/{rid}.json",
                        {
                            "request_id": rid,
                            "source": "orchestrator qot_evaluations "
                            "(SQLite, read-only)",
                            "evaluations": rows,
                        },
                    )
                events = [
                    dict(r) for r in conn.execute("SELECT * FROM events ORDER BY id")
                ]
            finally:
                conn.close()
        else:
            events = []
            self.facts["failed_checks"].append(
                "orchestrator DB missing at ingestion — no ledger events"
            )
        # orchestrator events -> logs/orchestrator.jsonl (verbatim rows) +
        # normalized canonical stream
        rs.write(
            "logs/orchestrator.jsonl",
            "".join(json.dumps(e, sort_keys=True) + "\n" for e in events),
        )
        # adapter events: verbatim file + run-window slice (pre-run line count
        # recorded before stack-up; the adapter appends across container runs)
        adapter_events_file = REPO / "runtime" / "emulator" / "events.jsonl"
        adapter_rows_all = []
        if adapter_events_file.exists():
            adapter_rows_all = [
                json.loads(l)
                for l in adapter_events_file.read_text().splitlines()
                if l.strip()
            ]
            rs.copy_into("raw/adapter-events-raw.jsonl", adapter_events_file)
        n_pre = self.facts.get("adapter_events_lines_pre", 0)
        adapter_rows = adapter_rows_all[n_pre:]
        self.facts["adapter_events_lines_post"] = len(adapter_rows_all)

        # -- normalization (lossless; observability/normalize.py) --------------
        import normalize
        from validate_schemas import validate, load as load_schema

        canon_schema = load_schema(
            REPO / "observability" / "canonical_event.schema.json"
        )
        topo_sha = None
        try:
            topo_sha = http_json(f"{QOT}/health").get("topology_sha256")
        except Exception:  # noqa: BLE001
            self.facts["deviations"].append(
                "topology_sha256 unavailable on canonical rows (worker /health "
                "unreadable at normalization) — honest nulls"
            )
        rid = self.request_id
        run_id_ledger = next(
            (e.get("run_id") for e in events if e.get("request_id") == rid), None
        )
        run_id = run_id_ledger or self.run_id

        orch_rows = normalize.norm_orchestrator_events(
            [e for e in events if e.get("request_id") == rid], run_id, topo_sha
        )
        adapt_rows = normalize.norm_adapter_events(adapter_rows, run_id, topo_sha)
        meas_rows = []
        if meas_src.exists():
            meas_rows = normalize.norm_measurement_record(
                json.loads(meas_src.read_text()), run_id, topo_sha
            )
        probe_rows = []
        pw_src = staging_run / "probe-window.json"
        if pw_src.exists():
            probe_rows = normalize.norm_probe_result(
                json.loads(pw_src.read_text()), run_id, rid, topo_sha
            )
        # pilot rows: injection/clear as recorded by the driver (dual ts verbatim)
        pilot_rows = []
        for fname, event in (
            ("fault-inject.json", "fault_injected"),
            ("fault-clear.json", "fault_cleared"),
        ):
            fp = staging_run / fname
            if fp.exists():
                d = json.loads(fp.read_text())
                t = d.get("injected") or d.get("cleared")
                if t:
                    pilot_rows.append(
                        {
                            "schema_version": 1,
                            "timestamp_utc": t.get("utc"),
                            "monotonic_ns": t.get("mono_ns"),
                            "run_id": run_id,
                            "request_id": rid,
                            "trace_id": rid,
                            "component": "pilot",
                            "event": event,
                            "state": None,
                            "topology_sha256": topo_sha,
                            "details": {
                                "source": "A5 driver fault-"
                                + ("inject" if event == "fault_injected" else "clear")
                                + " dump (verbatim)",
                                "sequence": d.get("sequence"),
                            },
                        }
                    )
        streams = [orch_rows, adapt_rows, meas_rows, probe_rows, pilot_rows]
        canonical = normalize.merge_canonical(streams)

        # validate EVERY canonical row (a run whose events do not validate
        # fails the run — honest)
        bad = []
        for i, row in enumerate(canonical):
            errs = validate(row, canon_schema, canon_schema, path=f"canonical[{i}]")
            if errs:
                bad.append(errs)
        rs.write(
            "raw/canonical-events.jsonl",
            "".join(json.dumps(r, sort_keys=True) + "\n" for r in canonical),
        )
        rs.write_json(
            "raw/normalization-report.json",
            {
                "sources": {
                    "orchestrator_events": {
                        "rows": len(events),
                        "normalized_for_request": len(orch_rows),
                    },
                    "adapter_events_run_window": {
                        "rows": len(adapter_rows),
                        "normalized": len(adapt_rows),
                        "slice_rule": f"lines after pre-run offset {n_pre} "
                        "(adapter appends across container runs; verbatim "
                        "full file kept at raw/adapter-events-raw.jsonl)",
                    },
                    "measurement_record": {"rows": len(meas_rows)},
                    "probe_result": {"rows": len(probe_rows)},
                    "pilot_injection_clear": {"rows": len(pilot_rows)},
                },
                "canonical_total": len(canonical),
                "schema_violations": bad,
                "validator": "observability/validate_schemas.py (canonical event schema)",
                "field_mapping": "observability/DATA_DICTIONARY.md §3.6",
            },
        )
        if bad:
            self.facts["failed_checks"].append(
                f"{len(bad)} canonical event row(s) failed schema validation"
            )
            return False

        # per-source normalized streams (§9.1 raw/ layout)
        rs.write(
            "raw/service-events.jsonl",
            "".join(json.dumps(r, sort_keys=True) + "\n" for r in orch_rows),
        )
        fault_rows = [
            r for r in adapt_rows if str(r.get("event", "")).startswith("FAULT")
        ]
        fault_rows += pilot_rows
        rs.write(
            "raw/fault-events.jsonl",
            "".join(json.dumps(r, sort_keys=True) + "\n" for r in fault_rows),
        )

        # traffic-probes.csv from the probe window (raw per-probe data)
        if pw_src.exists():
            pw = json.loads(pw_src.read_text())
            per = pw.get("per_probe") or []
            if per:
                buf = io.StringIO()
                w = csv.writer(buf)
                w.writerow(["seq", "t_mono_ns", "t_utc", "ok", "rtt_ms"])
                for p in per:
                    w.writerow(
                        [
                            p.get("seq"),
                            p.get("t_mono_ns"),
                            p.get("t_utc"),
                            p.get("ok"),
                            p.get("rtt_ms"),
                        ]
                    )
                rs.write("raw/traffic-probes.csv", buf.getvalue())

        # staging consumed (moved verbatim into raw/a5-driver/) — remove it
        shutil.rmtree(self.staging, ignore_errors=True)
        return True

    # -- prometheus export ------------------------------------------------------------ #

    def prometheus_export(self):
        rs = self.rs
        rs.write_json(
            "raw/metrics/available-series.json",
            {
                "captured_utc": _utc_now(),
                "query": "GET /api/v1/label/__name__/values",
                "result": self._prom_get("/api/v1/label/__name__/values"),
                "note": "Foundation state: NO scrape targets configured "
                "(infra/prometheus/prometheus.yml) — an empty series list "
                "is the truthful state, recorded not faked (§9.4; "
                "DATA_DICTIONARY.md §3.9).",
            },
        )
        window = {"start": self.start_utc, "end": _utc_now(), "queries": []}
        # 'up' is the standard synthetic metric every Prometheus serves once
        # ANY job is scraped; with the empty foundation job list it is
        # honestly empty. The declared Phase 10 metric set lives in
        # DATA_DICTIONARY.md §3.9 — no invented metric names are queried.
        res = self._prom_get(
            "/api/v1/query_range?query=up&start=%d&end=%d&step=15"
            % (int(time.time()) - 3600, int(time.time()))
        )
        window["queries"].append(
            {
                "query": "up",
                "result": res,
                "note": "honest empty expected: no scrape targets configured "
                "(A1 foundation state)",
            }
        )
        rs.write_json("raw/metrics/export-window.json", window)

    def _prom_get(self, path):
        try:
            return http_json(f"http://127.0.0.1:9090{path}")
        except Exception as e:  # noqa: BLE001
            return {"error": str(e)}

    # -- report ------------------------------------------------------------------------- #

    def compute_status(self, driver_rcs, ingested_ok):
        """Run status: every A5 driver case exited 0 + ingestion OK + no
        failed checks. (A reanalysis failure joins failed_checks AFTER this;
        finalize's merge is authoritative.)"""
        return (
            "PASSED"
            if (
                all(rc == 0 for rc in driver_rcs.values())
                and ingested_ok
                and not self.facts["failed_checks"]
            )
            else "FAILED"
        )

    def write_report(self, driver_rcs, ingested_ok, verify_info):
        meas = {}
        mp = self.rs.dir / "raw" / "measurement.json"
        if mp.exists():
            meas = json.loads(mp.read_text())
        derived = meas.get("derived") or {}
        obs = meas.get("observation") or {}
        crit = obs.get("criteria_results") or []
        status = self.compute_status(driver_rcs, ingested_ok)
        lines = [
            f"# Report — run {self.run_id}",
            "",
            f"**Experiment:** {EXPERIMENT_ID} — {EXPERIMENT_NOTE}",
            "",
            f"**Status:** {status}",
            f"**Window:** {self.start_utc} → {_utc_now()}",
            f"**Operator/agent:** A6 (TASK-A6-002)",
            "",
            "## What ran",
            "",
            "Preconditions (OVS modules, .env, ONOS, QoT worker, images) → "
            "phase8b stack up → A5 driver cases `reset` / `baseline` / `run` "
            "(in-process, EVIDENCE_ROOT redirected; transcripts in "
            "logs/commands/) → snapshots → ingestion + normalization → "
            "Prometheus record/export → versioned derivation "
            "(observability/analysis/reanalyze.py) → finalize (sanitize + "
            "SHA256SUMS + seal). Teardown: phase8b stack down + canonical "
            "adapter restored (transcripts).",
            "",
            "## Headline results (from raw/measurement.json — verbatim A5 record)",
            "",
            f"- restoration outcome: **{'restored' if not obs.get('restore_failed') else 'RESTORE_FAILED'}**",
            f"- detection: {derived.get('detection_time_ms')} ms",
            f"- service interruption (probe-verified): {derived.get('service_interruption_duration_ms')} ms",
            f"- total restoration: {derived.get('total_restoration_time_ms')} ms",
            f"- criteria: {sum(1 for c in crit if c.get('pass'))}/{len(crit)} passed",
            f"- driver case exit codes: {driver_rcs}",
            "",
            "## Evidence map",
            "",
            "- `manifest.yaml` — auto-derived (§9.2; no hand-typed values)",
            "- `environment/` — host, versions, image digests, app inventory, Prometheus config record",
            "- `inputs/` — experiment declaration, topology + generated artifacts, equipment, transceiver profiles, fault schedule (F-P8-001 cited), traffic placeholder",
            "- `snapshots/` — ONOS topology/intents before+after, adapter (emulator) state before+after, orchestrator ledger copy (reservations.sqlite)",
            "- `logs/` — container logs (onos, emulator/adapter, compose, qot-worker), orchestrator event export, command transcripts",
            "- `raw/` — canonical events (+ per-source streams), verbatim A5 driver output (a5-driver/), measurement record, requests/qot-results, traffic-probes.csv, metrics export",
            "- `derived/` — request-results.csv + run-summary.json (+ provenance sidecars: script hash + raw input checksums)",
            "- `SHA256SUMS` — verify: `sha256sum -c SHA256SUMS`",
            "",
            "## Reanalysis (gate G9)",
            "",
            "From this directory ALONE (no shell history):",
            "",
            "    python3 observability/analysis/reanalyze.py evidence/runs/"
            + self.run_id
            + " --verify-only",
            "    python3 observability/analysis/reanalyze.py evidence/runs/"
            + self.run_id
            + " --derive-to /tmp/p9-reanalysis",
            "",
            "Field definitions: observability/DATA_DICTIONARY.md. Every reported "
            "metric above has its raw record in raw/ (measurement.json for the "
            "latencies, a5-driver/ for the driver dumps) and a dictionary "
            "definition (§2.5, §3).",
            "",
            "Derivation order: the manifest is written BEFORE reanalysis runs, "
            "so derived/ reflects the final manifest; finalize() honors the "
            "pre-set end_utc, keeping manifest.yaml byte-identical through "
            "seal. Each derived artifact's *.provenance.json records the "
            "analysis script's path+sha256 and every raw input's filename+"
            "sha256 (§9.4) — those input checksums match SHA256SUMS.",
            "",
            "## Deviations / failed checks / excluded data",
            "",
            f"- deviations: {self.facts['deviations'] or 'none beyond those declared in manifest.yaml'}",
            f"- failed checks: {self.facts['failed_checks'] or 'none'}",
            f"- excluded data: {self.facts['excluded_data'] or 'none'}",
            "",
            "## Integrity",
            "",
            f"- SHA256SUMS verification at finalize: {verify_info}",
            f"- sanitization: see sanitize-report.json (policy: no credential "
            "material in evidence, including the documented-public ONOS default)",
        ]
        self.rs.write("report.md", "\n".join(lines) + "\n")
        return status

    # -- main flow ------------------------------------------------------------------------- #

    def run(self):
        self.preconditions()
        self.rs = RunStore.create(
            self.run_id,
            root=self.root,
            operator="A6 (TASK-A6-002)",
            start_utc=self.start_utc,
        )
        print(f"RUN DIR: {self.rs.dir}")
        self.capture_environment()
        self.capture_inputs()

        # adapter events pre-run offset (the adapter appends across runs)
        aef = REPO / "runtime" / "emulator" / "events.jsonl"
        self.facts["adapter_events_lines_pre"] = (
            len([l for l in aef.read_text().splitlines() if l.strip()])
            if aef.exists()
            else 0
        )

        self.capture_snapshots("before")

        # stack up (A5 phase8b precedent)
        rc, out, err = self.cmd(
            "phase8b-stack-up", ["bash", str(STACK_SH), "up"], timeout=900
        )
        if rc != 0:
            self.finalize_failed(f"phase8b stack up failed (rc={rc}): {err[-500:]}")
            return 1

        # A5 driver (read-only reuse, evidence redirected)
        self.driver = self.load_driver()
        driver_rcs = {}
        driver_rcs["reset"] = self.run_driver_case("reset", ["reset"])
        if driver_rcs["reset"] == 0:
            driver_rcs["baseline"] = self.run_driver_case(
                "baseline", ["baseline", "--request-id", self.request_id]
            )
        if driver_rcs.get("baseline") == 0:
            driver_rcs["run"] = self.run_driver_case(
                "run", ["run", "--request-id", self.request_id]
            )
        else:
            driver_rcs["baseline"] = driver_rcs.get("baseline", 1)
            driver_rcs["run"] = driver_rcs.get("run", -1)  # never ran

        # snapshots after + logs (before teardown — the live state IS the evidence)
        self.capture_snapshots("after")
        self.cmd(
            "adapter-container-logs", ["docker", "logs", ADAPTER_CONTAINER], timeout=300
        )
        self.cmd(
            "compose-logs-onos",
            [
                "docker",
                "compose",
                "logs",
                "--no-color",
                "--since",
                self.start_utc,
                "onos",
            ],
            timeout=300,
        )
        self.cmd(
            "compose-logs-gnpy",
            [
                "docker",
                "compose",
                "logs",
                "--no-color",
                "--since",
                self.start_utc,
                "gnpy",
            ],
            timeout=300,
        )
        self.cmd(
            "compose-logs-all",
            ["docker", "compose", "logs", "--no-color", "--since", self.start_utc],
            timeout=600,
        )
        # qot-worker: the worker emits stdout logs (no jsonl audit file —
        # checked); captured as .log, deviation declared
        self.facts["deviations"].append(
            "logs/qot-worker: the QoT worker emits stdout logs, not a jsonl "
            "audit file — captured as logs/commands NN-compose-logs-gnpy "
            "transcript (§9.1 lists qot-worker.jsonl; honest substitution "
            "declared)"
        )

        # ingestion + normalization
        ingested_ok = self.ingest()
        self.prometheus_export()

        # teardown: phase8b down + canonical adapter restored (lab hygiene,
        # A5 COMMANDS.md step 7 precedent)
        self.cmd("phase8b-stack-down", ["bash", str(STACK_SH), "down"], timeout=900)
        rc_ca, _, _ = self.cmd(
            "canonical-adapter-up", ["./scripts/labctl", "adapter", "up"], timeout=900
        )
        if rc_ca != 0:
            self.facts["deviations"].append(
                "canonical adapter restore after teardown failed (lab left "
                "without adapter — see transcript)"
            )

        # -- manifest FIRST (reanalysis derives FROM it), then reanalysis,
        # report, finalize. finalize's merge is authoritative for status;
        # a re-set end_utc is honored so the manifest stays byte-identical
        # through finalize (provenance sidecar checksums == SHA256SUMS).
        status = self.compute_status(driver_rcs, ingested_ok)
        manifest = manifest_mod.build_manifest(
            REPO,
            {
                "run_id": self.run_id,
                "experiment_id": f"{EXPERIMENT_ID} ({EXPERIMENT_NOTE.split(' — ')[0]})",
                "operator": "A6 (TASK-A6-002)",
                "start_utc": self.start_utc,
                "request_id": self.request_id,
                "orchestrator_db_path": str(REPO / config.DEFAULT_DB_PATH),
                "warmup_events": 5,
                "measured_requests": 1,
                "probe_interval_s": 0.1,
                "deviations": self.facts["deviations"],
                "failed_checks": self.facts["failed_checks"],
                "excluded_data": self.facts["excluded_data"],
            },
        )
        # pilot-declared deviations (subsystem-level, honest)
        manifest["deviations"] = sorted(
            set(
                manifest["deviations"]
                + [
                    "Prometheus: NO scrape targets (A1 foundation state) — run-window "
                    "export honestly empty; scrape config + retention recorded "
                    "(DATA_DICTIONARY.md §3.9)",
                    "A5 driver probe cadence 0.1 s (A0-ratified; measurement."
                    "probe_cadence_ruling)",
                    "adapter events.jsonl accumulates across container runs — "
                    "canonical rows sliced from the pre-run line offset; verbatim "
                    "full file kept (raw/normalization-report.json slice_rule)",
                    "logs/qot-worker: stdout capture substituted for the §9.1 "
                    "qot-worker.jsonl name (worker has no jsonl audit file)",
                    "ONOS default credential (public per runbook §Credentials) "
                    "redacted from all captures by policy (sanitize.py)",
                ]
            )
        )
        manifest["run"]["status"] = status
        manifest["run"]["end_utc"] = _utc_now()
        self.rs.write_manifest(manifest)

        # derived artifacts (versioned analysis script; pre-seal write;
        # derives from the manifest + raw/ just written)
        rc_re, out_re, err_re = sh(
            [
                sys.executable,
                str(REPO / "observability" / "analysis" / "reanalyze.py"),
                str(self.rs.dir),
            ],
            timeout=120,
        )
        self.rs.write(
            "logs/commands/90-reanalyze.transcript",
            "$ python3 observability/analysis/reanalyze.py "
            + str(self.rs.dir)
            + f"\n[exit {rc_re}]\n"
            + out_re
            + err_re,
        )
        if rc_re != 0:
            self.facts["failed_checks"].append(f"reanalysis failed (rc={rc_re})")
            status = self.compute_status(driver_rcs, ingested_ok)
            manifest["failed_checks"] = self.facts["failed_checks"]
            manifest["run"]["status"] = status
            self.rs.write_manifest(manifest)

        self.write_report(driver_rcs, ingested_ok, "see finalize output")
        rep = self.rs.finalize(
            status=status,
            manifest=manifest,
            failure_reason=None
            if status == "PASSED"
            else f"driver rc={driver_rcs}; failed_checks={self.facts['failed_checks']}",
        )
        ok, mm = RunStore.verify_dir(self.rs.dir)
        print(
            f"FINALIZE: status={status} sanitize={rep.get('files_scanned')} files scanned, "
            f"{rep.get('files_redacted')} redacted; SHA256SUMS verify: {'OK' if ok else mm}"
        )
        print(f"RUN DIR: {self.rs.dir}")
        if status != "PASSED":
            print(
                "PILOT: FAILED (evidence preserved — see report.md + manifest run.failure_reason)"
            )
            return 1
        print("PILOT: PASS — run recorded, sealed, checksum-verified")
        return 0

    def finalize_failed(self, reason):
        """Failure BEFORE the run store exists cannot create one — but once
        it exists, failures go through finalize (evidence preserved)."""
        if self.rs is None:
            print(f"PILOT FAILED (pre-store): {reason}")
            return
        manifest = {"run": {"run_id": self.run_id, "experiment_id": EXPERIMENT_ID}}
        try:
            manifest = manifest_mod.build_manifest(
                REPO,
                {
                    "run_id": self.run_id,
                    "experiment_id": EXPERIMENT_ID,
                    "operator": "A6 (TASK-A6-002)",
                    "start_utc": self.start_utc,
                    "deviations": self.facts["deviations"],
                    "failed_checks": self.facts["failed_checks"] + [reason],
                },
            )
        except Exception:  # noqa: BLE001
            pass
        self.write_report({}, False, "n/a (early failure)")
        self.rs.finalize(status="FAILED", manifest=manifest, failure_reason=reason)
        print(f"PILOT: FAILED (evidence preserved): {reason}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    default_stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    ap.add_argument("--run-id", default=f"p9-pilot-{default_stamp}")
    ap.add_argument("--root", default=str(REPO / "evidence" / "runs"))
    args = ap.parse_args(argv)
    # the orchestrator DB path + driver defaults are repo-RELATIVE: the pilot
    # must run with the repo root as CWD (in-process driver + sqlite reads)
    os.chdir(REPO)
    pilot = Pilot(args.run_id, Path(args.root))
    try:
        return pilot.run()
    except RunStoreError as e:
        print(f"PILOT FAILED (run store): {e}")
        return 1
    except SystemExit as e:
        print(f"PILOT FAILED (precondition): {e}")
        return 1
    except Exception as e:  # noqa: BLE001
        # any other crash: preserve whatever was captured (Phase 8 precedent
        # — failure evidence is recorded with an explicit reason, never lost)
        tb = traceback.format_exc()
        print(f"PILOT FAILED (unexpected): {e}\n{tb}")
        try:
            pilot.finalize_failed(f"unexpected error: {e}")
        except Exception:  # noqa: BLE001
            print("could not finalize the failed run (see traceback above)")
        return 1


if __name__ == "__main__":
    sys.exit(main())
