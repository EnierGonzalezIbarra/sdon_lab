#!/usr/bin/env python3
"""phase10-prep evidence generator — TASK-A5-004 admission hard guard.

Appends the demonstration evidence for the systematic-error hard guard
(A7 G10 review finding 3) under evidence/phase10-prep/ WITHOUT touching the
TASK-A5-003 artifacts:

  a5-004-systematic-halt.json  (a) systematic identical-error burst: requests
                                 below the threshold keep BLOCKED_QOT (current
                                 behaviour); at SYSTEMATIC_QOT_ERROR_STREAK
                                 consecutive requests the pipeline HALTs with
                                 SystematicQoTError naming the error class +
                                 an example — the HALTing request is recorded
                                 BLOCKED_INVALID (forced record), NEVER
                                 BLOCKED_QOT.
                              (b) divergent errors -> BLOCKED_QOT as today.
                              (c) all-green -> ACTIVE, guard silent.

NO lab, NO Docker, NO campaign runs: the admission pipeline runs IN-PROCESS on
a REAL Store (tmpdir DB) with declared stub stand-ins for the adapter transport.
The campaign-1 failure mode is reproduced through the REAL QoT request contract
(qot/contract.py, applied by the REAL QoTClient.build_request): a 66-char
request id fails the 64-char contract exactly as the campaign-1 harness bug
did. The contract itself and the request-id convention are NOT touched (A6
owns the runner-side id fix).

Usage:  python3 orchestrator/experiments/make_hard_guard_evidence.py
        (writes evidence/phase10-prep/a5-004-systematic-halt.json + appends
         its README section; idempotent)
"""

from __future__ import annotations

import contextlib
import json
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from orchestrator import config  # noqa: E402
from orchestrator.admission import (  # noqa: E402
    AdmissionPipeline,
    ServiceRequest,
    SystematicQoTError,
)
from orchestrator.qot_client import QoTClient, QoTError  # noqa: E402
from orchestrator.store import Store  # noqa: E402

OUT = REPO / "evidence" / "phase10-prep"
MARKER = "<!-- a5-004-hard-guard -->"


# --------------------------------------------------------------------------- #
# Declared stub stand-ins (transport only — decisions are the real code).      #
# --------------------------------------------------------------------------- #


class OfflineQoT:
    """QoT stand-in with the transport leg declared offline. build_request is
    the REAL QoTClient.build_request (the REAL contract check — a 66-char
    request_id fails it with the campaign-1 violation); evaluate returns the
    declared feasible result instead of POSTing (no lab)."""

    def __init__(self):
        self.client = QoTClient()

    def verify_worker_identity(self):
        return True, "stub (offline hard-guard demo — no lab)"

    def build_request(self, *args, **kwargs):
        return self.client.build_request(*args, **kwargs)

    def evaluate(self, req):
        return {
            "feasible": True,
            "osnr_db": 21.9,  # the real diamond figure (synthetic here)
            "gsnr_db": None,
            "pre_fec_ber": None,
            "q_margin_db": None,  # OSNR-only: nulls-semantic, never fabricated
            "received_power_dbm": -20.0,
            "rejection_reasons": [],
        }


class DivergentQoT:
    """build_request raises DIFFERENT error classes for different candidates
    (keyed on the candidate path) — within-request divergence that must never
    count as systematic."""

    def verify_worker_identity(self):
        return True, "stub (offline hard-guard demo — no lab)"

    def build_request(
        self,
        topo,
        request_id,
        source,
        destination,
        candidate_path,
        mode,
        slot,
        directionality,
        active_spectrum,
    ):
        if "roadm R2" in candidate_path:
            raise ValueError("QoT request contract violation: ['synthetic A']")
        raise QoTError("worker HTTP 500: synthetic divergence B")

    def evaluate(self, req):
        raise AssertionError("unreachable: build_request always raises")


class StubAdapter:
    """Transport stand-in: reports PROVISIONED; records submit_path calls
    (only the all-green path ever reaches it)."""

    def __init__(self):
        self.submits: list[dict] = []

    @contextlib.contextmanager
    def serialized_provisioning(self):
        yield

    def submit_path(self, cid, source, destination, slot, route=None):
        self.submits.append({"cid": cid, "slot": slot, "route": route})
        return 202, {"correlation_id": cid}

    def wait_for_terminal(self, cid, timeout=None, poll=None):
        return {"state": "PROVISIONED", "verify": {"signal": True}, "cid": cid}

    def verify_emulator_path(self, record, state_dump=None):
        return True, "stub verified (in-process demo — no lab)"


def _long_id(i: int) -> str:
    """A 66-char request id — the campaign-1 harness bug: the QoT contract
    allows 64 chars (REQUEST_ID_PATTERN ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$)."""
    prefix = f"guard-{i}-"
    return prefix + "x" * (66 - len(prefix))


def _req(rid: str) -> ServiceRequest:
    return ServiceRequest(source="T-R1", destination="T-R4", request_id=rid)


# --------------------------------------------------------------------------- #
# Demonstrations                                                               #
# --------------------------------------------------------------------------- #


