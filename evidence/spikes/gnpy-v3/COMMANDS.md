# COMMANDS.md — TASK-A4-001 GNPy v3 spike (running log)

Every command that produced or verified evidence for this spike, in order.
Worktree: `/workspaces/sdon_lab-wt/spike-a4`, branch `spike/a4-gnpy`.
Python env: `.venv` (uv-managed, CPython 3.12.3 from `/usr/bin/python3.12`).
Note: `uv` lives in `~/.local/bin`; every shell session starts with
`export PATH="$HOME/.local/bin:$PATH"`.

Rules honoured: no fabricated output; failures preserved (see the lockcheck
ImportError note in section 2b); evidence inputs hashed before use.

## 0. Environment assessment

```bash
python3 --version            # Python 3.12.3
uname -a                     # Linux, x86_64, Ubuntu 24.04.5 (Codespaces)
nproc; free -g               # 4 vCPU / ~15.6 GiB  -> footprint kept modest, no containers
```

Environment deviations are documented in the MAIN repo (read-only for this
task): `/workspaces/sdon_lab/evidence/environment/codespaces-01/assessment.md`.

## 1. Version pinning research (GNPy 3.0.0 vs 3.0.1)

```bash
# PyPI metadata + wheel hashes for every gnpy release
curl -s https://pypi.org/pypi/gnpy/json > /tmp/opencode/gnpy-pypi.json
# gnpy 3.0.1 wheel sha256:
#   c091907db2cd44787684c1ddcf6d9dcd53e25fb1b4cdba51041cf2a1f9345b49
# gnpy 3.0.0 wheel sha256:
#   34656d16b866697c30337c2b4312360ea8c91300bfafe44e5f67dcea136801a0

# diff between the two tags
curl -s https://api.github.com/repos/Telecominfraproject/oopt-gnpy/compare/v3.0.0...v3.0.1
# -> exactly 1 commit, "fix: update python release in dockerfile"
#    (python:3.9-slim -> python:3.12-slim in Dockerfile only; zero library code change)

# clone the pinned tag and verify the commit hash
git clone --depth 1 --branch v3.0.1 https://github.com/Telecominfraproject/oopt-gnpy.git \
    /tmp/opencode/oopt-gnpy-v301
cd /tmp/opencode/oopt-gnpy-v301 && git rev-parse HEAD
# -> fd32bf544310ac76172224bf2c2054a7d4e6d87a   (= v3.0.1 tag, = PyPI sdist/wheel source)
```

Decision: pin **gnpy==3.0.1** (latest 3.0.x patch; v3.0.1 vs v3.0.0 differs
only in the Dockerfile python base image, no library code). Recorded in
ADR-002 with the compare result above.

## 2. Virtualenv + dependency lock

```bash
export PATH="$HOME/.local/bin:$PATH"
uv venv .venv --python /usr/bin/python3.12
uv pip install --python .venv/bin/python gnpy==3.0.1
.venv/bin/python -c "import gnpy; from importlib.metadata import version; print(version('gnpy'))"
# -> 3.0.1
.venv/bin/gnpy-path-request --help >/dev/null && echo OK   # console scripts present (5/5)
```

### 2a. Lockfile (hashed)

```bash
# qot/requirements.in contains exactly: gnpy==3.0.1
uv pip compile qot/requirements.in --generate-hashes \
    --python .venv/bin/python -o qot/requirements.lock.txt
# -> 695 lines (all transitive deps + per-file sha256)
sha256sum qot/requirements.lock.txt \
    | tee evidence/spikes/gnpy-v3/logs/lockfile-sha256.txt
# -> 218df467842f1281e4edebeb7cfc17abac30eff90ee6675642b6ab5046db3fc1
```

### 2b. Lock verification in a fresh venv

```bash
uv venv /tmp/opencode/lockcheck-venv
uv pip install --python /tmp/opencode/lockcheck-venv/bin/python -r qot/requirements.lock.txt
# -> all packages installed from lock with hash verification: OK

# import check against the LOCKED env (v3 module layout):
/tmp/opencode/lockcheck-venv/bin/python -c \
  "from gnpy.tools.json_io import load_network, load_equipments_and_configs; print('lock import OK')"
# saved to: evidence/spikes/gnpy-v3/logs/lockcheck-import.log
```

