# COMMANDS.md — TASK-A1-001 Phase 2 foundation / gate G2 (running log)

Reproduction log for `evidence/phase2/`. Every command below was executed in
worktree `/workspaces/sdon_lab-wt/phase2-a1` (branch `a1-foundation`) on host
`codespaces-01` (GitHub Codespace devcontainer, Ubuntu 24.04.5, kernel
6.8.0-1073-azure, docker-in-docker, privileged devcontainer) unless noted.

Rules honoured: no fabricated output; failures preserved; host preparation
reuses `scripts/preflight-ubuntu.sh` + `scripts/host/load-ovs-kernel-modules.sh`
(never reimplemented).

Credentials: only the documented ONOS public default `onos:rocks`. No secrets.

## 0. Setup verification (brief step 1)

```bash
git branch --show-current        # -> a1-foundation
git log --oneline -1             # -> c046114 docs(tasks): Phase 2 brief TASK-A1-001
lsmod | grep -E 'openvswitch|^nsh|nf_conncount'
# -> openvswitch / nsh / nf_conncount loaded (BTF-stripped workaround state OK)
sudo -n ovs-vsctl show           # -> OVSDB responsive, ovs_version 3.3.9, 0 bridges (baseline)
docker ps -a                     # -> no leftover containers
df -h /                          # -> ~26 GB free
free -g; nproc                   # -> 15.6 GiB / 4 vCPU
```

Result: environment already in the qualified state (OVS modules loaded — no
cold-load needed this cycle; `labctl up` calls the load script anyway).

## 1. Host packages (brief step 2)

Already present (verified with `dpkg -l` / `--version`, NOT reinstalled):
jq 1.7.1-3ubuntu0.24.04.3, psmisc (procps-ng 4.0.4), lsof 4.95.0-1build3,
curl 8.5.0-2ubuntu10.16, git 2.43.0, make 4.3, gcc 13.2, python3 3.12.3.

Missing → installed (single apt run, output in `00-host/apt-install.log`):
`ethtool tcpdump sysstat iperf3 chrony`.
Versions recorded in `docs/runbook.md` §Host packages and `00-host/`.

chrony decision: `timedatectl` exists but cannot operate in the devcontainer
("System has not been booted with systemd as init system (PID 1)"), so Codespace
time discipline cannot be queried from inside. Decision: chrony is INSTALLED
(package available on the reference host per the plan) but the daemon is NOT
started here — time sync is handled by the Codespace VM layer; starting chronyd
inside the devcontainer could fight the platform. Documented in the runbook;
re-evaluate on a physical reference host.

## 2. Image pulls + digest records (brief step 5 pins)

```bash
docker pull -q python:3.12-slim prom/prometheus:latest grafana/grafana:latest
docker image inspect <img> --format 'ID: {{.Id}} Digests: {{json .RepoDigests}}'
```

All five pins recorded in `01-images/digests.txt` and `.env.example`:

| Image | Digest (RepoDigests, == image ID on this daemon) |
|---|---|
| onosproject/onos:2.7.0 | sha256:bc844aaafd64e6b3834c7043bad83fa1eecc6afb6984e9b4887c12e1a307a7c2 (matches the task-brief pin) |
| ubuntu:24.04 | sha256:168a88cc61bdd95c8f871e3903d4e0a525e340c2b28a70dadd6d1503ecc7c391 |
| python:3.12-slim | sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 |
| prom/prometheus:latest (3.17.0) | sha256:a6f2ddb4d32d78318cb4b13444db5bc15121785be19b74599ae1067a9a20761c |
| grafana/grafana:latest (13.4.0) | sha256:0dcf4655bb133fe9f477dadc16c89b28d3da234b4598221ea693c391ac0d68b2 |

ONOS image layout probe (state volume target):

```bash
docker run --rm --entrypoint sh onosproject/onos:2.7.0 -c 'ls /root/onos; ls /root/onos/apache-karaf-*/data; id'
# -> /root/onos/{apache-karaf-4.2.9,apps,bin,init,VERSION}; VERSION=2.7.0
# -> karaf data dir = /root/onos/apache-karaf-4.2.9/data (contains only tmp/ at build time)
# -> container runs as root
```

→ named volume `onos_state` mounted at `/root/onos/apache-karaf-4.2.9/data`
(documented in compose.yaml + runbook).

## 3. Image builds (brief steps 3-4)

- `infra/mininet-optical/Dockerfile`: reproduces the A3 PROVEN recipe
  (COMMANDS.md §4b of the spike): ubuntu:24.04 digest-pinned base; apt set
  incl. sudo + openvswitch-switch; PEP 668 marker removal +
  PIP_BREAK_SYSTEM_PACKAGES (container-local deviation, documented);
  mininet @ 6eb8973c0bfd13c25c244a3871130c5e36b5fbd7 via
  `./util/install.sh -nv` with the proven one-line pep8→python3-pep8 patch;
  mininet-optical @ 7ba048f4b91413baf1e0e916fa4d2bc3d963bea7 via
  `make depend && make install`; import + `mn --version` + `ovs-vsctl
  --version` as build-time RUN checks.

FAILURE PRESERVED — build 1 (`02-builds/emulator-build-1-fail-lsb-release.log`,
BUILD_EXIT=1): the first Dockerfile draft removed `/var/lib/apt/lists/*`
after the baseline apt install. mininet's `util/install.sh` then tries
`apt-get install lsb-release` (it does so whenever `lsb_release` is absent)
and failed with `E: Unable to locate package lsb-release` — the apt lists
were gone. The A3 proven recipe never removed the lists (spike log
mn-install.log shows lsb-release 12.0-2 installing fine from noble/main
inside the same flow). FIX: apt lists kept (Dockerfile comment documents
why).

