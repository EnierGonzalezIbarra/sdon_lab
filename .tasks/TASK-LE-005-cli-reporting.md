# Task brief: TASK-LE-005 — Phase 5: CLI + reports (gate G5)

**Task ID:** TASK-LE-005-cli-reporting
**Owner agent:** A3 (cli-reporting subagent). Review: A0/A5.
**Dependencies:** TASK-LE-003 (API), TASK-LE-004 (scenarios exist)
**Status:** PENDING

## Writable paths (exclusive)
- `engineering/optical_engineering/{cli,report}.py`
- `scripts/labctl` — ADDITIVE ONLY: `linkcalc` case + `cmd_linkcalc`; every existing subcommand byte-behaviour identical
- `engineering/tests/cli/`

## Requirements
CONTRACTS.md §12; plan Phase 5 commands: validate|budget|reach|repeaters|compensate|all,
--format json|markdown|table, --output PATH; exit codes 0/2/3/4/5 (infeasible = 0 with result);
JSON sort_keys + provenance + warnings; no Docker for analytical verbs;
computation errors vs engineering infeasibility clearly distinguished.

## Acceptance (G5)
CLI tests pass clean-env (no stack); `labctl topology validate` + existing groups unchanged
(regression re-run in LE-007); reports include assumptions/warnings, not just numbers.
