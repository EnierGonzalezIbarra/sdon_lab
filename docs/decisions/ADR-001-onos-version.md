# ADR-001: ONOS version and southbound integration path for Mininet-Optical

- Status: **Draft** (TASK-A3-001 spike output; for orchestrator review)
- Date: 2026-12-16
- Deciders: A3 spike subagent (proposer), orchestrator (approver)
- Evidence: `evidence/spikes/onos-mininet-optical/` (COMMANDS.md reproduces every step)

## Context

The lab needs an SDN controller that can represent a Mininet-Optical optical network
(ROADM/terminal nodes, WDM links, channels) and, ideally, drive path/compute operations
against it. Mininet-Optical's own ONOS integration assets target **ONOS 2.4.0**
(`opticalemulator/build.sh`), via two components:

1. `drivers/opticalemulator/roadm` — a bazel-built OAR registering driver
   `opticalemulator-roadm-rest` (device-description stub: 6 hardcoded FLEX-grid ODU4
   ports; no live emulator communication in the driver itself).
2. `onos_rest_api/` — a Maven OAR (`emulatorConfig-app`) providing the `oe-config`
   Karaf CLI that pushes ONOS network configuration and drives the emulator's REST API
   (`http://localhost:8080`, hard-coded).

Question: can **pinned ONOS 2.7.0** (`onosproject/onos:2.7.0`) run this historical
stack against a pinned Mininet-Optical emulator in docker-in-docker, and if not, what
is the minimal path forward?

## Pinned artifacts (all verified in this spike)

| Artifact | Pin | Verification |
|---|---|---|
| ONOS image | `onosproject/onos:2.7.0`, digest `sha256:bc844aaafd64e6b3834c7043bad83fa1eecc6afb6984e9b4887c12e1a307a7c2` | `01-onos-inventory/` (digest match; Karaf 4.2.9, Zulu OpenJDK 11.0.8, 169 base apps) |
| ONOS source | `github.com/opennetworkinglab/onos` tag `2.7.0` = commit `a821487ebbac55f2d7703e9dc36839ae60800288` (official gerrit.onosproject.org unreachable: TLS `tlsv1 alert internal error`; this mirror is what upstream `build.sh` itself fetches) | shallow clone; VERSION=2.7.0 |
| Mininet-Optical | `7ba048f4b91413baf1e0e916fa4d2bc3d963bea7` (2023-07-06, upstream master HEAD at brief time) | asserted in emulator container (`02-mininet-optical/versions.txt`) |
| Mininet | `6eb8973c0bfd13c25c244a3871130c5e36b5fbd7` (2023-09-16 master HEAD, pulled by Mininet-Optical install) | `02-mininet-optical/versions.txt` |
| Driver OAR (built here) | `onos-drivers-opticalemulator-roadm` 2.7.0, built from vendored `opticalemulator/` at the Mininet-Optical pin against the ONOS 2.7.0 tree | `05-onos-emulator-integration/artifacts/opticalemulator-roadm.oar`; bazel logs 1-4 in `04-integration/build-logs/` |
| emulatorConfig OAR (built here) | `org.onosproject.emulatorConfig:emulatorConfig-app:1.0-SNAPSHOT`, built with `<onos.version>` bumped 2.0.0→2.7.0 (only change) | `05-onos-emulator-integration/artifacts/emulatorConfig-app-1.0-SNAPSHOT.oar`, `pom-patched-onos270.xml`; `04-integration/build-logs/mvn-build.log` |

Both OARs install and reach state **ACTIVE** on ONOS 2.7.0
(app ids 174/175; `bundle:list` shows both Active — `05-onos-emulator-integration/`).

## Required ports / network facts

| Port | Holder | Note |
|---|---|---|
| 8181 | ONOS REST (web) | adapter + netcfg push |
| 8101 | ONOS Karaf SSH console | `oe-config` access (password auth onos/rocks; pubkey rejected by this image's sshd; modern clients need `-o HostKeyAlgorithms=+ssh-rsa`) |
| 8080 | Mininet-Optical REST | **binds `localhost` only** (`mnoptical/rest.py`) — loopback-only |
| 6653 | ONOS OpenFlow (not bound by default in this config) / Mininet default controller | collision found: publishing 6653 breaks `mn` default controller; optical runs need no controller (`controller=[]`) |

## Findings

1. **Emulator standalone: works.** Official `examples/simplelink.py test` passes on
   Ubuntu 24.04/python 3.12 after two documented container-local fixes (mininet
   `pep8`→`python3-pep8`; PEP 668 opt-out). OSNR telemetry (48.4 dB @ 191.35 THz) and
   pingAll 0% loss captured (`02-mininet-optical/simplelink-test-run.log`).
2. **Historical driver builds and loads on 2.7.0.** Bazel analysis resolves the full
   driver graph against 2.7.0 (no API drift — every imported class/signature exists,
   COMMANDS.md §3). Only blockers were host-era tooling, fixed without source changes:
   gcc install, then `--extra_toolchains=@rules_python//python:autodetecting_toolchain_nonstrict`
   (ONOS 2.7 `.bazelrc` forces PY2 host tools; noble has no python2).
3. **emulatorConfig-app builds and loads on 2.7.0** with a one-line pom bump (its only
   ONOS API dependency, `AbstractShellCommand`, is unchanged).
4. **Connectivity**: ONOS must run `--network host` (or otherwise share a netns with the
   emulator) for the historical `localhost:8080` hard-codes to work. With ONOS on the
   default bridge, the emulator REST is unreachable (connection refused; loopback bind).
   Matrix with raw outputs: `03-connectivity/`, COMMANDS.md §7c.
5. **Live CLI integration works**: from inside ONOS 2.7.0, `oe-config show-nodes /
   show-links / show-ports` read the live emulator topology over REST
   (`05-onos-emulator-integration/oe-config-read-only.txt`).
6. **Autonomous device control does NOT work** — the core incompatibility:
   `oe-config demo-topo` registers `rest:127.0.0.1:900x` devices in ONOS netcfg, but
   restsb's `testDeviceConnection` gets `Connection refused` (nothing on those ports;
   emulator is on 8080) and, even if reachable, restsb expects RESTCONF/SSE-style
   endpoints (`RestSBController.startServerSentEvents`) while the emulator speaks
   mininet-optical's own dialect (`/nodes`, `/links`, `/connect`, `/monitor`, ...).
   Result: 0 devices, 0 links in ONOS (`onos-state-after-demo-topo.txt`,
   `onos-log-restsb.txt`, COMMANDS.md §7e). `oe-config` is a manual CLI driver, not a
   control loop.