FAILURE PRESERVED — build 2 (`02-builds/emulator-build-2-fail-pep668-order.log`,
BUILD_EXIT=1): the PEP 668 marker removal was placed BEFORE the apt layer —
but the `python3` package itself ships `/usr/lib/python3.12/EXTERNALLY-MANAGED`,
so apt restored the marker and mininet's `make install` failed again with
`error: externally-managed-environment` (identical to A3 spike attempt 2,
mn-install-2.log). FIX: marker removal moved AFTER the apt layer (the A3
proven order — emulator-install-2.sh removes it after the baseline apt),
with a build-time assert that no `EXTERNALLY-MANAGED` file survives.

Build 3 (`02-builds/emulator-build.log`): **SUCCESS** (BUILD_EXIT=0, real
3m32s from-scratch). Build-time verification captured in the log:
`mnoptical import OK: /usr/local/lib/python3.12/dist-packages/mnoptical/__init__.py`,
`mn --version` → `2.3.1b4` (matches the A3 spike pin), `ovs-vsctl (Open
vSwitch) 3.3.9` (matches the host OVS). Image identity:
ID (manifest list) `sha256:ec760734b8c8e4aa93668bc4b299f53d157d7654fdf3fd7f47579ecfad62381c`,
config `sha256:701e061d5850f767ced7eb28ef7415a17d91a5e6ab3d29127eb7710282b6b4fd`.

- `infra/gnpy/Dockerfile`: python:3.12-slim digest-pinned;
  `pip install --no-cache-dir --require-hashes -r qot/requirements.lock.txt`
  (lock sha256 218df467…db3fc1, verified identical to
  evidence/spikes/gnpy-v3/logs/lockfile-sha256.txt before the build);
  `COPY qot/` verbatim. Log: `02-builds/gnpy-build.log` —
  **SUCCESS** (BUILD_EXIT=0, real 58.6s): hashed install verified every
  artifact; `Successfully installed ... gnpy-3.0.1 ...` (24 packages).
  Image identity: ID `sha256:258cb3f6df0d3de004286c328ae7ecae095c5a04f01c2c05c960d63e31a2d28b`.
- Worker smoke (brief step 4, `02-builds/gnpy-worker-smoke.log`): disposable
  container from the built image with the model data mounted ro; malformed
  POST → HTTP 400 (ready after ~4s); valid A4-equivalent request →
  `feasible=true, osnr_db=24.7899, pre_fec_ber=0.009712, q_margin_db=3.9055,
  received_power_dbm=-20.0, gnpy_version=3.0.1` — matches the A4 spike
  results (COMMANDS.md §6) digit-for-digit. Container removed after.
- Built images are built SEQUENTIALLY (4 vCPU host, brief risk note).
- Built-image identities recorded post-build in the runbook §Image pins.

## 4. G2 verification cycle (brief step 7)

Sequence: `doctor → build → up → validate → status → down → up → status`,
each captured under `03-g2-cycle/` as:
`01-doctor.log`, `02-build.log`, `03-up.log`, `04-validate.log`,
`05-status-1.log`, `06-down.log`, `07-up-2.log`, `08-status-2.log`.
The diffable service inventory printed by `labctl up`/`status` is extracted
twice (`inventory-1.txt` from 05-status-1, `inventory-2.txt` from
08-status-2) and diffed (`inventory.diff` — must be empty).

### 4.0 build (cycle step 2)

`./scripts/labctl build` → `02-build.log` — BUILD_EXIT=0, both fully
cached (0s each). Image IDs reported by this rebuild differ from the
from-scratch builds' IDs (`98a09763…` vs `ec760734…` for the emulator;
`0f250892…` vs `258cb3f6…` for gnpy) — verified NOT a content change:
both rebuilds report the exact config `Created` timestamps of the original
builds (03:39:15.026732688Z / 03:41:29.435788634Z), i.e. byte-identical
content. Cause: this daemon exports BuildKit provenance attestations, whose
timestamp makes each build's manifest-list ID unique while content is
identical. Recorded in the runbook §Image pins (identity note).

### 4.0b up (cycle step 3) + validate (cycle step 4)

`./scripts/labctl up` → `03-up.log` — UP_EXIT=0: OVS module state ensured
(idempotent loader), all 5 services healthy, inventory printed (below).
Supplementary capture `03b-netns-bind-addrs.txt`: `ss -ltn` inside the
emulator container proves ONOS binds `*:8181`/`*:8101` (netns-internal, no
docker-proxy) and the published ports 8077/9090/3000 are `127.0.0.1`-only.

`./scripts/labctl validate` → `04-validate.log` — **VALIDATE_EXIT=0, ALL
PASS**: V1 authenticated REST (169 apps on fresh ONOS); V2 both OARs
ACTIVE via `POST /onos/v1/applications` (first attempt each — no retries
needed this run); V2 cascade all five apps ACTIVE; app ids:
drivers.optical id=45, optical-model id=12, drivers.opticalemulator.roadm
id=174, emulatorConfig.app id=175, restsb id=4 (all ACTIVE; recorded in
the runbook §3); V2b 1.x endpoint → HTTP 405 (negative control); V3 gnpy
malformed POST → 400; V4 emulator import/mn/ovs-vsctl/host-OVSDB all OK;
V5a emulator→ONOS REST HTTP 200 over the shared netns; V5b identical
listen-socket sets in both containers (24 listeners) — shared netns proven.

DISCREPANCY FOUND AND FIXED (honesty note): the V5b PASS message in
`04-validate.log` contains a hardcoded parenthetical ("incl. ONOS
8181/8101/6653") written by the agent when the probe was added. The
supplementary capture `04b-netns-6653-after-driver.txt` (taken AFTER the
driver app went ACTIVE) shows 6653 is NOT bound in this ONOS 2.7 state —
the parenthetical's 6653 claim was wrong (the 8181/8101 part is correct;
the underlying check — identical listener sets in both containers — is
unaffected and genuinely passed). Fixes applied: labctl's message text
corrected (dynamic count, no port claims), runbook §Port table 6653 row
updated with the empirical finding. The original log is NOT edited; this
note is the record.

