# SDON Lab Runbook — Phase 2 foundation (host preparation + deployment)

Task: TASK-A1-001. Gate: G2. Owner agent: A1, branch `a1-foundation`.
Host reference: `codespaces-01` (GitHub Codespace devcontainer, Ubuntu
24.04.5 LTS, kernel 6.8.0-1073-azure, docker-in-docker, privileged dev
container, 4 vCPU / 15.6 GiB / ~26 GB disk). Host deviations: see
`evidence/environment/codespaces-01/assessment.md`.

Everything below is reproducible with the repository alone. Cross-references
to captured evidence use paths under `evidence/phase2/` (this task) and
`evidence/spikes/` (A3/A4, read-only).

---

## 1. Quick start (exact commands)

```bash
# 0. One-time per worktree: local environment file (gitignored; no secrets in it)
cp .env.example .env

# 1. Qualify the host (reuses scripts/preflight-ubuntu.sh; takes several
#    minutes: it pulls/starts a disposable ONOS and builds Mininet-Optical in
#    a disposable container). NOTE: preflight counts any SKIP as
#    NOT_QUALIFIED, so only the FULL doctor can exit 0; --quick is fast
#    triage only (it skips the source-install probe).
./scripts/labctl doctor

# 2. Ensure OVS kernel modules (idempotent; REQUIRED after every Codespace VM
#    restart; 'labctl up' calls it automatically, so usually not manual):
scripts/host/load-ovs-kernel-modules.sh

# 3. Build the two local images (sequential — the host has 4 vCPU):
./scripts/labctl build

# 4. Bring the lab up (ensures OVS module state, then compose up -d --wait):
./scripts/labctl up

# 5. Foundation-level acceptance probes (ONOS REST + both OARs + gnpy + emulator):
./scripts/labctl validate

# 6. Inspect:
./scripts/labctl status
./scripts/labctl logs            # timestamped capture into runtime/logs/ (gitignored)

# 7. Tear down / clean:
./scripts/labctl down            # stop; named volumes (ONOS state) kept
./scripts/labctl reset           # stop + volumes + mn state + lab-* OVS bridges, verified clean
# G2 finding (2026-12-16, root-caused + fixed — see §9 item 8): `down`
# now leaves the state volume in a provably bootable condition (lab OARs
# uninstalled + regenerable karaf cache purged); `up` boots clean and
# RE-INSTALLS the OARs automatically. `reset` remains the deep-clean path
# (wipes the volume entirely). After an unclean host death, `up` may fail
# ONOS boot — its diagnostic prints the recovery: `reset` then `up`.
```

`labctl` exits non-zero on any failed probe. `doctor` before `up` is the
supported order (its port-conflict check assumes the lab is not yet running).

## 2. labctl subcommands

| Command | Behavior (one line) |
|---|---|
| `doctor [--quick]` | Host qualification: invokes `scripts/preflight-ubuntu.sh` (the 21-check qualified script, not a copy) + foundation additions: port conflicts (8181/8101/8080/8077/9090/3000), OVS kernel-module report+guidance, KVM explicitly NOT required, docker socket, compose version. Non-zero on any real failure. `--quick` skips the Mininet-Optical source-install probe — BUT preflight's own logic counts any SKIP as NOT_QUALIFIED, so `--quick` can never exit 0; it is fast triage only. Use the FULL `doctor` for acceptance/gates (the probe clones upstream `master`, which on 2026-12-16 was verified identical to the pinned commit `7ba048f4…`). |
| `build` | Builds `optical-emulator` then `gnpy` SEQUENTIALLY (4 vCPU host) and prints built-image identities. |
| `up` | Runs `scripts/host/load-ovs-kernel-modules.sh` (idempotent OVS state), then `docker compose up -d --wait`, then **idempotently ensures the two lab OARs are installed + ACTIVE** (GET first, install only what is missing, bounded waits, non-zero if an app cannot reach ACTIVE — a full container recreation loses installed OARs, A3 semantics; on ONOS-unhealthy boot it prints the §9 item 8 diagnostic instead). Prints the diffable service inventory + image identities. |
| `status` | `compose ps` + per-container health + probes: ONOS authenticated REST, gnpy worker (malformed POST → 400), emulator REST (INFO if no topology running), host OVS bridge list. Non-zero if any service unhealthy or ONOS/gnpy probe fails. |
| `down` | `docker compose down` (named volumes kept — ONOS state persists). |
| `reset` | `mn -c` inside the running emulator (proven mn-state cleaner) → `compose down -v --remove-orphans` → delete ONLY `lab-*`-prefixed OVS bridges → verify genuinely clean (no containers/volumes/netns/bridges) and print the verification. Non-zero if anything remains. |
| `logs` | Timestamped compose logs (all + per service) into `runtime/logs/` (gitignored). |
| `validate` | Foundation acceptance: ONOS REST authenticated (HTTP 200); both committed OARs installed via `POST /onos/v1/applications` JSON body (2.7 API) with the A3 smoke-order/retry pattern; app ids recorded; 1.x endpoint negative control (expects 405); gnpy worker serving; emulator functional (import mnoptical, `mn --version`, `ovs-vsctl --version`, host OVSDB via mounted socket); REST-direction proof (emulator→ONOS live HTTP 200 over the shared netns + identical listen-socket sets in both containers). |

