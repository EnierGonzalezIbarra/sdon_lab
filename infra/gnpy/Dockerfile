# infra/gnpy/Dockerfile — TASK-A1-001 (Phase 2, gate G2).
#
# GNPy QoT worker image: containerizes qot/worker_http.py AS-IS (A4 spike
# code, TASK-A4-001 — do not modify). Dependencies come exclusively from the
# hashed lockfile qot/requirements.lock.txt (uv-compiled, Python 3.12,
# sha256 218df467842f1281e4edebeb7cfc17abac30eff90ee6675642b6ab5046db3fc1,
# recorded in evidence/spikes/gnpy-v3/logs/lockfile-sha256.txt) installed
# with pip --require-hashes: every artifact is verified against the lock.
#
# Build context: repository root (compose.yaml sets context: . with
# dockerfile: infra/gnpy/Dockerfile) so qot/ can be copied verbatim.
#
# Model data (eqpt config, topology) is NOT baked in: compose.yaml mounts
# ./models/gnpy and ./evidence/spikes/gnpy-v3/inputs read-only under /lab/.
#
# Network: binds 0.0.0.0:8077 inside the container so bridge-network peers
# (Phase 5 orchestrator) can reach it; compose publishes 127.0.0.1:8077 only.
ARG BASE_IMAGE=python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
FROM ${BASE_IMAGE}

WORKDIR /app

# Hashed-lock dependency install (all wheels; no build tools needed).
COPY qot/requirements.lock.txt ./requirements.lock.txt
RUN pip install --no-cache-dir --require-hashes -r requirements.lock.txt

# qot/ code as-is: worker_http.py (service), worker.py (evaluator),
# contract.py + qot_result_schema.json (result contract).
COPY qot/ ./qot/

# Default command; compose.yaml supplies the runtime args (bind/port/eqpt/topology).
CMD ["python", "-m", "qot.worker_http"]