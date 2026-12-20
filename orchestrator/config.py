"""Declared constants for the Phase 7 orchestrator (plan §7.3, §7.4).

Everything a run manifest must record is declared HERE and nowhere else: the
algorithm version/config, the fixed grid, the mode allowlist, the policy
thresholds, the routing/slot policies and their cost formula. Plan §7.3:
"Do not call an algorithm 'least congested' unless the congestion formula is
documented. Preserve the exact algorithm version/configuration in every run
manifest."

Provenance of each declaration is cited inline. Nothing here is invented
physics: receiver/mode data is A4's model set (evidence/phase6/MODES.md), the
grid is the canonical fixture (topology/reference-diamond.yaml), and the route
table is the adapter's documented table (adapters/onos/README.md).
"""

from __future__ import annotations

import os
from typing import Any, Optional

# --------------------------------------------------------------------------- #
# Algorithm identity (recorded verbatim in every run manifest — plan §7.3)     #
# --------------------------------------------------------------------------- #
# v2 (TASK-A5-003 build deltas): adds the least_loaded slot policy (BD-1) and
# the optional admission route preference (BD-2); v1 = Phase 7/8 behaviour.
ALGORITHM_VERSION = "phase7-a5-v2"

# Routing policies (§7.3). Both implemented; the configured one is selected.
ROUTING_SHORTEST_PATH = "shortest_path"  # baseline: fewest spans, QoT admission after
ROUTING_QOT_AWARE_K = "qot_aware_k"  # K candidates + declared cost function
ROUTING_POLICIES = (ROUTING_SHORTEST_PATH, ROUTING_QOT_AWARE_K)
DEFAULT_ROUTING_POLICY = ROUTING_QOT_AWARE_K

# Slot policies (§7.3/§7.4). First-Fit is the declared DEFAULT slot policy;
# least_loaded was added by BD-1 (TASK-A5-003, campaign-1 Option B).
SLOT_FIRST_FIT = "first_fit"
SLOT_LEAST_LOADED = "least_loaded"
SLOT_POLICIES = (SLOT_FIRST_FIT, SLOT_LEAST_LOADED)
DEFAULT_SLOT_POLICY = SLOT_FIRST_FIT

# --------------------------------------------------------------------------- #
# least_loaded slot policy — DECLARED formula (plan §7.3: an algorithm is      #
# only called "least loaded/congested" with a documented formula).            #
#                                                                             #
#   For a candidate path P with links l1..ln (fixture order) and candidate    #
#   slots s (free on EVERY link of P — spectrum continuity):                 #
#                                                                             #
#     run(l, s) = length of the maximal contiguous run of free slots on       #
#                 link l containing s (s is free on every path link, so       #
#                 run >= 1 for every candidate s)                             #
#     score(s)  = min over the path's links of run(l, s)                      #
#     pick      = argmax score(s)                                             #
#                                                                             #
#   Deterministic tie-break (no RNG, no clock — same input, same output):     #
#   equal score -> the lower slot frequency wins first (first_fit order);     #
#   the per-link scan runs in fixture link order, so the reported worst link  #
#   is the first link attaining the minimum. A slot free on every grid        #
#   position ties at score = the path's worst-link free-run; first_fit wins   #
#   that tie only because it scans frequencies upward — least_loaded picks    #
#   the roomiest slot instead of the lowest one.                              #
# --------------------------------------------------------------------------- #

# --------------------------------------------------------------------------- #
# BD-2 (TASK-A5-003): declared route preferences for normal admission. The    #
# reference diamond has exactly two declared candidate routes (the two        #
# loop-free 2-hop paths); each maps to the adapter's POST /paths `route`      #
# parameter (adapters/onos/README.md route table + Phase 8b amendment):      #
#   "via-r2" = the canonical route — the parameter is OMITTED (Phase 7        #
#              payload unchanged, backward compatible);                      #
#   "via-r3" = the adapter route variant (the R3 alternate direction).       #
# A null preference means "no preference": both declared routes are          #
# evaluated and ranked (existing policy ordering); the selection is made     #
# by the routing policy over the ranked feasible set.                        #
# --------------------------------------------------------------------------- #
ROUTE_PREFERENCES: dict[str, Optional[str]] = {
    "via-r2": None,  # adapter route parameter (None = canonical, omitted)
    "via-r3": "via-r3",
}