FAILURE PRESERVED: the first attempt of this import check used
`gnpy.core.simulation`, which does not exist in the v3 reorganisation
(`ImportError: cannot import name 'simulation' from 'gnpy.core'`). The v3
layout is `gnpy.core.{elements,equipment,info,network,parameters,science_utils,utils}`,
`gnpy.topology.*`, `gnpy.tools.*`. Corrected command above; the failed attempt
is noted here rather than deleted.

## 3. Official example inputs copied + hashed

```bash
GNPY_DATA=.venv/lib/python3.12/site-packages/gnpy/example-data
cp $GNPY_DATA/{eqpt_config.json,meshTopologyExampleV2.json,\
meshTopologyExampleV2_services.json,initial_spectrum1.json,edfa_example_network.json} \
   evidence/spikes/gnpy-v3/inputs/
(cd evidence/spikes/gnpy-v3/inputs && sha256sum *.json > SHA256SUMS.txt)
```

Hashes (see `evidence/spikes/gnpy-v3/inputs/SHA256SUMS.txt`):

| file | sha256 (first 8) |
|---|---|
| eqpt_config.json | fba37c8c |
| meshTopologyExampleV2.json | 2f0fe7d6 |
| meshTopologyExampleV2_services.json | ef2bf777 |
| initial_spectrum1.json | 33f6d97d |
| edfa_example_network.json | 1bb9df06 |

## 4. Official example runs (step 2 of the brief)

```bash
# 4a. path computation over the mesh topology + bundled services (7 requests)
.venv/bin/gnpy-path-request \
  evidence/spikes/gnpy-v3/inputs/meshTopologyExampleV2.json \
  evidence/spikes/gnpy-v3/inputs/meshTopologyExampleV2_services.json \
  -o evidence/spikes/gnpy-v3/outputs/path-request-result.json \
  > evidence/spikes/gnpy-v3/logs/path-request-run.log 2>&1
# exit 0; writes path-request-result.{json,csv,_PATH.xlsx,_oms.csv,
#   _spectrumgraph.csv,_oms_spectrumgraph.xlsx}; 7/7 requests satisfied.
# NOTE: this exact command is re-run later (section 10) as part of the
# determinism check; the rerun log overwrites the first-run log with
# byte-identical content (verified by diff in section 10).

# 4b. transmission example over the EDFA example network, Site_A -> Site_B
.venv/bin/gnpy-transmission-example \
  evidence/spikes/gnpy-v3/inputs/edfa_example_network.json Site_A Site_B \
  --show-channels \
  -o evidence/spikes/gnpy-v3/outputs/transmission-result.json \
  > evidence/spikes/gnpy-v3/logs/transmission-run.log 2>&1
# exit 0; GSNR ~27 dB reported; writes transmission-result.{json,xlsx}
```

CLI surface facts confirmed from source + `--help` (for ADR-002):
- `gnpy-path-request` options: `-bi, -o FILE.(json|csv), --redesign-per-request,
  -sa (first_fit only), --sim-params, --save-network, --no-insert-edfas,
  --extra-equipment, --extra-config, -e, -v`. **No initial-spectrum / active-channel
  state input**; spectrum assignment is first-come/first-served (`planning()` ->
  `pth_assign_spectrum(FIRST_FIT)`).
- `gnpy-transmission-example` HAS `--spectrum FILE` (`load_initial_spectrum`)
  plus `--show-channels`, `-p path`, `-s/-r` service selection.
- CLI JSON response carries SNR-bandwidth / SNR-0.1nm / OSNR-bandwidth /
  OSNR-0.1nm / lowest-highest SNR-0.1nm metrics — **no BER, no Q-margin, no
  received power**.

## 5. Project-owned model config (models/gnpy/)

