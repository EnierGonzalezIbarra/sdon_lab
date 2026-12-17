# Phase 8b evidence — reproduction commands (run stamp 20261217T031735Z)

Suite (one command, from the repo root; stack must be up via `labctl up`):

    bash orchestrator/tests/phase8b_suite.sh

Individual steps (same order the suite runs them):

    # 1. Phase 7 acceptance (suite re-runs it UNMODIFIED; canonical adapter):
    ./scripts/labctl adapter up
    bash orchestrator/tests/phase7_suite.sh

    # 2. phase8b adapter (canonical artifact + probe hosts H-R1/H-R4 + A6
    #    probe module docker-cp'd to /opt for the /api/v1/probe endpoint):
    bash orchestrator/experiments/phase8b_stack.sh up
    python3 orchestrator/experiments/run_restoration.py --runstamp 20261217T031735Z reset

    # 3. baseline: service under test through the FULL Phase 7 pipeline:
    python3 orchestrator/experiments/run_restoration.py --runstamp 20261217T031735Z baseline --request-id p8b-happy-20261217T031735Z

    # 4. happy restoration (probe window -> type-1 cut -> detect -> recompute
    #    -> QoT via-r3 -> reserve -> provision -> verify -> probe recovery ->
    #    switch -> release failed-path reservations -> fault clear +
    #    no-preemption check):
    python3 orchestrator/experiments/run_restoration.py --runstamp 20261217T031735Z run --request-id p8b-happy-20261217T031735Z

    # 5. release + second service + RESTORE_FAILED clean-state demo:
    ./scripts/labctl orchestrate release --request-id p8b-happy-20261217T031735Z
    python3 orchestrator/experiments/run_restoration.py --runstamp 20261217T031735Z baseline --request-id p8b-rf-20261217T031735Z
    python3 orchestrator/experiments/run_restoration.py --runstamp 20261217T031735Z run-restore-failed --request-id p8b-rf-20261217T031735Z

    # 6. validate any measurement record:
    python3 observability/validate_schemas.py --file evidence/phase8b/20261217T031735Z/run/measurement.json --schema observability/measurement_schema.json

    # 7. teardown:
    bash orchestrator/experiments/phase8b_stack.sh down
    ./scripts/labctl adapter up

Fault injection (A6's proven type-1 sequence, used by the driver):

    curl -sf "http://127.0.0.1:8080/connect?node=R2&port1=1&port2=2&channels=1&action=remove"
    curl -sf "http://127.0.0.1:8080/turn_on?node=T-R1"
    # clear (reinstall, bit-for-bit baseline):
    curl -sf "http://127.0.0.1:8080/connect?node=R2&port1=1&port2=2&channels=1"
    curl -sf "http://127.0.0.1:8080/turn_on?node=T-R1"

Evidence layout: evidence/phase8b/20261217T031735Z/{baseline,run,restore-failed}/ hold
adapter/emulator dumps (before/during/after), probe raw data (per_probe),
restore results, measurement records + validator output, clean-state dumps.
Failed runs are PRESERVED (unique runstamp per suite run; nothing is wiped).