Decisions recorded before/while running:
- Doctor runs BEFORE any `up`, so its port-conflict check sees a quiet host.
- First attempt was `doctor --quick` (`01-doctor-quick-fail-skip.log`,
  DOCTOR_EXIT=1). Diagnosis: EVERY check passed (failures=0, foundation
  additions 10/10 PASS) but `--quick` produces exactly one SKIP
  (preflight-ubuntu.sh line 178), and the script's own qualification logic
  is `FAILURES > 0 || SKIPS > 0 → NOT_QUALIFIED` (line 202) — so `--quick`
  can NEVER exit 0. It is a fast triage tool, not a gate. This is the
  read-only preflight's documented semantics ("full preflight required
  before suitability decision"); the script was NOT modified.
- Resolution: the acceptance run uses the FULL `./scripts/labctl doctor`.
  The full run's Mininet-Optical probe clones upstream `master`; verified
  2026-12-16 that `master` == `7ba048f4b91413baf1e0e916fa4d2bc3d963bea7`
  == the image-build pin (git ls-remote), so the probe tests exactly the
  pinned code — the quick-mode rationale ("probe tracks master, not the
  pin") is moot.
- `doctor --quick` REMAINS valid for the negative-case run (§5): there the
  exit code is driven by real OVS FAILs, not the SKIP.

### 4.0c FINDING — second up FAILED: persisted ONOS state + custom OAR = broken restart

`./scripts/labctl up` (second up, cycle step 7) → `07-up-2.log` —
**UP2_EXIT=1**: four services healthy, `container sdon-lab-onos-1 is
unhealthy`. Failure evidence captured in
`07-up-2-onos-unhealthy-evidence.log`:

- ONOS up ~9.5 min, healthcheck failing continuously; direct probe of the
  healthcheck endpoint returns **HTTP 404** (Jetty answers; the REST web
  app is not deployed).
- ONOS log root cause (captured): at boot, karaf FeaturesService throws
  `Error resolving artifact
  org.onosproject.emulatorConfig:emulatorConfig-app:xml:features:1.0-SNAPSHOT:
  Could not find artifact ...` (repeated, then `FeaturesServiceImpl ERROR
  Error notifying listener about the current state`), followed by a
  pax-web `WebAppPublisher/WebObserver` deployment exception — the REST
  WAR never deploys.
- Mechanism: `labctl validate` (cycle step 4) installed the A3
  emulatorConfig OAR into the persisted `onos_state` volume. On restart,
  karaf re-resolves the app's feature descriptor from the persisted state;
  the A3-built OAR's feature artifact is not resolvable at boot (its
  repository is not self-contained in the karaf data dir). The roadm OAR
  (ONOS-source-built) is NOT named in any error.
