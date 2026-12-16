# COMMANDS.md — TASK-A3-001 ONOS/Mininet-Optical compatibility spike

Reproduction log for `evidence/spikes/onos-mininet-optical/`. All commands run in worktree
`/workspaces/sdon_lab-wt/spike-a3` (branch `spike/a3-onos-minnet`) on host `codespaces-01`
(GitHub Codespace devcontainer, Ubuntu 24.04.5, docker-in-docker, privileged devcontainer)
unless noted otherwise. Scratch space outside the repo: `/tmp/opencode/a3-spike/`.

Credentials: only the documented ONOS default `onos:rocks`. No other secrets used.

## 0. Environment re-verification (2026-12-16T02:45Z)

```bash
lsmod | grep -E 'openvswitch|nsh|nf_conncount'     # modules loaded (BTF-stripped workaround)
sudo -n ovs-vsctl show                              # OVSDB responsive; no bridges yet
docker ps -a                                        # no leftover containers
docker image inspect onosproject/onos:2.7.0 \
  --format '{{index .RepoDigests 0}} {{.Id}}'
# -> onosproject/onos@sha256:bc844aaafd64e6b3834c7043bad83fa1eecc6afb6984e9b4887c12e1a307a7c2
docker image ls ubuntu                              # ubuntu:24.04 present (168a88cc61bd)
```

Result: openvswitch/nsh/nf_conncount loaded; `ovs-vsctl show` OK (bridge count 0);
ONOS digest matches the pin in the task brief.

## 1. Start pinned ONOS (brief step 2)

```bash
docker run -d --name a3-onos-spike \
  -p 127.0.0.1:18181:8181 -p 127.0.0.1:18101:8101 -p 127.0.0.1:6653:6653 \
  onosproject/onos:2.7.0
# container d1a9bcf6faff...
for i in $(seq 1 30); do
  code=$(curl -s -o /dev/null -w '%{http_code}' -u onos:rocks \
    http://127.0.0.1:18181/onos/v1/applications); echo "attempt $i: HTTP $code"
  [ "$code" = "200" ] && break; sleep 5
done
# -> HTTP 200 on attempt 1 (REST ready in < ~30 s from container start)
```

Inventory captured (see `01-onos-inventory/`):

```bash
E=evidence/spikes/onos-mininet-optical/01-onos-inventory
curl -s -u onos:rocks http://127.0.0.1:18181/onos/v1/applications > $E/applications.json
# 169 apps; optical-relevant present:
#   org.onosproject.optical-model, org.onosproject.restsb,
#   org.onosproject.drivers.optical, org.onosproject.optical-rest, org.onosproject.newoptical
docker exec a3-onos-spike bash -c 'cat /root/onos/VERSION; ls /root/onos/apps | grep -iE "optic|rest"; java -version 2>&1 | head -2' \
  > $E/onos-version-and-layout.txt
# -> VERSION=2.7.0, apache-karaf-4.2.9, OpenJDK 11.0.8 (Zulu 11.41+23)
# -> opticalemulator driver NOT bundled in the image
```

## 2. Pin and inspect Mininet-Optical (brief step 3)

```bash
mkdir -p /tmp/opencode/a3-spike && cd /tmp/opencode/a3-spike
git clone https://github.com/mininet-optical/mininet-optical.git
git -C mininet-optical log -1 --format='%H %ci %s'
# -> 7ba048f4b91413baf1e0e916fa4d2bc3d963bea7 2023-07-06 "CI workarounds: crypto, ubuntu20/python3.8 (#150)"
#    = upstream master HEAD at briefing time; PINNED commit for this spike.
```

Inspected upstream integration assets (paths in repo at pinned commit):
- `opticalemulator/roadm/BUILD` — bazel target
  `//drivers/opticalemulator/roadm:onos-drivers-opticalemulator-roadm-oar`;
  REQUIRED_APPS = org.onosproject.restsb, org.onosproject.optical-model,
  org.onosproject.drivers.optical.