def demo_systematic_burst(store: Store) -> dict:
    """(a) The campaign-1 failure mode, offline: every candidate evaluation of
    every request raises the IDENTICAL contract violation."""
    pipe = AdmissionPipeline(store, qot=OfflineQoT(), adapter=StubAdapter())
    limit = config.SYSTEMATIC_QOT_ERROR_STREAK
    below = []
    for i in range(limit - 1):
        rid = _long_id(i)
        r = pipe.run(_req(rid))
        below.append(
            {
                "request_id": rid,
                "final_state": r.final_state,
                "reason": r.reason,
                "qot_error_rows_recorded": len(store.list_qot_evaluations(rid)),
            }
        )
    halt_rid = _long_id(limit - 1)
    halted = None
    try:
        pipe.run(_req(halt_rid))
    except SystematicQoTError as e:
        halted = {
            "request_id": halt_rid,
            "error_class": type(e).__name__,
            "diagnostic": str(e),
        }
    row = store.get_request(halt_rid)
    states = [e["new_state"] for e in store.list_events(request_id=halt_rid)]
    return {
        "threshold": limit,
        "requests_below_threshold": below,
        "halt": halted,
        "halt_request_record": {
            "state": row["state"],
            "reason": row["reason"],
            "event_states": states,
            "blocked_qot_recorded": "BLOCKED_QOT" in states,
        },
    }


def demo_divergent(store: Store) -> dict:
    """(b) Divergent errors (different classes across candidates in the same
    request): BLOCKED_QOT as today — never a HALT."""
    pipe = AdmissionPipeline(store, qot=DivergentQoT(), adapter=StubAdapter())
    r = pipe.run(_req("divergent-demo"))
    return {
        "final_state": r.final_state,
        "reason": r.reason,
        "qot_error_rows_recorded": len(store.list_qot_evaluations("divergent-demo")),
    }


def demo_all_green(store: Store) -> dict:
    """(c) The guard is silent on the all-green path: ACTIVE."""
    adapter = StubAdapter()
    pipe = AdmissionPipeline(store, qot=OfflineQoT(), adapter=adapter)
    r = pipe.run(_req("green-demo"))
    return {
        "final_state": r.final_state,
        "reason": r.reason,
        "adapter_submits": adapter.submits,
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        store = Store(Path(td) / "guard.db")
        artifact = {
            "a_systematic_burst_halt": demo_systematic_burst(store),
            "b_divergent_errors_block_without_halt": demo_divergent(store),
            "c_all_green_unchanged": demo_all_green(store),
        }
        store.close()

    artifact["_meta"] = {
        "generated_by": "orchestrator/experiments/make_hard_guard_evidence.py",
        "task": "TASK-A5-004 (A7 G10 review finding 3)",
        "algorithm_version": config.ALGORITHM_VERSION,
        "stub_declaration": {
            "qot": "OfflineQoT: the REAL QoTClient.build_request (REAL contract "
            "check) + declared feasible evaluate (no POST); DivergentQoT: "
            "synthetic class-divergent errors.",
            "adapter": "StubAdapter: reports PROVISIONED; records submit_path calls.",
            "note": "synthetic transport — offline unit-level proof, never lab "
            "evidence; the contract and request-id semantics are NOT touched "
            "(A6 owns the runner-side id convention)",
        },
        "lab": "NOT REQUIRED (in-process hard-guard demonstration)",
    }
    (OUT / "a5-004-systematic-halt.json").write_text(
        json.dumps(artifact, indent=2) + "\n"
    )
    print(f"wrote {OUT / 'a5-004-systematic-halt.json'}")

    # -- README: append (idempotent via marker; existing content preserved) -- #
    readme_path = OUT / "README.md"
    existing = readme_path.read_text() if readme_path.exists() else ""
    head = existing.split(MARKER)[0].rstrip()
    section = f"""

{MARKER}

## TASK-A5-004 — systematic-error hard guard (A7 G10 review finding 3)

Appended by `orchestrator/experiments/make_hard_guard_evidence.py`
(idempotent). Same ground rules: NO lab, NO Docker, NO campaign runs — the
pipeline runs in-process on a real Store (tmpdir DB) with declared stub
transport. The campaign-1 failure mode is reproduced through the REAL QoT
request contract (`qot/contract.py` via `QoTClient.build_request`): a 66-char
request id fails the 64-char contract exactly as the campaign-1 harness bug
did. The contract itself and request-id semantics are NOT touched (A6 owns
those). Unit proof: `orchestrator/tests/test_admission_hard_guard.py`.

| artifact | shows |
| --- | --- |
| `a5-004-systematic-halt.json` | (a) identical-error burst: requests below the threshold keep BLOCKED_QOT (cause recorded per-request); at `SYSTEMATIC_QOT_ERROR_STREAK`={config.SYSTEMATIC_QOT_ERROR_STREAK} consecutive requests the pipeline HALTs with `SystematicQoTError` naming the error class + an example — the HALTing request is recorded BLOCKED_INVALID (forced record), NEVER BLOCKED_QOT. (b) divergent errors -> BLOCKED_QOT as today, no HALT. (c) all-green -> ACTIVE, guard silent. |
"""
    readme_path.write_text(head + section)
    print(f"wrote {readme_path} (section appended, existing content preserved)")

    # -- self-checks (the brief's demonstration claims) ----------------------- #
    a = artifact["a_systematic_burst_halt"]
    assert all(r["final_state"] == "BLOCKED_QOT" for r in a["requests_below_threshold"])
    assert all(r["qot_error_rows_recorded"] > 0 for r in a["requests_below_threshold"])
    assert a["halt"] is not None, "the burst must HALT"
    assert "ValueError" in a["halt"]["diagnostic"], "diagnostic names the error class"
    assert "request_id must match" in a["halt"]["diagnostic"], (
        "diagnostic names an example"
    )
    rec = a["halt_request_record"]
    assert rec["state"] == "BLOCKED_INVALID" and not rec["blocked_qot_recorded"]
    assert (
        artifact["b_divergent_errors_block_without_halt"]["final_state"]
        == "BLOCKED_QOT"
    )
    assert artifact["c_all_green_unchanged"]["final_state"] == "ACTIVE"
    print(
        "self-checks: OK (burst HALT w/ diagnostic; divergent BLOCKED_QOT; green ACTIVE)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
