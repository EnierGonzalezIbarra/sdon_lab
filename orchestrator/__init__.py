"""SDON-lab QoT-aware orchestrator (plan Phase 7 / gate G7, TASK-A5-001).

Provisions an end-to-end optical service through the Phase 5 ONOS<->emulator
adapter ONLY after QoT AND spectrum checks; rejects QoT-infeasible candidates;
prevents double assignment under concurrency (SQLite reservation ledger with a
unique constraint); cleans up failed provisioning; and restores coherent state
after restart (reconciliation against adapter/emulator, never stale SQLite).

Design seams (why this module sits OUTSIDE adapters/ and qot/):
  - The adapter's ``Adapter.qot_gate`` is a passthrough (adapters/onos/README.md
    "QoT seam"). The orchestrator calls the QoT worker ITSELF before
    ``POST /paths`` so admission policy stays out of adapter code.
  - Grid enforcement (fixed 8 x 50 GHz, 191.35-191.70 THz) is the admission
    layer's job (ADR-002 amendment 1 §14.7 item 2).
  - Persistence (requests / reservations / services / events / run manifests)
    lives in SQLite under runtime/; the unique constraint on (link, slot) is the
    double-assignment guard (plan §7.2 step 8, §7.5).

NO ONOS intents exist (ADR-001 amendment A4, A0-ratified): reconciliation
targets are the 4 ROADM device registrations in ONOS netcfg + adapter /state +
emulator dumps — never intents. A service is never marked ACTIVE on HTTP 200
alone: ACTIVE requires adapter state PROVISIONED + emulator verification.

Modules:
  config          declared constants (grid, modes, policy, algorithm version,
                  slot-policy allowlist + formulas, route preferences)
  topology_model  reference-diamond graph, candidate paths, grid/slot maths
  store           SQLite schema + transactional reservation (unique constraint)
  statemachine    §7.1 states/transitions + mandated event fields
  routing         §7.3 routing policies, cost function, slot policies
                  (first_fit default; least_loaded — BD-1), route-preference
                  filtering (BD-2), ranked selection
  qot_client      §6.3 QoT worker client (snapshot-hash semantics)
  adapter_client  adapter northbound client (serialized provisioning)
  admission       §7.2 twelve-step admission pipeline (optional route
                  preference — BD-2)
  reconcile       §7.6 restart reconciliation (DB vs adapter/emulator)
  manifest        run manifests (algorithm version/config)
  cli             entry point (submit / reconcile / status / test / serve)
"""

__all__ = [
    "config",
    "topology_model",
    "store",
    "statemachine",
    "routing",
    "qot_client",
    "adapter_client",
    "admission",
    "reconcile",
]
