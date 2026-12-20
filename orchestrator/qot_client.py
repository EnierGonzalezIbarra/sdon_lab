"""QoT worker client (plan §6.3 request/response, ADR-002 amendment 1 §14).

Builds contract-conformant QoT requests and calls the production worker
(``qot.worker_http`` POST /evaluate). Responsibilities:

  - stale-worker detection (ADR-002 §14.1/§14.6): GET /health and verify
    model_sha256 / topology_sha256 / topology_id BEFORE trusting any result.
  - snapshot-hash semantics (§14.2): the request carries the active_spectrum
    CONTENT and ``active_services_snapshot_sha256`` = sha256(canonical_snapshot)
    computed with qot.contract.snapshot_sha256 (the worker recomputes and
    rejects a mismatch). The orchestrator's SQLite services ARE the authoritative
    live-channel list.
  - EXACT topology uids (§14.1 deviation 2): source/destination "trx R1",
    candidate_path ["roadm R1", …].
  - policy rejection (§7.2 step 6) with NULLS-SEMANTIC: a declared threshold is
    enforced ONLY against a metric the worker actually produced (non-null). The
    orchestrator never demands a metric an OSNR-only mode cannot produce and
    never fabricates a metric.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Optional

from . import config
from .topology_model import TopologyModel

# Import the canonical snapshot-hash primitive from the frozen qot contract
# (reuse, not reimplementation). qot/contract.py is stdlib-only.
from qot.contract import snapshot_sha256, validate_request


class QoTError(Exception):
    """Worker unreachable / contract violation / non-200."""


class QoTClient:
    def __init__(
        self, base_url: str = config.QOT_WORKER, timeout: float = config.HTTP_TIMEOUT_S
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    # -- health / stale-worker detection ------------------------------------ #

    def health(self) -> dict:
        return self._get("/health")

    def verify_worker_identity(self) -> tuple[bool, str]:
        """(ok, reason). Detects a stale worker (ADR-002 §14.1): the worker must
        report the production model/topology hashes and topology_id."""
        try:
            h = self.health()
        except QoTError as e:
            return False, f"QoT worker unreachable: {e}"
        problems = []
        if h.get("topology_id") != config.EXPECTED_TOPOLOGY_ID:
            problems.append(
                f"topology_id {h.get('topology_id')} != {config.EXPECTED_TOPOLOGY_ID}"
            )
        if h.get("topology_sha256") != config.EXPECTED_TOPOLOGY_SHA256:
            problems.append(
                f"topology_sha256 {h.get('topology_sha256')} != expected "
                f"{config.EXPECTED_TOPOLOGY_SHA256[:12]}… (stale worker?)"
            )
        if h.get("model_sha256") != config.EXPECTED_MODEL_SHA256:
            problems.append(
                f"model_sha256 {h.get('model_sha256')} != expected "
                f"{config.EXPECTED_MODEL_SHA256[:12]}… (stale worker?)"
            )
        if problems:
            return False, "; ".join(problems)
        return True, f"worker identity verified (gnpy {h.get('gnpy_version')})"

    # -- request construction ------------------------------------------------ #

    def build_request(
        self,
        topo: TopologyModel,
        request_id: str,
        source_terminal: str,
        destination_terminal: str,
        candidate_path: list[str],
        mode: str,
        slot: int,
        directionality: str,
        active_spectrum: list[dict],
    ) -> dict:
        """Build a §6.3-conformant request. Raises ValueError on a structural
        violation (caught before any network call)."""
        center_hz = topo.slot_frequency_hz(slot)
        req = {
            "schema_version": 1,
            "request_id": request_id,
            "topology_id": config.EXPECTED_TOPOLOGY_ID,
            "topology_sha256": config.EXPECTED_TOPOLOGY_SHA256,
            # Snapshot hash = canonical(active_spectrum) — the worker recomputes
            # and rejects a mismatch (§14.2). Empty snapshot -> sha256("[]").
            "active_services_snapshot_sha256": snapshot_sha256(active_spectrum),
            "source": topo.trx_uid(source_terminal),
            "destination": topo.trx_uid(destination_terminal),
            "candidate_path": candidate_path,
            "spectrum": {
                "center_frequency_hz": center_hz,
                "slot_width_hz": config.GRID_SLOT_WIDTH_HZ,
            },
            "transceiver_mode": mode,
            "directionality": directionality,
            "active_spectrum": active_spectrum,
            "tx_power_dbm": 0.0,
        }
        violations = validate_request(req)
        if violations:
            raise ValueError(f"QoT request contract violation: {violations}")
        return req

    # -- evaluation ---------------------------------------------------------- #

    def evaluate(self, req: dict) -> dict:
        """POST /evaluate. Returns the result dict; raises QoTError on transport
        failure or a 400/500 (the worker's error string is preserved verbatim)."""
        body = json.dumps(req).encode("utf-8")
        url = self.base_url + "/evaluate"
        r = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(r, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            raise QoTError(f"worker HTTP {e.code}: {detail}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise QoTError(f"worker unreachable: {e}") from e

    def _get(self, path: str) -> dict:
        url = self.base_url + path
        try:
            with urllib.request.urlopen(url, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            raise QoTError(f"HTTP {e.code} for {path}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise QoTError(f"unreachable {url}: {e}") from e


# --------------------------------------------------------------------------- #
# Policy rejection (§7.2 step 6) — declared thresholds, NULLS-SEMANTIC.        #
# --------------------------------------------------------------------------- #


def policy_rejections(
    result: dict, mode_name: str, policy: Optional[dict] = None
) -> list[str]:
    """Return a list of policy violations for a feasible QoT result.

    Nulls-semantic: each declared threshold is enforced ONLY against a metric
    the worker actually produced (non-null). An OSNR-only mode (no q_margin /
    pre_fec_ber) is never asked for a BER or Q-margin it cannot produce.

    ``policy`` defaults to the declared config.POLICY; a per-request override
    (ServiceRequest.policy) is passed explicitly so the run manifest can record
    the effective thresholds actually enforced.
    """
    p = policy if policy is not None else config.POLICY
    violations: list[str] = []
    q_margin = result.get("q_margin_db")
    if q_margin is not None and q_margin < p["min_q_margin_db"]:
        violations.append(f"q_margin_db {q_margin} < min {p['min_q_margin_db']}")
    ber = result.get("pre_fec_ber")
    if ber is not None and ber > p["max_pre_fec_ber"]:
        violations.append(f"pre_fec_ber {ber} > max {p['max_pre_fec_ber']}")
    osnr = result.get("osnr_db")
    if osnr is not None and osnr < p["min_osnr_db"]:
        violations.append(f"osnr_db {osnr} < min {p['min_osnr_db']}")
    rx = result.get("received_power_dbm")
    if rx is not None and not (p["rx_power_min_dbm"] <= rx <= p["rx_power_max_dbm"]):
        violations.append(
            f"received_power_dbm {rx} outside [{p['rx_power_min_dbm']}, {p['rx_power_max_dbm']}]"
        )
    return violations


def candidate_feasible(
    result: dict, mode_name: str, policy: Optional[dict] = None
) -> tuple[bool, list[str]]:
    """(feasible, reasons). A candidate is admitted only if the worker says
    feasible AND no declared policy threshold is violated. Reasons are recorded
    verbatim (worker rejection_reasons + policy violations); nothing is invented."""
    reasons: list[str] = list(result.get("rejection_reasons") or [])
    if not result.get("feasible"):
        if not reasons:
            reasons.append("worker reported infeasible without reasons")
        return False, reasons
    pol = policy_rejections(result, mode_name, policy)
    if pol:
        return False, reasons + [f"policy: {v}" for v in pol]
    return True, []