- Consequence: ONOS state persistence across restart is incompatible with
  the custom emulatorConfig OAR as packaged. The OARs are READ-ONLY spike
  artifacts — repackaging is an A0 decision. Foundation-level workaround:
  `labctl reset` (fresh volume) before `up` after any OAR install; compose
  unchanged (the volume is a plan requirement — removing/changing it is
  A0's call).
- Control test (proves the FOUNDATION is reproducible and isolates the
  culprit to the OAR): `labctl reset` → `05-reset/reset.log` (VERIFIED
  CLEAN) → up → down → up → status, with NO OAR installs. Result below.

**A0 ruling (2026-12-16) + fix:** A3 spike evidence already established
"apps survive docker restart; FULL container recreation requires OAR
re-install" (`05-onos-emulator-integration/restart-resilience.txt` — its
NOTE: "A full docker rm -f + recreate loses installed OARs; re-run the
install steps"). The gap is that labctl did not recover from recreation.
Ruling: FIX IN labctl — `up` idempotently ensures the two OARs are
installed + ACTIVE (GET first, install only what is missing via
POST /onos/v1/applications JSON body, bounded waits, non-zero if an app
cannot reach ACTIVE); volume retention across `down` stays (a feature;
`reset` remains the clean-state path). Evidence rules: original failing
up-2 log untouched; re-run the failed segment as `07c-*`; second-run
inventory must match inventory-1.

**Fix implemented (labctl, A1-owned):**
1. `ensure_oars()` — new: GET /onos/v1/applications (authenticated); for
   each OAR (driver first, A3 smoke order): skip if app already ACTIVE,
   else docker cp + POST install (6×10s retry pattern) + bounded ACTIVE
   wait (12×5s); non-zero if an app cannot reach ACTIVE.
2. `cmd_up` — calls `ensure_oars` after `compose up -d --wait` succeeds;
   if `--wait` fails with ONOS unhealthy AND the ONOS log carries the
   `Could not find artifact org.onosproject.emulatorConfig` signature, it
   prints the §9 item 8 diagnostic + recovery guidance (reset) instead of
   failing silently. (The up-2 boot-break signature is a SEPARATE failure
   mode from "apps missing after recreation": there, REST itself is dead,
   so no GET/POST can run — see the case-B scope test below.)
3. `cmd_validate` V2 — idempotent: verifies via GET and skips install for
   apps already ACTIVE (validate-after-ensure must not false-fail).
Re-run (A0 sequence, post-fix): control up (post-reset, no anomaly:
`07b-up-2-after-reset.log` UP2B_EXIT=0) → down (`07c-down.log`, volume
retained) → up (`07c-up.log`).

**07c-up RESULT: UPC_EXIT=1 — the A0 fix could not even run.** ONOS
unhealthy again, REST 404 — but with a DIFFERENT error than 07-up-2:
`WebAppPublisher ERROR: No LoginService for BasicAuthenticator/FormAuthenticator`
(pax-web webapp deployment failure) and NO emulatorConfig feature-resolution
error — because the control up (07b) ran with the OLD labctl (no
ensure_oars) and no validate, so the volume held PLAIN ONOS state only.
Conclusion: the recreation boot-break is MORE GENERAL than the OAR
hypothesis — persisted state of any kind breaks recreation. The
idempotent OAR ensure cannot help: REST itself is dead, so no GET/POST can
run. Evidence: `07c-up.log`, re-probed in
`07c-onos-restart-mechanism-test.log`.

**Mechanism tests (07c-onos-restart-mechanism-test.log):**
- `docker restart` on the SAME container (same persisted volume): REST
  still 404 after 180s of polls — and the boot-2 log shows a SECOND,
  different failure: `AtomixClusterStore — ServiceException: Could not
  obtain lock` (+ "Service factory returned null"). A stale lock from the
  degraded/killed boot-1 process.
- `docker diff` capture: container-layer changes are only apps/ active
  flags, karaf.pid, lock, instances/, hsperfdata — the karaf DATA is all
  in the volume (cache, db, generated-bundles, kar, log, port, tmp).
- A3 spike comparison (smoke.sh line 52): `a3-onos-spike` was started
  `docker run -d --name ... --network host $IMG` — **NO data volume**.
  A3's "apps survive docker restart" therefore tested CONTAINER-LAYER
  persistence on a healthy container; volume-backed persistence across
  recreation was NEVER tested by A3. The A0-cited restart-resilience
  evidence does not cover our failure mode.
- Broken-state snapshot: `07c-broken-state-snapshot.log` (data/ tree,
  db/ listing, karaf.log tail).

**Working hypothesis (under test, 07d-*):** the ONOS image has no
STOPSIGNAL and compose has no stop_grace_period → `docker compose down`
gives karaf the default 10s grace → JVM/karaf shutdown is SIGKILLed →
persisted equinox cache / atomix storage left inconsistent → next boot
fails (various signatures: No LoginService, Could not obtain lock,
feature-resolution). TEST: reset → up (healthy) → `docker stop -t 120`
(graceful) → `docker rm` → `labctl up` (recreation). If the recreation
boots healthy, root cause = unclean shutdown and the fix is a
`stop_grace_period` in compose.yaml (A1-owned) — keeping the volume and
A0's ensure_oars fix both intact. If it still fails, the volume-backed
recreation is fundamentally broken and A0 must rule (options: drop the
volume mount / accept reset-only workflow / upstream fix).

**A0 supplement (2026-12-16) — fix policy, root cause first:**
1. Let the experiment decide. If `stop_grace_period` on the onos service
   ALONE makes down→up→validate→status pass with identical inventory
   (run it at least twice), prefer that one-line compose.yaml fix and do
   NOT keep the labctl idempotent-OAR-ensure logic unless evidence shows
   it is still needed. Simplicity wins between equal-correctness fixes.
2. If graceful stop does NOT fully fix it: fall back to the original
   ruling (idempotent OAR ensure); if BOTH are needed, implement both
   and document why.
3. Preserve the original failing 07-up-2 log; document in runbook §9
   both hypotheses, the discriminating experiment, the chosen fix, and
   the recovery proof (down → up → validate → status, inventory diff
   passing).
4. Write-up must reconcile with A3: if graceful stop makes OARs survive
   recreation via the volume, explain explicitly what survived vs what
   A3 saw ("apps survive docker restart; full recreation needs OAR
   re-install" — A3 tested container-layer persistence on a HEALTHY
   container with NO volume; A3 never tested volume-backed recreation),
   so the two evidence sets do not contradict on the page.

**ROOT CAUSE FOUND (07e-e1-diagnosis.log) — graceful-stop hypothesis
DISPROVEN as stated; real cause is a PID-1 signal problem:**
- `docker stop -t 120` on a HEALTHY container took exactly 2m00.2s:
  karaf never exited on SIGTERM even with a 120s grace (07d experiment
  log). karaf.log shows ZERO shutdown traces — the JVM never began
  shutting down.
- Process tree: PID 1 = `/bin/sh .../bin/karaf server server server`;
  java is a CHILD (PID 64), not exec'd. Karaf's `server` mode keeps the
  shell in a JVM-restart loop (to support RC=10 JVM restarts), so it
  cannot exec java. Docker sends SIGTERM only to PID 1; a plain `sh`
  PID 1 with no handler => the kernel DROPS the signal (PID-1 signal
  semantics) => java never sees SIGTERM => every stop ends in SIGKILL
  => persisted equinox cache / atomix partition state (db/partitions/
  *.lock, cache/cache.lock — captured in 07d-corrupted-volume-deep.log)
  left inconsistent => next boot fails (No LoginService / Could not
  obtain lock / feature-resolution — signatures vary with what the kill
  interrupted).
- This also explains why NO stop_grace_period value can ever help:
  signal delivery, not shutdown speed, is the problem. And why A3's
  container-layer restart "worked": same SIGKILL every time — but A3's
  state survived because... (see reconciliation note below; the volume
  case fails where the layer case happened to survive — the atomix
  partition locks + equinox cache in the persisted volume are what the
  recreation boot trips on).
- FIX (compose.yaml, A1-owned, 2 lines on the onos service):
  `command: daemon` — karaf's `daemon` mode is IDENTICAL to `server`
  except `KARAF_EXEC=exec` (verified: bin/karaf arg parser sets
  KARAF_EXEC="exec" for 'daemon'; launch sites use ${KARAF_EXEC} "${JAVA}")
  — so the exec chain onos-service->karaf->java makes JAVA PID 1 and
  SIGTERM reaches the JVM natively. Plus `stop_grace_period: 60s` so the
  JVM shutdown hooks have room (only meaningful now that the signal is
  delivered). No labctl change needed for this; ensure_oars stays for
  now pending A0's final call (see A0 supplement point 1 — decision
  after the verification cycles below).
