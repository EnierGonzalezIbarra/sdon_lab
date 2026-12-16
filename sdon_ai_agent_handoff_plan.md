# AI-Agent Handoff Plan: Reproducible ONOS-Based SDON Lab

**Document status:** Implementation specification  
**Target environment:** Single physical Linux host; Ubuntu 24.04 LTS is the reference build platform; Docker Engine + Docker Compose only; no KVM/QEMU/VM requirement  
**Research scope:** Software-Defined Optical Networking (SDON), optical QoT-aware provisioning, wavelength assignment, contention, and failure restoration  
**Intended implementers:** Multiple AI coding agents coordinated by a lead/orchestrator agent  
**Primary objective:** Deliver a working lab and a complete, auditable evidence set that can support a later scientific article.

---

## 0. Executive objective and definition of done

Build a single-host optical networking testbed in which ONOS acts as the SDN controller, Mininet-Optical provides emulated optical and packet-optical network elements, and GNPy evaluates physical-layer feasibility. A Python orchestration service will coordinate topology discovery, candidate-path evaluation, QoT admission, spectrum reservation, ONOS provisioning, fault handling, and evidence collection.

The lab is successful only when it can reproducibly execute scripted experiments and preserve the inputs, outputs, versions, event traces, configuration snapshots, and analysis artifacts for every run. A one-off demonstration in which a lightpath comes up is not sufficient.

### 0.1 Required final capabilities

1. Start and stop the complete lab from documented commands on a clean reference host using Docker Compose only; no KVM, QEMU, VirtualBox, VMware, or guest VM is required.
2. Register the optical topology with ONOS and verify the relevant devices, ports, links, and application state.
3. Establish and release an end-to-end lightpath through an ONOS-controlled southbound integration.
4. Evaluate candidate routes with GNPy before provisioning.
5. Reject or reroute a request that fails the configured QoT requirement.
6. Allocate a wavelength or spectrum slot without double allocation.
7. Support at least two routing policies and two spectrum-allocation policies, with one baseline and one QoT-aware approach.
8. Inject link and equipment faults and measure failure detection, recomputation, restoration, and service interruption.
9. Run deterministic experiments with recorded random seeds and repeatable initial state.
10. Export raw data, derived metrics, plots, configuration snapshots, software provenance, and checksums.
11. Re-run an experiment from its manifest without manual reconstruction of hidden state.
12. Produce a reproducibility package and a draft methods/results data bundle for a future paper.

### 0.2 Non-goals for the first implementation

- Electromagnetic waveform simulation or a full physical optical testbed.
- Claims of measured BER from emulated Ethernet traffic.
- Full IP/MPLS multi-layer orchestration.
- Multi-controller high availability.
- Live vendor interoperability or production equipment control.
- NETCONF, TAPI, and OpenFlow all being implemented simultaneously. Select one proven optical southbound path for the baseline; add other protocols as extensions.

### 0.3 Research integrity requirements

Every parameter must have a declared origin: vendor/datasheet, standard, GNPy example configuration, published reference, or explicitly synthetic test value. Synthetic values are acceptable for controlled experiments, but they must not be presented as measurements of deployed optical equipment.

All results must distinguish:

- **Calculated physical-layer metrics:** OSNR, GSNR, estimated pre-FEC BER, Q-factor/Q-margin, and receiver-power feasibility from the configured GNPy model.
- **Emulator/dataplane metrics:** packet connectivity, packet loss, throughput, and emulated device state.
- **Control-plane metrics:** path computation time, QoT evaluation time, ONOS provisioning time, failure detection time, and restoration time.

Do not describe GNPy-estimated BER as a BER measured from packets in Mininet-Optical. Do not describe the lab as a physical optical measurement testbed.

---

## 0.4 Mandatory Stage 0: independent environment qualification (run before lab build)

**No agent may begin the full Compose deployment until this stage has been run on the target host and its report reviewed.** The purpose is to determine whether the current Ubuntu installation can support each dependency independently, not to prove that the integrated lab works.

The deliverable is `scripts/preflight-ubuntu.sh`. Run it on every candidate machine before cloning/building the full lab, and preserve its report with the environment evaluation. It is deliberately diagnostic: it does not install host packages, enable services, load kernel modules, change firewall rules, or edit Docker configuration. It may pull images, create and remove temporary containers, create and remove a temporary network namespace/veth pair, and clone/build Mininet-Optical inside a disposable container. These operations require network access and Docker daemon access. Run as a user with Docker access and `sudo` available; the script requests privilege only for host networking checks.

```bash
chmod +x scripts/preflight-ubuntu.sh
./scripts/preflight-ubuntu.sh
```

Use `--quick` to run host/Docker checks and image/container smoke tests while skipping source installation of Mininet-Optical. The default full run performs the Mininet-Optical source-install/import test as well. Environment overrides are documented by `--help`, including `ONOS_IMAGE`, `GNPY_VERSION`, and `MININET_OPTICAL_REF`. The script writes a timestamped text report and JSON summary under `preflight-results/` (or `$PREFLIGHT_OUT_DIR`). Preserve both files.

### 0.4.1 Independent checks and interpretation

| Check | Independent test | What PASS establishes | What it does not establish |
|---|---|---|---|
| Ubuntu host | OS release, architecture, kernel | Reference OS/architecture detected | Other Ubuntu versions are not automatically unsupported; record deviation |
| Docker Engine | daemon query and disposable hello-world container | Docker can pull and run containers | Compose stack compatibility |
| Docker Compose | `docker compose version` | Compose plugin is available | Lab YAML is valid until project Compose validation |
| Linux networking | create/delete temporary netns and veth pair | Host kernel and privileges permit core Mininet primitives | OVS or Mininet-Optical works |
| Open vSwitch | module, `ovs-vsctl`, service/socket and `ovs-vsctl show` | Host OVS installation is present and responsive | OVS integration from the emulator container |
| ONOS | pull pinned image, start disposable container, poll authenticated REST endpoint | ONOS image starts and its REST API becomes responsive | Required optical apps/drivers or emulator integration |
| GNPy | fresh Python container installs pinned GNPy and imports package | GNPy and its Python dependency set install in a clean container | Correct lab equipment model or scientific validity |
| Mininet-Optical | disposable privileged Ubuntu container installs upstream project and imports `mnoptical` | Source dependencies/install/import work in a container with host kernel access | Actual topology startup, OVS dataplane, ONOS control, or host-specific port routing |

A host is **PRELIMINARILY SUITABLE** only if Docker, Compose, namespace/veth, OVS, ONOS, GNPy, and Mininet-Optical checks all pass. `--quick` cannot produce this final status because it skips the Mininet-Optical installation test. Any FAIL is a blocker to full deployment until diagnosed. SKIP is never equivalent to PASS. Warnings (for example, non-reference Ubuntu release or non-x86_64 architecture) must be reviewed and documented.

### 0.4.2 Required follow-up compatibility spike

Passing preflight is necessary but not sufficient. Before implementing the full topology, A0/A3/A4 must execute a small compatibility spike using the exact pinned versions: start ONOS; start one Mininet-Optical single-link topology; verify the emulator REST endpoint; connect the selected southbound integration to ONOS; verify device/port/link discovery; run a GNPy path request independently; and test the orchestrator's GNPy invocation. Capture logs and versions. If the Mininet-Optical container cannot safely create/clean its network objects with the chosen host networking mode, stop and revise the container design before proceeding. Never mask a failed compatibility spike by marking the preflight successful.

### 0.4.3 Evidence requirements

Commit the script and its checksum to the repository. For each candidate host, preserve `preflight-results/*.txt` and `*.json`, plus `uname -a`, `/etc/os-release`, Docker/Compose versions, OVS version/module state, image digests, and the exact script Git commit. Do not include credentials, environment secrets, or unrelated host data. Record the host label as an anonymized identifier if reports will be shared publicly.

## 1. Architecture and technical decisions

### 1.0 Mandatory deployment constraint: Docker-only, no hardware virtualization

The reference deployment MUST run directly on a Linux host using Docker Engine and Docker Compose. KVM, QEMU, libvirt, VirtualBox, VMware, Kubernetes, and a guest operating system are out of scope and must not be introduced as prerequisites. Docker containers share the host Linux kernel; the lab therefore depends on Linux network namespaces, virtual Ethernet devices, and host Open vSwitch kernel support rather than a hypervisor.

**Container placement:**

- ONOS, GNPy, the Python orchestrator, Prometheus, Grafana, and traffic-generation utilities run as ordinary Compose services.
- Mininet-Optical runs in a dedicated container built from a pinned upstream commit. It requires elevated networking privileges and, for the selected full-emulation mode, should initially use `privileged: true` and `network_mode: host`. This is an explicit lab-host trust boundary, not a least-privilege claim.
- Open vSwitch kernel support is provided by the host. Load and verify the host module before starting the emulator; do not assume a container can load an unavailable host kernel module. Mount `/lib/modules` read-only only if the chosen OVS/userspace arrangement needs module inspection.
- The emulator's REST agent must bind to a documented host interface/port. ONOS and the emulator must have a tested, deterministic route to each other. For a host-networked emulator talking to a bridge-networked ONOS container, prefer published ONOS southbound ports on the host for emulator-to-ONOS connections and a documented host-gateway address plus a published emulator REST port for ONOS-to-emulator calls. Verify this in the compatibility spike; do not hard-code a developer-specific IP.
- Do not combine `network_mode: host` with Compose `networks:` on the same service. Compose must model the emulator as a host-networked special case, while the other services use a named bridge network.
- If host networking proves incompatible with the selected Mininet-Optical revision, the agent must test a documented privileged bridge-network alternative and record the exact namespace/OVS behavior. It must not silently fall back to a VM.

**Host prerequisites:** x86_64 Ubuntu 24.04 LTS is the reference target; Linux network namespaces and veth support; Open vSwitch compatible with the host kernel; Docker Engine with Compose plugin; Python toolchain only if used for host-side validation. No CPU virtualization extensions are required.


### 1.1 Recommended architecture

