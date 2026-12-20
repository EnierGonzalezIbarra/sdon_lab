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
  3  up to K loop-free candidate paths (K configurable, value recorded);
     optional route preference (BD-2, TASK-A5-003: via-r2|via-r3|null — null
     evaluates BOTH declared candidate routes and ranks them; an explicit
     preference filters the candidate set)
  4  eligible modes + spectrum slots per candidate (slot policy: first_fit or
     least_loaded — BD-1, TASK-A5-003; config.DEFAULT_SLOT_POLICY read at call
     time)
  5  QoT feasibility per (path, mode, slot) with the active-channel snapshot
  6  policy rejection (declared OSNR/Q-margin/BER/RX-power; nulls-semantic)
  7  route/wavelength policy over the feasible candidates (ranked list; rank 0
     is selected)
  8  TRANSACTIONAL reservation before any ONOS call (unique constraint + lock)
  9  submit via the adapter (serialized single-lightpath queue; the selected
     candidate's route variant is threaded as the adapter `route` parameter —
     canonical selections omit it, Phase 7 payload unchanged)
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


class SystematicQoTError(Exception):
    """HARD GUARD (TASK-A5-004; A7 G10 review finding 3).

    Candidate QoT-evaluation errors are SYSTEMATIC when the identical error
    signature (class + message) fires for EVERY candidate in a request AND
    for every request in a burst of >= config.SYSTEMATIC_QOT_ERROR_STREAK
    consecutive requests. Campaign 1 masked exactly that as a real result:
    66-char request ids violated the 64-char QoT contract, every evaluation
    raised the same error for 30 seeds, and admission recorded a legitimate-
    looking 100% BLOCKED_QOT arm. A systematic upstream contract/schema
    failure must HALT the pipeline, never masquerade as a physics/policy
    outcome. Per-request, non-repeating errors are NOT systematic and keep
    the BLOCKED_QOT behaviour."""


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
    # BD-2 (TASK-A5-003): OPTIONAL route preference — "via-r2" (canonical
    # adapter route), "via-r3" (adapter route variant) or None (no preference:
    # both declared candidate routes are evaluated and ranked under the
    # existing policy ordering; null keeps the pre-BD-2 decisions on clean
    # ledgers — regression-tested). Validated in step 1 against
    # config.ROUTE_PREFERENCES; threaded to the adapter as the `route` parameter
    # of the selected candidate's route variant.
    route: Optional[str] = None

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
    # BD-2 (TASK-A5-003): the ranked feasible candidate list the routing policy
    # ordered (rank 0 = selected) — evidence that the dual-route evaluation
    # actually happened (K_effective becomes real; was degenerate at 1).
    candidates_ranked: list = field(default_factory=list)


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
        # Systematic-error hard guard state (TASK-A5-004): (signature,
        # consecutive-request count) of the current systematic burst; None =
        # no burst in progress.
        self._qot_error_streak: Optional[tuple[str, int]] = None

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
        # BD-2 (TASK-A5-003): optional route preference must be declared.
        if req.route is not None and req.route not in config.ROUTE_PREFERENCES:
            errors.append(
                f"route {req.route!r} not in declared preferences "
                f"{sorted(config.ROUTE_PREFERENCES)} (null = no preference)"
            )
        # BD-1 (TASK-A5-003): the configured slot policy must be in the
        # allowlist (read at call time — drivers may vary it per cell).
        if config.DEFAULT_SLOT_POLICY not in config.SLOT_POLICIES:
            errors.append(
                f"slot policy {config.DEFAULT_SLOT_POLICY!r} not in allowlist "
                f"{config.SLOT_POLICIES}"
            )
        return errors

    def _resolve_slot(self, req: ServiceRequest, path) -> Optional[int]:
        """Slot for a candidate: explicit slot, or grid-derived from an explicit
        centre frequency, or the configured slot policy (read AT CALL TIME —
        campaign drivers vary config.DEFAULT_SLOT_POLICY per cell)."""
        if req.slot is not None:
            return req.slot
        if req.center_frequency_hz is not None:
            return self.topo.slot_from_frequency_hz(req.center_frequency_hz)
        policy = config.DEFAULT_SLOT_POLICY
        if policy == config.SLOT_FIRST_FIT:
            return routing.first_fit_slot(self.topo, self.store, path)
        if policy == config.SLOT_LEAST_LOADED:
            return routing.least_loaded_slot(self.topo, self.store, path)
        raise ValueError(
            f"unknown slot policy {policy!r} (allowlist {config.SLOT_POLICIES})"
        )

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
        except SystematicQoTError as e:
            # HARD GUARD (TASK-A5-004): record the HALT honestly — NEVER a
            # BLOCKED_QOT outcome for the burst — and propagate so the caller
            # stops the run. CANDIDATES_COMPUTED -> BLOCKED_INVALID is not a
            # declared edge, so this is a forced record (event still emitted;
            # the same safety-net shape as the internal-error handler below).
            cur = self.store.get_request(request_id)["state"]
            self.store.update_request(
                request_id, state=statemachine.BLOCKED_INVALID, reason=f"HALT: {e}"
            )
            self.store.record_event(
                run_id,
                request_id,
                cur,
                statemachine.BLOCKED_INVALID,
                f"HALT (forced record): {e}",
                cid,
            )
            raise
        except Exception as e:  # noqa: BLE001 — never leave a request mid-flight silently
            # An unexpected internal error breaks any systematic burst: the
            # guard must only ever count CONSECUTIVE systematic requests.
            self._qot_error_streak = None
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
            self._qot_error_streak = None  # never reached QoT: burst broken
            go(statemachine.BLOCKED_INVALID, f"QoT worker not trustworthy: {why}")
            return self._result(request_id, run_id, statemachine.BLOCKED_INVALID, why)

        # ---- step 1: validate.
        errors = self.validate(req)
        if errors:
            self._qot_error_streak = None  # never reached QoT: burst broken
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
        # BD-2: K counts provisionability under ANY declared route variant, so
        # K_effective becomes real (2 on the diamond: via-r2 + via-r3) instead
        # of the canonical-only degeneracy (1).
        candidates, k_info = routing.enumerate_candidates(
            self.topo, req.source, req.destination, req.k, include_variants=True
        )
        k_info_detail = (
            f"K_config={req.k} loop_free={k_info['loop_free_available']} "
            f"provisionable={k_info['provisionable_available']} K_effective={k_info['K_effective']}"
        )
        if req.route is not None:
            # BD-2: an explicit route preference FILTERS the candidate set to
            # the declared route it names (ordering rules stay the policy's).
            candidates = [
                c
                for c in candidates
                if routing.candidate_matches_route_preference(c, req.route)
            ]
            k_info_detail += f" route={req.route} after_filter={len(candidates)}"
        if not candidates:
            self._qot_error_streak = None  # never reached QoT: burst broken
            if req.route is None:
                # Unchanged pre-BD-2 wording (byte-identical for null route).
                go(
                    statemachine.BLOCKED_NO_ROUTE,
                    f"no loop-free candidate path {req.source}->{req.destination}",
                )
                return self._result(
                    request_id,
                    run_id,
                    statemachine.BLOCKED_NO_ROUTE,
                    "no candidate path",
                )
            reason = (
                f"route preference {req.route!r} realises no candidate path "
                f"{req.source}->{req.destination}"
            )
            go(statemachine.BLOCKED_NO_ROUTE, reason)
            return self._result(
                request_id, run_id, statemachine.BLOCKED_NO_ROUTE, reason
            )
        go(statemachine.CANDIDATES_COMPUTED, k_info_detail)

        # ---- steps 4-7: modes x candidates x slots -> QoT -> policy -> select.
        selected, ranked, block_state, block_reason, qot_error_sig = self._select(
            req, request_id, run_id, candidates, active_spectrum
        )
        # HARD GUARD (TASK-A5-004): track the systematic-error burst BEFORE
        # any outcome is recorded — a HALT must never leave a BLOCKED_QOT
        # record behind (a systematic contract failure masquerading as a
        # physics/policy outcome is exactly what campaign 1 got wrong).
        if block_state == statemachine.BLOCKED_QOT and qot_error_sig is not None:
            self._track_qot_error_burst(qot_error_sig, request_id)
        else:
            self._qot_error_streak = None  # any other outcome breaks the burst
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
            f"(K_effective={k_info['K_effective']}; "
            f"ranked={['-'.join(e.path.roadms) for e in ranked]})",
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
                    cid,
                    req.source,
                    req.destination,
                    selected.slot,
                    # BD-2 (TASK-A5-003): thread the selected candidate's route
                    # variant. None = canonical — the adapter payload is
                    # byte-identical to Phase 7 (route omitted).
                    route=selected.route_variant,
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
        return self._result(
            request_id,
            run_id,
            statemachine.ACTIVE,
            "active",
            selected,
            candidates_ranked=ranked,
        )

    # -- steps 4-7 helper ---------------------------------------------------- #

    def _select(self, req, request_id, run_id, candidates, active_spectrum):
        """Iterate modes (first-feasible), evaluate QoT per candidate, apply the
        routing policy. Returns (selected_entry | None, ranked_list, block_state,
        block_reason, systematic_error_sig) — ranked_list is the policy-ordered
        feasible list the selection came from (BD-2 evidence: dual-route
        ranking made explicit); systematic_error_sig is the request's uniform
        candidate-evaluation error signature when EVERY evaluation attempted
        raised the IDENTICAL class+message, else None (TASK-A5-004 hard
        guard: _run_steps() turns a burst of those into a HALT)."""
        from qot.contract import snapshot_sha256

        modes = [req.mode] if req.mode else config.MODE_ORDER
        any_feasible = False
        any_provisionable_feasible = False
        any_slot_free = False
        # Hard-guard bookkeeping (TASK-A5-004): one signature per QoT-
        # evaluation attempt that RAISED (class + message, verbatim).
        eval_attempts = 0
        error_sigs: list[str] = []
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
                    eval_attempts += 1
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
                    error_sigs.append(f"{type(e).__name__}: {e}")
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
                    # BD-2: provisionability under ANY declared route variant
                    # (canonical OR variant suffix) — a via-r3 candidate is
                    # adapter-realizable under its variant, so it enters the
                    # ranked set and K_effective becomes real. DECLARED BOUNDARY:
                    # shortest_path + no route preference keeps the pre-BD-2
                    # canonical-only selectable set — its decisions (and block
                    # reasons) are byte-identical by construction ("semantics
                    # unchanged"). An explicit route preference (new surface)
                    # applies under either policy.
                    prov = cand.provisionable_route()
                    if (
                        req.route is None
                        and config.DEFAULT_ROUTING_POLICY
                        == config.ROUTING_SHORTEST_PATH
                    ):
                        prov = cand.is_provisionable()
                    if prov:
                        any_provisionable_feasible = True
                    entries.append(
                        routing.CandidateEntry(
                            path=cand,
                            mode=mode,
                            slot=slot,
                            center_frequency_hz=center_hz,
                            qot_result=result,
                            provisionable=prov,
                            route_variant=cand.route_variant(),
                        )
                    )
            if entries:
                ranked = routing.rank(
                    entries, config.DEFAULT_ROUTING_POLICY, self.store
                )
                if ranked:
                    # Some evaluation succeeded -> not systematic (sig None).
                    return ranked[0], ranked, None, None, None
                # feasible candidates exist but none provisionable for this mode
        # SYSTEMATIC signature (TASK-A5-004, A7 finding 3): EVERY evaluation
        # attempted in this request raised, and every error carried the
        # IDENTICAL class+message. (All-errored implies the BLOCKED_QOT
        # outcome below — QoT was asked of every candidate with a free slot
        # and answered with the same failure.)
        systematic_sig: Optional[str] = None
        if eval_attempts and len(error_sigs) == eval_attempts:
            sigs = set(error_sigs)
            if len(sigs) == 1:
                systematic_sig = error_sigs[0]
        if not any_feasible:
            if not any_slot_free:
                # Honest labelling: no candidate even had a free slot — this is
                # spectrum exhaustion, NOT a QoT failure (QoT was never asked).
                return (
                    None,
                    [],
                    statemachine.BLOCKED_SPECTRUM,
                    "no candidate path has a free slot (spectrum continuity)",
                    systematic_sig,
                )
            return (
                None,
                [],
                statemachine.BLOCKED_QOT,
                "no candidate passed QoT + declared policy",
                systematic_sig,
            )
        if not any_provisionable_feasible:
            return (
                None,
                [],
                statemachine.BLOCKED_NO_ROUTE,
                (
                    "feasible candidates exist but none are realizable by the adapter route table"
                ),
                systematic_sig,
            )
        return (
            None,
            [],
            statemachine.BLOCKED_QOT,
            "no feasible candidate selected",
            systematic_sig,
        )

    # -- systematic-error hard guard (TASK-A5-004) ---------------------------- #

    def _track_qot_error_burst(self, sig: Optional[str], request_id: str) -> None:
        """Update the systematic-error burst state and HALT when the burst
        crosses the declared threshold.

        A request whose EVERY candidate evaluation failed with one identical
        error signature extends the burst; ANY other outcome (sig=None) breaks
        it — "consecutive" means consecutive. At
        config.SYSTEMATIC_QOT_ERROR_STREAK consecutive identical-signature
        requests this raises SystematicQoTError instead of letting another
        BLOCKED_QOT be recorded: a systematic upstream contract/schema failure
        must never masquerade as a physics/policy outcome (campaign 1: 66-char
        request ids -> 100% QoT block across 30 seeds looked like a real
        result — A7 G10 finding 3)."""
        if sig is None:
            self._qot_error_streak = None
            return
        count = (
            self._qot_error_streak[1] + 1
            if self._qot_error_streak and self._qot_error_streak[0] == sig
            else 1
        )
        self._qot_error_streak = (sig, count)
        if count >= config.SYSTEMATIC_QOT_ERROR_STREAK:
            raise SystematicQoTError(
                f"systematic QoT-evaluation failure — {count} consecutive "
                f"requests (latest: {request_id}) each failed EVERY candidate "
                f"with the identical error signature {sig!r}. This is a "
                f"systematic upstream contract/schema failure, NOT a "
                f"per-request QoT physics/policy outcome; recording it as "
                f"BLOCKED_QOT would let a harness/contract bug masquerade "
                f"as a real result (campaign 1 precedent). Fix the request "
                f"construction / worker contract, then re-run."
            )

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
        self,
        request_id,
        run_id,
        state,
        reason,
        selected=None,
        cleanup_actions=None,
        candidates_ranked=None,
    ) -> AdmissionResult:
        return AdmissionResult(
            request_id=request_id,
            run_id=run_id,
            final_state=state,
            reason=reason,
            selected=selected,
            events=self.store.list_events(request_id=request_id),
            cleanup_actions=cleanup_actions or [],
            candidates_ranked=candidates_ranked or [],
        )


def _inventory_sha256() -> Optional[str]:
    from .topology_model import INVENTORY_PATH, sha256_file

    try:
        return sha256_file(INVENTORY_PATH)
    except OSError:
        return None
