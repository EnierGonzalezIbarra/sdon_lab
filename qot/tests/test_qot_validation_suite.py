"""QoT validation suite — TASK-A4-001, plan section 6.5 (items 1-10).

Run:  .venv/bin/python -m pytest qot/tests/ -v
(test-only dependency pytest: qot/requirements-test.lock.txt, NOT the runtime lock)

Each test maps 1:1 to a required test in plan 6.5. Controlled-impairment tests
mutate the in-memory network and restore it, mirroring the sensitivity study in
evidence/spikes/gnpy-v3/sensitivity/.
"""

from __future__ import annotations

import copy
import json

import pytest

from conftest import (  # noqa: F401  (pytest adds the test dir to sys.path)
    EQPT,
    TOPO,
    MULTI_REQUEST,
    make_request,
    load_eqpt_dict,
    write_eqpt,
    sdon_mode,
    set_mode_detailed_rx,
)
from qot.contract import (  # noqa: E402
    QOT_RESULT_SCHEMA,
    REASON_Q_MARGIN_NEGATIVE,
    REASON_RX_POWER_OUT_OF_RANGE,
    validate_result,
)
from qot.worker import QoTInputError, QoTEvaluator, sha256_file  # noqa: E402

FIBER_UID = "fiber (Lannion_CAS -> Stbrieuc)-F056"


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
    """2. Increasing fiber attenuation does not improve received QoT."""
    req = copy.deepcopy(MULTI_REQUEST)
    base = evaluator.evaluate(req)
    fiber = next(n for n in evaluator.network.nodes() if n.uid == FIBER_UID)
    orig = fiber.params._loss_coef
    try:
        fiber.params._loss_coef = orig + 0.0001  # +0.1 dB/km on the 60 km span
        worse = evaluator.evaluate(copy.deepcopy(req))
    finally:
        fiber.params._loss_coef = orig
    assert worse.osnr_db <= base.osnr_db
    assert worse.gsnr_db <= base.gsnr_db
    assert worse.pre_fec_ber >= base.pre_fec_ber
    assert worse.osnr_db < base.osnr_db  # strictly worse somewhere (direction)


# ---------------------------------------------------------------- 6.5.3 ----
def test_edfa_nf_does_not_improve_noise_performance(evaluator):
    """3. Increasing amplifier noise figure does not improve computed noise performance."""
    req = copy.deepcopy(MULTI_REQUEST)
    base = evaluator.evaluate(req)
    saved = []
    try:
        for node in evaluator.network.nodes():
            if type(node).__name__ == "Edfa" and node.uid in {
                "east edfa in Lannion_CAS to Stbrieuc",
                "east edfa in Stbrieuc to Rennes_STA",
                "west edfa in Rennes_STA to Stbrieuc",
            }:
                nm = node.params.nf_model
                saved.append((node, nm))
                node.params.nf_model = nm._replace(nf1=nm.nf1 + 2.0, nf2=nm.nf2 + 2.0)
        assert saved, "no path EDFAs found to perturb"
        worse = evaluator.evaluate(copy.deepcopy(req))
    finally:
        for node, nm in saved:
            node.params.nf_model = nm
    assert worse.osnr_db < base.osnr_db
    assert worse.gsnr_db < base.gsnr_db


# ---------------------------------------------------------------- 6.5.4 ----
def test_higher_order_mode_rejected_before_lower_order(fresh_evaluator, tmp_path):
    """4. A higher-order mode is rejected before a lower-order mode when the
    configured receiver feasibility requires it.

    Admission semantics A5 relies on: iterate modes in configured order, take
    the first feasible. Here the higher-order mode carries a stricter BER
    threshold (1e-12, i.e. Q(threshold) far above the operating point) so it
    MUST be rejected on the controlled multi-span path, while the lower-order
    QPSK mode stays feasible.
    """
    cfg = load_eqpt_dict()
    ho = copy.deepcopy(sdon_mode(cfg, "QPSK-32GBd-RX-HS"))
    ho["format"] = "QAM16-32GBd-RX-HO"  # higher-order symbol family
    ho["bit_rate"] = 128000000000.0
    ho["OSNR"] = 16.0
    ho["cost"] = 2
    ho["detailed_rx"] = dict(ho["detailed_rx"], **{"BER-threshold": 1e-12})
    cfg["Transceiver"] = [
        t if t.get("type_variety") != "sdon-lab-trx" else dict(t, mode=[*t["mode"], ho])
        for t in cfg["Transceiver"]
    ]
    eqpt = write_eqpt(tmp_path, cfg)
    ev = fresh_evaluator(eqpt)

    def admit_first_feasible(modes: list[str]):
        for m in modes:
            res = ev.evaluate(
                make_request(transceiver={"trx_type": "sdon-lab-trx", "trx_mode": m})
            )
            if res.feasible:
                return m, res
        return None, None

    selected, res = admit_first_feasible(["QAM16-32GBd-RX-HO", "QPSK-32GBd-RX-HS"])
    ho_res = ev.evaluate(
        make_request(
            transceiver={"trx_type": "sdon-lab-trx", "trx_mode": "QAM16-32GBd-RX-HO"}
        )
    )
    assert not ho_res.feasible
    assert REASON_Q_MARGIN_NEGATIVE in ho_res.rejection_reasons
    assert selected == "QPSK-32GBd-RX-HS"
    assert res.feasible


