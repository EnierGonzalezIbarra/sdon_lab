# `adapters/onos/` — Mininet-Optical ↔ ONOS 2.7.0 translation adapter (sketch)

Status: **design sketch from spike TASK-A3-001** — not implemented. Rationale and
evidence: `docs/decisions/ADR-001-onos-version.md`,
`evidence/spikes/onos-mininet-optical/COMMANDS.md` (§7).

## Why an adapter exists (one paragraph)

ONOS 2.7.0's restsb provider cannot poll Mininet-Optical: restsb connection-tests each
configured device at its configured `ip:port` and expects RESTCONF/SSE-style endpoints,
while the emulator speaks its own REST dialect on `localhost:8080` only. Demonstrated
result: `oe-config demo-topo` registrations stay in netcfg but produce **0 devices**
(`Connection refused` in `RestDeviceProvider.testDeviceConnection`; see evidence
`05-onos-emulator-integration/`). Meanwhile the emulator's REST API is fully functional
(proven by `oe-config show-nodes/show-links/show-ports` reads and by
`examples/simplelink.py test`). The minimal bridge is therefore a two-way translator.

## Interface sketch

```python
# adapters/onos/optical_emulator_adapter.py  (Phase 5 target)

class EmulatorClient:
    """Egress side: talks Mininet-Optical REST. Same call set oe-config already
    proves works (evidence 05-onos-emulator-integration/oe-config-*.txt)."""
    def __init__(self, base_url: str):          # e.g. http://127.0.0.1:8080
        ...                                     # NEVER hard-coded; config-driven
    def nodes(self) -> dict[str, str]: ...                    # GET /nodes
    def links(self) -> list[dict]: ...                        # GET /links
    def ports(self, node: str) -> dict: ...                   # GET /ports?node=
    def connect(self, node, port1, port2, channels,
                action: str = "add") -> None: ...             # GET /connect?...
    def set_gain(self, amplifier: str, gain_db: float) -> None: ...  # GET /setgain?
    def monitor(self, monitor: str) -> dict: ...              # GET /monitor?monitor=
    def turn_on(self, node: str) -> None: ...                 # GET /turn_on?node=
    def reset(self, node: str | None = None) -> None: ...     # GET /reset?node=

class OnosSync:
    """Ingress side: keeps ONOS topology in sync with the emulator.
    Maps emulator nodes/links onto ONOS device/link objects. Two viable
    mechanisms (pick one in Phase 5, decide against optical-model API):
      a) custom DeviceProvider/DeviceService registering DeviceDescription
         built from the historical opticalemulator driver's port model
         (OduCltPortHelper / OchPortHelper.ochPortDescription — verified
         present in 2.7.0, COMMANDS.md §3), or
      b) feed netcfg (rest: subjects) + extend the stub driver to do real
         discovery — rejected in ADR-001 (driver is a stub).
    Emulator OpticalLink(span list, boost/EDFA, monitors) -> ONOS Link with
    optical annotations (inputPort/outputPort, channel/spectrum constraints)
    so the standard optical path computation can use it."""
    def __init__(self, emulator: EmulatorClient, onos: OnosNorthbound): ...
    def sync_once(self) -> None: ...            # diff emulator state vs ONOS
    def watch(self, interval_s: float) -> None: ...  # polling loop (no webhooks exist)

class OnosNorthbound:
    """ONOS-side API used by the adapter. Minimal surface:
    - submit/query optical path computation (optical-intents / newoptical
      OpticalPathProvisioner — present in 2.7.0 image), or
    - the lab planner's own narrow REST/RPC endpoint the adapter fulfils.
    Operations to support (all map 1:1 onto emulator REST calls):
      provision_path(src, dst, channel)  -> EmulatorClient.connect(...) chain
      query_path_state(path)             -> EmulatorClient.monitor(...) / rules
      set_amplifier_gain(node, gain)     -> EmulatorClient.set_gain(...)
      reset(node)                        -> EmulatorClient.reset(...)"""
    ...
```

## Deployment contract (proven pattern)

- ONOS container: `--network host` (or user-defined network **and** patch the
  emulator bind address — `mnoptical/rest.py` `make_server('localhost', 8080, ...)`;
  loopback-only bind is why the bridge-network test failed, evidence
  `03-connectivity/test3-onos-to-emulator-bridge.txt`).
- Emulator container: `--privileged --network host`, OVS socket bind-mounted from host
  (single `ovs-vswitchd` on the shared kernel datapath).
- Optical topologies run Mininet with `controller=[]` (no SDN controller needed;
  frees TCP 6653 — collision evidence `02-mininet-optical/simplelink-fail-6653.log`).
- Credentials: only the documented ONOS default `onos/rocks`; emulator REST has no auth.

## Non-goals (for this adapter)

- No restsb/RESTCONF emulation layer (ADR-001 "Alternatives considered" #2).
- No extension of the historical bazel driver beyond what 2.7.0 already loads; the
  driver OAR is kept only as the port-description model reference.
- No KVM/VM, no compose.yaml changes (out of spike scope).
