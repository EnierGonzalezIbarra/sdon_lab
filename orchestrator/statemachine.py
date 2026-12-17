"""§7.1 service lifecycle state machine + mandated transition events.

States and the happy path (plan §7.1):

    RECEIVED -> VALIDATED -> CANDIDATES_COMPUTED -> QOT_EVALUATED
             -> RESOURCE_RESERVED -> PROVISIONING -> ACTIVE

Terminal / recovery states: BLOCKED_INVALID, BLOCKED_NO_ROUTE, BLOCKED_QOT,
BLOCKED_SPECTRUM, PROVISION_FAILED, DEGRADED, RESTORING, RESTORED,
RESTORE_FAILED, RELEASING, RELEASED.

EVERY transition emits an event carrying the mandated fields (plan §7.1):
``run_id, request_id, previous_state, new_state, reason, utc_timestamp,
monotonic_timestamp, correlation_id``. The correlation_id is the adapter's
correlation_id so orchestrator events cross-reference the adapter's events.jsonl
ledger (adapters/onos/README.md "Ledger source").

A service is NEVER marked ACTIVE on HTTP 200 alone: ACTIVE is reached only from
PROVISIONING after the adapter reports PROVISIONED and the emulator is verified
(see admission.py). The state machine enforces the legal edges; an illegal edge
raises IllegalTransition (fail loud, never silent).
"""

from __future__ import annotations

from typing import Optional

# State set (plan §7.1).
RECEIVED = "RECEIVED"
VALIDATED = "VALIDATED"
CANDIDATES_COMPUTED = "CANDIDATES_COMPUTED"
QOT_EVALUATED = "QOT_EVALUATED"
RESOURCE_RESERVED = "RESOURCE_RESERVED"
PROVISIONING = "PROVISIONING"
ACTIVE = "ACTIVE"
BLOCKED_INVALID = "BLOCKED_INVALID"
BLOCKED_NO_ROUTE = "BLOCKED_NO_ROUTE"
BLOCKED_QOT = "BLOCKED_QOT"
BLOCKED_SPECTRUM = "BLOCKED_SPECTRUM"
PROVISION_FAILED = "PROVISION_FAILED"
DEGRADED = "DEGRADED"
RESTORING = "RESTORING"
RESTORED = "RESTORED"
RESTORE_FAILED = "RESTORE_FAILED"
RELEASING = "RELEASING"
RELEASED = "RELEASED"

ALL_STATES = {
    RECEIVED,
    VALIDATED,
    CANDIDATES_COMPUTED,
    QOT_EVALUATED,
    RESOURCE_RESERVED,
    PROVISIONING,
    ACTIVE,
    BLOCKED_INVALID,
    BLOCKED_NO_ROUTE,
    BLOCKED_QOT,
    BLOCKED_SPECTRUM,
    PROVISION_FAILED,
    DEGRADED,
    RESTORING,
    RESTORED,
    RESTORE_FAILED,
    RELEASING,
    RELEASED,
}

# Legal edges. Blocked/recovery edges are deliberate; the happy path is the
# RECEIVED..ACTIVE chain. PROVISION_FAILED and DEGRADED are non-terminal (they
# route into RELEASING / RESTORING); RESTORED routes into RELEASING only (a
# restored service is released like any other — Phase 8b); RELEASED and
# BLOCKED_* are terminal.
LEGAL_TRANSITIONS: dict[str, set[str]] = {
    RECEIVED: {VALIDATED, BLOCKED_INVALID},
    VALIDATED: {CANDIDATES_COMPUTED, BLOCKED_NO_ROUTE},
    CANDIDATES_COMPUTED: {
        QOT_EVALUATED,
        BLOCKED_NO_ROUTE,
        BLOCKED_QOT,
        BLOCKED_SPECTRUM,
    },
    QOT_EVALUATED: {RESOURCE_RESERVED, BLOCKED_QOT, BLOCKED_SPECTRUM},
    RESOURCE_RESERVED: {PROVISIONING, RELEASING},
    PROVISIONING: {ACTIVE, PROVISION_FAILED},
    PROVISION_FAILED: {RELEASING},
    ACTIVE: {RELEASING, DEGRADED},
    DEGRADED: {RESTORING, RELEASING},
    RESTORING: {RESTORED, RESTORE_FAILED},
    RESTORE_FAILED: {RELEASING},
    RELEASING: {RELEASED},
    RELEASED: set(),
    # RESTORED is non-terminal ONLY for release (Phase 8b, TASK-A5-002): a
    # restored service holds its alternate-path spectrum until released; no
    # other edge out (no re-provisioning — the no-preemption ruling).
    RESTORED: {RELEASING},
    BLOCKED_INVALID: set(),
    BLOCKED_NO_ROUTE: set(),
    BLOCKED_QOT: set(),
    BLOCKED_SPECTRUM: set(),
}

# States from which a request is considered "live" (holds spectrum).
LIVE_STATES = {
    VALIDATED,
    CANDIDATES_COMPUTED,
    QOT_EVALUATED,
    RESOURCE_RESERVED,
    PROVISIONING,
    ACTIVE,
    DEGRADED,
}


class IllegalTransition(Exception):
    def __init__(self, frm: str, to: str):
        super().__init__(f"illegal state transition {frm} -> {to}")
        self.from_state = frm
        self.to_state = to


def can_transition(frm: str, to: str) -> bool:
    return to in LEGAL_TRANSITIONS.get(frm, set())


def transition(
    store,
    run_id: str,
    request_id: str,
    to_state: str,
    reason: str,
    correlation_id: Optional[str] = None,
) -> dict:
    """Apply one legal transition: validate the edge, persist the new state and
    emit the mandated event. Returns the event dict."""
    req = store.get_request(request_id)
    if req is None:
        raise KeyError(f"unknown request {request_id}")
    frm = req["state"]
    if not can_transition(frm, to_state):
        raise IllegalTransition(frm, to_state)
    store.update_request(request_id, state=to_state, reason=reason)
    return store.record_event(run_id, request_id, frm, to_state, reason, correlation_id)


def is_terminal(state: str) -> bool:
    return state in {
        RELEASED,
        RESTORED,
        BLOCKED_INVALID,
        BLOCKED_NO_ROUTE,
        BLOCKED_QOT,
        BLOCKED_SPECTRUM,
    }
