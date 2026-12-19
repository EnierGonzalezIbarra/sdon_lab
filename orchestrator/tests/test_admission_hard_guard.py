"""Offline unit tests for the admission systematic-error HARD GUARD
(TASK-A5-004; A7 G10 review finding 3).

NO lab required: the admission pipeline runs IN-PROCESS through its injection
seams (qot=/adapter= constructor params) — the same pattern as
test_build_deltas.py. The campaign-1 failure mode is reproduced faithfully:
the REAL QoT request contract (qot/contract.py, applied by the REAL
QoTClient.build_request) rejects a 66-char request id exactly as it did
during campaign 1 — the contract itself and the request-id convention are
NOT touched here (A6 owns the runner-side id fix).

Coverage map (brief requirement 3):
  (a) systematic identical-error burst -> HALT (SystematicQoTError) with a
      diagnostic naming the error class + an example; requests below the
      burst threshold keep BLOCKED_QOT (current behaviour);
  (b) divergent errors — within a request (different classes across
      candidates) or across requests (different signatures) -> BLOCKED_QOT
      as today, never a HALT;
  (c) all-green path unchanged (ACTIVE; the guard is silent) and a green
      request breaks an in-progress burst ("consecutive" means consecutive).
"""

from __future__ import annotations

import contextlib
import json

import pytest

from orchestrator import config
from orchestrator.admission import (
    AdmissionPipeline,
    ServiceRequest,
    SystematicQoTError,
)
from orchestrator.qot_client import QoTClient, QoTError
from orchestrator.store import Store

# --------------------------------------------------------------------------- #
# Declared in-process stand-ins (transport only — decisions are real code).    #
# --------------------------------------------------------------------------- #


