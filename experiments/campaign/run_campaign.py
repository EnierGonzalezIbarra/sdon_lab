#!/usr/bin/env python3
"""run_campaign.py — Phase 10 campaign runner (TASK-A6-004).

G10 single command per catalog ID + seed:

  python3 experiments/campaign/run_campaign.py --catalog EXP-P10-000 --seed 1
  python3 experiments/campaign/run_campaign.py --catalog EXP-P10-003 \
      --seed 1001 --level 9 --routing qot_aware_k --spectrum least_loaded

Lifecycle (per run): preconditions (fail hard; OVS-module check FIRST — host
hard rule) -> RunStore.create -> collect -> derived analysis (pre-seal) ->
manifest (build_manifest + declared traffic facts filling the Phase 9 null
placeholders) -> finalize (sanitize + SHA256SUMS + seal). FAILED runs keep
everything + failure_reason (Phase 8/9 precedent). Sealed dirs are immutable;
corrected re-runs get NEW run ids.

Driving model (declared; precedent-cited):
  - admission runs IN-PROCESS via orchestrator.admission.AdmissionPipeline —
    the A5 driver (run_restoration.py) + Phase 9 pilot precedent: read-only
    reuse of the library API; NO orchestrator source edits (read-only for
    A6, contract TASK-A5-003).
  - E3 cell policy variation patches config.DEFAULT_ROUTING_POLICY /
    config.DEFAULT_SLOT_POLICY in-driver (module constants read at call
    time — admission.py:469). The run manifest's algorithm_config is
    collected AFTER the patch, so the recorded config = the config actually
    used. Recorded as a declared deviation in every non-default cell.
  - releases via the documented CLI (orchestrator/cli.py release),
    subprocess, recorded. Holding-time expiry is DRIVER-ENFORCED (the lab
    has no auto-teardown — PROTOCOL W5/C12).
  - sequential pacing only (no concurrent provisioning assumed — dispatch
    constraint 4): the driver submits arrival i only after arrival i-1
    reached its terminal state; late arrivals are RECORDED per-request
    (scheduled vs actual), never hidden.
  - E4 reuses the A5 driver in-process with EVIDENCE_ROOT redirected
    (pilot load_driver precedent) on the phase8b stack (A5 TASK-A5-002
    precedent): pilot-verified case sequence reset -> baseline -> run
    (the driver creates the baseline service itself), then the driver
    output tree is ingested into the run dir verbatim.
  - E1/E2 offline sweeps run INSIDE the pinned gnpy image (compose run;
    same image digest as the live worker) via e1_sweep_executor.py.

BD gates (A5 a5-build-deltas, contract TASK-A5-003 — the runner PRE-FLIGHTS
both and fails hard with guidance; it never runs a cell against a policy
that does not exist):
  - least_loaded cells require BD-1 (config.SLOT_POLICIES allowlist).
  - route-preference cells require BD-2 (ServiceRequest.route field).

NO campaign execution under TASK-A6-004: this module is the execution
wiring; unit tests exercise the pure helpers only (tmpdirs, no lab).
"""

from __future__ import annotations

import argparse
import dataclasses
import importlib.util
import io
import json
import os
import re
import sys
import time
import traceback
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