- Verification cycles: 07f-* (reset -> up [java=PID1 check] -> down
  [TIMED graceful stop + volume karaf.log shutdown-trace check] -> up
  [boot from cleanly-stopped state] -> validate -> status -> inventory
  diff), run TWICE per A0.

**07f results — daemon-mode fix WORKS for shutdown, but a SECOND
failure mode (A) blocks recreation:**
- 07f-up: healthy; PID 1 = java (07f-pid1-verification.log) — the exec
  chain (onos-service -> karaf script -> KARAF_EXEC=exec -> java) works;
  ensure_oars installed both OARs (missing -> ACTIVE in ~2s each).
- 07f-down: DOWN_DURATION=11s for the whole stack (vs 120s hang +
  SIGKILL before the fix); volume karaf.log shows the FULL graceful
  shutdown sequence (driver subsystem stop -> pax-web extensions
  destroyed -> watchdogs stopped -> JMX agent stopped -> MBeans
  unregistered, on the FelixStartLevel shutdown thread). One WARN during
  teardown is explicitly skipped by pax-web (jersey servlet not in any
  context — known benign teardown race). SIGTERM problem: SOLVED.
- 07f-up2 (recreation from the cleanly-stopped state): STILL UNHEALTHY,
  REST 404 — but with the ORIGINAL 07-up-2 signature: karaf
  FeaturesService cannot resolve
  `org.onosproject.emulatorConfig:emulatorConfig-app:xml:features:1.0-SNAPSHOT`
  (searched system.repository file:/root/onos/apache-karaf-4.2.9/system/
  + remote snapshot repos) -> FeaturesServiceImpl ERROR -> pax-web REST
  webapp never deploys.

**MODE A mechanism (traced to ground, 07g-*):**
- The persistent record is in the ATOMIX store inside the volume:
  `data/db/partitions/data/partitions/1/raft-partition-1-1.log` contains
  the bare maven coordinate
  `mvn:org.onosproject.emulatorConfig/emulatorConfig-app/1.0-SNAPSHOT/xml/features`
  (grep -a evidence captured). At boot, ONOS replays the store, sees the
  app record, re-triggers activation -> karaf resolves the mvn:
  coordinate -> artifact exists NOWHERE (not in system.repository —
  verified absent; the only copy ever existed inside the OAR installed
  from /tmp, container layer) -> boot fails.
- KEY: the record is a COORDINATE, not a file path — so installing the
  OAR from a persistent location would NOT change anything (the resolver
  never looks at the OAR file). The 07f graceful shutdown was
  irrelevant to Mode A; Mode A is triggered by the app RECORD itself.
- Mode B (07c: No LoginService on PLAIN state) was a SIGKILL-corruption
  signature; with daemon-mode clean shutdown it is expected to vanish —
  the 07g verification cycle below tests exactly that (after down-time
  uninstall, the volume holds base state + clean shutdown = Mode B's
  preconditions minus the SIGKILL).

**FIX DESIGN (labctl, A1-owned; compose daemon-mode fix kept):**
- `labctl down`: BEFORE compose down, if ONOS REST is reachable, UNINSTALL
  the two lab OARs (removes the app records from the atomix store so the
  next boot has nothing to re-resolve). Tolerant of REST-down (stack
  already down -> skip).
- `labctl up`: unchanged (compose up + ensure_oars re-installs what is
  missing — this IS the A3 semantics "full recreation => re-run the
  install steps", now guaranteed by labctl instead of left to the
  operator).