- `opticalemulator/build.sh` — upstream's own build script targets **ONOS 2.4.0** fetched
  from `https://github.com/opennetworkinglab/onos/archive/2.4.0.tar.gz` (official mirror).
- `onos_rest_api/` — Maven bundle `emulatorConfig-app` 1.0-SNAPSHOT, built against
  `<onos.version>2.0.0</onos.version>`; provides Karaf CLI `oe-config`
  (roadm/terminal config, show-links, monitor, osnr, flows, demo-topo). Java imports:
  only `org.onosproject.cli.AbstractShellCommand` + karaf-shell + jackson +
  `java.net.HttpURLConnection` (tiny ONOS API surface). Ships `fake_rest_server/`
  (python fake emulator REST for testing).
- `examples/simplelink.py` — 2 hosts + 2 Terminals + 25 km OpticalLink w/ EDFA;
  REST agent on `localhost:8080`; `test` argv runs `config-singlelink.sh` + pingAll.
- `examples/config-singlelink.sh` — curl-based optical config via REST
  (`/connect?node=..&ethPort=..&wdmPort=..&channel=..`, `/turn_on`, `/monitor`).

## 3. ONOS 2.7.0 source availability + API drift analysis (brief steps 5-6)

```bash
# Official gerrit unreachable from this host:
git ls-remote https://gerrit.onosproject.org/onos refs/tags/onos-2.7.0
# -> fatal: unable to access ...: OpenSSL/3.0.13: tlsv1 alert internal error
# GitHub github.com/onosproject/onos: "Repository not found" (mirror gone)
# Official mirror used by upstream build.sh: github.com/opennetworkinglab/onos
git ls-remote --tags https://github.com/opennetworkinglab/onos.git | grep 'refs/tags/2.7'
# -> refs/tags/2.7.0 -> commit a821487ebbac55f2d7703e9dc36839ae60800288
git clone --depth 1 --branch 2.7.0 https://github.com/opennetworkinglab/onos.git onos-src
git -C onos-src log -1 --format='%H %s'   # a821487e "Tagging 2.7.0"; VERSION file = 2.7.0
```

API drift checks of the vendored driver (mininet-optical `opticalemulator/`) vs ONOS 2.7.0 tree:

| Driver usage | ONOS 2.7.0 status |
|---|---|
| `org.onosproject.protocol.rest.RestSBController` (import only, unused) | present: `protocols/rest/api/.../RestSBController.java` |
| `org.onosproject.drivers.utilities.XmlConfigParser` (import only, unused) | present: `drivers/utilities/.../XmlConfigParser.java` |
| `OchPortHelper.ochPortDescription(PortNumber, boolean, OduSignalType, boolean, OchSignal, SparseAnnotations)` | present: `apps/optical-model/.../OchPortHelper.java` (same 6-arg signature) |
| `OduCltPortHelper.oduCltPortDescription` (imported, unused — dead code path commented out) | present: `apps/optical-model/.../OduCltPortHelper.java` |
| `DefaultDeviceDescription(URI, Type, String, String, String, String, ChassisId)` ctor | present (varargs SparseAnnotations tail) |
| `AnnotationKeys.PORT_IN/PORT_OUT/CHANNEL_ID` | present |
| `Device.Type.ROADM`, `CltSignalType`, `SparseAnnotations` | present |
| bazel modules `//protocols/rest/api`, `//apps/optical-model`, `//drivers/optical`, `//drivers/utilities` | all present in 2.7.0 tree |
| `drivers/opticalemulator` itself | **NOT in the ONOS 2.7.0 tree** (removed upstream; README says to vendor it in) |

Build environment facts for ONOS 2.7.0 (from the cloned tree):
- `.bazelversion` = 3.7.2; `.bazelrc` uses bazel-managed remote JDK11
  (`@bazel_tools//tools/jdk:remote_jdk11`) and `--host_force_python=PY2`.
