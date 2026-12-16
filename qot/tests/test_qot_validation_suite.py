"""QoT validation suite — TASK-A4-002 (Phase 6), plan section 6.5 items 1-10.

Run:  .venv/bin/python -m pytest qot/tests/ -v
(test-only dependency pytest: qot/requirements-test.lock.txt, NOT the runtime lock)

Every test runs against the PRODUCTION worker (qot/worker.py on
models/gnpy/eqpt_config.json) and the FINAL canonical topology
(topology/generated/gnpy/reference-diamond.network.json, generated from
topology/reference-diamond.yaml sha256 f639873f...). Controlled-impairment
tests mutate the in-memory network / temp model files and restore or discard
them, mirroring the spike sensitivity study (evidence/spikes/gnpy-v3/sensitivity/).

Plan 6.5 mapping:
  1  test_stable_rerun_known_route
  2  test_fiber_attenuation_does_not_improve_qot
  3  test_edfa_nf_does_not_improve_noise_performance
  4  test_higher_order_mode_rejected_before_lower_order
  5  test_rx_power_limit_violation_rejected
  6  test_ber_threshold_direction
  7  test_removed_link_cannot_be_selected
  8  test_invalid_receiver_params_never_fabricates_ber
  9  test_result_validates_against_project_schema
  10 test_model_hash_change_reflected_in_metadata
Plus Phase 6 additions:
  §6.4 test_snapshot_stability_same_snapshot_same_result
  hardening test_stale_state_guard_reused_evaluator (regression: multi-carrier
     detailed evaluation after an OSNR-only evaluation on a reused evaluator)
  §6.3 test_bidirectional_directionality_aggregation
  trust boundary test_request_contract_validation
  HTTP surface: qot/tests/test_worker_http.py
"""

from __future__ import annotations

import copy
import hashlib
import json

import pytest

from conftest import (  # noqa: F401  (pytest adds the test dir to sys.path)
    EQPT,
    TOPO,
    make_request,
    long_request,
    load_eqpt_dict,
    write_eqpt,
    add_sdon_mode,
    sdon_mode,
)
from qot.contract import (  # noqa: E402
    QOT_REQUEST_SCHEMA,
    QOT_RESULT_SCHEMA,
    REASON_Q_MARGIN_NEGATIVE,
    REASON_RX_POWER_OUT_OF_RANGE,
    snapshot_sha256,
    validate_request,
    validate_result,
)
from qot.worker import QoTInputError, _validate_detailed_rx, sha256_file  # noqa: E402

FIBER_R1_R2 = "fiber L-R1-R2 (R1->R2)"


def comparable(contract: dict) -> dict:
    """Contract minus fields that legitimately differ between runs (output path)."""
    return {k: v for k, v in contract.items() if k != "raw_result_file"}


# ---------------------------------------------------------------- 6.5.1 ----
def test_stable_rerun_known_route(evaluator):
    """1. Known reference route has stable results across repeated runs."""
    c1 = evaluator.evaluate(make_request()).to_dict()
    c2 = evaluator.evaluate(make_request()).to_dict()
    assert comparable(c1) == comparable(c2)


# ---------------------------------------------------------------- 6.5.2 ----
def test_fiber_attenuation_does_not_improve_qot(evaluator):
    """2. Increasing fiber attenuation does not improve received QoT.

    Controlled case: +0.01 dB/km on the 100 km span L-R1-R3 (R1->R3) of the
    long route (+1 dB span loss), HS mode so the response is visible in BER.

    Units: loss_coef is dB/m, so +0.00001 here = +0.01 dB/km. Deliberately
    small: large per-km deltas numerically collapse the SNR computation (the
    spike sensitivity study documents the same cliff,
    evidence/spikes/gnpy-v3/sensitivity/summary.md "+1dB_per_km" row).
    """
    req = long_request()
    base = evaluator.evaluate(copy.deepcopy(req))
    fiber = next(
        n for n in evaluator.network.nodes() if n.uid == "fiber L-R1-R3 (R1->R3)"
    )
    orig = fiber.params._loss_coef
    try:
        fiber.params._loss_coef = orig + 0.00001
        worse = evaluator.evaluate(copy.deepcopy(req))
    finally:
        fiber.params._loss_coef = orig
    assert worse.osnr_db < base.osnr_db  # strictly worse (direction)
    assert worse.gsnr_db <= base.gsnr_db
    assert worse.pre_fec_ber >= base.pre_fec_ber
    # restore check: baseline reproduces exactly
    restored = evaluator.evaluate(copy.deepcopy(req))
    assert comparable(restored.to_dict()) == comparable(base.to_dict())


