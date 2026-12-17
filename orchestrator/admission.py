"""§7.2 twelve-step admission pipeline.

For each arriving demand the pipeline walks the plan's twelve steps in order.
The two hard ordering invariants the gate depends on:

  * QoT AND spectrum checks COMPLETE and the reservation is COMMITTED in SQLite
    BEFORE any adapter/ONOS call (steps 5-8 precede step 9). Evidence: the QoT
    evaluation rows + the reservation row are timestamped before the adapter
    submit.
  * ACTIVE is set ONLY after the adapter reports PROVISIONED and the emulator
    footprint is verified (steps 10-12). Never on HTTP 200 alone.

Step map (plan §7.2):
  1  validate endpoints / bit rate / directionality / hold time / modes / grid
  2  consistent snapshot (topology + failed resources + active services +
     reservations) inside ONE transaction
  3  up to K loop-free candidate paths (K configurable, value recorded)
  4  eligible modes + spectrum slots per candidate
  5  QoT feasibility per (path, mode, slot) with the active-channel snapshot
  6  policy rejection (declared OSNR/Q-margin/BER/RX-power; nulls-semantic)
  7  route/wavelength policy over the feasible candidates
  8  TRANSACTIONAL reservation before any ONOS call (unique constraint + lock)
  9  submit via the adapter (serialized single-lightpath queue)
  10 bounded wait for adapter + emulator convergence
  11 verify the optical connection (emulator footprint via /state dump)
  12 ACTIVE only after all checks; on error release after cleanup known

Grid enforcement (ADR-002 §14.7 item 2) lives in step 1: a requested centre
frequency that is not an exact fixture-grid position is rejected BLOCKED_INVALID
(the plan §6.3 example 193.1 THz is outside 191.35-191.70 THz).
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

from . import config, routing, statemachine
from .adapter_client import AdapterClient, AdapterError
from .qot_client import QoTClient, QoTError, candidate_feasible
from .store import Store, SlotTaken
from .topology_model import TopologyModel, get_topology


class ProvisioningFailed(Exception):
    pass


@dataclass
class ServiceRequest:
    """An arriving demand (plan §7.2 input)."""

    source: str  # terminal id, e.g. "T-R1"
    destination: str  # terminal id, e.g. "T-R4"
    directionality: str = "bidirectional"
    mode: Optional[str] = None  # specific mode name; None = first-feasible
    slot: Optional[int] = None  # specific 1-based slot; None = first-fit
    center_frequency_hz: Optional[float] = None  # if set, grid-enforced in step 1
    bit_rate_bps: Optional[int] = None
    hold_time_s: int = config.DEFAULT_HOLD_TIME_S
    k: int = config.DEFAULT_K
    request_id: Optional[str] = None
    correlation_id: Optional[str] = None  # adapter cid (default = request_id)
    # Per-request admission policy override (declared thresholds). None = use
    # config.POLICY. Recorded verbatim in the run manifest so the evidence always
    # shows the thresholds ACTUALLY enforced (plan §7.3). Nulls-semantic: a
    # threshold is only applied to a metric the mode can produce.
    policy: Optional[dict] = None

    def resolved_request_id(self) -> str:
        return self.request_id or f"req-{uuid.uuid4().hex[:16]}"

    def resolved_correlation_id(self) -> str:
        return self.correlation_id or self.resolved_request_id()

    def effective_policy(self) -> dict:
        """The policy actually enforced for this request (override merged over the
        declared defaults). Returned as a fresh dict so callers can record it."""
        return {**config.POLICY, **(self.policy or {})}


@dataclass
class AdmissionResult:
    request_id: str
    run_id: str
    final_state: str
    reason: str
    selected: Optional[routing.CandidateEntry] = None
    events: list = field(default_factory=list)
    cleanup_actions: list = field(default_factory=list)


class AdmissionPipeline:
    def __init__(
        self,
        store: Store,
        topo: Optional[TopologyModel] = None,
        qot: Optional[QoTClient] = None,
        adapter: Optional[AdapterClient] = None,
    ):
        self.store = store
        self.topo = topo or get_topology()
        self.qot = qot or QoTClient()
        self.adapter = adapter or AdapterClient()

    # -- step 1: validation -------------------------------------------------- #

    def validate(self, req: ServiceRequest) -> list[str]:
        errors: list[str] = []
        # endpoints
        try:
            self.topo.terminal_node(req.source)
            self.topo.terminal_node(req.destination)
        except ValueError as e:
            errors.append(f"unknown endpoint: {e}")
        # directionality
        if req.directionality not in config.DIRECTIONS:
            errors.append(
                f"directionality {req.directionality!r} not in {config.DIRECTIONS}"
            )
        # mode allowlist (MODES.md, not the lagging fixture field)
        if req.mode is not None and req.mode not in config.MODE_ALLOWLIST:
            errors.append(f"mode {req.mode!r} not in allowlist {config.MODE_ORDER}")
        # bit rate consistency with the mode
        if req.mode is not None and req.bit_rate_bps is not None:
            expected = config.MODE_ALLOWLIST[req.mode]["bit_rate_bps"]
            if req.bit_rate_bps != expected:
                errors.append(
                    f"bit_rate_bps {req.bit_rate_bps} != mode {req.mode} rate {expected}"
                )
        # hold time
        if req.hold_time_s < config.MIN_HOLD_TIME_S:
            errors.append(
                f"hold_time_s {req.hold_time_s} < min {config.MIN_HOLD_TIME_S}"
            )
        # GRID ENFORCEMENT (ADR-002 §14.7 item 2): a raw centre frequency must be
        # an exact fixture-grid position; a slot index must be in range.
        if req.center_frequency_hz is not None:
            ok, reason = self.topo.validate_frequency_on_grid(req.center_frequency_hz)
            if not ok:
                errors.append(reason)
        if req.slot is not None:
            if not 1 <= req.slot <= config.GRID_SLOT_COUNT:
                errors.append(
                    f"slot {req.slot} outside fixed grid 1..{config.GRID_SLOT_COUNT}"
                )
            else:
                freq = self.topo.slot_frequency_hz(req.slot)
                ok, reason = self.topo.validate_frequency_on_grid(freq)
                if not ok:
                    errors.append(reason)
        # candidate count
        if req.k < 1:
            errors.append(f"k {req.k} < 1")
        return errors

    def _resolve_slot(self, req: ServiceRequest, path) -> Optional[int]:
        """Slot for a candidate: explicit slot, or grid-derived from an explicit
        centre frequency, or first-fit."""
        if req.slot is not None:
            return req.slot
        if req.center_frequency_hz is not None:
            return self.topo.slot_from_frequency_hz(req.center_frequency_hz)
        return routing.first_fit_slot(self.topo, self.store, path)

    # -- the pipeline -------------------------------------------------------- #

    def run(self, req: ServiceRequest, pre_reserve_hook=None) -> AdmissionResult:
        """Run the twelve-step admission pipeline. ``pre_reserve_hook`` is an
        optional callable invoked immediately BEFORE the reservation transaction
        (a concurrency-test seam so two requests can be synchronised to reach the
        reservation step together; None in production)."""
        request_id = req.resolved_request_id()
        cid = req.resolved_correlation_id()
        run_id = (
            f"run-{time.strftime('%Y%m%d%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:8]}"
        )

        # Run manifest: exact algorithm version/config + identity hashes (§7.3).
        # The policy recorded is the EFFECTIVE policy (override merged over the
        # declared defaults) so evidence always shows the thresholds enforced.
        manifest_cfg = config.algorithm_config()
        manifest_cfg["policy"] = req.effective_policy()
        manifest_cfg["policy_override"] = req.policy  # None unless overridden
        self.store.save_run_manifest(
            run_id,
            config.ALGORITHM_VERSION,
            manifest_cfg,
            topology_sha256=self.topo.fixture_sha256,
            model_sha256=config.EXPECTED_MODEL_SHA256,
            inventory_sha256=_inventory_sha256(),
        )
        self.store.create_request(
            request_id,
            run_id,
            req.source,
            req.destination,
            req.mode or "(first-feasible)",
            req.directionality,
            req.bit_rate_bps,
            statemachine.RECEIVED,
        )
        # Persist the correlation_id so reconciliation can find the adapter
        # record after a restart (§7.6).
        self.store.update_request(request_id, correlation_id=cid)
        ev0 = self.store.record_event(
            run_id, request_id, None, statemachine.RECEIVED, "request received", cid
        )

        def go(state: str, reason: str):
            return statemachine.transition(
                self.store, run_id, request_id, state, reason, cid
            )

        try:
            return self._run_steps(req, request_id, cid, run_id, go, pre_reserve_hook)
        except Exception as e:  # noqa: BLE001 — never leave a request mid-flight silently
            # Unexpected internal error: record it, move to PROVISION_FAILED only if
            # we had reserved, else BLOCKED_INVALID. Fail loud — but NEVER mask the
            # original error with an illegal-edge error of our own.
            cur = self.store.get_request(request_id)["state"]
            target = (
                statemachine.PROVISION_FAILED
                if cur in (statemachine.RESOURCE_RESERVED, statemachine.PROVISIONING)
                else statemachine.BLOCKED_INVALID
            )
            try:
                go(target, f"internal error: {e!r}")
            except statemachine.IllegalTransition:
                # Forced record (event still emitted; reason says so). This is a
                # safety net only — declared edges stay clean in LEGAL_TRANSITIONS.
                self.store.update_request(
                    request_id, state=target, reason=f"internal error: {e!r}"
                )
                self.store.record_event(
                    run_id,
                    request_id,
                    cur,
                    target,
                    f"internal error (forced record): {e!r}",
                    cid,
                )
            raise

    def _run_steps(
        self, req, request_id, cid, run_id, go, pre_reserve_hook
    ) -> AdmissionResult:
        events: list = []

        # ---- stale-worker gate (ADR-002 §14.1): verify identity before trusting.
        ok, why = self.qot.verify_worker_identity()
        if not ok:
            go(statemachine.BLOCKED_INVALID, f"QoT worker not trustworthy: {why}")
            return self._result(request_id, run_id, statemachine.BLOCKED_INVALID, why)

        # ---- step 1: validate.
        errors = self.validate(req)
        if errors:
            go(statemachine.BLOCKED_INVALID, "; ".join(errors))
            return self._result(
                request_id, run_id, statemachine.BLOCKED_INVALID, "; ".join(errors)
            )
        go(
            statemachine.VALIDATED,
            "validation passed (endpoints, modes, directionality, hold time, grid)",
        )

        # ---- step 2: consistent snapshot in ONE transaction.
        active_spectrum, live_reservations = self.store.consistent_snapshot()
        # ---- step 3: candidate paths (K configurable, value recorded).
        candidates, k_info = routing.enumerate_candidates(
            self.topo, req.source, req.destination, req.k
        )
        k_info_detail = (
            f"K_config={req.k} loop_free={k_info['loop_free_available']} "
            f"provisionable={k_info['provisionable_available']} K_effective={k_info['K_effective']}"
        )
        if not candidates:
            go(
                statemachine.BLOCKED_NO_ROUTE,
                f"no loop-free candidate path {req.source}->{req.destination}",
            )
            return self._result(
                request_id, run_id, statemachine.BLOCKED_NO_ROUTE, "no candidate path"
            )
        go(statemachine.CANDIDATES_COMPUTED, k_info_detail)

        # ---- steps 4-7: modes x candidates x slots -> QoT -> policy -> select.
        selected, block_state, block_reason = self._select(
            req, request_id, run_id, candidates, active_spectrum
        )
        if selected is None:
            go(block_state, block_reason)
            return self._result(request_id, run_id, block_state, block_reason)
        # Persist the selection on the request row (reconciliation needs slot +
        # frequency after a restart, §7.6).
        self.store.update_request(
            request_id,
            slot=selected.slot,
            center_frequency_hz=selected.center_frequency_hz,
            candidate_path_json=json.dumps(selected.path.roadms),
        )
        go(
            statemachine.QOT_EVALUATED,
            f"selected {selected.path.roadms} slot={selected.slot} mode={selected.mode} "
            f"(K_effective={k_info['K_effective']})",
        )

        # ---- step 8: TRANSACTIONAL reservation BEFORE any ONOS call.
        if pre_reserve_hook is not None:
            pre_reserve_hook(req, selected)
        try:
            self.store.reserve_slots(
                request_id,
                selected.path.links,
                selected.slot,
                selected.center_frequency_hz,
                selected.mode,
            )
        except SlotTaken as e:
            via = "UNIQUE constraint" if e.via_constraint else "availability check"
            reason = (
                f"slot {e.slot_index} on {e.link_id} taken (holder={e.holder}; {via})"
            )
            go(statemachine.BLOCKED_SPECTRUM, reason)
            return self._result(
                request_id, run_id, statemachine.BLOCKED_SPECTRUM, reason
            )
        go(
            statemachine.RESOURCE_RESERVED,
            f"reserved slot {selected.slot} on {selected.path.links} (committed before ONOS call)",
        )

        # ---- steps 9-11: serialized provisioning, bounded wait, verify.
        go(
            statemachine.PROVISIONING,
            f"submitting to adapter cid={cid} slot={selected.slot} (serialized single-lightpath lock)",
        )
        try:
            with self.adapter.serialized_provisioning():
                status, payload = self.adapter.submit_path(
                    cid, req.source, req.destination, selected.slot
                )
                if status not in (202, 200):
                    raise ProvisioningFailed(
                        f"adapter submit -> HTTP {status}: {payload}"
                    )
                record = self.adapter.wait_for_terminal(cid)
            rec_state = record.get("state")
            if rec_state != "PROVISIONED":
                raise ProvisioningFailed(
                    f"adapter terminal state {rec_state} (reason: {record.get('reason', '')})"
                )
            ok_v, why_v = self.adapter.verify_emulator_path(record)
            if not ok_v:
                raise ProvisioningFailed(f"emulator verification failed: {why_v}")
        except (AdapterError, ProvisioningFailed) as e:
            return self._fail_cleanup(request_id, cid, run_id, go, str(e))

        # ---- step 12: ACTIVE only after all checks.
        self.store.activate_reservation(request_id)
        self.store.upsert_service(
            request_id,
            req.source,
            req.destination,
            selected.slot,
            selected.center_frequency_hz,
            selected.mode,
            cid,
            "active",
        )
        go(
            statemachine.ACTIVE,
            "adapter PROVISIONED + emulator verified (signal + ROADM rules); reservation active",
        )
        return self._result(request_id, run_id, statemachine.ACTIVE, "active", selected)

    # -- steps 4-7 helper ---------------------------------------------------- #

    def _select(self, req, request_id, run_id, candidates, active_spectrum):
        """Iterate modes (first-feasible), evaluate QoT per candidate, apply the
        routing policy. Returns (selected_entry | None, block_state, block_reason)."""
        from qot.contract import snapshot_sha256

        modes = [req.mode] if req.mode else config.MODE_ORDER
        any_feasible = False
        any_provisionable_feasible = False
        any_slot_free = False
        for mode_name in modes:
            mode = config.transceiver_mode(mode_name)
            entries: list[routing.CandidateEntry] = []
            for cand in candidates:
                slot = self._resolve_slot(req, cand)
                if slot is None:
                    continue  # no free slot on this path (spectrum continuity)
                any_slot_free = True
                center_hz = self.topo.slot_frequency_hz(slot)
                # step 5: QoT feasibility with the current active-channel snapshot.
                try:
                    qot_req = self.qot.build_request(
                        self.topo,
                        request_id,
                        req.source,
                        req.destination,
                        cand.qot_candidate_path(),
                        mode,
                        slot,
                        req.directionality,
                        active_spectrum,
                    )
                    result = self.qot.evaluate(qot_req)
                except (QoTError, ValueError) as e:
                    self.store.record_qot_evaluation(
                        request_id,
                        run_id,
                        cand.qot_candidate_path(),
                        mode,
                        slot,
                        center_hz,
                        None,
                        [f"qot_error: {e}"],
                        {},
                        None,
                    )
                    continue
                feasible, reasons = candidate_feasible(
                    result, mode_name, req.effective_policy()
                )
                self.store.record_qot_evaluation(
                    request_id,
                    run_id,
                    cand.qot_candidate_path(),
                    mode,
                    slot,
                    center_hz,
                    result.get("feasible"),
                    reasons,
                    {
                        k: result.get(k)
                        for k in (
                            "osnr_db",
                            "gsnr_db",
                            "pre_fec_ber",
                            "q_margin_db",
                            "received_power_dbm",
                        )
                    },
                    snapshot_sha256(active_spectrum),
                )
                if feasible:
                    any_feasible = True
                    if cand.is_provisionable():
                        any_provisionable_feasible = True
                    entries.append(
                        routing.CandidateEntry(
                            path=cand,
                            mode=mode,
                            slot=slot,
                            center_frequency_hz=center_hz,
                            qot_result=result,
                            provisionable=cand.is_provisionable(),
                        )
                    )
            if entries:
                selected = routing.select(
                    entries, config.DEFAULT_ROUTING_POLICY, self.store
                )
                if selected is not None:
                    return selected, None, None
                # feasible candidates exist but none provisionable for this mode
        if not any_feasible:
            if not any_slot_free:
                # Honest labelling: no candidate even had a free slot — this is
                # spectrum exhaustion, NOT a QoT failure (QoT was never asked).
                return (
                    None,
                    statemachine.BLOCKED_SPECTRUM,
                    "no candidate path has a free slot (spectrum continuity)",
                )
            return (
                None,
                statemachine.BLOCKED_QOT,
                "no candidate passed QoT + declared policy",
            )
        if not any_provisionable_feasible:
            return (
                None,
                statemachine.BLOCKED_NO_ROUTE,
                (
                    "feasible candidates exist but none are realizable by the adapter route table"
                ),
            )
        return None, statemachine.BLOCKED_QOT, "no feasible candidate selected"

    # -- step 12 failure path: rollback + release (§7.6) --------------------- #

    def _fail_cleanup(self, request_id, cid, run_id, go, reason) -> AdmissionResult:
        go(statemachine.PROVISION_FAILED, reason)
        actions = self.cleanup(cid, request_id)
        go(statemachine.RELEASING, "releasing reservation after cleanup result known")
        # Release only after cleanup known; quarantine if cleanup failed.
        clean = all(a.get("ok", False) for a in actions) if actions else True
        if clean:
            self.store.release_reservation(request_id)
            self.store.release_service(request_id)
            go(statemachine.RELEASED, "reservation released (cleanup verified)")
        else:
            # Cleanup incomplete: quarantine the reservation (it keeps blocking
            # its slot) and leave the request in RELEASING — reconcile will
            # retry the release once the world is coherent again (§7.6).
            self.store.set_reservation_state(request_id, "quarantined")
            go(
                statemachine.RELEASING,
                "cleanup INCOMPLETE — reservation QUARANTINED (reconcile will retry)",
            )
        return self._result(
            request_id,
            run_id,
            self.store.get_request(request_id)["state"],
            reason,
            cleanup_actions=actions,
        )

    def cleanup(self, cid: str, request_id: str) -> list[dict]:
        """§7.6 rollback: query adapter state + emulator dumps, confirm the
        adapter's per-step cleanup, issue cancel, record every action/error."""
        actions: list[dict] = []
        try:
            record = self.adapter.get_path(cid)
            actions.append(
                {
                    "step": "adapter_record",
                    "ok": True,
                    "state": (record or {}).get("state"),
                    "rollback": (record or {}).get("rollback"),
                }
            )
        except AdapterError as e:
            actions.append({"step": "adapter_record", "ok": False, "error": str(e)})
        try:
            state = self.adapter.state()
            rules = (state.get("emulator") or {}).get("rules") or {}
            actions.append(
                {
                    "step": "emulator_dump",
                    "ok": True,
                    "rules": {n: rules.get(n) for n in ("R1", "R2", "R3", "R4")},
                }
            )
        except AdapterError as e:
            actions.append({"step": "emulator_dump", "ok": False, "error": str(e)})
        try:
            code, payload = self.adapter.cancel_path(cid)
            actions.append(
                {
                    "step": "cancel",
                    "ok": code in (200, 202, 404),
                    "code": code,
                    "payload": payload,
                }
            )
        except AdapterError as e:
            actions.append({"step": "cancel", "ok": False, "error": str(e)})
        return actions

    # -- helpers ------------------------------------------------------------- #

    def _result(
        self, request_id, run_id, state, reason, selected=None, cleanup_actions=None
    ) -> AdmissionResult:
        return AdmissionResult(
            request_id=request_id,
            run_id=run_id,
            final_state=state,
            reason=reason,
            selected=selected,
            events=self.store.list_events(request_id=request_id),
            cleanup_actions=cleanup_actions or [],
        )


def _inventory_sha256() -> Optional[str]:
    from .topology_model import INVENTORY_PATH, sha256_file

    try:
        return sha256_file(INVENTORY_PATH)
    except OSError:
        return None