```bash
.venv/bin/python models/gnpy/make_eqpt_spike.py
# copies bundled eqpt_config.json verbatim + appends project transceiver
# 'sdon-lab-trx' (modes: QPSK-32GBd OSNR-only, QPSK-32GBd-RX with detailed_rx
# from the pinned v3.0.1 test fixture, QPSK-32GBd-RX-HS synthetic variant,
# QAM16-32GBd). Provenance documented in models/gnpy/README.md.

# load check of the new receiver profile:
.venv/bin/python - <<'EOF'
from pathlib import Path
from gnpy.tools.json_io import load_equipments_and_configs
from gnpy.core.equipment import trx_mode_params
eq = load_equipments_and_configs(Path('models/gnpy/eqpt_config_spike.json'), [], [])
p = trx_mode_params(eq, 'sdon-lab-trx', 'QPSK-32GBd-RX')
print('mode loaded OK:', p['format'], 'baud', p['baud_rate'], 'OSNR', p['OSNR'])
print('detailed_rx:', p['detailed_rx'])
print('rx power range:', p['rx_channel_power_min_dbm'], p['rx_channel_power_max_dbm'])
p2 = trx_mode_params(eq, 'sdon-lab-trx', 'QPSK-32GBd')
print('osnr-only mode detailed_rx:', p2['detailed_rx'])
EOF
# -> mode loads; detailed_rx carries all 6 keys; OSNR-only mode -> {} (empty)
```

## 6. QoT worker smoke runs (qot/)

```bash
# qot/contract.py  (typed result schema, plan 6.3)
# qot/worker.py    (direct in-process GNPy evaluation, integration option (a))
.venv/bin/python - <<'EOF'   # (see evidence/spikes/gnpy-v3/outputs/worker-smoke-*-raw.json)
import sys; sys.path.insert(0, '.')
from qot.worker import QoTEvaluator
ev = QoTEvaluator('models/gnpy/eqpt_config_spike.json',
                  'evidence/spikes/gnpy-v3/inputs/meshTopologyExampleV2.json')
for mode in ('QPSK-32GBd-RX', 'QPSK-32GBd-RX-HS', 'QPSK-32GBd'):
    req = {"request_id": f"smoke-{mode}",
           "source": "trx Lorient_KMA", "destination": "trx Vannes_KBE",
           "candidate_path": ["roadm Lorient_KMA", "roadm Vannes_KBE"],
           "spectrum": {"center_frequency_hz": 193.1e12, "slot_width_hz": 50e9},
           "transceiver": {"trx_type": "sdon-lab-trx", "trx_mode": mode},
           "tx_power_dbm": 0.0}
    res = ev.evaluate(req, raw_out=f'evidence/spikes/gnpy-v3/outputs/worker-smoke-{mode}-raw.json')
    print(mode, res.to_dict())
EOF
```

Results (raw evidence in `outputs/worker-smoke-*-raw.json`):

| mode | feasible | osnr_db | pre_fec_ber | q_margin_db | rx_power_dbm |
|---|---|---|---|---|---|
| QPSK-32GBd-RX | true | 24.7899 | 9.712e-3 | 3.9055 | -20.0 |
| QPSK-32GBd-RX-HS | true | 24.7899 | 5.476e-6 | 9.3953 | -20.0 |
| QPSK-32GBd (OSNR-only) | true | 24.7899 | null | null | -20.0 |

Cross-check: osnr_db 24.79 dB for trx Lorient_KMA -> trx Vannes_KBE matches the
official `gnpy-path-request` output for the same 10 km span (SNR-0.1nm metric
in `outputs/path-request-result.json`).

### 6a. CLI cross-check with the project model + frequency-placement finding

```bash
# run the official CLI against the project-owned model (spike transceiver):
.venv/bin/gnpy-path-request \
  evidence/spikes/gnpy-v3/inputs/meshTopologyExampleV2.json \
  models/gnpy/service_spike.json \
  -e models/gnpy/eqpt_config_spike.json \
  -o evidence/spikes/gnpy-v3/outputs/spike-model-path-request.json \
  > evidence/spikes/gnpy-v3/logs/spike-model-cli-run.log 2>&1
# exit 0; GSNR@bandwidth 24.82 for spike-001
```

The CLI reported 24.82 dB vs the worker's 24.79 dB on the same path. Root
cause isolated by re-propagating with GNPy's own request loader
(`load_requests` + `requests_from_json`) — commands and results preserved in
the session; findings:

1. With `"effective-freq-slot": [{"N": null, "M": null}]` the CLI places the
   channel at the transceiver band's f_min = **191.3250 THz (band edge)**, not
   at an arbitrary center frequency. EDFA gain ripple at the band edge explains
   the +0.03 dB.
2. `create_input_spectral_information` places slots on a grid starting at
   f_min: an f_min/f_max pair not grid-aligned produces split edge slots
   (193.0750 + 193.1250 THz for a "193.1 THz" request), whereas the worker's
   explicit single-carrier `initial_spectrum` yields exactly one carrier at the
   requested center (193.1000 THz).

Conclusion: the worker is faithful; the CLI's frequency placement semantics
are coarser. Both caveats recorded in ADR-002 "CLI limitations".

FAILURE PRESERVED: an earlier smoke run used a hand-synthesised detailed_rx
profile (k1=0.5, k2=1.0, BER-threshold=3.8e-3, snr_trx=30, snr_prx=24) which
made GNPy's total SNR negative -> `RuntimeWarning: invalid value encountered
in sqrt` and NaN BER/q_margin. Root cause: receiver-noise SNR values too low
for the path loss. Fixed by adopting the pinned release's own fixture values
(snr_prx_db_0.1nm=70, snr_trx_db_0.1nm=10, k1=k2=0.5, BER-threshold=0.068)
for the baseline RX mode; the synthetic variant is kept as `-HS` and labelled.

## 7. Sensitivity study (step 5 of the brief)

```bash
.venv/bin/python evidence/spikes/gnpy-v3/sensitivity/run_sensitivity.py
```

Method (per brief): design the network once (`designed_network`), then mutate
the network **in memory** and re-run propagation only (no redesign), comparing
per-channel SNR/OSNR/BER/q_margin before/after. Each mutation is restored and
a restore-check re-runs the baseline to prove the network returns to its exact
pre-mutation state (passed).

Candidate path: `trx Lannion_CAS -> trx Rennes_STA` (2 spans, 60 + 65 km,
3 EDFAs). Mode `QPSK-32GBd-RX-HS` (SYNTHETIC high-sensitivity receiver, see
models/gnpy/README.md) so `q_margin` reacts measurably.

Results (`evidence/spikes/gnpy-v3/sensitivity/summary.{json,md}`, full
before/after worker JSON in `*-raw.json`):

| scenario | osnr_db (Δ) | gsnr_db (Δ) | pre_fec_ber (Δ) | q_margin_db (Δ) | feasible |
|---|---|---|---|---|---|
| baseline | 25.16 | 24.29 | 5.92e-6 | 9.36 | true |
| fiber +0.1 dB/km (+6 dB on 60 km) | 23.10 (-2.05) | 22.92 (-1.37) | 7.58e-6 (+28%) | 9.25 (-0.11) | true |
| fiber +1 dB/km (+60 dB on 60 km) | -27.91 (-53.1) | -27.91 | null | null | **false** |
| Edfa NF +2 dB (all 3 path amps) | 23.52 (-1.64) | 22.90 (-1.39) | 7.60e-6 (+28%) | 9.25 (-0.11) | true |

Findings:
1. **Direction confirmed** for both fibre attenuation and amplifier NF: every
   perturbation degrades OSNR/GSNR and raises pre-FEC BER. This satisfies the
   brief's acceptance criterion.
2. **`q_margin_db` is a compressed metric** near the FEC threshold: a 28% BER
   increase moves Q-margin by only ~0.11 dB (deep-BER regime, Q(dB) ~ 20·log10
   of erfcinv). OSNR/GSNR/pre_fec_ber are the sensitive indicators; q_margin is
   retained in the contract because the brief requires it, but feasibility
   gating should not rely on its magnitude alone.
3. **Extreme perturbation exercises the guard**: +1 dB/km drives GNPy's total
   SNR negative -> internal BER NaN -> worker returns `feasible=false`,
   `pre_fec_ber=null`, `q_margin_db=null`, reason `RECEIVER_MODEL_UNDEFINED`.
   No BER is fabricated (plan §6.5 item 8).
4. **rx_power_dbm is held by ROADM equalisation** at moderate loss (input above
   the ROADM target -> output clamped to target), and only follows the input
   once the input falls below target (ROADMs attenuate, never amplify). This is
   why rx_power stays at -20 dBm for the graded cases but drops to -31 dBm for
   the extreme case. Observed, not a worker artefact.

## 8. Dynamic-state determination (step 6 of the brief)

```bash
.venv/bin/python evidence/spikes/gnpy-v3/dynamic-state/run_dynamic_state.py
.venv/bin/gnpy-transmission-example \
  evidence/spikes/gnpy-v3/inputs/edfa_example_network.json Site_A Site_B \
  --spectrum evidence/spikes/gnpy-v3/inputs/initial_spectrum1.json \
  -o evidence/spikes/gnpy-v3/dynamic-state/cli-spectrum-run.json \
  > evidence/spikes/gnpy-v3/dynamic-state/cli-spectrum-run.log 2>&1   # exit 0