```mermaid
flowchart TB
    CLIENT[Experiment client / workload generator]
    ORCH[SDON orchestrator\nPython API + RWA + state machine]
    ONOS[ONOS controller\nTopology + intents + southbound apps]
    GNPY[GNPy worker\nPhysical-layer QoT evaluation]
    DB[(SQLite\nReservations + service state)]
    EMU[Mininet-Optical\nROADMs + transponders + fibers + EDFAs]
    PKT[Emulated packet endpoints\nMininet / OVS]
    MET[Prometheus + Grafana]
    EVID[(Evidence store\nJSONL + snapshots + CSV/Parquet)]

    CLIENT --> ORCH
    ORCH <--> ONOS
    ORCH <--> GNPY
    ORCH <--> DB
    ONOS <--> EMU
    EMU --> PKT
    ORCH --> EVID
    ONOS --> MET
    EMU --> MET
    ORCH --> MET
    GNPY --> EVID
    MET --> EVID
```

**Logical responsibilities:**

- **ONOS:** centralized SDN control, network topology view, intents, and controller-facing application state.
- **Mininet-Optical:** emulated ROADMs, optical terminals/transceivers, fiber spans, amplifiers, and packet-optical dataplane.
- **GNPy:** physical-layer design and QoT computation. It evaluates optical feasibility using the configured fiber, amplifier, ROADM, spectrum, and transceiver models.
- **SDON orchestrator:** policy and workflow coordinator. It must not duplicate the optical propagation equations; it sends the candidate state to GNPy and consumes GNPy's result.
- **SQLite:** single-host transactional source of truth for reservations and experiment state in the initial implementation. ONOS remains the authority for whether a programmed intent is actually installed; the orchestrator database is the authority for the lab's wavelength reservation ledger.
- **Prometheus/Grafana:** live operational telemetry. Raw experiment records must also be persisted independently of Prometheus retention.

### 1.2 Southbound integration choice

Use **Mininet-Optical's REST-based control interface and the ONOS integration code/examples as the first compatibility candidate**. Its documentation describes a physical/optical emulator with a REST agent; its repository includes an `opticalemulator` southbound REST driver for ONOS and an ONOS REST proxy used in an OFC demonstration. The integration must be inspected, pinned, and tested against the chosen ONOS build before it is adopted.

Do not assume that Mininet-Optical is a NETCONF server, a TAPI server, or an OpenFlow ROADM. OpenFlow may be used for packet-side switches, but optical cross-connect and wavelength tuning require the optical emulator's supported control interface or an explicitly implemented adapter.

If the historical driver is incompatible with the chosen ONOS version, implement a small, versioned adapter. Record that it is a lab-specific REST adapter, not a standards-compliant NETCONF/TAPI implementation.

**Optional later workstreams:**

- NETCONF/YANG with Netopeer2 and a selected YANG model.
- OpenROADM or OpenConfig optical configuration models.
- TAPI service endpoints.

Each optional workstream needs its own conformance tests, model/version declaration, and evidence. Do not label a mock JSON endpoint as standards compliant.

### 1.3 ONOS version decision gate

Start compatibility testing with ONOS 2.7.0 as a candidate because its LTS release notes document expanded optical intents/configuration and optical device drivers. However, the published Docker image tags are old; never use the floating `latest` tag. Pin a tested image by full registry digest or build from a fixed source commit and retain the build provenance.

Before finalizing the controller version, the ONOS agent must verify that the selected release/build contains and successfully activates only the required applications and drivers. Investigate the relevant optical model, optical REST, ROADM, ODTN, OpenROADM, OpenConfig, TAPI, NETCONF, and OpenFlow applications as appropriate, but do not activate all of them indiscriminately.

Create `docs/decisions/ADR-001-onos-version.md` with:

- candidate versions/build identifiers;
- image digest or source commit;
- app names and versions;
- driver compatibility results;
- required port mappings;
- test output;
- selected version and rationale;
- known limitations.

**Hard gate:** no experimental campaign starts while controller/emulator provisioning is only partially compatible or undocumented.

### 1.4 GNPy version and integration decision gate

Use GNPy v3.0 as the initial candidate. Its current release notes require Python 3.11+ and NumPy 2.x and introduce changes to spectrum indexing, receiver-aware feasibility, and JSON output. Pin the exact GNPy tag/commit and all Python dependencies.

Do not assume the separate `oopt-gnpy-api` HTTP service is compatible with GNPy v3. Its README currently lists API v1.0.x as compatible with GNPy 2.14. For the v3 baseline, use the GNPy library directly in a dedicated worker process or invoke the supported CLI and parse its JSON output. An HTTP wrapper may be added by this project, but it must be versioned and tested as project-owned middleware.

Also account for the CLI semantics: `gnpy-path-request` performs a network design, evaluates the requests from a service file, and allocates spectrum first-come/first-served; its documented behavior is not a general online optimizer. The online orchestrator must maintain active-channel/spectrum state and evaluate each arriving request against the current state. Validate that the selected GNPy integration can represent this state correctly before using it for dynamic admission.

Create `docs/decisions/ADR-002-gnpy-integration.md` and include a small comparison of direct Python API, CLI subprocess, and any proposed REST wrapper.

### 1.5 Separation of optical physics and dataplane

Mininet-Optical has its own GN-model-based optical simulation. GNPy also computes optical physical-layer performance. Keep both model outputs separate:

- GNPy result is the admission-control result used by the algorithm.
- Mininet-Optical result is an independent emulator observation/cross-check when accessible.
- Differences are recorded, not silently corrected or averaged.
- The canonical topology and parameter sources feed both model generators.

The initial study should compare the two models on a controlled set of paths and explain any differences in assumptions, amplifier treatment, OSNR/GSNR definition, spectral loading, or receiver model.

---

## 2. AI-agent operating model

Use one lead/orchestrator agent and specialized implementation agents. Agents may work in parallel only after file ownership and interfaces are established.

### 2.1 Roles and ownership

| Agent | Responsibility | Primary owned paths | Required handoff |
|---|---|---|---|
| A0 — Lead / integration | Architecture, task order, acceptance gates, cross-component integration, ADRs | `docs/`, root integration files | Architecture decisions, dependency graph, final release checklist |
| A1 — Host/platform | Host bootstrap, container runtime, Compose, pinned images, start/stop/health commands | `infra/`, `scripts/host/`, `compose.yaml` | Clean-host setup proof and environment manifest |
| A2 — Topology/model | Canonical topology schema, source-of-truth data, converters for GNPy and emulator | `topology/`, `models/` | Schema, baseline network, generated artifacts, model provenance |
| A3 — ONOS/southbound | ONOS version/app inventory, optical driver, topology registration, intent lifecycle | `onos/`, `adapters/onos/` | Tested controller build and end-to-end provisioning adapter |
| A4 — GNPy/QoT | GNPy pin, equipment/transceiver profiles, QoT worker and validation tests | `qot/`, `models/gnpy/` | Deterministic QoT API and calibrated/synthetic profile documentation |
| A5 — Orchestrator/RWA | Request API, candidate paths, wavelength assignment, transactional reservation, provisioning state machine | `orchestrator/`, `adapters/` | Unit/integration tests and API/state-machine docs |
| A6 — Experiments/observability | Workload, traffic, faults, event schema, telemetry, evidence collection | `experiments/`, `observability/`, `evidence/` | Reproducible run commands and complete raw evidence bundle |
| A7 — Independent verifier/statistics | Independent reproduction, data validation, statistical analysis, bias/limitations review | `tests/independent/`, `analysis/`, `paper/` | Verification report and analysis notebooks/scripts |

### 2.2 Agent execution rules

1. Every task must state its inputs, outputs, owned files, dependencies, test command, and acceptance criteria.
2. Agents must inspect the existing repository before creating files; do not overwrite or reorganize unrelated material.
3. Agents must not invent successful command output, test results, compatibility claims, or version identifiers.
4. Any uncertain API or protocol behavior must be tested in a minimal spike and documented in an ADR before dependent implementation begins.
5. Pin every runtime dependency. Do not use mutable tags, unpinned Git branches, or unbounded package constraints in the final reproducibility path.
6. Use small branches/patches and merge through A0. Avoid concurrent edits to shared schemas, Compose files, or API contracts.
7. Every feature must have automated tests and at least one documented reproducible manual verification where a controller/emulator is involved.
8. Preserve command output, failure logs, and configuration snapshots. Do not delete a failed run's evidence when correcting the implementation.
9. Any change to a topology, impairment, transceiver parameter, algorithm, or dependency must change the corresponding experiment/configuration hash.
10. A0 must reject a handoff that contains code but no test, reproduction command, or limitations statement.

### 2.3 Standard task handoff template

Each agent task must be created with this structure:

```text
Task ID:
Goal:
Why it is needed:
Dependencies:
Inputs / assumptions:
Files owned:
Implementation steps:
Commands to execute:
Expected outputs:
Automated tests:
Acceptance criteria:
Evidence to retain:
Known risks / unresolved questions:
Commit / branch:
Handoff notes to A0:
```

### 2.4 Integration policy

- A0 owns the API contracts and canonical topology schema; no downstream agent may silently redefine them.
- A2 publishes versioned generated artifacts. A3 and A4 consume those artifacts rather than each creating independent topologies.
- A3 publishes an explicit adapter contract. A5 must not depend on undocumented ONOS endpoints.
- A4 publishes a typed QoT result contract. A5 must not parse human-readable console output as its primary interface.
- A6 defines experiment IDs and event schemas before A5/A4 emit events.
- A7 reproduces runs from manifests without using the original agent's shell history or private context.

---

## 3. Repository layout and reproducibility contract

Create a dedicated repository, for example `sdon-lab/`:

