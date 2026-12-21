"""SHA-256 helpers, canonical JSON and provenance-record validation.

House style (topology/converters/canonical.py): validation collects ALL
violations as rule-class-prefixed strings (``"missing_revision: ..."``) and
returns ``[]`` when valid; callers raise the frozen error class from
``errors.py`` (never a new exception name).

This module is dependency-free inside the package (no imports from
profile/catalog/scenario) so every loader can use it without import cycles.
``ProvenanceRecord`` is defined here and re-exported by ``profile.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SOURCE_TYPES = frozenset(
    {"standard", "datasheet", "paper", "course_material", "synthetic", "measurement"}
)
#: source_type values that require an exact citation (revision + url).
CITED_SOURCE_TYPES = frozenset({"standard", "datasheet", "paper"})

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

#: Frozen canonical unit map embedded in every result envelope (§5.9).
CANONICAL_UNITS: dict[str, str] = {
    "power_dbm": "dBm",
    "loss_db": "dB",
    "gain_db": "dB",
    "margin_db": "dB",
    "attenuation_db_per_km": "dB/km",
    "length_km": "km",
    "wavelength_nm": "nm",
    "spectral_width_nm": "nm",
    "chromatic_dispersion_ps_nm_km": "ps/(nm·km)",
    "pmd_coefficient_ps_sqrt_km": "ps/sqrt-km",
    "pulse_broadening_ps": "ps",
    "bit_period_ps": "ps",
    "bit_rate_bps": "bit/s",
    "frequency_hz": "Hz",
}

# Provenance-record rule classes (prefixes of every record-level error).
PROVENANCE_RULE_CLASSES = frozenset(
    {
        "missing_source",
        "invalid_source_category",
        "missing_revision",
        "missing_url",
        "synthetic_without_note",
        "missing_field",
        "invalid_type",
        "duplicate_id",
        "invalid_id",
        "bad_sha256",
    }
)


@dataclass(frozen=True)
class ProvenanceRecord:
    """One frozen source citation (CONTRACTS.md §4.4)."""

    id: str
    source_type: str
    title: str
    document_id: str | None
    revision: str | None
    page_or_table: str | None
    url: str | None
    extraction_note: str
    access_date: str
    sha256: str | None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source_type": self.source_type,
            "title": self.title,
            "document_id": self.document_id,
            "revision": self.revision,
            "page_or_table": self.page_or_table,
            "url": self.url,
            "extraction_note": self.extraction_note,
            "access_date": self.access_date,
            "sha256": self.sha256,
        }


def sha256_file(path: Path) -> str:
    """SHA-256 of the raw bytes at *path* (hex digest)."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    """SHA-256 of the UTF-8 bytes of *text* (hex digest)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json(obj: Any) -> str:
    """House canonical serialisation (CONTRACTS.md §5.9)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _is_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_provenance_records(value: Any) -> list[str]:
    """Validate one provenance record list; return rule-class-prefixed errors.

    Rules (CONTRACTS.md §4.4): >=1 record; unique ids; frozen field set;
    ``standard``/``datasheet``/``paper`` require ``revision`` + ``url``;
    ``synthetic`` requires an ``extraction_note`` stating the value is
    invented; every record needs a non-empty ``extraction_note`` and
    ``access_date``. ``[]`` means valid.
    """
    errors: list[str] = []
    if not isinstance(value, list) or not value:
        return ["missing_source: provenance requires at least one record"]

    seen_ids: set[str] = set()
    for index, record in enumerate(value):
        where = f"provenance[{index}]"
        if not isinstance(record, dict):
            errors.append(f"invalid_type: {where} must be a mapping")
            continue
        record_id = record.get("id")
        if not isinstance(record_id, str) or not ID_RE.match(record_id):
            errors.append(
                f"invalid_id: {where}.id {record_id!r} must match {ID_RE.pattern}"
            )
        elif record_id in seen_ids:
            errors.append(
                f"duplicate_id: {where}.id {record_id!r} appears twice in one document"
            )
        else:
            seen_ids.add(record_id)

        source_type = record.get("source_type")
        if source_type not in SOURCE_TYPES:
            errors.append(
                f"invalid_source_category: {where}.source_type={source_type!r} is not one of {sorted(SOURCE_TYPES)}"
            )
        for field in ("title", "extraction_note", "access_date"):
            field_value = record.get(field)
            if field not in record:
                errors.append(f"missing_field: {where}.{field} is required")
            elif not _is_str(field_value):
                errors.append(
                    f"invalid_type: {where}.{field} must be a non-empty string, got {field_value!r}"
                )
        for field in ("document_id", "revision", "page_or_table", "url"):
            if (
                field in record
                and record[field] is not None
                and not _is_str(record[field])
            ):
                errors.append(
                    f"invalid_type: {where}.{field} must be a string or null, got {record[field]!r}"
                )
        if source_type in CITED_SOURCE_TYPES:
            if record.get("revision") is None:
                errors.append(
                    f"missing_revision: {where} source_type {source_type!r} requires an exact revision"
                )
            if record.get("url") is None:
                errors.append(
                    f"missing_url: {where} source_type {source_type!r} requires a citation URL"
                )
        if source_type == "synthetic":
            note = record.get("extraction_note")
            if not _is_str(note):
                errors.append(
                    f"synthetic_without_note: {where} synthetic records must carry an extraction_note saying the values are invented study values"
                )
        sha = record.get("sha256")
        if sha is not None and (not isinstance(sha, str) or not SHA256_RE.match(sha)):
            errors.append(
                f"bad_sha256: {where}.sha256 must be null or 64 lowercase hex characters"
            )
    return errors


def parse_provenance_records(value: Any) -> tuple[ProvenanceRecord, ...]:
    """Validate records and return them frozen, or raise the frozen
    ``ProvenanceError`` (errors.py taxonomy) with every rule string listed.
    """
    from .errors import ProvenanceError

    errors = validate_provenance_records(value)
    if errors:
        raise ProvenanceError("; ".join(errors))
    records = []
    for record in value:
        records.append(
            ProvenanceRecord(
                id=record["id"],
                source_type=record["source_type"],
                title=record["title"],
                document_id=record.get("document_id"),
                revision=record.get("revision"),
                page_or_table=record.get("page_or_table"),
                url=record.get("url"),
                extraction_note=record["extraction_note"],
                access_date=record["access_date"],
                sha256=record.get("sha256"),
            )
        )
    return tuple(records)


def is_provenance_error(errors: list[str]) -> bool:
    """True when any collected rule string is a provenance-class violation."""
    return any(error.split(":", 1)[0] in PROVENANCE_RULE_CLASSES for error in errors)


def utc_timestamp() -> str:
    """ISO-8601 UTC timestamp — the ONLY non-reproducible envelope field."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def build_result_provenance(
    scenario: Any,
    catalog: Any,
    engine_version: str,
    models: list[dict],
) -> dict:
    """Build the frozen §5.9 result envelope (without calculation outputs).

    ``scenario`` is a ``ValidatedScenario`` and ``catalog`` a ``Catalog``;
    both are consumed duck-typed so this module stays import-cycle free.
    ``models`` is the caller's ``[{"formula_id": ..., "model_version": ...}]``
    list, passed through verbatim.
    """
    fiber_ids = sorted(
        {edge.fiber_profile_id for edge in scenario.edges if edge.fiber_profile_id}
    )
    component_ids: set[str] = set()
    if scenario.connectors.get("component_profile_id"):
        component_ids.add(scenario.connectors["component_profile_id"])
    for splitter in scenario.splitters:
        if splitter.get("component_profile_id"):
            component_ids.add(splitter["component_profile_id"])
    for repeater in scenario.repeaters:
        if repeater.get("component_profile_id"):
            component_ids.add(repeater["component_profile_id"])

    resolved_inputs = []
    for edge in scenario.edges:
        resolved = edge.resolved
        entry: dict[str, Any] = {
            "edge_id": edge.id,
            "fiber_profile_id": edge.fiber_profile_id,
        }
        if resolved is not None:
            entry["wavelength_nm"] = resolved.wavelength_nm
            for name, trace in resolved.resolution.items():
                entry[name] = trace.to_dict() if trace is not None else None
        resolved_inputs.append(entry)

    return {
        "engine_version": engine_version,
        "scenario_id": scenario.scenario_id,
        "scenario_sha256": scenario.scenario_sha256,
        "profile_ids": fiber_ids,
        "profile_sha256": {pid: catalog.fiber_sha256[pid] for pid in fiber_ids},
        "component_profile_ids": sorted(component_ids),
        "component_profile_sha256": {
            cid: catalog.component_sha256[cid] for cid in sorted(component_ids)
        },
        "models": list(models),
        "resolved_inputs": resolved_inputs,
        "assumptions": list(scenario.assumptions),
        "warnings": list(scenario.warnings),
        "timestamp_utc": utc_timestamp(),
        "units": dict(CANONICAL_UNITS),
    }