## 3. Services (compose.yaml)

| Service | Image | Network | Published ports | Notes |
|---|---|---|---|---|
| `onos` | `onosproject/onos:2.7.0` @ digest (pinned) | `host` (= devcontainer netns) | none published (netns-internal: 8181 REST, 8101 Karaf SSH; 6653 NOT bound in the current state — see §5) | authenticated healthcheck; `onos_state` volume on karaf data dir |
| `optical-emulator` | built `infra/mininet-optical` (`sdon-lab/optical-emulator:local`) | `host` | none published (REST 8080 is loopback-bound INSIDE the netns) | `privileged: true`; host OVS socket mounted; no Docker socket |
| `gnpy` | built `infra/gnpy` (`sdon-lab/gnpy:local`) | `control` bridge | `127.0.0.1:8077` | worker HTTP healthcheck; model data mounted ro |
| `prometheus` | `prom/prometheus` @ digest (3.17.0) | `control` bridge | `127.0.0.1:9090` | NO scrape targets (telemetry phase wires them) |
| `grafana` | `grafana/grafana` @ digest (13.4.0) | `control` bridge | `127.0.0.1:3000` | no provisioning yet; default admin/admin public default |

NO orchestrator service exists yet — Phase 5 creates `./orchestrator`
(compose skeleton in the plan lists it; deliberately absent here).

ONOS application ids (recorded by `labctl validate` during the G2 cycle,
2026-12-16, fresh `onos_state` volume; ids are install-order-dependent on
this volume and will differ after `labctl reset` + reinstall):

| App | id | state | version |
|---|---|---|---|
| `org.onosproject.drivers.optical` | 45 | ACTIVE | 2.7.0 |
| `org.onosproject.optical-model` | 12 | ACTIVE | 2.7.0 |
| `org.onosproject.drivers.opticalemulator.roadm` | 174 | ACTIVE | 2.7.0 |
| `org.onosproject.emulatorConfig.app` | 175 | ACTIVE | 1.0.SNAPSHOT |
| `org.onosproject.restsb` | 4 | ACTIVE | 2.7.0 |

## 4. Image pins (all digest-pinned)

Captured 2026-12-16 with `docker image inspect <img> --format '{{json .RepoDigests}}'`
(full records: `evidence/phase2/01-images/digests.txt`; values in `.env.example`).

| Image | Digest |
|---|---|
| ONOS | `onosproject/onos@sha256:bc844aaafd64e6b3834c7043bad83fa1eecc6afb6984e9b4887c12e1a307a7c2` (2.7.0; matches the task-brief pin) |
| ubuntu base | `ubuntu:24.04@sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391` |
| python base | `python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` |
| prometheus | `prom/prometheus@sha256:a6f2ddb4d32d78318cb4b13444db5bc15121785be19b74599ae1067a9a20761c` (v3.17.0, built 2026-12-11) |
| grafana | `grafana/grafana@sha256:0dcf4655bb133fe9f477dadc16c89b28d3da234b4598221ea693c391ac0d68b2` (v13.4.0, built 2026-12-07) |

Built images (recorded post-build; `labctl build` prints them):