```text
sdon-lab/
├── README.md
├── Makefile
├── compose.yaml
├── .env.example
├── .gitignore
├── versions.lock.yaml
├── pyproject.toml
├── uv.lock
├── infra/
│   ├── onos/
│   ├── mininet-optical/       # Dockerfile, pinned checkout, entrypoint
│   ├── prometheus/
│   └── grafana/
├── scripts/
│   ├── preflight-ubuntu.sh   # mandatory standalone candidate-host qualification
│   ├── host/
│   ├── labctl
│   ├── validate/
│   └── collect/
├── topology/
│   ├── schema/
│   ├── reference-diamond.yaml
│   └── generated/
│       ├── gnpy/
│       ├── mininet-optical/
│       └── onos/
├── models/
│   ├── equipment/
│   ├── fibers/
│   ├── amplifiers/
│   ├── roadms/
│   └── transceivers/
├── emulator/
│   ├── topology/
│   ├── scripts/
│   └── adapter/
├── onos/
│   ├── apps/
│   ├── netcfg/
│   └── drivers/
├── qot/
│   ├── worker/
│   ├── schemas/
│   └── tests/
├── orchestrator/
│   ├── api/
│   ├── rwa/
│   ├── state/
│   ├── policies/
│   └── tests/
├── adapters/
│   ├── onos/
│   ├── mininet_optical/
│   └── gnpy/
├── experiments/
│   ├── catalog/
│   ├── workloads/
│   ├── faults/
│   └── protocols/
├── observability/
│   ├── prometheus/
│   └── grafana/
├── analysis/
│   ├── notebooks/
│   ├── scripts/
│   └── schemas/
├── paper/
│   ├── methods-template.md
│   ├── figures/
│   └── tables/
├── docs/
│   ├── architecture.md
│   ├── runbook.md
│   ├── data-dictionary.md
│   ├── decisions/
│   └── troubleshooting.md
└── evidence/
    ├── README.md
    └── runs/                 # generated; normally excluded from Git
```

Large raw evidence should be written to a configured evidence volume or external dataset directory, not committed indiscriminately to Git. Git must retain the code, schemas, experiment definitions, manifests, and checksums needed to identify the dataset.

### 3.1 Mandatory version lock

`versions.lock.yaml` must record at least:

- Linux distribution, release, architecture, kernel, CPU model, RAM, filesystem.
- Docker Engine and Compose versions.
- ONOS version, image reference, full `sha256` digest or source commit, build date, activated app list.
- Mininet-Optical repository URL, exact commit, container base-image digest, Python version, Mininet version, Open vSwitch version, and container privilege/network mode.
- Host Open vSwitch package/version, kernel module version/status, Linux capabilities, and relevant kernel configuration.
- GNPy tag/commit, Python version, NumPy/SciPy/NetworkX and all resolved dependencies.
- Python orchestrator dependencies and lockfile hash.
- Prometheus and Grafana image references and full digests.
- All adapter versions and API/schema versions.

Example shape (populate with values actually tested; placeholders are not valid for a release):

```yaml
schema_version: 1
host:
  os: Ubuntu 24.04 LTS
  architecture: x86_64
  kernel: REQUIRED_EXACT_VALUE
  cpu: REQUIRED_EXACT_VALUE
  ram_bytes: REQUIRED_EXACT_VALUE
runtime:
  docker_engine: REQUIRED_EXACT_VALUE
  docker_compose: REQUIRED_EXACT_VALUE
  openvswitch: REQUIRED_EXACT_VALUE
  openvswitch_kernel_module: REQUIRED_EXACT_VALUE
onos:
  version: REQUIRED_EXACT_VALUE
  image: REQUIRED_IMAGE_REFERENCE
  digest: sha256:REQUIRED_FULL_DIGEST
  source_commit: REQUIRED_IF_BUILT_FROM_SOURCE
  applications: []
mininet_optical:
  deployment: docker-compose-container
  network_mode: host
  privileged: true
  git_commit: REQUIRED_FULL_COMMIT
  python: REQUIRED_EXACT_VALUE
  mininet: REQUIRED_EXACT_VALUE
gnpy:
  version: 3.0
  git_commit: REQUIRED_FULL_COMMIT
  python: REQUIRED_EXACT_VALUE
  numpy: REQUIRED_EXACT_VALUE
orchestrator:
  git_commit: REQUIRED_FULL_COMMIT
  lockfile_sha256: REQUIRED_SHA256
```

### 3.2 Required top-level commands

Implement `scripts/labctl` (or equivalent `make` targets) with these stable commands:

```bash
./scripts/labctl doctor       # host, versions, ports, disk, privileges
./scripts/labctl build        # build/pull pinned images and Python environments
./scripts/labctl up           # start Compose services, including the privileged emulator container
./scripts/labctl status       # health and component versions
./scripts/labctl validate     # all preflight, topology, controller, QoT, dataplane checks
./scripts/labctl reset        # remove runtime state and recreate clean baseline
./scripts/labctl down         # stop lab safely
./scripts/labctl experiment list
./scripts/labctl experiment run EXPERIMENT_ID --seed SEED
./scripts/labctl collect RUN_ID
./scripts/labctl verify RUN_ID
```

All commands must return non-zero on failure, print actionable diagnostics, and support a non-interactive mode. `reset` must preserve evidence by default; deleting evidence must require an explicit separate command and confirmation.

---

## 4. Phased implementation plan

## Phase 0 — Independent environment qualification, then requirements and baseline decisions

**Owner:** A1 runs the qualification; A0 reviews and authorizes the next gate.

### Steps (strict order)

1. On the candidate Ubuntu host, run the standalone `scripts/preflight-ubuntu.sh` from this handoff (or its committed repository copy) before installing lab-specific host packages or building the full lab. Use the default full mode, not `--quick`, for a suitability decision.
2. Review every PASS/FAIL/SKIP/WARN. Resolve every FAIL and every SKIP in a mandatory check, then rerun the script. Do not proceed based on a quick run or on skipped checks.
3. Archive the timestamped text and JSON reports, host OS/kernel/architecture, Docker/Compose versions, OVS state, image digests, and script commit under `evidence/environment/<host-label>/`. Redact secrets and use an anonymized host label for shareable research artifacts.
4. If the host is preliminarily suitable, execute the small compatibility spike in Phase 1. A successful preflight alone is not authorization to build the complete lab.
5. Only after the compatibility spike passes, create the project repository and the directory structure above.
6. Create `docs/architecture.md` and the two ADRs described in Section 1.
7. Declare the initial scope: one ONOS instance, four optical sites, fixed-grid wavelength allocation, two transceiver modes, and one optical southbound integration.
8. Decide whether the first campaign models unidirectional or bidirectional connections. Do not mix them silently. Mininet-Optical's tutorial notes that its emulation API has bidirectional links/path behavior in the documented setup; record and test the exact behavior used.
9. Define the metric dictionary and event schema before implementation begins.
10. Set up branch protections, code formatting, static checks, and test automation.

### Deliverables

- `scripts/preflight-ubuntu.sh`
- `evidence/environment/<host-label>/preflight-*.txt`
- `evidence/environment/<host-label>/preflight-*.json`
- `docs/architecture.md`
- `docs/decisions/ADR-001-onos-version.md`
- `docs/decisions/ADR-002-gnpy-integration.md`
- `docs/data-dictionary.md`
- `experiments/catalog/initial-scope.yaml`

### Acceptance gate G0

The full preflight passes on the selected host with no mandatory check skipped; reports and host metadata are archived; and the compatibility spike in Phase 1 passes. A0 explicitly records the host as approved for full lab implementation. A new agent can then read the architecture, identify which component owns each function, and determine which integrations are mandatory versus optional. No unresolved architecture issue may be hidden inside an implementation task.

---

## Phase 1 — Compatibility spikes (must precede full implementation)

**Owners:** A3, A4; A0 approves decisions.

This phase prevents investing in an architecture that cannot be integrated with the selected controller, emulator, and GNPy version.

### 1A. ONOS and Mininet-Optical spike

1. Pin a candidate ONOS image/build. Do not use `latest`.
2. Start ONOS and verify the UI, REST API, CLI, and application inventory.
3. Clone Mininet-Optical at an exact commit and record the commit hash.
4. Run its smallest supported optical example independently; retain stdout/stderr and topology output. The upstream emulation tutorial demonstrates `sudo examples/simplelink.py` (or `sudo PYTHONPATH=. python3 examples/simplelink.py` when required by the checkout). Record which command works for the pinned commit.
5. Inspect the repository's `opticalemulator` ONOS integration and identify the required ONOS version, app, driver, endpoint, and device model.
6. Attempt registration of one emulated optical node and one link with ONOS.
7. Verify that ONOS sees the intended devices/ports/links and that an optical operation changes the emulator state.
8. If the historical adapter fails, isolate the failure. Either test another supported ONOS candidate or write a narrow adapter. Document the selected path in ADR-001.
9. Verify packet-side control independently using OpenFlow only if packet switches are part of the chosen topology.

### 1B. GNPy v3 spike

1. Create an isolated Python 3.11+ environment. On the Ubuntu reference host, Python 3.12 is a suitable starting interpreter.
2. Install GNPy v3.0 from a fixed tag/commit; resolve and lock dependencies.
3. Run the official example topology and one path-request service file.
4. Export JSON and CSV outputs using the documented `-o` option. A command template is:

   ```bash
   gnpy-path-request topology.json services.json \
     --equipment eqpt_config.json \
     --output evidence/spikes/gnpy-v3/path-result.json
   ```

   Also test a transmission example and retain its channel summary:

   ```bash
   gnpy-transmission-example topology.json --show-channels \
     --output evidence/spikes/gnpy-v3/transmission-result.json
   ```

   Replace the filenames with the pinned GNPy sample/config files actually selected; preserve those exact files and their hashes.
5. Add one receiver mode with `detailed_rx` and validate that the output includes receiver-aware BER/Q-margin fields.
6. Change one fiber or amplifier parameter and confirm the output changes in the expected direction.
7. Test the exact integration option planned for the orchestrator: direct Python API, CLI subprocess, or project-owned worker service.
8. Confirm how currently active channels/spectrum are represented when an additional request is evaluated.

### Deliverables

- `evidence/spikes/onos-mininet-optical/`
- `evidence/spikes/gnpy-v3/`
- compatibility matrix in `docs/decisions/`
- small automated smoke tests for both integrations.

