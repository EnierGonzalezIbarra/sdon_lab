"""SDON lab QoT worker — direct in-process GNPy v3 evaluation (integration option (a)).

TASK-A4-001 spike, productionised in TASK-A4-002 (Phase 6). Evaluates ONE
candidate path for ONE candidate channel against a designed network state
(optionally loaded with currently-active channels) and returns the typed QoT
result contract of plan 6.3 (see qot.contract).

Architecture mirrors the supported CLI flow (gnpy.tools.cli_examples):
  load_equipments_and_configs -> load_network -> designed_network (SI-reference
  design, same as `gnpy-path-request` does once) -> per-request propagation via
  gnpy.tools.worker_utils.transmission_simulation -> metric extraction from the
  destination Transceiver.

Dynamic state (plan 6.4): currently-active channels are represented by
`active_spectrum` in the request; the worker merges them with the candidate
carrier into one initial spectrum, so GNPy's nonlinear-interference computation
sees the true occupancy. `active_services_snapshot_sha256` is verified against
a canonical re-serialisation of `active_spectrum` (qot.contract) — a mismatch
is a 400/QoTInputError, never a silent reinterpretation. The network is NOT
redesigned per request (designed once on the SI reference); only propagation
sees the live load. See ADR-002 "Dynamic state" for the CLI limitations.

Request contract: plan 6.3 reconciled fields (qot.contract.QOT_REQUEST_SCHEMA):
  request_id, topology_id, topology_sha256, active_services_snapshot_sha256,
  source, destination, candidate_path, spectrum{center_frequency_hz,
  slot_width_hz}, transceiver_mode "<trx_type>/<trx_mode>", directionality
  ("unidirectional" | "bidirectional"); optional extensions: tx_power_dbm,
  active_spectrum, schema_version.

Directionality: "bidirectional" evaluates BOTH directions (reverse = reversed
candidate_path, source/destination swapped) and aggregates conservatively:
feasible = AND; each metric present only if every direction produced it, then
worst case (min osnr/gsnr/q_margin, max pre_fec_ber, min received_power_dbm);
rejection_reasons = union. Only GNPy-produced values are aggregated; nothing
is synthesised. Per-direction detail is in the raw result file.

Never fabricate: fields GNPy does not produce stay null (see qot.contract).
Stale-state guard: GNPy does not reset q_margin/remaining_margin between
propagations on a shared designed network; every metric array is length-checked
against the current spectrum and treated as "not produced" when stale.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import logging
import math
from pathlib import Path
from typing import Any, Optional

from gnpy.core import elements
from gnpy.core.equipment import trx_mode_params
from gnpy.core.info import Carrier
from gnpy.core.science_utils import ber_lin_ideal_transceiver
from gnpy.core.utils import db2lin, dbm2watt, watt2dbm
from gnpy.topology.request import PathRequest
from gnpy.tools.json_io import load_equipments_and_configs, load_network
from gnpy.tools.worker_utils import designed_network, transmission_simulation

from qot.contract import (
    QOT_RESULT_SCHEMA,
    QoTResult,
    SCHEMA_VERSION,
    REASON_Q_MARGIN_NEGATIVE,
    REASON_RX_POWER_OUT_OF_RANGE,
    REASON_NO_FEASIBILITY_MARGIN,
    REASON_RECEIVER_MODEL_UNDEFINED,
    snapshot_sha256,
    validate_request,
    validate_result,
)

_logger = logging.getLogger(__name__)

# detailed_rx keys required together for receiver-aware (BER/Q) evaluation,
# per gnpy/core/equipment.py trx_mode_params docstring and plan 6.2.
DETAILED_RX_REQUIRED_KEYS = (
    "k1",
    "k2",
    "BER-threshold",
    "snr_trx_db_0.1nm",
    "snr_prx_db_0.1nm",
    "rx-ref-channel-power-dbm",
)


class QoTInputError(ValueError):
    """Explicit validation error for malformed/insufficient QoT input.

    Raised instead of letting GNPy produce a fabricated or undefined result
    (plan 6.5 item 8: invalid/missing receiver parameters must be an explicit
    error, never a fabricated BER).
    """


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise QoTInputError(msg)


def _validate_detailed_rx(rx: dict, where: str) -> None:
    _require(isinstance(rx, dict), f"{where}: detailed_rx must be a dict")
    missing = [k for k in DETAILED_RX_REQUIRED_KEYS if k not in rx]
    _require(
        not missing,
        f"{where}: detailed_rx missing required keys {missing} "
        f"(required together per GNPy docs); refusing to evaluate",
    )
    for k in ("k1", "k2", "BER-threshold", "snr_trx_db_0.1nm", "snr_prx_db_0.1nm"):
        v = rx[k]
        _require(
            isinstance(v, (int, float)) and math.isfinite(v),
            f"{where}: detailed_rx[{k!r}] must be a finite number, got {v!r}",
        )
    _require(
        rx["k1"] > 0 and rx["k2"] > 0,
        f"{where}: detailed_rx k1/k2 must be > 0 for the ideal-transceiver "
        f"BER model (ber = k1*erfc(sqrt(k2*snr))), got k1={rx['k1']} k2={rx['k2']}",
    )
    _require(
        rx["BER-threshold"] > 0 and rx["BER-threshold"] < 0.5,
        f"{where}: detailed_rx['BER-threshold'] must be in (0, 0.5) linear, got {rx['BER-threshold']}",
    )


def _carrier_from_mode(
    mode: dict, freq_hz: float, slot_width_hz: float, tx_power_dbm: float, label: str
) -> Carrier:
    rx = mode.get("detailed_rx") or {}
    return Carrier(
        delta_pdb=0,
        baud_rate=mode["baud_rate"],
        slot_width=slot_width_hz,
        roll_off=mode["roll_off"],
        tx_osnr=mode["tx_osnr"],
        tx_power=dbm2watt(tx_power_dbm),
        required_osnr_db_01nm=mode["OSNR"],
        penalties={},
        rx_channel_power_min_dbm=mode.get("rx_channel_power_min_dbm"),
        rx_channel_power_max_dbm=mode.get("rx_channel_power_max_dbm"),
        detailed_rx=rx if rx else None,
        label=label,
    )


def _worst(vals: list, agg: str) -> Optional[float]:
    """Aggregate a metric across directions. Present only if EVERY direction
    produced it (None anywhere -> None: never aggregate partial information)."""
    if any(v is None for v in vals):
        return None
    return min(vals) if agg == "min" else max(vals)


def _aggregate_bidirectional(fwd: QoTResult, rev: QoTResult) -> QoTResult:
    """Conservative aggregation of two real GNPy results (plan 6.3 directionality).

    Nothing is synthesised: every value comes from one of the two evaluations.
    """
    reasons = list(fwd.rejection_reasons)
    for r in rev.rejection_reasons:
        if r not in reasons:
            reasons.append(r)
    return QoTResult(
        schema_version=SCHEMA_VERSION,
        request_id=fwd.request_id,
        candidate_path=fwd.candidate_path,
        mode=fwd.mode,
        feasible=fwd.feasible and rev.feasible,
        osnr_db=_worst([fwd.osnr_db, rev.osnr_db], "min"),
        gsnr_db=_worst([fwd.gsnr_db, rev.gsnr_db], "min"),
        pre_fec_ber=_worst([fwd.pre_fec_ber, rev.pre_fec_ber], "max"),
        q_margin_db=_worst([fwd.q_margin_db, rev.q_margin_db], "min"),
        received_power_dbm=_worst(
            [fwd.received_power_dbm, rev.received_power_dbm], "min"
        ),
        rejection_reasons=reasons,
        gnpy_version=fwd.gnpy_version,
        model_sha256=fwd.model_sha256,
        raw_result_file=None,
    )


class QoTEvaluator:
    """Loads the pinned model set once, designs the network once, evaluates requests.

    Parameters
    ----------
    eqpt_path, topology_path: project model files (hashed into model_sha256 /
        topology_sha256, both echoed in results/raw output).
    design: if True, run the SI-reference network design at init (same design the
        `gnpy-path-request` CLI performs once before serving requests). Set False
        only when re-using a network that was designed previously (warm worker).
    """

    def __init__(
        self, eqpt_path: str | Path, topology_path: str | Path, design: bool = True
    ):
        self.eqpt_path = Path(eqpt_path)
        self.topology_path = Path(topology_path)
        # model identity for the contract: the equipment/receiver profile file.
        self.model_sha256 = sha256_file(self.eqpt_path)
        self.topology_sha256 = sha256_file(self.topology_path)
        from importlib.metadata import version

        self.gnpy_version = version("gnpy")
        logging.getLogger("gnpy").setLevel(logging.WARNING)
        self.equipment = load_equipments_and_configs(self.eqpt_path, [], [])
        self.network = load_network(self.topology_path, self.equipment)
        # topology_id identity (plan 6.3): the generated canonical artifact
        # embeds network_name; cross-checked against the request when present.
        self.topology_id: Optional[str] = self.network.graph.get("network_name")
        self.design_log: Optional[str] = None
        if design:
            self.design()

    def design(self) -> None:
        """SI-reference design (no service): fills amp gains/VOAs for the SI channel set.

        Identical call pattern to gnpy-path-request's one-time design step.
        stdout is captured (GNPy design prints a summary) into self.design_log.
        """
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            _network, _req, self.ref_req = designed_network(
                self.equipment, self.network
            )
        self.design_log = buf.getvalue()

    # ------------------------------------------------------------------ #

    def _mode_of(self, trx_type: str, trx_mode: str) -> dict:
        try:
            return trx_mode_params(self.equipment, trx_type, trx_mode, True)
        except Exception as e:  # EquipmentConfigError and friends
            raise QoTInputError(
                f"transceiver mode {trx_type}/{trx_mode} not usable: {e}"
            ) from e

    def evaluate(
        self, request: dict[str, Any], raw_out: str | Path | None = None
    ) -> QoTResult:
        """Evaluate one candidate path. Returns the typed contract (qot.contract).

        Request keys: plan 6.3 reconciled set (see module docstring /
        qot.contract.QOT_REQUEST_SCHEMA). Raises QoTInputError on any
        structural/semantic violation — never a partially-evaluated result.
        """
        violations = validate_request(request)
        _require(not violations, f"invalid QoT request: {violations}")

        # Semantic checks against the loaded model set (stale-worker guards).
        _require(
            request["topology_sha256"] == self.topology_sha256,
            f"topology_sha256 mismatch: request {request['topology_sha256']} != "
            f"loaded topology {self.topology_sha256} ({self.topology_path}); "
            "worker is stale — restart it with the current topology",
        )
        if self.topology_id is not None:
            _require(
                request["topology_id"] == self.topology_id,
                f"topology_id mismatch: request {request['topology_id']!r} != "
                f"loaded topology {self.topology_id!r}",
            )
        active = request.get("active_spectrum") or []
        expected_snap = snapshot_sha256(active)
        _require(
            request["active_services_snapshot_sha256"] == expected_snap,
            "active_services_snapshot_sha256 mismatch: request "
            f"{request['active_services_snapshot_sha256']} != recomputed "
            f"{expected_snap} over canonical(active_spectrum); the declared "
            "snapshot does not describe the supplied active_spectrum",
        )

        trx_type, trx_mode = request["transceiver_mode"].split("/")
        directionality = request["directionality"]

        fwd_result, fwd_raw = self._evaluate_direction(
            request, trx_type, trx_mode, reverse=False
        )
        if directionality == "unidirectional":
            result, raw = (
                fwd_result,
                {
                    "directionality": "unidirectional",
                    "forward": fwd_raw,
                    "reverse": None,
                },
            )
        else:
            rev_result, rev_raw = self._evaluate_direction(
                request, trx_type, trx_mode, reverse=True
            )
            result = _aggregate_bidirectional(fwd_result, rev_result)
            raw = {
                "directionality": "bidirectional",
                "forward": fwd_raw,
                "reverse": rev_raw,
            }

        raw = {
            "request": request,
            "model_sha256": self.model_sha256,
            "topology_sha256": self.topology_sha256,
            "gnpy_version": self.gnpy_version,
            **raw,
        }
        violations = validate_result(result.to_dict())
        _require(not violations, f"internal contract violation: {violations}")

        if raw_out is not None:
            raw_out = Path(raw_out)
            raw_out.parent.mkdir(parents=True, exist_ok=True)
            with open(raw_out, "w", encoding="utf-8") as f:
                json.dump(raw, f, indent=2, sort_keys=True)
                f.write("\n")
            result.raw_result_file = str(raw_out)
        return result

    # ------------------------------------------------------------------ #

    def _evaluate_direction(
        self, request: dict[str, Any], trx_type: str, trx_mode: str, reverse: bool
    ) -> tuple[QoTResult, dict]:
        """Propagate ONE direction; returns (contract result, raw direction block)."""
        cand_path = list(request["candidate_path"])
        if reverse:
            cand_path = list(reversed(cand_path))
            source = request["destination"]
            destination = request["source"]
        else:
            source = request["source"]
            destination = request["destination"]

        spec = request["spectrum"]
        freq = float(spec["center_frequency_hz"])
        slot = float(spec["slot_width_hz"])
        mode = self._mode_of(trx_type, trx_mode)
        _require(
            mode["baud_rate"] <= slot,
            f"mode {trx_mode} baud_rate {mode['baud_rate']} exceeds slot_width {slot}",
        )

        si = self.equipment["SI"]["default"]
        tx_power_dbm = float(
            request.get(
                "tx_power_dbm",
                si.tx_power_dbm if si.tx_power_dbm is not None else si.power_dbm,
            )
        )

        # --- build spectrum: candidate + active carriers ----------------- #
        active = request.get("active_spectrum") or []
        spectrum: dict[float, Carrier] = {}
        for i, act in enumerate(active):
            amode = self._mode_of(
                act["transceiver"]["trx_type"], act["transceiver"]["trx_mode"]
            )
            afreq = float(act["frequency_hz"])
            aslot = float(act.get("slot_width_hz", slot))
            _require(
                afreq not in spectrum, f"active carrier frequency {afreq} duplicated"
            )
            spectrum[afreq] = _carrier_from_mode(
                amode,
                afreq,
                aslot,
                float(act.get("tx_power_dbm", tx_power_dbm)),
                f"active-{i}",
            )
        rx = mode.get("detailed_rx") or {}
        if rx:
            # GNPy 3.0.1 calc_feasibility picks the receiver-aware branch only if
            # NO carrier has an empty detailed_rx; mixed models are undefined.
            for afreq, ac in spectrum.items():
                _require(
                    ac.detailed_rx,
                    f"active carrier {afreq} has no detailed_rx while candidate mode "
                    f"{trx_mode} does: GNPy 3.0.1 cannot compute mixed receiver models "
                    f"in one spectrum (see ADR-002). Give all carriers detailed_rx or none.",
                )
            _validate_detailed_rx(rx, f"mode {trx_type}/{trx_mode}")
        candidate_idx = len(spectrum)  # candidate is appended last
        spectrum[freq] = _carrier_from_mode(mode, freq, slot, tx_power_dbm, "candidate")

        # --- PathRequest, same construction as gnpy.tools.json_io.requests_from_json ---
        trx_params = mode
        params = {
            "request_id": str(request["request_id"]),
            "trx_type": trx_type,
            "trx_mode": trx_mode,
            "source": source,
            "destination": destination,
            "bidir": False,
            "nodes_list": cand_path + [destination],
            "loose_list": ["STRICT"] * (len(cand_path) + 1),
            "format": trx_mode,
            "spacing": slot,
            "path_bandwidth": slot,
            "power": dbm2watt(tx_power_dbm),
            "tx_power": dbm2watt(tx_power_dbm),
            "nb_channel": 1,
            "effective_freq_slot": [{"N": None, "M": None}],
        }
        params.update(trx_params)
        params["f_min"] = freq - slot / 2
        params["f_max"] = freq + slot / 2
        rq = PathRequest(**params)
        rq.initial_spectrum = spectrum

        # --- propagate (same call the transmission CLI makes) ------------ #
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            path, _propagations, _powers, infos = transmission_simulation(
                self.equipment, self.network, rq, self.ref_req
            )
        propagation_log = buf.getvalue()

        # --- extract metrics --------------------------------------------- #
        trx = path[-1]
        _require(
            isinstance(trx, elements.Transceiver),
            "propagation did not end on a transceiver",
        )
        freqs = [float(f) for f in infos.frequency]
        n = len(freqs)
        try:
            idx = freqs.index(freq)
        except ValueError:
            raise QoTInputError(
                f"candidate frequency {freq} not found in propagated spectrum {freqs}"
            )

        # Stale-state guard: GNPy does not reset per-propagation metric arrays
        # on the shared designed network (e.g. q_margin/remaining_margin are
        # only assigned in one calc_feasibility branch). An array whose length
        # does not match the CURRENT spectrum was not produced by this
        # propagation: treat it as not produced (null), never as data.
        def _arr(x, name: str, required: bool = False):
            if x is None:
                if required:
                    raise QoTInputError(f"internal: {name} was not produced")
                return None
            try:
                size = len(x)
            except TypeError:
                if required:
                    raise QoTInputError(f"internal: {name} is not an array")
                return None
            if size != n:
                if required:
                    raise QoTInputError(
                        f"internal: {name} length {size} != current spectrum {n}"
                    )
                return None
            return x

        def _num(x):
            # NaN/inf are not JSON-representable and not physical measurements;
            # sanitise to null (contract: null = GNPy did not produce a number).
            if x is None:
                return None
            x = float(x)
            return x if math.isfinite(x) else None

        osnr_arr = _arr(trx.osnr_ase, "osnr_ase")
        osnr01_arr = _arr(trx.osnr_ase_01nm, "osnr_ase_01nm")
        osnrnli_arr = _arr(trx.osnr_nli, "osnr_nli")
        gsnr_arr = _arr(trx.snr, "snr")
        gsnr01_arr = _arr(trx.snr_01nm, "snr_01nm")
        rxp_arr = _arr(trx.rx_power_dbm, "rx_power_dbm")
        penalty_arr = _arr(trx.total_penalty, "total_penalty", required=True)
        total_penalty = float(penalty_arr[idx])
        detailed = bool(rx)
        # q_margin is only produced by calc_feasibility in the detailed branch;
        # remaining_margin only in the OSNR-only branch. Never read the other.
        q_margin_arr = _arr(trx.q_margin, "q_margin") if detailed else None
        remaining_margin_arr = (
            _arr(trx.remaining_margin, "remaining_margin") if not detailed else None
        )
        # raw_snr_tot is produced ONLY on the receiver-aware (detailed_rx) path:
        # Transceiver.__init__ does not initialise it (pinned gnpy elements.py)
        # and update_rx_snr assigns it only when detailed_rx is present. An
        # OSNR-only evaluation must not reference it at all — on a fresh worker
        # (first call) the attribute does not exist yet (TASK-A4-003). Same
        # "not produced -> null" philosophy as the stale-state guard above.
        raw_snr_tot_arr = (
            _arr(getattr(trx, "raw_snr_tot", None), "raw_snr_tot") if detailed else None
        )

        osnr_db = _num(osnr_arr[idx]) if osnr_arr is not None else None
        gsnr_db = _num(gsnr_arr[idx]) if gsnr_arr is not None else None
        rx_power_dbm = _num(rxp_arr[idx]) if rxp_arr is not None else None

        q_margin_db = None
        pre_fec_ber = None
        margin = None
        if detailed:
            q_margin_db = _num(q_margin_arr[idx]) if q_margin_arr is not None else None
            margin = q_margin_db
            # GNPy 3.0.1 computes BER inside calc_feasibility but does not export it.
            # Recompute with the SAME pinned model function and SAME inputs GNPy used
            # (Transceiver.raw_snr_tot - Transceiver.total_penalty). NOTE: upstream
            # passes the dB-scale snr_sum result into ber_lin_ideal_transceiver whose
            # docstring says 'linear'; we replicate the call exactly to stay consistent
            # with q_margin (observation recorded in ADR-002).
            if raw_snr_tot_arr is not None:
                try:
                    snr_arg = raw_snr_tot_arr[idx] - total_penalty
                    if math.isfinite(snr_arg) and snr_arg >= 0:
                        pre_fec_ber = _num(
                            ber_lin_ideal_transceiver(rx["k1"], rx["k2"], snr_arg)
                        )
                except (AttributeError, TypeError, ValueError):
                    pre_fec_ber = None
        else:
            margin = (
                _num(remaining_margin_arr[idx])
                if remaining_margin_arr is not None
                else None
            )

        reasons: list[str] = []
        feasible = True
        if math.isinf(total_penalty):
            feasible = False
            reasons.append(REASON_RX_POWER_OUT_OF_RANGE)
        elif detailed and (q_margin_db is None or q_margin_db < 0):
            feasible = False
            reasons.append(
                REASON_Q_MARGIN_NEGATIVE
                if q_margin_db is not None
                else REASON_RECEIVER_MODEL_UNDEFINED
            )
        elif not detailed and (margin is None or margin < 0):
            feasible = False
            reasons.append(REASON_NO_FEASIBILITY_MARGIN)

        # per-carrier context for active channels (raw result only; does not gate `feasible`).
        # Carrier order in the propagated spectrum = insertion order of the spectrum dict.
        active_report = []
        freq_order = list(spectrum.keys())
        margin_arr = q_margin_arr if detailed else remaining_margin_arr
        for i in range(candidate_idx):
            m = _num(margin_arr[i]) if margin_arr is not None else None
            active_report.append({"frequency_hz": freq_order[i], "margin_db": m})

        result = QoTResult(
            schema_version=SCHEMA_VERSION,
            request_id=str(request["request_id"]),
            candidate_path=list(request["candidate_path"]),
            mode=f"{trx_type}/{trx_mode}",
            feasible=feasible,
            osnr_db=osnr_db,
            gsnr_db=gsnr_db,
            pre_fec_ber=pre_fec_ber,
            q_margin_db=q_margin_db,
            received_power_dbm=rx_power_dbm,
            rejection_reasons=reasons,
            gnpy_version=self.gnpy_version,
            model_sha256=self.model_sha256,
            raw_result_file=None,
        )

        dir_raw = {
            "direction": "reverse" if reverse else "forward",
            "source": source,
            "destination": destination,
            "candidate_path": cand_path,
            "path_elements": [e.uid for e in path],
            "propagated_spectrum": [
                {
                    "index": i,
                    "frequency_hz": float(f),
                    "label": infos.label[i],
                    "osnr_ase_db_signal_bw": _num(osnr_arr[i])
                    if osnr_arr is not None
                    else None,
                    "osnr_ase_db_0p1nm": _num(osnr01_arr[i])
                    if osnr01_arr is not None
                    else None,
                    "osnr_nli_db": _num(osnrnli_arr[i])
                    if osnrnli_arr is not None
                    else None,
                    "gsnr_db_signal_bw": _num(gsnr_arr[i])
                    if gsnr_arr is not None
                    else None,
                    "gsnr_db_0p1nm": _num(gsnr01_arr[i])
                    if gsnr01_arr is not None
                    else None,
                    "received_power_dbm": _num(rxp_arr[i])
                    if rxp_arr is not None
                    else None,
                    "total_penalty_db": _num(penalty_arr[i]),
                    "q_margin_db": _num(q_margin_arr[i])
                    if q_margin_arr is not None
                    else None,
                    "remaining_margin_db": (
                        _num(remaining_margin_arr[i])
                        if remaining_margin_arr is not None
                        else None
                    ),
                }
                for i, f in enumerate(freqs)
            ],
            "candidate_index": idx,
            "active_carrier_report": active_report,
            "design_log": self.design_log,
            "propagation_log": propagation_log,
        }
        return result, dir_raw
