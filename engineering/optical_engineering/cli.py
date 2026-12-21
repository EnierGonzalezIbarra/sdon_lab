"""CLI for the optical link-engineering subsystem — `labctl linkcalc` (TASK-LE-005).

Usage:
  cli.py <validate|budget|dispersion|pmd|reach|compensate|repeaters|all>
         <scenario.yaml> [--format json|md] [--catalog <root>] [--output <path>]

Frozen subcommands (plan §7.2 / task-le-005 brief):

  validate    load + schema/route/profile-reference validation ONLY.
              Exit 0 valid; exit 2 on any ScenarioError/RouteError/
              ProfileError/UnknownProfileReference (message = rule-class
              prefixed). Does NOT compute.
  budget      power budget (§5.2; ambiguous FEC -> BOTH interpretations).
  dispersion  chromatic dispersion + reach + inverse bit rate (§5.4, A0-3).
  pmd         PMD delay + feasibility status (§5.5; never pass without a
              stated threshold).
  reach       all constraints + limiting impairment (§5.6).
  compensate  SMF/DCF compensation solve (§5.7, A0-8 modes).
  repeaters   gain-budget plan + shortfall (§5.8, A0-7 dual reporting).
  all         every calculation above in one ordered report (one envelope).

Exit codes (CONTRACTS.md §8, frozen):
  0  the computation completed — the engineering status
     (feasible | infeasible | indeterminate) is IN the output. An
     ``indeterminate`` or ``infeasible`` ENGINEERING outcome is NOT an
     error: a computation error is not an engineering infeasibility.
  1  unexpected internal error (a bug, never an engineering result).
  2  invalid input: scenario/schema/route/unit/profile errors (rule-class
     prefixed messages on stderr), missing files, and structurally invalid
     calculation requests (CalculationError, e.g. compensation without a
     declared mode).

The CLI is thin by design: it loads the scenario and catalogue through A1's
frozen loaders, calls A2's public calculation API unchanged, and delegates
ALL formatting to report.py. It contains no formulas, no fiber-specific
constants, and no simulator imports (plan §12.5).
"""

from __future__ import annotations

import argparse
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
_ENGINEERING_DIR = REPO_ROOT / "engineering"
if str(_ENGINEERING_DIR) not in sys.path:
    sys.path.insert(0, str(_ENGINEERING_DIR))

from optical_engineering import ENGINE_VERSION  # noqa: E402
from optical_engineering.budget import calculate_power_budget  # noqa: E402
from optical_engineering.catalog import load_catalog  # noqa: E402
from optical_engineering.compensation import calculate_compensation  # noqa: E402
from optical_engineering.errors import (  # noqa: E402
    CalculationError,
    OpticalEngineeringError,
)
from optical_engineering.models.chromatic_dispersion import (  # noqa: E402
    calculate_dispersion,
)
from optical_engineering.models.pmd import calculate_pmd  # noqa: E402
from optical_engineering.reach import calculate_reach  # noqa: E402
from optical_engineering.repeaters import calculate_repeater_plan  # noqa: E402
from optical_engineering.report import (  # noqa: E402
    canonical_json,
    render_report,
    render_validate_markdown,
)
from optical_engineering.results import result_to_dict  # noqa: E402
from optical_engineering.scenario import load_scenario  # noqa: E402

# Frozen subcommand order (the `all` report uses this exact order).
CALCULATIONS: dict[str, tuple] = {
    "budget": (calculate_power_budget, "power budget"),
    "dispersion": (calculate_dispersion, "chromatic dispersion"),
    "pmd": (calculate_pmd, "PMD delay + feasibility"),
    "reach": (calculate_reach, "reach + limiting impairment"),
    "compensate": (calculate_compensation, "SMF/DCF compensation solve"),
    "repeaters": (calculate_repeater_plan, "repeater gain-budget plan"),
}

SUBCOMMANDS = ("validate", *CALCULATIONS, "all")

EXIT_OK = 0
EXIT_INTERNAL = 1
EXIT_INVALID_INPUT = 2


def _fail(message: str) -> int:
    """Print a rule-class-prefixed input error on stderr; exit 2."""
    print(f"ERROR: {message}", file=sys.stderr)
    return EXIT_INVALID_INPUT


def _internal(exc: BaseException) -> int:
    """Unexpected internal error: traceback on stderr; exit 1 (never a
    silent engineering verdict)."""
    traceback.print_exception(type(exc), exc, exc.__traceback__, file=sys.stderr)
    print(
        f"INTERNAL ERROR: {type(exc).__name__}: {exc} — unexpected internal error, "
        "NOT an engineering result (CONTRACTS §8)",
        file=sys.stderr,
    )
    return EXIT_INTERNAL