# ---------------------------------------------------------------- 6.5.3 ----
def test_edfa_nf_does_not_improve_noise_performance(evaluator):
    """3. Increasing amplifier noise figure does not improve computed noise
    performance. Controlled case: +2 dB NF on both line EDFAs of the long
    route (std_medium_gain, variable_gain nf_model)."""
    req = long_request()
    base = evaluator.evaluate(copy.deepcopy(req))
    saved = []
    try:
        for node in evaluator.network.nodes():
            if type(node).__name__ == "Edfa" and node.uid in {
                "edfa A-R1-R3 (R1->R3)",
                "edfa A-R3-R4 (R3->R4)",
            }:
                nm = node.params.nf_model
                saved.append((node, nm))
                node.params.nf_model = nm._replace(nf1=nm.nf1 + 2.0, nf2=nm.nf2 + 2.0)
        assert len(saved) == 2, "both long-route line EDFAs must be found"
        worse = evaluator.evaluate(copy.deepcopy(req))
    finally:
        for node, nm in saved:
            node.params.nf_model = nm
    assert worse.osnr_db < base.osnr_db
    assert worse.gsnr_db < base.gsnr_db
    restored = evaluator.evaluate(copy.deepcopy(req))
    assert comparable(restored.to_dict()) == comparable(base.to_dict())


# ---------------------------------------------------------------- 6.5.4 ----
def test_higher_order_mode_rejected_before_lower_order(
    evaluator, fresh_evaluator, tmp_path
):
    """4. A higher-order modulation mode is rejected before a lower-order mode
    when the configured receiver feasibility requires it.

    (a) Direction: under the declared synthetic assumptions the 16-QAM profile
        (receiver SNR refs tightened by the 5 dB OSNR-requirement delta) is
        strictly worse than the QPSK HS profile on the same path.
    (b) Controlled rejection + admission ordering: a 16-QAM variant carrying a
        stricter ASSUMED BER test threshold (1e-12 — labelled assumed test
        threshold per plan 3.3, not a vendor FEC code) is rejected on the
        controlled long route with Q_MARGIN_NEGATIVE, while the lower-order
        QPSK HS mode stays feasible; first-feasible admission therefore selects
        the lower-order mode.
    """
    # (a) direction check on the primary route
    ho = evaluator.evaluate(
        make_request(transceiver_mode="sdon-lab-trx/QAM16-32GBd-RX")
    )
    lo = evaluator.evaluate(
        make_request(transceiver_mode="sdon-lab-trx/QPSK-32GBd-RX-HS")
    )
    assert ho.feasible and lo.feasible  # both margin-rich here
    assert ho.q_margin_db < lo.q_margin_db
    assert ho.pre_fec_ber > lo.pre_fec_ber

    # (b) controlled case: stricter assumed threshold on the higher-order mode
    cfg = add_sdon_mode(
        load_eqpt_dict(),
        {
            **copy.deepcopy(sdon_mode(load_eqpt_dict(), "QAM16-32GBd-RX")),
            "format": "QAM16-32GBd-RX-STRICT",
            "detailed_rx": {
                **sdon_mode(load_eqpt_dict(), "QAM16-32GBd-RX")["detailed_rx"],
                "BER-threshold": 1e-12,  # assumed test threshold (plan 3.3)
            },
        },
    )
    eqpt = write_eqpt(tmp_path, cfg, "eqpt_ho_strict.json")
    ev = fresh_evaluator(eqpt)

    ho_strict = ev.evaluate(
        long_request(transceiver_mode="sdon-lab-trx/QAM16-32GBd-RX-STRICT")
    )
    assert not ho_strict.feasible
    assert REASON_Q_MARGIN_NEGATIVE in ho_strict.rejection_reasons
    assert ho_strict.pre_fec_ber is not None  # real BER, not fabricated

    # admission ordering: iterate configured modes, first feasible wins
    selected = None
    for m in ("QAM16-32GBd-RX-STRICT", "QPSK-32GBd-RX-HS"):
        res = ev.evaluate(long_request(transceiver_mode=f"sdon-lab-trx/{m}"))
        if res.feasible:
            selected = m
            break
    assert selected == "QPSK-32GBd-RX-HS"