| Built image | Identity (see note) | Build log |
|---|---|---|
| `sdon-lab/optical-emulator:local` | from-scratch build 3: manifest list `sha256:ec760734b8c8e4aa93668bc4b299f53d157d7654fdf3fd7f47579ecfad62381c`, config `sha256:701e061d5850f767ced7eb28ef7415a17d91a5e6ab3d29127eb7710282b6b4fd`, config Created `2026-12-16T03:39:15.026732688Z`; current tag (G2 rebuild, fully cached): manifest list `sha256:98a09763fdf1c4e12fc078dd7f80039cde75399dad062c604130c73ed7d50ccc` — same config Created, i.e. identical content | `evidence/phase2/02-builds/emulator-build.log` (build 3, from scratch, 3m32s; builds 1-2 failures preserved alongside; cached rebuild in `03-g2-cycle/02-build.log`) |
| `sdon-lab/gnpy:local` | from-scratch build: manifest list `sha256:258cb3f6df0d3de004286c328ae7ecae095c5a04f01c2c05c960d63e31a2d28b`, config Created `2026-12-16T03:41:29.435788634Z`; current tag (G2 rebuild, fully cached): manifest list `sha256:0f250892ff4479383397f0dc12ec1a3ab7aae93d720323fa0add077f6222fcc8` — same config Created, i.e. identical content | `evidence/phase2/02-builds/gnpy-build.log` (58.6s; worker smoke: `gnpy-worker-smoke.log`; cached rebuild in `03-g2-cycle/02-build.log`) |

**Image-identity note (this daemon):** Engine 29.10.2 exports BuildKit
provenance attestations; a fully-cached rebuild re-exports the manifest
with a fresh attestation timestamp, so the manifest-list "ID" changes
while the image CONTENT is byte-identical. Content identity is proven by
the unchanged config `Created` timestamps above (verified 2026-12-16:
both cached rebuilds report the exact Created timestamps of the original
from-scratch builds). The stable content identity to cite in handoffs is
the config Created timestamp + layer chain; the manifest-list ID is
build-instance-scoped.

Source pins (asserted inside the Dockerfiles at build time):

| Component | Pin |
|---|---|
| Mininet | commit `6eb8973c0bfd13c25c244a3871130c5e36b5fbd7` (2.3.1b4) |
| Mininet-Optical | commit `7ba048f4b91413baf1e0e916fa4d2bc3d963bea7` |
| GNPy | 3.0.1 via `qot/requirements.lock.txt` (sha256 `218df467842f1281e4edebeb7cfc17abac30eff90ee6675642b6ab5046db3fc1`, matches `evidence/spikes/gnpy-v3/logs/lockfile-sha256.txt`) |

## 5. Port table (every exposure; plan step 4)

| Port | Service | Binding | Reachable from |
|---|---|---|---|
| 8181 | ONOS REST | netns-internal (host networking; jetty binds inside the devcontainer netns — bind addresses captured in `03-g2-cycle/`) | devcontainer loopback + any interface of the devcontainer netns; in Codespaces, only what the port-forwarding layer exposes |
| 8101 | ONOS Karaf SSH | netns-internal (same) | same as 8181 |
| 6653 | ONOS OpenFlow | netns-internal; **NOT published** (A0 ruling: optical topologies run `controller=[]`). EMPIRICAL (2026-12-16, `03-g2-cycle/04b-…`): with both OARs ACTIVE, this ONOS 2.7 state does NOT bind 6653 at all (ss capture: only 8101/8181 among lab ports); in shared-netns mode mn switches would reach localhost:6653 in-netns anyway if it were ever bound | same netns only |
| 8080 | emulator REST agent | **loopback-only INSIDE the container** (`mnoptical/rest.py` binds `'localhost', 8080` — A3 network-facts.txt); container shares the netns, so effectively netns-loopback | devcontainer loopback only; NOT reachable from other netns (proven refused, A3 test3) |
| 8077 | gnpy worker | container binds 0.0.0.0 (bridge-internal), published `127.0.0.1:8077` | devcontainer loopback (published) + `control`-network peers (`gnpy:8077`) |
| 9090 | prometheus | published `127.0.0.1:9090` | devcontainer loopback + control network |
| 3000 | grafana | published `127.0.0.1:3000` | devcontainer loopback + control network |

No management interface is published on all host interfaces: every published
port is loopback-bound; the host-network services bind inside the devcontainer
netns (documented above). On a physical reference host, re-evaluate the
host-network services' bind addresses before exposing the lab to a lab network.

