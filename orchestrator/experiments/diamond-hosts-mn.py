#!/usr/bin/env python3
"""diamond-hosts-mn.py — Phase 8b EXPERIMENT topology artifact (TASK-A5-002).

Design option (b) from the brief: extend the experiment topology with two
probe hosts so the ADAPTER STACK ITSELF carries the dataplane the
probe-icmp-echo-v1 probe measures. Chosen because option (a) (point the
adapter at another emulator instance) would require redesigning the adapter
as a pure REST client — the adapter hosts its own in-process mnoptical
topology + REST server (adapters/onos/lab_adapter.py start()), which is
extension-only territory we must not cross. Option (c) (A6 primitive
change) was unnecessary: A6's probe primitives (probe_net/summarize) work
against any mn net object — they only need probe hosts to exist.

This file is a THIN LAYER over the generated canonical artifact (imported,
not copied — single source of truth):

  * canonical DiamondTopo (4 ROADM + 4 Terminal + 5 spans) is imported from
    topology/generated/mininet-optical/reference-diamond-mn.py and subclassed;
  * two probe hosts (H-R1 10.0.0.1, H-R4 10.0.0.4 — A2's HOSTS convention,
    emulation/diamond_runtime.py) attach at the service-endpoint terminals'
    eth port 1 (A2's DiamondWithHosts pattern: addHost(ip/8) + addLink).

Two hosts is the smallest that works: the service is T-R1 <-> T-R4, so one
probe host per endpoint suffices (A2 used four; the extra two carry no
service). The adapter loads this module via the TOPO_ARTIFACT env override
and instantiates mod.DiamondTopo() — everything else about the adapter is
unchanged.

Loaded by: orchestrator/experiments/phase8b_adapter_up.sh (docker cp to
/opt/diamond-hosts-mn.py + TOPO_ARTIFACT override). NOT used by the default
labctl adapter deployment.
"""

import importlib.util
import os

os.environ.setdefault("SHELL", "/bin/bash")  # mn requirement (A3)

CANONICAL_ARTIFACT = os.environ.get(
    "PHASE8B_CANONICAL_ARTIFACT",
    "/lab/topology/generated/mininet-optical/reference-diamond-mn.py",
)


def _load_canonical():
    spec = importlib.util.spec_from_file_location(
        "phase8b_canonical_artifact", CANONICAL_ARTIFACT
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # module-level only; main() is guarded
    return mod


_canon = _load_canonical()

# Re-export so adapters/onos/lab_adapter.py::_build_amp_name_map finds the
# expected graph (getattr(mod, "EXPECTED")) — amp naming derives from here.
EXPECTED = _canon.EXPECTED

# Phase 8b probe hosts: two (smallest that works), one per service endpoint,
# A2's IPs so probe evidence matches Phase 4/8 conventions.
PROBE_HOSTS = [
    ("H-R1", "T-R1", "10.0.0.1"),
    ("H-R4", "T-R4", "10.0.0.4"),
]


class DiamondTopo(_canon.DiamondTopo):
    "Canonical diamond + probe hosts (built AFTER the canonical nodes)."

    def build(self):
        super().build()
        for host, terminal, ip in PROBE_HOSTS:
            self.addHost(host, ip=f"{ip}/8")
            self.addLink(host, terminal, port2=1)
