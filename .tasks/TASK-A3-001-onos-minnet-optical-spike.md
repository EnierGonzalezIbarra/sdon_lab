# Task brief: TASK-A3-001 — ONOS/Mininet-Optical compatibility spike

**Task ID:** TASK-A3-001
**Owner agent:** A3 (southbound/controller) — subagent, own git worktree + branch `spike/a3-onos-mininet`
**Why it is needed:** Plan Phase 1A / gate G1 and §0.4.2. Nothing else may be built until
proven that the pinned ONOS build can control a Mininet-Optical optical node/path and that
the two containers can reach each other in this docker-in-docker environment.

## Dependencies / inputs

- Host: codespaces-01 (GitHub Codespace devcontainer, Ubuntu 24.04.5, docker-in-docker,
  `privileged: true` devcontainer). Read `evidence/environment/codespaces-01/assessment.md`
  FIRST — it records the environment deviations you must respect:
  - The openvswitch kernel module is loaded from BTF-stripped copies. If `lsmod | grep
    openvswitch` is empty (VM restarted), reload per assessment.md note 3 before any test.
  - OVS daemons: if `sudo ovs-vsctl show` fails, run
    `sudo /usr/share/openvswitch/scripts/ovs-ctl start`.
  - 4 vCPU / 15.6 GiB RAM: do not run heavy parallel builds; ONOS alone needs ~4-6 GiB heap.
- Pinned ONOS image: `onosproject/onos:2.7.0`, digest
  `sha256:bc844aaafd64e6b3834c7043bad83fa1eecc6afb6984e9b4887c12e1a307a7c2` (already pulled).
- Mininet-Optical: clone `https://github.com/mininet-optical/mininet-optical.git`; pin the
  exact commit you test (record full SHA). Upstream master HEAD at briefing time was 7ba048f.
- Upstream integration assets to inspect (in the Mininet-Optical repo):
  - `opticalemulator/` — ONOS driver OAR (`onos-drivers-opticalemulator-roadm`), bazel-built
    inside an ONOS source tree; requires ONOS apps `org.onosproject.restsb`,
    `org.onosproject.optical-model`, `org.onosproject.drivers.optical`.
  - `onos_rest_api/` — Maven ONOS app (`emulatorConfig-app`, `oe-config` CLI), built against
    ONOS 2.0.0; talks to the emulator REST API.
  - `examples/simplelink.py` (+ `examples/config-singlelink.sh`) — minimal 2-terminal optical
    link with REST agent; `examples/singlelink.py`, `singleroadm.py` are larger alternatives.
  - `mnoptical/rest.py` — REST endpoints: `/nodes`, `/links`, `/ports?node=`, `/connect`,
    `/rules`, `/monitor`, `/reset`, terminal `connect/turn_on`; default port 8080.
- Plan file: `sdon_ai_agent_handoff_plan.md` in repo root — sections 0.4.2, 1.2, 1.3, 1A, 5, 8.

## Files owned