# ---------------------------------------------------------------- 6.5.5 ----
def test_rx_power_limit_violation_rejected(fresh_evaluator, tmp_path):
    """5. A receiver-power limit violation is rejected.

    The long route lands at rx_power ~= -20 dBm (ROADM target_pch_out_db);
    force the lower bound above it.
    """
    cfg = load_eqpt_dict()
    sdon_mode(cfg, "QPSK-32GBd-RX-HS")["rx-channel-power-min-dbm"] = -19.0
    eqpt = write_eqpt(tmp_path, cfg)
    ev = fresh_evaluator(eqpt)
    res = ev.evaluate(long_request())
    assert not res.feasible
    assert REASON_RX_POWER_OUT_OF_RANGE in res.rejection_reasons


# ---------------------------------------------------------------- 6.5.6 ----
def test_ber_threshold_direction(evaluator, fresh_evaluator, tmp_path):
    """6. A BER threshold change changes feasibility in the expected direction.

    q_margin = Q(ber) - Q(BER-threshold): a stricter (smaller) threshold raises
    Q(threshold) and flips feasibility to infeasible; a looser (larger)
    threshold does the opposite. Both directions checked on the same path.
    """
    cfg_strict = load_eqpt_dict()
    sdon_mode(cfg_strict, "QPSK-32GBd-RX-HS")["detailed_rx"]["BER-threshold"] = 1e-12
    cfg_loose = load_eqpt_dict()
    sdon_mode(cfg_loose, "QPSK-32GBd-RX-HS")["detailed_rx"]["BER-threshold"] = 0.4

    strict = fresh_evaluator(write_eqpt(tmp_path, cfg_strict, "eqpt_strict.json"))
    loose = fresh_evaluator(write_eqpt(tmp_path, cfg_loose, "eqpt_loose.json"))

    r_strict = strict.evaluate(long_request())
    r_loose = loose.evaluate(long_request())
    r_base = evaluator.evaluate(long_request())

    assert not r_strict.feasible
    assert REASON_Q_MARGIN_NEGATIVE in r_strict.rejection_reasons
    assert r_base.feasible
    assert r_loose.feasible
    assert r_loose.q_margin_db > r_base.q_margin_db > r_strict.q_margin_db


# ---------------------------------------------------------------- 6.5.7 ----
def test_removed_link_cannot_be_selected(fresh_evaluator, tmp_path):
    """7. A link removed from the topology cannot be selected in a new path.

    The complete forward R1->R2->R4 corridor is removed (2 line EDFAs + 2
    fibers and their connections); the R1->R3->R4 alternative stays intact so
    the topology remains loadable. A STRICT request through the removed
    corridor must then fail (or, if any path were computed, must not contain
    the removed fiber), and the alternative route must still evaluate.
    """
    removed = {
        "edfa A-R1-R2 (R1->R2)",
        FIBER_R1_R2,
        "edfa A-R2-R4 (R2->R4)",
        "fiber L-R2-R4 (R2->R4)",
    }
    topo = json.loads(TOPO.read_text())
    topo["elements"] = [e for e in topo["elements"] if e["uid"] not in removed]
    topo["connections"] = [
        c
        for c in topo["connections"]
        if c["from_node"] not in removed and c["to_node"] not in removed
    ]
    p = tmp_path / "topo_no_r1r2r4.json"
    p.write_text(json.dumps(topo))
    ev = fresh_evaluator(topo=p)
    assert FIBER_R1_R2 not in {n.uid for n in ev.network.nodes()}
    # the mutated file has a different hash: requests must declare it (the
    # stale-worker guard enforces exactly this)
    mutated_sha = sha256_file(p)
    try:
        ev.evaluate(
            make_request(topology_sha256=mutated_sha),
            raw_out=tmp_path / "removed-raw.json",
        )
    except Exception:
        pass  # no STRICT route through the removed corridor: unselectable
    else:
        raw = json.loads((tmp_path / "removed-raw.json").read_text())
        assert FIBER_R1_R2 not in raw["forward"]["path_elements"]
    # alternative route intact
    r_alt = ev.evaluate(long_request(topology_sha256=mutated_sha))
    assert r_alt.feasible