# Candidate paths: up to K loop-free routes. K is configurable; the effective
# count is min(K, available) and is recorded per run (plan §7.2 step 3).
DEFAULT_K = 3

# --------------------------------------------------------------------------- #
# Systematic-error hard guard (TASK-A5-004; A7 G10 review finding 3).           #
#                                                                             #
# Campaign 1 masked a harness bug as a real result: 66-char request ids        #
# violate the 64-char QoT request_id contract, so EVERY candidate evaluation   #
# raised the SAME contract error for 30 consecutive seeds, and admission       #
# recorded that as a legitimate-looking 100% BLOCKED_QOT arm. A systematic     #
# upstream contract/schema failure must HALT the pipeline, never masquerade    #
# as a physics/policy outcome.                                                #
#                                                                             #
# Trigger: the IDENTICAL error signature (exception class + message) for       #
# EVERY candidate evaluated in a request, on >= this many consecutive          #
# requests (read at call time — house pattern). Requests below the threshold   #
# keep the per-request BLOCKED_QOT behaviour; a single divergent error never   #
# halts.                                                                      #
# --------------------------------------------------------------------------- #
SYSTEMATIC_QOT_ERROR_STREAK = 3

# --------------------------------------------------------------------------- #
# Fixed grid (plan §7.4; topology/reference-diamond.yaml spectrum block)       #
# --------------------------------------------------------------------------- #
# 8 x 50 GHz slots, 191.35-191.70 THz. Slot i (1-based) centre =
# START + (i-1)*WIDTH. Grid enforcement is the admission layer's job
# (ADR-002 amendment 1 §14.7 item 2); the plan §6.3 example 193.1 THz is
# OUTSIDE this grid and is rejected here.
GRID_SLOT_WIDTH_HZ = 50_000_000_000
GRID_START_HZ = 191_350_000_000_000
GRID_SLOT_COUNT = 8
GRID_LAST_HZ = 191_700_000_000_000  # = start + (count-1)*width (fixture)
SLOTS_PER_LIGHTPATH = 1  # fixture: single slot per lightpath (flex-grid deferred)

# Guard-band policy (plan §7.4: keep behaviour explicit; brief: declare ONE
# policy). Declared policy = the fixture's contiguous-raster policy: no extra
# guard band beyond the 50 GHz raster spacing; occupied bandwidth per lightpath
# = baud*(1+roll-off) = 32e9*1.15 = 36.8 GHz <= one 50 GHz slot. Adjacent-slot
# usage on a shared link is therefore ALLOWED (a slot is free iff unreserved on
# every link of the path). Source: topology/reference-diamond.yaml
# spectrum.guard_band_policy.
GUARD_BAND_POLICY = "contiguous_raster_no_extra_guard_band"
GUARD_BAND_EXTRA_HZ = 0

# --------------------------------------------------------------------------- #
# Mode allowlist (plan §7.2 step 1). Source of truth: evidence/phase6/MODES.md #
# (the production model set), NOT the fixture's lagging supported_modes field  #
# (ADR-002 amendment 1 §14.7 item 1 — A0 deferred ruling).                     #
# --------------------------------------------------------------------------- #
TRX_TYPE = "sdon-lab-trx"

# mode name -> (bit_rate_bps, detailed_rx). detailed_rx drives the nulls
# semantic: OSNR-only modes cannot produce pre_fec_ber/q_margin, so policy must
# not demand them (plan §7.2 step 6; ADR-002 §14 nulls-semantic).
MODE_ALLOWLIST: dict[str, dict[str, Any]] = {
    "QPSK-32GBd": {"bit_rate_bps": 64_000_000_000, "detailed_rx": False},
    "QPSK-32GBd-RX": {"bit_rate_bps": 64_000_000_000, "detailed_rx": True},
    "QPSK-32GBd-RX-HS": {"bit_rate_bps": 64_000_000_000, "detailed_rx": True},
    "QAM16-32GBd": {"bit_rate_bps": 128_000_000_000, "detailed_rx": False},
    "QAM16-32GBd-RX": {"bit_rate_bps": 128_000_000_000, "detailed_rx": True},
}
# Admission iterates modes in this order (first-feasible semantics, MODES.md
# "Mode-ordering declaration"): lower order first so a higher-order mode is only
# reached when the lower-order one is infeasible.
MODE_ORDER = [
    "QPSK-32GBd",
    "QPSK-32GBd-RX",
    "QPSK-32GBd-RX-HS",
    "QAM16-32GBd",
    "QAM16-32GBd-RX",
]