### Acceptance gate G1

The controller can program at least one optical path in the emulator, and GNPy can produce machine-readable QoT output for a known request. The orchestrator integration contract is documented and tested. Do not proceed to full orchestration until both pass.

---

## Phase 2 — Host preparation and Docker-only deployment foundation

**Owner:** A1.

### Reference host

Use Ubuntu 24.04 LTS x86_64 as the reference platform. Minimum practical starting target: 8 vCPU and 16 GB RAM. Prefer 32 GB RAM for concurrent experiment runs and telemetry. Reserve sufficient disk for images, logs, datasets, and plots; record actual host resources in every run manifest.

### Host packages and capabilities

For the Ubuntu 24.04 reference host, begin with the following base package set (the agent must capture exact installed package versions and resolve any version conflicts with the pinned Mininet-Optical revision):

```bash
sudo apt-get update
sudo apt-get install -y \
  git curl jq make build-essential pkg-config \
  python3.12 python3.12-venv python3.12-dev python3-pip \
  iproute2 iputils-ping ethtool tcpdump sysstat psmisc lsof \
  openvswitch-switch iperf3 chrony

python3.12 --version
git --version
docker version
docker compose version
sudo ovs-vsctl show
```

Install Docker Engine and the Compose plugin using Docker's official Ubuntu instructions, then record the exact package versions. Do not install Mininet-Optical as a host-native runtime dependency: build it into the dedicated emulator image from the exact upstream commit selected in the compatibility spike. Host Open vSwitch and its kernel support remain host prerequisites.

Install and verify:

- Git, curl, jq, make, compiler/build tools.
- Docker Engine and Docker Compose plugin.
- Python 3.11 or newer, virtual-environment tooling, and `uv` (or another pinned Python lockfile workflow).
- Host Open vSwitch and kernel module support required by the pinned Mininet-Optical version.
- Linux networking tools required for diagnostics (`iproute2`, `bridge`, `ethtool`, `tcpdump`, `nsenter`, `lsns`).
- No host-side Mininet-Optical Python installation; the emulator runtime is containerized.
- `iproute2`, `ethtool`, `tcpdump`, `sysstat`, `psmisc`, `lsof`, and process inspection tools.
- Optional `chrony` or equivalent time synchronization if host time is not already disciplined.

Use the official installation instructions for the selected Docker, Open vSwitch, and Linux networking-tool versions. The agent must write exact commands and record package versions in `docs/runbook.md`; do not assume distribution package versions are compatible with the selected emulator commit.

### Runtime layout

All application components run as pinned Docker Compose services. The host supplies only the Linux kernel, Open vSwitch kernel support, Docker Engine/Compose, persistent storage, and diagnostic utilities.

- ONOS, GNPy, orchestrator, Prometheus, and Grafana run as ordinary containers on a named Compose bridge network.
- Mininet-Optical runs in its own pinned image/container. Initial compatibility configuration: `privileged: true` plus `network_mode: host`, because full emulation creates Linux network namespaces/interfaces and interacts with host OVS/kernel facilities.
- The emulator container must not receive Docker socket access. Mount only the topology, configuration, logs, and evidence paths it needs.
- The emulator REST agent must bind to a known host address/port. Configure ONOS with a host-gateway route (`host.docker.internal` mapped to `host-gateway` where supported) and publish the REST port on the host. Configure the emulator to reach ONOS through the host's published southbound port. Test both directions from inside the relevant containers.
- Do not assume `depends_on` means a service is ready. Use health checks and explicit `labctl validate` probes.
- If the selected Mininet-Optical version cannot safely operate in this arrangement, test an alternative privileged container network mode and document the kernel/namespace consequences. A VM is not an acceptable workaround for the baseline.

A reference Compose skeleton is provided below. It is illustrative: agents must verify image names, ports, health checks, mounts, and host-gateway routing against the pinned versions before treating it as executable.

```yaml
services:
  onos:
    image: ${ONOS_IMAGE:?set a pinned image reference}
    ports:
      - "127.0.0.1:8181:8181"
      - "127.0.0.1:8101:8101"
      - "6653:6653"
    networks: [control]
    healthcheck:
      test: ["CMD-SHELL", "curl -fsS http://127.0.0.1:8181/onos/v1/applications >/dev/null"]
      interval: 15s
      timeout: 5s
      retries: 20

  gnpy:
    build: ./infra/gnpy
    networks: [control]

  orchestrator:
    build: ./orchestrator
    extra_hosts:
      - "host.docker.internal:host-gateway"
    networks: [control]
    depends_on: [onos, gnpy]

  optical-emulator:
    build: ./infra/mininet-optical
    privileged: true
    network_mode: host
    volumes:
      - ./topology:/lab/topology:ro
      - ./evidence:/lab/evidence
      - ./runtime/emulator:/lab/runtime

  prometheus:
    image: ${PROMETHEUS_IMAGE:?set a pinned image reference}
    networks: [control]

  grafana:
    image: ${GRAFANA_IMAGE:?set a pinned image reference}
    ports: ["127.0.0.1:3000:3000"]
    networks: [control]

networks:
  control:
    driver: bridge
```

The `onos` example ports are illustrative and must be reconciled with the chosen ONOS image and southbound driver. Do not publish management interfaces on all host interfaces by default. If the emulator REST API is called from ONOS, publish/bind that endpoint from the host-networked emulator and configure the ONOS-side adapter to use the host-gateway address.

### Steps

1. Implement `labctl doctor` to check OS, architecture, CPU/RAM, disk, Docker/Compose versions, Docker socket access, host OVS service and kernel module, network namespace/veth support, required capabilities, Python tooling, and port conflicts. Explicitly verify that KVM is not required and do not fail if `/dev/kvm` is absent.
2. Implement Compose with pinned image references and health checks. Include a dedicated Mininet-Optical image and service; no native Mininet-Optical install step is allowed.
3. Store credentials and local overrides in `.env`; commit only `.env.example`. Add host-gateway and published-port configuration for the host-networked emulator.
4. Configure ONOS management ports and the required southbound ports, documenting every exposed port and whether it is bound to localhost or a lab network.
5. Add persistent volumes for ONOS state and monitoring where needed; ensure `labctl reset` can produce a genuinely clean experiment state.
6. Add container resource limits only after measuring baseline usage; record limits in the manifest.
7. Make log collection work before the lab contains any experimental logic.

### Acceptance gate G2

A clean reference host can execute `doctor`, `build`, `up`, `status`, and `down` using only repository instructions. No secret is committed. All images are pinned by digest. A second run produces the same service inventory.

---

## Phase 3 — Canonical topology and optical equipment model

**Owner:** A2.

The canonical model is the source of truth. It must generate the GNPy network representation, Mininet-Optical topology, and ONOS-facing inventory/configuration. Never maintain three independent topologies by hand.

### 3.1 Initial topology: four-node diamond with a chord

Use four ROADM sites:

- `R1`, `R2`, `R3`, `R4`.
- Attach at least one transceiver/terminal to each site so demands can be generated between multiple node pairs.
- Fiber spans: `R1-R2`, `R2-R4`, `R1-R3`, `R3-R4`, and `R2-R3`.
- Configure a distinct span length for every link. A suggested topology fixture is 80 km, 80 km, 100 km, 100 km, and 40 km respectively. These lengths are **synthetic experiment inputs**, not a claim about a real operator network.
- The two principal `R1` to `R4` routes are intentionally different so impairment-aware routing can choose between alternatives.

Start with fixed-grid spectrum, for example eight 50 GHz slots in a declared C-band frequency range. Use a single slot per lightpath initially. Flex-grid multi-slot allocation can be introduced only after fixed-grid RWA is correct.

### 3.2 Canonical topology schema

The schema must represent at least:

- schema version and topology ID;
- node ID, type, site label, and ports/degrees;
- ROADM degree-to-fiber mapping and add/drop ports;
- terminal/transceiver endpoints and supported modes;
- each fiber's ID, source, destination, directionality, length, fiber type, loss model, dispersion, dispersion slope, nonlinear coefficient, effective area if used, and any connector/splice margin;
- amplifier ID, location, type, gain target/range, noise figure model, and operating band;
- ROADM insertion loss/equalization assumptions;
- spectrum start/end frequencies, slot width, channel spacing, baud rate, roll-off, and guard-band policy;
- traffic endpoints and supported service rates;
- parameter provenance and uncertainty/quality label.

All physical units must be explicit in field names or schema descriptions (`length_km`, `loss_db_per_km`, `dispersion_ps_nm_km`, `frequency_hz`, `baud_rate_hz`, `gain_db`, `noise_figure_db`). Reject ambiguous units.

### 3.3 Physical parameter provenance

Use the GNPy equipment library/example data as the initial equipment baseline unless the research design selects a different published/vendor model. Copy or reference it through a pinned GNPy revision and retain its SHA-256. Record every override in a project-owned file. For fiber, EDFA, ROADM, and transceiver parameters, store:

```yaml
parameter: attenuation_db_per_km
value: REQUIRED_VALUE
unit: dB/km
source_type: gnpy_example | datasheet | standard | paper | synthetic
source_url: REQUIRED_IF_EXTERNAL
source_revision: REQUIRED_IF_RELEVANT
uncertainty: REQUIRED_DESCRIPTION
```

Do not invent `k1`, `k2`, receiver OSNR, FEC threshold, or BER parameters and then call the model realistic. If receiver data is not available, use a clearly labelled synthetic receiver profile and include a sensitivity study. The pre-FEC BER threshold must be tied to a declared FEC mode/code or labelled as an assumed test threshold.

### 3.4 Topology generation and validation

Implement:

```bash
./scripts/labctl topology validate topology/reference-diamond.yaml
./scripts/labctl topology generate --target gnpy
./scripts/labctl topology generate --target mininet-optical
./scripts/labctl topology generate --target onos
```

The `labctl` command list in Phase 2 is the minimum required interface; topology, adapter, and analysis subcommands may be added beneath it.

Validation must catch:

