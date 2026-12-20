#!/usr/bin/env python3
"""e6_mn_session.py — E6 mnoptical monitor read, run INSIDE the pinned
emulator image (host python has no mininet; Phase-8 COMMANDS.md §2 pattern:
`docker run --rm --privileged --network host` + repo mounts at /lab/*).

SEQUENCING (hard, Phase-8 precedent): the ADAPTER must be DOWN — two mn nets
cannot coexist (OVS bridge names R1..R4/T-R1..T-R4 live in the shared host
netns, and the harness net lifecycle's `mn -c` deletes ALL OVS bridges).

Prints the raw T-R4 monitor read between ===E6-MON-BEGIN/END=== markers on
stdout (diamond_runtime also prints ASSERT/emit blocks outside the markers —
callers extract between them). Exit 0 = session ran to completion; an inner
{"error": ...} in the payload is the caller's verdict, not this script's.
"""

import json
import sys
import time

sys.path.insert(0, "/lab/emulation")
sys.path.insert(0, "/lab/experiments")

import diamond_runtime as dr  # noqa: E402
import fault_inject as fi  # noqa: E402

dr.ovs_preflight()
from mininet.clean import cleanup  # noqa: E402
from mininet.log import setLogLevel  # noqa: E402

# fault_inject.cmd_all's proven sequence (types 1-3), minus the injections:
cleanup()
fi.scrub_lab_veths()
setLogLevel("warn")
net = None
try:
    net = dr.build_net(dr.load_artifact())
    net.start()  # start nodes (build() alone leaves Terminal.txChannel etc. unset)
    # Provision the reference lightpath BEFORE the read — build_net alone does
    # NOT establish it (pilot cmd_all: without this every read hits an empty
    # net, the run-4 failure mode)
    dr.lightpath_create(net)
    time.sleep(2)
    mon = dr.read_monitor(dr.mon_by_name(net, "T-R4-monitor"))
finally:
    if net is not None:
        net.stop()
    # crash-safe teardown: mn -c removes the mn bridges even if build died
    # mid-way (a leaked net made the NEXT adapter up collide — RTNETLINK
    # File exists, 2026-12-19); start-of-run scrub catches veth stragglers
    cleanup()

print("===E6-MON-BEGIN===")
print(json.dumps(mon))
print("===E6-MON-END===")
