"""BD-1 + BD-2 unit tests (TASK-A5-003, campaign-1 Option B build deltas).

NO lab required: the admission pipeline is exercised IN-PROCESS through its
injection seams (qot=/adapter= constructor params) with declared stub stand-ins
below. The stubs replace ONLY the worker/adapter transport; every decision
under test (slot policy math, route-preference filtering, ranked selection,
reservation, state machine, ledger rows) is the REAL orchestrator code on a
REAL Store on a tmpdir DB. Stub metrics are declared synthetic constants —
this is policy-math proof, never lab evidence (evidence/phase10-prep/ carries
the demonstration logs; the gate suites carry the real-stack proofs).

Coverage map (brief constraint 3 — every new branch):
  BD-1  allowlist + default unchanged; empty-ledger parity; roomier-slot pick;
        fragmentation pick; determinism (no RNG/clock); exhaustion -> None;
        _resolve_slot call-time dispatch (campaign-driver patching seam).
  BD-2  route=null regression (clean-ledger decisions == canonical decisions,
        K_effective real, ranked list exposed); explicit via-r2/via-r3
        filtering + adapter route threading; invalid route -> BLOCKED_INVALID;
        dual-route ranking flips on via-r2 congestion (qot_aware_k);
        shortest_path boundary (canonical-only set, byte-identical decisions);
        route_variant_for table lookups; K semantics opt-in (restoration
        unchanged).
"""

from __future__ import annotations

import contextlib

import pytest

from orchestrator import config, routing
from orchestrator.admission import AdmissionPipeline, ServiceRequest
from orchestrator.store import Store
from orchestrator.topology_model import get_topology, route_variant_for

# --------------------------------------------------------------------------- #
# Declared in-process stand-ins (transport only — see module docstring).       #
# --------------------------------------------------------------------------- #


class StubQoT:
    """Stand-in for the QoT worker. Real candidate_feasible/policy machinery
    runs against its results. osnr_by_route maps a ROADM-sequence tuple to the
    declared synthetic osnr_db (default 21.9 — the real diamond figure); a
    route may be declared worse (still feasible: policy floor is 11.0)."""

    def __init__(self, osnr_by_route: dict | None = None, feasible: bool = True):
        self.osnr_by_route = osnr_by_route or {}
        self.feasible = feasible
        self.builds: list[dict] = []

    def verify_worker_identity(self):
        return True, "stub (in-process policy demo — no lab)"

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
        req = {
            "request_id": request_id,
            "source": source,
            "destination": destination,
            "candidate_path": candidate_path,
            "mode": mode,
            "slot": slot,
        }
        self.builds.append(req)
        return req

    def evaluate(self, req):
        # "roadm R1" -> R1 ; key = the candidate's ROADM sequence.
        roadms = tuple(uid.split()[1] for uid in req["candidate_path"])
        osnr = self.osnr_by_route.get(roadms, 21.9)
        return {
            "feasible": self.feasible,
            "osnr_db": osnr,
            "gsnr_db": None,
            "pre_fec_ber": None,
            "q_margin_db": None,  # OSNR-only: nulls-semantic, never fabricated
            "received_power_dbm": -20.0,
            "rejection_reasons": [],
        }


class StubAdapter:
    """Stand-in for the adapter northbound. Records every submit_path call
    (including the BD-2 `route` parameter) and reports PROVISIONED."""

    def __init__(self):
        self.submits: list[dict] = []

    @contextlib.contextmanager
    def serialized_provisioning(self):
        yield

    def submit_path(self, cid, source, destination, slot, route=None):
        self.submits.append(
            {
                "cid": cid,
                "source": source,
                "destination": destination,
                "slot": slot,
                "route": route,
            }
        )
        return 202, {"correlation_id": cid}

    def wait_for_terminal(self, cid, timeout=None, poll=None):
        return {"state": "PROVISIONED", "verify": {"signal": True}, "cid": cid}

    def verify_emulator_path(self, record, state_dump=None):
        return True, "stub verified (in-process policy demo — no lab)"