- duplicate IDs;
- missing or dangling endpoints;
- invalid port maps;
- asymmetric directional links where bidirectionality is required;
- unsupported spectrum frequencies/slot widths;
- amplifier placement errors;
- invalid parameter units/ranges;
- missing provenance;
- device names/ports that cannot be represented by a target adapter.

Generated output must include the source topology version and SHA-256. Add a test that regenerates all targets and fails if tracked generated artifacts differ.

### Acceptance gate G3

One source topology produces all target models. The GNPy topology loads successfully, Mininet-Optical starts with the matching graph, ONOS inventory maps the intended elements, and topology equivalence tests pass.

---

## Phase 4 — Mininet-Optical emulation and dataplane validation

**Owner:** A2 with A3.

### Steps

1. Implement a topology script that starts the four ROADM sites, optical terminals, fiber links, amplifiers, and packet-side hosts/switches required by the chosen emulation mode.
2. Expose and document the emulator REST endpoint on the lab network only.
3. Add commands to dump the live topology, node/port map, signal state, and available optical monitoring values.
4. Start with a single lightpath and validate source-to-destination signal continuity.
5. Configure a packet-side test path and verify `ping` plus a throughput tool such as `iperf3` if packet forwarding is included.
6. Verify that releasing a lightpath removes its forwarding/cross-connect state and returns its spectrum resource to the allocator.
7. Test link down/up and one equipment impairment change independently of ONOS.
8. Retain emulator topology dumps and REST request/response traces for every test.

### Important limitations to document

Mininet-Optical's documentation distinguishes pure simulation from full emulation. Full emulation uses Linux virtual interfaces and typically requires root privileges. Its tutorial also describes bidirectional behavior in the documented emulator API and notes that port mapping is a common source of integration errors. The implementation must explicitly test these semantics rather than assume independent unidirectional paths or correct ports.

### Acceptance gate G4

The optical topology starts and resets cleanly from inside the Mininet-Optical container. A test lightpath can be created, monitored, released, and recreated. The host must show no leaked namespaces, veth pairs, OVS bridges, or emulator processes after `labctl down`. The corresponding packet path works if packet forwarding is in scope. The topology and port mapping are preserved as machine-readable evidence.

---

## Phase 5 — ONOS controller and southbound integration

**Owner:** A3.

### Steps

1. Start the pinned ONOS build and record its full version/build metadata.
2. Verify UI and REST API health.
3. Activate only the required apps/providers/drivers, recording exact app identifiers and state.
4. Configure the Mininet-Optical adapter/driver using the documented API and credentials.
5. Register the optical devices and links. Verify ONOS inventory and topology via REST and CLI, not just the GUI.
6. Implement a small controller integration test: submit a path intent or the chosen ONOS provisioning operation, await completion, and verify the emulator's cross-connect/signal state.
7. Test idempotent re-submission, cancellation, timeout, southbound disconnect, and controller restart.
8. Capture ONOS REST request/response logs, event timestamps, application state, topology snapshots, and intent state.

### ONOS ownership boundary

ONOS owns the installed controller intent and its device-facing control result. The orchestrator owns admission policy, QoT gating, and its reservation ledger. Both are reconciled after every provisioning or rollback attempt. Never mark a service `ACTIVE` merely because an HTTP request returned 200; require the ONOS intent/device state and an emulator-level verification.

### Acceptance gate G5

A test request submitted through the documented controller interface produces a matching ONOS intent/state and emulator optical path. Failed or timed-out provisioning produces a clean rollback and an auditable failure event.

---

## Phase 6 — GNPy QoT engine and receiver feasibility

**Owner:** A4.

### 6.1 Model inputs

Create a reproducible model set:

- GNPy equipment library;
- topology JSON generated from the canonical schema;
- service request templates;
- spectrum definitions;
- simulation parameters;
- transceiver modes and receiver profiles;
- output schema and test fixtures.

All files must be versioned and hashed per run.

### 6.2 Modulation modes

Begin with two modes (for example QPSK and 16-QAM) with explicit baud rate, bit rate, roll-off, minimum spacing, launch/channel power constraints, and required performance criteria. The exact numeric values must be copied from a cited equipment profile or introduced as synthetic study assumptions.

For receiver-aware BER evaluation, define `detailed_rx` on the transceiver mode with:

- `k1` and `k2` BER/SNR model constants;
- `BER-threshold` in linear scale;
- `rx-ref-channel-power-dbm`;
- `snr_trx_db_0.1nm`;
- `snr_prx_db_0.1nm`.

GNPy uses these receiver parameters to calculate BER and Q-margin. A non-negative Q-margin indicates feasibility relative to the declared threshold. If valid receiver parameters cannot be sourced or calibrated, retain conventional OSNR-based feasibility and report that BER is not modelled for that profile.

### 6.3 QoT worker contract

Expose a project-owned typed interface. The exact transport may be an internal Python call, local process API, or HTTP service, but the schema must be stable. Example request:

```json
{
  "schema_version": 1,
  "request_id": "req-000001",
  "topology_id": "diamond-v1",
  "topology_sha256": "...",
  "active_services_snapshot_sha256": "...",
  "source": "R1",
  "destination": "R4",
  "candidate_path": ["R1", "R2", "R4"],
  "spectrum": {
    "center_frequency_hz": 193100000000000,
    "slot_width_hz": 50000000000
  },
  "transceiver_mode": "QPSK-32GBd",
  "directionality": "bidirectional"
}
```

Example response contract:

```json
{
  "schema_version": 1,
  "request_id": "req-000001",
  "candidate_path": ["R1", "R2", "R4"],
  "mode": "QPSK-32GBd",
  "feasible": true,
  "osnr_db": null,
  "gsnr_db": null,
  "pre_fec_ber": null,
  "q_margin_db": null,
  "received_power_dbm": null,
  "rejection_reasons": [],
  "gnpy_version": "3.0",
  "model_sha256": "...",
  "raw_result_file": "qot/result-req-000001.json"
}
```

The `null` values above are examples of fields that must be populated only when GNPy actually produces them. The implementation must not synthesize or infer unavailable metrics. Add units and metric-definition references to the schema documentation.

### 6.4 Dynamic state and CLI caveat

The online QoT check must reflect currently active channels, occupied spectrum, and the proposed new channel. This is essential because nonlinear interference and spectrum allocation depend on channel loading. Test that the same active-service snapshot yields the same result.

The `gnpy-path-request` CLI may be useful for standalone planning and batch experiments, but its documented allocation is first-come/first-served and it does not provide general optimization. Do not use it as a black-box dynamic RWA engine without proving that each request's current active-channel state is represented correctly. A4 must either implement a stateful GNPy worker around the supported library functions or prove a correct state-refresh strategy using the CLI.

### 6.5 QoT validation suite

Required tests:

1. Known reference route has stable results across repeated runs.
2. Increasing fiber attenuation does not improve received QoT for the controlled case.
3. Increasing amplifier noise figure does not improve the computed noise performance for the controlled case.
4. A higher-order modulation mode is rejected before a lower-order mode when the configured receiver feasibility requires it.
5. A receiver-power limit violation is rejected.
6. A BER threshold change changes feasibility in the expected direction.
7. A link removed from the topology cannot be selected in a new path.
8. Invalid/missing receiver parameters lead to an explicit validation error or OSNR-only mode, never a fabricated BER value.
9. GNPy JSON output is parsed and validated against a project-owned schema.
10. A model hash change is reflected in the result metadata.

### Acceptance gate G6

The QoT worker returns deterministic, typed, machine-readable results for known paths; all output metrics have clear definitions and provenance; tests confirm the expected response to controlled impairments.

---

## Phase 7 — QoT-aware orchestration, routing, and wavelength assignment

**Owner:** A5, with A3/A4 interface support.

### 7.1 Service lifecycle state machine

Implement explicit states and timestamps:

```text
RECEIVED
  -> VALIDATED
  -> CANDIDATES_COMPUTED
  -> QOT_EVALUATED
  -> RESOURCE_RESERVED
  -> PROVISIONING
  -> ACTIVE

Terminal/recovery states:
BLOCKED_INVALID
BLOCKED_NO_ROUTE
BLOCKED_QOT
BLOCKED_SPECTRUM
PROVISION_FAILED
DEGRADED
RESTORING
RESTORED
RESTORE_FAILED
RELEASING
RELEASED
```

Every transition must emit an event containing `run_id`, `request_id`, previous state, new state, reason, UTC timestamp, monotonic timestamp, and relevant component correlation ID.

### 7.2 Admission algorithm

For each arriving demand:

1. Validate endpoints, bit rate, directionality, hold time, and allowed transceiver modes.
2. Read a consistent snapshot of topology, failed resources, active services, and spectrum reservations.
3. Generate up to `K` loop-free candidate paths. Start with `K=3`; make it configurable and record the value.
4. For each candidate path, identify eligible transceiver modes and spectrum slots.
5. For each path/mode/slot tuple, ask GNPy for feasibility using the current active-channel snapshot plus the proposed channel.
6. Reject candidates that violate the declared OSNR/Q-margin/BER/receiver-power policy.
7. Apply the selected route/wavelength policy to the remaining feasible candidates.
8. Reserve spectrum transactionally in SQLite before calling ONOS. Protect against concurrent double allocation with a transaction and unique constraints/locks.
9. Submit the provisioning request through the ONOS adapter.
10. Wait for the ONOS operation and device/emulator state to converge. Apply a bounded timeout.
11. Verify the optical connection and packet dataplane as applicable.
12. Mark the service `ACTIVE` only after all checks pass. On any error, release the reservation and issue an ONOS cleanup operation; record any cleanup failure.

### 7.3 Algorithms to implement

Keep the initial algorithm set small and comparable:

**Routing**

- Baseline: shortest-path routing by hop count or declared static cost, with QoT admission after route selection.
- QoT-aware: evaluate K candidate paths and select among feasible candidates using a declared cost function, e.g. hop count plus normalized resource occupancy and QoT margin.

**Spectrum allocation**

- First-Fit: choose the lowest-frequency available slot satisfying continuity and guard-band rules.
- Least-Loaded (or another explicitly defined policy): choose the candidate route/slot with the lowest declared congestion score.

