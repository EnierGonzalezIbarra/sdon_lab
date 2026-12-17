#!/usr/bin/env python3
"""lab_adapter.py — Phase 5 thin translation adapter (TASK-A3-002, gate G5).

Bridges the documented controller interface (northbound HTTP, this file) to
ONOS 2.7.0 and the Mininet-Optical emulator, per docs/decisions/ADR-001
(amendment A2) and adapters/onos/README.md.

DEPLOYMENT (one process, inside the emulator container — shared-netns pattern):
  This adapter HOSTS the reference-diamond topology (generated mn artifact,
  single source of truth) + its mnoptical REST server (localhost:8080) + the
  northbound API (127.0.0.1:8090) in ONE process. Why one process: the two
  upstream-broken emulator surfaces (REST /rules -> HTTP 500 TypeError,
  REST /setgain -> dead code; evidence/phase4/COMMANDS.md §7) can ONLY be
  worked around in-process (model.switch_table reads, Amplifier.
  mock_amp_gain_adjust). Everything else goes through the proven REST call
  set via EmulatorClient, so the REST surface stays exercised end to end.

  Started by `scripts/labctl adapter up` (ad-hoc privileged container,
  --network host, host OVS socket; compose.yaml untouched).

NORTHBOUND (the "documented controller interface" G5 tests; loopback-only):
  POST   /api/v1/paths            {"correlation_id","source","destination","slot"}
                                  -> 202 {correlation_id, state} (async)
  GET    /api/v1/paths/<cid>      -> full path record (state machine)
  DELETE /api/v1/paths/<cid>      -> cancel (release + CANCELLED)
  POST   /api/v1/probe            -> Phase 8b experiment surface: A6
                                     probe-icmp-echo-v1 over the in-net probe
                                     hosts (README amendment; not part of the
                                     Phase 7 contract)
  GET    /api/v1/state            -> full dump (paths + emulator + ONOS views)
  GET    /api/v1/events?limit=N   -> audit events (JSON lines)
  POST   /api/v1/faults           {"mode":"none|sb_down|timeout|mid_fail"} TEST-ONLY
  POST   /api/v1/shutdown         -> graceful stop (mn cleanup + event)

STATE MACHINE (substitute for ONOS intents — ADR-001 amendments A1/A4):
  PENDING -> PROVISIONING -> PROVISIONED
                            -> FAILED  (rollback verified, auditable event)
  PROVISIONED --cancel--> CANCELLED (emulator released, record updated)
  ONOS-side state: the 4 diamond ROADM device registrations are pushed into
  ONOS's OWN netcfg "devices" class (typed RestDeviceConfig subjects,
  GET /onos/v1/network/configuration/devices/rest:127.0.0.1:900X), persisted
  in the onos_state volume, re-pushed by the reconciler after ONOS restarts.
  Per-request state lives in the adapter state machine (the documented
  controller-side substitute). No ONOS intents are used: real optical intents
  require devices/links owned by a device driver, and no driver can own the
  emulator's ports at this pin (ADR-001; spike evidence 05-*). Custom netcfg
  subject classes are NOT possible on 2.7.0 via REST (runtime-proven: 404
  "subjectClassKey not found"; classes are registered by OSGi provider
  bundles only — ADR-001 amendment A4).

QoT SEAM (A5): qot_gate() below is the insertion point; Phase 5 default is
passthrough (G6/G7 wire the real gate). The events file is the ledger source;
correlation_id is the ledger key. A5 wraps/extends WITHOUT reworking this code.

AUDIT EVENTS: one JSON object per line (appended + flushed):
  {"ts_utc": "...", "correlation_id": "...", "event": "...", "state": "...", "reason": "..."}

Stdlib only. Runs on python3.12 inside sdon-lab/optical-emulator:local.
"""

import base64
import hashlib
import importlib.util
import json
import os
import signal
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ----------------------------------------------------------------- config ---
EMU_REST = os.environ.get("EMU_REST", "http://127.0.0.1:8080")
NB_BIND = ("127.0.0.1", int(os.environ.get("ADAPTER_NB_PORT", "8090")))
ONOS_BASE = os.environ.get("ONOS_BASE", "http://127.0.0.1:8181")
ONOS_AUTH = os.environ.get("ONOS_AUTH", "onos:rocks")  # documented PUBLIC default
TOPO_ARTIFACT = os.environ.get(
    "TOPO_ARTIFACT", "/lab/topology/generated/mininet-optical/reference-diamond-mn.py"
)
INVENTORY = os.environ.get(
    "INVENTORY", "/lab/topology/generated/onos/reference-diamond-inventory.json"
)
EVENTS_FILE = os.environ.get("ADAPTER_EVENTS", "/lab/runtime/events.jsonl")
REGISTER_DEVICES = os.environ.get("ADAPTER_REGISTER_DEVICES", "1") == "1"

EMU_CALL_TIMEOUT = float(os.environ.get("EMU_CALL_TIMEOUT", "10"))
PROVISION_DEADLINE_S = float(os.environ.get("PROVISION_DEADLINE_S", "120"))
VERIFY_WAIT_S = float(os.environ.get("VERIFY_WAIT_S", "30"))
OSNR_POLL_S = float(os.environ.get("OSNR_POLL_S", "2"))
ONOS_POLL_S = float(os.environ.get("ONOS_POLL_S", "5"))

