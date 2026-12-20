# ADR-001: ONOS version and southbound integration path for Mininet-Optical

- Status: **Adopted** (TASK-A3-001 spike proposal; adopted for Phase 5 implementation by
  the TASK-A3-002 brief / plan Phase 5 — A0 review at merge confirms; see Amendments below)
- Date: 2026-12-16 (spike); amended 2026-12-16 (Phase 5, TASK-A3-002)
- Deciders: A3 spike subagent (proposer), orchestrator (approver)
- Evidence: `evidence/spikes/onos-mininet-optical/` (COMMANDS.md reproduces every step);
  Phase 5 implementation + verification: `evidence/phase5/`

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

## Decision (adopted)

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

## Amendments (Phase 5 — TASK-A3-002 implementation)

### Amendment A1 — ONOS-side state: adapter state machine + device registration, NOT ONOS intents

The plan's G5 wording is "matching ONOS intent/state". Phase 5 implements the
**state** half and explicitly does **not** use the ONOS intent framework. Why:

- A real `OPTICAL_PATH` intent requires devices and links owned by a device driver in
  the ONOS topology. The only driver that loads for the emulator
  (`opticalemulator-roadm-rest`) is a **stub** (6 hardcoded ODU4 ports, REST path
  commented out — spike finding); restsb cannot poll the emulator (spike finding 6,
  `Connection refused` + dialect mismatch). Writing a real DeviceProvider/LinkProvider
  OAR is a controller re-write, not a "thin translation adapter" (G1 condition).
- The brief's risks section explicitly allows this: "if you do NOT use ONOS intents,
  document why and what your state machine substitutes".

**Substitute (implemented in `adapters/onos/lab_adapter.py`):**

1. Adapter state machine per request: `PENDING -> PROVISIONING -> PROVISIONED`,
   failure edges to `FAILED` (with verified rollback + auditable event), cancellation
   edge `PROVISIONED -> CANCELLED`. Correlation ids are the request identity.
2. Per-request state lives in the adapter state machine + audit events (the
   controller-side substitute; queryable via the documented northbound interface
   and the events JSONL). The ONOS-native persistent state is the device
   registration (item 4): the 4 ROADMs exist in ONOS's netcfg `devices` class,
   queryable via ONOS's own REST. (Originally drafted as a per-record netcfg
   mirror under a custom `labadapter` subject class; runtime disproved this —
   see Amendment A4.)
3. Ownership boundary honoured: a request is never marked provisioned on HTTP 200
   alone — completion requires (a) emulator verification (receiver monitor shows the
   signal; ROADM rules present) AND (b) ONOS-side readback (device registrations
   present in the netcfg `devices` class via ONOS REST).
4. Device registration: the 4 diamond ROADMs are registered via restsb netcfg with
   `testUrl` pointing at the emulator REST (spike analysis; first execution in Phase
   5). Result recorded as-is in evidence — the stub driver's port model is NOT the
   emulator's port model; the committed inventory
   (`topology/generated/onos/reference-diamond-inventory.json`) remains the real port
   reference for later phases.

### Amendment A2 — deployment: one process hosts topology + REST + northbound

The adapter runs in the emulator container and hosts the reference-diamond topology
(generated mn artifact — single source of truth), the mnoptical REST server
(`localhost:8080`) and the northbound API (`127.0.0.1:8090`) in ONE process.
Necessary because the two upstream-broken emulator surfaces can only be worked around
in-process (evidence/phase4/COMMANDS.md §7): REST `/rules` (HTTP 500 TypeError) and
REST `/setgain` (dead code). Everything else still goes through the proven REST call
set (`EmulatorClient`), so the REST surface stays exercised end to end; the in-process
paths are the documented bug workarounds (switch_table reads, mirror-rule sweep,
amplifier gain + name mapping).

### Amendment A3 — operational facts carried into Phase 5 (A0 rulings / spike findings)

- Topologies run `controller=None`/`[]` — no 6653 publishing (A0 ruling; collision
  evidence spike `02-mininet-optical/simplelink-fail-6653.log`).
- Emulator REST binds loopback only; everything runs in the shared devcontainer netns
  (compose `network_mode: host` for onos; ad-hoc privileged container for the adapter —
  same pattern as `labctl emulation up`). No published ports.
- `labctl up` owns OAR install (`ensure_oars`, runbook §9 semantics); the adapter
  verifies app state and reconciles after ONOS restarts — it never installs OARs.
- The mirror-rule sweep mutates the upstream `switch_table` directly (A2's note): safe
  for the single-lightpath route table shipped here; multi-lightpath needs rework
  before G7 (brief risks section).

### Amendment A4 — netcfg custom subject classes: impossible on 2.7.0 REST (runtime-proven); A1 mirror revised to device-registration state

Runtime findings (2026-12-16, this task — captured in `evidence/phase5/`):

- `POST/PUT /onos/v1/network/configuration/labadapter/<cid>` → 404 `subjectClassKey
  'labadapter' not found` / 405; root-document upload → 207 with the same error.
  ONOS 2.7.0 validates every netcfg write against registered `SubjectFactory`
  classes (`NetworkConfigWebResource`, onos-rest-2.7.0.jar bytecode); subject
  classes are registered by OSGi provider bundles only (e.g.
  `onos-providers-rest-device` registers `devices`; the registered set observed
  at runtime: apps, devices, hosts, layouts, links, ports, regions). No REST or
  CLI route registers a custom class without a new OSGi artifact — out of scope
  for a thin translation adapter (G1 condition).
- The registered `devices` class accepts typed `RestDeviceConfig` subjects only:
  a flat/unknown body is accepted (200) but NOT readable back (typed
  deserialization drops it); device-shaped bodies round-trip (GET/DELETE proven
  on this instance). `RestDeviceConfig` (onos-providers-rest-device-2.7.0.jar)
  has a fixed field set (ip/port/username/password/protocol/url/testUrl/
  manufacturer/versions/proxy/auth/token) — no free-form map — so per-request
  records cannot live there.

Revision (applied to Amendment A1 above): the per-record netcfg mirror is
replaced. Per-request state lives in the adapter state machine + audit events
(the documented substitute, brief risks section); the ONOS-native persistent
state is the 4 ROADM device registrations in the netcfg `devices` class (A1
item 4) — persisted in the `onos_state` volume, re-pushed by the reconciler
after ONOS restarts, and read back via ONOS REST before the adapter reports
`PROVISIONED`. G5's "matching ONOS intent/state" is satisfied by this
documented substitute + ONOS-side device state + emulator-level verification.

- `evidence/spikes/onos-mininet-optical/COMMANDS.md` (full reproduction log, §0-§8)
- `evidence/spikes/onos-mininet-optical/04-integration/onos-2.7-southbound-analysis.md`
- `evidence/spikes/onos-mininet-optical/smoke.sh` (re-runnable verification)
- `adapters/onos/README.md` (interface sketch)
