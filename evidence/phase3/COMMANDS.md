# evidence/phase3/COMMANDS.md — TASK-A2-001 reproduction commands

Branch `a2-topology` (worktree `/workspaces/sdon_lab-wt/phase3-a2`), base commit
`957ee6d`. All commands run from the repo root unless noted. Every command below
was executed as-is; outputs are in the sibling numbered directories.

## 0. Setup / host qualification — `00-setup/`

```bash
./scripts/labctl doctor > evidence/phase3/00-setup/01-doctor.log 2>&1   # DOCTOR_EXIT=0, DOCTOR RESULT: PASS
```

Host tooling for the test suite (recorded in `00-setup/02-host-tools.log`, per
runbook §7 convention): repaired a stale interrupted dpkg (`sudo dpkg --configure -a`,
safe: preflight never runs host apt/dpkg), then `apt install python3-yaml python3-pytest`
(6.0.1 / 7.4.4). No pip, no venv, no host-native GNPy/mininet installs.

## 1. Canonical validation + generation — `02-validate/`

```bash
./scripts/labctl topology validate topology/reference-diamond.yaml
./scripts/labctl topology generate --target gnpy
./scripts/labctl topology generate --target mininet-optical
./scripts/labctl topology generate --target onos
```

All exit 0. Fixture sha256 `99f43c45e2bc51d3b50d0934f441a376f132e3fe5eeb66a070417c5d65b8c9c7`
(= `topology/reference-diamond.yaml`); per-artifact hashes printed by the generator
and re-listed in `07-artifact-hashes/01-sha256sums.log`.

## 2. Test suite — `03-tests/`

```bash
python3 -m pytest topology-tests/ -v        # 33 passed
```

Covers: validation negative matrix (one mutation per plan §3.4 rule class +
positive control), cross-target ID equivalence (GNPy uid rules / mn graph JSON /
ONOS inventory / shared source sha256), regeneration drift (byte-identical
regeneration + determinism + a deliberately corrupted artifact proving the
drift test can fail).

## 3. GNPy load + design — `04-gnpy-load/` (inside the BUILT `sdon-lab/gnpy:local` image; never rebuilt)

```bash
docker run --rm -v "$PWD:/lab/repo:ro" --entrypoint python3 sdon-lab/gnpy:local \
  /lab/repo/topology/validate_gnpy_load.py \
  /lab/repo/models/gnpy/eqpt_config_spike.json \
  /lab/repo/topology/generated/gnpy/reference-diamond.network.json
```

`01-load-design.log`: STEP 1-3 OK (load_equipments_and_configs → load_network →
designed_network, the same path `gnpy-path-request`/QoT worker use): 28 elements
{Edfa 10, Fiber 10, Roadm 4, Transceiver 4}, 38 connections → `GNPY LOAD RESULT: PASS`.
The `WARNING missing type_variety attribute in eqpt_config.json[Roadm]` line is the
pinned baseline's own default-variety behaviour (GNPy falls back to Roadm variety
`default`) — recorded, not silenced.

`02-libyang-extra-key-rejection.log`: proof that GNPy's YANG validation rejects
unknown top-level keys in the network JSON (`Node "source_topology" not found as
a child of "topology" node`, LY_EVALID) — the basis for embedding source identity
in the sidecar `reference-diamond.network.provenance.json` instead (SCHEMA.md §4.1).

## 4. Mininet-Optical smoke — `05-mn-smoke/` (inside the BUILT `sdon-lab/optical-emulator:local` image)

```bash
docker run --rm --name a2-mn-smoke --privileged --network host \
  -e SHELL=/bin/bash \
  -v /var/run/openvswitch:/var/run/openvswitch \
  -v "$PWD/topology:/lab/topology:ro" \
  --entrypoint python3 sdon-lab/optical-emulator:local \
  /lab/topology/generated/mininet-optical/reference-diamond-mn.py
```

The script starts the network, dumps the LIVE topology as JSON (between the
`===MN-DUMP-BEGIN/END===` markers), asserts it against the embedded expected
graph (node set/classes, 5 fiber + 4 attachment links each ONE bidirectional
OpticalLink with phyLink2 present, live port numbers == canonical port map,
span lengths in metres, per-span EDFA target gains, terminal transceiver names)
and stops. Result: `MN SMOKE RESULT: PASS (8 nodes, 9 bidirectional OpticalLinks
verified: ports, spans, gains, transceivers)`, exit 0.

Container notes honoured: no published ports; REST never started (smoke mode;
`--serve` is the Phase 4 hook); no state written under /tmp (mn deletes /tmp/*.log
each invocation); `SHELL` defaulted in-script (A3 COMMANDS.md); the host OVS
socket is mounted so mn's OVSSwitch-based ROADMs work as in compose.yaml.

## 5. ONOS structural validation — `06-onos-validate/`

```bash
python3 topology/converters/validate_onos_inventory.py \
  topology/generated/onos/reference-diamond-inventory.json \
  topology/reference-diamond.yaml
```

PASS: 8 devices (4 ROADM + 4 TERMINAL), 5 links, ports/transceivers/annotations
consistent with the canonical model; embedded source sha256 == fixture sha256.
Live ONOS registration is Phase 5/G5 (not attempted; task brief).

## 6. Artifact hashes — `07-artifact-hashes/`

```bash
sha256sum topology/reference-diamond.yaml topology/SCHEMA.md topology/provenance-baseline.json \
  topology/generated/gnpy/* topology/generated/mininet-optical/* topology/generated/onos/*
```

## 7. Cleanup verification — `09-cleanup/`

```bash
docker ps -a --format '{{.Names}} {{.Image}} {{.Status}}'   # empty
ip netns list                                               # empty
sudo ovs-vsctl list-br                                       # empty (no leaked bridges)
docker network ls                                            # only default bridge/host/none
```

All mn work ran in `--rm` one-shot containers; mn's own `cleanup()` + `net.stop()`
removed every netns/bridge the smoke created.

## Determinism note

`labctl topology generate` is deterministic (no timestamps, stable ordering).
`topology-tests/test_regeneration.py` fails if any tracked artifact differs from
a fresh regeneration — i.e. hand-edited or drifted artifacts break the build.