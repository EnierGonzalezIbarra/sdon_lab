"""Adapter northbound client (adapters/onos/README.md) — the provisioning backend.

Endpoints used (base ``http://127.0.0.1:8090/api/v1``):
    POST   /paths            submit {correlation_id, source, destination, slot}
    GET    /paths/<cid>      the observable per-request state out
    DELETE /paths/<cid>      cancel / release (adapter per-step rollback)
    GET    /state            full dump (paths + emulator rules/monitors + ONOS)
    GET    /events?limit=N   audit trail (cross-referenced by correlation_id)
    GET    /health           liveness
    POST   /faults           TEST-ONLY fault injection (none|timeout|sb_down|mid_fail)

Single-lightpath serialization (ADR-001 Amendment A3; brief): the adapter hosts
ONE lightpath at a time (mirror-rule sweep is only proven safe for a single
lightpath). ``serialized_provisioning()`` is a context manager that holds a
process-wide lock across submit+wait so the orchestrator NEVER has two ONOS
provisioning calls in flight. Contention between concurrent requests is closed
at the SQLite reservation layer BEFORE any call reaches this client (§7.5).

Never-ACTIVE-on-HTTP-200 (plan ownership boundary): ``wait_for_terminal`` waits
for the adapter's OWN terminal state (PROVISIONED/FAILED/CANCELLED), and
``verify_emulator_path`` additionally confirms the emulator footprint via the
/state dump. ACTIVE is only ever set after both.
"""

from __future__ import annotations

import contextlib
import json
import threading
import time
import urllib.error
import urllib.request
from typing import Optional

from . import config


class AdapterError(Exception):
    pass