- This reconciles with A3 (A0 supplement point 4): A3 saw "apps survive
  docker restart; FULL recreation loses OARs" because A3 installed from
  container-layer /tmp and never uninstalled on stop — same Mode A
  record problem. With labctl's down-time uninstall + up-time ensure,
  recreation is deterministic: clean boot, then re-install. What
  SURVIVES recreation via the volume: karaf runtime state (clean,
  bootable) — NOT app state (by design: apps are re-installed, matching
  A3's observed semantics).
- Crash resilience: if the host dies without a clean `down`, the volume
  keeps the app record -> next `up` fails with the Mode A signature ->
  cmd_up's diagnostic fires (prints the reset recovery). No silent
  workaround (A0 rule); `reset` remains the clean path.

**A0 scope check (2026-12-16) + implementation:**
- Q: which design did 07f select? A: the down-time uninstall (graceful
  stop ALONE provably insufficient — 07f-up2 failed from the cleanly-
  stopped state on the Mode A feature-resolution error). Conditions
  accepted: (a) runbook §9 justification citing discriminating evidence
  [DONE — §9 item 8 rewritten], (b) changed `down` semantics documented
  explicitly [DONE — §9 item 8 + usage text: down now mutates ONOS app
  state before stopping; volume retains bootable karaf state, NO lab-app
  records], (c) full cycle proven twice with identical inventory [running
  — 07h-* cycle 1, 07i-* cycle 2]. After two passes: STOP adding
  mechanisms; stats/negative-case/cleanup/commit/report.
- Uninstall API verified empirically (07g-uninstall-api-test.log):
  `DELETE /onos/v1/applications/<name>` -> HTTP 204 (no prior deactivate
  needed); both lab OARs gone; base apps (drivers.optical, optical-model,
  restsb) stay ACTIVE; app count returns to the fresh-ONOS baseline 169.
- labctl implemented: `uninstall_lab_oars()` runs at the top of `cmd_down`
  (emulatorConfig first, then roadm; 204/404 = ok, other codes = loud
  WARN without failing down; REST unreachable = skip; single verification
  GET that both records are gone). Usage text + runbook updated.
- Cycle 1 (07h-*): down succeeded (uninstall 204s + store verified clean),
  but up FAILED (UP_EXIT=1) with the ORIGINAL Mode A signature —
  uninstall-on-down alone is insufficient.

**07h cycle-1 failure -> MODE B discovered and isolated (07h-modeB-tests.log):**
- Mechanism traced: the Mode A trigger is NOT (only) the atomix app records
  — it is karaf's OWN features-service persistence in the volume:
  `data/cache/bundle11/data/state.json` "repositories" array, which karaf
  WRITES at OAR install time (both `mvn:` coordinates) and NEVER removes on
  app uninstall. On recreation, karaf re-resolves every repository entry;
  the lab coordinates resolve nowhere -> FeaturesService ERROR -> REST web
  app never deploys -> 404. (Both entries had to go: the first retest only
  removed the emulatorConfig one and the boot then failed on the roadm
  entry — captured in 07h-statejson-test.log.)
- After surgically removing BOTH repository entries (python json rewrite),
  feature resolution went clean (zero resolution errors) but a NEW failure
  appeared = MODE B: `IllegalStateException: No LoginService for
  BasicAuthenticator/FormAuthenticator in ConstraintSecurityHandler` —
  both webapps (onos/v1 REST + onos/ui GUI) registered their contexts but
  their Jetty security handlers failed to start -> 404 persists. Same
  signature as 07c (plain-SIGKILL state) — so Mode B is NOT shutdown
  dirtiness, NOT the app records, and NOT mode-A masking.
- Discriminating tests (07h-modeB-tests.log):
  1. Plain restart of the broken container (warm cache, same volume):
     STILL 404 -> persistent state poison, not a boot race.
  2. Purge `data/cache` ONLY (keep db/log/generated-bundles): REST READY
     (HTTP 200) -> Mode B poison lives INSIDE data/cache; bundle213
     (emulatorConfig jar) was already absent pre-purge, so the poison is
     cache state other than that bundle dir (felix cache and/or the
     state.json my python rewrite touched — karaf writes state.json
     COMPACT, my rewrite used spaced json.dump separators; format
     hypothesis under retest below).
- Open question retested (format hypothesis): reproduce Mode A with
  karaf's own writer (reinstall OARs -> karaf re-adds the repository
  entries itself -> labctl down -> up = Mode A repro), then remove the
  entries with a COMPACT-format-preserving edit. If that boots healthy,
  Mode B was an artifact of my spaced-format rewrite; if it fails, a real
  felix-cache poison exists. Either way the chosen fix is the same:
  purge the regenerable karaf cache on down.
- FIX DESIGN v2 (supersedes uninstall-only): `labctl down` = (1) REST
  uninstall of both lab OARs (removes atomix app records — needed because
  with the cache purged the OAR bundles are gone, so surviving app records
  would re-trigger Mode A on replay), then compose down, then (2) purge
  `data/cache` inside the volume via a one-shot helper container (felix
  cache + karaf features state are fully regenerable; karaf.log in
  data/log is kept). `labctl up` unchanged (compose up --wait +
  ensure_oars reinstalls). Net effect: down leaves the volume in a
  provably bootable state; up is deterministic. Volume retention across
  down is KEPT (A0 ruling) — only the regenerable cache subdir is purged;
  logs and atomix db survive.
- Cycle 1 (07h-*): down (exercises the 404/already-absent path — the API
  test had uninstalled both) -> up (ensure_oars re-installs) -> validate
  (V2 idempotent path) -> status. Cycle 2 (07i-*): down exercises the
  204 uninstall path (apps present after cycle 1) -> up -> validate ->
  status. Inventory-2 (cycle 2 status) must diff-clean against
  inventory-1.

**Mode B VERDICT + fix v2 implementation + A0 decisive protocol:**
- 07h cycle 1 result: down OK (uninstall 204s + store verified clean),
  up FAILED (UP_EXIT=1) with the ORIGINAL Mode A signature — proving
  uninstall-on-down alone insufficient. Repro with karaf's own writer:
  reinstall both OARs (ACTIVE) -> karaf re-adds both `mvn:` repository
  entries to state.json itself -> labctl down (entries survive uninstall;
  grep-verified present) -> labctl up -> Mode A reproduced
  (07h-modeB-tests.log).
