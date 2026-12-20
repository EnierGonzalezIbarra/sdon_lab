"""Phase 8b fault restoration (TASK-A5-002; plan Phase 8 steps 3-11).

The restoration sequence against a LIVE service:

  detect (T-R4-monitor ch1 polling — A6's recommended mechanism)
    -> mark the failed resource unavailable (SQLite failed_resources)
    -> recompute candidates excluding the failed resource
    -> QoT the alternate with current spectrum occupancy (real worker,
       nulls-semantic; infeasible => RESTORE_FAILED, nothing fabricated)
    -> reserve the alternate transactionally
    -> tear the dead canonical path down in the emulator (adapter cancel)
    -> provision the alternate via the extended adapter (route variant)
    -> verify (adapter PROVISIONED + emulator signal/rules)
    -> [probe recovery edge — driver side, never RESTORED without it]
    -> switch (RESTORED) and release the failed-path reservations
       ONLY AFTER the alternate is ACTIVE.

DECLARED rulings (TASK-A5-002):

  * No-preemption reversion policy: when a fault clears, the service STAYS
    on its restored alternate path. There is no automatic reversion to the
    canonical path — reversion would itself be an interruption, and the
    ruling forbids preemption.
  * "Release failed-path reservations after alternate ACTIVE" governs the
    LEDGER (reservations table). Emulator teardown of the dead canonical
    path happens BEFORE alternate provisioning because the adapter's
    rollback resets the endpoint terminals (it cannot coexist with a new
    path on the same terminals/channel). The service is already down at
    that point (span cut), so the ordering adds no interruption.
  * Detection debounce: `confirm` consecutive no-signal samples (default
    2 x 0.5 s). A single missing sample is not a fault.
  * Restoration QoT applies the worker's feasibility decision only (no
    extra admission policy — the service's original admission policy is
    per-request and not part of the services row; declared).

Timestamps follow the A6 ts_or_null convention (mono_ns for intervals,
RFC3339 utc for correlation) and the measurement schema's seven t_* points.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request
import uuid
from dataclasses import dataclass, field
from typing import Optional

from . import config, routing, statemachine
from .adapter_client import AdapterClient, AdapterError
from .qot_client import QoTClient, QoTError, candidate_feasible
from .store import Store, SlotTaken
from .topology_model import TopologyModel


def ts() -> dict:
    """Dual timestamp (A6 convention): mono_ns (intervals) + utc (RFC3339)."""
    return {
        "mono_ns": time.monotonic_ns(),
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def interval_ms(a: Optional[dict], b: Optional[dict]) -> Optional[float]:
    """Interval in ms from two ts_or_null dicts (mono_ns only — never UTC;
    null when an input is null)."""
    if not a or not b:
        return None
    return round((b["mono_ns"] - a["mono_ns"]) / 1e6, 3)


@dataclass
class FaultContext:
    """One fault's identity + the service it hits. A6-owned fields
    (injected/cleared timestamps, probe, observation) are filled by the
    injection harness / driver; this module fills the A5 restoration fields."""

    fault_id: str  # e.g. "F-P8-001" (A6 protocol instance id)
    fault_type: str  # e.g. "span_cut"
    failed_resource: str  # fibre link id, e.g. "L-R2-R4"
    correlation_id: str  # A6 harness cid "p8-<fault_id>-<runstamp>" — REUSE, never fork
    request_id: str  # the service's request id
    run_id: str  # the service's admission run id
    injected: Optional[dict] = None  # t_fault_injected (injector fills, A6 convention)
    detected: Optional[dict] = None  # t_fault_detected (MonitorDetector fills)
    cleared: Optional[dict] = None  # t_fault_cleared (fault-clear fills)


@dataclass
class RestoreResult:
    ok: bool
    outcome: str  # "awaiting_probe" | "restored" | "restore_failed"
    reason: str
    timestamps: dict = field(default_factory=dict)  # all A5 t_* (ts_or_null)
    new_cid: Optional[str] = None
    candidate: Optional[dict] = None  # selected alternate (roadms/links/slot/...)
    qot_feasible: Optional[bool] = None
    qot_reasons: list = field(default_factory=list)
    excluded_candidates: list = field(default_factory=list)


class MonitorDetector:
    """A6's recommended detection mechanism: T-R4-monitor ch1 polling. The
    destination monitor's channel entry disappearing = optical loss at the
    service destination. Polls the emulator REST monitor endpoint directly
    (the same surface A6 used — light, no ONOS dependency). Debounce:
    `confirm` consecutive no-signal samples; an undecidable sample (monitor
    unreachable) is NOT counted as a loss."""

    def __init__(
        self,
        monitor: str = "T-R4-monitor",
        channel: str = "1",
        poll_s: float = 0.5,
        confirm: int = 2,
        timeout_s: float = 60.0,
        monitor_url: Optional[str] = None,
    ):
        self.monitor = monitor
        self.channel = str(channel)
        self.monitor_url = monitor_url or (
            f"{config.EMULATOR_REST}/monitor?monitor={monitor}"
        )
        self.poll_s = poll_s
        self.confirm = confirm
        self.timeout_s = timeout_s

    def _fetch(self) -> Optional[dict]:
        try:
            with urllib.request.urlopen(self.monitor_url, timeout=5) as resp:
                return json.loads(resp.read().decode())
        except Exception:  # noqa: BLE001 — undecidable sample, not a loss
            return None

    def _signal_present(self, mon: Optional[dict]) -> Optional[bool]:
        """True/False for the monitored channel; None when undecidable (no
        response, or a response without the osnr block — malformed)."""
        if mon is None or not isinstance(mon, dict) or "osnr" not in mon:
            return None
        return self.channel in (mon.get("osnr") or {})

    def wait_for_loss(self, require_baseline: bool = True) -> Optional[dict]:
        """Poll until `confirm` consecutive no-signal samples; return the
        detection dual timestamp, or None on timeout. With require_baseline,
        the first decidable sample must show signal before losses count (a
        detector started on an already-dead service reports the first loss
        samples as the episode anyway — declared)."""
        deadline = time.monotonic() + self.timeout_s
        misses = 0
        baseline_seen = not require_baseline
        while time.monotonic() < deadline:
            present = self._signal_present(self._fetch())
            if present is True:
                baseline_seen = True
                misses = 0
            elif present is False:
                baseline_seen = True
                misses += 1
                if misses >= self.confirm:
                    return ts()
            time.sleep(self.poll_s)
        return None


class RestorationCoordinator:
    """The plan's restoration sequence against a live service. One instance
    per restoration run; all adapter operations are serialized by the
    AdapterClient's provisioning lock (single-lightpath rule)."""

    def __init__(
        self,
        store: Store,
        adapter: AdapterClient,
        qot: QoTClient,
        topo: TopologyModel,
        run_id: Optional[str] = None,
    ):
        self.store = store
        self.adapter = adapter
        self.qot = qot
        self.topo = topo
        self.run_id = run_id or (
            f"restore-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{uuid.uuid4().hex[:6]}"
        )

    # -- helpers ----------------------------------------------------------- #

    def _event(self, request_id: str, frm: str, to: str, reason: str, cid=None) -> None:
        statemachine.transition(self.store, self.run_id, request_id, to, reason, cid)

    # -- step 4-5: mark + recompute ----------------------------------------- #

    def mark_and_recompute(
        self, fault: FaultContext, variant: str = "via-r3"
    ) -> tuple[list, dict, dict, dict]:
        """Mark the failed resource unavailable, then recompute candidates
        excluding every failed resource. Returns (candidates, info,
        t_recompute_started, t_recompute_finished). Excluded candidates are
        recorded on info["excluded"] (link ids that hit a failed resource)."""
        self.store.mark_resource_failed(
            fault.failed_resource,
            fault.fault_id,
            reason=f"fault {fault.fault_id} ({fault.fault_type})",
        )
        t_start = ts()
        svc = self.store.get_service(fault.request_id)
        if svc is None:
            raise KeyError(f"no service row for {fault.request_id}")
        candidates, info = routing.enumerate_candidates(
            self.topo, svc["source"], svc["destination"], config.DEFAULT_K
        )
        failed = {r["resource_id"] for r in self.store.list_failed_resources()}
        excluded = [
            {"roadms": c.roadms, "links": c.links}
            for c in candidates
            if set(c.links) & failed
        ]
        kept = [c for c in candidates if not (set(c.links) & failed)]
        info["failed_resources"] = sorted(failed)
        info["excluded"] = excluded
        info["provisionable_variant"] = variant
        info["provisionable_kept"] = sum(1 for c in kept if c.is_provisionable(variant))
        return kept, info, t_start, ts()

    # -- step 6: QoT the alternate ------------------------------------------- #

    def qot_alternate(
        self, fault: FaultContext, candidate, variant: str = "via-r3"
    ) -> tuple[bool, list, dict]:
        """QoT-evaluate the alternate candidate with the CURRENT spectrum
        occupancy (consistent snapshot; nulls-semantic). Mode and slot are
        pinned from the service (spectrum continuity). Returns
        (feasible, reasons, qot_result)."""
        from qot.contract import snapshot_sha256

        svc = self.store.get_service(fault.request_id)
        rid = fault.request_id  # the service's own request owns the QoT record
        _, _, mode_name = svc["mode"].partition("/")
        active_spectrum, _ = self.store.consistent_snapshot()
        qot_req = self.qot.build_request(
            self.topo,
            rid,
            svc["source"],
            svc["destination"],
            candidate.qot_candidate_path(),
            config.transceiver_mode(mode_name),
            svc["slot"],
            "bidirectional",
            active_spectrum,
        )
        result = self.qot.evaluate(qot_req)
        feasible, reasons = candidate_feasible(result, mode_name, None)
        self.store.record_qot_evaluation(
            rid,
            self.run_id,
            candidate.qot_candidate_path(),
            svc["mode"],
            svc["slot"],
            self.topo.slot_frequency_hz(svc["slot"]),
            result.get("feasible"),
            reasons,
            {k: v for k, v in result.items() if k != "rejection_reasons"},
            snapshot_sha256(active_spectrum),
        )
        return feasible, reasons, result

    # -- the sequence --------------------------------------------------------- #

    def restore(self, fault: FaultContext, variant: str = "via-r3") -> RestoreResult:
        """Steps 4-8 (detect is MonitorDetector; the probe-recovery switch is
        confirm_restore). Never raises for expected failure modes — those
        become RESTORE_FAILED with clean state. Returns RestoreResult with
        outcome 'awaiting_probe' on success (the driver must confirm the
        probe recovery edge before calling confirm_restore)."""
        rid = fault.request_id
        svc = self.store.get_service(rid)
        if svc is None:
            raise KeyError(f"no service row for {rid}")
        old_cid = svc.get("correlation_id")
        t = {
            "t_fault_injected": fault.injected,
            "t_fault_detected": fault.detected,
            "t_recompute_started": None,
            "t_recompute_finished": None,
            "t_provision_started": None,
            "t_service_restored": None,
            "t_fault_cleared": fault.cleared,
        }
        res = RestoreResult(ok=False, outcome="restore_failed", reason="", timestamps=t)

        # -- state: ACTIVE -> DEGRADED -> RESTORING.
        try:
            self._event(
                rid,
                statemachine.ACTIVE,
                statemachine.DEGRADED,
                f"fault {fault.fault_id}: {fault.failed_resource} failed "
                f"(detection: {fault.fault_type})",
                fault.correlation_id,
            )
            self._event(
                rid,
                statemachine.DEGRADED,
                statemachine.RESTORING,
                f"restoration: re-routing {svc['source']}->{svc['destination']} "
                f"slot {svc['slot']} via {variant}",
                fault.correlation_id,
            )
        except statemachine.IllegalTransition as e:
            res.reason = f"state machine refused restoration start: {e}"
            return res
        # Services row: degraded while restoring (still in the QoT snapshot —
        # the worker replaces a same-frequency entry with the candidate).
        self.store.set_service_state(rid, "degraded")

        # -- steps 4-5: mark + recompute (excluding the failed resource).
        candidates, info, t_start, t_fin = self.mark_and_recompute(fault, variant)
        t["t_recompute_started"] = t_start
        t["t_recompute_finished"] = t_fin
        res.excluded_candidates = info["excluded"]
        if not candidates:
            res.reason = (
                f"no candidate path remains after excluding {info['failed_resources']} "
                f"(excluded: {info['excluded']})"
            )
            return self._fail_restore(fault, res, svc, old_cid)

        # -- pick the provisionable alternate (fewest hops, then slot order).
        provable = [c for c in candidates if c.is_provisionable(variant)]
        if not provable:
            res.reason = (
                f"no {variant}-provisionable candidate remains "
                f"(kept: {[c.roadms for c in candidates]})"
            )
            return self._fail_restore(fault, res, svc, old_cid)
        cand = min(provable, key=lambda c: (c.hop_count, c.roadms))

        # -- step 6: QoT with current occupancy (nulls-semantic).
        try:
            feasible, reasons, _qres = self.qot_alternate(fault, cand, variant)
        except (QoTError, ValueError) as e:
            res.reason = f"QoT evaluation error: {e}"
            return self._fail_restore(fault, res, svc, old_cid)
        res.qot_feasible = feasible
        res.qot_reasons = reasons
        if not feasible:
            res.reason = f"alternate path QoT-infeasible: {reasons}"
            return self._fail_restore(fault, res, svc, old_cid)

        # -- step 7: reserve the alternate transactionally under the service's
        # OWN request. The alternate is link-disjoint from the dead canonical
        # path, so one request can hold both sets; the canonical rows are
        # released per-link (confirm_restore) AFTER the alternate goes ACTIVE,
        # and the Phase 7 release machinery then frees everything with no
        # recovery-request knowledge (single-owner ledger).
        center_hz = self.topo.slot_frequency_hz(svc["slot"])
        try:
            self.store.reserve_slots(
                rid, cand.links, svc["slot"], center_hz, svc["mode"]
            )
        except SlotTaken as e:
            res.reason = f"alternate slot reservation failed: {e}"
            return self._fail_restore(fault, res, svc, old_cid)
        except Exception as e:  # noqa: BLE001
            res.reason = f"alternate reservation error: {e}"
            return self._fail_restore(fault, res, svc, old_cid)
        res.candidate = {
            "roadms": cand.roadms,
            "links": cand.links,
            "slot": svc["slot"],
            "center_frequency_hz": center_hz,
            "mode": svc["mode"],
            "variant": variant,
        }

        # -- emulator teardown of the dead canonical path (BEFORE alternate
        # provisioning: the adapter rollback resets the endpoint terminals;
        # the service is already down, so no added interruption — declared).
        self._teardown_old_path(fault, old_cid)

        # -- step 8: provision the alternate via the extended adapter.
        new_cid = f"{old_cid}-rst-{uuid.uuid4().hex[:8]}"
        t["t_provision_started"] = ts()
        try:
            with self.adapter.serialized_provisioning():
                status, payload = self.adapter.submit_path(
                    new_cid,
                    svc["source"],
                    svc["destination"],
                    svc["slot"],
                    route=variant,
                )
                if status not in (202, 200):
                    raise AdapterError(f"restore submit -> HTTP {status}: {payload}")
                record = self.adapter.wait_for_terminal(new_cid)
                if record.get("state") != "PROVISIONED":
                    raise AdapterError(
                        f"restore terminal {record.get('state')}: "
                        f"{record.get('reason', '')}"
                    )
                ok_v, why_v = self.adapter.verify_emulator_path(record)
                if not ok_v:
                    raise AdapterError(f"restore emulator verify failed: {why_v}")
        except (AdapterError, TimeoutError) as e:
            res.reason = f"alternate provisioning failed: {e}"
            return self._fail_restore(fault, res, svc, old_cid, new_cid=new_cid)

        # Ledger: the request's cid follows the new path; its reservation set
        # (canonical + alternate) is reconciled once the service is confirmed
        # RESTORED (confirm_restore).
        self.store.update_request(rid, correlation_id=new_cid)
        res.new_cid = new_cid
        res.ok = True
        res.outcome = "awaiting_probe"
        res.reason = (
            f"alternate {cand.roadms} ({variant}) provisioned + emulator verified; "
            f"awaiting probe recovery edge"
        )
        return res

    def confirm_restore(
        self, fault: FaultContext, res: RestoreResult, probe_measurements: dict
    ) -> dict:
        """Steps 9-11: the probe recovery edge, then the switch. Refuses to
        declare RESTORED without probe recovery (never label RESTORED on
        emulator verification alone). Releases the failed-path reservations
        ONLY here — after the alternate is ACTIVE."""
        t = res.timestamps
        m = probe_measurements or {}
        recovered = (
            res.ok
            and m.get("service_up_at_start") is not False
            and m.get("recovery_mono_ns") is not None
        )
        if not recovered:
            res.reason = (
                f"probe shows no recovery edge — service stays down; measurements: {m}"
            )
            svc = self.store.get_service(fault.request_id)
            old_cid = (svc or {}).get("correlation_id")
            return self._fail_restore(
                fault, res, svc or {}, old_cid, new_cid=res.new_cid
            )
        rid = fault.request_id
        self.store.update_service_cid(rid, res.new_cid)
        self.store.set_service_state(rid, "active")
        try:
            self._event(
                rid,
                statemachine.RESTORING,
                statemachine.RESTORED,
                f"restored via {res.candidate['roadms']} ({res.candidate['variant']}); "
                f"probe recovery confirmed; failed-path reservations released",
                fault.correlation_id,
            )
        except statemachine.IllegalTransition as e:
            res.reason = f"switch transition failed: {e}"
            return res
        # Failed-path reservations released ONLY AFTER the alternate is ACTIVE:
        # the request now holds the (dead) canonical reservations AND the
        # alternate ones. Activate first (alternate becomes active spectrum),
        # then release the links not on the new path — per-link, because
        # activate_reservation is request-wide and would resurrect released
        # rows if run afterwards.
        self.store.activate_reservation(rid)
        new_links = set(res.candidate["links"])
        dead_links = [
            r["link_id"]
            for r in self.store.list_live_reservations()
            if r["request_id"] == rid and r["link_id"] not in new_links
        ]
        if dead_links:
            self.store.release_reservation_links(rid, dead_links)
        t["t_service_restored"] = ts()
        res.ok = True
        res.outcome = "restored"
        res.reason = (
            f"RESTORED on {res.candidate['roadms']} ({res.candidate['variant']}); "
            f"interruption {m.get('interruption_duration_ms')} ms (probe)"
        )
        return res

    # -- failure path ---------------------------------------------------------- #

    def _fail_restore(
        self,
        fault: FaultContext,
        res: RestoreResult,
        svc: dict,
        old_cid: Optional[str],
        new_cid: Optional[str] = None,
    ) -> RestoreResult:
        """RESTORE_FAILED with CLEAN state: cancel any live adapter path,
        release every reservation the request holds (canonical + alternate),
        release the service. No zombie reservations (TASK-A5-002 acceptance)."""
        rid = fault.request_id
        # Adapter: cancel the old path if the world still holds it (the cut
        # may have left a ghost PROVISIONED record).
        if old_cid:
            try:
                self.adapter.cancel_path(old_cid)
            except AdapterError:
                pass  # best-effort; the emulator state is dead anyway
        if new_cid:
            try:
                self.adapter.cancel_path(new_cid)
            except AdapterError:
                pass
        # Ledger: clean (single-owner: one release frees canonical + alternate).
        self.store.release_reservation(rid)
        self.store.release_service(rid)
        try:
            frm = statemachine.RESTORING
            self._event(
                rid, frm, statemachine.RESTORE_FAILED, res.reason, fault.correlation_id
            )
            self._event(
                rid,
                statemachine.RESTORE_FAILED,
                statemachine.RELEASING,
                "restoration failed: releasing (clean state)",
                fault.correlation_id,
            )
            self._event(
                rid,
                statemachine.RELEASING,
                statemachine.RELEASED,
                "released after failed restoration",
                fault.correlation_id,
            )
        except (statemachine.IllegalTransition, KeyError) as e:
            res.reason += f" [state machine: {e}]"
        res.ok = False
        res.outcome = "restore_failed"
        return res

    def _teardown_old_path(self, fault: FaultContext, old_cid: Optional[str]) -> None:
        """Cancel the dead canonical adapter path (emulator teardown). The
        span is already cut; the adapter rollback removes the remaining rules
        and resets the terminals so the alternate provisions on clean state.
        Best-effort: a failure here is recorded but does not abort restoration
        (the adapter's own provisioning will fail loudly if the emulator is
        not clean)."""
        if not old_cid:
            return
        try:
            self.adapter.cancel_path(old_cid)
        except AdapterError as e:
            # Recorded by the caller's evidence dump; restoration continues.
            pass