- Ubuntu 24.04 has **no python2 package** (`apt-cache policy python2` -> no candidate),
  a risk for `--host_force_python=PY2` host rules.
- Driver content note: `OpticalEmulatorDeviceDescription.discoverPortDetails()` returns
  6 hardcoded FLEX-grid ports; the REST-interaction code path (`getPorts()`) is commented
  out — the historical driver is a **device-description stub**, it does not itself
  implement Mininet-Optical REST communication.

## 4. Historical driver OAR: timeboxed bazel attempts (brief step 5a)

Setup: `a3-onos-build` container (ubuntu:24.04, ONOS tree bind-mounted at `/work/onos-src`,
driver vendored via `cp -r mininet-optical/opticalemulator onos-src/drivers/`),
bazel 3.7.2 binary from
`https://github.com/bazelbuild/bazel/releases/download/3.7.2/bazel-3.7.2-linux-x86_64`.

Attempt 1 — `bazel --batch build --jobs=2 //drivers/opticalemulator/roadm:onos-drivers-opticalemulator-roadm-oar`
(log `bazel-build.log` in scratch, excerpt preserved below):

```
ERROR: An error occurred during the fetch of repository 'local_config_cc':
Error in fail:
Auto-Configuration Error: Cannot find gcc or CC; either correct your path or set the CC environment variable
ERROR: ... //tools/build/bazel:onos_app_tools depends on @local_config_cc//:cc-compiler-k8 ...
FAILED: Build did NOT complete successfully (137 packages loaded, 355 targets configured)
```

Diagnosis: bare ubuntu:24.04 lacks a C toolchain. Environmental, fixable.

Attempt 2 — after `apt-get install gcc g++ make` (gcc 13.3.0) (log `bazel-build-2.log`):

```
INFO: Analyzed target //drivers/opticalemulator/roadm:onos-drivers-opticalemulator-roadm-oar
      (151 packages loaded, 2800 targets configured).
ERROR: .../drivers/opticalemulator/roadm/BUILD:28:9: Generating app.xml descriptor for app:
      onos-drivers-opticalemulator-roadm-app-xml failed (Exit 127): onos_app_tools ...
/usr/bin/env: 'python': No such file or directory
FAILED: Build did NOT complete successfully
```

Diagnosis: **analysis succeeds** — the vendored driver's full bazel graph (COMPILE_DEPS,
BUNDLES, REQUIRED_APPS) resolves against ONOS 2.7.0. Execution fails because
`tools/build/bazel/onos_app_tools.py` has shebang `#!/usr/bin/env python` and Ubuntu
24.04 ships no `python` (and no python2 package at all; ONOS 2.7 `.bazelrc` sets
`--host_force_python=PY2`). This is a host-era mismatch, not driver/ONOS API drift.

Attempt 3 — after `apt-get install python-is-python3` (provides `/usr/bin/python` -> python3;
`onos_app_tools.py` was verified to parse as python3): result in section 4b below.

## 4b. Mininet-Optical container build (brief step 3)

Container `a3-mnoptical-spike`: `docker run -d --name a3-mnoptical-spike --privileged
--network host -v /var/run/openvswitch:/var/run/openvswitch ubuntu:24.04 sleep infinity`.
The OVS runtime-dir mount makes the container's `ovs-vsctl`/`mn` talk to the devcontainer's
existing `ovsdb-server` (single `ovs-vswitchd` on the shared kernel datapath; avoids two
vswitchd instances competing for one kernel datapath).

Install script = preflight MN_CMD baseline + `curl` + INSTALL.md Mininet step.

Attempt 1 (log `mn-install.log`): apt baseline OK; Mininet cloned at
`6eb8973c0bfd13c25c244a3871130c5e36b5fbd7` (2023-09-16 master HEAD);
`./util/install.sh -nv` FAILED:

```
E: Package 'pep8' has no installation candidate
```