Do not call an algorithm “least congested” unless the congestion formula is documented. Preserve the exact algorithm version/configuration in every run manifest.

### 7.4 Fixed-grid first; flex-grid later

For the first working version, use a fixed grid and one slot per connection. Implement spectrum continuity along the path and prevent two active services from using the same slot on a shared link. Keep guard-band behavior explicit. Later, extend to contiguous slot blocks, variable slot width, and elastic rates.

### 7.5 Concurrency and consistency

The reservation transaction must avoid a race where two simultaneous requests both observe a free slot. Required test:

- Submit at least two requests at the same time that contend for the only available slot.
- Exactly one may reserve/provision it.
- The other must be rejected as spectrum-blocked or retry according to a declared policy.
- The evidence must show the locking/transaction result and no duplicate active slot assignment.

### 7.6 Rollback and reconciliation

On provisioning failure:

- Mark the request `PROVISION_FAILED`.
- Query ONOS and the emulator for partial state.
- Remove any partial intent/cross-connect.
- Release resource reservations only after the cleanup result is known or the resource is quarantined.
- Record all rollback actions and errors.

On orchestrator restart, reconcile database state with ONOS intents and emulator state. Do not trust stale SQLite reservations blindly.

### Acceptance gate G7

The system provisions an end-to-end service through ONOS only after QoT and spectrum checks. It rejects QoT-infeasible candidates, prevents double assignment under concurrency, cleans up failed provisioning, and restores a coherent state after restart.

---

## Phase 8 — Failure detection and restoration

**Owners:** A5 and A6.

### Fault types

Implement at least:

1. Fiber/span cut (link down).
2. EDFA failure or declared amplifier impairment (e.g. gain/noise parameter change, according to the model).
3. ROADM or terminal unavailability if the emulator supports it.
4. Controller-to-device control-channel interruption as a control-plane failure test, kept separate from an optical fiber failure.

### Fault protocol

Each fault scenario must define:

- fault ID and type;
- target resource ID;
- injection method;
- scheduled injection time or event trigger;
- hold duration;
- clear/recovery method;
- expected affected services;
- whether restoration is enabled;
- whether the fault is hidden from the routing algorithm or announced immediately;
- expected metrics and pass/fail criteria.

### Restoration sequence

1. Record `fault_injection_start`.
2. Change emulator link/equipment state.
3. Verify that ONOS receives the corresponding event or that the configured detection mechanism identifies the failure.
4. Record `fault_detected`.
5. Mark the resource unavailable in the canonical runtime state and update the GNPy input view.
6. Recompute candidate paths for affected active services.
7. Evaluate QoT for the alternate path with the current spectrum occupancy.
8. Reserve alternate resources, provision via ONOS, verify dataplane, and switch service state.
9. Release failed-path reservations only after the alternate path is active and cleanup policy allows it.
10. Record `service_restored` or `restore_failed`.
11. Clear the fault and record whether automatic reversion is enabled. Do not silently preempt an active restored path.

### Restoration measurements

Record at least:

- `t_fault_injected`;
- `t_fault_detected`;
- `t_recompute_started`;
- `t_recompute_finished`;
- `t_provision_started`;
- `t_service_restored`;
- `t_fault_cleared`.

Derive:

- failure detection time = detected − injected;
- computation time = recompute finished − recompute started;
- restoration provisioning time = service restored − provision started;
- total restoration time = service restored − injected;
- service interruption duration, measured using a defined dataplane probe or traffic test.

Use a monotonic clock for intervals and UTC wall-clock timestamps for cross-component correlation.

### Acceptance gate G8

A link-failure scenario produces an auditable event sequence and a measured restoration result. The service is not labelled restored until ONOS/emulator state and the selected service verification pass.

---

## Phase 9 — Observability, event logging, and evidence preservation

**Owner:** A6; schema approved by A0/A7.

Evidence capture is a core subsystem, not a final documentation task.

### 9.1 Run directory

Each run must have a unique ID and immutable directory:

```text
evidence/runs/<run_id>/
├── manifest.yaml
├── README.md
├── environment/
│   ├── host.json
│   ├── software-versions.json
│   ├── image-digests.json
│   └── application-inventory.json
├── inputs/
│   ├── experiment.yaml
│   ├── topology.yaml
│   ├── topology-generated/
│   ├── equipment/
│   ├── transceiver-profiles/
│   ├── traffic-workload.yaml
│   └── fault-schedule.yaml
├── logs/
│   ├── orchestrator.jsonl
│   ├── qot-worker.jsonl
│   ├── onos.log
│   ├── emulator.log
│   ├── compose.log
│   └── commands/
├── snapshots/
│   ├── onos-topology-before.json
│   ├── onos-topology-after.json
│   ├── onos-intents.json
│   ├── emulator-state-before.json
│   ├── emulator-state-after.json
│   └── reservations.sqlite
├── raw/
│   ├── requests.jsonl
│   ├── service-events.jsonl
│   ├── qot-results/
│   ├── fault-events.jsonl
│   ├── traffic-probes.csv
│   └── metrics/
├── derived/
│   ├── request-results.csv
│   ├── run-summary.json
│   └── statistics.json
├── plots/
├── report.md
└── SHA256SUMS
```

### 9.2 Manifest fields

Every `manifest.yaml` must include:

- run ID, experiment ID, start/end UTC, random seed, operator/agent identifier;
- Git commit, dirty-tree status, branch/tag;
- host and software versions, image digests;
- topology/equipment/transceiver/spectrum/config hashes;
- GNPy version and model hash;
- ONOS version, activated apps, emulator commit, adapter versions;
- routing and spectrum algorithm names/versions/parameters;
- traffic generation model, arrival process, holding-time distribution, demand size distribution, offered load;
- fault schedule and fault target IDs;
- number of warm-up events and measured requests;
- measurement interval and clock source;
- known deviations, failed checks, and excluded data.

### 9.3 Event format

Emit one JSON object per line. Minimum fields:

```json
{
  "schema_version": 1,
  "timestamp_utc": "2026-12-15T12:00:00.000Z",
  "monotonic_ns": 1234567890123,
  "run_id": "run-...",
  "request_id": "req-...",
  "trace_id": "trace-...",
  "component": "orchestrator",
  "event": "qot_evaluation_completed",
  "state": "QOT_EVALUATED",
  "topology_sha256": "...",
  "details": {}
}
```

Never put credentials, tokens, or secrets in evidence. Sanitize sensitive headers before saving HTTP traces.

### 9.4 Raw versus derived data

- Raw logs and exports are immutable after a run completes.
- Derived CSV/Parquet files and plots are generated by versioned analysis scripts.
- Each derived artifact records the raw input filenames and checksums.
- Do not manually edit CSV files used for the paper.
- Preserve failed/aborted runs with an explicit status and failure reason.
- Generate `SHA256SUMS` for every run directory and verify it during collection.
- Record Prometheus scrape configuration and retention settings; export raw time series for the experiment window because Grafana screenshots alone are not data.

### 9.5 Data dictionary

Document units and definitions for every field. Particularly important:

- OSNR reference bandwidth (e.g. 0.1 nm) and whether it is signal/noise or generalized SNR;
- GSNR definition used by the selected GNPy version;
- pre-FEC BER threshold and its FEC/profile provenance;
- Q-margin calculation and sign convention;
- spectrum-slot width, frequency, and guard band;
- offered load in Erlangs or another explicitly defined unit;
- blocking categories and denominator;
- path stretch definition;
- provisioning latency start/end events;
- restoration latency start/end events.

### Acceptance gate G9

A completed run can be understood and reanalysed without access to the agent conversation or shell history. Its checksums verify, and every reported metric has a corresponding raw record and data-dictionary definition.

---

## Phase 10 — Experimental campaign

**Owners:** A6 designs and executes; A7 reviews; A0 approves protocol before execution.

The first scientific campaign should focus on a small number of well-controlled questions rather than many loosely specified demonstrations.

### Experiment E0 — Baseline and model validation

**Question:** Does the integrated lab reproduce a stable, known service setup and a consistent QoT calculation?

Steps:

1. Reset the lab to a known state.
2. Run a fixed path/service request with a fixed wavelength and modulation mode.
3. Repeat the same evaluation without changing any inputs.
4. Compare GNPy results with Mininet-Optical's available OSNR/GSNR observations for equivalent paths and loads.
5. Record differences and explain expected model boundaries.
6. Verify ONOS topology/intent and emulator dataplane state.

Outputs: baseline model table, controller/emulator state trace, repeatability report, cross-model comparison plot.

### Experiment E1 — Impairment-aware routing

**Question:** Does QoT-aware routing avoid paths that fail the physical-layer constraints?

Factors:

- routing: shortest path versus QoT-aware K-shortest candidate selection;
- impairment: baseline versus a controlled span attenuation or amplifier noise figure sweep;
- fixed source/destination demands;
- fixed spectrum availability.

Steps:

1. Select at least two routes between the same endpoints.
2. Establish a baseline physical model.
3. Sweep one impairment parameter at controlled increments while holding all other inputs fixed.
4. Run both routing policies with identical demands and seeds.
5. Record chosen route, modulation, Q-margin/OSNR, rejection reason, and setup latency.
6. Confirm that rejected paths are actually absent from ONOS and emulator active state.

Outputs: route-choice table, impairment-versus-QoT plot, QoT-blocking rate, path-stretch comparison.

### Experiment E2 — Modulation adaptation

**Question:** How does adaptive transceiver-mode selection affect reach, spectral efficiency, and blocking?

Factors:

- fixed QPSK versus fixed 16-QAM versus adaptive mode selection;
- controlled path length/impairment;
- constant service bit rate or a declared rate mix.

Steps:

1. Define receiver mode profiles and evidence for every BER threshold and receiver parameter.
2. Run each mode on each selected path.
3. Identify the physical feasibility boundary for each profile.
4. Run adaptive selection and record the chosen mode.
5. Verify that the selected mode meets the configured Q-margin or OSNR policy.