# ---------------------------------------------------------------- 6.5.8 ----
def test_invalid_receiver_params_never_fabricates_ber(
    fresh_evaluator, tmp_path, evaluator
):
    """8. Invalid/missing receiver parameters lead to an explicit validation
    error or OSNR-only mode, never a fabricated BER value.

    GNPy 3.0.1 validates detailed_rx against its YANG model at eqpt LOAD time
    (missing mandatory keys / out-of-range values are rejected there), so the
    explicit error surfaces when the model is loaded, before any evaluation.
    The worker keeps its own request-time guard as a second line (checked
    directly below). In every case no result with a fabricated BER exists.
    """
    # (a) missing mandatory key -> explicit error at model load, no result
    cfg = load_eqpt_dict()
    del sdon_mode(cfg, "QPSK-32GBd-RX-HS")["detailed_rx"]["k1"]
    eqpt_a = write_eqpt(tmp_path, cfg, "eqpt_missing_k1.json")
    with pytest.raises(Exception) as exc_a:
        fresh_evaluator(eqpt_a)
    assert "k1" in str(exc_a.value)

    # (b) out-of-range value -> explicit error at model load, no result
    cfg2 = load_eqpt_dict()
    sdon_mode(cfg2, "QPSK-32GBd-RX-HS")["detailed_rx"]["BER-threshold"] = 2.0
    eqpt_b = write_eqpt(tmp_path, cfg2, "eqpt_bad_thr.json")
    with pytest.raises(Exception) as exc_b:
        fresh_evaluator(eqpt_b)
    assert "BER-threshold" in str(exc_b.value)

    # (c) worker request-time guard (defence in depth, bypasses file loading)
    with pytest.raises(QoTInputError, match="missing required keys"):
        _validate_detailed_rx({"k2": 0.5}, "unit-test")
    # non-positive k1/k2 rejected (erfc BER model domain)
    with pytest.raises(QoTInputError, match="k1/k2 must be > 0"):
        _validate_detailed_rx(
            {
                "k1": 0.0,
                "k2": 0.5,
                "BER-threshold": 0.068,
                "snr_trx_db_0.1nm": 30,
                "snr_prx_db_0.1nm": 76,
                "rx-ref-channel-power-dbm": -10.0,
            },
            "unit-test",
        )

    # (d) OSNR-only mode -> BER/Q fields are null, never fabricated
    res = evaluator.evaluate(make_request(transceiver_mode="sdon-lab-trx/QPSK-32GBd"))
    assert res.pre_fec_ber is None
    assert res.q_margin_db is None
    assert res.osnr_db is not None  # OSNR-only metrics still produced
    assert validate_result(res.to_dict()) == []


# ---------------------------------------------------------------- 6.5.9 ----
def test_result_validates_against_project_schema(evaluator):
    """9. GNPy output is parsed and validated against a project-owned schema."""
    res = evaluator.evaluate(make_request())
    d = res.to_dict()
    assert validate_result(d) == []
    # schema is JSON-serialisable and marks every contract field required
    json.dumps(QOT_RESULT_SCHEMA)
    assert set(QOT_RESULT_SCHEMA["required"]) == set(d.keys())
    # round-trip through JSON keeps the contract intact
    assert json.loads(json.dumps(d)) == d