def _mkreq(store: Store, rid: str) -> None:
    """Reservations FK-reference requests; create the parent row (as admission
    always does before reserving)."""
    store.create_request(
        rid, "run-bd", "T-R1", "T-R4", "m", "bidirectional", None, "RECEIVED"
    )


def _pipeline(tmp_path, qot=None, adapter=None):
    store = Store(tmp_path / "bd.db")
    pipe = AdmissionPipeline(
        store, qot=qot or StubQoT(), adapter=adapter or StubAdapter()
    )
    return store, pipe


def _via_r2_path():
    return get_topology().candidate_paths("T-R1", "T-R4", k=8)[0]


def _seed(store: Store, tag: str, links, slots):
    """Reserve `slots` on every link of a path (one request per slot)."""
    for s in slots:
        _mkreq(store, f"{tag}-{s}")
        store.reserve_slots(
            f"{tag}-{s}", links, s, get_topology().slot_frequency_hz(s), "m"
        )


# --------------------------------------------------------------------------- #
# BD-1 — least_loaded slot policy                                               #
# --------------------------------------------------------------------------- #


def test_bd1_allowlist_and_default_unchanged():
    """Contract: 'least_loaded' in the allowlist; the DEFAULT stays first_fit
    (any caller not opting in sees today's behaviour)."""
    assert config.SLOT_LEAST_LOADED in config.SLOT_POLICIES
    assert config.SLOT_POLICIES == ("first_fit", "least_loaded")
    assert config.DEFAULT_SLOT_POLICY == config.SLOT_FIRST_FIT


def test_bd1_empty_ledger_parity_with_first_fit(tmp_path):
    store = Store(tmp_path / "ll0.db")
    path = _via_r2_path()
    assert routing.first_fit_slot(None, store, path) == 1
    assert routing.least_loaded_slot(None, store, path) == 1
    store.close()


def test_bd1_picks_roomiest_slot_not_lowest(tmp_path):
    """The declared formula: maximise the minimum contiguous free-run over the
    path's links. Slots 1 and 3 reserved -> free runs are {2} (length 1) and
    {4..8} (length 5): least_loaded takes slot 4 (roomiest) where first_fit
    takes slot 2. (With ONLY slot 1 reserved every free slot sits in the same
    run, and the tie-break keeps least_loaded == first_fit — both 2.)"""
    store = Store(tmp_path / "ll1.db")
    path = _via_r2_path()
    _seed(store, "b1a", path.links, [1])
    assert routing.first_fit_slot(None, store, path) == 2
    assert routing.least_loaded_slot(None, store, path) == 2  # tie -> low freq
    _seed(store, "b1a2", path.links, [3])
    assert routing.first_fit_slot(None, store, path) == 2
    assert routing.least_loaded_slot(None, store, path) == 4
    store.close()


def test_bd1_fragmentation_worst_link_governs(tmp_path):
    """Slots 2 and 4 reserved -> candidate slots 1/3 have run length 1, slots
    5-8 have run length 4 -> least_loaded picks slot 5; first_fit picks 1."""
    store = Store(tmp_path / "ll2.db")
    path = _via_r2_path()
    _seed(store, "b1b", path.links, [2, 4])
    assert routing.first_fit_slot(None, store, path) == 1
    assert routing.least_loaded_slot(None, store, path) == 5
    store.close()


def test_bd1_deterministic_no_rng_no_clock(tmp_path):
    """Same input -> same output, always (brief: no RNG, no clock)."""
    store = Store(tmp_path / "ll3.db")
    path = _via_r2_path()
    _seed(store, "b1c", path.links, [1, 3])
    first = routing.least_loaded_slot(None, store, path)
    for _ in range(10):
        assert routing.least_loaded_slot(None, store, path) == first
    # slots 1 and 3 reserved: free runs are {2} (length 1) and {4..8}
    # (length 5) -> the roomiest is slot 4 (first attaining the max;
    # tie-break = low frequency).
    assert first == 4
    store.close()