LAB_APPS = [  # installed by `labctl up` ensure_oars (A3 semantics); we verify only
    "org.onosproject.drivers.opticalemulator.roadm",
    "org.onosproject.emulatorConfig.app",
]
LAB_APP_OARS = {
    "org.onosproject.drivers.opticalemulator.roadm": "opticalemulator-roadm",
    "org.onosproject.emulatorConfig.app": "emulatorConfig-app-1.0-SNAPSHOT",
}
NETCFG_DEVICES_CLASS = "devices"  # ONOS netcfg class (registered; typed subjects)
DEVICE_REG_BASE_PORT = 9001  # rest:127.0.0.1:<port> subjects for the 4 ROADMs

# Blackhole address for the fault-injection timeout mode: RFC5737 TEST-NET-1,
# guaranteed non-routable -> a REAL socket timeout, not a simulated sleep.
FAULT_BLACKHOLE = "http://192.0.2.1:8080"
FAULT_REFUSED = "http://127.0.0.1:9"  # port 9 (discard), nothing listens

# ------------------------------------------------------------- route table ---
# Canonical diamond routes (port numbers from the committed inventory; A2's
# Phase 4 lightpath pattern). Terminal tx/rx: ethPort=1, wdmPort=2 (inventory
# terminal wdm_port). Phase 8b (TASK-A5-002, G8 failover): the R3 alternate
# direction is ADDED — it exists so the restoration sequence can re-route an
# ACTIVE service when a span on the canonical path is cut. Single-lightpath
# semantics are unchanged: at most one provisioned path at a time, and the
# mirror-sweep after any release/cancel is proven for ONE lightpath only
# (brief risks; the orchestrator serializes all adapter operations).
TERM_ETH, TERM_WDM = 1, 2
ROUTES = {
    ("T-R1", "T-R4"): {
        "roadms": [("R1", 3, 1), ("R2", 1, 2), ("R4", 1, 3)],  # (node, in, out)
    },
    ("T-R4", "T-R1"): {
        "roadms": [("R4", 3, 1), ("R2", 2, 1), ("R1", 1, 3)],
    },
    # Phase 8b failover alternate (forward direction shown; the reverse
    # direction is its exact mirror). Spans: L-R1-R3 -> L-R3-R4.
    ("T-R1", "T-R4", "via-r3"): {
        "roadms": [("R1", 3, 2), ("R3", 1, 2), ("R4", 2, 3)],
    },
    ("T-R4", "T-R1", "via-r3"): {
        "roadms": [("R4", 3, 2), ("R3", 2, 1), ("R1", 2, 3)],
    },
}

# ------------------------------------------------- upstream bug workarounds ---
# (mnoptical@7ba048f; evidence/phase4/COMMANDS.md §7 — encoded, not rediscovered)
#
# 1. REST /rules?node=X -> HTTP 500 (restRulesHandler TypeError, dataplane.py:503:
#    unpacks switch_table keys wrong). Workaround: read model.switch_table
#    IN-PROCESS (rules_snapshot below).
# 2. REST /setgain + OpticalNet.setgainCmd are DEAD CODE (unguarded
#    phyLink.boost_amp.name + calls to functions that do not exist). Workaround:
#    Amplifier.mock_amp_gain_adjust() in-process + terminal turn_on() to
#    re-propagate (set_gain below).
# 3. ROADM.connect() ALWAYS installs a MIRROR rule for bidirectional interfaces,
#    and delete_switch_rule() refuses to delete a rule whose in_port carries no
#    live signal -> mirror entries orphan after any remove. Workaround: sweep
#    switch_table + bookkeeping maps after removals (release below), dest->source
#    removal order (A2 all4/all5 evidence).
# 4. Amplifier names get direction prefixes: topology amp "A-R1-R2" is live as
#    "R1-R2-A-R1-R2" (f"{end1}-{end2}-{amp_name}"). Mapping derived from the
#    generated artifact's embedded EXPECTED graph at startup (amp_name_map),
#    so set_gain accepts either form.
AMP_NAME_PATTERN = "{end1}-{end2}-{amp}"  # live name = endpoints + topology name


class EmulatorError(Exception):
    pass