Diagnosis: mininet's `mn_deps` installs lint packages; `pep8` was obsoleted out of
Ubuntu 24.04 (superseded by pycodestyle). All other deps available;
`python3-pep8` (1.7.1-11ubuntu1) IS available (upstream's own Debian>=11 branch already
uses that name). Minimal deviation: one-line patch inside the container:
`sed -i 's/^        pep8=pep8$/        pep8=python3-pep8/' /opt/mininet/util/install.sh`.

Attempt 2 (log `mn-install-2.log`): patched install.sh got past apt; failed later at
mininet's own `make install`:

```
python3 -m pip install .
error: externally-managed-environment   (PEP 668)
make: *** [Makefile:62: install] Error 1
```

Diagnosis: PEP 668 (Ubuntu 24.04 system-python protection). The brief's proven recipe
note says to remove the marker: `rm -f /usr/lib/python3.*/EXTERNALLY-MANAGED`
(disposable container; documented deviation).

Attempt 3 (log `mn-install-3.log`, script `emulator-install-2.sh`): marker removed +
`PIP_BREAK_SYSTEM_PACKAGES=1`; re-ran `./util/install.sh -nv`, then cloned mininet-optical
(asserting HEAD == `7ba048f4b91413baf1e0e916fa4d2bc3d963bea7`), `make depend`, `make
install`, import check.

Result: **SUCCESS** (`EXIT=0`). Verified inside the container (`02-mininet-optical/versions.txt`):

```
MININET 6eb8973c0bfd13c25c244a3871130c5e36b5fbd7 2023-09-16 18:50:27 -0700
MNOPTICAL 7ba048f4b91413baf1e0e916fa4d2bc3d963bea7 2023-07-06 23:29:29 -0700
mn 2.3.1b4 | python 3.12.3 | mnoptical /opt/mininet-optical/mnoptical/__init__.py
ovs-vsctl (Open vSwitch) 3.3.9 | Ubuntu 24.04.5 LTS
```

Deviations applied (all inside the disposable emulator container, all documented):
1. `pep8` -> `python3-pep8` in mininet's `util/install.sh` (one line; Ubuntu 24.04 obsoleted pep8).
2. `rm -f /usr/lib/python3.*/EXTERNALLY-MANAGED` + `PIP_BREAK_SYSTEM_PACKAGES=1` (PEP 668 opt-out).

Official example run: `SHELL=/bin/bash python3 examples/simplelink.py test`
(log `02-mininet-optical/simplelink-test-run.log`): REST configure OK, OSNR monitor data
returned (osnr 48.42 dB @ 191.35 THz on both endpoints), `pingAll` 0% dropped (2/2),
clean teardown. **The pinned Mininet-Optical stack works on Ubuntu 24.04 / python 3.12.**

## 5. Maven route: emulatorConfig-app vs ONOS 2.7.0 (brief step 5a fallback)

Container `a3-mvn-build` (ubuntu:24.04): Temurin JDK 11 (adoptium API latest GA) +
Maven 3.8.8. Source = copy of `onos_rest_api/` at the pinned mininet-optical commit,
with the single documented change `<onos.version>2.0.0</onos.version>` ->
`2.7.0` (pom line 29; patched pom preserved at
`05-onos-emulator-integration/artifacts/pom-patched-onos270.xml`). `mvn -B package`
(log `04-integration/build-logs/mvn-build.log`).

Result: **SUCCESS** (`MVN_EXIT=0`). Artifacts:

```
target/emulatorConfig-app-1.0-SNAPSHOT.jar  (21307 bytes)
target/emulatorConfig-app-1.0-SNAPSHOT.oar  (22029 bytes; jar + features.xml + app.xml)
```

No compile errors: the app's only ONOS API dependency (`org.onosproject.cli.AbstractShellCommand`)
is unchanged between 2.0.0 and 2.7.0, as predicted by the source inspection. The OAR was
installed into the running ONOS via the 2.7 REST API (see section 7) and reached state
`ACTIVE` (app id 174).