def test_bd1_exhausted_grid_returns_none(tmp_path):
    """No candidate slot on any link -> None (same continuity domain as
    first_fit)."""
    store = Store(tmp_path / "ll4.db")
    path = _via_r2_path()
    _seed(store, "b1d", path.links, range(1, config.GRID_SLOT_COUNT + 1))
    assert routing.first_fit_slot(None, store, path) is None
    assert routing.least_loaded_slot(None, store, path) is None
    store.close()


def test_bd1_resolve_slot_dispatch_reads_policy_at_call_time(tmp_path):
    """A6 contract flag 2: the campaign runner patches config.DEFAULT_SLOT_POLICY
    in-driver — _resolve_slot must read it AT CALL TIME (and fail loud on an
    unknown name)."""
    store, pipe = _pipeline(tmp_path)
    path = _via_r2_path()
    _seed(store, "b1e", path.links, [1, 3])
    req = ServiceRequest(source="T-R1", destination="T-R4")
    orig = config.DEFAULT_SLOT_POLICY
    try:
        config.DEFAULT_SLOT_POLICY = "first_fit"
        assert pipe._resolve_slot(req, path) == 2
        config.DEFAULT_SLOT_POLICY = "least_loaded"
        assert pipe._resolve_slot(req, path) == 4
        config.DEFAULT_SLOT_POLICY = "bogus_policy"
        with pytest.raises(ValueError, match="unknown slot policy"):
            pipe._resolve_slot(req, path)
    finally:
        config.DEFAULT_SLOT_POLICY = orig
        store.close()


def test_bd1_unknown_slot_policy_blocked_at_validation(tmp_path):
    """validate() rejects an out-of-allowlist slot policy (read at call time)."""
    store, pipe = _pipeline(tmp_path)
    req = ServiceRequest(source="T-R1", destination="T-R4")
    orig = config.DEFAULT_SLOT_POLICY
    try:
        config.DEFAULT_SLOT_POLICY = "bogus_policy"
        errors = pipe.validate(req)
        assert any("slot policy" in e for e in errors)
    finally:
        config.DEFAULT_SLOT_POLICY = orig
        store.close()


# --------------------------------------------------------------------------- #
# BD-2 — route preference through normal admission                              #
# --------------------------------------------------------------------------- #


def test_bd2_route_variant_for_table():
    """Variant lookups against the declared ADAPTER_ROUTES table."""
    assert route_variant_for("T-R1", "T-R4", ["R1", "R2", "R4"]) is None  # canonical
    assert route_variant_for("T-R1", "T-R4", ["R1", "R3", "R4"]) == "via-r3"
    assert route_variant_for("T-R4", "T-R1", ["R4", "R3", "R1"]) == "via-r3"
    # chord routes: no adapter entry realises them.
    assert route_variant_for("T-R1", "T-R4", ["R1", "R2", "R3", "R4"]) is None


def test_bd2_k_effective_real_and_restoration_default_unchanged():
    """include_variants=True counts variant-provisionable paths (K_effective=2
    on the diamond); the DEFAULT stays canonical-only (Phase 8 restoration's
    recompute records unchanged)."""
    topo = get_topology()
    _, info_v = routing.enumerate_candidates(
        topo, "T-R1", "T-R4", 3, include_variants=True
    )
    assert info_v["provisionable_available"] == 2
    assert info_v["K_effective"] == 2
    _, info_c = routing.enumerate_candidates(topo, "T-R1", "T-R4", 3)
    assert info_c["provisionable_available"] == 1
    assert info_c["K_effective"] == 1


