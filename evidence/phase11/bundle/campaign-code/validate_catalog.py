#!/usr/bin/env python3
"""validate_catalog.py — CATALOG.yaml schema validation (TASK-A6-004).

Stdlib-only (observability/yamlmini.py — the same parser the run manifests
use). Checks the structural contract every campaign tool relies on:

  - schema == campaign-catalog-v1; catalog_version integer
  - required top-level blocks present
  - every experiment: plan_experiment (E<nn>), status, question
  - status vocabulary: IN* / OUT (Option-A/B variants start with "IN")
  - IN entries carry: metrics, pass_criteria, analysis, replication
  - OUT entries carry: decision_justification, revisit_condition
  - a7_reproduction: catalog_id exists in experiments; seed declared;
    the command references both (G10 single-command contract)
  - workload_model: the fields the runner's manifest traffic patch fills

Exit 0 = valid; 1 = invalid (every violation printed). Used by
experiments/tests.sh. NO execution, NO lab access.

Usage: validate_catalog.py [CATALOG.yaml]
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "observability"))
import yamlmini  # noqa: E402

REQUIRED_TOP = (
    "schema",
    "catalog_version",
    "single_command",
    "run_id_convention",
    "workload_model",
    "statistics",
    "a7_reproduction",
    "build_deltas",
    "experiments",
)
IN_FIELDS = ("metrics", "pass_criteria", "analysis", "replication")
OUT_FIELDS = ("decision_justification", "revisit_condition")
WORKLOAD_FIELDS = (
    "generation_model",
    "arrival_process",
    "holding_time_distribution",
    "demand_size_distribution",
    "offered_load_unit",
    "warm_up_policy",
    "measured_interval",
    "seed_policy",
)


def validate(cat: dict) -> list[str]:
    errors: list[str] = []

    def req(cond: str, msg: str) -> None:
        if not cond:
            errors.append(msg)

    req(
        cat.get("schema") == "campaign-catalog-v1",
        f"schema must be campaign-catalog-v1, got {cat.get('schema')!r}",
    )
    req(
        isinstance(cat.get("catalog_version"), int),
        "catalog_version must be an integer",
    )
    for key in REQUIRED_TOP:
        req(key in cat, f"missing top-level block: {key}")

    wl = cat.get("workload_model") or {}
    for f in WORKLOAD_FIELDS:
        req(f in wl, f"workload_model missing field: {f}")

    exps = cat.get("experiments") or {}
    req(bool(exps), "experiments block is empty")
    seen_plan: dict[str, str] = {}
    for eid, e in sorted(exps.items()):
        req(eid.startswith("EXP-P10-"), f"{eid}: id must match EXP-P10-<nn>")
        plan = e.get("plan_experiment")
        req(
            bool(plan) and plan.startswith("E"),
            f"{eid}: plan_experiment must be E<nn>, got {plan!r}",
        )
        req(
            plan not in seen_plan,
            f"{eid}: plan_experiment {plan} duplicated by {seen_plan.get(plan)}",
        )
        seen_plan[plan] = eid
        req(bool(e.get("question")), f"{eid}: missing question")
        status = e.get("status") or ""
        req(
            status.startswith(("IN", "OUT")),
            f"{eid}: status must start with IN or OUT, got {status!r}",
        )
        if status.startswith("IN"):
            for f in IN_FIELDS:
                req(f in e, f"{eid}: IN entry missing {f}")
            rep = e.get("replication") or {}
            req(bool(rep.get("runs")), f"{eid}: replication.runs missing")
            req("seeds" in rep, f"{eid}: replication.seeds missing")
        else:
            for f in OUT_FIELDS:
                req(f in e, f"{eid}: OUT entry missing {f}")

    a7 = cat.get("a7_reproduction") or {}
    a7_id = a7.get("catalog_id")
    req(a7_id in exps, f"a7_reproduction.catalog_id {a7_id!r} not in experiments")
    req(a7.get("seed") is not None, "a7_reproduction.seed missing")
    cmd = a7.get("command") or ""
    if a7_id:
        req(a7_id in cmd, "a7 command must reference the catalog id")
    req(
        str(a7.get("seed", "")) in cmd,
        "a7 command must reference the seed (G10 single-command contract)",
    )
    req("run_campaign.py" in cmd, "a7 command must invoke run_campaign.py")
    return errors


def main(argv=None) -> int:
    path = Path(argv[1]) if argv and len(argv) > 1 else HERE / "CATALOG.yaml"
    if not path.exists():
        print(f"FAIL: catalog not found: {path}")
        return 1
    try:
        cat = yamlmini.loads(path.read_text())
    except Exception as e:  # noqa: BLE001
        print(f"FAIL: catalog does not parse (yamlmini): {e}")
        return 1
    errors = validate(cat)
    if errors:
        for msg in errors:
            print(f"FAIL: {msg}")
        return 1
    n_in = sum(
        1
        for e in (cat.get("experiments") or {}).values()
        if (e.get("status") or "").startswith("IN")
    )
    print(
        f"OK: {path.name} valid — catalog_version "
        f"{cat.get('catalog_version')}, {len(cat.get('experiments') or {})} "
        f"experiments ({n_in} IN, "
        f"{len(cat.get('experiments') or {}) - n_in} OUT), "
        f"A7 target {cat['a7_reproduction']['catalog_id']} "
        f"seed {cat['a7_reproduction']['seed']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
