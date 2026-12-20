#!/usr/bin/env python3
"""phase10-prep evidence generator (TASK-A5-003 build deltas BD-1/BD-2).

Produces the three artifacts the brief requires under evidence/phase10-prep/:

  bd1-first_fit.json         one admission under first_fit on a FRAGMENTED
  bd1-least_loaded.json      ledger (slots 1+3 reserved on the via-r2 links):
                             first_fit takes slot 2, least_loaded takes slot 4
                             — the policies pick DIFFERENTLY, as designed.
  bd2-dual-route-ranking.json  one route=null admission showing K_effective=2
                             and the ranked feasible list holding BOTH
                             declared routes (via-r2 + via-r3).

NO lab, NO Docker, NO campaign: the admission pipeline runs IN-PROCESS on a
REAL Store (tmpdir DB) with declared stub stand-ins for the QoT worker and the
adapter transport (synthetic constants — see STUB section). Every decision
under demonstration (slot-policy math, candidate enumeration, ranking,
reservation, state machine, ledger rows) is the REAL orchestrator code. This
is policy-math proof for the campaign protocol, never lab evidence; the gate
suites (phase7/phase8b) carry the real-stack proofs.

Usage:  python3 orchestrator/experiments/make_phase10_prep_evidence.py
        (writes evidence/phase10-prep/*.json + README.md; idempotent)
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from orchestrator import config, routing  # noqa: E402
from orchestrator.admission import AdmissionPipeline, ServiceRequest  # noqa: E402
from orchestrator.store import Store  # noqa: E402
from orchestrator.topology_model import get_topology  # noqa: E402

OUT = REPO / "evidence" / "phase10-prep"

# --------------------------------------------------------------------------- #
# Declared stub stand-ins (transport only — decisions are the real code).      #
# --------------------------------------------------------------------------- #

STUB_DECLARATION = {
    "qot": "StubQoT: osnr_db 21.9 default (the real diamond figure), "
    "15.0 for via-r3 when declared worse; q_margin/pre_fec_ber null "
    "(OSNR-only, nulls-semantic); received_power_dbm -20.0.",
    "adapter": "StubAdapter: reports PROVISIONED; records submit_path calls "
    "including the BD-2 route parameter.",
    "note": "synthetic constants — policy-math proof, never lab evidence",
}


class StubQoT:
    def __init__(self, osnr_by_route=None):
        self.osnr_by_route = osnr_by_route or {}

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
        return {
            "request_id": request_id,
            "candidate_path": candidate_path,
            "mode": mode,
            "slot": slot,
        }

    def evaluate(self, req):
        roadms = tuple(uid.split()[1] for uid in req["candidate_path"])
        return {
            "feasible": True,
            "osnr_db": self.osnr_by_route.get(roadms, 21.9),
            "gsnr_db": None,
            "pre_fec_ber": None,
            "q_margin_db": None,
            "received_power_dbm": -20.0,
            "rejection_reasons": [],
        }


class StubAdapter:
    def __init__(self):
        self.submits = []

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


# --------------------------------------------------------------------------- #
# Ledger seeding (real Store; reservations FK-reference requests).              #
# --------------------------------------------------------------------------- #


def seed(store: Store, tag: str, links, slots):
    topo = get_topology()
    for s in slots:
        rid = f"{tag}-{s}"
        store.create_request(
            rid,
            "run-phase10-prep",
            "T-R1",
            "T-R4",
            "m",
            "bidirectional",
            None,
            "RECEIVED",
        )
        store.reserve_slots(rid, links, s, topo.slot_frequency_hz(s), "m")


def _event(result, state):
    return next(e for e in result.events if e["new_state"] == state)


def _artifact(result, adapter, store, extras):
    """Serialisable admission summary (real ledger rows + events)."""
    sel = result.selected
    return {
        "final_state": result.final_state,
        "reason": result.reason,
        "selected": None
        if sel is None
        else {
            "roadms": sel.path.roadms,
            "links": sel.path.links,
            "slot": sel.slot,
            "center_frequency_hz": sel.center_frequency_hz,
            "route_variant": sel.route_variant,
        },
        "candidates_ranked": [
            {"roadms": e.path.roadms, "slot": e.slot, "route_variant": e.route_variant}
            for e in result.candidates_ranked
        ],
        "adapter_submits": adapter.submits,
        "live_reservations": [
            {
                "request_id": r["request_id"],
                "link_id": r["link_id"],
                "slot_index": r["slot_index"],
                "state": r["state"],
            }
            for r in store.list_live_reservations()
        ],
        "events": [
            {"new_state": e["new_state"], "reason": e["reason"]} for e in result.events
        ],
        **extras,
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    topo = get_topology()
    path_r2 = topo.candidate_paths("T-R1", "T-R4", k=8)[0]
    artifacts = {}

    # -- BD-1: same fragmented ledger, each slot policy ---------------------- #
    # BOTH routes' links are seeded (slots 1+3): the two declared routes then
    # carry identical fragmentation, qot_aware_k's stable tie keeps via-r2
    # (enumeration order), so the artifacts isolate the SLOT-policy difference.
    path_r3 = topo.candidate_paths("T-R1", "T-R4", k=8)[1]
    seeded_links = sorted(set(path_r2.links) | set(path_r3.links))
    for policy, name in (
        (config.SLOT_FIRST_FIT, "bd1-first_fit"),
        (config.SLOT_LEAST_LOADED, "bd1-least_loaded"),
    ):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "bd.db")
            seed(store, f"{name}-seed", seeded_links, [1, 3])
            adapter = StubAdapter()
            pipe = AdmissionPipeline(store, qot=StubQoT(), adapter=adapter)
            orig = config.DEFAULT_SLOT_POLICY
            try:
                config.DEFAULT_SLOT_POLICY = policy
                result = pipe.run(
                    ServiceRequest(
                        source="T-R1", destination="T-R4", request_id=f"{name}-run"
                    )
                )
            finally:
                config.DEFAULT_SLOT_POLICY = orig
            artifacts[name] = _artifact(
                result,
                adapter,
                store,
                {
                    "slot_policy": policy,
                    "seeded_reservations": {
                        "links": seeded_links,
                        "slots": [1, 3],
                    },
                    "expected_under_declared_formula": {
                        "free_runs_per_link": {"2": 1, "4..8": 5},
                        "first_fit_pick": 2,
                        "least_loaded_pick": 4,
                        "note": "both declared routes identically fragmented "
                        "-> stable tie keeps via-r2; slots differ by policy",
                    },
                },
            )
            store.close()

    # -- BD-2: route=null dual-route ranking (clean ledger) ------------------- #
    with tempfile.TemporaryDirectory() as td:
        store = Store(Path(td) / "bd.db")
        adapter = StubAdapter()
        pipe = AdmissionPipeline(store, qot=StubQoT(), adapter=adapter)
        result = pipe.run(
            ServiceRequest(
                source="T-R1", destination="T-R4", request_id="bd2-rank-run", route=None
            )
        )
        cc = _event(result, "CANDIDATES_COMPUTED")
        artifacts["bd2-dual-route-ranking"] = _artifact(
            result,
            adapter,
            store,
            {
                "route_preference": None,
                "routing_policy": config.DEFAULT_ROUTING_POLICY,
                "k_semantics_event": cc["reason"],
                "note": "route=null: BOTH declared routes evaluated + ranked; "
                "K_effective=2 (real); clean-ledger decision unchanged "
                "(via-r2, adapter route omitted) — regression-proven by "
                "the offline suites.",
            },
        )
        store.close()

    # -- write ---------------------------------------------------------------- #
    for name, art in artifacts.items():
        art["_meta"] = {
            "generated_by": "orchestrator/experiments/make_phase10_prep_evidence.py",
            "algorithm_version": config.ALGORITHM_VERSION,
            "stub_declaration": STUB_DECLARATION,
            "lab": "NOT REQUIRED (in-process policy math)",
        }
        (OUT / f"{name}.json").write_text(json.dumps(art, indent=2) + "\n")
        print(f"wrote {OUT / (name + '.json')}")

    readme = f"""# phase10-prep evidence — BD-1/BD-2 build deltas (TASK-A5-003)