## 6. Network-pattern reconciliation (plan skeleton → implemented)

The plan's reference skeleton (bridge `control` network for everything +
`host-gateway` routing + published emulator REST) does NOT work on this host,
and the task brief mandates the proven alternative:

1. **Why the skeleton fails here.** Mininet-Optical's REST agent binds
   `'localhost', 8080` only inside its container (A3 source evidence:
   `evidence/spikes/onos-mininet-optical/03-connectivity/network-facts.txt`).
   A bridge-networked ONOS therefore gets *connection refused* on any gateway
   address (proven: A3 test3). And in docker-in-docker, `host-gateway` maps to
   the INNER docker bridge gateway, not the devcontainer loopback — so the
   skeleton's `host.docker.internal:host-gateway` route cannot reach the
   emulator either.
2. **What was implemented (A0 ruling, A3-proven).** `onos` and
   `optical-emulator` both run `network_mode: host` (= the devcontainer net
   ns). Both REST endpoints are then reachable both ways on netns loopback
   (emulator `localhost:8080`, ONOS `localhost:8181/8101`) — A3 connectivity
   matrix rows 1/2/4. The `oe-config` CLI inside ONOS reads the live emulator
   only in this pattern (A3 §7d).
3. **Consequences (documented, per plan allowance).**
   - `ports:` directives are ignored for the two host-network services;
     8181/8101/6653 are netns-internal (§5). In Codespaces the platform's
     port-forwarding layer decides external reach; default creds are a public
     default (§8).
   - The emulator's loopback-bound REST stays invisible to bridge-networked
     containers by design. If a bridge-networked service ever needs emulator
     REST, it must join the netns pattern or the emulator binding must change
     upstream — do not paper over it with host-gateway.
   - `gnpy`/`prometheus`/`grafana` stay on the `control` bridge per the plan.
   - 6653 is not published (A0 ruling; optical topologies run `controller=[]`).

## 7. Host packages (brief step 2)

Reference: Ubuntu 24.04. Plan base set status on codespaces-01 (verified via
`dpkg -l`/`--version`; only missing packages were installed):

| Package | Version | State |
|---|---|---|
| jq | 1.7.1-3ubuntu0.24.04.3 | pre-existing |
| git | 1:2.43.0-1ubuntu7.4 | pre-existing |
| curl | 8.5.0-2ubuntu10.16 | pre-existing |
| make / gcc | 4.3-4.1build2 / 4:13.2.0-7ubuntu1 | pre-existing |
| python3 | 3.12.3-0ubuntu2.1 | pre-existing |
| iproute2 / openvswitch-switch / kmod / linux-modules | qualified in Phase 0 | pre-existing |
| ethtool | 1:6.7-1build1 | installed this task |
| tcpdump | 4.99.4-3ubuntu4.24.04.1 | installed this task |
| sysstat | 12.6.1-2 | installed this task |
| psmisc | 23.7-1build1 | pre-existing |
| lsof | 4.95.0-1build3 | pre-existing |
| iperf3 | 3.16-1build2 | installed this task |
| chrony | 4.5-1ubuntu4.2 | installed this task; daemon NOT started (see below) |

**chrony decision:** `timedatectl` exists but cannot operate in the devcontainer
(no systemd as PID 1: "Failed to connect to bus: Host is down"), so Codespace
time discipline cannot be queried from inside the container.
chrony is installed for reference-host completeness, but the daemon is not
started here: time is managed by the Codespace VM layer, and a container-local
chronyd could fight the platform clock. On a physical host, run
`chronyc tracking` / `timedatectl` and only start chrony if time is undisciplined.

Docker Engine 29.10.2-1 / Compose v2.40.3 (pre-existing, qualified in Phase
0; re-confirmed by `labctl doctor`). No host-native Mininet/Mininet-Optical
install — the emulator runtime is containerized (plan rule).

## 8. Credentials

No secrets are committed or required. ONOS uses the image's documented
**public default `onos/rocks`** (a public default, not a secret). Grafana
uses its public default admin/admin (password change forced at first UI
login); no Grafana users/dashboards are provisioned yet. The gnpy worker has
no auth (loopback-published + internal bridge only). `.env` holds pins only —
no credential fields exist.

## 9. Deviations (all documented)