# ---------------------------------------------------------------- 6.5.5 ----
def test_rx_power_limit_violation_rejected(fresh_evaluator, tmp_path):
    """5. A receiver-power limit violation is rejected."""
    cfg = load_eqpt_dict()
    # 125 km path lands at rx_power ~= -20 dBm (ROADM target); force the
    # lower bound above it.
    sdon_mode(cfg, "QPSK-32GBd-RX-HS")["rx-channel-power-min-dbm"] = -19.0
    eqpt = write_eqpt(tmp_path, cfg)
    ev = fresh_evaluator(eqpt)
    res = ev.evaluate(copy.deepcopy(MULTI_REQUEST))
    assert not res.feasible
    assert REASON_RX_POWER_OUT_OF_RANGE in res.rejection_reasons


# ---------------------------------------------------------------- 6.5.6 ----
def test_ber_threshold_direction(fresh_evaluator, tmp_path):
    """6. A BER threshold change changes feasibility in the expected direction.

    q_margin = Q(ber) - Q(BER-threshold): a stricter (smaller) threshold raises
    Q(threshold) and can flip feasibility to infeasible; a looser (larger)
    threshold does the opposite. Both directions are checked on the same path.
    """
    cfg_strict = load_eqpt_dict()
    sdon_mode(cfg_strict, "QPSK-32GBd-RX-HS")["detailed_rx"]["BER-threshold"] = 1e-12
    cfg_loose = load_eqpt_dict()
    sdon_mode(cfg_loose, "QPSK-32GBd-RX-HS")["detailed_rx"]["BER-threshold"] = 0.4

    strict = fresh_evaluator(write_eqpt(tmp_path, cfg_strict, "eqpt_strict.json"))
    loose = fresh_evaluator(write_eqpt(tmp_path, cfg_loose, "eqpt_loose.json"))

    r_strict = strict.evaluate(copy.deepcopy(MULTI_REQUEST))
    r_loose = loose.evaluate(copy.deepcopy(MULTI_REQUEST))
    r_base = fresh_evaluator().evaluate(copy.deepcopy(MULTI_REQUEST))

    assert not r_strict.feasible
    assert REASON_Q_MARGIN_NEGATIVE in r_strict.rejection_reasons
    assert r_base.feasible
    assert r_loose.feasible
    assert r_loose.q_margin_db > r_base.q_margin_db > r_strict.q_margin_db


# ---------------------------------------------------------------- 6.5.7 ----
def test_removed_link_cannot_be_selected(fresh_evaluator, tmp_path):
    """7. A link removed from the topology cannot be selected in a new path.

    Removing a span means removing its elements AND connections (a dangling
    element makes load_network refuse the topology outright). The complete
    forward Lannion->Stbrieuc->Rennes corridor is removed (3 EDFAs + 2
    fibers); the reverse corridor uses different elements and stays intact,
    so the topology remains loadable. The removed fiber must then be absent
    from the network graph and from any selected path (or the request fails).
    """
    removed = {
        "east edfa in Lannion_CAS to Stbrieuc",
        "fiber (Lannion_CAS -> Stbrieuc)-F056",
        "east edfa in Stbrieuc to Rennes_STA",
        "fiber (Stbrieuc -> Rennes_STA)-F057",
        "west edfa in Rennes_STA to Stbrieuc",
    }
    topo = json.loads(TOPO.read_text())
    topo["elements"] = [e for e in topo["elements"] if e["uid"] not in removed]
    topo["connections"] = [
        c
        for c in topo["connections"]
        if c["from_node"] not in removed and c["to_node"] not in removed
    ]
    p = tmp_path / "topo_no_f056.json"
    p.write_text(json.dumps(topo))
    ev = fresh_evaluator(topo=p)
    assert FIBER_UID not in {n.uid for n in ev.network.nodes()}
    try:
        ev.evaluate(
            copy.deepcopy(MULTI_REQUEST), raw_out=tmp_path / "removed-link-raw.json"
        )
    except Exception:
        return  # no alternate forward route: the link is unselectable by definition
    raw = json.loads((tmp_path / "removed-link-raw.json").read_text())
    assert FIBER_UID not in raw["path_elements"]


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
    from qot.worker import _validate_detailed_rx

    with pytest.raises(QoTInputError, match="missing required keys"):
        _validate_detailed_rx({"k2": 0.5}, "unit-test")

    # (d) OSNR-only mode -> BER/Q fields are null, never fabricated
    res = evaluator.evaluate(
        make_request(transceiver={"trx_type": "sdon-lab-trx", "trx_mode": "QPSK-32GBd"})
    )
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
                if m["format"] == "QAM16-32GBd":
                    m["cost"] = 99  # inert for propagation; changes the file hash
    eqpt2 = write_eqpt(tmp_path, cfg, "eqpt_hash_changed.json")
    ev2 = fresh_evaluator(eqpt2)
    res = ev2.evaluate(make_request())
    assert res.model_sha256 == sha256_file(eqpt2)
    assert res.model_sha256 != evaluator.model_sha256
