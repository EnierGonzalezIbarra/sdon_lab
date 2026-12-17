"""§7.6 restart reconciliation: database state vs the real world.

"On orchestrator restart, reconcile database state with ONOS intents and
emulator state. Do not trust stale SQLite reservations blindly." (plan §7.6)

A0-ratified adaptation: NO ONOS intents exist (ADR-001 amendment A4). The
reconciliation targets are therefore:
  1. the 4 ROADM device registrations in ONOS netcfg (GET /network/configuration/devices),
  2. the adapter's /state (paths + emulator rules/monitors via the adapter's own
     dumps), and
  3. emulator dumps surfaced through the adapter (rules snapshot, monitors).

The WORLD decides; the database is corrected to match it:
  - Ghost service (DB active, adapter path gone/failed/cancelled):
      DEGRADED -> RESTORING -> re-provision through the adapter with a NEW
      correlation_id (the old cid is a dead audit record; the adapter treats a
      re-submitted identical cid as duplicate-without-state) ->
      RESTORED, or RESTORE_FAILED -> RELEASING -> release -> RELEASED.
  - Mid-flight request (crash between RESOURCE_RESERVED and ACTIVE):
      adapter PROVISIONED + verified -> ADOPT (activate reservation/service,
      ACTIVE). Otherwise -> PROVISION_FAILED/RELEASING -> release.
  - Orphan adapter path (live, cid unknown to the DB): provisioned outside
      admission — cancel it through the adapter, verify the emulator footprint
      cleared, record. (Never adopted: admission is the only sanctioned path to
      a service.)
  - Quarantine stuck in RELEASING (cleanup was incomplete at crash/failure
      time): retry the release once the world is coherent, then RELEASED.
  - Stale live reservations whose request is terminal: release (ledger repair).

Every state change is a statemachine transition (mandated event fields, plan
§7.1); every action is recorded in the returned report (evidence).
"""

from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.request
import uuid
from typing import Optional

from . import config, statemachine
from .adapter_client import AdapterClient, AdapterError
from .store import Store
from .topology_model import route_variant_for

# Adapter path states that mean "the world holds this channel".
_LIVE_ADAPTER_STATES = ("PENDING", "PROVISIONING", "PROVISIONED")