1. **Container-local PEP 668 opt-out** in `infra/mininet-optical/Dockerfile`
   (`EXTERNALLY-MANAGED` marker removed + `PIP_BREAK_SYSTEM_PACKAGES=1`):
   Ubuntu 24.04 marks system Python externally managed; the upstream
   mininet-optical Makefile invokes `sudo pip`, which strips env vars. The
   container is disposable; the host is never touched. Same deviation as
   `scripts/preflight-ubuntu.sh`'s own MN_CMD (its comment documents it).
   Layer-order requirement (learned the hard way — build 2 log preserved):
   the marker ships inside the `python3` package, so the removal MUST come
   after the apt layer; the Dockerfile asserts no marker survives.
2. **pep8 → python3-pep8** one-line patch inside mininet's `util/install.sh`
   (Ubuntu 24.04 obsoleted `pep8`). A3-proven; upstream's own Debian≥11
   branch uses that name.
3. **Shared-netns instead of the plan's bridge+host-gateway skeleton** — see
   §6 (plan explicitly allows documented alternatives; A0 ruling).
4. **ONOS state volume target**: karaf data dir
   `/root/onos/apache-karaf-4.2.9/data` (verified layout; image ships it
   nearly empty — only `tmp/` — and bootstraps it on first start).
5. **Healthcheck auth**: the plan skeleton's unauthenticated ONOS
   healthcheck can never pass (unauthenticated `/onos/v1/applications`
   returns 401); the implemented healthcheck authenticates with the public
   default.
6. **`topology/` directory**: created empty (`.gitkeep`) as the compose mount
   target for Phase 3; no topology content is decided here.
7. **ONOS 2.7 app-install API**: `POST /onos/v1/applications` with JSON body
   `{"url":"file:///tmp/<oar>.oar","activate":true}`. The 1.x
   `POST /onos/v1/applications/install?url=` endpoint is REMOVED in 2.7
   (returns 405) — `labctl validate` asserts this as a negative control.