def transceiver_mode(mode_name: str) -> str:
    """'<trx_type>/<trx_mode>' form required by the QoT request contract
    (ADR-002 amendment 1 §14.1 deviation 1)."""
    return f"{TRX_TYPE}/{mode_name}"


# --------------------------------------------------------------------------- #
# Admission policy thresholds (plan §7.2 step 6). DECLARED, mode-aware, and    #
# nulls-semantic: a threshold is only applied to a metric the mode can produce.#
# Values are operator-declared admission requirements (study assumptions), not #
# vendor data. They are recorded in the run manifest.                          #
# --------------------------------------------------------------------------- #
POLICY = {
    # detailed_rx modes: require a non-negative Q-margin (GNPy feasibility is
    # q_margin >= 0); we additionally declare a margin floor for admission.
    "min_q_margin_db": 0.0,
    # detailed_rx modes: pre-FEC BER ceiling (linear). 0.068 is the pinned
    # GNPy v3.0.1 release-test-fixture BER-threshold (MODES.md caveat 2) — an
    # ASSUMED test threshold, not a vendor FEC code.
    "max_pre_fec_ber": 0.068,
    # any mode that produces osnr_db: OSNR floor (dB, baud bandwidth).
    "min_osnr_db": 11.0,
    # receiver-aware modes: received-power window (dBm). MODES.md declares the
    # SYNTHETIC wide study window -35..+5 dBm for the -RX modes.
    "rx_power_min_dbm": -35.0,
    "rx_power_max_dbm": 5.0,
}

# --------------------------------------------------------------------------- #
# QoT-aware routing cost function (plan §7.3). DECLARED formula; lower is      #
# better. If anything were called "least congested", this is its formula.      #
#                                                                              #
#   cost = hop_count                                                     # §7.3 hop count
#        + W_OCC * occupancy_fraction                              # normalised resource occupancy
#        + W_QOT * (1 - margin_normalized)                        # QoT margin term
#                                                                              #
#   hop_count          = number of fibre spans on the candidate path.
#   occupancy_fraction = max over the path's links of
#                        (reserved_slots / GRID_SLOT_COUNT)  — the path's most
#                        congested link, normalised to [0,1].
#   margin_normalized  = q_margin_db / Q_MARGIN_REF_DB clamped to [0,1] for
#                        detailed_rx modes; for OSNR-only modes (q_margin is
#                        null — never fabricated) the term falls back to
#                        osnr_db / OSNR_REF_DB clamped to [0,1]; if neither
#                        metric is present the margin term is 0 (neutral).
#   W_OCC = W_QOT = 1.0 (declared equal weights).
# --------------------------------------------------------------------------- #
COST_W_OCC = 1.0
COST_W_QOT = 1.0
COST_Q_MARGIN_REF_DB = 10.0
COST_OSNR_REF_DB = 20.0


def cost_formula_documentation() -> str:
    return (
        "cost = hop_count + "
        f"{COST_W_OCC} * occupancy_fraction + margin_term; "
        f"occupancy_fraction = max_link(reserved_slots/{GRID_SLOT_COUNT}); "
        "margin_term = "
        f"{COST_W_QOT} * (1 - margin_normalized); "
        f"margin_normalized = clamp(q_margin_db/{COST_Q_MARGIN_REF_DB},0,1) for "
        f"detailed_rx else clamp(osnr_db/{COST_OSNR_REF_DB},0,1); "
        "if neither metric is present margin_term = 0 (neutral, nulls-semantic); "
        "lower cost is better"
    )


# --------------------------------------------------------------------------- #
# Service endpoints / directionality / hold time (§7.2 step 1 validation).     #
# --------------------------------------------------------------------------- #
DIRECTIONS = ("unidirectional", "bidirectional")
# Hold time: seconds a provisioned service is held before release. The lab
# provisions, verifies and holds; automatic tear-down on hold-time expiry is a
# Phase 8+ concern. Declared here so validation can check it is a positive
# number (plan §7.2 step 1 "hold time").
DEFAULT_HOLD_TIME_S = 3600
MIN_HOLD_TIME_S = 1

