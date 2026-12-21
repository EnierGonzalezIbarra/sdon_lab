"""Versioned fiber/component profiles and the wavelength-aware resolver.

Enforcement is a hand-rolled stdlib+PyYAML validator in house style
(``topology/converters/canonical.py``): every violation is collected as a
rule-class-prefixed string, then the frozen error class from ``errors.py``
is raised (never a new exception name). ``engineering/schemas/*.schema.json``
documents the same contract for readers/tooling.

Resolution rules (CONTRACTS.md §6, amendments A0-2/A0-4, plan §4.2):
  * exact declared point -> use it;
  * bracketing points + profile-declared ``interpolation: linear`` -> interpolate;
  * property absent from the profile -> ``ResolutionTrace.method = "absent"``,
    value ``None`` (resolution is per-property, A0-2);
  * wavelength outside the declared coverage of a present property ->
    ``WavelengthRangeError``; NEVER extrapolate, NEVER substitute another
    fiber/window.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import (
    ProfileNotFoundError,
    ProfileSchemaError,
    ProvenanceError,
    UnitError,
    WavelengthRangeError,
)
from .provenance import (
    ProvenanceRecord,
    parse_provenance_records,
    validate_provenance_records,
)

__all__ = [
    "ProvenanceRecord",
    "SpectralPoint",
    "FiberProfile",
    "ResolutionTrace",
    "ResolvedFiberProperties",
    "ComponentProfile",
    "load_fiber_profile",
    "load_component_profile",
    "resolve_fiber_properties",
    "parse_fiber_profile",
    "parse_component_profile",
]

FIBER_SCHEMA_VERSION = 1
COMPONENT_SCHEMA_VERSION = 1
SCHEMA_VERSION_SUPPORTED = 1

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
VALUE_BASES = frozenset(
    {"typical", "maximum", "minimum", "range", "measured", "course_input"}
)
FIBER_CLASSES = frozenset(
    {"single-mode", "multimode-step", "multimode-graded", "specialty"}
)
PMD_UNIT = "ps/sqrt-km"
ATTENUATION_UNIT = "dB/km"
DISPERSION_UNIT = "ps/(nm·km)"
COMPONENT_KINDS = frozenset(
    {
        "connector",
        "splice",
        "splitter",
        "edfa",
        "regenerator-3r",
        "attenuator",
        "filter",
    }
)
REGENERATOR_RESETtable = frozenset({"chromatic_dispersion", "pmd", "attenuation"})

FIBER_TOP_FIELDS = {
    "fiber_profile_schema_version",
    "profile_id",
    "display_name",
    "standard",
    "fiber_class",
    "wavelength_coverage_nm",
    "spectral_properties",
    "pmd_coefficient",
    "effective_area_m2",
    "nonlinear_parameters",
    "validity_conditions",
    "provenance",
    "limitations",
    "extensions",
}
FIBER_REQUIRED_FIELDS = {
    "fiber_profile_schema_version",
    "profile_id",
    "display_name",
    "standard",
    "fiber_class",
    "wavelength_coverage_nm",
    "spectral_properties",
    "provenance",
    "limitations",
}
SPECTRAL_POINT_FIELDS = {"wavelength_nm", "value", "basis", "source"}

COMPONENT_TOP_FIELDS = {
    "component_profile_schema_version",
    "component_id",
    "kind",
    "insertion_loss_db",
    "split_ratio",
    "insertion_loss_db_per_output",
    "operating_band",
    "gain_range_db",
    "target_gain_db",
    "noise_figure_db",
    "max_output_power_dbm",
    "resets_impairments",
    "idealized",
    "supported_rates_gbps",
    "supported_bands",
    "provenance",
    "limitations",
}
COMPONENT_REQUIRED_FIELDS = {
    "component_profile_schema_version",
    "component_id",
    "kind",
    "provenance",
    "limitations",
}


# --- small numeric/string guards (bool checked BEFORE number, house rule) ----


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_number(
    errors: list[str],
    where: str,
    value: Any,
    *,
    minimum: float | None = None,
    exclusive_min: bool = False,
    nullable: bool = False,
) -> bool:
    """Append rule-class errors; return True when *value* is a usable number."""
    if value is None:
        if nullable:
            return False
        errors.append(f"missing_field: {where} is required")
        return False
    if isinstance(value, bool):
        errors.append(f"bool_as_number: {where} must be a number, got a boolean")
        return False
    if not isinstance(value, (int, float)):
        errors.append(f"invalid_type: {where} must be a finite number, got {value!r}")
        return False
    number = float(value)
    if not math.isfinite(number):
        errors.append(f"nan_value: {where} must be finite, got {value!r}")
        return False
    if exclusive_min and minimum is None:
        minimum = 0.0  # an exclusive minimum on a physical quantity means > 0
    if minimum is not None:
        if exclusive_min and number <= minimum:
            errors.append(
                f"impossible_range: {where} must be > {minimum}, got {number}"
            )
            return False
        if not exclusive_min and number < minimum:
            errors.append(
                f"impossible_range: {where} must be >= {minimum}, got {number}"
            )
            return False
    return True


def _check_string(errors: list[str], where: str, value: Any, *, nullable: bool = False):
    if value is None:
        if nullable:
            return None
        errors.append(f"missing_field: {where} is required")
        return None
    if not isinstance(value, str) or not value.strip():
        errors.append(
            f"invalid_type: {where} must be a non-empty string, got {value!r}"
        )
        return None
    return value


def _check_string_list(
    errors: list[str], where: str, value: Any, *, nullable_default=None
):
    if value is None and nullable_default is not None:
        return list(nullable_default)
    if not isinstance(value, list):
        errors.append(f"invalid_type: {where} must be a list, got {value!r}")
        return []
    result = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            errors.append(
                f"invalid_type: {where}[{index}] must be a non-empty string, got {item!r}"
            )
        else:
            result.append(item)
    return result


def _check_schema_version(
    errors: list[str], document: dict, key: str, expected: int
) -> None:
    version = document.get(key)
    if isinstance(version, bool) or version != expected:
        errors.append(
            f"unsupported_schema_version: {key}={version!r}; this validator supports {expected}"
        )


def _check_id(errors: list[str], where: str, value: Any) -> None:
    if not isinstance(value, str) or not ID_RE.match(value):
        errors.append(f"invalid_id: {where} {value!r} must match {ID_RE.pattern}")


def _check_unknown_keys(errors: list[str], document: dict, allowed: set[str]) -> None:
    unknown = sorted(set(document) - allowed)
    if unknown:
        errors.append(
            f"invalid_type: unknown fields {unknown}; allowed fields are {sorted(allowed)}"
        )


# --- frozen dataclasses (CONTRACTS.md §4/§6 — exact names) --------------------


@dataclass(frozen=True)
class SpectralPoint:
    wavelength_nm: float
    value: float
    basis: str
    source: str | None = None  # provenance record id (amendment A0-4)

    def to_dict(self) -> dict:
        return {
            "wavelength_nm": self.wavelength_nm,
            "value": self.value,
            "basis": self.basis,
            "source": self.source,
        }


@dataclass(frozen=True)
class FiberProfile:
    profile_schema_version: int
    profile_id: str
    display_name: str
    standard: dict  # {organization, recommendation|None, variant}
    fiber_class: str
    wavelength_coverage_nm: tuple[float, float]
    interpolation: str | None  # "linear" | None
    attenuation: tuple[SpectralPoint, ...] = ()  # ascending wavelength; () = absent
    chromatic_dispersion: tuple[SpectralPoint, ...] = ()
    pmd_coefficient: float | None = None  # ps/sqrt-km
    pmd_basis: str | None = None
    effective_area_m2: float | None = None
    nonlinear_parameters: dict = field(default_factory=dict)
    validity_conditions: tuple[str, ...] = ()
    provenance: tuple[ProvenanceRecord, ...] = ()
    limitations: tuple[str, ...] = ()
    extensions: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ResolutionTrace:
    method: str  # exact|interval|linear_interpolation|absent
    source_value: float | None
    contributing_points: tuple[SpectralPoint, ...]
    basis: str | None

    def to_dict(self) -> dict:
        return {
            "method": self.method,
            "source_value": self.source_value,
            "contributing_points": [
                point.to_dict() for point in self.contributing_points
            ],
            "basis": self.basis,
        }


@dataclass(frozen=True)
class ResolvedFiberProperties:
    wavelength_nm: float
    attenuation_db_per_km: float | None  # None = absent (amendment A0-2)
    chromatic_dispersion_ps_nm_km: float | None
    pmd_coefficient_ps_sqrt_km: float | None
    resolution: dict  # {attenuation|dispersion|pmd: ResolutionTrace|None}


@dataclass(frozen=True)
class ComponentProfile:
    component_profile_schema_version: int
    component_id: str
    kind: str
    insertion_loss_db: float | None = None
    split_ratio: int | None = None
    insertion_loss_db_per_output: float | None = None
    operating_band: str | None = None
    gain_range_db: tuple[float, float] | None = None
    target_gain_db: float | None = None
    noise_figure_db: float | None = None
    max_output_power_dbm: float | None = None
    resets_impairments: tuple[str, ...] = ()
    idealized: bool = False
    supported_rates_gbps: tuple[float, ...] = ()
    supported_bands: tuple[str, ...] = ()
    provenance: tuple[ProvenanceRecord, ...] = ()
    limitations: tuple[str, ...] = ()


# --- spectral point parsing ---------------------------------------------------


def _parse_spectral_points(
    errors: list[str],
    raw: Any,
    where: str,
    *,
    allow_negative: bool,
    coverage: tuple[float, float],
    known_sources: set[str],
    source_required: bool,
    points: list[SpectralPoint],
) -> None:
    """Parse one wavelength-indexed point list into *points* (collecting errors)."""
    if raw is None:
        return
    if not isinstance(raw, list):
        errors.append(f"invalid_type: {where} must be a list of points, got {raw!r}")
        return
    previous: float | None = None
    for index, raw_point in enumerate(raw):
        point_where = f"{where}[{index}]"
        if not isinstance(raw_point, dict):
            errors.append(f"invalid_type: {point_where} must be a mapping")
            continue
        unknown = sorted(set(raw_point) - SPECTRAL_POINT_FIELDS)
        if unknown:
            errors.append(f"invalid_type: {point_where} has unknown fields {unknown}")
        wavelength = raw_point.get("wavelength_nm")
        value = raw_point.get("value")
        ok_wl = _check_number(
            errors, f"{point_where}.wavelength_nm", wavelength, exclusive_min=True
        )
        ok_value = _check_number(
            errors,
            f"{point_where}.value",
            value,
            minimum=None if allow_negative else 0.0,
        )
        if ok_value and not allow_negative and float(value) < 0.0:
            errors.append(
                f"impossible_range: {point_where}.value must be >= 0 (attenuation is a loss), got {value}"
            )
        basis = raw_point.get("basis")
        if basis not in VALUE_BASES:
            errors.append(
                f"invalid_type: {point_where}.basis={basis!r} is not one of {sorted(VALUE_BASES)}"
            )
        source = raw_point.get("source")
        if source is not None:
            if not isinstance(source, str) or not ID_RE.match(source):
                errors.append(
                    f"invalid_id: {point_where}.source {source!r} must be a provenance record id"
                )
            elif source not in known_sources:
                errors.append(
                    f"unresolvable_source: {point_where}.source {source!r} does not resolve to a provenance record in this document (amendment A0-4)"
                )
        elif source_required:
            errors.append(
                f"unresolvable_source: {point_where} must carry 'source' — the profile merges values from more than one source document (amendment A0-4)"
            )
        if ok_wl and ok_value:
            if previous is not None:
                if float(wavelength) == previous:
                    errors.append(
                        f"duplicate_point: {point_where} repeats wavelength {wavelength} nm"
                    )
                elif float(wavelength) < previous:
                    errors.append(
                        f"non_monotonic_samples: {point_where} wavelength {wavelength} nm is below the previous {previous} nm (ascending order required)"
                    )
            if not (coverage[0] <= float(wavelength) <= coverage[1]):
                errors.append(
                    f"impossible_range: {point_where} wavelength {wavelength} nm lies outside declared coverage {list(coverage)}"
                )
            previous = float(wavelength)
            points.append(
                SpectralPoint(
                    wavelength_nm=float(wavelength),
                    value=float(value),
                    basis=basis if basis in VALUE_BASES else "",
                    source=source,
                )
            )


# --- fiber profile ------------------------------------------------------------


def parse_fiber_profile(document: Any) -> FiberProfile:
    """Validate a fiber-profile document; raise the frozen error class on failure."""
    if not isinstance(document, dict):
        raise ProfileSchemaError(
            f"invalid_type: fiber profile must be a mapping, got {type(document).__name__}"
        )
    errors: list[str] = []
    _check_unknown_keys(errors, document, FIBER_TOP_FIELDS)
    for key in sorted(FIBER_REQUIRED_FIELDS - set(document)):
        errors.append(f"missing_field: {key} is required")
    _check_schema_version(
        errors, document, "fiber_profile_schema_version", FIBER_SCHEMA_VERSION
    )
    _check_id(errors, "profile_id", document.get("profile_id"))
    _check_string(errors, "display_name", document.get("display_name"))
    fiber_class = document.get("fiber_class")
    if fiber_class not in FIBER_CLASSES:
        errors.append(
            f"invalid_type: fiber_class={fiber_class!r} is not one of {sorted(FIBER_CLASSES)}"
        )

    standard = document.get("standard")
    standard_out: dict = {"organization": None, "recommendation": None, "variant": None}
    if not isinstance(standard, dict):
        errors.append(f"invalid_type: standard must be a mapping, got {standard!r}")
    else:
        unknown = sorted(set(standard) - {"organization", "recommendation", "variant"})
        if unknown:
            errors.append(f"invalid_type: standard has unknown fields {unknown}")
        standard_out["organization"] = _check_string(
            errors, "standard.organization", standard.get("organization"), nullable=True
        )
        standard_out["recommendation"] = _check_string(
            errors,
            "standard.recommendation",
            standard.get("recommendation"),
            nullable=True,
        )
        # variant is explicit data, NEVER inferred from the family name (plan §3.3).
        standard_out["variant"] = _check_string(
            errors, "standard.variant", standard.get("variant"), nullable=True
        )

    coverage_raw = document.get("wavelength_coverage_nm")
    coverage: tuple[float, float] | None = None
    if not isinstance(coverage_raw, list) or len(coverage_raw) != 2:
        errors.append(
            f"invalid_type: wavelength_coverage_nm must be [min, max], got {coverage_raw!r}"
        )
    else:
        ok_min = _check_number(
            errors, "wavelength_coverage_nm[0]", coverage_raw[0], exclusive_min=True
        )
        ok_max = _check_number(
            errors, "wavelength_coverage_nm[1]", coverage_raw[1], exclusive_min=True
        )
        if ok_min and ok_max:
            if float(coverage_raw[0]) > float(coverage_raw[1]):
                errors.append(
                    f"impossible_range: wavelength_coverage_nm min {coverage_raw[0]} exceeds max {coverage_raw[1]}"
                )
            else:
                coverage = (float(coverage_raw[0]), float(coverage_raw[1]))

    spectral = document.get("spectral_properties")
    interpolation: str | None = None
    attenuation: tuple[SpectralPoint, ...] = ()
    dispersion: tuple[SpectralPoint, ...] = ()
    provenance = document.get("provenance")
    provenance_errors = validate_provenance_records(provenance)
    known_sources: set[str] = set()
    if not provenance_errors:
        known_sources = {
            record["id"] for record in provenance if isinstance(record, dict)
        }
    source_required = len(known_sources) > 1
    if isinstance(spectral, dict):
        unknown = sorted(
            set(spectral)
            - {
                "interpolation",
                "attenuation_db_per_km",
                "chromatic_dispersion_ps_nm_km",
            }
        )
        if unknown:
            errors.append(
                f"invalid_type: spectral_properties has unknown fields {unknown}"
            )
        declared = spectral.get("interpolation")
        if "interpolation" not in spectral:
            errors.append(
                "missing_field: spectral_properties.interpolation is required ('linear' or null)"
            )
        elif declared is not None and declared != "linear":
            errors.append(
                f"invalid_type: spectral_properties.interpolation={declared!r}; schema v1 supports 'linear' or null only"
            )
        else:
            interpolation = declared
        if coverage is not None:
            att_points: list[SpectralPoint] = []
            disp_points: list[SpectralPoint] = []
            _parse_spectral_points(
                errors,
                spectral.get("attenuation_db_per_km"),
                "spectral_properties.attenuation_db_per_km",
                allow_negative=False,
                coverage=coverage,
                known_sources=known_sources,
                source_required=source_required,
                points=att_points,
            )
            _parse_spectral_points(
                errors,
                spectral.get("chromatic_dispersion_ps_nm_km"),
                "spectral_properties.chromatic_dispersion_ps_nm_km",
                allow_negative=True,
                coverage=coverage,
                known_sources=known_sources,
                source_required=source_required,
                points=disp_points,
            )
            attenuation = tuple(att_points)
            dispersion = tuple(disp_points)
    elif spectral is not None:
        errors.append(
            f"invalid_type: spectral_properties must be a mapping, got {spectral!r}"
        )

    pmd_coefficient: float | None = None
    pmd_basis: str | None = None
    pmd_raw = document.get("pmd_coefficient")
    if pmd_raw is not None:
        if not isinstance(pmd_raw, dict):
            errors.append(
                f"invalid_type: pmd_coefficient must be a mapping or null, got {pmd_raw!r}"
            )
        else:
            unknown = sorted(set(pmd_raw) - {"value", "unit", "basis", "source"})
            if unknown:
                errors.append(
                    f"invalid_type: pmd_coefficient has unknown fields {unknown}"
                )
            if _check_number(
                errors, "pmd_coefficient.value", pmd_raw.get("value"), minimum=0.0
            ):
                pmd_coefficient = float(pmd_raw["value"])
            unit = pmd_raw.get("unit")
            if unit != PMD_UNIT:
                errors.append(
                    f"bad_units: pmd_coefficient.unit={unit!r}; expected {PMD_UNIT!r}"
                )
            basis = pmd_raw.get("basis")
            if basis not in VALUE_BASES:
                errors.append(
                    f"invalid_type: pmd_coefficient.basis={basis!r} is not one of {sorted(VALUE_BASES)}"
                )
            else:
                pmd_basis = basis
            source = pmd_raw.get("source")
            if source is not None:
                if not isinstance(source, str) or not ID_RE.match(source):
                    errors.append(
                        f"invalid_id: pmd_coefficient.source {source!r} must be a provenance record id"
                    )
                elif source not in known_sources:
                    errors.append(
                        f"unresolvable_source: pmd_coefficient.source {source!r} does not resolve to a provenance record in this document"
                    )
            elif source_required:
                errors.append(
                    "unresolvable_source: pmd_coefficient must carry 'source' when the profile merges multiple source documents (amendment A0-4)"
                )

    effective_area = document.get("effective_area_m2")
    if effective_area is not None:
        _check_number(
            errors,
            "effective_area_m2",
            effective_area,
            exclusive_min=True,
            nullable=True,
        )

    nonlinear = document.get("nonlinear_parameters", {})
    if not isinstance(nonlinear, dict):
        errors.append(
            f"invalid_type: nonlinear_parameters must be a mapping, got {nonlinear!r}"
        )
        nonlinear = {}

    validity = _check_string_list(
        errors,
        "validity_conditions",
        document.get("validity_conditions", []),
        nullable_default=[],
    )
    limitations = _check_string_list(errors, "limitations", document.get("limitations"))
    extensions = document.get("extensions", {})
    if not isinstance(extensions, dict):
        errors.append(
            f"invalid_type: extensions must be a namespaced mapping, got {extensions!r}"
        )
        extensions = {}
    for key in extensions:
        if not isinstance(key, str) or (":" not in key and "/" not in key):
            errors.append(
                f"invalid_type: extensions key {key!r} must be namespaced (e.g. 'vendor:property')"
            )

    if errors or provenance_errors:
        raise _profile_error_for(document, errors, provenance_errors)

    assert coverage is not None
    records = parse_provenance_records(provenance)
    return FiberProfile(
        profile_schema_version=FIBER_SCHEMA_VERSION,
        profile_id=document["profile_id"],
        display_name=document["display_name"],
        standard=standard_out,
        fiber_class=fiber_class,
        wavelength_coverage_nm=coverage,
        interpolation=interpolation,
        attenuation=attenuation,
        chromatic_dispersion=dispersion,
        pmd_coefficient=pmd_coefficient,
        pmd_basis=pmd_basis,
        effective_area_m2=(
            float(effective_area) if effective_area is not None else None
        ),
        nonlinear_parameters=dict(nonlinear),
        validity_conditions=tuple(validity),
        provenance=records,
        limitations=tuple(limitations),
        extensions=dict(extensions),
    )


# --- component profile --------------------------------------------------------


def parse_component_profile(document: Any) -> ComponentProfile:
    """Validate a component-profile document; raise the frozen error class."""
    if not isinstance(document, dict):
        raise ProfileSchemaError(
            f"invalid_type: component profile must be a mapping, got {type(document).__name__}"
        )
    errors: list[str] = []
    _check_unknown_keys(errors, document, COMPONENT_TOP_FIELDS)
    for key in sorted(COMPONENT_REQUIRED_FIELDS - set(document)):
        errors.append(f"missing_field: {key} is required")
    _check_schema_version(
        errors, document, "component_profile_schema_version", COMPONENT_SCHEMA_VERSION
    )
    _check_id(errors, "component_id", document.get("component_id"))
    kind = document.get("kind")
    if kind not in COMPONENT_KINDS:
        errors.append(
            f"invalid_type: kind={kind!r} is not one of {sorted(COMPONENT_KINDS)}"
        )

    insertion_loss = None
    if kind in ("connector", "splice", "attenuator", "filter"):
        if _check_number(
            errors, "insertion_loss_db", document.get("insertion_loss_db"), minimum=0.0
        ):
            insertion_loss = float(document["insertion_loss_db"])
    elif kind == "splitter":
        split_ratio = document.get("split_ratio")
        if (
            not isinstance(split_ratio, int)
            or isinstance(split_ratio, bool)
            or split_ratio < 2
        ):
            errors.append(
                f"invalid_type: splitter.split_ratio={split_ratio!r} must be an integer >= 2"
            )
        if _check_number(
            errors,
            "insertion_loss_db_per_output",
            document.get("insertion_loss_db_per_output"),
            minimum=0.0,
        ):
            insertion_loss = None
    elif kind == "edfa":
        _check_string(errors, "operating_band", document.get("operating_band"))
        gain_range = document.get("gain_range_db")
        if not isinstance(gain_range, list) or len(gain_range) != 2:
            errors.append(
                f"invalid_type: edfa.gain_range_db must be [min, max], got {gain_range!r}"
            )
        else:
            ok_min = _check_number(errors, "edfa.gain_range_db[0]", gain_range[0])
            ok_max = _check_number(errors, "edfa.gain_range_db[1]", gain_range[1])
            if ok_min and ok_max and float(gain_range[0]) > float(gain_range[1]):
                errors.append(
                    f"impossible_range: edfa.gain_range_db min exceeds max: {gain_range}"
                )
        for key in ("target_gain_db", "noise_figure_db", "max_output_power_dbm"):
            if key in document:
                _check_number(errors, f"edfa.{key}", document[key], nullable=True)
    elif kind == "regenerator-3r":
        resets = document.get("resets_impairments")
        if (
            not isinstance(resets, list)
            or not resets
            or any(item not in REGENERATOR_RESETtable for item in resets)
        ):
            errors.append(
                f"invalid_type: regenerator-3r.resets_impairments={resets!r} must be a non-empty subset of {sorted(REGENERATOR_RESETtable)}"
            )
        if document.get("idealized") is not True:
            errors.append(
                "invalid_type: regenerator-3r.idealized must be true (mandatory planning label, plan §6.4)"
            )
        rates = document.get("supported_rates_gbps")
        if (
            not isinstance(rates, list)
            or not rates
            or any(not is_number(item) or float(item) <= 0 for item in rates)
        ):
            errors.append(
                f"invalid_type: regenerator-3r.supported_rates_gbps={rates!r} must be a non-empty list of positive numbers"
            )
        bands = document.get("supported_bands")
        if (
            not isinstance(bands, list)
            or not bands
            or any(not isinstance(item, str) or not item.strip() for item in bands)
        ):
            errors.append(
                f"invalid_type: regenerator-3r.supported_bands={bands!r} must be a non-empty list of strings"
            )

    provenance = document.get("provenance")
    provenance_errors = validate_provenance_records(provenance)
    limitations = _check_string_list(errors, "limitations", document.get("limitations"))

    if errors or provenance_errors:
        raise _profile_error_for(document, errors, provenance_errors)

    def optional_number(key: str) -> float | None:
        value = document.get(key)
        return float(value) if is_number(value) else None

    gain_range_out = None
    if kind == "edfa" and isinstance(document.get("gain_range_db"), list):
        gain_range_out = (
            float(document["gain_range_db"][0]),
            float(document["gain_range_db"][1]),
        )
    return ComponentProfile(
        component_profile_schema_version=COMPONENT_SCHEMA_VERSION,
        component_id=document["component_id"],
        kind=kind,
        insertion_loss_db=insertion_loss,
        split_ratio=(
            document["split_ratio"]
            if kind == "splitter" and isinstance(document.get("split_ratio"), int)
            else None
        ),
        insertion_loss_db_per_output=(
            float(document["insertion_loss_db_per_output"])
            if kind == "splitter"
            and is_number(document.get("insertion_loss_db_per_output"))
            else None
        ),
        operating_band=document.get("operating_band") if kind == "edfa" else None,
        gain_range_db=gain_range_out,
        target_gain_db=optional_number("target_gain_db"),
        noise_figure_db=optional_number("noise_figure_db"),
        max_output_power_dbm=optional_number("max_output_power_dbm"),
        resets_impairments=(
            tuple(document["resets_impairments"]) if kind == "regenerator-3r" else ()
        ),
        idealized=bool(document.get("idealized"))
        if kind == "regenerator-3r"
        else False,
        supported_rates_gbps=(
            tuple(float(item) for item in document["supported_rates_gbps"])
            if kind == "regenerator-3r"
            else ()
        ),
        supported_bands=(
            tuple(document["supported_bands"]) if kind == "regenerator-3r" else ()
        ),
        provenance=parse_provenance_records(provenance),
        limitations=tuple(limitations),
    )


def _profile_error_for(document: dict, errors: list[str], provenance_errors: list[str]):
    """Pick the frozen error class.

    Provenance violations (from ``validate_provenance_records``) take
    precedence and raise ``ProvenanceError``; every other structural problem
    raises ``ProfileSchemaError``. Dispatching on the provenance validator's
    OWN output (not the merged list) is essential: rule classes such as
    ``missing_field``/``invalid_type`` are shared between structural checks and
    record-internal checks, so a structural missing field must NOT be
    mis-classified as a provenance error.
    """
    profile_id = document.get("profile_id") or document.get("component_id")
    if provenance_errors:
        return ProvenanceError("; ".join(provenance_errors))
    return ProfileSchemaError(
        f"profile {profile_id!r} is invalid: " + "; ".join(errors)
    )


# --- single-profile loaders (CONTRACTS.md §7) ---------------------------------


def load_fiber_profile(
    profile_id: str, catalog_root: Path | None = None
) -> FiberProfile:
    """Load and validate one fiber profile by id (default root: engineering/profiles)."""
    from .catalog import load_catalog  # local import: avoids a module import cycle

    catalog = load_catalog(catalog_root)
    if profile_id not in catalog.fibers:
        available = ", ".join(sorted(catalog.fibers)) or "none"
        raise ProfileNotFoundError(
            f"profile_not_found: fiber profile {profile_id!r} is not in the catalogue; available: {available}"
        )
    return catalog.fibers[profile_id]


def load_component_profile(
    component_id: str, catalog_root: Path | None = None
) -> ComponentProfile:
    """Load and validate one component profile by id (default root: engineering/profiles)."""
    from .catalog import load_catalog

    catalog = load_catalog(catalog_root)
    if component_id not in catalog.components:
        available = ", ".join(sorted(catalog.components)) or "none"
        raise ProfileNotFoundError(
            f"profile_not_found: component profile {component_id!r} is not in the catalogue; available: {available}"
        )
    return catalog.components[component_id]


# --- wavelength resolution (CONTRACTS.md §6) ----------------------------------


def _resolve_property(
    profile: FiberProfile,
    points: tuple[SpectralPoint, ...],
    wavelength_nm: float,
    property_name: str,
    unit: str,
) -> ResolutionTrace:
    if not points:
        # Amendment A0-2: an absent property resolves 'absent', never fails.
        return ResolutionTrace(
            method="absent", source_value=None, contributing_points=(), basis=None
        )
    minimum, maximum = profile.wavelength_coverage_nm
    if not minimum <= wavelength_nm <= maximum:
        raise WavelengthRangeError(
            f"wavelength_out_of_coverage: profile {profile.profile_id!r} {property_name} ({unit}) "
            f"does not cover {wavelength_nm} nm; declared coverage [{minimum}, {maximum}] nm"
        )
    for point in points:
        if point.wavelength_nm == wavelength_nm:
            return ResolutionTrace(
                method="exact",
                source_value=point.value,
                contributing_points=(point,),
                basis=point.basis,
            )
    for left, right in zip(points, points[1:]):
        if left.wavelength_nm <= wavelength_nm <= right.wavelength_nm:
            if profile.interpolation != "linear":
                raise WavelengthRangeError(
                    f"interpolation_undeclared: profile {profile.profile_id!r} {property_name} brackets "
                    f"{wavelength_nm} nm between {left.wavelength_nm} and {right.wavelength_nm} nm but the "
                    "profile does not declare interpolation: linear (never interpolate silently)"
                )
            span = right.wavelength_nm - left.wavelength_nm
            fraction = (wavelength_nm - left.wavelength_nm) / span
            value = left.value + fraction * (right.value - left.value)
            basis = left.basis if left.basis == right.basis else None
            return ResolutionTrace(
                method="linear_interpolation",
                source_value=value,
                contributing_points=(left, right),
                basis=basis,
            )
    # In coverage, but no exact point and no bracketing pair: the property carries
    # no supporting data at this wavelength (e.g. course-g652 attenuation is declared
    # only at 1300 nm while a dispersion-only scenario operates at 1550 nm). Per
    # amendment A0-2, WavelengthRangeError fires ONLY for out-of-coverage requests;
    # here we report 'absent' (value None) instead of extrapolating or raising.
    # Calculations that REQUIRE the property report indeterminate with the missing
    # input (A2's responsibility, not the resolver's).
    return ResolutionTrace(
        method="absent", source_value=None, contributing_points=(), basis=None
    )


def resolve_fiber_properties(
    profile: FiberProfile, wavelength_nm: float
) -> ResolvedFiberProperties:
    """Resolve every declared fiber property at one wavelength (pure/deterministic)."""
    if isinstance(wavelength_nm, bool) or not isinstance(wavelength_nm, (int, float)):
        raise UnitError(
            f"nan_value: wavelength_nm must be a finite number, got {wavelength_nm!r}"
        )
    wavelength = float(wavelength_nm)
    if not math.isfinite(wavelength) or wavelength <= 0.0:
        raise UnitError(
            f"nan_value: wavelength_nm must be a positive finite number, got {wavelength_nm!r}"
        )

    attenuation_trace = _resolve_property(
        profile,
        profile.attenuation,
        wavelength,
        "attenuation_db_per_km",
        ATTENUATION_UNIT,
    )
    dispersion_trace = _resolve_property(
        profile,
        profile.chromatic_dispersion,
        wavelength,
        "chromatic_dispersion_ps_nm_km",
        DISPERSION_UNIT,
    )
    if profile.pmd_coefficient is None:
        pmd_trace = ResolutionTrace(
            method="absent", source_value=None, contributing_points=(), basis=None
        )
        pmd_value: float | None = None
    else:
        pmd_trace = ResolutionTrace(
            method="exact",
            source_value=profile.pmd_coefficient,
            contributing_points=(),
            basis=profile.pmd_basis,
        )
        pmd_value = profile.pmd_coefficient

    return ResolvedFiberProperties(
        wavelength_nm=wavelength,
        attenuation_db_per_km=attenuation_trace.source_value,
        chromatic_dispersion_ps_nm_km=dispersion_trace.source_value,
        pmd_coefficient_ps_sqrt_km=pmd_value,
        resolution={
            "attenuation": attenuation_trace,
            "dispersion": dispersion_trace,
            "pmd": pmd_trace,
        },
    )
