#!/usr/bin/env bash
# experiments/tests.sh — TASK-A6-001 ONE-COMMAND test suite (plan step 8:
# "validator + harness self-checks re-runnable (one command, non-zero on
# failure)"). Stdlib-only; no lab required (the lab runs are the evidence
# runs, documented in experiments/README.md + evidence/phase8/COMMANDS.md).
#
# Usage:  ./experiments/tests.sh          (exit 0 = all pass)
set -u
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3}
fail=0

echo "== 1/4 validator: positive suite (all protocol instances + measurement samples)"
$PY observability/validate_schemas.py || fail=1

echo
echo "== 2/4 validator: negative case (invalid instance MUST be rejected)"
$PY observability/validate_schemas.py --negative || fail=1

echo
echo "== 3/4 harness self-check (no lab: instances, schemas, measurement shape)"
$PY experiments/fault_inject.py selfcheck || fail=1

echo
echo "== 4/4 interruption probe self-check (pure logic, synthetic probe data)"
$PY experiments/interruption_probe.py --selfcheck || fail=1

echo
if [ "$fail" -eq 0 ]; then
  echo "TESTS: PASS"
else
  echo "TESTS: FAIL"
fi
exit $fail
