# Environment evaluation — host label: codespaces-01

**Evaluation date:** 2026-12-16 (UTC)
**Evaluator:** A0 (lead/orchestrator agent)
**Decision:** User approved proceeding on this host with the deviations recorded below (2026-12-16).

## Host identity

| Item | Value |
|---|---|
| Host label (anonymized) | codespaces-01 |
| Platform | GitHub Codespace devcontainer ("Docker + Full VM QEMU" devcontainer config, `privileged: true`, docker-in-docker feature) |
| OS | Ubuntu 24.04.5 LTS (Noble), x86_64 |
| Kernel | 6.8.0-1073-azure #82~22.04.1-Ubuntu SMP (shared host VM kernel; no /lib/modules shipped in devcontainer) |
| CPU / RAM / disk | 4 vCPU / 15.6 GiB RAM / ~26 GB free (at evaluation time) |
| Docker Engine | 29.10.2-1 (API 1.57), docker-in-docker |
| Docker Compose | v2.40.3 |
| Open vSwitch | 3.3.9 (openvswitch-switch 3.3.9-0ubuntu0.24.04.1), kernel datapath verified working |
| ONOS candidate image | onosproject/onos:2.7.0, digest sha256:bc844aaafd64e6b3834c7043bad83fa1eecc6afb6984e9b4887c12e1a307a7c2 |
| Python baseline image | python:3.11-slim, digest sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34 |
| Pre-flight script commit | 29b32fa (scripts/preflight-ubuntu.sh v1.0.1) |

## Deviations from the plan's reference environment

1. **Not a physical host.** The plan targets a single physical Linux host; this is a
   GitHub Codespace devcontainer running Docker-in-Docker. The devcontainer is configured
   `privileged: true`, so nested privileged containers (required by Mininet-Optical full
   emulation) are permitted. Container `network_mode: host` refers to the devcontainer's
   network namespace, not a physical host; ONOS-to-emulator routing must be validated in
   the compatibility spike (Phase 1) rather than assumed.
2. **Resources below plan minimum.** Plan minimum is 8 vCPU / 16 GB RAM (32 GB recommended);
   this host has 4 vCPU / 15.6 GiB. Consequences: single ONOS instance and small topologies
   only; the optional scale-out experiment (E7) is out of scope on this host. All runs must
   record actual host resources in their manifests (plan §9.2).
3. **OVS kernel module load workaround.** The host kernel rejects the stock
   `openvswitch.ko` and dependency modules (`nf_conncount`, `nsh`) with `-EINVAL` because its
   BTF validation fails on their BTF sections (`BPF: Invalid name_offset` →
   `failed to validate module ... BTF: -22`). BTF is debug metadata only; loading
   BTF-stripped copies of the modules (verbatim from the installed
   `linux-modules-6.8.0-1073-azure` package, sections removed with objcopy) loads cleanly and
   the kernel OVS datapath was verified (`ovs-dpctl` system datapath created and removed).
   The tested, idempotent load procedure is **`scripts/host/load-ovs-kernel-modules.sh`**
   (committed; includes a dataplane readiness probe). It must be re-run after any Codespace
   VM restart, before any emulation work. Known quirk (observed 2026-12-16): the first OVS
   bridge add immediately after a cold module load can transiently fail with EINVAL; the
   script's probe retries and the bridge succeeds on retry. This is an environment
   workaround, not a change to OVS behavior; it must be disclosed in any publication
   describing this testbed.
4. **Host packages installed before the qualifying preflight run.** The first preflight
   attempt (report `preflight-20261216T022934Z.txt`, kept as evidence) FAILed on missing
   `python3`, `lsmod`/`modprobe` (kmod) and `ovs-vsctl`. Per Phase 0 step 2 these FAILs were
   resolved by installing `python3`, `kmod`, `openvswitch-switch`,
   `linux-modules-6.8.0-1073-azure` (all standard Ubuntu 24.04 packages from the plan's
   Phase 2 list), and the script was rerun. No lab-specific software was installed.
5. **Preflight script fix.** `ovs-vsctl show` requires privileges on any standard Ubuntu
   install (root-owned OVSDB socket). The script (v1.0.1, commit 29b32fa) now uses the same
   non-interactive `sudo -n` pattern for the OVS DB check that it already used for the
   namespace check.

## Preflight run history

| Attempt | Report | Outcome |
|---|---|---|
| 1 | preflight-20261216T022934Z.txt | Interrupted/killed: host lacked python3, kmod, OVS; no JSON verdict produced (script requires python3 for the JSON summary). Kept as evidence of the FAILs that were resolved. |
| 2 | (see preflight-*.txt / *.json in this directory) | Qualifying run after host fixes. |

## Notes for downstream phases

- The OVS module load is not persistent across VM restarts; `labctl doctor` (Phase 2) must
  check for it and `scripts/host/` must provide the load procedure.
- Docker-in-Docker means the lab's "host" is the devcontainer; published ports are reachable
  from within the devcontainer and from the Codespace forwarded-ports layer. The emulator
  REST endpoint and ONOS southbound ports must be tested from inside their respective
  containers during the compatibility spike.
- 4 vCPU is shared between ONOS (JVM heap), the emulator container, and any experiment
  traffic; expect contention. Telemetry (Prometheus/Grafana) should run with modest retention.