def test_bd2_route_null_regression_clean_ledger(tmp_path):
    """THE regression proof: route=null on a clean ledger decides exactly as
    the canonical pre-BD-2 path — via-r2 selected, adapter payload WITHOUT a
    route parameter — while K_effective is real (2) and the ranked list holds
    both declared routes (via-r2 first: equal cost, stable enumeration order)."""
    store, pipe = _pipeline(tmp_path)
    adapter = pipe.adapter
    result = pipe.run(
        ServiceRequest(source="T-R1", destination="T-R4", request_id="rn-1")
    )
    try:
        assert result.final_state == "ACTIVE", result.reason
        sel = result.selected
        assert sel.path.roadms == ["R1", "R2", "R4"]
        assert sel.route_variant is None
        assert sel.slot == 1
        # Adapter payload byte-identical to Phase 7: route omitted (None).
        assert len(adapter.submits) == 1
        assert adapter.submits[0]["route"] is None
        # K_effective real + both declared routes ranked.
        cc = [e for e in result.events if e["new_state"] == "CANDIDATES_COMPUTED"][0]
        assert "provisionable=2" in cc["reason"] and "K_effective=2" in cc["reason"]
        assert ["-".join(e.path.roadms) for e in result.candidates_ranked] == [
            "R1-R2-R4",
            "R1-R3-R4",
        ]
        # Both declared routes were QoT-evaluated (worker seam, real rows).
        # (The chord path is loop-free so it is QoT-evaluated too — it is only
        # excluded at RANK time by provisionability; pre-BD-2 behaviour.)
        evaluated = _evaluated_roads(store, "rn-1")
        assert ("R1", "R2", "R4") in evaluated
        assert ("R1", "R3", "R4") in evaluated
    finally:
        store.close()


def _evaluated_roads(store: Store, rid: str):
    """Distinct ROADM sequences recorded in the qot_evaluations table."""
    import json as _json

    return {
        tuple(uid.split()[1] for uid in _json.loads(e["candidate_path_json"]))
        for e in store.list_qot_evaluations(rid)
    }


def test_bd2_explicit_via_r2_and_via_r3_filter_and_thread(tmp_path):
    """Explicit preferences filter the candidate set and thread the adapter
    route parameter (via-r3) / keep it omitted (via-r2 = canonical)."""
    # via-r2: only the canonical route evaluated; payload unchanged.
    store, pipe = _pipeline(tmp_path)
    qot_r2, ad_r2 = pipe.qot, pipe.adapter
    r2 = pipe.run(
        ServiceRequest(
            source="T-R1", destination="T-R4", request_id="rv2-1", route="via-r2"
        )
    )
    try:
        assert r2.final_state == "ACTIVE", r2.reason
        assert r2.selected.path.roadms == ["R1", "R2", "R4"]
        assert ad_r2.submits[0]["route"] is None
        evaluated = _evaluated_roads(store, "rv2-1")
        assert evaluated == {("R1", "R2", "R4")}
    finally:
        store.close()

    # via-r3: only the variant route evaluated; reservation on the R3 spans;
    # adapter receives route="via-r3".
    store2, pipe2 = _pipeline(tmp_path / "r3")
    ad_r3 = pipe2.adapter
    r3 = pipe2.run(
        ServiceRequest(
            source="T-R1", destination="T-R4", request_id="rv3-1", route="via-r3"
        )
    )
    try:
        assert r3.final_state == "ACTIVE", r3.reason
        assert r3.selected.path.roadms == ["R1", "R3", "R4"]
        assert r3.selected.route_variant == "via-r3"
        assert ad_r3.submits[0]["route"] == "via-r3"
        live = {r["link_id"] for r in store2.list_live_reservations()}
        assert live == {"L-R1-R3", "L-R3-R4"}
        assert _evaluated_roads(store2, "rv3-1") == {("R1", "R3", "R4")}
    finally:
        store2.close()


def test_bd2_invalid_route_blocked_invalid(tmp_path):
    store, pipe = _pipeline(tmp_path)
    result = pipe.run(
        ServiceRequest(
            source="T-R1", destination="T-R4", request_id="rb-1", route="via-r9"
        )
    )
    try:
        assert result.final_state == "BLOCKED_INVALID"
        assert "not in declared preferences" in result.reason
        assert pipe.adapter.submits == []  # never reached the adapter
    finally:
        store.close()