class EmulatorClient:
    """Egress side: Mininet-Optical REST (the proven call set) + the two
    in-process workarounds. Fault injection rewires the base URL to real
    failure modes (connection-refused port / RFC5737 blackhole) — no simulated
    sleeps; timeouts are genuine socket timeouts bounded by EMU_CALL_TIMEOUT."""

    def __init__(self, base_url=EMU_REST):
        self.base_url = base_url
        self.fault_mode = "none"
        self._lock = threading.Lock()

    # -- fault injection (TEST-ONLY surface; documented in README) ----------
    def set_fault(self, mode):
        with self._lock:
            self.fault_mode = mode
            if mode == "sb_down":
                self.base_url = FAULT_REFUSED
            elif mode == "timeout":
                self.base_url = FAULT_BLACKHOLE
            else:
                self.base_url = EMU_REST

    def _url(self, path):
        return self.base_url + path

    def get(self, path, timeout=EMU_CALL_TIMEOUT):
        """GET the emulator REST; returns parsed JSON or raises EmulatorError.
        Genuine socket timeouts/refusals surface here (fault modes rely on it)."""
        url = self._url(path)
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                body = resp.read().decode()
        except urllib.error.HTTPError as e:
            # Upstream-broken endpoints answer with real error codes:
            # /rules -> 500 (bug 1); terminal /rules -> 404. Encoded, not fatal.
            raise EmulatorError(f"HTTP {e.code} for {path}: {e.read().decode()[:200]}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise EmulatorError(f"unreachable {url}: {e}")
        try:
            return json.loads(body)
        except json.JSONDecodeError:
            return body

    # -- proven REST call set (spike TASK-A3-001 evidence 05-*) -------------
    def nodes(self):
        return self.get("/nodes")

    def links(self):
        return self.get("/links")

    def ports(self, node):
        return self.get(f"/ports?node={node}")

    def terminal_connect(self, node, eth_port, wdm_port, channel, power=None):
        q = (
            f"/connect?node={node}&ethPort={eth_port}&wdmPort={wdm_port}"
            f"&channel={channel}"
        )
        if power is not None:
            q += f"&power={power}"
        self.get(q)

    def roadm_connect(self, node, port1, port2, channel, action="install"):
        q = f"/connect?node={node}&port1={port1}&port2={port2}&channels={channel}"
        if action != "install":
            q += f"&action={action}"
        self.get(q)

    def turn_on(self, node):
        self.get(f"/turn_on?node={node}")

    def reset(self, node):
        self.get(f"/reset?node={node}")

    def monitor(self, name):
        return self.get(f"/monitor?monitor={name}")

    def monitors(self):
        return self.get("/monitors")

    def rules_rest(self, node):
        """REST /rules — EXPECTED to fail (upstream bug 1: HTTP 500). Kept to
        document/verify the bug at runtime; callers use rules_snapshot()
        (in-process) instead."""
        return self.get(f"/rules?node={node}")


# ------------------------------------------------------------- the adapter ---
class Adapter:
    def __init__(self):
        self.net = None
        self.rest = None
        self.emu = EmulatorClient()
        self.paths = {}  # cid -> record
        self.lock = threading.Lock()
        self.events = []
        self.onos_up = None  # None=unknown, True/False after first probe
        self.onos_devices = []
        self.last_reconcile = None
        self.inventory = None
        self.inv_sha = None
        self.amp_name_map = {}  # live amp name -> logical name (bug 4)
        self._stop = threading.Event()
        self._stop_lock = threading.Lock()
        self._stopped = False

    # ---------------------------------------------------------- lifecycle --
    def start(self):
        os.environ.setdefault("SHELL", "/bin/bash")  # mn requirement (A3)
        self._load_inventory()
        mod = self._load_artifact()
        from mnoptical.dataplane import OpticalNet as Mininet

        self.net = Mininet(topo=mod.DiamondTopo(), controller=None)
        self.net.start()
        from mnoptical.rest import RestServer

        self.rest = RestServer(self.net)
        self.rest.start()
        self._build_amp_name_map(mod)
        self.emit(
            "ADAPTER_START",
            "-",
            "INFO",
            f"topology up; REST {EMU_REST}; northbound {NB_BIND[0]}:{NB_BIND[1]}",
        )
        threading.Thread(target=self._onos_loop, daemon=True, name="onos-sync").start()
        if REGISTER_DEVICES:
            threading.Thread(
                target=self._device_registration, daemon=True, name="device-reg"
            ).start()

    def stop(self, reason="shutdown"):
        with self._stop_lock:
            first = not self._stopped
            self._stopped = True
        if not first:
            # Another stop is in progress (or finished): wait (bounded) so the
            # process never exits mid-cleanup — that orphans OVS bridges.
            deadline = time.time() + 40
            while not self._stop.is_set() and time.time() < deadline:
                time.sleep(0.2)
            return
        self.emit("ADAPTER_STOP", "-", "INFO", reason)
        for fn in (
            lambda: self.rest and self.rest.stop(),
            lambda: self.net and self.net.stop(),
        ):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                print(f"stop: {e}", flush=True)
        self._stop.set()

    def _load_inventory(self):
        with open(INVENTORY, "rb") as f:
            raw = f.read()
        self.inventory = json.loads(raw)
        self.inv_sha = hashlib.sha256(raw).hexdigest()

    def _load_artifact(self):
        spec = importlib.util.spec_from_file_location(
            "phase5_mn_artifact", TOPO_ARTIFACT
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)  # module-level only; main() is guarded
        return mod

    def _build_amp_name_map(self, mod):
        """Bug 4 workaround: live amplifier names carry direction prefixes
        (A-R1-R2 -> R1-R2-A-R1-R2). Map BOTH forms -> canonical topology name,
        derived from the generated artifact (single source of truth)."""
        exp = getattr(mod, "EXPECTED", None)
        if not exp:
            return
        for l in exp.get("links", []):
            (en1, _p1), (en2, _p2) = l["endpoints"]
            amp = l.get("amplifier") or {}
            logical = amp.get("name")
            if not logical:
                continue
            live = AMP_NAME_PATTERN.format(end1=en1, end2=en2, amp=logical)
            self.amp_name_map[live] = logical
            self.amp_name_map[logical] = logical

    # -------------------------------------------------------------- events --
    def emit(self, event, cid, state, reason):
        rec = {
            "ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "correlation_id": cid,
            "event": event,
            "state": state,
            "reason": reason,
        }
        line = json.dumps(rec, separators=(",", ":"))
        self.events.append(rec)
        print(f"EVENT {line}", flush=True)
        try:
            os.makedirs(os.path.dirname(EVENTS_FILE), exist_ok=True)
            with open(EVENTS_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
                f.flush()
        except OSError as e:  # events must never kill provisioning
            print(f"event write failed: {e}", flush=True)

    # ------------------------------------------------- in-process workarounds
    def rules_snapshot(self):
        """Bug 1 workaround: ROADM rule state read from model.switch_table
        (REST /rules is upstream-broken, HTTP 500). Same code path A2 used."""
        out = {}
        for name in ("R1", "R2", "R3", "R4"):
            node = self.net[name]
            try:
                out[name] = {
                    str(k): str(v) for k, v in sorted(node.model.switch_table.items())
                }
            except Exception as e:  # noqa: BLE001
                out[name] = f"ERROR {e}"
        return out

    def sweep_mirror_rules(self, nodes, channel):
        """Bug 3 workaround: ROADM.connect() orphans MIRROR rules that
        delete_switch_rule() refuses to remove (in_port carries no live
        signal). Sweep switch_table + bookkeeping maps directly (A2 all5).
        Single-lightpath safe (brief risks)."""
        swept = {}
        for name in nodes:
            model = self.net[name].model
            keys = [k for k in list(model.switch_table) if k[1] == channel]
            for key in keys:
                src = model.rule_id_to_node_in.pop(key, None)
                if src is not None:
                    model.node_to_rule_id_in[src] = [
                        t for t in model.node_to_rule_id_in.get(src, []) if t != key
                    ]
                del model.switch_table[key]
            swept[name] = keys
        return swept

    def set_gain(self, amp_name, gain_db):
        """Bug 2 workaround: REST /setgain is dead code upstream. In-process:
        Amplifier.mock_amp_gain_adjust() (read live by output_amplified_power)
        + terminal turn_on() to re-propagate (A2 set_span_gain pattern).
        Accepts logical OR prefixed names (bug 4 mapping)."""
        from mnoptical.dataplane import OpticalLink

        canonical = self.amp_name_map.get(amp_name)
        if canonical is None:
            raise EmulatorError(
                f"unknown amplifier {amp_name!r} (known: {sorted(self.amp_name_map)})"
            )
        found = False
        for link in self.net.links:
            if not isinstance(link, OpticalLink):
                continue
            for phy in (link.phyLink1, getattr(link, "phyLink2", None)):
                if phy is None:
                    continue
                for _span, spanamp in phy.spans:
                    if (
                        spanamp
                        and self.amp_name_map.get(spanamp.name, spanamp.name)
                        == canonical
                    ):
                        spanamp.mock_amp_gain_adjust(gain_db)
                        found = True
        if not found:
            raise EmulatorError(f"amplifier {canonical!r} not found on any span")
        for node in self.net.values():
            if type(node).__name__ == "Terminal":
                try:
                    node.turn_on()
                except Exception:  # noqa: BLE001
                    pass
        return {
            "amplifier_requested": amp_name,
            "amplifier_canonical": canonical,
            "gain_db": gain_db,
        }

    # ------------------------------------------------------------ ONOS sync --
    def _onos_req(self, method, path, body=None, timeout=10):
        url = ONOS_BASE + path
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        if data is not None:
            # ONOS 2.7 Jersey rejects bodyless GET/DELETE carrying a
            # Content-Type header with HTTP 415 — only set it for writes.
            req.add_header("Content-Type", "application/json")
        tok = base64.b64encode(ONOS_AUTH.encode()).decode()
        req.add_header("Authorization", f"Basic {tok}")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode()
            return resp.status, (json.loads(raw) if raw.strip() else None)

    def onos_probe(self):
        try:
            self._onos_req("GET", "/onos/v1/applications", timeout=5)
            return True
        except Exception:  # noqa: BLE001
            return False

    def push_device_configs(self):
        """(Re-)push the 4 ROADM device registrations into ONOS's netcfg
        "devices" class — typed RestDeviceConfig subjects (the shape the spike
        proved readable/deletable). Idempotent: POST overwrites an existing
        subject. This is the adapter's ONOS-native persistent state: it lives
        in the onos_state volume, survives ONOS restarts, and is queryable via
        ONOS's OWN REST (GET /onos/v1/network/configuration/devices/<subject>).
        Returns {"pushed": [...], "errors": [...]}."""
        pushed, errors = [], []
        for i, dev in enumerate(
            d for d in self.inventory["devices"] if d["onos_device_type"] == "ROADM"
        ):
            subject = f"rest:127.0.0.1:{DEVICE_REG_BASE_PORT + i}"
            body = {
                "rest": {
                    "ip": "127.0.0.1",
                    "port": DEVICE_REG_BASE_PORT + i,
                    "username": "",
                    "password": "",
                    "protocol": "http",
                    "testUrl": f"{EMU_REST}/nodes",
                },
                "basic": {"driver": "opticalemulator-roadm-rest"},
            }
            try:
                self._onos_req(
                    "POST",
                    f"/onos/v1/network/configuration/{NETCFG_DEVICES_CLASS}/{subject}",
                    body,
                )
                pushed.append(subject)
            except Exception as e:  # noqa: BLE001
                errors.append(f"{subject}: {e}")
        return {"pushed": pushed, "errors": errors}

    def verify_device_registration(self):
        """ONOS-side state check for a completed request: ONOS reachable AND
        every registered ROADM subject present in the netcfg devices class.
        Never assumed from a write alone — read back via ONOS REST."""
        if not self.onos_up and not self.onos_probe():
            return False, {"onos": "unreachable"}
        try:
            _status, got = self._onos_req(
                "GET",
                f"/onos/v1/network/configuration/{NETCFG_DEVICES_CLASS}",
                timeout=5,
            )
        except EmulatorError as e:
            return False, {"onos": f"devices class unreadable: {e}"}
        present = got if isinstance(got, dict) else {}
        expected = [f"rest:127.0.0.1:{DEVICE_REG_BASE_PORT + i}" for i in range(4)]
        missing = [s for s in expected if s not in present]
        return (not missing), {"present": sorted(present), "missing": missing}

    def _onos_loop(self):
        """ONOS availability watcher + reconciler (runbook §9 semantics:
        idempotent re-sync; never trust persisted state across restarts)."""
        while not self._stop.is_set():
            up = self.onos_probe()
            if self.onos_up is False and up:
                self.emit("ONOS_RECOVERED", "-", "INFO", "ONOS REST reachable again")
                self.reconcile("recovered")
            elif self.onos_up is True and not up:
                self.emit("ONOS_DOWN", "-", "INFO", "ONOS REST unreachable")
            self.onos_up = up
            self._stop.wait(ONOS_POLL_S)

    def reconcile(self, trigger):
        """Re-push the device registrations (idempotent) after ONOS recovery
        or on demand. Per-request records live in the adapter (never in ONOS),
        so there is nothing else to re-sync — the emulator path is untouched
        by ONOS lifecycle (verified by the suite's restart scenario)."""
        summary = self.push_device_configs()
        self.last_reconcile = {
            "ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "trigger": trigger,
            "device_configs": summary,
        }
        self.emit(
            "ONOS_RECONCILED", "-", "INFO", f"trigger={trigger} {json.dumps(summary)}"
        )

    def _device_registration(self):
        """EXPERIMENT (documented, result recorded either way): register the 4
        diamond ROADMs via restsb netcfg with driver opticalemulator-roadm-rest
        and testUrl -> emulator REST. The spike proved the stub driver yields 6
        hardcoded ODU4 ports (NOT the emulator's ports) — the port model in the
        committed inventory is the reference for later phases. This registers
        the devices so ONOS-side device state EXISTS and is queryable."""
        summary = self.push_device_configs()
        self.emit("DEVICE_CONFIGS_PUSHED", "-", "INFO", json.dumps(summary))
        roadms = [
            d for d in self.inventory["devices"] if d["onos_device_type"] == "ROADM"
        ]
        # Bounded observation: do the devices come ONLINE?
        deadline = time.time() + 60
        while time.time() < deadline and not self._stop.is_set():
            try:
                _s, got = self._onos_req("GET", "/onos/v1/devices", timeout=5)
                devs = (got or {}).get("devices", [])
                self.onos_devices = [
                    {
                        "id": d.get("id"),
                        "state": d.get("state"),
                        "ports": len(d.get("ports") or []),
                    }
                    for d in devs
                ]
                if len(devs) >= len(roadms):
                    break
            except Exception:  # noqa: BLE001
                pass
            self._stop.wait(5)
        self.emit(
            "DEVICE_OBSERVATION",
            "-",
            "INFO",
            f"ONOS devices online: {json.dumps(self.onos_devices)} "
            f"(stub driver port model; inventory = real port reference)",
        )

    # -------------------------------------------------------- provisioning --
    def qot_gate(self, request):
        """A5 SEAM — QoT gating insertion point (Phase 5 default: passthrough;
        G6/G7 wire the real gate; A5 may also wrap the northbound endpoint with
        admission + ledger, keyed by correlation_id, without reworking this
        code). Contract: {'decision': 'PASS'|'FAIL', 'reason': str}."""
        return {
            "decision": "PASS",
            "reason": "qot-gate passthrough (Phase 5; QoT is Phase 6/G6)",
        }

    def _freq_for_slot(self, slot):
        freqs = self.inventory["spectrum_constraints"]["allowed_center_frequencies_hz"]
        if not (1 <= slot <= len(freqs)):
            return None
        return freqs[slot - 1]

    def _route_for(self, rec):
        """Resolve a stored path record to its route definition (Phase 8b:
        records may carry a route_variant suffix)."""
        v = rec.get("route_variant") or ""
        key = (
            (rec["source"], rec["destination"], v)
            if v
            else (
                rec["source"],
                rec["destination"],
            )
        )
        return ROUTES[key]

    def submit_path(self, cid, source, destination, slot, route=None):
        """Northbound entry: validate, dedupe (idempotent re-submission),
        queue the worker. Returns (http_status, payload).

        ``route`` (optional, Phase 8b): route-variant suffix, e.g. "via-r3"
        for the R3 alternate. None/omitted = canonical route (backward
        compatible; Phase 7 callers unchanged)."""
        if not cid or not isinstance(cid, str):
            return 400, {"error": "correlation_id required (non-empty string)"}
        rkey = (source, destination, route) if route else (source, destination)
        route_def = ROUTES.get(rkey)
        if route_def is None:
            return 400, {
                "error": f"no route for {source}->{destination}"
                + (f" variant {route!r}" if route else "")
                + f" (known: {sorted(ROUTES)})"
            }
        freq = self._freq_for_slot(slot)
        if freq is None:
            return 400, {
                "error": f"slot {slot} out of range 1.."
                f"{len(self.inventory['spectrum_constraints']['allowed_center_frequencies_hz'])}"
            }
        with self.lock:
            existing = self.paths.get(cid)
            if existing:
                same = (
                    existing["source"] == source
                    and existing["destination"] == destination
                    and existing["slot"] == slot
                    and (existing.get("route_variant") or "") == (route or "")
                )
                if same:
                    # Idempotent re-submission: return the record, no duplicate state.
                    self.emit(
                        "PATH_DUPLICATE_IGNORED",
                        cid,
                        existing["state"],
                        "identical request re-submitted; state untouched",
                    )
                    return 200, {"duplicate": True, "record": existing}
                return 409, {
                    "error": f"correlation_id {cid} exists with different "
                    "parameters; use a new id"
                }
            rec = {
                "correlation_id": cid,
                "source": source,
                "destination": destination,
                "slot": slot,
                "channel": slot,
                "freq_hz": freq,
                "route_variant": route or "",
                "route": route_def["roadms"],
                "state": "PENDING",
                "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "updated_utc": None,
                "reason": "",
                "onos_sync": "PENDING",
                "verify": {},
                "cancel_requested": False,
            }
            self.paths[cid] = rec
        self.emit(
            "PATH_ACCEPTED",
            cid,
            "PENDING",
            f"{source}->{destination} slot={slot} ({freq} Hz)",
        )
        threading.Thread(
            target=self._provision_worker, args=(cid,), daemon=True, name=f"prov-{cid}"
        ).start()
        return 202, {"correlation_id": cid, "state": "PENDING"}

    def _set_state(self, cid, state, reason="", **extra):
        rec = self.paths[cid]
        rec["state"] = state
        rec["reason"] = reason
        rec["updated_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        rec.update(extra)
        self.emit(f"PATH_{state}", cid, state, reason)

    def _provision_worker(self, cid):
        rec = self.paths[cid]
        route = self._route_for(rec)
        channel = rec["channel"]
        deadline = time.time() + PROVISION_DEADLINE_S

        gate = self.qot_gate(rec)
        if gate.get("decision") != "PASS":
            self._set_state(cid, "FAILED", f"qot gate: {gate.get('reason')}")
            return

        self._set_state(cid, "PROVISIONING", "")
        try:
            self._provision_emulator(cid, rec, route, channel, deadline)
        except EmulatorError as e:
            self.emit("PROVISION_FAILED", cid, rec["state"], str(e))
            self._rollback(cid, rec, route, channel, reason=str(e))
            if rec.get("cancel_requested"):
                self._set_state(
                    cid, "CANCELLED", "cancelled during provisioning (rolled back)"
                )
            return
        except Exception as e:  # noqa: BLE001 — unexpected: never leave partial state
            self.emit("PROVISION_ERROR", cid, rec["state"], repr(e))
            self._rollback(cid, rec, route, channel, reason=repr(e))
            if rec.get("cancel_requested"):
                self._set_state(
                    cid, "CANCELLED", "cancelled during provisioning (rolled back)"
                )
            return

        # Emulator verification (never trust HTTP 200 alone):
        ok, detail = self._verify_emulator(cid, rec, channel, deadline)
        rec["verify"] = detail
        if not ok:
            self._rollback(
                cid, rec, route, channel, reason=f"verification failed: {detail}"
            )
            return
        if rec.get("cancel_requested"):
            self._rollback(
                cid, rec, route, channel, reason="cancelled during provisioning"
            )
            return

        # ONOS-side state: verify the adapter's ONOS-native footprint (device
        # registrations in ONOS's netcfg devices class) is present — read back
        # via ONOS REST, never assumed.
        ok_onos, detail = self.verify_device_registration()
        rec["onos_sync"] = "OK" if ok_onos else "DEFERRED"
        self.emit(
            "ONOS_SYNC_OK" if ok_onos else "ONOS_SYNC_DEFERRED",
            cid,
            rec["state"],
            json.dumps(detail, default=str),
        )
        self._set_state(cid, "PROVISIONED", "emulator + ONOS state verified")

    def _provision_emulator(self, cid, rec, route, channel, deadline):
        emu = self.emu
        src, dst = rec["source"], rec["destination"]
        # Terminal tx (source) + rx (destination), then ROADM cross-connects,
        # then tx on (A2 lightpath_create order — proven Phase 4 pattern).
        emu.terminal_connect(src, TERM_ETH, TERM_WDM, channel, power=0.0)
        self._check_cancel(cid, deadline)
        emu.terminal_connect(dst, TERM_ETH, TERM_WDM, channel)
        self._check_cancel(cid, deadline)
        for node, p_in, p_out in route["roadms"]:
            if emu.fault_mode == "mid_fail":
                # TEST-ONLY: fail AFTER real partial state exists (terminals
                # connected, no ROADM rules yet) to prove rollback of partials.
                raise EmulatorError(
                    "fault injected: mid-provision failure (mode=mid_fail)"
                )
            emu.roadm_connect(node, p_in, p_out, channel)
            self._check_cancel(cid, deadline)
        emu.turn_on(src)
        self._check_cancel(cid, deadline)

    def _check_cancel(self, cid, deadline):
        if time.time() > deadline:
            raise EmulatorError(
                f"provisioning deadline {PROVISION_DEADLINE_S}s exceeded"
            )
        if self.paths[cid].get("cancel_requested"):
            raise EmulatorError("cancelled by request")

    def _verify_emulator(self, cid, rec, channel, deadline):
        """Emulator-level verification: (a) receiver monitor shows the signal
        (REST /monitor), (b) ROADM rules present (in-process switch_table —
        REST /rules is upstream-broken). Both must pass."""
        mon_name = f"{rec['destination']}-monitor"
        detail = {
            "monitor": mon_name,
            "signal": None,
            "rules": None,
            "rules_source": "model.switch_table (REST /rules 500 workaround)",
        }
        while time.time() < deadline:
            try:
                mon = self.emu.monitor(mon_name)
            except EmulatorError as e:
                detail["monitor_error"] = str(e)
                mon = None
            if mon:
                osnr = mon.get("osnr") if isinstance(mon, dict) else None
                if osnr:
                    detail["signal"] = mon
                    break
            self._stop.wait(OSNR_POLL_S)
        rules = self.rules_snapshot()
        route = self._route_for(rec)
        detail["rules"] = {n: rules.get(n) for n, _i, _o in route["roadms"]}
        signal_ok = bool(detail["signal"])
        rules_ok = all(detail["rules"].get(n) for n, _i, _o in route["roadms"])
        return (signal_ok and rules_ok), detail

    def _rollback(self, cid, rec, route, channel, reason):
        """Clean rollback: remove ROADM rules dest->source (upstream ordering
        quirk), sweep orphaned mirror rules, reset both terminals. Every step
        best-effort + recorded; result emitted as ROLLBACK_DONE."""
        steps = {}
        for node, p_in, p_out in reversed(route["roadms"]):
            try:
                self.emu.roadm_connect(node, p_in, p_out, channel, action="remove")
                steps[f"remove:{node}"] = "ok"
            except Exception as e:  # noqa: BLE001
                steps[f"remove:{node}"] = f"failed: {e}"
        try:
            steps["mirror_sweep"] = self.sweep_mirror_rules(
                [n for n, _i, _o in route["roadms"]], channel
            )
        except Exception as e:  # noqa: BLE001
            steps["mirror_sweep"] = f"failed: {e}"
        for node in (rec["source"], rec["destination"]):
            try:
                self.emu.reset(node)
                steps[f"reset:{node}"] = "ok"
            except Exception as e:  # noqa: BLE001
                steps[f"reset:{node}"] = f"failed: {e}"
        # ONOS-side: device registrations are inventory-level state, unaffected
        # by a failed path request (no per-request state exists inside ONOS).
        steps["onos_state"] = "device registrations unaffected (inventory-level)"
        self._set_state(cid, "FAILED", reason, rollback=steps)
        self.emit("ROLLBACK_DONE", cid, "FAILED", json.dumps(steps, default=str))

    def cancel_path(self, cid):
        rec = self.paths.get(cid)
        if rec is None:
            return 404, {"error": f"unknown correlation_id {cid}"}
        if rec["state"] in ("PENDING", "PROVISIONING"):
            rec["cancel_requested"] = True
            self.emit(
                "PATH_CANCEL_REQUESTED",
                cid,
                rec["state"],
                "in-flight; worker will roll back",
            )
            return 202, {
                "correlation_id": cid,
                "state": rec["state"],
                "cancel_requested": True,
            }
        if rec["state"] == "PROVISIONED":
            route = self._route_for(rec)
            self._rollback(
                cid, rec, route, rec["channel"], reason="cancelled by request"
            )
            self._set_state(
                cid, "CANCELLED", "released (emulator); state is adapter-side"
            )
            return 200, {"correlation_id": cid, "state": "CANCELLED"}
        return 200, {
            "correlation_id": cid,
            "state": rec["state"],
            "note": "terminal state; nothing to cancel",
        }

    def probe(self, params):
        """Phase 8b failover verification (TASK-A5-002): run A6's
        probe-icmp-echo-v1 (experiments/interruption_probe.py — docker-cp'd
        to /opt by the phase8b launcher; labctl's plain adapter_up does not
        carry it) against the in-net probe hosts of the phase8b topology
        artifact. Returns probe_net's full result {definition, params,
        measurements, per_probe}. EXPERIMENT surface — the Phase 7
        northbound contract is unchanged; callers that do not use it are
        unaffected. Requires the topology artifact to carry the probe hosts
        (TOPO_ARTIFACT override, orchestrator/experiments/diamond-hosts-mn.py).
        """
        import sys

        if "/opt" not in sys.path:
            sys.path.insert(0, "/opt")
        try:
            import interruption_probe as ip
        except ImportError as e:
            return 503, {
                "error": (
                    "probe module unavailable: launcher must docker cp "
                    f"experiments/interruption_probe.py -> /opt ({e})"
                )
            }
        src = str(params.get("src_host", "H-R1"))
        dst = str(params.get("dst_ip", "10.0.0.4"))
        if self.net.get(src) is None:
            return 400, {
                "error": (
                    f"probe host {src} not in topology (TOPO_ARTIFACT must "
                    "include the phase8b probe hosts)"
                )
            }
        result = ip.probe_net(
            self.net,
            src_host=src,
            dst_ip=dst,
            count=int(params.get("count", 40)),
            interval_s=float(params.get("interval_s", 0.5)),
            timeout_s=float(params.get("timeout_s", 1.0)),
            loss_threshold=int(params.get("loss_threshold", 3)),
        )
        self.emit(
            "PROBE_DONE",
            "-",
            "INFO",
            json.dumps(result["measurements"], default=str),
        )
        return 200, result

    # ------------------------------------------------------------ state dump --
    def state_dump(self):
        emu_state = {"rest_reachable": False}
        try:
            nodes = self.emu.nodes()
            emu_state["rest_reachable"] = True
            emu_state["nodes"] = nodes
            emu_state["links"] = self.emu.links()
        except EmulatorError as e:
            emu_state["error"] = str(e)
        try:
            emu_state["rules"] = self.rules_snapshot()
            emu_state["rules_source"] = (
                "model.switch_table (REST /rules 500 workaround)"
            )
        except Exception as e:  # noqa: BLE001
            emu_state["rules_error"] = str(e)
        try:
            emu_state["monitors"] = self.emu.monitors()
        except EmulatorError as e:
            emu_state["monitors_error"] = str(e)
        onos_state = {
            "reachable": self.onos_up,
            "devices": self.onos_devices,
            "lab_apps_expected": LAB_APPS,
            "last_reconcile": self.last_reconcile,
        }
        try:
            _s, apps = self._onos_req("GET", "/onos/v1/applications", timeout=5)
            onos_state["lab_apps"] = [
                {"name": a.get("name"), "state": a.get("state")}
                for a in (apps or {}).get("applications", [])
                if a.get("name") in LAB_APPS
            ]
            onos_state["reachable"] = True
        except Exception as e:  # noqa: BLE001
            onos_state["apps_error"] = str(e)
        return {
            "ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "adapter": {
                "emu_rest": self.emu.base_url,
                "fault_mode": self.emu.fault_mode,
                "nb": f"{NB_BIND[0]}:{NB_BIND[1]}",
                "inventory_sha256": self.inv_sha,
                "amp_name_map": self.amp_name_map,
            },
            "paths": self.paths,
            "onos": onos_state,
            "emulator": emu_state,
        }


ADAPTER = Adapter()


# ------------------------------------------------------------- northbound ----
class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, indent=2, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n).decode())

    def log_message(self, fmt, *args):  # quiet; events are the audit trail
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        qs = urllib.parse.parse_qs(self.path.split("?")[1]) if "?" in self.path else {}
        try:
            if path == "/api/v1/health":
                self._send(
                    200,
                    {
                        "ok": True,
                        "emulator_rest": ADAPTER.emu.base_url,
                        "onos_reachable": ADAPTER.onos_up,
                    },
                )
            elif path == "/api/v1/state":
                self._send(200, ADAPTER.state_dump())
            elif path == "/api/v1/events":
                limit = int(qs.get("limit", ["50"])[0])
                self._send(200, {"events": ADAPTER.events[-limit:]})
            elif path.startswith("/api/v1/paths/"):
                cid = path.rsplit("/", 1)[1]
                rec = ADAPTER.paths.get(cid)
                self._send(
                    200 if rec else 404,
                    rec or {"error": f"unknown correlation_id {cid}"},
                )
            else:
                self._send(404, {"error": f"no such endpoint {path}"})
        except Exception as e:  # noqa: BLE001
            self._send(500, {"error": repr(e)})

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            body = self._body()
        except json.JSONDecodeError as e:
            self._send(400, {"error": f"invalid JSON: {e}"})
            return
        try:
            if path == "/api/v1/paths":
                code, payload = ADAPTER.submit_path(
                    body.get("correlation_id"),
                    body.get("source"),
                    body.get("destination"),
                    body.get("slot", 1),
                    body.get("route"),
                )
                self._send(code, payload)
            elif path == "/api/v1/probe":
                # Phase 8b experiment surface (failover verification); see
                # README amendment. Not part of the Phase 7 contract.
                code, payload = ADAPTER.probe(body)
                self._send(code, payload)
            elif path == "/api/v1/faults":
                mode = body.get("mode", "none")
                if mode not in ("none", "sb_down", "timeout", "mid_fail"):
                    self._send(400, {"error": f"unknown fault mode {mode}"})
                    return
                ADAPTER.emu.set_fault(mode)
                ADAPTER.emit("FAULT_SET", "-", "INFO", f"fault mode -> {mode}")
                self._send(200, {"fault_mode": mode})
            elif path == "/api/v1/shutdown":
                self._send(200, {"stopping": True})
                threading.Thread(
                    target=ADAPTER.stop, args=("shutdown request",), daemon=True
                ).start()
            else:
                self._send(404, {"error": f"no such endpoint {path}"})
        except Exception as e:  # noqa: BLE001
            self._send(500, {"error": repr(e)})

    def do_DELETE(self):
        path = self.path.split("?")[0]
        if path.startswith("/api/v1/paths/"):
            cid = path.rsplit("/", 1)[1]
            code, payload = ADAPTER.cancel_path(cid)
            self._send(code, payload)
        else:
            self._send(404, {"error": f"no such endpoint {path}"})


def main():
    ADAPTER.start()
    server = ThreadingHTTPServer(NB_BIND, Handler)

    def _sigterm(_signo, _frame):
        # Only end the serve loop; the finally block below runs the ONE
        # synchronous cleanup. A daemon stop-thread here would race the
        # finally's stop() and get killed mid-cleanup (orphan bridges).
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _sigterm)
    signal.signal(signal.SIGINT, _sigterm)
    print(
        f"lab_adapter: northbound on http://{NB_BIND[0]}:{NB_BIND[1]}/api/v1/ "
        f"(emulator REST {ADAPTER.emu.base_url})",
        flush=True,
    )
    try:
        server.serve_forever()
    finally:
        ADAPTER.stop("server loop exited")


if __name__ == "__main__":
    main()