# ---------------------------------------------------------------- 6.5.10 ---
def test_model_hash_change_reflected_in_metadata(fresh_evaluator, tmp_path, evaluator):
    """10. A model hash change is reflected in the result metadata."""
    cfg = load_eqpt_dict()
    for trx in cfg["Transceiver"]:
        if trx.get("type_variety") == "sdon-lab-trx":
            for m in trx["mode"]:
                if m["format"] == "QAM16-32GBd-RX":
                    m["cost"] = 99  # inert for propagation; changes the file hash
    eqpt2 = write_eqpt(tmp_path, cfg, "eqpt_hash_changed.json")
    ev2 = fresh_evaluator(eqpt2)
    res = ev2.evaluate(make_request())
    assert res.model_sha256 == sha256_file(eqpt2)
    assert res.model_sha256 != evaluator.model_sha256


# ------------------------------------------------- Phase 6 addition: 6.4 ----
def test_snapshot_stability_same_snapshot_same_result(evaluator, tmp_path):
    """Plan 6.4: SAME active-service snapshot -> SAME result (hash-compare raw
    outputs), and the snapshot hash is canonical (order-independent).

    Also checks the dynamic state actually matters: an occupied spectrum
    degrades GSNR vs. the empty-snapshot baseline (NLI direction).
    """
    hs_mode = "QPSK-32GBd-RX-HS"
    active = [
        {
            "frequency_hz": 191400000000000.0,
            "slot_width_hz": 50e9,
            "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": hs_mode},
            "tx_power_dbm": 0.0,
        },
        {
            "frequency_hz": 191450000000000.0,
            "slot_width_hz": 50e9,
            "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": hs_mode},
            "tx_power_dbm": 0.0,
        },
    ]
    req = make_request(
        transceiver_mode=f"sdon-lab-trx/{hs_mode}",
        request_id="snap-stable",
        active_spectrum=active,
    )
    r1 = evaluator.evaluate(copy.deepcopy(req), raw_out=tmp_path / "snap-a.json")
    r2 = evaluator.evaluate(copy.deepcopy(req), raw_out=tmp_path / "snap-b.json")

    # same snapshot -> same contract ...
    assert comparable(r1.to_dict()) == comparable(r2.to_dict())
    # ... and byte-identical raw outputs
    ha = hashlib.sha256((tmp_path / "snap-a.json").read_bytes()).hexdigest()
    hb = hashlib.sha256((tmp_path / "snap-b.json").read_bytes()).hexdigest()
    assert ha == hb

    # canonical hash is order-independent: same services, different list order
    req_shuffled = make_request(
        transceiver_mode=f"sdon-lab-trx/{hs_mode}",
        request_id="snap-stable",
        active_spectrum=list(reversed(active)),
    )
    assert (
        req_shuffled["active_services_snapshot_sha256"]
        == req["active_services_snapshot_sha256"]
    )
    r3 = evaluator.evaluate(req_shuffled)
    assert comparable(r3.to_dict()) == comparable(r1.to_dict())

    # the snapshot state matters: empty spectrum baseline has higher GSNR
    empty = evaluator.evaluate(make_request(transceiver_mode=f"sdon-lab-trx/{hs_mode}"))
    assert r1.gsnr_db < empty.gsnr_db

    # a different snapshot (different occupancy) hashes differently
    other = make_request(
        transceiver_mode=f"sdon-lab-trx/{hs_mode}",
        request_id="snap-other",
        active_spectrum=[
            {
                "frequency_hz": 191500000000000.0,
                "slot_width_hz": 50e9,
                "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": hs_mode},
                "tx_power_dbm": 0.0,
            }
        ],
    )
    assert (
        other["active_services_snapshot_sha256"]
        != req["active_services_snapshot_sha256"]
    )