def _emit(args: argparse.Namespace, text: str) -> None:
    """Write the rendered report to --output or stdout (UTF-8)."""
    if args.output:
        target = Path(args.output)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"written: {target}")
    else:
        sys.stdout.write(text)


def _run_validate(args: argparse.Namespace, scenario) -> int:
    """`validate` — validation only; NEVER computes (brief: no calculation)."""
    if args.format == "json":
        payload = {
            "scenario_id": scenario.scenario_id,
            "scenario_sha256": scenario.scenario_sha256,
            "status": "valid",
            "warnings": list(scenario.warnings),
            "computation": "not performed (validate never computes)",
        }
        _emit(args, canonical_json(payload) + "\n")
    else:
        _emit(args, render_validate_markdown(Path(args.scenario), scenario))
    return EXIT_OK


def _run_single(args: argparse.Namespace, scenario, catalog) -> int:
    func, _title = CALCULATIONS[args.cmd]
    result = func(scenario, catalog)
    if args.format == "json":
        _emit(args, canonical_json(result_to_dict(result)) + "\n")
    else:
        _emit(args, render_report(args.cmd, scenario, [(args.cmd, result, None)]))
    return EXIT_OK


def _run_all(args: argparse.Namespace, scenario, catalog) -> int:
    """Every calculation in the frozen order, one envelope. A structured
    CalculationError marks that section NOT COMPUTED (the scenario is valid;
    the section is simply not applicable — e.g. compensation without a
    declared mode) instead of failing the whole report."""
    entries: list[tuple[str, object, str | None]] = []
    for name, (func, _title) in CALCULATIONS.items():
        try:
            entries.append((name, func(scenario, catalog), None))
        except CalculationError as exc:
            entries.append((name, None, str(exc)))
    if args.format == "json":
        envelope = {
            "scenario_id": scenario.scenario_id,
            "engine_version": ENGINE_VERSION,
            "generated_utc": _utc_now(),
            "results": [
                {"section": name, "result": result_to_dict(result)}
                if result is not None
                else {"section": name, "computed": False, "error": error}
                for name, result, error in entries
            ],
        }
        _emit(args, canonical_json(envelope) + "\n")
    else:
        _emit(args, render_report("all", scenario, entries))
    return EXIT_OK


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="linkcalc",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="<subcommand>")
    for name in SUBCOMMANDS:
        parser = sub.add_parser(name, help=f"run the {name} subcommand")
        parser.add_argument(
            "scenario", help="scenario YAML path (engineering/scenarios/...)"
        )
        parser.add_argument(
            "--format",
            choices=("json", "md"),
            default="md",
            help="output format (default: md; json is the canonical machine form)",
        )
        parser.add_argument(
            "--catalog",
            default=None,
            metavar="<root>",
            help="override the profile catalogue root (default: engineering/profiles)",
        )
        parser.add_argument(
            "--output",
            default=None,
            metavar="<path>",
            help="write the report to this path instead of stdout",
        )
    return ap


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    path = Path(args.scenario)
    if not path.is_file():
        return _fail(f"missing_file: scenario file {path} does not exist")
    catalog_root = Path(args.catalog) if args.catalog else None
    try:
        scenario = load_scenario(path, catalog_root=catalog_root)
    except OpticalEngineeringError as exc:
        # schema/route/profile/unit errors — rule-class-prefixed message.
        return _fail(str(exc))
    except Exception as exc:  # malformed YAML surfaces as yaml.YAMLError etc.
        if "YAML" in type(exc).__name__ or isinstance(exc, OSError):
            return _fail(f"invalid_type: {path} could not be read: {exc}")
        return _internal(exc)
    try:
        if args.cmd == "validate":
            return _run_validate(args, scenario)
        try:
            catalog = load_catalog(catalog_root)
        except OpticalEngineeringError as exc:
            return _fail(str(exc))
        if args.cmd == "all":
            return _run_all(args, scenario, catalog)
        return _run_single(args, scenario, catalog)
    except OpticalEngineeringError as exc:
        # Includes CalculationError: a structurally invalid calculation
        # REQUEST (missing_required_input / invalid_solver_input) is invalid
        # input for that scenario -> exit 2, never a fake engineering verdict.
        return _fail(str(exc))
    except Exception as exc:
        return _internal(exc)


if __name__ == "__main__":
    sys.exit(main())