## 6. Historical driver OAR: bazel attempts 3-4 (completion of section 4)

Attempt 3 (log `bazel-build-3.log`): with `python-is-python3` installed, the build got
further but failed with:

```
Error occurred while attempting to use the default Python toolchain
(@rules_python//python:autodetecting_toolchain).
According to '/usr/bin/python -V', version is 'Python 3.12.3', but we need version 2.
```

Diagnosis: ONOS 2.7's `.bazelrc` sets `--host_force_python=PY2` and bazel 3.7.2's
autodetecting toolchain enforces it strictly. Ubuntu 24.04 has no python2 package at all.

Attempt 4 (log `bazel-build-4.log`): one extra flag, suggested by bazel's own error output:

```
bazel --batch build --jobs=2 \
  --extra_toolchains=@rules_python//python:autodetecting_toolchain_nonstrict \
  //drivers/opticalemulator/roadm:onos-drivers-opticalemulator-roadm-oar
```

Result: **SUCCESS** (`BAZEL_EXIT=0`, "Build completed successfully, 90 total actions",
elapsed 76.8s). Artifact `onos-drivers-opticalemulator-roadm-oar.oar` (22512 bytes:
driver jar 2.7.0 + drivers-utilities 2.7.0 + features.xml + app.xml), preserved at
`05-onos-emulator-integration/artifacts/opticalemulator-roadm.oar`.

So the historical OAR **does** build against ONOS 2.7.0 — the only blocker was the
python2 host-toolchain era mismatch, resolved by the non-strict toolchain flag. No driver
source changes were needed (consistent with the section-3 API-drift table: every imported
class exists in 2.7.0).

## 7. Connectivity + integration results (brief steps 6-7)

### 7a. Network topology facts

- `a3-mnoptical-spike` is `--network host` (shares the devcontainer netns); its OVS
  commands go to the devcontainer's `ovsdb-server` via the bind-mounted
  `/var/run/openvswitch`.
- `mnoptical.rest.RestServer` binds **`'localhost', 8080` only**
  (`mnoptical/rest.py` `RestServer.start`, source excerpt in
  `03-connectivity/network-facts.txt`). Consequence: the emulator REST is reachable
  from the devcontainer netns (localhost:8080) but **not** from any other netns.
- First ONOS incarnation: default bridge network, published
  `127.0.0.1:18181->8181`, `127.0.0.1:18101->8101`, `127.0.0.1:6653->6653`.

### 7b. Two docker-in-docker conflicts found and resolved

1. **TCP 6653 collision**: with ONOS publishing `127.0.0.1:6653`, the official example
   failed with `Exception: Please shut down the controller which is running on port
   6653` (mininet `DefaultController.checkListening`; failure reproduced and preserved
   at `02-mininet-optical/simplelink-fail-6653.log`). The optical
   emulation needs no SDN controller; fixed by (a) not publishing 6653 and (b) the
   persistent runner using `Mininet(topo=topo, controller=[])` (`03-connectivity/a3-serve.py`).
2. **`docker exec` has no `$SHELL`**: mininet `Node.startShell` needs it; fixed with
   `docker exec -e SHELL=/bin/bash ...`.

### 7c. Connectivity matrix (raw outputs in `03-connectivity/`)

| # | From | To | Result |
|---|------|----|--------|
| 1 | devcontainer (host-net netns) | emulator REST `localhost:8080` | **OK** — `/nodes`, `/links`, `/ports?node=t1` return live JSON (`test1-devcontainer-to-emulator.txt`) |
| 2 | emulator container (same netns) | ONOS published `127.0.0.1:18181` / `:18101` | **OK** — 171 apps listed over REST (`test2-emulator-to-onos.txt`) |
| 3 | ONOS container (default bridge) | emulator via bridge gateway `172.17.0.1:8080` | **FAIL — connection refused**, expected: RestServer is loopback-bound (`test3-onos-to-emulator-bridge.txt`) |
| 4 | ONOS (recreated `--network host`) | emulator `localhost:8080` (shared netns) | **OK** — proven live by `oe-config` reads (7d) |