# --------------------------------------- Phase 6 addition: hardening fix ----
def test_stale_state_guard_reused_evaluator(evaluator, tmp_path):
    """Regression: multi-carrier detailed_rx evaluation on a REUSED evaluator
    after an OSNR-only evaluation must not read stale metric arrays.

    GNPy does not reset q_margin/remaining_margin between propagations on a
    shared designed network. Before the Phase 6 fix this crashed with
    IndexError (raw writer indexed a stale size-1 remaining_margin with a
    multi-carrier spectrum); the guard treats stale arrays as not produced.
    """
    osnr_req = make_request(transceiver_mode="sdon-lab-trx/QPSK-32GBd")
    hs_mode = "QPSK-32GBd-RX-HS"
    active = [
        {
            "frequency_hz": 191400000000000.0,
            "slot_width_hz": 50e9,
            "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": hs_mode},
            "tx_power_dbm": 0.0,
        }
    ]
    detailed_req = make_request(
        transceiver_mode=f"sdon-lab-trx/{hs_mode}",
        request_id="stale-check",
        active_spectrum=active,
    )

    evaluator.evaluate(copy.deepcopy(osnr_req))  # leaves size-1 remaining_margin
    r1 = evaluator.evaluate(
        copy.deepcopy(detailed_req), raw_out=tmp_path / "stale-1.json"
    )
    r2 = evaluator.evaluate(
        copy.deepcopy(detailed_req), raw_out=tmp_path / "stale-2.json"
    )
    assert r1.feasible and r2.feasible
    assert comparable(r1.to_dict()) == comparable(r2.to_dict())
    assert (tmp_path / "stale-1.json").read_bytes() == (
        tmp_path / "stale-2.json"
    ).read_bytes()
    # detailed block must carry q_margin, never the stale remaining_margin
    raw = json.loads((tmp_path / "stale-1.json").read_text())
    block = raw["forward"]["propagated_spectrum"][raw["forward"]["candidate_index"]]
    assert block["q_margin_db"] is not None
    assert block["remaining_margin_db"] is None
    # OSNR-only evaluation still works after detailed runs (other direction)
    r3 = evaluator.evaluate(copy.deepcopy(osnr_req))
    assert r3.pre_fec_ber is None and r3.q_margin_db is None


# --------------------------------------- Phase 6 addition: directionality ---
def test_bidirectional_directionality_aggregation(evaluator, tmp_path):
    """Plan 6.3 directionality: bidirectional = both directions evaluated,
    conservatively aggregated (feasible AND, worst-case metrics, union of
    reasons); per-direction detail in the raw file. Nothing is synthesised."""
    hs_mode = "QPSK-32GBd-RX-HS"
    fwd = evaluator.evaluate(
        make_request(transceiver_mode=f"sdon-lab-trx/{hs_mode}", request_id="dir-fwd")
    )
    rev = evaluator.evaluate(
        make_request(
            transceiver_mode=f"sdon-lab-trx/{hs_mode}",
            request_id="dir-rev",
            source="trx R4",
            destination="trx R1",
            candidate_path=["roadm R4", "roadm R2", "roadm R1"],
        )
    )
    bidir = evaluator.evaluate(
        make_request(
            transceiver_mode=f"sdon-lab-trx/{hs_mode}",
            request_id="dir-bidir",
            directionality="bidirectional",
        ),
        raw_out=tmp_path / "bidir-raw.json",
    )

    assert bidir.feasible == (fwd.feasible and rev.feasible)
    assert bidir.gsnr_db == pytest.approx(min(fwd.gsnr_db, rev.gsnr_db))
    assert bidir.osnr_db == pytest.approx(min(fwd.osnr_db, rev.osnr_db))
    assert bidir.q_margin_db == pytest.approx(min(fwd.q_margin_db, rev.q_margin_db))
    assert bidir.pre_fec_ber == pytest.approx(max(fwd.pre_fec_ber, rev.pre_fec_ber))
    assert (
        bidir.rejection_reasons
        == sorted(
            set(fwd.rejection_reasons) | set(rev.rejection_reasons),
            key=lambda r: (fwd.rejection_reasons + rev.rejection_reasons).index(r),
        )
        or bidir.rejection_reasons == []
    )

    raw = json.loads((tmp_path / "bidir-raw.json").read_text())
    assert raw["directionality"] == "bidirectional"
    assert raw["forward"]["path_elements"][0] == "trx R1"
    assert raw["forward"]["path_elements"][-1] == "trx R4"
    assert raw["reverse"]["path_elements"][0] == "trx R4"
    assert raw["reverse"]["path_elements"][-1] == "trx R1"
    assert raw["reverse"]["candidate_path"] == list(
        reversed(raw["forward"]["candidate_path"])
    )
    # unidirectional requests keep reverse=null
    uni_raw_out = tmp_path / "uni-raw.json"
    evaluator.evaluate(
        make_request(transceiver_mode=f"sdon-lab-trx/{hs_mode}", request_id="dir-uni"),
        raw_out=uni_raw_out,
    )
    uni = json.loads(uni_raw_out.read_text())
    assert uni["directionality"] == "unidirectional"
    assert uni["reverse"] is None