.venv/bin/gnpy-path-request --help   # grep spectrum/state/active -> only -sa
                                     # (first_fit); NO state input exists
```

Result: worker `active_spectrum` merge works — candidate GSNR degrades with
occupancy (24.287 -> 24.130 -> 23.904 dB for 0/1/3 active carriers on the
125 km path) while OSNR-ASE stays constant (25.156 dB): purely nonlinear
effect, as physics requires. A 10 km variant also ran (mechanism works, NLI
too small to move GSNR). CLI `--spectrum` = wholesale batch load only;
`gnpy-path-request` cannot represent live occupancy at all. Full write-up:
`dynamic-state/summary.md`; raw per-scenario worker JSON kept alongside.

## 9. Integration option comparison + latency (step 7 of the brief)

```bash
.venv/bin/python evidence/spikes/gnpy-v3/integration/run_benchmark.py
# implements the SAME single-path evaluation 3 ways; N=10 warm iterations
# + cold starts + one robustness probe per option
```

Result (mean per request): (a) direct API 2.43 ms, (b) CLI subprocess
2812.8 ms, (c) stdlib HTTP worker 4.13 ms. Robustness probes: (a) unknown
mode -> QoTInputError; (b) malformed service JSON -> exit 1; (c) malformed
body -> HTTP 400. Recommendation + full table: `integration/summary.md`.
HTTP worker implementation: `qot/worker_http.py` (stdlib http.server,
evaluations serialised by a lock because GNPy mutates element state during
propagation; re-verified end-to-end after the lock was added: HTTP 200,
osnr 24.7899, ber 0.009712 on port 8098).

## 10. Determinism check (step 8 of the brief)

```bash
.venv/bin/python evidence/spikes/gnpy-v3/determinism/run_determinism.py
```

Result (`determinism/summary.json`, raw files kept alongside):
- W-intra (same process, twice): contract identical True, raw byte-identical True
- W-inter (two fresh OS processes): raw byte-identical True
- CLI (gnpy-path-request twice on project model): JSON byte-identical True
- ALL DETERMINISTIC: True

## 11. Test suite (step 10 of the brief)

```bash
export PATH="$HOME/.local/bin:$PATH"
uv pip compile qot/requirements-test.in -o qot/requirements-test.lock.txt \
  --generate-hashes --python .venv/bin/python
#   -> pytest==9.2.0; lock sha256
#   ff3824672f9d10e9b229f7133d94b085b67ccfc1dced9c70ab45c4fa182b6e30
uv pip install -r qot/requirements-test.lock.txt --python .venv/bin/python
.venv/bin/python -m pytest qot/tests/ -v
```

Result: **10 passed in 2.67s** (Python 3.12.3, pytest 9.2.0). Log:
`logs/pytest-run.log`. Tests map 1:1 to plan §6.5 items 1-10
(`qot/tests/test_qot_validation_suite.py`). Notes found while writing them:
- GNPy validates `detailed_rx` against its YANG model at eqpt LOAD time
  (missing k1 / out-of-range BER-threshold are rejected there with explicit
  errors); the worker keeps its own request-time guard as second line.
- Removing a link from a topology means removing its elements AND
  connections; a dangling element makes `load_network` refuse the topology.
- The fibre-attenuation/NF direction tests must perturb the SAME path they
  evaluate (first attempt perturbed the 125 km corridor but evaluated the
  10 km request — caught by the suite, fixed).