# --------------------------------------------------------------------------- #
# Network endpoints (lab-only loopback surfaces; runbook §5).                   #
# --------------------------------------------------------------------------- #
ADAPTER_NB = os.environ.get("ORCH_ADAPTER_NB", "http://127.0.0.1:8090/api/v1")
QOT_WORKER = os.environ.get("ORCH_QOT_WORKER", "http://127.0.0.1:8077")
EMULATOR_REST = os.environ.get("ORCH_EMULATOR_REST", "http://127.0.0.1:8080")
ONOS_REST = os.environ.get("ORCH_ONOS_REST", "http://127.0.0.1:8181")
ONOS_AUTH = ("onos", "rocks")  # the image's documented PUBLIC default (runbook §8)

# --------------------------------------------------------------------------- #
# Stale-worker / stale-model detection (ADR-002 §14.1, §14.6). The orchestrator #
# verifies the QoT worker's identity hashes before trusting a result.          #
# --------------------------------------------------------------------------- #
EXPECTED_TOPOLOGY_ID = "diamond-v1"
# Topology artifact the worker must have loaded (generated gnpy network JSON).
EXPECTED_TOPOLOGY_SHA256 = (
    "29a0edd42363338fdbc4c40855f3a2b63d2478078eede7b45b52267e677e0278"
)
EXPECTED_MODEL_SHA256 = (
    "7b2b6ee29b70c9820905becd732440d2a69fd3f0788775e31c6a34c01ff8d217"
)

# --------------------------------------------------------------------------- #
# Adapter route table (adapters/onos/README.md "Route table" — the documented   #
# current limitation: the two canonical T-R1<->T-R4 directions only). The       #
# orchestrator maps a candidate path's ROADM sequence to an adapter route; only #
# paths whose sequence matches an adapter route are provisionable.              #
# --------------------------------------------------------------------------- #
# (source_terminal, destination_terminal) -> ROADM node sequence (in order).
ADAPTER_ROUTES: dict[tuple, list[str]] = {
    ("T-R1", "T-R4"): ["R1", "R2", "R4"],
    ("T-R4", "T-R1"): ["R4", "R2", "R1"],
    # Phase 8b failover alternates (TASK-A5-002): mirror the adapter's
    # ROUTES route-variant keys (adapters/onos/lab_adapter.py + README
    # amendment). 3-tuple key = (source, destination, variant).
    ("T-R1", "T-R4", "via-r3"): ["R1", "R3", "R4"],
    ("T-R4", "T-R1", "via-r3"): ["R4", "R3", "R1"],
}

# --------------------------------------------------------------------------- #
# Bounded waits (plan §7.2 step 10 "Apply a bounded timeout").                  #
# --------------------------------------------------------------------------- #
PROVISION_WAIT_TIMEOUT_S = 120  # wait for adapter terminal state
PROVISION_POLL_S = 1.0
HTTP_TIMEOUT_S = 15

# --------------------------------------------------------------------------- #
# Persistence                                                                  #
# --------------------------------------------------------------------------- #
DEFAULT_DB_PATH = os.environ.get("ORCH_DB", "runtime/orchestrator/orchestrator.db")
EVENTS_FILE = os.environ.get("ORCH_EVENTS", "runtime/orchestrator/events.jsonl")


def algorithm_config() -> dict[str, Any]:
    """The exact algorithm version/configuration recorded in every run manifest
    (plan §7.3). Must be a pure, JSON-serialisable snapshot."""
    return {
        "algorithm_version": ALGORITHM_VERSION,
        "routing_policy": DEFAULT_ROUTING_POLICY,
        "slot_policy": DEFAULT_SLOT_POLICY,
        "K": DEFAULT_K,
        "K_semantics": "min(K_config, available_provisionable)",
        "cost_formula": cost_formula_documentation(),
        "cost_weights": {"w_occ": COST_W_OCC, "w_qot": COST_W_QOT},
        "cost_refs": {
            "q_margin_ref_db": COST_Q_MARGIN_REF_DB,
            "osnr_ref_db": COST_OSNR_REF_DB,
        },
        "grid": {
            "slot_width_hz": GRID_SLOT_WIDTH_HZ,
            "start_hz": GRID_START_HZ,
            "slot_count": GRID_SLOT_COUNT,
            "slots_per_lightpath": SLOTS_PER_LIGHTPATH,
            "guard_band_policy": GUARD_BAND_POLICY,
            "guard_band_extra_hz": GUARD_BAND_EXTRA_HZ,
        },
        "policy": dict(POLICY),
        "mode_allowlist": list(MODE_ORDER),
        "mode_detailed_rx": {m: MODE_ALLOWLIST[m]["detailed_rx"] for m in MODE_ORDER},
    }