Outputs: mode feasibility table, reach-versus-mode plot, resource consumption comparison.

### Experiment E3 — Contention and blocking

**Question:** How do route and spectrum policies affect blocking as offered traffic increases?

Factors:

- routing: baseline and QoT-aware;
- spectrum: First-Fit and least-loaded (with formula documented);
- offered load: multiple declared load levels;
- demand source/destination distribution;
- request holding-time distribution;
- fixed wavelength count.

Steps:

1. Use a seeded arrival process (Poisson is a suitable starting assumption) and a declared holding-time model (e.g. exponential); record both assumptions.
2. Express offered load as Erlangs where the chosen arrival/holding model supports it.
3. Run a warm-up period that is excluded from measurement and record its length.
4. Run the measured interval with a fixed number of requests or fixed simulated duration.
5. Classify each rejected request as no route, QoT, spectrum, or provisioning failure.
6. Repeat using paired seeds across algorithms.
7. Reset all network resources between independent replications.

Report separately:

- total blocking probability;
- QoT blocking probability;
- spectrum blocking probability;
- no-route blocking probability;
- provisioning failure rate;
- average and percentile setup latency;
- link/wavelength utilization;
- accepted traffic and carried load.

Do not combine distinct blocking causes into one number without reporting the breakdown.

### Experiment E4 — Fiber cut and restoration

**Question:** How quickly and reliably can active services be restored after a fiber cut?

Steps:

1. Provision a controlled set of active services.
2. Select a fiber link carrying at least one service.
3. Inject a link-down event using a documented emulator command/API.
4. Record detection, recomputation, alternate-path feasibility, reservation, ONOS programming, and dataplane verification events.
5. Repeat with different affected links and traffic loads.
6. Run a no-restoration baseline if useful for estimating service disruption.

Outputs: restoration-time distribution, affected-service count, restoration success rate, outage duration, path-change summary.

### Experiment E5 — Amplifier impairment/failure

**Question:** Can the QoT workflow reject or reroute paths after an amplifier becomes degraded/unavailable?

Steps:

1. Define a reproducible amplifier impairment model.
2. Apply the impairment in the canonical runtime model and emulator representation where supported.
3. Trigger GNPy recalculation.
4. Verify the feasibility decision and subsequent path selection.
5. Compare with a baseline in which the alarm is not yet known, if the experiment specifically studies detection latency.

Outputs: QoT before/after, path changes, service impact, and event timeline.

### Experiment E6 — Model consistency and sensitivity

**Question:** How sensitive are results to physical assumptions, and how closely do GNPy and Mininet-Optical agree under matched settings?

Steps:

1. Select a controlled set of single-span and multi-span paths.
2. Match wavelength, launch power, span lengths, attenuation, amplifier assumptions, and spectral loading as far as both tools permit.
3. Sweep selected parameters one at a time.
4. Compare OSNR/GSNR outputs using the same reference definitions/units.
5. Explain differences caused by model scope or implementation.
6. Perform sensitivity analysis for uncertain receiver/EDFA/fiber parameters.

Outputs: cross-model scatter plot, residual/error table, uncertainty/sensitivity plots, limitations paragraph.

### Experiment E7 — Scale-out (optional after core results)

Increase topology size and/or request rate in controlled increments. Measure controller CPU/RAM, GNPy evaluation latency, orchestrator throughput, and event volume. Clearly distinguish emulation limits from algorithmic limits.

### 10.1 Replication and statistics

- Run a pilot first to estimate variance and identify required sample size.
- Use at least 30 independent random seeds as a starting floor for stochastic experiments; increase the number if confidence intervals or power analysis require it.
- Use paired seeds when comparing algorithms so both see the same demand sequence and fault schedule.
- Choose and document a measured request count or simulation duration before running the full campaign.
- Report the number of independent replications, not just the number of service requests.
- Report means and standard deviations only where appropriate; also report medians and p95/p99 for latency distributions.
- Use confidence intervals suitable for each metric (e.g. Wilson intervals for proportions or bootstrap intervals over independent run summaries).
- Treat each run/seed as the independent experimental unit when computing uncertainty; do not inflate sample size by treating every request from one run as independent.
- Predefine exclusion criteria. Keep excluded runs and explain why they were excluded.

### 10.2 Experimental protocol files

Every experiment must be represented by a versioned YAML file, for example:

```yaml
experiment_id: E1-impairment-aware-routing
protocol_version: 1
question: Does QoT-aware routing avoid infeasible candidate paths?
topology_id: diamond-v1
algorithms:
  routing: [shortest_path, qot_aware_ksp]
  spectrum: [first_fit]
parameters:
  candidate_paths_k: 3
  impairment:
    target: link-R1-R2
    field: loss_db
    values: [BASELINE, VALUE_1, VALUE_2]
traffic:
  source: R1
  destination: R4
  bit_rate_bps: DECLARED_VALUE
  directionality: bidirectional
replication:
  seeds: [1, 2, 3]
  pilot: true
  measured_requests_per_seed: DECLARED_VALUE
metrics:
  - selected_path
  - selected_mode
  - q_margin_db
  - pre_fec_ber
  - setup_latency_ms
  - block_reason
```

The values above that say `DECLARED_VALUE` or `BASELINE` are schema placeholders. A release experiment must use concrete values and preserve them in the run manifest.

### Acceptance gate G10

Every approved experiment can be started from a single catalog ID and seed, automatically creates a complete evidence directory, and produces derived metrics through versioned scripts. A7 can reproduce at least one run independently.

---

## Phase 11 — Data analysis and scientific-article preparation

**Owner:** A7, with A0.

### 11.1 Analysis pipeline

Implement scripts/notebooks that read only the saved evidence bundle and create:

- request-level outcome dataset;
- blocking breakdowns;
- path/modulation selection summaries;
- OSNR/GSNR/Q-margin distributions;
- estimated pre-FEC BER distributions where modelled;
- setup latency distributions and percentiles;
- restoration-time distributions;
- resource utilization over time;
- fault-event timelines;
- GNPy versus Mininet-Optical model comparison;
- CPU/RAM/throughput observations where collected.

All plots must be generated by code with labels, units, legends, and source run IDs. Include confidence intervals or uncertainty bands where appropriate. Do not edit plots manually after generation.

### 11.2 Paper evidence matrix

| Potential article section | Required evidence |
|---|---|
| Testbed architecture | Architecture diagram, component/version matrix, topology export, adapter description |
| Optical network model | Fiber/EDFA/ROADM/transceiver profiles, parameter provenance, GNPy configs |
| QoT method | Detailed receiver parameters, BER threshold source, GNPy outputs, validation tests |
| RWA/admission algorithm | Algorithm version, pseudocode, configuration, reservation-state traces |
| Experimental setup | Workload model, seeds, offered load, fault schedule, host resources |
| Results | Raw request/event data, analysis scripts, plots, uncertainty intervals |
| Restoration | Fault traces, ONOS state transitions, emulator state, traffic interruption probes |
| Reproducibility | Git commit, image digests, dependency locks, run manifests, checksums, replay instructions |
| Limitations | Emulator/physics model limitations, synthetic parameters, protocol boundaries, measured-vs-computed distinction |

### 11.3 Reproducibility package

Prepare a release bundle containing:

1. tagged source commit;
2. complete version lock and image digests;
3. topology and equipment configuration;
4. experiment catalog and workload/fault definitions;
5. raw evidence for included runs;
6. derived datasets and scripts;
7. generated figures/tables;
8. checksums;
9. clean-host reproduction guide;
10. license/attribution inventory for third-party code, datasets, and diagrams.

If publication plans allow it, publish the code and evidence archive with a persistent identifier (for example, Zenodo DOI) and cite the exact archived version in the paper. Do not include secrets, private host details, or unlicensed vendor data.

### Acceptance gate G11

A7 reproduces the selected headline figures from the release bundle on a clean environment or documents any unavoidable hardware/runtime variation. The paper methods can be written from the preserved data without guessing parameter values or implementation versions.

---

## 5. Required test strategy

### 5.1 Unit tests

- topology schema validation and conversion;
- route enumeration and loop prevention;
- wavelength continuity and collision detection;
- resource reservation transactions;
- request-state transitions;
- algorithm cost function and deterministic tie-breaking;
- GNPy result parsing and unit validation;
- metrics definitions and event serialization;
- manifest generation and checksums.

### 5.2 Component tests

- GNPy known-input regression tests;
- Mininet-Optical topology start/stop and REST state tests;
- ONOS REST/app/intent lifecycle tests;
- Prometheus scrape and metrics availability tests;
- database reconciliation tests after process restart.

### 5.3 End-to-end tests

1. Happy path: valid demand -> GNPy feasible -> slot reserved -> ONOS provisioned -> service active.
2. QoT rejection: infeasible candidate -> no ONOS provisioning -> no leaked reservation.
3. Spectrum rejection: no continuous free slot -> blocked with correct reason.
4. Provisioning failure: ONOS/emulator failure -> rollback and evidence.
5. Concurrent contention: one slot -> only one successful allocation.
6. Link failure: active service -> failure detection -> feasible alternate -> restored.
7. Model change: impairment update -> QoT change -> decision change.
8. Restart: controller/orchestrator restart -> state reconciliation.
9. Repeatability: same manifest/seed -> same decision/result within declared numerical tolerance.

### 5.4 Regression policy

Any change to GNPy, NumPy, ONOS, Mininet-Optical, the canonical topology schema, or receiver profile requires rerunning the relevant regression suite. If results change, record the reason and create a new baseline; do not overwrite previous published evidence.

---

## 6. Security, operational safety, and failure handling