def test_bd2_dual_route_ranking_flips_on_via_r2_congestion(tmp_path):
    """K_effective becomes REAL: with the via-r2 links congested (slots 1-3
    reserved) and a declared-worse-but-feasible via-r3, qot_aware_k ranks
    via-r3 first (cost 2.25 < 2.375) and selects it — the ranked list, not a
    degenerate single candidate, drives the decision."""
    store, pipe = _pipeline(
        tmp_path,
        qot=StubQoT(osnr_by_route={("R1", "R3", "R4"): 15.0}),  # declared worse
    )
    path_r2 = _via_r2_path()
    _seed(store, "cong", path_r2.links, [1, 2, 3])
    result = pipe.run(
        ServiceRequest(source="T-R1", destination="T-R4", request_id="rk-1")
    )
    try:
        assert result.final_state == "ACTIVE", result.reason
        assert result.selected.path.roadms == ["R1", "R3", "R4"]
        assert result.selected.route_variant == "via-r3"
        assert result.selected.slot == 1  # via-r3 links are free
        assert ["-".join(e.path.roadms) for e in result.candidates_ranked] == [
            "R1-R3-R4",
            "R1-R2-R4",
        ]
        assert pipe.adapter.submits[0]["route"] == "via-r3"
        live = {
            r["link_id"]
            for r in store.list_live_reservations()
            if r["request_id"] == "rk-1"
        }
        assert live == {"L-R1-R3", "L-R3-R4"}
    finally:
        store.close()


def test_bd2_shortest_path_boundary_canonical_only(tmp_path):
    """Declared boundary: shortest_path + route=null keeps the pre-BD-2
    canonical-only selectable set — even on the congested ledger where
    qot_aware_k flips to via-r3, shortest_path still decides via-r2 with the
    adapter route omitted (byte-identical decisions by construction)."""
    store, pipe = _pipeline(
        tmp_path,
        qot=StubQoT(osnr_by_route={("R1", "R3", "R4"): 15.0}),
    )
    path_r2 = _via_r2_path()
    # seed tag "spz": must not collide with the pipeline request ids below
    _seed(store, "spz", path_r2.links, [1, 2, 3])
    orig = config.DEFAULT_ROUTING_POLICY
    try:
        config.DEFAULT_ROUTING_POLICY = config.ROUTING_SHORTEST_PATH
        result = pipe.run(
            ServiceRequest(source="T-R1", destination="T-R4", request_id="sp-1")
        )
        assert result.final_state == "ACTIVE", result.reason
        assert result.selected.path.roadms == ["R1", "R2", "R4"]
        assert result.selected.route_variant is None
        assert pipe.adapter.submits[0]["route"] is None
        # An EXPLICIT preference (new surface) applies under either policy.
        store2, pipe2 = _pipeline(tmp_path / "sp2")
        config.DEFAULT_ROUTING_POLICY = config.ROUTING_SHORTEST_PATH
        r3 = pipe2.run(
            ServiceRequest(
                source="T-R1", destination="T-R4", request_id="sp-2", route="via-r3"
            )
        )
        assert r3.final_state == "ACTIVE", r3.reason
        assert r3.selected.path.roadms == ["R1", "R3", "R4"]
        assert pipe2.adapter.submits[0]["route"] == "via-r3"
        store2.close()
    finally:
        config.DEFAULT_ROUTING_POLICY = orig
        store.close()


def test_bd2_rank_and_select_equivalence():
    """rank()[0] == select() for both policies (selection seam unchanged);
    unknown policy raises; qot_aware_k without store raises."""
    import tempfile
    from pathlib import Path

    topo = get_topology()
    with tempfile.TemporaryDirectory() as td:
        store = Store(Path(td) / "rk.db")
        path = topo.candidate_paths("T-R1", "T-R4", k=8)[0]
        mode = config.transceiver_mode(config.MODE_ORDER[0])
        entries = [
            routing.CandidateEntry(
                path=path,
                mode=mode,
                slot=1,
                center_frequency_hz=191.35e12,
                qot_result={"osnr_db": 21.9},
                provisionable=True,
            )
        ]
        for policy in config.ROUTING_POLICIES:
            ranked = routing.rank(entries, policy, store)
            assert ranked == entries
            assert routing.select(entries, policy, store) is ranked[0]
        with pytest.raises(ValueError, match="unknown routing policy"):
            routing.rank(entries, "nope", store)
        with pytest.raises(ValueError, match="requires the store"):
            routing.rank(entries, config.ROUTING_QOT_AWARE_K, None)
        store.close()
