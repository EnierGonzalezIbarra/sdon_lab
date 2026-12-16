#!/usr/bin/env python3
"""TASK-A3-001: persistent variant of examples/simplelink.py.

Builds the same h1-t1-(25km OpticalLink w/ boost EDFA)-t2-h2 topology,
starts the REST server on localhost:8080, and blocks (no test run, no
teardown) so external probes can hit the API. Deviations from the official
example, both deliberate and documented:
  - controller=[] : no default Mininet controller (frees TCP 6653; the
    optical emulation does not need an SDN controller for this spike).
  - no config-singlelink.sh / pingAll: optical path is configured by the
    probe (REST calls) instead, so the server stays up for inspection.
"""

import signal
import sys

from mnoptical.dataplane import (
    Terminal,
    OpticalLink,
    OpticalNet as Mininet,
    km,
    dB,
    dBm,
)
from mnoptical.rest import RestServer
from mininet.topo import Topo
from mininet.log import setLogLevel, info


class SimpleLinkTopo(Topo):
    "Same topology as examples/simplelink.py SimpleLinkTopo"

    def build(self):
        h1, h2 = self.addHost("h1"), self.addHost("h2")
        params = {"transceivers": [("tx1", 0 * dBm, "C")], "monitor_mode": "in"}
        t1 = self.addSwitch("t1", cls=Terminal, **params)
        t2 = self.addSwitch("t2", cls=Terminal, **params)
        self.addLink(h1, t1, port2=1)
        self.addLink(h2, t2, port2=1)
        self.addLink(
            t1,
            t2,
            cls=OpticalLink,
            port1=2,
            port2=2,
            boost=("boost", {"target_gain": 5 * dB}),
            spans=[25 * km],
        )


if __name__ == "__main__":
    setLogLevel("info")
    topo = SimpleLinkTopo()
    net = Mininet(topo=topo, controller=[])
    restServer = RestServer(net)
    net.start()
    restServer.start()
    info("A3-SPIKE-READY topology-up rest-on-localhost:8080\n")
    sys.stdout.flush()
    signal.pause()