Generated by `orchestrator/experiments/make_phase10_prep_evidence.py`
(idempotent; rerun to regenerate). **NO lab, NO Docker, NO campaign runs**:
the admission pipeline runs in-process on a real Store (tmpdir DB) with
declared stub stand-ins for the QoT worker / adapter transport (synthetic
constants — see each artifact's `_meta.stub_declaration`). Every decision
demonstrated (slot-policy math, candidate enumeration, K semantics, ranking,
reservation, state machine, ledger rows) is the REAL orchestrator code at
algorithm version `{config.ALGORITHM_VERSION}`. This is policy-math proof for
the campaign protocol; the gate suites (phase7/phase8b) carry the real-stack
proofs. Nothing under evidence/runs/ was touched.

| artifact | shows |
| --- | --- |
| `bd1-first_fit.json` | admission under `first_fit` on a fragmented ledger (slots 1+3 reserved on BOTH declared routes' links — identical fragmentation, stable tie keeps via-r2): picks slot **{artifacts["bd1-first_fit"]["selected"]["slot"]}** |
| `bd1-least_loaded.json` | SAME ledger under `least_loaded`: picks slot **{artifacts["bd1-least_loaded"]["selected"]["slot"]}** — different pick, per the declared formula (maximise the minimum contiguous free-run; tie-break = lower frequency, config.py) |
| `bd2-dual-route-ranking.json` | route=null admission: K_effective=**2** (real), ranked list = {["-".join(c["roadms"]) for c in artifacts["bd2-dual-route-ranking"]["candidates_ranked"]]} — both declared routes evaluated; clean-ledger decision unchanged (via-r2, adapter route omitted) |

Contract flags honoured (A6): store surface unchanged; DEFAULT_ROUTING_POLICY
and DEFAULT_SLOT_POLICY read AT CALL TIME; QoTClient construction untouched
(instance-level swap seam intact).
"""
    (OUT / "README.md").write_text(readme)
    print(f"wrote {OUT / 'README.md'}")

    # -- self-checks (the brief's demonstration claims) ----------------------- #
    a, b = artifacts["bd1-first_fit"], artifacts["bd1-least_loaded"]
    assert a["selected"]["slot"] == 2 and b["selected"]["slot"] == 4, (
        "BD-1 divergent picks"
    )
    assert a["final_state"] == b["final_state"] == "ACTIVE"
    assert a["selected"]["roadms"] == b["selected"]["roadms"] == ["R1", "R2", "R4"], (
        "identical fragmentation -> stable tie keeps the canonical route"
    )
    d = artifacts["bd2-dual-route-ranking"]
    assert d["final_state"] == "ACTIVE"
    assert [c["roadms"] for c in d["candidates_ranked"]] == [
        ["R1", "R2", "R4"],
        ["R1", "R3", "R4"],
    ], "dual-route ranked list"
    assert d["selected"]["route_variant"] is None  # clean-ledger decision unchanged
    assert d["adapter_submits"][0]["route"] is None
    assert "K_effective=2" in d["k_semantics_event"]
    print("self-checks: OK (BD-1 divergent picks; BD-2 dual-route ranking)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
