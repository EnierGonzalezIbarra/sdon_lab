"""GNPy capability adapter (pinned GNPy 3.0.1 model set) — A4, TASK-LE-006.

Answers the plan §6.1 capability questions for the GNPy target WITHOUT
running a simulator: this module never imports gnpy (CONTRACTS §1). It is
pure data processing over the READ-ONLY pinned model set:

  * ``models/gnpy/MANIFEST.json``  — version pins + file hashes (read-only);
  * ``models/gnpy/eqpt_config.json`` — the pinned equipment/fiber model set
    (read-only; NEVER edited to admit an exam fiber, plan §12.1);
  * ``topology/reference-diamond.yaml`` — the canonical topology whose
    generated GNPy artifact is the only pinned GNPy run path
    (``topology/generated/gnpy/reference-diamond.network.json``).

Fail-closed policy (CONTRACTS §9, plan §6.2/§11/§12.6):

* Any material mismatch (band, fiber properties, component fidelity) yields
  ``verdict != supported`` and ``require_mapping`` raises ``CapabilityDenied``;
  inputs are never coerced.
* O-band (G.652B@1310 nm class) is ``unsupported`` with the verbatim reason
  "no proven O-band model path in the pinned GNPy 3.0.1 set" — the pinned set
  is C-band-only equipment; no O-band fiber, amplifier or transceiver exists
  in it, and none may be fabricated here.
* SSMF/NZDF/LOF are never substituted for an exam fiber on name similarity;
  a pinned variety "supports" a profile only when its DECLARED numeric values
  match the profile's resolved values within a documented tolerance, and even
  then the fidelity is at best ``approximate`` (numeric agreement is not
  provenance equivalence).
* A coherent transceiver model is never described as an APD / direct-detection
  receiver simulation (plan §6.2).
* ``verdict: supported`` requires demonstrating the mapping against the
  pinned model set; ``require_mapping`` then raises ``CapabilityDenied``.

Extensibility (plan §3.4): all logic consumes resolved profile NUMBERS and
the pinned-set DATA; there are no fiber-identity branches, so a new profile
using an already-supported physical model needs only a validated profile +
tests — no adapter code changes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ..provenance import sha256_file
from ..scenario import ValidatedScenario
from .interfaces import (
    ADAPTER_GNPY,
    ADAPTER_VERSION_PINS,
    FIDELITY_APPROXIMATE,
    FIDELITY_DROPPED,
    FIDELITY_EXACT,
    FIDELITY_UNSUPPORTED,
    MATERIAL_FIDELITY,
    VERDICT_SUPPORTED,
    CapabilityDenied,
    CapabilityReport,
    aggregate_verdict,
    make_check,
    suitability_for,
)

__all__ = [
    "GNPyAdapter",
    "PinnedModelSet",
    "load_pinned_model_set",
    "wavelength_nm_to_hz",
    "O_BAND_NM",
    "O_BAND_UNSUPPORTED_REASON",
]

# --- repository layout (house rule: resolve from module location, not CWD) ----

_REPO_ROOT = Path(__file__).resolve().parents[3]
MANIFEST_PATH = _REPO_ROOT / "models" / "gnpy" / "MANIFEST.json"
EQPT_CONFIG_PATH = _REPO_ROOT / "models" / "gnpy" / "eqpt_config.json"
REFERENCE_TOPOLOGY_PATH = _REPO_ROOT / "topology" / "reference-diamond.yaml"
GENERATED_GNPY_TOPOLOGY_PATH = (
    _REPO_ROOT / "topology" / "generated" / "gnpy" / "reference-diamond.network.json"
)

# --- documented conventions (house sources; never hidden, plan §12.3) ---------

#: Exact SI speed of light (definition), for wavelength -> frequency.
C_M_PER_S = 2.99792458e8

#: Dispersion unit convention, house source ``topology/converters/canonical.py``
#: BASELINE_SSMF: "1.67e-05 s/m^2 = 16.7 ps/(nm·km)". The pinned eqpt_config
#: Fiber ``dispersion`` field uses the same s/m^2 SI convention.
DISPERSION_S_PER_M2_TO_PS_NM_KM = 1.0e6

#: Relative tolerance for declaring a numeric match between a profile's
#: resolved dispersion and a pinned fiber variety. Documented limitation: a
#: match within tolerance is at best FIDELITY_APPROXIMATE — the pinned set
#: carries no provenance link to any course profile, and value equality of a
#: fixed single-point model with a course exercise value proves nothing about
#: spectral behaviour across the band.
FIBER_MATCH_REL_TOL = 0.02

#: ITU-T band table (house convention, documented here per plan §12.3): the
#: O ("original") band spans 1260–1360 nm. Used ONLY to attach the verbatim
#: O-band ruling reason; capability itself is decided by the pinned equipment
#: frequency windows, not by band names.
O_BAND_NM = (1260.0, 1360.0)

#: Verbatim reason required by the frozen ruling (brief / plan §6.2, §11):
#: G.652B@1310 stays analytical-only until an O-band path is PROVEN.
O_BAND_UNSUPPORTED_REASON = "no proven O-band model path in the pinned GNPy 3.0.1 set"


def wavelength_nm_to_hz(wavelength_nm: float) -> float:
    """Optical frequency in Hz from wavelength in nm (exact SI definition)."""
    return C_M_PER_S / (wavelength_nm * 1.0e-9)


@dataclass(frozen=True)
class PinnedModelSet:
    """READ-ONLY view of the pinned GNPy 3.0.1 model set (hashes recorded)."""

    manifest: dict
    eqpt: dict
    manifest_sha256: str
    eqpt_sha256: str
    reference_topology_sha256: str
    generated_topology_sha256: str | None
    reference_topology_nodes: tuple[str, ...]
    reference_topology_links: tuple[tuple[frozenset, float | None], ...]

    @property
    def gnpy_version(self) -> str:
        return str(self.manifest.get("gnpy", {}).get("version", ""))

    @property
    def fiber_varieties(self) -> list[dict]:
        """Pinned Fiber entries with dispersion converted to ps/(nm·km)."""
        out = []
        for entry in self.eqpt.get("Fiber", []):
            dispersion_s_m2 = entry.get("dispersion")
            out.append(
                {
                    "type_variety": entry.get("type_variety"),
                    "dispersion_s_per_m2": dispersion_s_m2,
                    "dispersion_ps_nm_km": (
                        float(dispersion_s_m2) * DISPERSION_S_PER_M2_TO_PS_NM_KM
                        if isinstance(dispersion_s_m2, (int, float))
                        else None
                    ),
                    "effective_area_m2": entry.get("effective_area"),
                    "pmd_coef": entry.get("pmd_coef"),
                    "has_attenuation_field": any(
                        "atten" in key or "loss" in key for key in entry
                    ),
                }
            )
        return out

    @property
    def edfa_varieties(self) -> list[dict]:
        out = []
        for entry in self.eqpt.get("Edfa", []):
            gain_min = entry.get("gain_min")
            gain_flatmax = entry.get("gain_flatmax")
            out.append(
                {
                    "type_variety": entry.get("type_variety"),
                    "type_def": entry.get("type_def"),
                    "gain_min": float(gain_min)
                    if isinstance(gain_min, (int, float))
                    else None,
                    "gain_flatmax": float(gain_flatmax)
                    if isinstance(gain_flatmax, (int, float))
                    else None,
                    "allowed_for_design": bool(entry.get("allowed_for_design", False)),
                }
            )
        return out

    @property
    def transceiver_windows_hz(self) -> list[tuple[float, float]]:
        """Pinned Transceiver operating frequency windows (min, max) in Hz."""
        windows = []
        for trx in self.eqpt.get("Transceiver", []):
            freq = trx.get("frequency", {})
            lo, hi = freq.get("min"), freq.get("max")
            if isinstance(lo, (int, float)) and isinstance(hi, (int, float)):
                windows.append((float(lo), float(hi)))
        return windows

    @property
    def transceiver_modes(self) -> list[dict]:
        out = []
        for trx in self.eqpt.get("Transceiver", []):
            for mode in trx.get("mode", []):
                out.append(
                    {
                        "trx_type": trx.get("type_variety"),
                        "format": mode.get("format"),
                        "bit_rate_bps": mode.get("bit_rate"),
                        "osnr_db": mode.get("OSNR"),
                        "has_detailed_rx": "detailed_rx" in mode,
                    }
                )
        return out

    @property
    def has_splitter_section(self) -> bool:
        return "Splitter" in self.eqpt

    @property
    def has_regenerator_section(self) -> bool:
        return "Regenerator" in self.eqpt


def load_pinned_model_set() -> PinnedModelSet:
    """Load + hash the pinned model set and the canonical topology (read-only).

    Raises OSError/FileNotFoundError if the pinned files are missing — a
    missing pinned model set is a hard error, never a degraded verdict.
    """
    with MANIFEST_PATH.open("r", encoding="utf-8") as stream:
        manifest = json.load(stream)
    with EQPT_CONFIG_PATH.open("r", encoding="utf-8") as stream:
        eqpt = json.load(stream)
    with REFERENCE_TOPOLOGY_PATH.open("r", encoding="utf-8") as stream:
        topology = yaml.safe_load(stream)

    nodes: list[str] = []
    links: list[tuple[frozenset, float | None]] = []
    if isinstance(topology, dict):
        for node in topology.get("nodes", []) or []:
            if isinstance(node, dict) and isinstance(node.get("id"), str):
                nodes.append(node["id"])
        for link in topology.get("links", []) or []:
            if not isinstance(link, dict):
                continue
            endpoints = link.get("endpoints") or []
            names = frozenset(
                str(ep["node"])
                for ep in endpoints
                if isinstance(ep, dict) and isinstance(ep.get("node"), str)
            )
            fiber = link.get("fiber") or {}
            length = fiber.get("length_km")
            links.append(
                (
                    names,
                    float(length) if isinstance(length, (int, float)) else None,
                )
            )

    generated_sha = (
        sha256_file(GENERATED_GNPY_TOPOLOGY_PATH)
        if GENERATED_GNPY_TOPOLOGY_PATH.is_file()
        else None
    )

    return PinnedModelSet(
        manifest=manifest,
        eqpt=eqpt,
        manifest_sha256=sha256_file(MANIFEST_PATH),
        eqpt_sha256=sha256_file(EQPT_CONFIG_PATH),
        reference_topology_sha256=sha256_file(REFERENCE_TOPOLOGY_PATH),
        generated_topology_sha256=generated_sha,
        reference_topology_nodes=tuple(nodes),
        reference_topology_links=tuple(links),
    )


class GNPyAdapter:
    """Capability adapter for the pinned GNPy 3.0.1 model set.

    Instantiation loads the pinned set ONCE (read-only); ``assess`` is pure
    data processing and never imports gnpy. ``require_mapping`` is the only
    path that could lead to a simulator run, and it fail-closes with
    ``CapabilityDenied`` unless the mapping is fully demonstrated.
    """

    adapter_name = ADAPTER_GNPY

    def __init__(self, pinned: PinnedModelSet | None = None):
        self.pinned = pinned if pinned is not None else load_pinned_model_set()
        self.adapter_version = ADAPTER_VERSION_PINS[ADAPTER_GNPY]

    # --- public API ----------------------------------------------------------

    def assess(self, scenario: ValidatedScenario, profile_id: str) -> CapabilityReport:
        """Produce the frozen CapabilityReport for scenario × profile.

        ``profile_id`` must be one of the scenario's referenced fiber profiles
        (the assessment SUBJECT); the route-level checks still cover every
        distinct fiber profile on the route. Never raises on a capability
        mismatch — the mismatch IS the report (fail-closed lives in
        ``require_mapping``).
        """
        pinned = self.pinned
        referenced = self._referenced_profile_ids(scenario)
        if profile_id not in referenced:
            raise ValueError(
                f"profile {profile_id!r} is not referenced by scenario "
                f"{scenario.scenario_id!r} (referenced: {sorted(referenced)})"
            )

        checks: list[dict] = []
        reasons: list[str] = []

        checks.append(self._check_version_pin())
        band_check, band_ok, band_reason = self._check_band(scenario)
        checks.append(band_check)
        if band_reason:
            reasons.append(band_reason)

        checks.append(self._check_topology_route(scenario))
        if not checks[-1]["available"]:
            reasons.append(
                f"route not representable in the pinned GNPy topology artifact "
                f"(reference-diamond): scenario nodes {sorted(self._scenario_node_ids(scenario))} "
                f"are not in the canonical topology nodes {list(pinned.reference_topology_nodes)}"
            )

        for pid in sorted(referenced):
            resolved = self._resolved_for_profile(scenario, pid)
            fiber_checks = self._check_fiber(pinned, scenario, pid, resolved)
            checks.extend(fiber_checks)
            if any(
                c["required"] and c["fidelity"] == MATERIAL_FIDELITY
                for c in fiber_checks
            ):
                reasons.append(
                    f"fiber profile {pid!r}: declared properties do not map onto any "
                    f"pinned GNPy 3.0.1 fiber model (no attenuation field in the pinned "
                    f"Fiber varieties; dispersion/PMD not demonstrated equivalent)"
                )
                break

        checks.append(self._check_receiver(pinned, scenario))
        if not checks[-1]["available"]:
            reasons.append(
                "receiver model unsupported: the pinned set models coherent transceivers "
                "only (OSNR-based QPSK/QAM16 modes); no APD/direct-detection receiver "
                "exists in the pinned GNPy 3.0.1 set — never claim a direct-detection "
                "receiver was simulated (plan §6.2)"
            )

        amp_checks = self._check_amplifiers(pinned, scenario)
        if amp_checks:
            checks.extend(amp_checks)
            if any(
                c["required"] and c["fidelity"] == MATERIAL_FIDELITY for c in amp_checks
            ):
                reasons.append(
                    "amplifier mapping material mismatch: declared gains fall outside "
                    "every pinned Edfa variety gain range"
                )

        splitter_checks = self._check_splitters(pinned, scenario)
        if splitter_checks:
            checks.extend(splitter_checks)
            reasons.append(
                "splitter unsupported: the pinned GNPy 3.0.1 set has no splitter element; "
                "PON splitter budgets stay analytical-only (plan §6.3/§11: do not assume)"
            )

        regen_checks = self._check_regen_3r(pinned, scenario)
        if regen_checks:
            checks.extend(regen_checks)

        # Verdict + reasons (contract: reasons non-empty when not supported).
        verdict = aggregate_verdict(checks)
        if verdict != VERDICT_SUPPORTED and not reasons:
            reasons.append(
                "material mismatch: at least one required capability check is unsupported"
            )
        if (
            verdict != VERDICT_SUPPORTED
            and band_ok is False
            and O_BAND_NM[0]
            <= (scenario.operating_point.get("wavelength_nm") or 0.0)
            < O_BAND_NM[1]
        ):
            reasons.append(O_BAND_UNSUPPORTED_REASON)

        return CapabilityReport(
            adapter=self.adapter_name,
            adapter_version=self.adapter_version,
            scenario_id=scenario.scenario_id,
            profile_id=profile_id,
            verdict=verdict,
            band_supported=band_ok,
            checks=checks,
            reasons=reasons,
            suitability=suitability_for(verdict),
            evidence=self._evidence(),
        )

    def require_mapping(self, report: CapabilityReport) -> dict:
        """Fail-closed gate: building any mapping/simulation requires this.

        Raises ``CapabilityDenied`` (carrying the report) unless the report's
        verdict is ``supported``. On success returns the mapping-permission
        card — the designated extension point where a future, separately
        reviewed run path would lazy-import gnpy INSIDE a function (the
        current pinned set admits no supported scenario, so this path is
        unreachable with delivered data — by design, not by omission).
        """
        if report.verdict != VERDICT_SUPPORTED:
            raise CapabilityDenied(
                f"{report.adapter}: mapping denied — verdict {report.verdict!r} "
                f"for scenario {report.scenario_id!r} profile {report.profile_id!r}: "
                + "; ".join(report.reasons),
                report=report,
            )
        return {
            "status": "mapping_permitted",
            "adapter": report.adapter,
            "adapter_version": report.adapter_version,
            "scenario_id": report.scenario_id,
            "profile_id": report.profile_id,
            "evidence": report.evidence,
        }

    # --- individual checks (each returns one frozen-shape check dict) --------

    def _check_version_pin(self) -> dict:
        pinned_version = self.pinned.gnpy_version
        available = pinned_version == self.adapter_version
        return make_check(
            "adapter_version_pin",
            required=True,
            available=available,
            fidelity=FIDELITY_EXACT if available else FIDELITY_UNSUPPORTED,
            note=(
                f"contract pin {self.adapter_version!r} vs MANIFEST.json gnpy.version "
                f"{pinned_version!r} (tag {self.pinned.manifest.get('gnpy', {}).get('git_tag')!r}, "
                f"commit {self.pinned.manifest.get('gnpy', {}).get('commit')!r})"
            ),
        )

    def _check_band(
        self, scenario: ValidatedScenario
    ) -> tuple[dict, bool | None, str | None]:
        wavelength = scenario.operating_point.get("wavelength_nm")
        if not isinstance(wavelength, (int, float)):
            return (
                make_check(
                    "band",
                    required=True,
                    available=False,
                    fidelity=FIDELITY_UNSUPPORTED,
                    note="no operating wavelength declared in the scenario operating point",
                ),
                None,
                "band not evaluable: scenario declares no operating wavelength",
            )
        frequency_hz = wavelength_nm_to_hz(float(wavelength))
        windows = self.pinned.transceiver_windows_hz
        in_window = any(lo <= frequency_hz <= hi for lo, hi in windows)
        window_text = ", ".join(
            f"[{lo / 1e12:.3f}, {hi / 1e12:.3f}] THz" for lo, hi in windows
        )
        note = (
            f"λ={wavelength} nm -> f={frequency_hz / 1e12:.3f} THz; pinned Transceiver "
            f"windows: {window_text}"
        )
        reason = None
        if not in_window:
            reason = (
                f"band unsupported: λ={wavelength} nm (f={frequency_hz / 1e12:.3f} THz) lies "
                f"outside every pinned Transceiver frequency window ({window_text})"
            )
            if O_BAND_NM[0] <= float(wavelength) < O_BAND_NM[1]:
                reason += f" — O-band scenario; {O_BAND_UNSUPPORTED_REASON}"
        return (
            make_check(
                "band",
                required=True,
                available=in_window,
                fidelity=FIDELITY_EXACT if in_window else FIDELITY_UNSUPPORTED,
                note=note,
            ),
            in_window,
            reason,
        )

    def _check_topology_route(self, scenario: ValidatedScenario) -> dict:
        pinned = self.pinned
        scenario_nodes = self._scenario_node_ids(scenario)
        canonical = set(pinned.reference_topology_nodes)
        representable = bool(scenario_nodes) and scenario_nodes <= canonical
        artifact = (
            "topology/generated/gnpy/reference-diamond.network.json"
            if pinned.generated_topology_sha256
            else "MISSING"
        )
        return make_check(
            "topology_route",
            required=True,
            available=representable,
            fidelity=FIDELITY_EXACT if representable else FIDELITY_UNSUPPORTED,
            note=(
                f"the only pinned GNPy run path is the reference-diamond topology artifact "
                f"({artifact}, sha256 {pinned.generated_topology_sha256 or 'n/a'}); scenario nodes "
                f"{sorted(scenario_nodes)} {'are' if representable else 'are not'} within the "
                f"canonical nodes {sorted(canonical)}; a separately generated topology artifact "
                f"for a new route is permitted only via a reviewed model-set extension (plan §6.2)"
            ),
        )

    def _check_fiber(
        self,
        pinned: PinnedModelSet,
        scenario: ValidatedScenario,
        profile_id: str,
        resolved: Any,
    ) -> list[dict]:
        checks: list[dict] = []
        varieties = pinned.fiber_varieties

        # (a) dispersion: resolved profile value vs pinned fixed-point varieties.
        dispersion = getattr(resolved, "chromatic_dispersion_ps_nm_km", None)
        if dispersion is None:
            checks.append(
                make_check(
                    f"fiber_model[{profile_id}]",
                    required=False,
                    available=False,
                    fidelity=FIDELITY_DROPPED,
                    note=(
                        f"profile {profile_id!r} declares no chromatic dispersion at the "
                        f"operating wavelength; pinned Fiber varieties "
                        f"({', '.join(str(v['type_variety']) for v in varieties)}) carry fixed "
                        f"single-point models only"
                    ),
                )
            )
        else:
            best: tuple[float, dict] | None = None
            for variety in varieties:
                value = variety["dispersion_ps_nm_km"]
                if value is None:
                    continue
                rel = abs(value - float(dispersion)) / max(abs(value), 1e-300)
                if best is None or rel < best[0]:
                    best = (rel, variety)
            matched = best is not None and best[0] <= FIBER_MATCH_REL_TOL
            nearest = (
                f"{best[1]['type_variety']} D={best[1]['dispersion_ps_nm_km']} ps/(nm·km) "
                f"(rel diff {best[0]:.4f})"
                if best
                else "no pinned variety with dispersion data"
            )
            checks.append(
                make_check(
                    f"fiber_model[{profile_id}]",
                    required=True,
                    available=matched,
                    # Numeric agreement is never "exact": the pinned set carries no
                    # provenance link to any course profile, and a fixed single-point
                    # model cannot represent a resolved spectral value across the band.
                    fidelity=FIDELITY_APPROXIMATE if matched else FIDELITY_UNSUPPORTED,
                    note=(
                        f"profile {profile_id!r} resolved D={dispersion} ps/(nm·km) at "
                        f"λ={scenario.operating_point.get('wavelength_nm')} nm; nearest pinned "
                        f"variety: {nearest}; match tolerance {FIBER_MATCH_REL_TOL} (documented); "
                        f"SSMF/NZDF/LOF are never substituted for an exam fiber on name similarity"
                    ),
                )
            )

        # (b) attenuation: the pinned Fiber varieties carry NO attenuation/loss
        # field at all (data-driven fact: checked per entry, not assumed).
        attenuation = getattr(resolved, "attenuation_db_per_km", None)
        any_attenuation_field = any(v["has_attenuation_field"] for v in varieties)
        if attenuation is None:
            checks.append(
                make_check(
                    f"fiber_attenuation[{profile_id}]",
                    required=False,
                    available=False,
                    fidelity=FIDELITY_DROPPED,
                    note=(
                        f"profile {profile_id!r} declares no attenuation at the operating "
                        f"wavelength; pinned Fiber varieties carry no attenuation field "
                        f"(any_attenuation_field={any_attenuation_field}) — loss cannot be "
                        f"mapped from profile data in any case"
                    ),
                )
            )
        else:
            checks.append(
                make_check(
                    f"fiber_attenuation[{profile_id}]",
                    required=True,
                    available=any_attenuation_field,
                    fidelity=FIDELITY_EXACT
                    if any_attenuation_field
                    else FIDELITY_UNSUPPORTED,
                    note=(
                        f"profile {profile_id!r} declares attenuation {attenuation} dB/km; the "
                        f"pinned eqpt_config Fiber varieties expose no attenuation/loss field "
                        f"(keys: dispersion/effective_area/pmd_coef); span loss is representable "
                        f"only through a separately generated topology artifact, which does not "
                        f"exist for this scenario (plan §6.2: never edit the pinned set to admit "
                        f"an exam fiber)"
                    ),
                )
            )

        # (c) PMD: the pinned set carries one fixed pmd_coef (GNPy SI convention)
        # for every variety; the course profiles declare ps/√km. No validated
        # unit path exists in the pinned set -> dropped, documented as a
        # non-material limitation (plan §11: "conditional on GNPy parameter
        # mapping"), never coerced.
        pmd = getattr(resolved, "pmd_coefficient_ps_sqrt_km", None)
        if pmd is not None:
            pmd_coefs = sorted(
                {v["pmd_coef"] for v in varieties if v["pmd_coef"] is not None}
            )
            checks.append(
                make_check(
                    f"pmd[{profile_id}]",
                    required=True,
                    available=False,
                    fidelity=FIDELITY_DROPPED,
                    note=(
                        f"profile {profile_id!r} declares PMD {pmd} ps/√km; pinned set carries "
                        f"fixed pmd_coef {pmd_coefs} (GNPy SI convention) for every variety; no "
                        f"validated ps/√km mapping is documented in the pinned set — dropped, "
                        f"never coerced"
                    ),
                )
            )
        return checks

    def _check_receiver(
        self, pinned: PinnedModelSet, scenario: ValidatedScenario
    ) -> dict:
        bit_rate = scenario.operating_point.get("bit_rate_bps")
        sensitivity = scenario.operating_point.get("receiver_sensitivity_dbm")
        modes = pinned.transceiver_modes
        rate_text = ", ".join(
            f"{m['trx_type']}/{m['format']} @ {m['bit_rate_bps'] / 1e9:g} Gbps"
            for m in modes
        )
        # A pinned mode could only serve this scenario if its bit rate matched
        # the declared rate AND the pinned set modelled direct detection. The
        # pinned set has OSNR-based coherent modes only (no sensitivity/BER-of-
        # direct-detection fields), so availability is decided from the data.
        rate_match = any(
            isinstance(m["bit_rate_bps"], (int, float))
            and isinstance(bit_rate, (int, float))
            and abs(float(m["bit_rate_bps"]) - float(bit_rate))
            <= 1e-6 * max(abs(float(bit_rate)), 1.0)
            for m in modes
        )
        # Data-driven probe of the RAW pinned schema: a direct-detection receiver
        # model would declare a sensitivity field; the pinned Transceiver entries
        # carry OSNR-based coherent modes only (verified key scan, not assumed).
        direct_detection_modelled = any(
            "sens" in str(key).lower()
            for trx in pinned.eqpt.get("Transceiver", [])
            for mode in trx.get("mode", [])
            for key in mode
        )
        available = bool(rate_match and direct_detection_modelled)
        return make_check(
            "transceiver_receiver",
            required=True,
            available=available,
            fidelity=FIDELITY_EXACT if available else FIDELITY_UNSUPPORTED,
            note=(
                f"scenario receiver: bit_rate={bit_rate} bps, sensitivity={sensitivity} dBm "
                f"(direct-detection intent); pinned transceiver modes: {rate_text} — coherent, "
                f"OSNR-based only (detailed_rx BER modes are coherent); no APD/direct-detection "
                f"receiver model exists in the pinned set; a coherent QoT result must never be "
                f"described as a direct-detection/APD receiver simulation (plan §6.2)"
            ),
        )

    def _check_amplifiers(
        self, pinned: PinnedModelSet, scenario: ValidatedScenario
    ) -> list[dict]:
        edfa_entries = [r for r in scenario.repeaters if r.get("kind") == "edfa"]
        if not edfa_entries:
            return []
        gains: list[float] = []
        for entry in edfa_entries:
            proposed = entry.get("proposed_gain_db") or ()
            gains.extend(float(g) for g in proposed)
        varieties = pinned.edfa_varieties
        if not gains:
            return [
                make_check(
                    "amplifier",
                    required=True,
                    available=False,
                    fidelity=FIDELITY_DROPPED,
                    note=(
                        "scenario declares EDFA repeater(s) without proposed gains — no gain "
                        "values to map against the pinned Edfa varieties"
                    ),
                )
            ]
        uncovered = []
        for gain in sorted(set(gains)):
            covered = any(
                v["gain_min"] is not None
                and v["gain_flatmax"] is not None
                and v["gain_min"] <= gain <= v["gain_flatmax"]
                for v in varieties
            )
            if not covered:
                uncovered.append(gain)
        available = not uncovered
        range_text = ", ".join(
            "{} [{}, {}]".format(v["type_variety"], v["gain_min"], v["gain_flatmax"])
            for v in varieties
            if v["gain_min"] is not None
        )
        return [
            make_check(
                "amplifier",
                required=True,
                available=available,
                fidelity=FIDELITY_APPROXIMATE if available else FIDELITY_UNSUPPORTED,
                note=(
                    f"declared EDFA gains {sorted(set(gains))} dB "
                    f"{'fall within' if available else 'include gains outside'} the pinned "
                    f"Edfa variety ranges ({range_text}); "
                    f"fidelity is approximate at best: the course EDFA component is explicitly "
                    f"NOT vendor-calibrated and declares no noise figure / output power, so "
                    f"amplifier noise semantics cannot be mapped (plan §6.2: amplifier data "
                    f"must map for a supported verdict)"
                ),
            )
        ]

    def _check_splitters(
        self, pinned: PinnedModelSet, scenario: ValidatedScenario
    ) -> list[dict]:
        if not scenario.splitters:
            return []
        available = pinned.has_splitter_section
        return [
            make_check(
                "splitter",
                required=True,
                available=available,
                fidelity=FIDELITY_EXACT if available else FIDELITY_UNSUPPORTED,
                note=(
                    f"scenario declares {len(scenario.splitters)} splitter block(s); the pinned "
                    f"eqpt_config has a {'Splitter' if available else 'no'} splitter section — "
                    f"splitter insertion-loss/branch semantics are not representable in the "
                    f"pinned GNPy 3.0.1 set (plan §6.3/§11: conditional, do not assume)"
                ),
            )
        ]

    def _check_regen_3r(
        self, pinned: PinnedModelSet, scenario: ValidatedScenario
    ) -> list[dict]:
        regen_entries = [
            r for r in scenario.repeaters if r.get("kind") == "regenerator-3r"
        ]
        if not regen_entries:
            return []
        available = pinned.has_regenerator_section
        return [
            make_check(
                "regenerator_3r",
                required=True,
                available=available,
                # Non-material: plan §6.4/§11 treat the 3R element as an idealized
                # planning abstraction; its absence is a documented limitation,
                # never a claim that regeneration was simulated.
                fidelity=FIDELITY_DROPPED,
                note=(
                    f"scenario declares {len(regen_entries)} idealized 3R repeater(s); the pinned "
                    f"GNPy 3.0.1 set has no regenerator element — the idealized reset semantics "
                    f"(plan §6.4) are an analytical planning model only and must never be "
                    f"represented as a vendor-calibrated or bit-accurate regenerator simulation"
                ),
            )
        ]

    # --- helpers -------------------------------------------------------------

    @staticmethod
    def _referenced_profile_ids(scenario: ValidatedScenario) -> set[str]:
        return {
            edge.fiber_profile_id for edge in scenario.edges if edge.fiber_profile_id
        }

    @staticmethod
    def _scenario_node_ids(scenario: ValidatedScenario) -> set[str]:
        return {
            node["id"] for node in scenario.nodes if isinstance(node.get("id"), str)
        }

    @staticmethod
    def _resolved_for_profile(scenario: ValidatedScenario, profile_id: str) -> Any:
        """Resolved properties of the FIRST edge carrying this profile.

        v1 scenarios resolve every edge at load time; multi-edge routes with the
        same profile repeat identical resolved data (same profile, same
        wavelength), so the first edge is representative.
        """
        for edge in scenario.edges:
            if edge.fiber_profile_id == profile_id and edge.resolved is not None:
                return edge.resolved
        return None

    def _evidence(self) -> dict:
        pinned = self.pinned
        manifest_gnpy = pinned.manifest.get("gnpy", {})
        return {
            "manifest_path": "models/gnpy/MANIFEST.json",
            "manifest_sha256": pinned.manifest_sha256,
            "eqpt_config_path": "models/gnpy/eqpt_config.json",
            "eqpt_config_sha256": pinned.eqpt_sha256,
            "gnpy_version_manifest": pinned.gnpy_version,
            "gnpy_git_tag": manifest_gnpy.get("git_tag"),
            "gnpy_commit": manifest_gnpy.get("commit"),
            "adapter_version_pin": self.adapter_version,
            "reference_topology_path": "topology/reference-diamond.yaml",
            "reference_topology_sha256": pinned.reference_topology_sha256,
            "generated_topology_artifact": (
                "topology/generated/gnpy/reference-diamond.network.json"
            ),
            "generated_topology_sha256": pinned.generated_topology_sha256,
            "fiber_varieties": pinned.fiber_varieties,
            "edfa_varieties": pinned.edfa_varieties,
            "transceiver_frequency_windows_hz": [
                list(window) for window in pinned.transceiver_windows_hz
            ],
            "transceiver_modes": pinned.transceiver_modes,
            "unit_conventions": {
                "dispersion_s_per_m2_to_ps_nm_km": DISPERSION_S_PER_M2_TO_PS_NM_KM,
                "dispersion_source": "topology/converters/canonical.py BASELINE_SSMF",
                "fiber_match_rel_tol": FIBER_MATCH_REL_TOL,
                "o_band_nm": list(O_BAND_NM),
            },
        }