7. **API drift worth recording**: app install moved from `POST /onos/v1/applications/install?url=`
   (1.x; now 405) to `POST /onos/v1/applications` with JSON body `{"url":...,"activate":true}`.
   Netcfg delete path is `/onos/v1/network/configuration/devices/<subject>` (class key
   `devices`, plural).

## Decision (proposed)

**Keep ONOS 2.7.0** (pinned image above) as the lab controller. Do **not** attempt to
make restsb poll Mininet-Optical directly.

**Southbound path: a thin translation adapter** (`adapters/onos/`), because:

- The emulator's REST API is complete and proven (config, rules, monitors, OSNR).
- ONOS 2.7.0's optical stack (optical-model, drivers.optical, restsb, optical-intents)
  is present and loads the historical driver; what is missing is only a component that
  (a) exposes the emulator to ONOS as real devices/links and (b) translates ONOS
  optical intents/paths into emulator REST calls.

Adapter sketch (details in `adapters/onos/README.md`):

- **Ingress (emulator → ONOS):** adapter reads emulator `/nodes` + `/links`, maps each
  ROADM/terminal to an ONOS `Device` (via a small custom device provider or by feeding
  `opticalemulator-roadm-rest` driver descriptions) and each OpticalLink/span to a
  `Link`; keeps them in sync (poll or webhook-free diffing).
- **Egress (ONOS → emulator):** adapter subscribes to ONOS optical path/intent results
  (or exposes a narrow REST/RPC the lab planner calls) and executes them as emulator
  REST calls (`/connect?node=&port1=&port2=&channels=`, `/setgain`, `/monitor`,
  `/turn_on`), exactly the calls `oe-config` already makes — proven working in §5 above.
- **Deployment:** ONOS `--network host` + emulator `--network host` on the same host
  (the proven pattern), or a user-defined docker network with the emulator's bind
  address patched (`make_server('localhost',...)` → configurable) — the adapter should
  take base URLs as configuration, never hard-coded localhost.

## Known limitations / risks

- The historical `opticalemulator` driver is a **stub** (hardcoded 6-port descriptions,
  REST path commented out). Real port/channel discovery must come from the adapter, not
  the driver, unless the driver is extended.
- `oe-config` hard-codes `localhost:8080` / `localhost:8181` and onos/rocks; usable only
  in the shared-netns pattern and only as a debugging/CLI tool, not as the adapter.
- ONOS 2.7's bazel build requires the non-strict python toolchain flag on python3-only
  hosts; a future ONOS upgrade removes this workaround naturally.
- Mininet-Optical is upstream-dormant (last commit 2023-07-06 at pin); python 3.12
  compatibility was verified empirically here, not upstream-guaranteed.
- Port 6653 discipline: anything publishing 6653 on the shared netns breaks mininet's
  default controller; optical topologies should run with `controller=[]`.

## Alternatives considered

1. **ONOS 2.4.0 (upstream build.sh target)** — rejected: lab baseline pins 2.7.0; the
   spike shows the 2.4-era artifacts build/run unchanged on 2.7.0, so no downgrade is
   needed.
2. **restsb with a fake RESTCONF shim in front of the emulator** — rejected: restsb's
   device model (SSE event streams, RESTCONF datastores) is a much larger surface to
   emulate than a purpose-built translation adapter; no evidence any upstream project
   did this.
3. **Bazel-only driver route without emulatorConfig-app** — insufficient alone: the
   driver is a description stub; something must still push netcfg and drive the
   emulator (that is the adapter's job).

## References

- `evidence/spikes/onos-mininet-optical/COMMANDS.md` (full reproduction log, §0-§8)
- `evidence/spikes/onos-mininet-optical/04-integration/onos-2.7-southbound-analysis.md`
- `evidence/spikes/onos-mininet-optical/smoke.sh` (re-runnable verification)
- `adapters/onos/README.md` (interface sketch)
