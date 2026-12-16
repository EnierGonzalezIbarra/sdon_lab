# COMMANDS.md — reproduce every TASK-A4-002 artifact

Environment: repo-root `.venv` (Python 3.12.3), runtime lock
`qot/requirements.lock.txt` (gnpy 3.0.1), test lock `qot/requirements-test.lock.txt`
(pytest 9.2.0). Baseline setup + lock verification: `logs/00-env-baseline.log`.
All commands run from the worktree root.

## 1. Model set (regenerate + verify pins)

```bash
.venv/bin/python models/gnpy/make_eqpt.py      # writes eqpt_config.json (deterministic)
.venv/bin/python models/gnpy/make_manifest.py  # verifies pins, writes MANIFEST.json
sha256sum models/gnpy/eqpt_config.json models/gnpy/MANIFEST.json
#   eqpt_config.json  7b2b6ee29b70c9820905becd732440d2a69fd3f0788775e31c6a34c01ff8d217
#   MANIFEST.json     a87cadede0ae6ad4a6af86a7731ad1535792b451d092144079ced619db45af63
```

`make_manifest.py` HARD-FAILS on pin drift (canonical fixture `f639873f…`,
generated topology `29a0edd4…`, provenance sidecar `ff28be2c…`, spike eqpt
`df18f400…`, bundled GNPy baseline `fba37c8c…`) — never re-pins silently.

## 2. Validation suite (plan §6.5 items 1–10 + Phase 6 additions)

```bash
.venv/bin/python -m pytest qot/tests/ -v 2>&1 | tee evidence/phase6/logs/02-production-suite.log
#   22 passed  (14 contract/physics + 8 HTTP surface)
```

## 3. HTTP end-to-end + two-process snapshot stability

```bash
.venv/bin/python evidence/phase6/run_evidence.py \
  2>&1 | tee evidence/phase6/logs/03-http-e2e-and-snapshot-stability.log
```

Phase A: starts the production service as a real subprocess
(`-m qot.worker_http --port 8123 --results-dir evidence/phase6/raw`), checks
`GET /health`, then POSTs the route × mode matrix (primary + alternative
route × QPSK-32GBd-RX + QAM16-32GBd-RX, one bidirectional, one loaded-spectrum
request, one OSNR-only null-semantics check). Responses:
`raw/http-*-response.json`; worker-persisted raws: `raw/result-*.json`.

Phase B: the same request (same active-service snapshot,
`20ed80c4…e093624`) evaluated in two FRESH OS processes; raw outputs
`raw/snap-proc-{a,b}.json` are byte-identical
(sha256 `0c92974ee6d31f4f8876179a48a146d33e74f57ab5ead0f236f2b553b87e5c49`).

## 4. Manual service use (A5 integration shape)

```bash
.venv/bin/python -m qot.worker_http --port 8077 \
  --eqpt models/gnpy/eqpt_config.json \
  --topology topology/generated/gnpy/reference-diamond.network.json \
  --results-dir evidence/phase6/raw
# GET  /health   -> readiness + identity hashes (stale-worker detection)
# POST /evaluate <- request per models/gnpy/service_templates.json
```

## 5. Key hashes (current run)

| artifact | sha256 |
|---|---|
| canonical fixture `topology/reference-diamond.yaml` | `f639873f8662c982c07ea357632845e7585e09a69015f4e4f972dd4b5a9fdfae` |
| generated topology `topology/generated/gnpy/reference-diamond.network.json` | `29a0edd42363338fdbc4c40855f3a2b63d2478078eede7b45b52267e677e0278` |
| provenance sidecar | `ff28be2cc2f3340fed6186c4e3dd567f19af1d0c5080393389cb08b73c0038a0` |
| production eqpt `models/gnpy/eqpt_config.json` | `7b2b6ee29b70c9820905becd732440d2a69fd3f0788775e31c6a34c01ff8d217` |
| model-set manifest `models/gnpy/MANIFEST.json` | `a87cadede0ae6ad4a6af86a7731ad1535792b451d092144079ced619db45af63` |
| spike eqpt (untouched, cited by fixture provenance) | `df18f400bc4b8d0d1faf2de097d274208df5118b78a2ca7dbcfaa3d6ae7f4eb4` |
| empty active-snapshot hash | `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945` |