### 7d. ONOS recreated with `--network host` (the historically-correct pattern)

`docker rm -f a3-onos-spike && docker run -d --name a3-onos-spike --network host
onosproject/onos:2.7.0`. Both OARs reinstalled via the 2.7 REST API
(`POST /onos/v1/applications` with `{"url":"file:///tmp/<oar>","activate":true}` — the
old 1.x `POST /onos/v1/applications/install?url=` endpoint is **gone in 2.7** and returns
405; this is real API drift discovered during the spike):

```
org.onosproject.drivers.opticalemulator.roadm ACTIVE   (app id 175, version 2.7.0)
org.onosproject.emulatorConfig.app         ACTIVE   (app id 174, version 1.0.SNAPSHOT)
bundle:list: 211 Active 2.7.0 onos-drivers-opticalemulator-roadm
             213 Active 1.0.0.SNAPSHOT emulatorConfig-app
```

Live ONOS<->emulator interaction through the `oe-config` CLI (Karaf console via SSH
localhost:8101, password auth onos/rocks — the image's sshd rejects pubkey auth and
modern OpenSSH clients need `-o HostKeyAlgorithms=+ssh-rsa`):

```
oe-config show-nodes   -> h1,h2 (Host), t1,t2 (Terminal), t1-monitor,t2-monitor (Monitor)
oe-config show-links   -> h1/0<->t1/1  h2/0<->t2/1  t1/2<->t2/2
oe-config show-ports t1 -> 0:"lo" 1:"t1-eth1" 2:"t1-wdm2"
```

(raw: `05-onos-emulator-integration/oe-config-read-only.txt`, `oe-config-demo-topo.txt`).
This proves the ONOS 2.7.0 process can read live Mininet-Optical state over REST —
the `localhost:8080` hard-code works **only** in the shared-netns pattern.

### 7e. The incompatibility, demonstrated (acceptance criterion 4, OR-branch)

`oe-config demo-topo` pushed ONOS network configuration registering six devices
`rest:127.0.0.1:9001..9006` with `"driver": "opticalemulator-roadm-rest"`. ONOS stored
them (`GET /onos/v1/network/configuration` shows all six, raw in
`05-onos-emulator-integration/onos-state-after-demo-topo.txt`) but:

```
GET /onos/v1/devices  -> 0 devices
GET /onos/v1/topology/links -> 0 links
karaf.log: java.net.ConnectException: Connection refused
    at org.onosproject.provider.rest.device.impl.RestDeviceProvider.testDeviceConnection(...)
```

(raw: `05-onos-emulator-integration/onos-log-restsb.txt`). Root cause (matches the
section-1/2 source analysis): restsb connection-tests each configured device at its
configured `ip:port` (9001-9006 — nothing listens there; the emulator REST is on 8080),
and even if it listened, restsb speaks RESTCONF/SSE-style (`RestSBController.startServerSentEvents`)
while the emulator speaks mininet-optical's own REST dialect (`/nodes`, `/links`,
`/connect`, ...). **Conclusion: the historical chain registers config but never brings
devices up; `oe-config` is a manual CLI driver, not an autonomous control loop.** The
adapter must translate between the two REST dialects (design in
`adapters/onos/README.md`, decision in ADR-001).

State restored after the experiment: the six device configs were removed with
`DELETE /onos/v1/network/configuration/devices/rest:127.0.0.1:<port>` (204 each;
note the subject-class key is `devices`, plural — `rest`/`device` both 404).
`GET /onos/v1/network/configuration` -> 0 device configs, 0 devices (baseline restored).

### 7f. Optical operation end-to-end + restart resilience (brief step 5c/5d)