class Reconciler:
    def __init__(self, store: Store, adapter: Optional[AdapterClient] = None):
        self.store = store
        self.adapter = adapter or AdapterClient()
        self.run_id = f"reconcile-{time.strftime('%Y%m%d%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:8]}"
        self.actions: list[dict] = []
        self.errors: list[str] = []

    # -- public -------------------------------------------------------------- #

    def run(self) -> dict:
        """Full reconciliation pass. Returns the evidence report."""
        report: dict = {
            "run_id": self.run_id,
            "started_utc": _now_utc(),
            "verdict": "coherent",
        }

        # 0. world snapshot (one /state read serves paths + emulator dumps).
        try:
            state = self.adapter.state()
        except AdapterError as e:
            self.errors.append(f"adapter unreachable: {e}")
            report["verdict"] = "error"
            report["errors"] = self.errors
            report["actions"] = self.actions
            return report
        adapter_paths = state.get("paths") or {}
        emulator_rules = (state.get("emulator") or {}).get("rules") or {}

        # 1. ONOS netcfg: the 4 ROADM device registrations must exist.
        report["onos_netcfg"] = self._check_onos_netcfg()

        # 2-5. per-request / per-path reconciliation.
        handled_cids: set[str] = set()
        for svc in self.store.list_services(state=None):
            if svc["state"] not in ("active", "degraded"):
                continue
            req = self.store.get_request(svc["request_id"])
            if req is None:
                continue  # ledger inconsistency; handled by stale-reservation pass
            cid = svc.get("correlation_id") or req.get("correlation_id")
            handled_cids.add(cid)
            self._reconcile_service(req, svc, adapter_paths.get(cid), emulator_rules)

        for req in self.store.list_requests():
            rid = req["request_id"]
            st = req["state"]
            if st in (statemachine.RESOURCE_RESERVED, statemachine.PROVISIONING):
                cid = req.get("correlation_id")
                handled_cids.add(cid)
                self._reconcile_midflight(req, adapter_paths.get(cid))
            elif st == statemachine.RELEASING:
                cid = req.get("correlation_id")
                handled_cids.add(cid)
                self._reconcile_releasing(req, adapter_paths.get(cid))

        # 6. orphan adapter paths (live, unknown to the DB).
        for cid, rec in adapter_paths.items():
            if cid in handled_cids:
                continue
            if rec.get("state") in _LIVE_ADAPTER_STATES:
                self._reconcile_orphan(cid, rec, emulator_rules)

        # 7. stale live reservations whose request reached a terminal state.
        self._reconcile_stale_reservations()

        report["verdict"] = (
            "errors" if self.errors else ("reconciled" if self.actions else "coherent")
        )
        report["actions"] = self.actions
        report["errors"] = self.errors
        report["finished_utc"] = _now_utc()
        return report

    # -- internals ----------------------------------------------------------- #

    def _event(
        self,
        request_id: str,
        frm: Optional[str],
        to: str,
        reason: str,
        cid: Optional[str] = None,
    ) -> None:
        try:
            statemachine.transition(
                self.store, self.run_id, request_id, to, reason, cid
            )
        except (statemachine.IllegalTransition, KeyError) as e:
            self.errors.append(f"event failed for {request_id} {frm}->{to}: {e}")

    def _reconcile_service(
        self, req: dict, svc: dict, adapter_rec: Optional[dict], emulator_rules: dict
    ) -> None:
        rid, cid = (
            req["request_id"],
            svc.get("correlation_id") or req.get("correlation_id"),
        )
        world_state = (adapter_rec or {}).get("state")

        if world_state == "PROVISIONED":
            # Coherent — but verify the emulator footprint is really there.
            ok, why = self.adapter.verify_emulator_path(adapter_rec)
            if ok:
                self.actions.append(
                    {
                        "kind": "service_coherent",
                        "request_id": rid,
                        "cid": cid,
                        "adapter_state": world_state,
                        "detail": why,
                    }
                )
                return
            self.errors.append(
                f"service {rid}: adapter PROVISIONED but emulator verify failed: {why}"
            )
            # Fall through to ghost handling (world says the channel is not really up).

        # Ghost: DB says active, world lost it. DEGRADED -> RESTORING -> restore.
        if req["state"] == statemachine.ACTIVE:
            self._event(
                rid,
                req["state"],
                statemachine.DEGRADED,
                f"reconcile: adapter path {cid} state={world_state} (was expected PROVISIONED)",
                cid,
            )
        self._event(
            rid,
            statemachine.DEGRADED,
            statemachine.RESTORING,
            "reconcile: re-provisioning through the adapter with a new correlation_id",
            cid,
        )

        new_cid = f"{cid}-rst-{uuid.uuid4().hex[:8]}"
        try:
            # BD-2 (TASK-A5-003): re-provision on the SAME route the service was
            # admitted on. The request row carries the selected ROADM sequence;
            # a via-r3 selection maps to the adapter route variant, a canonical
            # selection maps to route=None (payload byte-identical to Phase 7).
            roadms = (
                json.loads(req["candidate_path_json"])
                if req.get("candidate_path_json")
                else None
            )
            route = (
                route_variant_for(req["source"], req["destination"], roadms)
                if roadms
                else None
            )
            status, payload = self.adapter.submit_path(
                new_cid, req["source"], req["destination"], svc["slot"], route=route
            )
            if status not in (202, 200):
                raise AdapterError(f"restore submit -> HTTP {status}: {payload}")
            record = self.adapter.wait_for_terminal(new_cid)
            if record.get("state") != "PROVISIONED":
                raise AdapterError(
                    f"restore terminal {record.get('state')}: {record.get('reason', '')}"
                )
            ok, why = self.adapter.verify_emulator_path(record)
            if not ok:
                raise AdapterError(f"restore emulator verify failed: {why}")
        except (AdapterError, TimeoutError) as e:
            self.actions.append(
                {
                    "kind": "restore_failed",
                    "request_id": rid,
                    "old_cid": cid,
                    "error": str(e),
                }
            )
            self._event(
                rid, statemachine.RESTORING, statemachine.RESTORE_FAILED, str(e), cid
            )
            self._event(
                rid,
                statemachine.RESTORE_FAILED,
                statemachine.RELEASING,
                "reconcile: release after failed restore",
                cid,
            )
            self.store.release_reservation(rid)
            self.store.release_service(rid)
            self._event(
                rid,
                statemachine.RELEASING,
                statemachine.RELEASED,
                "reconcile: released after failed restore",
                cid,
            )
            return

        # Restored: point the service at the new cid; reservation stays active.
        self.store.update_request(
            rid, correlation_id=new_cid, reason="restored by reconcile"
        )
        self.store.update_service_cid(rid, new_cid)
        self.actions.append(
            {
                "kind": "restored",
                "request_id": rid,
                "old_cid": cid,
                "new_cid": new_cid,
                "slot": svc["slot"],
                "detail": why,
            }
        )
        self._event(
            rid,
            statemachine.RESTORING,
            statemachine.RESTORED,
            f"re-provisioned as {new_cid}; emulator verified ({why})",
            new_cid,
        )

    def _reconcile_midflight(self, req: dict, adapter_rec: Optional[dict]) -> None:
        """Crash between reservation and ACTIVE: the world decides."""
        rid, cid = req["request_id"], req.get("correlation_id")
        st = req["state"]
        world_state = (adapter_rec or {}).get("state")

        if world_state == "PROVISIONED":
            ok, why = self.adapter.verify_emulator_path(adapter_rec)
            if ok:
                # ADOPT: the channel really exists; complete the lifecycle.
                self.store.activate_reservation(rid)
                self.store.upsert_service(
                    rid,
                    req["source"],
                    req["destination"],
                    req["slot"] or 0,
                    req["center_frequency_hz"] or 0.0,
                    req["mode"],
                    cid,
                    "active",
                )
                self._event(
                    rid,
                    st,
                    statemachine.ACTIVE,
                    f"reconcile: adopted mid-flight request (adapter PROVISIONED, emulator verified: {why})",
                    cid,
                )
                self.actions.append(
                    {"kind": "adopted", "request_id": rid, "cid": cid, "detail": why}
                )
                return

        reason = (
            f"adapter path state={world_state} (no live channel to adopt)"
            if world_state
            else "no adapter record for the reserved channel"
        )
        if st == statemachine.PROVISIONING:
            self._event(
                rid, st, statemachine.PROVISION_FAILED, f"reconcile: {reason}", cid
            )
            self._event(
                rid,
                statemachine.PROVISION_FAILED,
                statemachine.RELEASING,
                "reconcile: releasing reservation",
                cid,
            )
        else:  # RESOURCE_RESERVED
            self._event(rid, st, statemachine.RELEASING, f"reconcile: {reason}", cid)
        self.store.release_reservation(rid)
        self.actions.append(
            {
                "kind": "midflight_released",
                "request_id": rid,
                "cid": cid,
                "reason": reason,
            }
        )
        self._event(
            rid,
            statemachine.RELEASING,
            statemachine.RELEASED,
            "reconcile: released (nothing provisioned)",
            cid,
        )

    def _reconcile_releasing(self, req: dict, adapter_rec: Optional[dict]) -> None:
        """Request stuck in RELEASING (cleanup was incomplete when it got there).
        Retry the release now that we can see the world."""
        rid, cid = req["request_id"], req.get("correlation_id")
        world_state = (adapter_rec or {}).get("state")
        if world_state in _LIVE_ADAPTER_STATES:
            # A live channel exists for a request being released: cancel it first.
            try:
                code, payload = self.adapter.cancel_path(cid)
                self.actions.append(
                    {
                        "kind": "cancel_during_release",
                        "request_id": rid,
                        "cid": cid,
                        "code": code,
                    }
                )
            except AdapterError as e:
                self.errors.append(f"release {rid}: cancel failed: {e}")
                return
        self.store.release_reservation(rid)
        self.store.release_service(rid)
        self._event(
            rid,
            statemachine.RELEASING,
            statemachine.RELEASED,
            "reconcile: quarantine/retry release completed",
            cid,
        )
        self.actions.append(
            {"kind": "release_completed", "request_id": rid, "cid": cid}
        )

    def _reconcile_orphan(self, cid: str, rec: dict, rules_before: dict) -> None:
        """Live adapter path unknown to the DB: provisioned outside admission.
        Cancel it (the only sanctioned lifecycle is admission) and record.
        Cleanup is proven by a rules before/after diff (robust to the switch
        table's key format): the cancel must REMOVE this path's entries."""
        action: dict = {
            "kind": "orphan_cancelled",
            "cid": cid,
            "adapter_state": rec.get("state"),
            "source": rec.get("source"),
            "destination": rec.get("destination"),
            "slot": rec.get("slot"),
        }
        try:
            code, payload = self.adapter.cancel_path(cid)
            action["cancel_code"] = code
            state = self.adapter.state()
            rules_after = (state.get("emulator") or {}).get("rules") or {}
            removed = [
                n
                for n in rules_before
                if json.dumps(rules_before.get(n), sort_keys=True, default=str)
                != json.dumps(rules_after.get(n), sort_keys=True, default=str)
            ]
            action["rules_changed_nodes"] = removed
            if not removed:
                self.errors.append(
                    f"orphan {cid}: cancel left emulator rules unchanged (partial state?)"
                )
        except AdapterError as e:
            action["error"] = str(e)
            self.errors.append(f"orphan {cid}: cancel failed: {e}")
        self.actions.append(action)

    def _reconcile_stale_reservations(self) -> None:
        """Live reservations whose request is terminal: ledger repair (release)."""
        terminal = {
            statemachine.BLOCKED_INVALID,
            statemachine.BLOCKED_NO_ROUTE,
            statemachine.BLOCKED_QOT,
            statemachine.BLOCKED_SPECTRUM,
            statemachine.RELEASED,
            statemachine.RESTORED,
        }
        for res in self.store.list_live_reservations():
            req = self.store.get_request(res["request_id"])
            if req and req["state"] in terminal:
                self.store.release_reservation(res["request_id"])
                self.actions.append(
                    {
                        "kind": "stale_reservation_released",
                        "request_id": res["request_id"],
                        "link_id": res["link_id"],
                        "slot": res["slot_index"],
                        "request_state": req["state"],
                    }
                )

    def _check_onos_netcfg(self) -> dict:
        """The 4 ROADM device registrations in ONOS netcfg (the A0-ratified
        replacement for 'ONOS intents' — no intents exist, ADR-001 amendment A4)."""
        out = {"expected_registrations": 4, "found": 0, "ok": False, "detail": ""}
        try:
            doc = _onos_get("/onos/v1/network/configuration/devices")
            keys = sorted(doc.keys()) if isinstance(doc, dict) else []
            roadm = [k for k in keys if k.startswith("rest:127.0.0.1:900")]
            out["found"] = len(roadm)
            out["registrations"] = roadm
            out["ok"] = len(roadm) == 4
            out["detail"] = (
                "4 ROADM registrations present"
                if out["ok"]
                else f"expected 4 rest:127.0.0.1:900X registrations, found {len(roadm)}"
            )
        except Exception as e:  # noqa: BLE001
            out["detail"] = f"netcfg unreadable: {e}"
            self.errors.append(f"onos netcfg check failed: {e}")
        return out


def _onos_get(path: str) -> dict:
    url = config.ONOS_REST.rstrip("/") + path
    cred = base64.b64encode(
        f"{config.ONOS_AUTH[0]}:{config.ONOS_AUTH[1]}".encode()
    ).decode()
    req = urllib.request.Request(url, headers={"Authorization": f"Basic {cred}"})
    with urllib.request.urlopen(req, timeout=config.HTTP_TIMEOUT_S) as resp:
        return json.loads(resp.read().decode())


def _now_utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