8. **G2 finding (root-caused through three layers; fixed via compose
   signal fix + labctl fix v2; A0-ratified proof protocol):**
   `down` -> `up` broke ONOS boot from the persisted state volume.
   Evidence chain: `evidence/phase2/03-g2-cycle/07-*` + `COMMANDS.md`
   §4.0c-4.0g. Two distinct failure modes (A and B) sat under one real
   signal bug; all three are traced below.

   **Symptom** (original, 07-up-2): after `labctl validate` installed the
   A3 OARs, `down` + `up` left ONOS unhealthy — REST 404 (Jetty answered;
   the REST web app never deployed).

   **Layer 1 — signal delivery (hypothesis 1, disproven as stated but a
   real bug underneath).** `docker stop -t 120` on a healthy container
   took exactly 2m00s with ZERO shutdown activity in karaf.log — the JVM
   never began shutting down. Cause: the image's default CMD
   (`onos-service server`) runs karaf's script in JVM-restart-loop mode,
   so java is NOT PID 1 (a plain `sh` is); Docker's SIGTERM hits PID 1
   only, the kernel drops signals for a handlerless PID 1, java never
   sees it, and every stop ended in SIGKILL (07d-graceful-stop-experiment
   .log, 07e-e1-diagnosis.log). No `stop_grace_period` value can help:
   signal DELIVERY was broken, not shutdown speed. FIX (compose.yaml):
   `command: daemon` — karaf's daemon mode is identical to server except
   `KARAF_EXEC=exec`, so the exec chain makes java PID 1. Verified:
   PID 1 = java (07f-pid1-verification.log); subsequent stops run in
   ~3-11s with a full graceful shutdown sequence in karaf.log
   (07f-down.log). This part of the fix stands.

   **Layer 2 — Mode A: karaf-written feature-repo records.** Even after
   the signal fix, recreation failed (07f-up2.log, then 07h-up.log) with
   `Error resolving artifact org.onosproject.emulatorConfig:...`.
   Mechanism (traced to ground): installing an OAR makes KARAF ITSELF
   persist both feature-repository coordinates
   (`mvn:org.onosproject.emulatorConfig/emulatorConfig-app/1.0-SNAPSHOT/
   xml/features`, `mvn:org.onosproject/onos-drivers-opticalemulator-
   roadm/2.7.0/xml/features`) into the volume's
   `data/cache/bundle11/data/state.json` ("repositories" array). The ONOS
   REST uninstall (added to `labctl down` first, HTTP 204 verified) removes
   the atomix app records but does NOT touch state.json — proven: after
   a clean uninstall-on-down, `labctl up` still failed with Mode A
   (07h-up.log), and a reinstall reproduced the entries via karaf's own
   writer (07h-modeB-tests.log). At recreation, karaf re-resolves every
   repository entry; the lab coordinates resolve nowhere (their only copy
   ever lived inside the OAR) -> FeaturesService ERROR -> REST web app
   never deploys.

   **Layer 3 — Mode B: genuine felix-cache poison (VERDICT STATED
   EXPLICITLY per A0 guardrail).** After surgically removing BOTH
   repository entries, feature resolution went clean but a NEW failure
   appeared: `IllegalStateException: No LoginService for
   BasicAuthenticator/FormAuthenticator in ConstraintSecurityHandler` —
   both webapps (REST + GUI) registered contexts whose Jetty security
   handlers failed to start -> 404 persists (same signature as 07c).
   Discriminating tests (07h-modeB-tests.log):
   - plain restart of the broken container: still 404 -> persistent
     state poison, not a boot race;
   - purge `data/cache` ONLY (keep db/log/etc): REST READY -> the poison
     lives inside `data/cache`;
   - COMPACT-format-preserving edit (byte-format identical to karaf's own
     writer, `separators=(',',':')`, verified): still 404 + 2 No-LoginService
     errors -> **Mode B is NOT an artifact of the earlier spaced json.dump
     rewrite; it is a genuine poison in the felix bundle cache state.**
     State.json is exonerated (clean + compact yet broken); the exact
     offending file inside `data/cache` was NOT isolated further — the
     proven boundary is the directory (purge fixes, keep breaks). This
     limit is stated rather than papered over.

   **Fix v2 (chosen; A0 guardrails 2026-12-16):**
   - compose.yaml: `command: daemon` + `stop_grace_period: 60s` on onos
     (Layer 1).
   - `labctl down` (fix v2, two parts):
     1. `uninstall_lab_oars()` — REST DELETE of both lab apps while ONOS
        is up (204/404 ok; loud WARN otherwise; skips if REST unreachable).
        Removes the atomix app records. Tolerant; never fails `down`.
     2. `$COMPOSE down`, then `purge_karaf_cache()` — one-shot helper
        container over the SAME digest-pinned ONOS image (no new
        dependency), entrypoint overridden:
        `docker run --rm --entrypoint rm -v sdon-lab_onos_state:/data "$ONOS_IMAGE" -rf /data/cache`
        followed by an `ls` scope-verification run.
   - **EXACT purge scope (A0 guardrail 2):** REMOVED = `<volume>/cache/**`
     ONLY — the felix bundle cache and karaf features-service state
     (incl. state.json). JUSTIFICATION: both are fully regenerable —
     karaf rebuilds the bundle cache from the image's system repository
     and rewrites state.json on every boot (observed after every purge:
     fresh bootDone state, all bundles Active). SURVIVES (verified by the
     post-purge `ls`): `data/log/**` (karaf.log — the only non-regenerable
     content, kept for debugging continuity), `data/db/**` (atomix store),
     `data/generated-bundles`, `data/kar`, `data/port`, `data/tmp`.
   - **Changed `down` semantics (explicit):** `down` now mutates state
     before stopping — lab OARs are uninstalled (app records gone) and the
     regenerable karaf cache is purged. The volume OBJECT is retained
     (A0 ruling) with logs + db; what it no longer retains: lab-app
     records or any karaf cache state.
   - `labctl up`: unchanged — `compose up --wait` + `ensure_oars()`
     (GET-first idempotent install of both OARs, driver-first, bounded
     waits, non-zero if an app cannot reach ACTIVE).
   - Crash resilience: an unclean host death leaves BOTH the app records
     and the cache state; the next `up` fails with the Mode A signature
     and cmd_up prints the recovery guidance (`reset` then `up`). No
     silent workaround.

   **Reconciliation with A3 (A0 guardrail 3):** A3's spike observed "apps
   survive docker restart; FULL container recreation requires OAR
   re-install" (smoke.sh line 52: A3's ONOS container had NO data volume;
   restart kept the container layer). With fix v2, the foundation's
   lifecycle ALWAYS takes the re-install path on recreation: `down`
   uninstalls + purges, `up` re-installs via ensure. This SUPERSEDES the
   "apps survive recreation" assumption for this image: the karaf
   persistence quirks above (Mode A coordinates karaf writes and never
   removes; Mode B felix-cache poison) make surviving state unreliable —
   a state that cannot be trusted to boot is worse than a deterministic
   re-install (~2s per OAR, measured). A3's restart observation remains
   true for `docker restart` (same container); the foundation uses
   compose down/up (recreation), which always goes through ensure.

   **Verification (A0 decisive protocol) — RESULT: PROVEN TWICE.**
   Cycle 1 (07i-*) and cycle 2 (07j-*), each
   `labctl reset` (VERIFIED CLEAN) -> up -> validate -> down -> up ->
   validate -> status: every step EXIT=0 in both cycles; recreation
   (up-2) boots ONOS healthy with ensure_oars re-installing both OARs
   (~1-2s each); `inventory-2.txt` and `inventory-3.txt` both diff CLEAN
   against `inventory-1.txt` (extraction = SERVICE line to the following
   blank line; the first attempt's `sed '/^SERVICE/,$p'` wrongly included
   post-table probe lines — documented in COMMANDS.md §4.0g, service rows
   were identical throughout). G2 verdict: PASS on the fixed cycle.