CAMPAIGN_DIR = Path(__file__).resolve().parent
REPO = CAMPAIGN_DIR.parents[1]
ANALYSIS_DIR = CAMPAIGN_DIR / "analysis"
for _p in (str(REPO), str(REPO / "observability"), str(CAMPAIGN_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import yamlmini  # noqa: E402
from run_store import RunStore, _valid_run_id  # noqa: E402
import manifest as manifest_mod  # noqa: E402
import workload  # noqa: E402
from make_variant_model import (  # noqa: E402
    CANONICAL_GNPY,
    DEFAULT_SPAN,
    E1_LEVELS_DB,
    make_variant,
)

# Operator label for the manifest/run-store (TASK-A6-006 cleanup, A7 F-A7-6:
# was hardcoded, so another agent's reproduction run got mislabeled — the git
# block disambiguated, but the label should be right at the source). Override:
# CAMPAIGN_OPERATOR_AGENT env var, e.g. "A7 (TASK-A7-002)".
OPERATOR = os.environ.get("CAMPAIGN_OPERATOR_AGENT", "A6 (TASK-A6-004)")
CATALOG_PATH = CAMPAIGN_DIR / "CATALOG.yaml"
DRIVER_SRC = REPO / "orchestrator" / "experiments" / "run_restoration.py"
STACK_SH = REPO / "orchestrator" / "experiments" / "phase8b_stack.sh"
EQPT_SRC = REPO / "models" / "gnpy" / "eqpt_config.json"
ONOS = "http://127.0.0.1:8181"
ADAPTER = "http://127.0.0.1:8090/api/v1"
EMULATOR = "http://127.0.0.1:8080"
QOT_WORKER = "http://127.0.0.1:8077"
VARIANT_WORKER_PORT = 8078  # scratch port for variant workers (never 8077)

# E3 cells (Option B): reference arm at every level; full grid at the
# over-capacity level (A0 ruling: PROTOCOL.md §3.4).
E3_REFERENCE_ARM = ("qot_aware_k", "first_fit")
E3_GRID_CELLS = (
    ("qot_aware_k", "first_fit"),
    ("qot_aware_k", "least_loaded"),
    ("shortest_path", "first_fit"),
    ("shortest_path", "least_loaded"),
)

# E1/E2 declared request sets.
E1_MODES = ("QPSK-32GBd-RX",)  # declared baseline mode (richest metric set)
E2_MODES = (
    "QPSK-32GBd",
    "QPSK-32GBd-RX",
    "QPSK-32GBd-RX-HS",
    "QAM16-32GBd",
    "QAM16-32GBd-RX",
)
PATHS = (("via-r2", ["R1", "R2", "R4"]), ("via-r3", ["R1", "R3", "R4"]))
REFERENCE_SLOT = 1  # declared continuity slot for sweep requests


class CampaignError(RuntimeError):
    pass


# -------------------------------------------------------------------------- #
# Small utilities                                                            #
# -------------------------------------------------------------------------- #


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def now_mono() -> float:
    return time.monotonic()


def sh(argv, timeout=300):
    import subprocess

    p = subprocess.run(
        argv, capture_output=True, text=True, timeout=timeout, cwd=str(REPO)
    )
    return p.returncode, p.stdout, p.stderr


def http_json(url, timeout=10, auth=False):
    headers = {}
    if auth:
        import base64

        from orchestrator import config as orch_config

        token = base64.b64encode(
            f"{orch_config.ONOS_AUTH[0]}:{orch_config.ONOS_AUTH[1]}".encode()
        ).decode()
        headers["Authorization"] = f"Basic {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def load_catalog() -> dict:
    cat = yamlmini.loads(CATALOG_PATH.read_text())
    if cat.get("schema") != "campaign-catalog-v1":
        raise CampaignError(f"unexpected catalog schema: {cat.get('schema')!r}")
    return cat


def run_id_for(
    catalog_id: str, seed, level=None, routing=None, spectrum=None, stamp=None
) -> str:
    """p10-e<nn>-s<seed>[-a<level>][-<routing>][-<spectrum>]-<stamp>
    (run-store charset; unique; corrected re-runs get NEW ids)."""
    nn = catalog_id.rsplit("-", 1)[-1]
    parts = [f"p10-e{nn}", f"s{seed}"]
    if level is not None:
        parts.append(f"a{level:g}")
    if routing:
        parts.append(routing.replace("_", "-"))
    if spectrum:
        parts.append(spectrum.replace("_", "-"))
    parts.append(stamp or utc_stamp())
    run_id = "-".join(parts)
    if not _valid_run_id(run_id):
        raise CampaignError(f"run id would be invalid: {run_id!r}")
    return run_id


# -------------------------------------------------------------------------- #
# Request-id contract (TASK-A6-006 / A7 F-A7-1 + F-A7-2, A0-ruled)            #
# -------------------------------------------------------------------------- #
# Generation-1 E3 ids were {run_id}-a{i:03d}: the sp*least_loaded arm's run
# id is 61 chars, so request ids hit 66 — over the QoT contract's 64-char cap
# (qot/contract.py REQUEST_ID_PATTERN). All 35,139 ledger evals for that arm
# died pre-physics and admission reclassified them BLOCKED_QOT (F-10.7; the
# qotk*least_loaded sibling sits at exactly 64 — one char from the same
# failure). Fix: compact arm slug + FULL stamp in the request id (run-dir
# names keep the full slug — evidence identity is unchanged), and EVERY
# generated id is validated against the contract regex BEFORE anything is
# sent. Fail hard pre-flight, never mid-run.

E3_ARM_SLUG = {
    ("qot_aware_k", "first_fit"): "qk-ff",
    ("qot_aware_k", "least_loaded"): "qk-ll",
    ("shortest_path", "first_fit"): "sp-ff",
    ("shortest_path", "least_loaded"): "sp-ll",
}
E3_ID_TARGET_LEN = 56  # declared target with margin; hard contract cap: 64


def preflight_request_ids(ids, context: str) -> None:
    """Validate EVERY generated request id against the QoT contract regex
    before anything is sent. Fail hard, pre-flight (A7 F-A7-2): generation-1
    surfaced a 66-char id mid-run as a BLOCKED_QOT terminal state instead of
    a build-time error."""
    from qot.contract import REQUEST_ID_PATTERN  # single source of truth

    bad = [rid for rid in ids if not re.match(REQUEST_ID_PATTERN, rid)]
    if bad:
        raise CampaignError(
            f"{context}: {len(bad)} request id(s) violate the QoT contract "
            f"{REQUEST_ID_PATTERN} (cap 64 chars): "
            + "; ".join(f"{rid!r} ({len(rid)} chars)" for rid in bad[:3])
        )


def checked_request_id(run_id: str, suffix: str, context: str) -> str:
    """Build + contract-validate one request id ({run_id}-{suffix})."""
    rid = f"{run_id}-{suffix}"
    preflight_request_ids([rid], context)
    return rid


def e3_request_id(run_id: str, routing: str, spectrum: str, i: int) -> str:
    """E3 request id: run id with the arm slug compacted, + -a{i:03d}.

    Shortening choice (TASK-A6-006): compress ONLY the arm slug via the
    fixed E3_ARM_SLUG mapping (qot_aware_k->qk, shortest_path->sp,
    first_fit->ff, least_loaded->ll); keep the full timestamp so re-run
    generations of one cell never collide in the append-only ledger. Longest
    arm lands at 45 chars (target <=56; 19-char margin to the hard cap — erratum F-A7-11: was misstated as 21, which is the chars removed by compaction).
    The run-dir name keeps the FULL slug — only the wire id is compact.
    """
    slug = E3_ARM_SLUG.get((routing, spectrum))
    if slug is None:
        raise CampaignError(f"E3 arm unknown: ({routing}, {spectrum})")
    full = f"-{routing.replace('_', '-')}-{spectrum.replace('_', '-')}"
    if full not in run_id:
        raise CampaignError(f"E3 arm slug {full!r} not in run id {run_id!r}")
    return f"{run_id.replace(full, f'-{slug}', 1)}-a{i:03d}"


def bd_support() -> dict:
    """Which build deltas (contract TASK-A5-003) are present in THIS
    checkout. Probe = the contract's own surface; never guesses."""
    out = {"least_loaded": False, "route_field": False, "error": None}
    try:
        from orchestrator import config as orch_config

        out["least_loaded"] = "least_loaded" in orch_config.SLOT_POLICIES
        from orchestrator.admission import ServiceRequest

        out["route_field"] = "route" in {
            f.name for f in dataclasses.fields(ServiceRequest)
        }
    except Exception as e:  # noqa: BLE001
        out["error"] = str(e)
    return out


def preconditions() -> list[tuple]:
    """(name, ok, detail) battery. OVS-module check FIRST (host hard rule:
    devcontainer restarts kill OVS daemons). Fail-hard semantics live in
    require_ok — a failed precondition never produces a run dir."""
    checks = []
    rc, _, err = sh(
        [str(REPO / "scripts" / "host" / "load-ovs-kernel-modules.sh")], timeout=300
    )
    checks.append(("ovs-kernel-modules", rc == 0, f"rc={rc} loader script"))
    checks.append(("env-file", (REPO / ".env").exists(), ".env (pins)"))
    try:
        apps = http_json(f"{ONOS}/onos/v1/applications", auth=True)
        n = len(apps.get("applications", apps) or [])
        checks.append(("onos-rest", True, f"authenticated ({n} entries)"))
    except Exception as e:  # noqa: BLE001
        checks.append(
            ("onos-rest", False, f"unreachable: {e} — run './scripts/labctl up'")
        )
    try:
        h = http_json(f"{QOT_WORKER}/health")
        checks.append(("qot-worker", bool(h), f"identity keys: {sorted(h)[:4]}"))
    except Exception as e:  # noqa: BLE001
        checks.append(("qot-worker", False, f"unreachable: {e}"))
    try:
        http_json(f"{ADAPTER}/paths", timeout=5)
        checks.append(("adapter-rest", True, "reachable"))
    except urllib.error.HTTPError as e:
        # any HTTP response (404/405/...) proves the adapter process answers
        checks.append(("adapter-rest", True, f"answered HTTP {e.code}"))
    except Exception as e:  # noqa: BLE001
        checks.append(("adapter-rest", False, f"unreachable: {e}"))
    try:
        http_json(f"{EMULATOR}/signals", timeout=5)
        checks.append(("emulator-rest", True, "reachable"))
    except urllib.error.HTTPError as e:
        checks.append(("emulator-rest", True, f"answered HTTP {e.code}"))
    except Exception as e:  # noqa: BLE001
        checks.append(("emulator-rest", False, f"unreachable: {e}"))
    return checks


def require_ok(checks: list[tuple]) -> None:
    bad = [c for c in checks if not c[1]]
    if bad:
        raise CampaignError(
            "preconditions failed: " + "; ".join(f"{n}: {d}" for n, _, d in bad)
        )


def _qot_get(qot, key):
    """Metric extraction that survives dict-or-dataclass results (nulls-semantic:
    missing -> None, never fabricated)."""
    if qot is None:
        return None
    if isinstance(qot, dict):
        return qot.get(key)
    return getattr(qot, key, None)


def _write_csv_rs(rs: RunStore, relpath: str, fields, rows) -> None:
    import csv

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(fields), extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow(r)
    rs.write(relpath, buf.getvalue())


# -------------------------------------------------------------------------- #
# In-process driver (A5 driver + pilot precedent)                           #
# -------------------------------------------------------------------------- #


class Driver:
    def __init__(self):
        from orchestrator import config as orch_config
        from orchestrator.admission import AdmissionPipeline, ServiceRequest
        from orchestrator.store import Store

        self.config = orch_config
        self.ServiceRequest = ServiceRequest
        self.store = Store(orch_config.DEFAULT_DB_PATH)
        self.pipeline = AdmissionPipeline(self.store)

    def submit(
        self, request_id, hold_s, mode=None, slot=None, k=3, policy=None, route=None
    ):
        kwargs = dict(
            source="T-R1",
            destination="T-R4",
            directionality="bidirectional",
            mode=mode,
            slot=slot,
            hold_time_s=hold_s,
            k=k,
            request_id=request_id,
            correlation_id=request_id,
            policy=policy,
        )
        if route is not None:
            fields = {f.name for f in dataclasses.fields(self.ServiceRequest)}
            if "route" not in fields:
                raise CampaignError(
                    "BD-2 route field absent — merge A5's a5-build-deltas "
                    "first (contract TASK-A5-003); refusing to guess an "
                    "alternative surface"
                )
            kwargs["route"] = route
        return self.pipeline.run(self.ServiceRequest(**kwargs))

    def set_cell(self, routing: str, spectrum: str) -> None:
        """Per-cell policy variation (module constants read at call time —
        admission.py:469). The manifest's algorithm_config is collected
        AFTER this, so recorded config = used config."""
        self.config.DEFAULT_ROUTING_POLICY = routing
        self.config.DEFAULT_SLOT_POLICY = spectrum

    def policy_override(self, **over) -> dict:
        return {**self.config.POLICY, **over}


def release_request(rid: str) -> int:
    rc, _, _ = sh(
        [sys.executable, "orchestrator/cli.py", "release", "--request-id", rid],
        timeout=120,
    )
    return rc


def reset_live_state() -> dict:
    """Release every live service (documented CLI), clear failed-resource
    marks (A5 cmd_reset semantics), verify zero live reservations. NEVER
    wipes the DB — the ledger is append-only evidence."""
    from orchestrator import config as orch_config
    from orchestrator.store import Store

    st = Store(orch_config.DEFAULT_DB_PATH)
    rids = sorted({r["request_id"] for r in st.list_live_reservations()})
    released = [{"request_id": r, "rc": release_request(r)} for r in rids]
    cleared = 0
    for r in st.list_failed_resources():
        cleared += st.clear_resource_failed(r["resource_id"], r["fault_id"])
    remaining = Store(orch_config.DEFAULT_DB_PATH).list_live_reservations()
    return {
        "released": released,
        "failed_marks_cleared": cleared,
        "live_remaining": len(remaining),
        "live_rows": remaining[:20],
    }


def live_reservations() -> list[dict]:
    from orchestrator import config as orch_config
    from orchestrator.store import Store

    return Store(orch_config.DEFAULT_DB_PATH).list_live_reservations()


# -------------------------------------------------------------------------- #
# Manifest plumbing (traffic facts fill the Phase 9 null placeholders)       #
# -------------------------------------------------------------------------- #


def traffic_facts(wl: dict, cell: dict) -> dict:
    """The declared manifest['traffic'] patch (fills C16 nulls honestly)."""
    return {
        "generation_model": wl["generation_model"],
        "arrival_process": (
            f"Poisson: inter-arrival ~ Exp(1/lambda); lambda = "
            f"{wl['lambda_per_s']:.4f} req/s (offered "
            f"{wl['offered_load_erlangs']:g} Erlangs / E[hold] "
            f"{wl['hold_mean_s']:g} s); sequential pacing, late arrivals "
            "recorded per-request (raw/outcomes.csv)"
        ),
        "holding_time_distribution": (
            f"Exponential mean {wl['hold_mean_s']:g} s, lower-truncated at "
            f"{workload.MIN_HOLD_TIME_S} s, integer-second granularity "
            "(declared = CLI semantics); expiry DRIVER-ENFORCED (lab has "
            "no auto-teardown — PROTOCOL W5/C12)"
        ),
        "demand_size_distribution": (
            "single class: T-R1<->T-R4 bidirectional, 1 slot/lightpath, "
            "mode first-feasible; ceiling 8 concurrent services (via-r2 "
            "only provisionable pre-BD-2)"
        ),
        "offered_load": (
            f"{wl['offered_load_erlangs']:g} Erlangs = lambda x E[hold] "
            "(DATA_DICTIONARY §2.1)"
        ),
        "cell": cell,
        "warmup": (
            f"first {wl['warmup_arrivals']} arrivals excluded from "
            "measurement (occupancy still builds); phase column in "
            "raw/outcomes.csv"
        ),
        "measured_window": f"{wl['measured_requests']} requests (declared pre-run)",
        "note": (
            "campaign-p10-v1 (TASK-A6-004): fills the Phase 9 placeholder "
            "nulls; E[h]=15 s revision measured-justified in workload.py "
            "docstring (60 s infeasible: ~1.1 s admission x 30 seeds)"
        ),
    }


def patch_seed(manifest: dict, seed, stochastic: bool) -> None:
    if stochastic:
        manifest["run"]["random_seed"] = seed
        manifest["run"]["random_seed_note"] = (
            f"workload RNG seed (stdlib random.Random({seed})); lab "
            "components deterministic given their inputs"
        )
    else:
        manifest["run"]["random_seed"] = None
        manifest["run"]["random_seed_note"] = (
            "no RNG consumed: deterministic experiment; seed is a "
            "run-identity label (pilot precedent)"
        )


def base_facts(
    run_id: str,
    experiment_id: str,
    start_utc: str,
    request_id: str,
    warmup_events,
    measured_requests,
) -> dict:
    return {
        "run_id": run_id,
        "experiment_id": experiment_id,
        "operator": OPERATOR,
        "start_utc": start_utc,
        "request_id": request_id,
        "warmup_events": warmup_events,
        "measured_requests": measured_requests,
        "deviations": [],
        "failed_checks": [],
        "excluded_data": [],
    }


def finalize_run(
    rs: RunStore,
    facts: dict,
    traffic=None,
    seed=None,
    stochastic=False,
    status="PASSED",
    reason=None,
) -> None:
    manifest = manifest_mod.build_manifest(REPO, facts)
    if traffic is not None:
        manifest["traffic"] = traffic
    if seed is not None:
        patch_seed(manifest, seed, stochastic)
    if status == "FAILED":
        manifest["failed_checks"] = list(facts.get("failed_checks", [])) + [
            reason or ""
        ]
    rs.finalize(status=status, manifest=manifest, failure_reason=reason)


# -------------------------------------------------------------------------- #
# E3: traffic loop (the campaign core)                                       #
# -------------------------------------------------------------------------- #

OUTCOME_FIELDS = (
    "request_id",
    "arrival_index",
    "phase",
    "scheduled_s",
    "actual_submit_s",
    "pacing_delay_s",
    "terminal_state",
    "category",
    "reason",
    "route",
    "slot",
    "mode",
    "q_margin_db",
    "osnr_db",
    "hold_s_enforced",
    "active_s",
    "expiry_s",
    "duration_s",
)
RELEASE_FIELDS = ("request_id", "expiry_s", "release_s", "release_latency_s", "rc")


def build_outcome_row(i, wl, rid, submit_wall_s, active_wall_s, result) -> dict:
    """Pure row builder (unit-tested without the lab). `rid` = the request id
    EXACTLY as submitted (TASK-A6-006: recorded id == sent id by construction —
    generation-1 rebuilt it here and could drift from the wire id).
    `result` = anything with final_state/reason/selected (AdmissionResult-shaped)."""
    sel = getattr(result, "selected", None)
    route = slot = mode = None
    qot = None
    if sel is not None:
        path = getattr(sel, "path", None)
        roadms = getattr(path, "roadms", None)  # CandidatePath.roadms
        route = "-".join(roadms) if roadms else None
        slot = getattr(sel, "slot", None)
        mode = getattr(sel, "mode", None)
        qot = getattr(sel, "qot_result", None)
    terminal = result.final_state
    accepted = terminal == "ACTIVE"
    return {
        "request_id": rid,
        "arrival_index": i,
        "phase": "warmup" if i < wl["warmup_arrivals"] else "measured",
        "scheduled_s": round(wl["scheduled_s"][i], 4),
        "actual_submit_s": round(submit_wall_s, 4),
        "pacing_delay_s": round(max(0.0, submit_wall_s - wl["scheduled_s"][i]), 4),
        "terminal_state": terminal,
        "category": workload.classify(terminal),
        "reason": str(result.reason or "")[:200],
        "route": route,
        "slot": slot,
        "mode": mode,
        "q_margin_db": _qot_get(qot, "q_margin_db"),
        "osnr_db": _qot_get(qot, "osnr_db"),
        "hold_s_enforced": wl["hold_s"][i],
        "active_s": round(active_wall_s, 4) if accepted else None,
        "expiry_s": round(active_wall_s + wl["hold_s"][i], 4) if accepted else None,
        "duration_s": round(active_wall_s - submit_wall_s, 4) if accepted else None,
    }


def e3_traffic_run(
    entry: dict, seed: int, level: float, routing: str, spectrum: str, root
) -> int:
    wl = workload.generate_workload(seed, level)
    cell = {
        "offered_load_erlangs": level,
        "routing_policy": routing,
        "spectrum_policy": spectrum,
        "seed": seed,
        "hold_mean_s": wl["hold_mean_s"],
        "lambda_per_s": wl["lambda_per_s"],
        "warmup_arrivals": wl["warmup_arrivals"],
        "measured_requests": wl["measured_requests"],
    }
    bd = bd_support()
    if spectrum == "least_loaded" and not bd["least_loaded"]:
        raise CampaignError(
            "E3 cell requires BD-1 (least_loaded in config.SLOT_POLICIES) — "
            "merge A5's a5-build-deltas first (contract TASK-A5-003)"
        )
    run_id = run_id_for("EXP-P10-003", seed, level, routing, spectrum)
    # pre-flight EVERY request id against the QoT contract BEFORE the run
    # exists or anything is sent (TASK-A6-006 / A7 F-A7-2): generation-1's
    # 66-char sp*ll ids surfaced mid-run as BLOCKED_QOT instead of here.
    preflight_request_ids(
        [e3_request_id(run_id, routing, spectrum, i) for i in range(wl["n_arrivals"])],
        f"E3 seed={seed} ({routing},{spectrum})",
    )
    checks = preconditions()
    require_ok(checks)
    start_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rs = RunStore.create(run_id, root=root, operator=OPERATOR, start_utc=start_utc)
    seq = [0]

    def rec(name, argv, rc, out):
        seq[0] += 1
        rs.record_command(seq[0], name, argv, rc, out)

    facts = base_facts(
        run_id,
        "EXP-P10-003",
        start_utc,
        run_id,
        wl["warmup_arrivals"],
        wl["measured_requests"],
    )
    try:
        rs.write_json(
            "environment/preconditions.json",
            [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks],
        )
        rs.write_json("environment/bd-support.json", bd)
        if (routing, spectrum) != E3_REFERENCE_ARM:
            facts["deviations"].append(
                f"non-reference cell ({routing}, {spectrum}): policy "
                "constants patched in-driver per cell (admission.py:469 "
                "reads them at call time); manifest algorithm_config "
                "collected after patch = recorded config IS used config"
            )
        driver = Driver()
        driver.set_cell(routing, spectrum)
        reset = reset_live_state()
        rs.write_json("raw/reset-state.json", reset)
        rs.write_json("raw/cell.json", cell)
        rs.write_json("raw/workload.json", wl)
        rs.write("inputs/traffic-workload.yaml", yamlmini.dumps(wl) + "\n")

        outcomes: list[dict] = []
        releases: list[dict] = []
        live: list[dict] = []
        t0 = now_mono()
        for i in range(wl["n_arrivals"]):
            # 1) driver-enforced release of expired holdings (W5/C12)
            now = now_mono()
            for svc in list(live):
                if now >= svc["expiry"]:
                    rc = release_request(svc["rid"])
                    releases.append(
                        {
                            "request_id": svc["rid"],
                            "expiry_s": round(svc["expiry"] - t0, 4),
                            "release_s": round(now - t0, 4),
                            "release_latency_s": round(now - svc["expiry"], 4),
                            "rc": rc,
                        }
                    )
                    live.remove(svc)
            # 2) pacing: sequential; late arrivals recorded, never hidden
            target = t0 + wl["scheduled_s"][i]
            wait = target - now_mono()
            if wait > 0:
                time.sleep(wait)
            submit_wall = now_mono() - t0
            rid = e3_request_id(run_id, routing, spectrum, i)
            res = driver.submit(rid, hold_s=wl["hold_s"][i])
            active_wall = now_mono() - t0
            row = build_outcome_row(i, wl, rid, submit_wall, active_wall, res)
            outcomes.append(row)
            if row["terminal_state"] == "ACTIVE":
                live.append({"rid": rid, "expiry": active_wall + wl["hold_s"][i]})
            # incremental persistence (crash-resilient: last write survives;
            # a hard crash leaves an unsealed dir for reconciliation)
            _write_csv_rs(rs, "raw/outcomes.csv", OUTCOME_FIELDS, outcomes)
            _write_csv_rs(rs, "raw/release-log.csv", RELEASE_FIELDS, releases)

        # 3) drain: release all remaining (declared end-of-run behaviour)
        for svc in list(live):
            rc = release_request(svc["rid"])
            releases.append(
                {
                    "request_id": svc["rid"],
                    "expiry_s": round(svc["expiry"] - t0, 4),
                    "release_s": round(now_mono() - t0, 4),
                    "release_latency_s": round(now_mono() - svc["expiry"], 4),
                    "rc": rc,
                }
            )
            live.remove(svc)
        _write_csv_rs(rs, "raw/release-log.csv", RELEASE_FIELDS, releases)

        # 4) leak check (A5 step-07 precedent): zero live reservations
        remaining = live_reservations()
        rs.write_json(
            "raw/leak-check.json",
            {
                "live_remaining": len(remaining),
                "rows": remaining[:20],
                "clean": len(remaining) == 0,
            },
        )
        if remaining:
            raise CampaignError(
                f"leak check: {len(remaining)} live reservations remain "
                "after run-end release"
            )

        # 5) derived (pre-seal): E3 analysis on this single run
        rc, out, err = sh(
            [sys.executable, str(ANALYSIS_DIR / "e3_blocking.py"), str(rs.dir)],
            timeout=300,
        )
        rec("e3-analysis", ["e3_blocking.py", str(rs.dir)], rc, out + err)
        if rc != 0:
            raise CampaignError(f"E3 analysis failed: {err[-300:]}")

        finalize_run(
            rs,
            facts,
            traffic=traffic_facts(wl, cell),
            seed=seed,
            stochastic=True,
        )
        print(f"RUN PASSED: {rs.dir}")
        return 0
    except Exception as e:  # noqa: BLE001
        facts["failed_checks"].append(f"{type(e).__name__}: {e}")
        try:
            finalize_run(
                rs,
                facts,
                traffic=traffic_facts(wl, cell),
                seed=seed,
                stochastic=True,
                status="FAILED",
                reason=f"{type(e).__name__}: {e}",
            )
        except Exception as e2:  # noqa: BLE001
            print(f"FATAL: finalize failed: {e2}", file=sys.stderr)
        traceback.print_exc()
        return 1


# -------------------------------------------------------------------------- #
# E0: baseline & repeatability                                               #
# -------------------------------------------------------------------------- #


def e00_run(entry: dict, seed: int, root) -> int:
    run_id = run_id_for("EXP-P10-000", seed)
    checks = preconditions()
    require_ok(checks)
    start_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rs = RunStore.create(run_id, root=root, operator=OPERATOR, start_utc=start_utc)
    seq = [0]

    def rec(name, argv, rc, out):
        seq[0] += 1
        rs.record_command(seq[0], name, argv, rc, out)

    rid = checked_request_id(run_id, "svc", "E0-service")
    facts = base_facts(run_id, "EXP-P10-000", start_utc, rid, 0, 1)
    try:
        rs.write_json(
            "environment/preconditions.json",
            [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks],
        )
        driver = Driver()  # declared default policies (no cell patching)
        reset = reset_live_state()
        rs.write_json("raw/reset-state.json", reset)
        # fixed inputs (CATALOG.yaml EXP-P10-000): T-R1<->T-R4 bidirectional,
        # QPSK-32GBd-RX, slot 1, K=3, hold 3600 s (released at run end)
        res = driver.submit(rid, hold_s=3600, mode="QPSK-32GBd-RX", slot=1, k=3)
        # setup latency: RECEIVED -> ACTIVE from the authoritative event log
        setup_latency_ms = None
        mono = {
            e.get("new_state"): e.get("monotonic_timestamp") for e in (res.events or [])
        }
        if "RECEIVED" in mono and "ACTIVE" in mono:
            setup_latency_ms = round((mono["ACTIVE"] - mono["RECEIVED"]) * 1000.0, 3)
        # snapshots (ONOS topology/intents — authenticated; credentials never
        # written; emulator state). Snapshot failure = recorded failed_check,
        # run continues (core evidence = the admission result itself).
        snap = {"source": "ONOS 2.7 REST (authenticated)"}
        for key, path in (
            ("links", "/onos/v1/topology/links"),
            ("devices", "/onos/v1/topology/devices"),
            ("intents", "/onos/v1/intents"),
        ):
            try:
                snap[key] = http_json(f"{ONOS}{path}", auth=True)
            except Exception as e:  # noqa: BLE001
                snap[key] = {"error": str(e)}
                facts["failed_checks"].append(f"snapshot {key}: {e}")
        rs.write_json("snapshots/before-release", snap)
        try:
            rs.write_json(
                "snapshots/emulator-signals", http_json(f"{EMULATOR}/signals")
            )
        except Exception as e:  # noqa: BLE001
            facts["failed_checks"].append(f"emulator snapshot: {e}")
        # release at run end (declared; hold 3600 s never elapses)
        rc_rel = release_request(rid)
        facts["deviations"].append(
            f"service {rid} released at run end (rc={rc_rel}); hold_time 3600 "
            "s declared but not elapsed (no auto-teardown exists — W5)"
        )
        sel = res.selected
        qot = getattr(sel, "qot_result", None) if sel is not None else None
        roadms = getattr(getattr(sel, "path", None), "roadms", None) if sel else None
        payload = {
            "request_id": rid,
            "seed": seed,
            "final_state": res.final_state,
            "reason": res.reason,
            "route": "-".join(roadms) if roadms else None,
            "mode": getattr(sel, "mode", None) if sel else None,
            "slot": getattr(sel, "slot", None) if sel else None,
            "osnr_db": _qot_get(qot, "osnr_db"),
            "gsnr_db": _qot_get(qot, "gsnr_db"),
            "pre_fec_ber": _qot_get(qot, "pre_fec_ber"),
            "q_margin_db": _qot_get(qot, "q_margin_db"),
            "received_power_dbm": _qot_get(qot, "received_power_dbm"),
            "setup_latency_s": (setup_latency_ms / 1000.0)
            if setup_latency_ms is not None
            else None,
            "qot_result_raw": _qot_as_dict(qot),
            "hold_time_s": 3600,
            "released_rc": rc_rel,
        }
        rs.write_json("raw/e0-submit.json", payload)
        if res.final_state != "ACTIVE":
            raise CampaignError(
                f"baseline demand did not reach ACTIVE: {res.final_state} "
                f"({res.reason})"
            )
        finalize_run(rs, facts, seed=seed, stochastic=False)
        print(f"RUN PASSED: {rs.dir}")
        print("A7 REPRODUCTION (EXP-P10-000 seed 1): after all 3 seeds seal,")
        print(
            f"  python3 experiments/campaign/analysis/e0_repeatability.py "
            f"<seed1-dir> <seed2-dir> <seed3-dir>"
        )
        return 0
    except Exception as e:  # noqa: BLE001
        facts["failed_checks"].append(f"{type(e).__name__}: {e}")
        try:
            finalize_run(
                rs,
                facts,
                seed=seed,
                stochastic=False,
                status="FAILED",
                reason=f"{type(e).__name__}: {e}",
            )
        except Exception as e2:  # noqa: BLE001
            print(f"FATAL: finalize failed: {e2}", file=sys.stderr)
        traceback.print_exc()
        return 1


def _qot_as_dict(qot):
    if qot is None:
        return None
    if dataclasses.is_dataclass(qot):
        try:
            return dataclasses.asdict(qot)
        except Exception:  # noqa: BLE001
            pass
    if isinstance(qot, dict):
        return qot
    return {
        k: getattr(qot, k, None)
        for k in (
            "osnr_db",
            "gsnr_db",
            "q_margin_db",
            "pre_fec_ber",
            "received_power_dbm",
        )
    }


# -------------------------------------------------------------------------- #
# E1/E2: offline sweep seam + live layers                                    #
# -------------------------------------------------------------------------- #


def build_request_templates(modes, loadings=None) -> dict:
    """Production-shaped QoT request templates via the REAL builder
    (orchestrator.qot_client.QoTClient.build_request + topology_model —
    read-only library reuse). Templates carry the CANONICAL topology sha;
    the in-container executor rewrites it per variant (the worker verifies
    request.topology_sha256 == loaded topology — worker.py:264).

    candidate_path uses the production uid form (CandidatePath.
    qot_candidate_path(): "roadm R1", ... — ADR-002 §14.1 deviation 2);
    transceiver_mode uses config.transceiver_mode ("trx_type/trx_mode" —
    worker.py splits on "/"). Each entry carries executor metadata
    (path_id/mode/loading/roadms) BESIDE the request (never inside it —
    validate_request rejects unknown keys).

    `loadings` = [(name, [slot indices])] active-channel sets (A4
    dynamic-state precedent shape); None = baseline only."""
    from orchestrator import config as orch_config
    from orchestrator.qot_client import QoTClient
    from orchestrator.topology_model import get_topology

    topo = get_topology()
    client = QoTClient("http://unused")  # build_request does no network I/O
    all_cps = topo.candidate_paths("T-R1", "T-R4", k=8)
    cps_by_roadms = {tuple(cp.roadms): cp for cp in all_cps}
    groups = []
    for path_id, roadms in PATHS:
        cp = cps_by_roadms.get(tuple(roadms))
        if cp is None:
            raise CampaignError(
                f"path {path_id} {roadms} not among enumerated candidate "
                f"paths: {[list(c.roadms) for c in all_cps]}"
            )
        qot_path = cp.qot_candidate_path()
        reqs = []
        for mode in modes:
            for loading_name, slots in loadings or [("baseline", [])]:
                active = [
                    {
                        "frequency_hz": topo.slot_frequency_hz(s),
                        "slot_width_hz": orch_config.GRID_SLOT_WIDTH_HZ,
                        "transceiver": {
                            "trx_type": orch_config.TRX_TYPE,
                            "trx_mode": mode,
                        },
                        "tx_power_dbm": 0.0,
                    }
                    for s in slots
                ]
                req = client.build_request(
                    topo,
                    f"tmpl-{path_id}-{mode}-slot{REFERENCE_SLOT}-{loading_name}",
                    "T-R1",
                    "T-R4",
                    qot_path,
                    orch_config.transceiver_mode(mode),
                    REFERENCE_SLOT,
                    "bidirectional",
                    active,
                )
                reqs.append(
                    {
                        "path_id": path_id,
                        "mode": mode,
                        "loading": loading_name,
                        "roadms": list(roadms),
                        "direction": "bidirectional",
                        "request": req,
                    }
                )
        groups.append({"path_id": path_id, "requests": reqs})
    return {"policy_thresholds": dict(orch_config.POLICY), "path_groups": groups}


def run_sweep_executor(
    rs: RunStore,
    templates: dict,
    variants_root: Path,
    mode_set: bool,
    name: str = "sweep-executor",
) -> None:
    """E1/E2/E6 offline sweep INSIDE the pinned gnpy image (same image digest
    as the live worker — identity chain preserved). Bind mounts: campaign
    scripts (ro), run raw dir (rw), variant artifacts (ro)."""
    rs.write_json("raw/qot-sweep/requests.json", templates)
    argv = [
        "docker",
        "compose",
        "run",
        "--rm",
        # qot/ is baked at /app (WORKDIR) in the pinned image; a script-path
        # python puts /campaign (not WORKDIR) on sys.path — point at the
        # image's OWN qot/ (identity chain preserved; no mount/version drift).
        "-e",
        "PYTHONPATH=/app",
        "-v",
        f"{CAMPAIGN_DIR}:/campaign:ro",
        "-v",
        f"{rs.path('raw')}:/out",
        "-v",
        f"{variants_root}:/variants:ro",
        "gnpy",
        "python",
        "/campaign/e1_sweep_executor.py",
        "--requests",
        "/out/qot-sweep/requests.json",
        "--variants",
        "/variants",
        "--eqpt",
        "/lab/models/gnpy/eqpt_config.json",
        "--out",
        "/out",
        *([] if not mode_set else ["--mode-set"]),
    ]
    rc, out, err = sh(argv, timeout=2400)
    rs.record_command(1, name, argv, rc, out + err)
    if rc != 0:
        raise CampaignError(f"sweep executor failed: {err[-400:]}")


def generate_variants(rs: RunStore, levels_db) -> None:
    for lv in levels_db:
        d = rs.path(f"inputs/model-variants/level-{lv:g}")
        make_variant(CANONICAL_GNPY, d, DEFAULT_SPAN, loss_coef_delta_db=lv)


def e01_run(entry: dict, seed: int, root) -> int:
    run_id = run_id_for("EXP-P10-001", seed)
    checks = preconditions()
    require_ok(checks)
    start_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rs = RunStore.create(run_id, root=root, operator=OPERATOR, start_utc=start_utc)
    seq = [0]

    def rec(name, argv, rc, out):
        seq[0] += 1
        rs.record_command(seq[0], name, argv, rc, out)

    facts = base_facts(run_id, "EXP-P10-001", start_utc, run_id, 0, 1)
    try:
        rs.write_json(
            "environment/preconditions.json",
            [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks],
        )
        # --- layer (a): offline QoT feasibility sweep (real pinned worker) ---
        generate_variants(rs, E1_LEVELS_DB)
        templates = build_request_templates(E1_MODES)
        run_sweep_executor(
            rs, templates, rs.path("inputs/model-variants"), mode_set=False
        )

        # --- layer (b1): live BLOCKED_QOT via the DECLARED policy override ---
        # (min_q_margin_db=99 -> every candidate fails the QoT policy; real
        # pipeline, zero identity deviation)
        driver = Driver()
        policy = driver.policy_override(min_q_margin_db=99.0)
        rid = checked_request_id(run_id, "b1", "E1-b1")
        res = driver.submit(rid, hold_s=60, policy=policy)
        rs.write_json(
            "raw/b1-blocked-qot.json",
            {
                "request_id": rid,
                "final_state": res.final_state,
                "reason": res.reason,
                "expected": "BLOCKED_QOT",
                "match": res.final_state == "BLOCKED_QOT",
                "policy_override": policy,
            },
        )
        if res.final_state != "BLOCKED_QOT":
            facts["deviations"].append(
                f"b1: expected BLOCKED_QOT, got {res.final_state} (finding, "
                "recorded — never relabeled)"
            )
        # plan E1 step 6: the rejected path is ABSENT from ONOS intents
        try:
            intents = http_json(f"{ONOS}/onos/v1/intents", auth=True)
            rs.write_json("snapshots/b1-intents-after", intents)
        except Exception as e:  # noqa: BLE001
            facts["failed_checks"].append(f"b1 intents snapshot: {e}")

        # --- layers (b2/d): variant-worker live comparison (BD-2 gate) ---
        bd = bd_support()
        rs.write_json("environment/bd-support.json", bd)
        if bd["route_field"]:
            _e1_variant_worker_layers(rs, facts, rec, driver)
        else:
            facts["deviations"].append(
                "BD-2 absent in this checkout: layers b2/d (route-preference "
                "live comparison) skipped; layer (a)+(b1) stand alone"
            )

        # --- manifest stage BEFORE reanalysis (pilot precedent p9_pilot.py:
        # lifecycle create→collect→manifest→reanalyze→finalize; e1_sweep.py
        # reads algorithms.algorithm_config from manifest.yaml). No DB writes
        # happen between here and finalize (all submissions done), so the
        # pre-seal and sealed manifests are identical in every section the
        # analysis reads.
        pre_manifest = manifest_mod.build_manifest(REPO, facts)
        patch_seed(pre_manifest, seed, stochastic=False)
        rs.write_manifest(pre_manifest)

        # --- derived (pre-seal) ---
        rc, out, err = sh(
            [sys.executable, str(ANALYSIS_DIR / "e1_sweep.py"), str(rs.dir)],
            timeout=300,
        )
        rec("e1-analysis", ["e1_sweep.py", str(rs.dir)], rc, out + err)
        if rc != 0:
            raise CampaignError(f"E1 analysis failed: {err[-300:]}")
        finalize_run(rs, facts, seed=seed, stochastic=False)
        print(f"RUN PASSED: {rs.dir}")
        return 0
    except Exception as e:  # noqa: BLE001
        facts["failed_checks"].append(f"{type(e).__name__}: {e}")
        try:
            finalize_run(
                rs,
                facts,
                seed=seed,
                stochastic=False,
                status="FAILED",
                reason=f"{type(e).__name__}: {e}",
            )
        except Exception as e2:  # noqa: BLE001
            print(f"FATAL: finalize failed: {e2}", file=sys.stderr)
        traceback.print_exc()
        return 1


def _e1_variant_worker_layers(rs: RunStore, facts: dict, rec, driver) -> None:
    """Layers (b2) + (d): impaired-via-r2 variant worker on a scratch port;
    in-process config.QOT_WORKER + config.EXPECTED_TOPOLOGY_SHA256 patched
    to the variant (DECLARED DEVIATION — the A5/pilot in-process precedent;
    recorded in every manifest; no production file is modified).

    (b2) route=via-r2 at the most-degraded level -> expect BLOCKED_QOT;
         route=via-r3 -> expect feasible (the QoT-aware fallback).
    (d)  route=null under both declared routing policies -> selection
         divergence observation (BD-2 dual-route ranked list vs
         shortest_path's QoT-blind structural choice)."""
    from orchestrator import config as orch_config

    worst = max(E1_LEVELS_DB)
    vdir = rs.path(f"inputs/model-variants/level-{worst:g}")
    recd = json.loads((vdir / "delta-record.json").read_text())
    variant_sha = recd["variant"]["sha256"]

    # variant worker: plain `docker run` on the SAME pinned image, scratch
    # port (compose run would collide with the live worker's published port)
    name = f"p10-variant-worker-{rs.run_id}"
    rc, out, err = sh(
        [
            "docker",
            "run",
            "-d",
            "--name",
            name,
            "-p",
            f"127.0.0.1:{VARIANT_WORKER_PORT}:8077",
            "-v",
            f"{vdir}:/variant:ro",
            "-v",
            f"{EQPT_SRC.parent}:/eqpt:ro",
            "sdon-lab/gnpy:local",
            "python",
            "-m",
            "qot.worker_http",
            "--host",
            "0.0.0.0",
            "--port",
            "8077",
            "--eqpt",
            "/eqpt/eqpt_config.json",
            "--topology",
            "/variant/network.json",
        ],
        timeout=300,
    )
    rec(
        "variant-worker-run",
        ["docker run ... sdon-lab/gnpy:local (variant)"],
        rc,
        out + err,
    )
    if rc != 0:
        raise CampaignError(f"variant worker failed to start: {err[-300:]}")
    orig_worker = orch_config.QOT_WORKER
    orig_sha = orch_config.EXPECTED_TOPOLOGY_SHA256
    orig_qot = driver.pipeline.qot  # QoTClient captures base_url at construction
    try:
        # wait for the worker's self-reported identity to match the variant
        deadline = now_mono() + 180
        identity_ok = False
        while now_mono() < deadline:
            try:
                h = http_json(f"http://127.0.0.1:{VARIANT_WORKER_PORT}/health")
                if h.get("topology_sha256") == variant_sha:
                    identity_ok = True
                    break
            except Exception:  # noqa: BLE001
                time.sleep(2)
        rs.write_json(
            "raw/b2-variant-worker-identity.json",
            {
                "variant_sha256": variant_sha,
                "identity_matches": identity_ok,
                "level_db": worst,
            },
        )
        if not identity_ok:
            raise CampaignError("variant worker identity never matched the variant sha")

        # DECLARED DEVIATION: in-process identity patch (recorded).
        # QoTClient captures base_url AT CONSTRUCTION (default arg), so the
        # pipeline's client INSTANCE is swapped, not just the constant;
        # EXPECTED_TOPOLOGY_SHA256 is read at call time (build_request +
        # verify_worker_identity, admission.py:254) so the constant patch
        # covers those.
        from orchestrator.qot_client import QoTClient

        orch_config.QOT_WORKER = f"http://127.0.0.1:{VARIANT_WORKER_PORT}"
        orch_config.EXPECTED_TOPOLOGY_SHA256 = variant_sha
        driver.pipeline.qot = QoTClient(f"http://127.0.0.1:{VARIANT_WORKER_PORT}")
        facts["deviations"].append(
            "variant-worker layers: pipeline QoTClient instance swapped to "
            "the variant worker + EXPECTED_TOPOLOGY_SHA256 patched "
            f"in-process to the variant (level {worst:g} dB; sha "
            f"{variant_sha[:12]}...); recorded per A5/pilot in-process "
            "precedent; no production file modified"
        )

        for route, expect in (("via-r2", "BLOCKED_QOT"), ("via-r3", "ACTIVE")):
            rid = checked_request_id(rs.run_id, f"b2-{route}", "E1-b2")
            res = driver.submit(rid, hold_s=60, route=route)
            rs.write_json(
                f"raw/b2-{route}.json",
                {
                    "route": route,
                    "final_state": res.final_state,
                    "reason": res.reason,
                    "expected": expect,
                    "match": res.final_state == expect,
                },
            )
            if res.final_state == "ACTIVE":
                release_request(rid)
            if res.final_state != expect:
                facts["deviations"].append(
                    f"b2 {route}: expected {expect}, got {res.final_state} "
                    "(finding, recorded)"
                )

        # (d) route=null under both policies: selection divergence
        for policy_name in ("qot_aware_k", "shortest_path"):
            driver.set_cell(policy_name, "first_fit")
            rid = checked_request_id(rs.run_id, f"d-{policy_name}", "E1-d")
            res = driver.submit(rid, hold_s=60, route=None)
            sel = res.selected
            roadms = (
                getattr(getattr(sel, "path", None), "roadms", None) if sel else None
            )
            rs.write_json(
                f"raw/d-{policy_name}.json",
                {
                    "routing_policy": policy_name,
                    "final_state": res.final_state,
                    "selected_route": "-".join(roadms) if roadms else None,
                    "reason": res.reason,
                },
            )
            if res.final_state == "ACTIVE":
                release_request(rid)
        driver.set_cell("qot_aware_k", "first_fit")  # restore declared default
    finally:
        orch_config.QOT_WORKER, orch_config.EXPECTED_TOPOLOGY_SHA256 = (
            orig_worker,
            orig_sha,
        )
        driver.pipeline.qot = orig_qot
        sh(["docker", "rm", "-f", name], timeout=120)


def e02_run(entry: dict, seed: int, root) -> int:
    run_id = run_id_for("EXP-P10-002", seed)
    checks = preconditions()
    require_ok(checks)
    start_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rs = RunStore.create(run_id, root=root, operator=OPERATOR, start_utc=start_utc)
    seq = [0]

    def rec(name, argv, rc, out):
        seq[0] += 1
        rs.record_command(seq[0], name, argv, rc, out)

    facts = base_facts(run_id, "EXP-P10-002", start_utc, run_id, 0, 1)
    try:
        rs.write_json(
            "environment/preconditions.json",
            [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks],
        )
        # offline: 5 modes x both paths x E1 levels (E1's variant seam)
        generate_variants(rs, E1_LEVELS_DB)
        templates = build_request_templates(E2_MODES)
        run_sweep_executor(
            rs, templates, rs.path("inputs/model-variants"), mode_set=True
        )
        # live: fixed-mode submissions (one per declared mode) + adaptive
        driver = Driver()
        live_runs = []
        for mode in E2_MODES:
            rid = checked_request_id(run_id, f"fx-{mode}", "E2-fixed-mode")
            res = driver.submit(rid, hold_s=60, mode=mode)
            live_runs.append(
                {
                    "request_id": rid,
                    "adaptive": False,
                    "mode_requested": mode,
                    "selected_mode": getattr(
                        getattr(res, "selected", None), "mode", None
                    ),
                    "final_state": res.final_state,
                    "path": "via-r2",
                    "level_db": 0.0,
                }
            )
            if res.final_state == "ACTIVE":
                release_request(rid)
        rid = checked_request_id(run_id, "adaptive", "E2-adaptive")
        res = driver.submit(rid, hold_s=60, mode=None)  # first-feasible MODE_ORDER
        live_runs.append(
            {
                "request_id": rid,
                "adaptive": True,
                "mode_requested": None,
                "selected_mode": getattr(getattr(res, "selected", None), "mode", None),
                "final_state": res.final_state,
                "path": "via-r2",
                "level_db": 0.0,
            }
        )
        if res.final_state == "ACTIVE":
            release_request(rid)
        rs.write_json("raw/live-mode-runs.json", {"runs": live_runs})
        # derived (pre-seal)
        rc, out, err = sh(
            [sys.executable, str(ANALYSIS_DIR / "e2_modes.py"), str(rs.dir)],
            timeout=300,
        )
        rec("e2-analysis", ["e2_modes.py", str(rs.dir)], rc, out + err)
        if rc != 0:
            raise CampaignError(f"E2 analysis failed: {err[-300:]}")
        finalize_run(rs, facts, seed=seed, stochastic=False)
        print(f"RUN PASSED: {rs.dir}")
        return 0
    except Exception as e:  # noqa: BLE001
        facts["failed_checks"].append(f"{type(e).__name__}: {e}")
        try:
            finalize_run(
                rs,
                facts,
                seed=seed,
                stochastic=False,
                status="FAILED",
                reason=f"{type(e).__name__}: {e}",
            )
        except Exception as e2:  # noqa: BLE001
            print(f"FATAL: finalize failed: {e2}", file=sys.stderr)
        traceback.print_exc()
        return 1


# -------------------------------------------------------------------------- #
# E4: fiber cut & restoration (A5 driver reuse — pilot precedent)            #
# -------------------------------------------------------------------------- #


def load_driver(staging: Path):
    """Pilot load_driver precedent: import the A5 driver by path and
    redirect its EVIDENCE_ROOT — its own code is NEVER edited."""
    spec = importlib.util.spec_from_file_location("a5_run_restoration", DRIVER_SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.EVIDENCE_ROOT = staging
    return mod


def build_e4_timeline(
    meas: dict, seed_label: str, success, failure_reason=None
) -> dict:
    """Pure mapping: A5 measurement.json (pilot shape) -> raw/e4-timeline.json
    (e4_restoration.py schema v1). mono_ns-only arithmetic (§2.5)."""
    ts = meas.get("timestamps", {}) or {}
    derived = meas.get("derived", {}) or {}
    svc = meas.get("service", {}) or {}
    return {
        "seed_label": seed_label,
        "success": success,
        "failure_reason": failure_reason,
        "t_inject_mono_ns": (ts.get("t_fault_injected") or {}).get("mono_ns"),
        "intervals_ms": {
            "detection": derived.get("detection_time_ms"),
            "computation": derived.get("computation_time_ms"),
            "provisioning": derived.get("restoration_provisioning_time_ms"),
            "total": derived.get("total_restoration_time_ms"),
            "interruption_probe": derived.get("service_interruption_duration_ms"),
        },
        "path_stretch": meas.get("path_stretch"),
        "path_stretch_note": "DATA_DICTIONARY §2.3 (canonical via-r2->via-r3 "
        "reference; None when the driver does not report it — never fabricated)",
        "affected_services": 1,
        "fault_id": meas.get("fault_id"),
        "restored_route": svc.get("route"),
        "timestamps_raw": ts,
    }


def e04_run(entry: dict, seed: int, root) -> int:
    run_id = run_id_for("EXP-P10-004", seed)
    checks = preconditions()
    require_ok(checks)
    start_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rs = RunStore.create(run_id, root=root, operator=OPERATOR, start_utc=start_utc)
    seq = [0]

    def rec(name, argv, rc, out):
        seq[0] += 1
        rs.record_command(seq[0], name, argv, rc, out)

    rid = checked_request_id(run_id, "svc", "E4-service")
    facts = base_facts(run_id, "EXP-P10-004", start_utc, rid, 0, 1)
    stack_up = False
    try:
        rs.write_json(
            "environment/preconditions.json",
            [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks],
        )
        # phase8b stack (A5 TASK-A5-002 precedent; restoration needs the
        # probe-host artifact variant)
        rc, out, err = sh(["bash", str(STACK_SH), "up"], timeout=1200)
        rec("phase8b-stack-up", ["phase8b_stack.sh", "up"], rc, out + err)
        if rc != 0:
            raise CampaignError(f"phase8b stack up failed: {err[-300:]}")
        stack_up = True
        # fresh-state guard: release any live services (documented CLI) +
        # clear failed-resource marks BEFORE the driver's own reset guard
        reset = reset_live_state()
        rs.write_json("raw/reset-state.json", reset)
        # A5 driver cases IN-PROCESS, pilot-verified sequence reset ->
        # baseline -> run (the driver CREATES the baseline service; its own
        # code is NEVER edited — EVIDENCE_ROOT redirected to staging)
        staging = rs.path("raw/a5-driver-staging")
        staging.mkdir(parents=True, exist_ok=True)
        drv = load_driver(staging)
        stamp = run_id.rsplit("-", 1)[-1]

        def drv_case(name, extra):
            buf = io.StringIO()
            try:
                with redirect_stdout(buf):
                    rc_c = drv.main(["--runstamp", stamp] + extra)
            except SystemExit as e:  # noqa: BLE001
                rc_c = int(e.code or 0)
            rec(
                f"a5-driver-{name}",
                ["run_restoration.py", "--runstamp", stamp] + extra,
                rc_c,
                buf.getvalue(),
            )
            return rc_c

        rc_reset = drv_case("reset", ["reset"])
        rc_base = (
            drv_case("baseline", ["baseline", "--request-id", rid])
            if rc_reset == 0
            else 1
        )
        rc_drv = drv_case("run", ["run", "--request-id", rid]) if rc_base == 0 else -1
        if rc_base != 0:
            raise CampaignError(
                f"A5 driver baseline case failed (rc={rc_base}) — restoration "
                "sequence aborted; evidence preserved"
            )
        # ingest: driver output tree + measurement.json extraction
        ingest_driver_output(rs, staging, stamp)
        meas_path = _find_measurement(rs, staging, stamp)
        meas = json.loads(meas_path.read_text()) if meas_path else {}
        restored = _ledger_reached(rs, rid)
        success = bool(rc_drv == 0 and restored)
        tl = build_e4_timeline(
            meas,
            f"s{seed}",
            success,
            None if success else f"driver rc={rc_drv}; restored={restored}",
        )
        rs.write_json("raw/e4-timeline.json", tl)
        # teardown hygiene: baseline release + phase8b down + canonical restore
        release_request(rid)
        if stack_up:
            rc2, out2, err2 = sh(["bash", str(STACK_SH), "down"], timeout=600)
            rec("phase8b-stack-down", ["phase8b_stack.sh", "down"], rc2, out2 + err2)
            rc3, out3, err3 = sh(["./scripts/labctl", "up"], timeout=1200)
            rec("canonical-stack-restore", ["labctl up"], rc3, out3 + err3)
            # Canonical stack = compose + adapter: the adapter process serves
            # BOTH 8080 (mnoptical REST) and 8090 (northbound) — `labctl up`
            # alone leaves the lab's precondition surface down, and the NEXT
            # seed's precondition gate (which runs before its own phase8b
            # stack-up) fails (E4 seed=2, TASK-A6-005 window 5).
            rc4, out4, err4 = sh(["./scripts/labctl", "adapter", "up"], timeout=600)
            rec("canonical-adapter-restore", ["labctl adapter up"], rc4, out4 + err4)
            if rc3 != 0 or rc4 != 0:
                facts["failed_checks"].append(
                    f"canonical stack restore failed: compose rc={rc3} "
                    f"{err3[-200:]}; adapter rc={rc4} {err4[-200:]}"
                )
        # derived (pre-seal)
        rc, out, err = sh(
            [sys.executable, str(ANALYSIS_DIR / "e4_restoration.py"), str(rs.dir)],
            timeout=300,
        )
        rec("e4-analysis", ["e4_restoration.py", str(rs.dir)], rc, out + err)
        if rc != 0:
            raise CampaignError(f"E4 analysis failed: {err[-300:]}")
        finalize_run(
            rs,
            facts,
            seed=seed,
            stochastic=False,
            status="PASSED" if success else "FAILED",
            reason=None
            if success
            else "restoration did not complete "
            "(A5 criteria not met — FAILED evidence preserved, "
            "Phase 8/9 precedent)",
        )
        print(f"RUN {'PASSED' if success else 'FAILED (preserved)'}: {rs.dir}")
        return 0 if success else 1
    except Exception as e:  # noqa: BLE001
        facts["failed_checks"].append(f"{type(e).__name__}: {e}")
        try:
            finalize_run(
                rs,
                facts,
                seed=seed,
                stochastic=False,
                status="FAILED",
                reason=f"{type(e).__name__}: {e}",
            )
        except Exception as e2:  # noqa: BLE001
            print(f"FATAL: finalize failed: {e2}", file=sys.stderr)
        if stack_up:
            sh(["bash", str(STACK_SH), "down"], timeout=600)
        traceback.print_exc()
        return 1


def ingest_driver_output(rs: RunStore, staging: Path, stamp: str) -> None:
    """Copy the A5 driver's evidence tree into raw/a5-driver/ (verbatim —
    the driver's own layout is evidence; pilot ingest precedent)."""
    import shutil

    src = staging / stamp
    if not src.is_dir():
        src = staging  # some driver versions write flat
    dst = rs.path("raw/a5-driver")
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        if item.is_dir():
            shutil.copytree(item, dst / item.name, dirs_exist_ok=True)
        else:
            shutil.copy2(item, dst / item.name)


def _find_measurement(rs: RunStore, staging: Path, stamp: str):
    for cand in (
        staging / stamp / "measurement.json",
        staging / "measurement.json",
        rs.path("raw/a5-driver") / "measurement.json",
    ):
        if cand.exists():
            return cand
    hits = sorted(staging.rglob("measurement.json"))
    return hits[0] if hits else None


def _ledger_reached(rs: RunStore, rid: str) -> bool:
    """Did the service reach RESTORED in the authoritative ledger?"""
    try:
        from orchestrator import config as orch_config
        from orchestrator.store import Store

        st = Store(orch_config.DEFAULT_DB_PATH)
        states = {e.get("new_state") for e in st.list_events(request_id=rid)}
        return "RESTORED" in states
    except Exception:  # noqa: BLE001
        return False


# -------------------------------------------------------------------------- #
# E6: model consistency & sensitivity                                        #
# -------------------------------------------------------------------------- #


def e06_run(entry: dict, seed: int, root) -> int:
    run_id = run_id_for("EXP-P10-006", seed)
    checks = preconditions()
    require_ok(checks)
    start_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rs = RunStore.create(run_id, root=root, operator=OPERATOR, start_utc=start_utc)
    seq = [0]

    def rec(name, argv, rc, out):
        seq[0] += 1
        rs.record_command(seq[0], name, argv, rc, out)

    facts = base_facts(run_id, "EXP-P10-006", start_utc, run_id, 0, 1)
    try:
        rs.write_json(
            "environment/preconditions.json",
            [{"name": n, "ok": ok, "detail": d} for n, ok, d in checks],
        )
        # --- GNPy side: baseline + sensitivity variant (+0.1 dB/km on
        # L-R2-R4 = +8 dB total on the 80 km span; A4 spike precedent rate) ---
        vdir = rs.path("inputs/model-variants/sensitivity-fiber-loss")
        make_variant(CANONICAL_GNPY, vdir, DEFAULT_SPAN, loss_coef_delta_db=8.0)
        (vdir / "scenario.json").write_text(
            json.dumps(
                {
                    "scenario": "fiber_loss_plus_0.1dB_per_km",
                    "rate_db_per_km": 0.1,
                    "span_km": 80.0,
                    "precedent": "evidence/spikes/gnpy-v3/sensitivity/",
                },
                indent=1,
            )
        )
        loadings = [
            ("baseline", []),
            ("1-active", [2]),
            ("3-active", [2, 3, 4]),
        ]  # A4 dynamic-state precedent; candidate keeps slot 1
        templates = build_request_templates(E2_MODES, loadings=loadings)
        # baseline scenario = canonical fixture (level-0 control); sensitivity
        # = the variant. Executor evaluates both through the same seam.
        base_dir = rs.path("inputs/model-variants/baseline")
        make_variant(CANONICAL_GNPY, base_dir, DEFAULT_SPAN, loss_coef_delta_db=0.0)
        (base_dir / "scenario.json").write_text(
            json.dumps({"scenario": "baseline"}, indent=1)
        )
        variants_root = rs.path("inputs/model-variants")
        run_sweep_executor(
            rs, templates, variants_root, mode_set=False, name="e6-gnpy-executor"
        )
        # fold executor variant files into raw/gnpy/evals.json (matched-pair
        # input for e6_crossmodel.py)
        _fold_gnpy_evals(rs)

        # --- mnoptical side: harness mn net (adapter DOWN — two nets cannot
        # coexist, OVS bridge names in the shared netns; experiments/README
        # sequencing rule). Proven primitives only: diamond_runtime's own
        # build/read surface (fault_inject precedent). Scope declared:
        # explicit lightpath_create on the canonical artifact, baseline
        # loading, T-R4 monitor ch1. ---
        mn_ok = _e6_mn_session(rs, rec, facts)

        # --- derived (pre-seal) + finalize ---
        if mn_ok:
            rc, out, err = sh(
                [sys.executable, str(ANALYSIS_DIR / "e6_crossmodel.py"), str(rs.dir)],
                timeout=300,
            )
            rec("e6-analysis", ["e6_crossmodel.py", str(rs.dir)], rc, out + err)
            if rc != 0:
                raise CampaignError(f"E6 analysis failed: {err[-300:]}")
            finalize_run(rs, facts, seed=seed, stochastic=False)
            print(f"RUN PASSED: {rs.dir}")
            return 0
        reason = (
            "E6 incomplete: mnoptical harness session pending/failed — "
            "procedure recorded in raw/mnoptical/PROCEDURE.md; FAILED "
            "evidence preserved (Phase 8/9 precedent); re-run E6 after the "
            "session (new run id; GNPy side re-runs cheaply)"
        )
        finalize_run(
            rs, facts, seed=seed, stochastic=False, status="FAILED", reason=reason
        )
        print(f"RUN FAILED (preserved): {rs.dir}\n  {reason}")
        return 1
    except Exception as e:  # noqa: BLE001
        facts["failed_checks"].append(f"{type(e).__name__}: {e}")
        try:
            finalize_run(
                rs,
                facts,
                seed=seed,
                stochastic=False,
                status="FAILED",
                reason=f"{type(e).__name__}: {e}",
            )
        except Exception as e2:  # noqa: BLE001
            print(f"FATAL: finalize failed: {e2}", file=sys.stderr)
        traceback.print_exc()
        return 1


def _fold_gnpy_evals(rs: RunStore) -> None:
    """Executor writes raw/qot-sweep/<variant>.json (one per variant dir);
    E6's analysis input is raw/gnpy/evals.json (flat matched-pair list).
    Fold + scenario-tag. Variant dirs are NOT necessarily level-* (E6 uses
    baseline / sensitivity-*), so glob every executor output, skip the
    request template, and take the scenario from the variant's scenario.json
    (falling back to the dir name)."""
    sweep_dir = rs.path("raw/qot-sweep")
    evals = []
    for f in sorted(sweep_dir.glob("*.json")):
        if f.name == "requests.json":
            continue
        doc = json.loads(f.read_text())
        vname = (doc.get("variant") or {}).get("name") or f.stem
        scenario = vname
        sc_file = rs.path("inputs/model-variants", vname, "scenario.json")
        if sc_file.exists():
            scenario = json.loads(sc_file.read_text()).get("scenario", vname)
        for e in doc.get("evaluations", []):
            # key normalization for e6_crossmodel (E6-only consumer; E1/E2
            # analyses read the raw sweep files directly): executor emits
            # 'loading' + 'route' + node-list 'path'; the analysis keys on
            # scenario/path(route)/direction/mode/spectral_loading. Node
            # list preserved under 'nodes'.
            evals.append(
                {
                    **e,
                    "scenario": scenario,
                    "nodes": e.get("path"),
                    "path": e.get("route", e.get("path")),
                    "spectral_loading": e.get("loading"),
                }
            )
    rs.write_json("raw/gnpy/evals.json", {"evaluations": evals})


def _e6_mn_session(rs: RunStore, rec, facts) -> bool:
    """mnoptical monitor session via the harness's proven primitives.
    Adapter stack DOWN first (two mn nets cannot coexist — shared host netns),
    session runs INSIDE the pinned emulator image (host python has no
    mininet; Phase-8 COMMANDS.md §2 docker-run pattern), canonical adapter
    restored after. Returns True on success."""
    procedure = rs.path("raw/mnoptical/PROCEDURE.md")
    procedure.parent.mkdir(parents=True, exist_ok=True)
    procedure.write_text(
        "# E6 mnoptical session procedure (fault_inject architecture)\n\n"
        "1. `./scripts/labctl adapter down`  (adapter DOWN — OVS bridge names\n"
        "   R1..R4 live in the shared host netns; two mn nets cannot coexist;\n"
        "   Phase-8 COMMANDS.md §2 hard sequencing)\n"
        "2. mn session — inside the pinned emulator image (host python has no\n"
        "   mininet), diamond_runtime primitives, pilot docker-run pattern:\n"
        "   - `dr.ovs_preflight(); cleanup(); scrub_lab_veths()`\n"
        "   - `net = dr.build_net(dr.load_artifact()); net.start()`\n"
        "   - `dr.lightpath_create(net); sleep(2)` (build_net does NOT\n"
        "     establish the lightpath — pilot cmd_all precedent)\n"
        "   - `dr.read_monitor(dr.mon_by_name(net, 'T-R4-monitor'))`\n"
        "3. `./scripts/labctl adapter up` (restore the live stack)\n\n"
        "Declared scope: baseline loading, explicit lightpath_create on the\n"
        "canonical artifact, T-R4\n"
        "ch1 (via-r3 + multi-channel mn reads = follow-up task; recorded in\n"
        "unmatched-keys.json by the analysis).\n"
    )
    swapped = False
    try:
        rc, out, err = sh(["./scripts/labctl", "adapter", "down"], timeout=600)
        rec("adapter-down", ["labctl adapter down"], rc, out + err)
        if rc != 0:
            raise CampaignError(f"labctl adapter down failed: {err[-300:]}")
        swapped = True
        # session in the emulator image context (pilot mount set; the script
        # ships in the campaign dir, experiments/ is mounted ro at /lab)
        argv = [
            "docker",
            "run",
            "--rm",
            "--privileged",
            "--network",
            "host",
            "-v",
            "/var/run/openvswitch:/var/run/openvswitch",
            "-v",
            f"{REPO / 'topology'}:/lab/topology:ro",
            "-v",
            f"{REPO / 'emulation'}:/lab/emulation:ro",
            "-v",
            f"{REPO / 'experiments'}:/lab/experiments:ro",
            "--entrypoint",
            "python3",
            "sdon-lab/optical-emulator:local",
            "/lab/experiments/campaign/e6_mn_session.py",
        ]
        rc, out, err = sh(argv, timeout=900)
        rec(
            "e6-mn-session",
            ["e6_mn_session.py (docker run, emulator image)"],
            rc,
            out + err,
        )
        if rc != 0:
            raise CampaignError(f"e6 mn session failed: {err[-300:]}")
        if "===E6-MON-BEGIN===" not in out:
            raise CampaignError("e6 mn session output lacks monitor markers")
        mon = json.loads(
            out.split("===E6-MON-BEGIN===", 1)[1].split("===E6-MON-END===", 1)[0]
        )
        if "error" in mon:
            raise CampaignError(f"monitor read failed: {mon['error']}")
        # hollow-read guard: an empty signal set (lightpath not lit) must
        # never seal as a PASSED run with null mn values
        ch1 = mon.get("ch1") or {}
        if ch1.get("osnr_db") is None:
            raise CampaignError(
                f"monitor ch1 carries no signal (raw={mon}) — lightpath not lit?"
            )
        rs.write_json(
            "raw/mnoptical/monitors.json",
            {
                "monitors": [
                    {
                        "scenario": "baseline",
                        "path": "via-r2",
                        "direction": "bidirectional",
                        "mode": "channel-level (monitors are per-channel — "
                        "transceiver-mode dimension declared N/A, model-scope "
                        "difference; matched against the canonical fixed mode "
                        "QPSK-32GBd-RX)",
                        "spectral_loading": "baseline",
                        "osnr_db": (mon.get("ch1") or {}).get("osnr_db"),
                        "gosnr_db": (mon.get("ch1") or {}).get("gosnr_db"),
                    }
                ],
                "raw": mon,
                "session": "diamond_runtime primitives in the pinned emulator "
                "image (Phase-8 COMMANDS.md §2 pattern)",
            },
        )
        return True
    except Exception as e:  # noqa: BLE001
        facts["deviations"].append(f"mnoptical session failed: {e} (procedure stands)")
        return False
    finally:
        if swapped:
            rc, out, err = sh(["./scripts/labctl", "adapter", "up"], timeout=600)
            rec("adapter-up-restore", ["labctl adapter up"], rc, out + err)
            if rc != 0:
                facts["failed_checks"].append(
                    f"canonical adapter restore after mn session failed: {err[-200:]}"
                )


# -------------------------------------------------------------------------- #
# Entry point                                                                #
# -------------------------------------------------------------------------- #

DISPATCH = {
    "EXP-P10-000": ("E0 baseline & repeatability", e00_run),
    "EXP-P10-001": ("E1 impairment-aware routing", e01_run),
    "EXP-P10-002": ("E2 modulation adaptation", e02_run),
    "EXP-P10-003": ("E3 contention & blocking", e3_traffic_run),
    "EXP-P10-004": ("E4 fiber cut & restoration", e04_run),
    "EXP-P10-006": ("E6 model consistency & sensitivity", e06_run),
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        epilog="EXP-P10-005 (E5) and EXP-P10-007 (E7) are declared OUT — "
        "no execution (CATALOG.yaml).",
    )
    ap.add_argument("--catalog", help="catalog ID (e.g. EXP-P10-000)")
    ap.add_argument("--seed", type=int, help="declared seed / run-identity label")
    ap.add_argument("--level", type=float, help="E3 offered load (Erlangs)")
    ap.add_argument(
        "--routing",
        choices=("qot_aware_k", "shortest_path"),
        help="E3 cell routing policy (default: reference arm)",
    )
    ap.add_argument(
        "--spectrum",
        choices=("first_fit", "least_loaded"),
        help="E3 cell spectrum policy (default: reference arm)",
    )
    ap.add_argument(
        "--root",
        default="evidence/runs",
        help="run-store root (default evidence/runs; tmpdirs in tests)",
    )
    ap.add_argument("--list", action="store_true", help="print the catalog summary")
    args = ap.parse_args(argv)

    if args.list:
        cat = load_catalog()
        for eid, e in sorted(cat["experiments"].items()):
            print(f"{eid}  [{e['status']}]  {e['question']}")
        return 0

    if not args.catalog or args.seed is None:
        ap.error("--catalog and --seed required (or --list)")
    if args.catalog not in DISPATCH:
        entry_status = None
        try:
            entry_status = (
                load_catalog()["experiments"].get(args.catalog, {}).get("status")
            )
        except Exception:  # noqa: BLE001
            pass
        raise SystemExit(
            f"{args.catalog}: no execution wiring (catalog status: "
            f"{entry_status}). OUT experiments have no runner by design."
        )
    name, fn = DISPATCH[args.catalog]

    if args.catalog == "EXP-P10-003":
        if args.level is None:
            ap.error("EXP-P10-003 requires --level (Erlangs; CATALOG levels {6, 9})")
        routing = args.routing or E3_REFERENCE_ARM[0]
        spectrum = args.spectrum or E3_REFERENCE_ARM[1]
        return fn(None, args.seed, args.level, routing, spectrum, args.root)
    return fn(None, args.seed, args.root)


if __name__ == "__main__":
    sys.exit(main())