- Bind UI and REST management ports to localhost or an isolated lab network unless external access is explicitly required.
- Change default ONOS credentials immediately and keep secrets in environment files or a secret store excluded from Git.
- Do not expose the optical emulator's control endpoint to untrusted networks.
- Treat Mininet-Optical's required root privileges as a host-impacting capability. Run only on a disposable/test host or dedicated test host; use the least privilege supported by the emulator.
- Add explicit cleanup traps to container entrypoints and host-side `labctl` scripts. `labctl down` must stop the emulator container and clean up namespaces, virtual interfaces, stale OVS bridges, and child processes without deleting evidence. Cleanup must be scoped to resources created by this lab; never flush host-wide OVS state.
- Record every forced cleanup and partial failure.
- Use timeouts for every REST/controller operation.
- Handle controller disconnect, GNPy worker timeout, malformed model output, database failure, and disk-full conditions as explicit errors.
- Ensure a QoT worker failure results in fail-closed admission: do not provision a new optical service using stale or absent QoT data.

---

## 7. Acceptance milestones and release checklist

| Gate | Milestone | Required proof |
|---|---|---|
| G0 | Architecture frozen | Architecture, scope, API contracts, ADRs |
| G1 | Compatibility proven | ONOS-Mininet Optical smoke test; GNPy v3 QoT test |
| G2 | Host reproducible | Clean host install/start/stop; pinned images/dependencies |
| G3 | Model consistent | One canonical topology generates all target representations |
| G4 | Emulator functional | Optical path create/release and dataplane validation |
| G5 | ONOS controls emulator | Verified intent/state transition and rollback |
| G6 | QoT worker valid | Deterministic QoT/receiver-feasibility outputs and tests |
| G7 | Online RWA works | QoT gate, wavelength allocator, concurrency safety, rollback |
| G8 | Restoration works | Timed fault, detection, recomputation, restoration, evidence |
| G9 | Evidence complete | Manifest, raw data, snapshots, logs, checksums |
| G10 | Campaign reproducible | Catalogued seeded experiments and automated summaries |
| G11 | Paper package ready | Independent replay, figures, tables, methods inputs, limitations |

Release checklist:

- [ ] All acceptance gates passed.
- [ ] No floating image tags or unpinned runtime dependencies.
- [ ] Every topology/equipment/transceiver parameter has provenance.
- [ ] BER is only reported when receiver-aware GNPy parameters are configured and validated.
- [ ] All reported times use documented start/end events and monotonic measurements.
- [ ] Blocking reasons are separated.
- [ ] Restoration success is verified at the controller and emulator/dataplane layers.
- [ ] Raw evidence is immutable and checksummed.
- [ ] Analysis scripts regenerate the published tables and plots.
- [ ] A second agent independently reproduces a representative run.
- [ ] Limitations and non-physical aspects of the emulator are documented.

---

## 8. Initial task packets for agents

These task packets can be handed directly to the corresponding agents. A0 should create issues/branches with these IDs and preserve the acceptance criteria.

### TASK-A3-001 — ONOS/Mininet-Optical compatibility spike

**Goal:** Prove the selected ONOS build can control a Mininet-Optical optical node/path through a supported integration when the emulator runs in a privileged Docker container on a Linux host without KVM.

**Steps:** inspect the emulator's `opticalemulator` and ONOS REST integration; pin both repos and the emulator base image; build/run Mininet-Optical as a privileged host-networked Docker service; verify host OVS/kernel support; prove bidirectional reachability between emulator REST and ONOS southbound endpoints; identify required ONOS apps; deploy one node and one optical link; submit one provisioning action; verify ONOS and emulator state; test removal and container restart; document incompatibilities and host cleanup.

**Outputs:** ADR-001, pinned compatibility manifest, scripts, raw logs, topology/intents snapshots.

**Done when:** create and remove operations both work from a clean Compose deployment; the emulator runs only in its container; no KVM/VM is used; and `labctl down` leaves no lab-created host networking artifacts.

### TASK-A4-001 — GNPy v3 QoT/BER feasibility spike

**Goal:** Establish a GNPy v3 worker that evaluates one candidate path and exports receiver feasibility.

**Steps:** pin v3.0 and Python/dependencies; run an official reference example; create project-owned equipment/transceiver profiles with provenance; test OSNR/GSNR output; configure `detailed_rx`; test BER/Q-margin; export JSON; implement a typed result schema; compare repeat runs.

**Outputs:** ADR-002, lockfile, model configuration, worker interface, reference results, regression tests.

**Done when:** repeated identical inputs produce stable machine-readable results and the output clearly distinguishes available from unavailable metrics.

### TASK-A2-001 — Canonical four-node topology

**Goal:** Create one versioned topology schema and generate GNPy, Mininet-Optical, and ONOS-facing representations.

**Steps:** implement schema and provenance; create `R1-R2-R4` and `R1-R3-R4` alternatives plus `R2-R3` chord; define frequency grid and ports; write target converters; test generated graph equivalence.

**Outputs:** schema, `reference-diamond.yaml`, converters, generated models, topology validation tests.

**Done when:** all generated topologies load and refer to matching node/link/port IDs.

### TASK-A5-001 — QoT-aware RWA orchestrator

**Goal:** Provision requests through ONOS only after QoT and spectrum checks.

**Steps:** define request/result schemas with A0/A4; implement K-shortest/simple-path candidates; implement First-Fit; implement SQLite reservation transaction; call GNPy; provision through A3 adapter; verify intent/emulator state; implement rollback and restart reconciliation.

**Outputs:** orchestrator API, state-machine docs, database schema/migrations, tests, sample request traces.

**Done when:** happy path, QoT block, spectrum block, provisioning failure, concurrency, and restart tests pass.

### TASK-A6-001 — Evidence and experiment harness

**Goal:** Make every run self-describing and automatically collect raw evidence.

**Steps:** implement run IDs, seed handling, manifests, JSONL event schema, state snapshots, command logging, Prometheus export, derived metrics, and checksums; define E0–E5 experiment files.

**Outputs:** `labctl experiment`, run directory writer, data dictionary, sample complete run, evidence verification command.

**Done when:** an experiment run can be replayed and verified from its manifest without manual reconstruction.

### TASK-A7-001 — Independent reproducibility and statistics audit

**Goal:** Verify a run independently and prevent unsupported scientific claims.

**Steps:** use only the repository/release bundle; recreate the environment; rerun E0 and one comparative experiment; verify checksums and output data; inspect units/definitions; assess sample size and confidence intervals; flag computed-versus-emulated metrics; produce limitations review.

**Outputs:** independent reproduction report, statistical analysis scripts, issue list, article evidence matrix.

**Done when:** at least one representative result is independently regenerated and every limitation is documented.

---

## 9. Source references and technical notes

The agents must re-check these sources at implementation time and preserve the exact commit/tag/documentation revision used. The links below provide the initial technical basis; they are not substitutes for version-pinned tests.

1. **Mininet-Optical overview and interfaces:** https://mininet-optical.org/README.html  
   Describes its GN-model-based physical simulation, optical dataplane, REST agent, and ONOS integration-related repository components.
2. **Mininet-Optical architecture:** https://mininet-optical.org/architecture.html  
   Describes optical nodes/links, emulation and control-plane architecture.
3. **Mininet-Optical installation walkthrough:** https://mininet-optical.org/walkthrough.html  
   Documents the Mininet prerequisite, `make depend`, `make install`, and a simple optical topology smoke test.
5. **Mininet-Optical tutorial:** https://mininet-optical.org/tutorial.html  
   Distinguishes simulation and full emulation modes and documents practical control/monitoring behavior.
5. **ONOS 2.7.0 release announcement:** https://opennetworking.org/news-and-events/blog/onos-v2-7-0-lts-release-adds-features-and-optimization-enhancements/  
   Notes expanded optical intent/configuration support and optical drivers in that release.
6. **ONOS repository:** https://github.com/opennetworkinglab/onos  
   Provides current source-tree information and application inventory. The GitHub repository is described as a mirror; use the project's authoritative source/release process when building from source.
7. **ONOS Docker image tags:** https://hub.docker.com/r/onosproject/onos/tags/  
   Shows that published tags are old; pin the full digest and validate the selected build.
8. **GNPy releases:** https://github.com/Telecominfraproject/oopt-gnpy/releases  
   GNPy v3.0 release notes describe the Python 3.11+/NumPy 2.x requirements and receiver-aware QoT changes.
9. **GNPy JSON input model:** https://gnpy.readthedocs.io/en/master/json.html  
   Documents equipment, transceiver modes, `detailed_rx`, BER threshold, and Q-margin inputs.
10. **GNPy CLI options:** https://github.com/Telecominfraproject/oopt-gnpy/blob/master/docs/cli_options.rst  
   Documents path requests, output export, spectrum allocation behavior, and the CLI's first-come/first-served semantics.
11. **GNPy API project:** https://github.com/Telecominfraproject/oopt-gnpy-api  
    Its compatibility table currently lists API v1.0.x with GNPy 2.14; re-check before using it with another GNPy release.
12. **OFC 2020 Mininet-Optical/ONOS demonstration:** https://doi.org/10.1364/OFC.2020.M3Z.9  
    Provides a published precedent for packet-optical emulation under ONOS control.

---

## 10. Recommended execution order

Do not let all agents start coding the complete system simultaneously. Execute in this order:

1. A1 runs `scripts/preflight-ubuntu.sh` on the candidate Ubuntu host; A0 reviews the reports and rejects unsuitable hosts.
2. A3/A4/A1 run the small compatibility spike on a host that passed preflight.
3. A0 freezes scope, contracts, and evidence schema based on the compatibility results.
4. A1 builds the pinned host/runtime foundation.
5. A2 creates the canonical topology while A1 completes the runtime.
6. A2/A3 validate Mininet-Optical and ONOS provisioning.
7. A4 completes GNPy QoT and receiver feasibility.
8. A5 implements orchestration against the frozen A3/A4 contracts.
9. A6 integrates telemetry/evidence before large experiment runs.
10. A0 runs G0–G9 integration gates.
11. A6 executes E0 and pilot runs; A7 audits the results.
12. A0 approves the full campaign; A6 runs E1–E6.
13. A7 independently regenerates selected outputs and packages the publication evidence.

**Final handoff condition:** the implementation is not complete when the lab starts. It is complete when the lab can be reset, rebuilt, validated, run with a declared experiment and seed, and independently reproduced from the preserved evidence package.
