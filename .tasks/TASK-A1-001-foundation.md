# Task brief: TASK-A1-001 — Host preparation + Docker-only deployment foundation (Phase 2)

**Task ID:** TASK-A1-001
**Owner agent:** A1 (host/deployment foundation) — subagent, own git worktree + branch `a1-foundation`
**Why it is needed:** Plan Phase 2 / gate G2. Everything downstream (topology, emulator
bring-up, orchestrator, experiments) runs on this Compose foundation. G2 requires that a
reference host can execute `doctor`, `build`, `up`, `status`, `down` using ONLY repository
instructions, all images pinned by digest, no committed secrets, and a second run producing
the same service inventory.

## Dependencies / inputs

- Plan file `sdon_ai_agent_handoff_plan.md` — read "## Phase 2" (host packages, runtime
  layout, reference Compose skeleton, steps 1-7) and "### Acceptance gate G2" in full.
  The skeleton is explicitly ILLUSTRATIVE and must be reconciled with spike findings.
- Already merged into your branch (read-only references):
  - `evidence/spikes/onos-mininet-optical/` — A3 spike: ONOS 2.7.0 inventory, proven
    emulator container install (`02-mininet-optical/emulator-install*.sh`,
    `COMMANDS.md` §4b), connectivity matrix (`03-connectivity/`), OAR artifacts
    (`05-onos-emulator-integration/artifacts/*.oar`), `smoke.sh` (assertions to re-prove
    under Compose), `adapters/onos/README.md` (Phase 5 sketch — do not build it).
  - `evidence/spikes/gnpy-v3/` + `qot/` — A4 spike: GNPy 3.0.1 pinned, hashed lock
    `qot/requirements.lock.txt` (Python 3.12), HTTP worker `qot/worker_http.py`,
    contract/schema. Your `gnpy` service containerizes this code as-is.
  - `scripts/preflight-ubuntu.sh` (v1.0.2) — 21 host qualification checks; `labctl doctor`
    must REUSE this (wrap/extend), not reimplement.
  - `scripts/host/load-ovs-kernel-modules.sh` — tested idempotent OVS kernel-module
    loader (BTF-strip workaround, codespaces-01). `labctl up` must ensure this state
    before compose up (call it or gate on it).
  - `evidence/environment/codespaces-01/assessment.md` — host deviations.
- Pinned artifacts (do not re-derive; record in runbook):
  - ONOS: `onosproject/onos:2.7.0` @ digest `sha256:bc844aaafd64e6b3834c7043bad83fa1eecc6afb6984e9b4887c12e1a307a7c2`
  - Mininet-Optical: commit `7ba048f4b91413baf1e0e916fa4d2bc3d963bea7`
  - Mininet: commit `6eb8973c0bfd13c25c244a3871130c5e36b5fbd7` (2.3.1b4)
  - GNPy: 3.0.1 via `qot/requirements.lock.txt` (sha256 `218df467...`, full value in
    `evidence/spikes/gnpy-v3/logs/lockfile-sha256.txt`)
  - Base images you choose (ubuntu:24.04, python:3.12-slim, prometheus, grafana):
    pull, record exact digests, pin by digest in `.env.example`.

## Files owned

In YOUR worktree: `compose.yaml`, `.env.example`, `infra/` (Dockerfiles:
mininet-optical, gnpy), `scripts/labctl` (or `bin/labctl`), `docs/runbook.md`,
`evidence/phase2/`, plus minimal `.gitignore` additions if needed.
READ-ONLY (never modify): `qot/`, `adapters/`, `scripts/preflight-ubuntu.sh`,
`scripts/host/`, `evidence/spikes/`, `sdon_ai_agent_handoff_plan.md`, `.tasks/`.
If a read-only file has a defect blocking you, report it to A0 — do not fix it in place.

## Implementation steps

1. Set up: confirm branch `a1-foundation`, plan file present. Host facts: read
   `evidence/environment/codespaces-01/assessment.md`. If `lsmod | grep openvswitch`
   is empty, run `scripts/host/load-ovs-kernel-modules.sh`.