Everything you create in YOUR worktree under: `onos/`, `adapters/onos/`, `infra/mininet-optical/`
(spike drafts only — final placement is A0's call), `evidence/spikes/onos-mininet-optical/`,
`docs/decisions/ADR-001-onos-version.md` (draft). Do NOT touch `compose.yaml` (does not exist
yet), `scripts/preflight-ubuntu.sh`, or other agents' paths.

## Implementation steps

1. Set up: confirm you are in your own worktree on branch `spike/a3-onos-mininet`
   (created by A0). Verify `git log --oneline -1` and that `sdon_ai_agent_handoff_plan.md`
   is present.
2. Inventory ONOS 2.7.0: start the pinned image (docker run, publish 127.0.0.1:18181->8181,
   127.0.0.1:18101->8101, 6653->6653 as needed); wait for REST readiness
   (`curl -u onos:rocks http://127.0.0.1:18181/onos/v1/applications`); record full app
   inventory, ONOS version string, image digest. Check whether
   `org.onosproject.optical-model`, `org.onosproject.restsb`, `org.onosproject.drivers.optical`
   are present/activatable. Capture output.
3. Mininet-Optical side: in a privileged `--network host` ubuntu:24.04 container (recipe in
   `scripts/preflight-ubuntu.sh` MN_CMD is a working baseline: needs `sudo` package and
   `PIP_BREAK_SYSTEM_PACKAGES=1`), install Mininet-Optical at your pinned commit AND Mininet
   itself (INSTALL.md: mininet >= 2.3.0, `./util/install.sh -nv`). Run the smallest optical
   example (`examples/simplelink.py` or `singlelink.py`) — record exact working command,
   stdout/stderr, and topology dump. Verify the REST agent answers on its port (e.g.
   `curl http://localhost:8080/nodes` from inside and from the devcontainer).
4. Connectivity spike (docker-in-docker specific): document which addresses work for
   (a) emulator REST reachable from another container / the devcontainer, (b) emulator
   container reaching ONOS published ports, (c) ONOS container reaching the emulator REST.
   Note: `network_mode: host` inside docker-in-docker = the devcontainer netns. Test from
   inside the relevant containers; do not assume.
5. Southbound integration decision gate:
   a. Try the historical path first: build `opticalemulator` driver OAR against ONOS 2.7.0
      (clone ONOS source at the 2.7.0 tag; bazel build
      `//drivers/opticalemulator/roadm:onos-drivers-opticalemulator-roadm-oar` after copying
      the folder into `onos/drivers/`; if bazel is impractical on this host, document and use
      the Maven/onos_rest_api path or a narrow adapter — your call, recorded in ADR-001).
      Install the OAR into the running ONOS (REST app install or Karaf console via 8101).
   b. Verify ONOS device discovery of the emulated nodes (REST `/onos/v1/devices`, topology
      endpoint) — capture JSON.
   c. Perform one optical operation end-to-end (e.g. a terminal/connect operation or the
      driver's provisioning path) and verify the EMULATOR state changed (REST `/rules`,
      `/monitor`, or topology dump), not just that ONOS returned 200.
   d. Test removal/cleanup and ONOS container restart resilience at smoke level.
6. If the historical driver is incompatible (API drift ONOS 2.0->2.7, bazel failures, etc.):
   isolate the failure precisely, then either pick another ONOS candidate or design the narrow
   lab-specific REST adapter (interface sketch only at spike stage — full implementation is
   Phase 5/TASK-A5 work). Record what you tried and the exact errors.
7. Write `docs/decisions/ADR-001-onos-version.md` (draft): candidate versions/build IDs, image
   digest, source commit of Mininet-Optical, app/driver names+versions, required ports,
   connectivity results, test output references, selected path + rationale, known limitations.
8. Evidence: everything under `evidence/spikes/onos-mininet-optical/` — logs, REST
   request/response captures (sanitized: no credentials beyond the documented onos/rocks
   default), topology dumps, container IDs/digests, exact commands used. Include a
   `COMMANDS.md` reproducing every step.
9. Cleanup: remove containers/namespaces/OVS bridges you created (`docker rm -f`,
   `mn -c` inside containers, `ovs-vsctl --if-exists del-br` for lab-created bridges only).
   Verify no leftovers: `docker ps -a`, `sudo ip netns list`, `sudo ovs-vsctl show`.
10. Commit everything on your branch. Do NOT merge to a0-orchestration.

## Commands to execute (minimum)

- `docker run`/`docker exec`/`docker logs` for ONOS + emulator containers
- `curl -u onos:rocks http://127.0.0.1:18181/onos/v1/...`
- emulator REST curls from inside containers
- `git clone` ONOS source (shallow, tag 2.7.0) if building the OAR

## Expected outputs

- ADR-001 draft + evidence bundle + working or precisely-diagnosed integration path.
- A compatibility verdict: PASS (controller programs emulator path, verified at emulator
  level), or FAIL-with-diagnosis (exact incompatibility + recommended path forward).

## Automated tests

- A smoke script `evidence/spikes/onos-mininet-optical/smoke.sh` (or scripts under your
  owned paths) that repeats the minimal verification: start ONOS, start simplelink topology,
  query both REST APIs, assert emulator REST responds and (if integration works) ONOS sees
  the device. Must be re-runnable and exit non-zero on failure.

## Acceptance criteria (from plan G1, this task's slice)

- [ ] ONOS 2.7.0 (or documented alternative) running from pinned image; app inventory captured.
- [ ] Mininet-Optical at pinned commit runs its smallest optical example in a container;
      REST endpoint verified.
- [ ] Bidirectional reachability documented and tested from inside containers.
- [ ] Either: one emulated optical device/link visible in ONOS AND one optical operation
      verified in emulator state — or a precise, evidence-backed incompatibility diagnosis
      with a recommended adapter design.
- [ ] ADR-001 draft written; evidence bundle complete; cleanup verified; no KVM/VM used.
- [ ] Every claim backed by captured output. No invented results.

## Evidence to retain

All logs, REST captures, dumps, versions, digests, commits, and the COMMANDS.md. Preserve
failures.

## Known risks / unresolved questions

- The historical driver/app target ONOS ~2.0; ONOS 2.7 API drift may break the bazel build.
- bazel builds are heavy on 4 vCPU; budget time accordingly, document if you skip.
- docker-in-docker host networking semantics may require publishing ports on the devcontainer
  rather than true host networking; the spike must establish the working pattern.
- Mininet install (`install.sh -nv`) inside the container needs network + time.

## Commit / branch

`spike/a3-onos-mininet` in your worktree. A0 merges after review.

## Handoff notes to A0

Report: verdict (PASS/FAIL+diagnosis), pinned commits/digests chosen, working connectivity
pattern for compose.yaml, adapter recommendation, and anything that contradicts the plan.