## 10. Resource limits (brief step 8 / plan step 6)

**Measured (idle, healthy stack; `docker stats --no-stream`):**
- `evidence/phase2/06-stats/stats-1.log` (first healthy up, 2026-12-16):
  onos 741.5 MiB / 0.81% CPU, grafana 262.6 MiB, gnpy 69.4 MiB,
  prometheus 30 MiB, optical-emulator 484 KiB (idle — no topology).
- `evidence/phase2/06-stats/stats-2.log` (post-fix-v2, cycle-2 proven
  stack, OARs re-installed): onos 677.9 MiB / 0.91%, grafana 251.5 MiB,
  gnpy 69.4 MiB, prometheus 42.7 MiB, optical-emulator 772 KiB.
- Host: 4 vCPU / 15.6 GiB (Codespace devcontainer). Idle total ≈ 1.0–1.1
  GiB RSS (≈7% of RAM), CPU < 1% per container. Both captures agree
  within run-to-run variance; ONOS dominates (~0.7 GiB, JVM default heap
  from the pinned image — not tuned here).

**Decisions (foundation level):**
- NO compose resource limits set yet. Rationale: the idle footprint is
  small and stable; limits belong where the workload is known — Phase 3/4
  topology runs will set them in compose.yaml (`deploy.resources.limits`
  / `mem_limit` + `cpus` per service) once measured under load. This is a
  deferral with a named trigger, not an omission.
- Prometheus: NO TSDB retention volume (scrape targets absent at
  foundation level; §9 item 3). Grafana: no provisioning volume yet.
  Both deferred with the same Phase 3/4 trigger.
- These measurements are IDLE-state; peak-under-load numbers will be
  captured in the Phase that runs topologies (the stats command above is
  the agreed measurement method).
Baseline measurements of the running stack (`docker stats --no-stream`) are
captured in `evidence/phase2/06-stats/`. Limits are set ONLY where measured
headroom justifies; everything else is deferred with the measurement shown.
(to be filled after the G2 cycle — no invented numbers.)

## 11. Evidence map

| Path | Content |
|---|---|
| `evidence/phase2/COMMANDS.md` | reproduction log (this runbook's cross-reference) |
| `evidence/phase2/00-host/` | package install log + versions, chrony decision |
| `evidence/phase2/01-images/` | pull + digest records |
| `evidence/phase2/02-builds/` | both image build logs, built identities, gnpy worker smoke |
| `evidence/phase2/03-g2-cycle/` | full G2 cycle: doctor/build/up/validate/status/down/up/status + inventory diff |
| `evidence/phase2/04-negative-doctor/` | doctor with OVS module forced off (probe bites) + reload |
| `evidence/phase2/05-reset/` | `labctl reset` verification output |
| `evidence/phase2/06-stats/` | docker stats of the running stack |
| `evidence/phase2/07-cleanup/` | final clean-state verification after the last down |

Runtime artifacts (gitignored): `runtime/logs/` (labctl logs),
`runtime/preflight/` (doctor reports), `runtime/emulator/` (emulator /lab/runtime).