"""Deterministic catalogue discovery/loading for fiber and component profiles.

The default catalogue root is resolved from this module's location, never
from the current working directory (house rule). Every candidate YAML file
is parsed and validated before any profile is returned; duplicate ids are
rejected ACROSS files (CONTRACTS.md §4.1: profile ids are unique across
``profiles/``). Per-file SHA-256 covers the raw YAML bytes, so a value
change changes the hash deterministically (gate G2 criterion 3).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml

from .errors import ProfileSchemaError
from .profile import (
    ComponentProfile,
    FiberProfile,
    parse_component_profile,
    parse_fiber_profile,
)
from .provenance import sha256_file

#: Default catalogue root: engineering/profiles (independent of CWD).
DEFAULT_CATALOG_ROOT = Path(__file__).resolve().parents[1] / "profiles"

PROFILE_SUFFIXES = (".yaml", ".yml")


@dataclass(frozen=True)
class Catalog:
    root: Path
    fibers: dict[str, FiberProfile] = field(default_factory=dict)
    components: dict[str, ComponentProfile] = field(default_factory=dict)
    fiber_sha256: dict[str, str] = field(default_factory=dict)
    component_sha256: dict[str, str] = field(default_factory=dict)


def _candidate_paths(directory: Path) -> list[Path]:
    """Deterministic sorted walk over *.yaml/*.yml files (recursive)."""
    if not directory.is_dir():
        return []
    return sorted(
        path
        for path in directory.rglob("*")
        if path.is_file() and path.suffix in PROFILE_SUFFIXES
    )


def _classify(document: Any) -> str | None:
    """Fiber or component, decided by the document's own version key."""
    if not isinstance(document, dict):
        return None
    if "component_profile_schema_version" in document:
        return "component"
    if "fiber_profile_schema_version" in document:
        return "fiber"
    return None


def validate_profile_file(path: Path) -> list[str]:
    """Validate one profile file; return rule-class-prefixed strings ([] = valid).

    Works on any YAML profile file regardless of catalogue state; used by
    tests and tooling. A file that is not a profile document at all yields
    one ``invalid_type`` rule string.
    """
    path = Path(path)
    try:
        with path.open("r", encoding="utf-8") as stream:
            document = yaml.safe_load(stream)
    except yaml.YAMLError as exc:
        return [f"invalid_type: {path} is not valid YAML: {exc}"]
    kind = _classify(document)
    if kind is None:
        return [
            f"invalid_type: {path} carries neither fiber_profile_schema_version nor "
            "component_profile_schema_version"
        ]
    parser: Callable[[Any], FiberProfile | ComponentProfile] = (
        parse_fiber_profile if kind == "fiber" else parse_component_profile
    )
    try:
        parser(document)
    except Exception as exc:  # frozen error classes carry the rule prefixes
        message = str(exc)
        return [
            message
            if message
            else f"invalid_type: {path} failed validation: {type(exc).__name__}"
        ]
    return []


def _load_subdir(
    root: Path,
    subdir: str,
    parser: Callable[[Any], FiberProfile | ComponentProfile],
    id_attr: str,
) -> tuple[dict[str, FiberProfile | ComponentProfile], dict[str, str], list[str]]:
    directory = root / subdir
    profiles: dict[str, FiberProfile | ComponentProfile] = {}
    hashes: dict[str, str] = {}
    errors: list[str] = []
    occurrences: dict[str, list[Path]] = {}

    for path in _candidate_paths(directory):
        try:
            with path.open("r", encoding="utf-8") as stream:
                document = yaml.safe_load(stream)
        except yaml.YAMLError as exc:
            errors.append(f"invalid_type: {path} is not valid YAML: {exc}")
            continue
        identifier = document.get(id_attr) if isinstance(document, dict) else None
        if not isinstance(identifier, str) or not identifier:
            errors.append(f"missing_field: {path} has no valid {id_attr}")
            continue
        occurrences.setdefault(identifier, []).append(path)
        try:
            parsed = parser(document)
        except Exception as exc:
            errors.append(f"{path}: {exc}")
            continue
        profiles[identifier] = parsed
        hashes[identifier] = sha256_file(path)

    for identifier, paths in sorted(occurrences.items()):
        if len(paths) > 1:
            rendered = ", ".join(str(path) for path in paths)
            errors.append(
                f"duplicate_id: {id_attr} {identifier!r} appears in multiple files: {rendered}"
            )
    return profiles, hashes, errors


def load_catalog(catalog_root: Path | None = None) -> Catalog:
    """Discover, parse and validate every profile under the catalogue root.

    Raises the frozen error class with ALL collected rule strings on any
    violation (collect-all-errors house style).
    """
    root = DEFAULT_CATALOG_ROOT if catalog_root is None else Path(catalog_root)
    if not root.is_dir():
        raise ProfileSchemaError(f"missing_field: catalogue root {root} does not exist")
    fibers: dict[str, FiberProfile] = {}
    fiber_hashes: dict[str, str] = {}
    components: dict[str, ComponentProfile] = {}
    component_hashes: dict[str, str] = {}
    errors: list[str] = []

    fibers, fiber_hashes, fiber_errors = _load_subdir(
        root, "fibers", parse_fiber_profile, "profile_id"
    )
    components, component_hashes, component_errors = _load_subdir(
        root, "components", parse_component_profile, "component_id"
    )
    errors.extend(fiber_errors)
    errors.extend(component_errors)

    # Ids are unique across the whole catalogue (CONTRACTS.md §4.1).
    overlap = sorted(set(fibers) & set(components))
    if overlap:
        errors.append(
            f"duplicate_id: ids {overlap} are used by both a fiber and a component profile"
        )
    if errors:
        raise ProfileSchemaError("catalogue is invalid: " + "; ".join(errors))

    return Catalog(
        root=root,
        fibers=fibers,
        components=components,
        fiber_sha256=fiber_hashes,
        component_sha256=component_hashes,
    )
