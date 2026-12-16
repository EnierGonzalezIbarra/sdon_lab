# ONOS 2.7.0 southbound integration analysis (source inspection)

Source inspected: `github.com/opennetworkinglab/onos` tag `2.7.0`, commit
`a821487ebbac55f2d7703e9dc36839ae60800288` (shallow clone, VERSION file = 2.7.0).
This mirror is the one used by Mininet-Optical's own `opticalemulator/build.sh`
(it fetches `https://github.com/opennetworkinglab/onos/archive/<ver>.tar.gz`),
i.e. it is the upstream-sanctioned source location for this driver. The official
Gerrit (`gerrit.onosproject.org`) was unreachable from this host
(`OpenSSL/3.0.13: tlsv1 alert internal error`) and `github.com/onosproject/onos`
returns "Repository not found".

## 1. `org.onosproject.restsb` (REST southbound device provider) in 2.7.0

Location: `providers/rest/device/` (app id `org.onosproject.restsb`, present in the
2.7.0 image app inventory).

Mechanism (from `RestDeviceProvider.java`, `RestDeviceConfig.java`, `RestDeviceProviderUtilities.java`):

- Devices are registered through **network config**: a `RestDeviceConfig` per
  `DeviceId` subject (config factory registered on `SubjectFactories.DEVICE_SUBJECT_FACTORY`).
- Config fields: `ip`, `port`, `username`, `password`, `protocol`, `url`, `testUrl`,
  `manufacturer`, `hwVersion`, `swVersion`, `isProxy`, `authenticationScheme`, `token`.
- The provider builds `RestSBDevice` objects from the config subjects, calls
  `testDeviceConnection` (config `testUrl`), then `deviceAdded` via
  `DeviceProviderService`; subjects removed from config are removed from ONOS.
- The device-facing contract is `RestSBController extends HttpSBController`
  (`protocols/rest/api`), which includes `startServerSentEvents(DeviceId, String eventsUrl)`
  — i.e. restsb expects **RESTCONF/SSE-style** device endpoints.

Consequence: Mininet-Optical's REST shape (`/nodes`, `/links`, `/ports`, `/connect`,
`/rules`, `/monitor`, `/reset`, terminal `connect`/`turn_on` on port 8080) does NOT
match what restsb polls. Registering the emulator as a restsb device without an
adapter would fail the connection test / provide no usable device behaviour.

## 2. Historical `opticalemulator` driver vs 2.7.0

- The driver folder is **not part of the ONOS 2.7.0 tree** (`drivers/opticalemulator`
  does not exist at tag 2.7.0); the mininet-optical README instructs vendoring it into
  `onos/drivers/` and bazel-building
  `//drivers/opticalemulator/roadm:onos-drivers-opticalemulator-roadm-oar`.
- `opticalemulator/build.sh` (upstream) targets **ONOS 2.4.0** (fetched as a source
  tarball from the opennetworkinglab mirror), not 2.7.0.
- API drift check of the driver sources vs the 2.7.0 tree: every imported class and
  the exact `OchPortHelper.ochPortDescription(PortNumber, boolean, OduSignalType,
  boolean, OchSignal, SparseAnnotations)` signature, `DefaultDeviceDescription`
  7-arg constructor, `AnnotationKeys.PORT_IN/PORT_OUT/CHANNEL_ID`, `Device.Type.ROADM`
  are all present in 2.7.0 (see COMMANDS.md section 3 table). The two "integration"
  imports (`RestSBController`, `XmlConfigParser`) are unused in the driver code.
- Driver content: `OpticalEmulatorDeviceDescription.discoverPortDetails()` returns
  **6 hardcoded FLEX-grid (6.25 GHz spacing) ODU4 ports**; the REST-interaction code
  path is commented out. The driver is a device-description stub: it does not itself
  communicate with the Mininet-Optical REST API.
- The driver XML resource (`opticalemulator-roadm-drivers.xml`) defines driver name
  `opticalemulator-roadm-rest` with behaviours `OpticalDevice` +
  `DeviceDescriptionDiscovery`.
- Bazel environment facts (ONOS 2.7.0 tree): `.bazelversion` = 3.7.2; `.bazelrc`
  selects bazel-managed remote JDK11 (`@bazel_tools//tools/jdk:remote_jdk11`) and
  `--host_force_python=PY2`. Ubuntu 24.04 has **no python2 package** (no apt
  candidate), a documented risk for PY2 host rules.

## 3. `onos_rest_api` (emulatorConfig-app) — Maven route facts

- Maven bundle `org.onosproject.emulatorConfig:emulatorConfig-app:1.0-SNAPSHOT`,
  pom `<onos.version>2.0.0</onos.version>`; build plugins: maven-bundle-plugin 3.5.0
  (`Karaf-Commands: org.emulatorConfig.app`), maven-compiler 3.8.0 (source/target 1.8),
  maven-scr-plugin 1.26.0, `org.onosproject:onos-maven-plugin:2.0` (cfg/swagger/app
  goals — `app` goal produces the OAR). All artifacts verified present on Maven
  Central at the required versions (onos-api/onos-cli/onlab-osgi/onlab-misc 2.7.0,
  onos-maven-plugin 2.0).
- ONOS API surface used: only `org.onosproject.cli.AbstractShellCommand` — verified
  **still present in 2.7.0** (`cli/src/main/java/org/onosproject/cli/AbstractShellCommand.java`).
- The app registers Karaf CLI `oe-config` (scope `onos`) with commands:
  roadm/terminal config, show-links/show-roadm-links/show-terminal-links/
  show-router-links, monitor, osnr, set-gain, demo-mesh-flows, add-flow, reset,
  show-ports, demo-topo, demo-flows.
- Emulator endpoints are **hard-coded to `http://localhost:8080`**
  (`/connect`, `/monitors`, `/monitor`, `/reset`, `/ports`, `/setgain`, `/links`).
  Onos network-config push target: `http://localhost:8181/onos/v1/network/configuration`
  (ONOS itself, user onos/rocks constants in code).
- `demo-topo`/`demo-mesh-flows` push ONOS network configuration registering devices
  with subjects `rest:<ip>:<port>` and `"driver": "opticalemulator-roadm-rest"`
  (the historical driver name) — i.e. the historical chain is:
  emulatorConfig app (device registration via network config) + restsb provider +
  opticalemulator driver OAR + oe-config CLI driving the emulator REST.
- Limitation for docker-in-docker: the hard-coded `localhost:8080` only works if the
  emulator is reachable on localhost from inside the ONOS process (same netns or a
  host-networked ONOS). With a bridge-networked ONOS container the emulator is only
  reachable via the devcontainer gateway address — the Phase-5 adapter must
  parameterize endpoints.
- `fake_rest_server/` ships a python fake of the emulator REST API (used by the app
  author for testing without a live emulator).