# --------------------------------------- Phase 6 addition: trust boundary ---
def test_request_contract_validation(evaluator):
    """Plan 6.3 reconciliation: the worker enforces the request contract at
    the trust boundary — structural violations AND semantic hash mismatches
    are explicit errors, never partially-evaluated or silently reinterpreted
    results."""
    valid = make_request()
    assert validate_request(valid) == []

    # structural (via QoTInputError at evaluate; validate_request agrees)
    r = copy.deepcopy(valid)
    del r["topology_id"]
    with pytest.raises(QoTInputError, match="missing required field: topology_id"):
        evaluator.evaluate(r)
    assert any("topology_id" in e for e in validate_request(r))

    r = copy.deepcopy(valid)
    r["schema_version"] = 2
    with pytest.raises(QoTInputError, match="schema_version"):
        evaluator.evaluate(r)

    r = copy.deepcopy(valid)
    r["request_id"] = "../escape"
    with pytest.raises(QoTInputError, match="request_id"):
        evaluator.evaluate(r)

    r = copy.deepcopy(valid)
    r["transceiver_mode"] = "QPSK-32GBd-RX"  # flat: missing trx_type
    with pytest.raises(QoTInputError, match="transceiver_mode"):
        evaluator.evaluate(r)

    r = copy.deepcopy(valid)
    r["directionality"] = "omni"
    with pytest.raises(QoTInputError, match="directionality"):
        evaluator.evaluate(r)

    r = copy.deepcopy(valid)
    r["bogus_field"] = 1
    with pytest.raises(QoTInputError, match="unexpected field"):
        evaluator.evaluate(r)

    # duplicate active frequencies
    r = make_request(
        active_spectrum=[
            {
                "frequency_hz": 191400000000000.0,
                "slot_width_hz": 50e9,
                "transceiver": {
                    "trx_type": "sdon-lab-trx",
                    "trx_mode": "QPSK-32GBd-RX-HS",
                },
            },
            {
                "frequency_hz": 191400000000000.0,
                "slot_width_hz": 50e9,
                "transceiver": {
                    "trx_type": "sdon-lab-trx",
                    "trx_mode": "QPSK-32GBd-RX-HS",
                },
            },
        ]
    )
    with pytest.raises(QoTInputError, match="duplicated"):
        evaluator.evaluate(r)

    # semantic: stale/wrong topology hash (stale-worker guard)
    r = copy.deepcopy(valid)
    r["topology_sha256"] = "0" * 64
    with pytest.raises(QoTInputError, match="topology_sha256 mismatch"):
        evaluator.evaluate(r)

    # semantic: snapshot hash not matching the supplied active_spectrum
    r = copy.deepcopy(valid)
    r["active_services_snapshot_sha256"] = "0" * 64
    with pytest.raises(QoTInputError, match="active_services_snapshot_sha256 mismatch"):
        evaluator.evaluate(r)

    # semantic: mixed receiver models in one spectrum are rejected (ADR-002 6)
    r = make_request(
        transceiver_mode="sdon-lab-trx/QPSK-32GBd-RX-HS",
        active_spectrum=[
            {
                "frequency_hz": 191400000000000.0,
                "slot_width_hz": 50e9,
                "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": "QPSK-32GBd"},
            }
        ],
    )
    with pytest.raises(QoTInputError, match="mixed receiver models"):
        evaluator.evaluate(r)

    # canonical snapshot hash is defined over the canonical serialisation
    assert (
        snapshot_sha256([])
        == "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    )
    assert QOT_REQUEST_SCHEMA["required"] == [
        "request_id",
        "topology_id",
        "topology_sha256",
        "active_services_snapshot_sha256",
        "source",
        "destination",
        "candidate_path",
        "spectrum",
        "transceiver_mode",
        "directionality",
    ]