2. Host packages: install the Phase 2 base set that is missing
   (`jq ethtool tcpdump sysstat psmisc lsof iperf3 chrony` etc. — check first, install
   only what's absent; do NOT reinstall what preflight already qualified). Record every
   installed version (`dpkg -l` / tool --version) in `docs/runbook.md`. chrony: check
   whether Codespace time is already disciplined (`chronyc tracking`/`timedatectl`);
   document the decision either way.
3. Emulator image `infra/mininet-optical/Dockerfile`: containerized Mininet-Optical
   runtime — NO host-native install. Base ubuntu:24.04 (digest-pinned). Reproduce A3's
   PROVEN install (evidence `02-mininet-optical/emulator-install*.sh` + COMMANDS.md §4b):
   apt set incl. sudo + openvswitch-switch, PEP 668 marker removal (document as
   container-local deviation), mininet at pinned commit via `./util/install.sh -nv`,
   mininet-optical at pinned commit via `make depend && make install`, import check.
   Verify the built image reproduces the spike container behavior: `mn --version`,
   `ovs-vsctl --version`, `python3 -c 'import mnoptical'`.
4. GNPy worker image `infra/gnpy/Dockerfile`: python:3.12-slim (digest-pinned), install
   from `qot/requirements.lock.txt` (hashed lock — pip --require-hashes), copy `qot/`
   code, smoke-run `worker_http.py` (start, one request, stop). Record the image digest
   after build.
5. Compose (`compose.yaml`) + `.env`/`.env.example`:
   - SERVICES: `onos` (pinned image by digest; 127.0.0.1:8181, 127.0.0.1:8101;
     healthcheck on authenticated REST; named volume for ONOS state — find the actual
     state dir in the image, e.g. karaf data, and mount it; document),
     `optical-emulator` (build infra/mininet-optical; `privileged: true`;
     `network_mode: host`; volumes: OVS socket `/var/run/openvswitch` (A3's proven
     pattern), topology/config/evidence/runtime paths under `/lab/`; NO docker socket),
     `gnpy` (build infra/gnpy; healthcheck = worker HTTP responds),
     `prometheus` + `grafana` (pinned digests; minimal config; grafana 127.0.0.1:3000;
     no fabricated scrape targets — document that wiring lands with telemetry phase),
     NO orchestrator service yet (Phase 5 creates `./orchestrator`; note in runbook).
   - NETWORK DECISION (A0 ruling, evidence-based): A3 proved the emulator REST binds
     loopback-only inside its container, and the working pattern is shared netns
     (both ONOS and emulator `network_mode: host` = devcontainer netns;
     emulator=localhost:8080, ONOS=localhost:8181/8101 reachable both ways). The plan's
     bridge-`control` + host-gateway skeleton does NOT work with loopback-bound REST in
     docker-in-docker. Implement the proven shared-netns pattern for onos+emulator;
     keep gnpy/prometheus/grafana on a bridge network; record the reconciliation and
     its consequences in `docs/runbook.md` (the plan explicitly allows documented
     alternatives to the skeleton).
   - PORTS: do NOT publish 6653 (A0 ruling: optical topologies run `controller=[]`;
     in shared-netns mode mn switches reach localhost:6653 in-netns, no publish needed).
     Document every port: loopback-bound vs netns-internal. No management interface on
     all host interfaces.
   - `.env.example` committed with all pins (image digests, MN/mininet commits);
     `.env` gitignored; no secrets committed (ONOS default onos/rocks is a documented
     public default — mention in runbook, not as a secret).
6. `labctl` (single script, `scripts/labctl` or `bin/labctl`): subcommands
   `doctor`, `build`, `up`, `status`, `down`, `reset`, `logs`, `validate`.
   - `doctor`: reuse `scripts/preflight-ubuntu.sh` checks (invoke it, or source its
     check functions — do NOT copy-paste a second implementation); ADD: port-conflict
     check (8181/8101/3000/emulator 8080), OVS kernel-module state (report; if missing,
     tell the user to run scripts/host/load-ovs-kernel-modules.sh), KVM explicitly
     NOT required (do not fail if /dev/kvm absent), docker socket access, compose
     version. Exit non-zero on real failures.
   - `up`: ensure OVS module state (call the load script), then `docker compose up
     -d --wait` (or equivalent readiness loop); verify all healthchecks; print service
     inventory + image digests.
   - `status`: compose ps + health + REST probes (ONOS applications endpoint, gnpy
     worker, emulator REST if a topology is running).
   - `down`: compose down; `reset`: down + remove named volumes + `mn -c` inside the
     emulator (or ensure fresh container) + delete ONLY lab-prefixed OVS bridges;
     verify genuinely clean state and print the verification.
   - `logs`: capture compose logs to `runtime/logs/` (gitignored) with timestamps.
   - `validate`: explicit probes (health checks + the A3 smoke assertions that apply
     at foundation level: ONOS REST authenticated, both OARs installable via
     `POST /onos/v1/applications` JSON body — the 1.x `?url=` endpoint is REMOVED in
     2.7 — emulator image functional). Installing the two committed OARs as part of
     validate is expected; record app ids.
7. G2 verification (the acceptance evidence): run the full cycle
   `doctor → build → up → validate → status → down → up → status` and capture all
   output under `evidence/phase2/`. "Clean reference host" is interpreted as: full
   teardown-to-rebuild cycle from committed repo state only (no manual fixes between
   runs); second `up` produces the SAME service inventory (diff the two inventories —
   capture both). Re-prove under Compose the A3 smoke assertions that survive the move
   to foundation (ONOS up + OARs active + emulator REST reachable from ONOS); the
   simplelink topology itself is Phase 3/4 scope — do not build it, but DO prove the
   emulator image can run `examples/simplelink.py` if cheap (optional; note if skipped).
8. Resource limits (plan step 6): measure baseline (docker stats) of the running stack;
   record in runbook; set limits ONLY where measured headroom justifies, else document
   deferral. No invented numbers.
9. Commit everything on `a1-foundation`. Do NOT merge. Do NOT push.

## Commands to execute (minimum)

- package installs + version captures; docker image pulls + digest records
- `docker build` for both images; `docker compose up/down` cycles
- labctl subcommands (each captured); REST curls for validate

## Expected outputs

- Working Compose foundation: `labctl doctor/build/up/status/down/reset/logs/validate`
- `docs/runbook.md` (exact commands, versions, digests, port table, network-pattern
  reconciliation, deviations)
- `.env.example` + pinned compose; evidence bundle under `evidence/phase2/`

## Automated tests

- G2 verification cycle captured in `evidence/phase2/` (doctor/build/up/status/down +
  second-run inventory diff + validate output). labctl must exit non-zero on any
  failed probe; demonstrate at least one negative case (e.g. doctor with OVS module
  forced off — unload, run doctor expecting FAIL, then reload) to prove the probe bites.

## Acceptance criteria (plan G2 + this task's slice)

- [ ] `doctor`, `build`, `up`, `status`, `down` work using ONLY repo instructions (runbook).
- [ ] No secret committed; `.env.example` present; `.env` gitignored.
- [ ] All images pinned by digest (ONOS, base images, prometheus, grafana, built images
      recorded post-build); second `up` yields identical service inventory (captured diff).
- [ ] ONOS + emulator in the PROVEN shared-netns pattern; both REST directions verified
      from inside containers; emulator has no docker socket; OVS socket mounted (A3 pattern).
- [ ] 6653 not published; port table documents every exposure.
- [ ] Emulator + gnpy images built from pinned sources (MN 7ba048f, mininet 6eb8973,
      GNPy lock); import/smoke checks captured.
- [ ] ONOS state volume + `labctl reset` produces verified-clean state.
- [ ] Log collection works (runtime/logs, gitignored).
- [ ] KVM not required (explicit doctor check); host package versions recorded.
- [ ] Every claim backed by captured output; failures preserved.

## Evidence to retain

All cycle logs, inventories, digests, version captures, stats, negative-case proof,
COMMANDS.md-style runbook cross-references.

## Known risks / unresolved questions

- docker-in-docker: compose `network_mode: host` = devcontainer netns; `host-gateway`
  maps to the INNER docker bridge gateway, NOT devcontainer loopback — this is exactly
  why the shared-netns pattern is mandated above.
- `./util/install.sh -nv` inside a Dockerfile build is slow/network-heavy; cache-bust
  consciously, record build times. If build fails on PEP 668/mininet quirks, A3's
  evidence scripts are the proven fallback recipe.
- prometheus/grafana digests must be pulled fresh and recorded (not guessed).
- 4 vCPU / 15.6 GiB: build images sequentially, not in parallel.

## Commit / branch

`a1-foundation` in your worktree. A0 merges after review.

## Handoff notes to A0

Report: G2 cycle result, service inventory (twice + diff), image digests (built +
pulled), port table, network-pattern reconciliation summary, labctl subcommand list,
reset-verification result, negative-case proof, anything contradicting the plan.