class OfflineQoT:
    """QoT stand-in with the transport leg declared offline.

    build_request is the REAL QoTClient.build_request — the REAL contract
    check (a 66-char request_id fails it with the campaign-1 violation);
    evaluate returns the declared feasible result instead of POSTing (no
    lab). verify_worker_identity is ok (the stale-worker gate is not under
    test here)."""

    def __init__(self):
        self.client = QoTClient()

    def verify_worker_identity(self):
        return True, "stub (offline hard-guard tests — no lab)"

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
    (keyed on the candidate path) — within-request divergence that must
    never count as systematic."""

    def verify_worker_identity(self):
        return True, "stub (offline hard-guard tests — no lab)"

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


class FlakyQoT:
    """build_request raises a DIFFERENT error per request (the message
    carries the request id) — cross-request divergence: the burst counter
    must never accumulate."""

    def verify_worker_identity(self):
        return True, "stub (offline hard-guard tests — no lab)"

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
        raise QoTError(f"worker HTTP 500: flaky-{request_id}")

    def evaluate(self, req):
        raise AssertionError("unreachable: build_request always raises")


class StubAdapter:
    """Transport stand-in: reports PROVISIONED; records submit_path calls
    (only the all-green paths ever reach it)."""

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
    rid = prefix + "x" * (66 - len(prefix))
    assert len(rid) == 66
    return rid


def _req(rid: str) -> ServiceRequest:
    return ServiceRequest(source="T-R1", destination="T-R4", request_id=rid)


# --------------------------------------------------------------------------- #
# (a) systematic identical-error burst -> HALT                                  #
# --------------------------------------------------------------------------- #


def test_systematic_burst_halts_with_diagnostic(tmp_path):
    """The campaign-1 failure mode, offline: EVERY candidate evaluation of
    EVERY request raises the IDENTICAL contract violation (66-char request
    id vs the 64-char QoT contract). Below the burst threshold the
    per-request behaviour is UNCHANGED (BLOCKED_QOT with the cause recorded);
    at the threshold the pipeline HALTs with a diagnostic naming the error
    class + an example — never another BLOCKED_QOT."""
    store = Store(tmp_path / "guard.db")
    pipe = AdmissionPipeline(store, qot=OfflineQoT(), adapter=StubAdapter())
    limit = config.SYSTEMATIC_QOT_ERROR_STREAK
    try:
        assert limit >= 2, "the guard must be reachable"
        # Requests below the threshold: current behaviour preserved.
        for i in range(limit - 1):
            rid = _long_id(i)
            r = pipe.run(_req(rid))
            assert r.final_state == "BLOCKED_QOT", r.reason
            # The error was recorded per-request with its cause (unchanged).
            evals = store.list_qot_evaluations(rid)
            assert evals, "candidate errors must still be recorded"
            assert all(
                any(
                    s.startswith("qot_error:")
                    for s in json.loads(e["rejection_reasons_json"])
                )
                for e in evals
            )
        # The threshold request HALTs.
        halt_rid = _long_id(limit - 1)
        with pytest.raises(SystematicQoTError) as ei:
            pipe.run(_req(halt_rid))
        msg = str(ei.value)
        assert "ValueError" in msg, f"diagnostic must name the error class: {msg}"
        assert "request_id must match" in msg, f"diagnostic must name an example: {msg}"
        assert f"{limit} consecutive requests" in msg, msg
        # The HALTing request is NOT recorded BLOCKED_QOT: it is recorded as
        # the halt it is (forced record — CANDIDATES_COMPUTED -> BLOCKED_INVALID
        # is not a declared edge).
        row = store.get_request(halt_rid)
        assert row["state"] == "BLOCKED_INVALID"
        assert "HALT" in row["reason"]
        states = [e["new_state"] for e in store.list_events(request_id=halt_rid)]
        assert "BLOCKED_QOT" not in states, states
        assert states[-1] == "BLOCKED_INVALID", states
    finally:
        store.close()


# --------------------------------------------------------------------------- #
# (b) divergent errors -> BLOCKED_QOT as today, never a HALT                    #
# --------------------------------------------------------------------------- #


def test_divergent_errors_within_request_block_without_halt(tmp_path):
    """Candidates fail with DIFFERENT error classes inside the same request
    (the 'same class across every candidate' half of the trigger): not
    systematic — BLOCKED_QOT as today, repeated bursts never HALT."""
    store = Store(tmp_path / "guard-div.db")
    pipe = AdmissionPipeline(store, qot=DivergentQoT(), adapter=StubAdapter())
    try:
        for i in range(config.SYSTEMATIC_QOT_ERROR_STREAK + 1):
            r = pipe.run(_req(f"div-{i}"))
            assert r.final_state == "BLOCKED_QOT", r.reason
            assert store.list_qot_evaluations(f"div-{i}"), "errors recorded"
    finally:
        store.close()


def test_burst_broken_by_divergent_signatures(tmp_path):
    """Every request fails, but with a DIFFERENT signature each time (the
    message carries the request id): no burst ever accumulates — BLOCKED_QOT
    as today, no HALT."""
    store = Store(tmp_path / "guard-flaky.db")
    pipe = AdmissionPipeline(store, qot=FlakyQoT(), adapter=StubAdapter())
    try:
        for i in range(config.SYSTEMATIC_QOT_ERROR_STREAK + 2):
            r = pipe.run(_req(f"flaky-{i}"))
            assert r.final_state == "BLOCKED_QOT", r.reason
    finally:
        store.close()


# --------------------------------------------------------------------------- #
# (c) all-green unchanged; a green request breaks a burst                       #
# --------------------------------------------------------------------------- #


def test_all_green_unchanged(tmp_path):
    """The guard is silent on the all-green path: ACTIVE, adapter submit
    recorded, no exception."""
    store = Store(tmp_path / "guard-green.db")
    adapter = StubAdapter()
    pipe = AdmissionPipeline(store, qot=OfflineQoT(), adapter=adapter)
    try:
        r = pipe.run(_req("green-1"))
        assert r.final_state == "ACTIVE", r.reason
        assert r.selected is not None
        assert adapter.submits and adapter.submits[0]["cid"] == "green-1"
    finally:
        store.close()


def test_green_request_breaks_a_burst(tmp_path):
    """'Consecutive' means consecutive: an all-green request between two
    error pairs resets the burst — the pipeline must NOT HALT."""
    store = Store(tmp_path / "guard-break.db")
    pipe = AdmissionPipeline(store, qot=OfflineQoT(), adapter=StubAdapter())
    limit = config.SYSTEMATIC_QOT_ERROR_STREAK
    try:
        for i in range(limit - 1):
            r = pipe.run(_req(_long_id(100 + i)))
            assert r.final_state == "BLOCKED_QOT", r.reason
        g = pipe.run(_req("green-breaks"))
        assert g.final_state == "ACTIVE", g.reason
        # Streak restarted from 1 — still below the threshold: no HALT.
        for i in range(limit - 1):
            r = pipe.run(_req(_long_id(200 + i)))
            assert r.final_state == "BLOCKED_QOT", r.reason
    finally:
        store.close()
