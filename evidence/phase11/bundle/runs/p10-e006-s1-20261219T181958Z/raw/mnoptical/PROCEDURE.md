# E6 mnoptical session procedure (fault_inject architecture)

1. `./scripts/labctl adapter down`  (adapter DOWN — OVS bridge names
   R1..R4 live in the shared host netns; two mn nets cannot coexist;
   Phase-8 COMMANDS.md §2 hard sequencing)
2. mn session — inside the pinned emulator image (host python has no
   mininet), diamond_runtime primitives, pilot docker-run pattern:
   - `dr.ovs_preflight(); cleanup(); scrub_lab_veths()`
   - `net = dr.build_net(dr.load_artifact()); net.start()`
   - `dr.lightpath_create(net); sleep(2)` (build_net does NOT
     establish the lightpath — pilot cmd_all precedent)
   - `dr.read_monitor(dr.mon_by_name(net, 'T-R4-monitor'))`
3. `./scripts/labctl adapter up` (restore the live stack)

Declared scope: baseline loading, explicit lightpath_create on the
canonical artifact, T-R4
ch1 (via-r3 + multi-channel mn reads = follow-up task; recorded in
unmatched-keys.json by the analysis).