class AdapterClient:
    def __init__(
        self, base_url: str = config.ADAPTER_NB, timeout: float = config.HTTP_TIMEOUT_S
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        # Process-wide serialization of ONOS provisioning calls (single lightpath).
        self._prov_lock = threading.Lock()

    # -- low-level HTTP ------------------------------------------------------ #

    def _request(
        self,
        method: str,
        path: str,
        body: Optional[dict] = None,
        timeout: Optional[float] = None,
    ) -> tuple[int, dict]:
        url = self.base_url + path
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(
                req, timeout=timeout if timeout is not None else self.timeout
            ) as resp:
                payload = json.loads(resp.read().decode() or "{}")
                return resp.status, payload
        except urllib.error.HTTPError as e:
            raw = e.read().decode(errors="replace")
            try:
                payload = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                payload = {"error": raw[:300]}
            return e.code, payload
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise AdapterError(f"adapter unreachable ({method} {url}): {e}") from e

    def _get(self, path: str) -> dict:
        code, payload = self._request("GET", path)
        if code != 200:
            raise AdapterError(f"GET {path} -> HTTP {code}: {payload}")
        return payload

    # -- health / state ------------------------------------------------------ #

    def health(self) -> dict:
        return self._get("/health")

    def state(self) -> dict:
        return self._get("/state")

    def events(self, limit: int = 200) -> list[dict]:
        return self._get(f"/events?limit={limit}").get("events", [])

    # -- fault injection (TEST-ONLY surface) --------------------------------- #

    def set_fault(self, mode: str) -> dict:
        code, payload = self._request("POST", "/faults", {"mode": mode})
        if code != 200:
            raise AdapterError(f"POST /faults mode={mode} -> HTTP {code}: {payload}")
        return payload

    # -- path lifecycle ------------------------------------------------------ #

    def submit_path(
        self,
        cid: str,
        source: str,
        destination: str,
        slot: int,
        route: Optional[str] = None,
    ) -> tuple[int, dict]:
        """POST /paths. Returns (http_status, payload): 202 accepted, 200
        duplicate, 409 cid-conflict, 400 invalid (validated at the boundary).

        ``route`` (Phase 8b): optional route-variant suffix ("via-r3");
        omitted = canonical route (Phase 7 payload unchanged)."""
        body = {
            "correlation_id": cid,
            "source": source,
            "destination": destination,
            "slot": slot,
        }
        if route:
            body["route"] = route
        return self._request("POST", "/paths", body)

    def probe(
        self,
        count: int = 40,
        interval_s: float = 0.5,
        src_host: str = "H-R1",
        dst_ip: str = "10.0.0.4",
        timeout_s: float = 1.0,
        loss_threshold: int = 3,
    ) -> dict:
        """POST /api/v1/probe (Phase 8b experiment surface). The probe blocks
        for ~count*interval_s; the HTTP timeout is derived from the window."""
        body = {
            "count": count,
            "interval_s": interval_s,
            "src_host": src_host,
            "dst_ip": dst_ip,
            "timeout_s": timeout_s,
            "loss_threshold": loss_threshold,
        }
        code, payload = self._request(
            "POST", "/probe", body, timeout=count * interval_s + 30.0
        )
        if code != 200:
            raise AdapterError(f"probe -> HTTP {code}: {payload}")
        return payload

    def get_path(self, cid: str) -> Optional[dict]:
        code, payload = self._request("GET", f"/paths/{cid}")
        if code == 404:
            return None
        if code != 200:
            raise AdapterError(f"GET /paths/{cid} -> HTTP {code}: {payload}")
        return payload

    def cancel_path(self, cid: str) -> tuple[int, dict]:
        return self._request("DELETE", f"/paths/{cid}")

    def wait_for_terminal(
        self,
        cid: str,
        timeout: float = config.PROVISION_WAIT_TIMEOUT_S,
        poll: float = config.PROVISION_POLL_S,
    ) -> dict:
        """Bounded wait on GET /paths/<cid> until a terminal state
        (PROVISIONED/FAILED/CANCELLED). Returns the record; raises AdapterError
        on timeout. NEVER treats the POST's 202 as success."""
        deadline = time.monotonic() + timeout
        last: Optional[dict] = None
        while time.monotonic() < deadline:
            rec = self.get_path(cid)
            if rec is not None:
                last = rec
                state = rec.get("state")
                if state in ("PROVISIONED", "FAILED", "CANCELLED"):
                    return rec
            time.sleep(poll)
        raise AdapterError(
            f"no terminal state for {cid} within {timeout}s (last: {last.get('state') if last else 'none'})"
        )

    @contextlib.contextmanager
    def serialized_provisioning(self):
        """Hold the single-lightpath lock across a submit+wait sequence."""
        with self._prov_lock:
            yield

    # -- emulator verification (never HTTP-200-alone) ------------------------ #

    def verify_emulator_path(
        self, record: dict, state_dump: Optional[dict] = None
    ) -> tuple[bool, str]:
        """(ok, reason). Confirm the optical footprint in the emulator via the
        adapter's own verification detail AND an independent /state rules check.

        The adapter reaches PROVISIONED only after (a) the destination receiver
        monitor shows the signal and (b) the ROADM cross-connect rules are
        present. We re-assert both here from the /state dump so ACTIVE is never
        set on an HTTP 200 alone.
        """
        verify = record.get("verify") or {}
        signal = verify.get("signal")
        if not signal:
            return (
                False,
                "adapter verify.signal absent (destination monitor shows no signal)",
            )
        route = record.get("route") or []
        roadm_nodes = [
            entry[0] for entry in route if isinstance(entry, (list, tuple)) and entry
        ]
        if state_dump is None:
            state_dump = self.state()
        rules = (state_dump.get("emulator") or {}).get("rules") or {}
        missing = [n for n in roadm_nodes if not rules.get(n)]
        if missing:
            return False, f"emulator ROADM rules missing for {missing}"
        return True, f"emulator verified (signal + rules on {roadm_nodes})"

    def emulator_rules(self) -> dict:
        """The ROADM switch_table snapshot (for rollback baseline diffs)."""
        return (self.state().get("emulator") or {}).get("rules") or {}
