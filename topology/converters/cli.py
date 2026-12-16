"""CLI for the canonical topology converters (called by `labctl topology`).

Usage:
  cli.py validate <canonical.yaml>
  cli.py generate --target {gnpy|mininet-optical|onos} [--source <canonical.yaml>] [--out-dir <dir>]

`generate` validates the source FIRST and refuses to emit artifacts for an
invalid topology. Deterministic output (regeneration drift test depends on it).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from canonical import load_topology, sha256_file, validate_topology  # noqa: E402

DEFAULT_SOURCE = REPO_ROOT / "topology" / "reference-diamond.yaml"
TARGETS = {
    "gnpy": ("topology.converters.to_gnpy", "topology/generated/gnpy"),
    "mininet-optical": (
        "topology.converters.to_mnoptical",
        "topology/generated/mininet-optical",
    ),
    "onos": ("topology.converters.to_onos", "topology/generated/onos"),
}


def cmd_validate(path: Path) -> int:
    doc = load_topology(path)
    errors = validate_topology(doc)
    print(f"canonical topology validation: {path}")
    print(f"  sha256: {sha256_file(path)}")
    print(
        f"  schema_version: {doc.get('schema_version')}  topology_id: {doc.get('topology_id')}"
    )
    classes = sorted({e.split(":", 1)[0] for e in errors})
    if errors:
        for e in errors:
            print(f"  FAIL [{e.split(':', 1)[0]}] {e}")
        print(f"VALIDATE RESULT: FAIL ({len(errors)} errors; classes: {classes})")
        return 1
    print("  rule classes checked: duplicate_id, dangling_endpoint, invalid_port_map,")
    print("    asymmetric_directional_link, unsupported_spectrum, amplifier_placement,")
    print("    invalid_units_ranges, missing_provenance, unrepresentable_target_name")
    print("VALIDATE RESULT: PASS (0 errors)")
    return 0


def cmd_generate(target: str, source: Path, out_dir: Path | None) -> int:
    if target not in TARGETS:
        print(
            f"ERROR: unknown target {target!r} (choose gnpy|mininet-optical|onos)",
            file=sys.stderr,
        )
        return 2
    # Validate first — never generate from an invalid source.
    doc = load_topology(source)
    errors = validate_topology(doc)
    if errors:
        print(
            f"ERROR: source {source} failed validation — refusing to generate:",
            file=sys.stderr,
        )
        for e in errors:
            print(f"  {e}", file=sys.stderr)
        return 1
    module_name, default_rel = TARGETS[target]
    import importlib

    module = importlib.import_module(module_name)
    dest = out_dir if out_dir is not None else REPO_ROOT / default_rel
    paths = module.generate(doc, source, dest)
    src_sha = sha256_file(source)
    print(f"generated target={target} from {source} (sha256 {src_sha})")
    for p in paths:
        try:
            shown = p.relative_to(REPO_ROOT)
        except ValueError:
            shown = p  # --out-dir outside the repo: print the absolute path
        print(f"  {shown}  sha256 {sha256_file(p)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="topology-converters", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_val = sub.add_parser("validate", help="validate a canonical topology file")
    p_val.add_argument("file")
    p_gen = sub.add_parser("generate", help="generate a target representation")
    p_gen.add_argument("--target", required=True, choices=sorted(TARGETS))
    p_gen.add_argument("--source", default=str(DEFAULT_SOURCE))
    p_gen.add_argument("--out-dir", default=None)
    args = ap.parse_args(argv)
    if args.cmd == "validate":
        return cmd_validate(Path(args.file))
    return cmd_generate(
        args.target, Path(args.source), Path(args.out_dir) if args.out_dir else None
    )


if __name__ == "__main__":
    sys.exit(main())