**5c** (`05-onos-emulator-integration/optical-operation-e2e.txt`): operation issued
from inside the ONOS process (`oe-config terminal t1 1 2 1 0` / `t2`, via Karaf
console) changed **emulator state**, verified by observable before/after:

```
/reset?node=t1,t2        -> OK;  /monitor?monitor=t1-monitor -> {"osnr": {}}      (off)
oe-config terminal ...   -> "Terminal configuration is done!"
/turn_on?node=t1,t2      -> OK;  /monitor?monitor=t1-monitor -> {"osnr": {"1":
    {freq 191.35 THz, osnr 78.4, power 0.916 ...}}}                               (signal on,
                                                                                  power matches
                                                                                  requested 0 dBm)
```

(`/rules?node=<terminal>` is 404 "No rules handler" — rules are ROADM-only; the
monitor is the terminal observable. Note `/rules?node=<roadm>` remains the ROADM
observable for Phase 5.)

**5d** (`05-onos-emulator-integration/restart-resilience.txt`): `docker restart
a3-onos-spike` -> after restart all five relevant apps (driver, emulatorConfig,
restsb, optical-model, drivers.optical) are ACTIVE again and `oe-config show-nodes`
still reads the live emulator. Caveat recorded in the file: this is same-container
restart; full recreate requires OAR re-install (smoke.sh does that).

## 8. Cleanup (brief step 9)

Performed after all evidence was captured; verification outputs in `06-cleanup/`:

1. `oe-config` state: none persisted (ONOS netcfg back to empty; ONOS container removed anyway).
2. Emulator: runner killed (`pkill -f a3-serve.py`), `mn -c` inside `a3-mnoptical-spike`
   (removes h1/h2/t1/t2 namespaces and mn-created OVS bridges), then container removed.
3. `docker rm -f a3-onos-spike a3-mnoptical-spike a3-onos-build a3-mvn-build`.
4. Verification: `docker ps -a` (no a3-* containers), `sudo ip netns list` (empty),
   `sudo ovs-vsctl show` (no bridges — devcontainer baseline was 0 bridges; only
   lab-created bridges would have been deleted, none remained after `mn -c`).

## 9. smoke.sh development notes (three real traps found by re-runs)

`smoke.sh` was developed by running it; every failure is preserved
(`/tmp/opencode/a3-spike/smoke-run-{1,2,3}.log`, copies in `06-smoke/`):

1. **Run 1 — install race**: `POST /onos/v1/applications` for the driver OAR made
   immediately after REST-ready silently failed (response was discarded); only
   `emulatorConfig` (no requiredApps) installed. Fix: captured responses + retries.
2. **Run 2 — inverted precondition**: on a fresh ONOS the base optical apps
   (`restsb`, `optical-model`, `drivers.optical`) sit in state **INSTALLED**, not
   ACTIVE, and only cascade to ACTIVE when the driver OAR is installed with
   `activate:true`. Waiting for them first deadlocks. Fix: install driver first,
   then wait for the cascade (verified manually: driver install flipped all three
   to ACTIVE within ~10s).
3. **Run 3 — mininet deletes `/tmp/*.log`**: `mininet/clean.py:71`
   (`rm -f /tmp/vconn* /tmp/vlogs* /tmp/*.out /tmp/*.log`) runs on EVERY mn
   invocation — including the `cleanup()` at the top of every example script and
   `mn -c`. It deleted the runner's log file while the runner kept serving,
   breaking a log-grep readiness check. Fix: runner log moved to
   `/opt/mininet-optical/a3-serve.log`; readiness checked over HTTP
   (`GET localhost:8080/nodes`). **Phase-5 implication: never keep state under
   `/tmp` in any container that runs mn.**

Result: **run 4 passed 6/6, `SMOKE_EXIT=0`** (`06-smoke/smoke-run-4.log`). Runs 1-3
preserved alongside as the failure record.