- COMPACT-format discriminator (answers A0 guardrail 1's "artifact vs
  genuine poison" question EXPLICITLY): removed both repository entries
  with `json.dumps(separators=(',',':'))` — byte-format identical to
  karaf's own writer (verified: no ", " anywhere in output) — then
  started: STILL 404 with 2 `No LoginService` errors. **VERDICT: Mode B
  is a GENUINE poison inside the felix bundle cache state, NOT an
  artifact of the earlier spaced json.dump rewrite.** state.json is
  exonerated (clean + compact yet broken); the exact offending file was
  NOT isolated further — proven boundary = `data/cache/**` (E1 purge
  fixes; everything else identical). Stated in runbook §9 item 8.
- fix v2 IMPLEMENTED in labctl (superseding uninstall-only):
  `purge_karaf_cache()` added — runs AFTER `compose down` in cmd_down;
  volume discovery via `docker volume ls` (exactly-one-match guard);
  purge = `docker run --rm --entrypoint rm -v sdon-lab_onos_state:/data
  "$ONOS_IMAGE" -rf /data/cache` (same digest-pinned image, no new
  dependency) + `ls` scope-verification run. EXACT scope: removed
  `<vol>/cache/**` ONLY (regenerable: felix rebuilds from system repo,
  state.json rewritten each boot — observed every time); SURVIVES
  data/log/** (karaf.log), data/db/** (atomix), generated-bundles, kar,
  port, tmp. Full command visible in labctl source + runbook §9 item 8
  (A0 guardrail 2 satisfied). Usage text + comments updated; bash -n OK.
- A0 decisive proof protocol (guardrail 1): reset (VERIFIED CLEAN) ->
  up -> validate -> down -> up -> validate -> status, captured; cycle 1
  = 07i-* (launched), cycle 2 = 07j-* (after cycle 1 passes); inventories
  2/3 must diff-clean against inventory-1. Only then is the cycle
  declared proven. After two passes: stats refresh, negative case,
  cleanup verify, commit, report — no further mechanisms (guardrail 4).
- **CYCLE 1 (07i-*) RESULT: PASSED — the G2 down->up segment is FIXED.**
  All seven steps EXIT=0: RESET (VERIFIED CLEAN) -> UP1 -> VALIDATE1 ->
  DOWN (uninstall 204 x2 + store-verified-clean + cache purge executed)
  -> UP2 (recreation: ONOS HEALTHY; ensure_oars re-installed both OARs,
  missing -> ACTIVE in ~1s each) -> VALIDATE2 (V2 idempotent path; 171
  applications = 169 base + 2 lab) -> STATUS. Inventory extraction note:
  the first extraction (`sed '/^SERVICE/,$p'`) wrongly included the
  post-table PROBE/HEALTH lines (diff showed additions only, service rows
  identical); corrected extraction = SERVICE line up to the following
  blank line (`awk '/^SERVICE/{f=1} f&&/^$/{exit} f'`). Re-diffed:
  **INVENTORY_DIFF_1_2=CLEAN** (inventory-2.txt == inventory-1.txt).
  This is the first time the recreation segment passed end-to-end —
  fix v2 (daemon signal fix + uninstall-on-down + cache purge +
  ensure-on-up) is proven for cycle 1.
- **CYCLE 2 (07j-*) RESULT: PASSED — `INVENTORY_DIFF_1_3=CLEAN`.**
  Same protocol, same result: all seven steps EXIT=0 (reset VERIFIED
  CLEAN -> up1 -> validate1 -> down [uninstall 204 x2 + purge] -> up2
  [recreation healthy; ensure re-installed both OARs, missing -> ACTIVE
  ~1-2s] -> validate2 [171 apps] -> status). inventory-3.txt ==
  inventory-1.txt == inventory-2.txt.
- **G2 VERDICT: PASS (on the fixed cycle).** Both cycles identical
  inventories; the originally failing down->up segment (07-up-2, 07f-up2,
  07h-up — failures preserved) now passes deterministically. Per A0
  guardrail 4: no further mechanisms; proceed to stats refresh, negative
  case, cleanup verify, commit, report.

### 4.1 doctor

Command (attempt 1): `./scripts/labctl doctor --quick` →
`01-doctor-quick-fail-skip.log` — FAIL as described above (failure
preserved, not a host problem: preflight=1, foundation_failures=0).

Command (attempt 2): `./scripts/labctl doctor` (full) →
`01-doctor-edit-during-run-artifact.log`. Every check genuinely PASSED
(preflight exit 0, status=PRELIMINARILY_SUITABLE failures=0 skips=0,
Mininet-Optical source-install probe PASS, foundation additions 10/10 PASS,
`DOCTOR RESULT: PASS` printed) — but the script then died with
`line 474: mmand: command not found` (exit 127). Root cause: the labctl
file was EDITED (V5 validate probes added) WHILE the script was running;
bash reads scripts incrementally by byte offset, so the mid-run edit
corrupted the parser's position in the epilogue. Harness error, not a
script or host defect — the read-only preflight and every probe ran to
completion before the corruption. Fix: file frozen during runs; clean
re-run below. Lesson recorded for future agents: never edit a running
bash script.

Command (attempt 3, acceptance run): `./scripts/labctl doctor` (full,
file frozen) → `01-doctor.log` — **PASS** (DOCTOR_EXIT=0, 2m34s):
preflight `Summary: status=PRELIMINARILY_SUITABLE failures=0 skips=0
warnings=0`, exit 0; Mininet-Optical isolated source-install probe PASS
(make depend/install + `import mnoptical` succeeded in a disposable
privileged container against upstream `master` == the pin); ONOS
disposable startup + authenticated REST PASS; GNPy isolated install PASS;
foundation additions 10/10 PASS. NOTE: the `mv` of the attempt-2 log and
this background launch were issued in the same parallel batch and raced:
the new shell opened the old inode of `01-doctor.log`, then the `mv`
renamed that inode — so this run's output landed in
`01-doctor-edit-during-run-artifact.log` (and the attempt-2 file content
was truncated by the opening shell; the attempt-2 incident itself is
fully documented above — error line, root cause, and the fact that every
check had passed — which is the substance of that evidence). Post-run
fix applied: the acceptance log was renamed to `01-doctor.log` and the
trailing `DOCTOR_EXIT=` line re-appended. Lesson: never `mv` a log path
that a running background command has open, and never batch a rename with
the launch of its replacement.

## 5. Negative-case proof (brief: automated tests)

Goal: prove `doctor`'s probes bite — with the OVS kernel module forced off,
doctor MUST exit non-zero; then reload via the proven script.

Planned commands (captured under `04-negative-doctor/`):

```bash
# 1. force the module state off. ALL THREE modules must go (openvswitch
#    depends on nsh -> nf_conncount): if nsh/nf_conncount stay loaded,
#    load-ovs-kernel-modules.sh's insmod hits EEXIST and set -e aborts it.
#    Stop daemons first (ovs-ctl stop), then rmmod in dependency order.
sudo /usr/share/openvswitch/scripts/ovs-ctl stop
sudo rmmod openvswitch && sudo rmmod nsh && sudo rmmod nf_conncount
lsmod | grep -E '^openvswitch|^nsh|^nf_conncount'   # capture: all gone

# 2. doctor must FAIL (non-zero exit; preflight "OVS kernel module" +
#    "OVS daemon/database" FAIL, plus the labctl foundation addition FAIL)
./scripts/labctl doctor --quick 2>&1 | tee 04-negative-doctor/doctor-ovs-off.log

# 3. reload via the proven script (idempotent; stops stale daemons, loads
#    BTF-stripped modules, restarts daemons, runs a dataplane add-br probe)
scripts/host/load-ovs-kernel-modules.sh 2>&1 | tee 04-negative-doctor/reload.log

# 4. verify reload: lsmod shows openvswitch; ovs-vsctl show works
```

Note: a second full doctor run after reload is NOT repeated — the G2 cycle's
doctor (step 4.1) already proves doctor PASSes with the modules loaded, which
is the recovery half of the proof. This keeps the negative case to one
doctor run. `--quick` IS acceptable here (unlike the acceptance run): the
OVS-module-off state produces genuine preflight FAILs ("OVS kernel module",
"OVS daemon/database") plus the labctl foundation FAIL, so the non-zero exit
is driven by real failures, not by the quick-mode SKIP.

**RESULT (executed 2026-12-16, `04-negative-doctor/`): PROVEN — doctor's
probes bite.**
1. `00-final-down.log`: final `labctl down` (fix-v2 path: uninstall 204 x2
   + store-verified + cache purge), DOWN_EXIT=0.
2. `01-modules-off.log`: ovs-ctl stop + `rmmod openvswitch && rmmod nsh &&
   rmmod nf_conncount` (RMMOD_CHAIN_EXIT=0); lsmod verification: ALL THREE
   MODULES GONE.
3. `doctor-ovs-off.log`: `labctl doctor --quick` -> **DOCTOR_QUICK_EXIT=1**
   with GENUINE failures: preflight "FAIL: OVS kernel module - not
   loaded/present" + "FAIL: OVS daemon/database - cannot contact OVSDB"
   (Summary: NOT_QUALIFIED failures=2 skips=1) + labctl foundation
   "FAIL: OVS kernel module - NOT loaded — run
   scripts/host/load-ovs-kernel-modules.sh". DOCTOR RESULT: FAIL
   (preflight=1, foundation_failures=1).
4. `reload.log`: `scripts/host/load-ovs-kernel-modules.sh` -> RELOAD_EXIT=0,
   "OK: openvswitch kernel module loaded, OVS daemons responsive, dataplane
   probe passed".
5. `02-reload-verify.log`: lsmod shows openvswitch + nsh + nf_conncount
   loaded; `ovs-vsctl list-br` empty + exit 0 (daemon healthy, no lab
   bridges).

## 6. Resource measurements (brief step 8)

`docker stats --no-stream` of the running stack recorded in `06-stats/`:
- `stats-1.log` — first healthy up (baseline).
- `stats-2.log` — post-fix-v2, cycle-2 proven stack (OARs re-installed):
  onos 677.9 MiB/0.91%, grafana 251.5 MiB, gnpy 69.4 MiB, prometheus
  42.7 MiB, emulator 772 KiB idle — agrees with stats-1 within variance.
Limits set/deferred decisions in the runbook §10 (measured values + the
named Phase 3/4 trigger for compose limits; no limits set at foundation
level — deferral with trigger, not omission).

## 7. Reset verification (brief: clean up lab state each cycle)

After the G2 cycle leaves the stack UP (and stats are captured), the cycle
ends with `./scripts/labctl reset` → `05-reset/reset.log`. Reset order:
`mn -c` in the running emulator → `compose down -v --remove-orphans` →
delete ONLY `lab-*`-prefixed OVS bridges → self-verification (containers,
volumes, bridges).

## 8. Final clean-state verification (after the last down)

Independent checks (NOT labctl's own self-verification — a second pair of
eyes) captured in `07-cleanup/final-verify.log`:

```bash
docker ps -a --filter name=sdon-lab          # expect: no containers
docker volume ls --filter name=sdon-lab      # expect: no volumes
sudo ovs-vsctl --no-heading list-br          # expect: no lab-* bridges
ip netns list 2>/dev/null                    # expect: no lab netns
ss -ltn | grep -E ':(8181|8101|8080|8077|9090|3000)\b'   # expect: no listeners
```

**RESULT (executed 2026-12-16): VERIFIED CLEAN.** Final lab action was
`labctl reset` (`05-reset/reset-final.log`, RESET_FINAL_EXIT=0, "RESET
RESULT: VERIFIED CLEAN") after the negative case left the stack down.
`07-cleanup/final-verify.log` (independent checks): no sdon-lab
containers, no sdon-lab volumes, no OVS bridges (list-br empty, exit 0),
no lab netns, NO listeners on 8181/8101/8080/8077/9090/3000. The two
local build images (`sdon-lab/gnpy:local`, `sdon-lab/optical-emulator:local`)
are kept — they are deliverables, not residue.

Optional image-capability proof (NOT part of the G2 gate): run the official
`examples/simplelink.py test` inside the built emulator image with the stack
DOWN (6653 free — A0's `controller=[]` ruling exists precisely because ONOS
holds 6653 in the shared netns; A3 proved the official example fails while
6653 is occupied: `simplelink-fail-6653.log`). The script self-cleans
(`net.stop()` at exit; `cleanup()` at start). Log:
`02-builds/simplelink-official-proof.log`. After it, §8's checks are re-run
to confirm the host is still clean.

**SKIPPED (decision, recorded):** the optional simplelink proof was NOT
executed — A0 guardrail 4 ("STOP ... No further mechanisms") plus its
explicit non-gate status. A3's 6653-occupation evidence + the netns
listener captures (03b, 04b) already cover the underlying fact.