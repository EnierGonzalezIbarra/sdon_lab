"""Mininet-Optical capability adapter (pinned mnoptical 7ba048f) — A4, TASK-LE-006.

Answers the plan §6.1/§6.3 capability questions for the optical-emulator target
WITHOUT running a simulator: this module never imports mininet/mnoptical/docker
(CONTRACTS §1). Emulator facts below are the DOCUMENTED, probe-verified API of
the pinned build (``topology/converters/to_mnoptical.py`` docstring; probe runs
captured in ``evidence/phase3/05-mn-smoke/``) — not assumptions:

  * ``OpticalLink(src, dst, port1=, port2=, spans=[L*km, (ampName, {params})])``;
    a trailing amplifier in ``spans`` compensates the span; ``Span.length`` is
    in metres; ``Span.fibre_type`` defaults to 'SMF'.
  * The mnoptical Span physical model is UPSTREAM-FIXED: dispersion
    1.67e-5 s/m^2 and nonlinear coefficient 1.27 W^-1 km^-1 are hardcoded
    upstream; per-span fibre physics tuning is an open Phase-4 decision.
  * Terminal transceivers carry ``.operation_power`` (launch power, W) only —
    no receiver sensitivity / BER / QoT model exists.
  * The only delivered emulator artifact is the reference-diamond ROADM graph
    (``topology/generated/mininet-optical/reference-diamond-graph.json``);
    engineering scenarios have NO delivered mapping into it.

Fail-closed policy (CONTRACTS §9, plan §6.3/§11/§12.5):

* Exam fibers not in the emulator's (upstream-fixed) supported set are
  ``unsupported`` with reasons; a fixed upstream model is never described as
  representing a different fiber.
* PON splitters: do NOT assume a native quantitative splitter model; without
  testable branch/insertion-loss semantics the splitter budget stays
  analytical-only and the report says exactly that (plan §6.3).
* This adapter can NEVER claim quantitative suitability: the emulator has no
  QoT engine; at best it shows qualitative connectivity/loss behaviour
  (plan §12.5: an emulation observation is a different evidence class from an
  analytical budget or a GNPy QoT result).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..provenance import sha256_file
from ..scenario import ValidatedScenario
from .interfaces import (
    ADAPTER_MININET_OPTICAL,
    ADAPTER_VERSION_PINS,
    FIDELITY_APPROXIMATE,
    FIDELITY_DROPPED,
    FIDELITY_EXACT,
    FIDELITY_UNSUPPORTED,
    VERDICT_SUPPORTED,
    CapabilityDenied,
    CapabilityReport,
    aggregate_verdict,
    make_check,
    suitability_for,
)

__all__ = ["MininetOpticalAdapter", "PinnedEmulatorFacts", "load_pinned_emulator_facts"]

# --- repository layout (house rule: resolve from module location, not CWD) ----

_REPO_ROOT = Path(__file__).resolve().parents[3]
REFERENCE_TOPOLOGY_PATH = _REPO_ROOT / "topology" / "reference-diamond.yaml"
GENERATED_GRAPH_PATH = (
    _REPO_ROOT
    / "topology"
    / "generated"
    / "mininet-optical"
    / "reference-diamond-graph.json"
)
ENV_EXAMPLE_PATH = _REPO_ROOT / ".env.example"

#: Upstream-fixed mnoptical Span physics (to_mnoptical.py docstring, verified
#: against the pinned 7ba048f build in evidence/phase3/05-mn-smoke/):
#: dispersion 1.67e-5 s/m^2 == 16.7 ps/(nm·km) under the house unit convention
#: (topology/converters/canonical.py BASELINE_SSMF). Hardcoded — not tunable
#: per span in the pinned build.
FIXED_SPAN_DISPERSION_PS_NM_KM = 16.7

#: Relative tolerance for "the fixed upstream model IS this profile's declared
#: dispersion". The fixed model cannot be tuned, so anything else would run a
#: DIFFERENT fibre: exact-or-unsupported, never approximate.
FIXED_MODEL_EXACT_REL_TOL = 1e-9

#: Verbatim PON ruling (plan §6.3): the emulator does not validate the splitter
#: budget unless splitter/branch semantics are prototyped AND tested; they are
#: not testable on this host (no mnoptical, emulator stack not running).
SPLITTER_NOT_VALIDATED_REASON = (
    "Mininet-Optical does not validate the splitter budget: the pinned emulator "
    "artifact exposes no splitter primitive and branch/insertion-loss semantics "
    "are not testable on this host (plan §6.3) — PON stays analytical-only"
)


@dataclass(frozen=True)
class PinnedEmulatorFacts:
    """READ-ONLY facts about the pinned emulator image + delivered artifacts."""

    generated_graph: dict | None
    generated_graph_sha256: str | None
    reference_topology_sha256: str
    graph_node_names: tuple[str, ...]
    graph_link_keys: tuple[str, ...]  # union of link keys in the artifact (data probe)
    pin_commit: str | None  # MININET_OPTICAL_COMMIT from .env.example (if readable)
    pin_source: str

    @property
    def artifact_has_loss_parameter(self) -> bool:
        """Data probe: does the delivered graph format carry any loss field?"""
        return any("loss" in key or "atten" in key for key in self.graph_link_keys)


def load_pinned_emulator_facts() -> PinnedEmulatorFacts:
    """Load + hash the delivered emulator artifacts and the pin source (read-only)."""
    graph: dict | None = None
    graph_sha: str | None = None
    node_names: tuple[str, ...] = ()
    link_keys: tuple[str, ...] = ()
    if GENERATED_GRAPH_PATH.is_file():
        graph_sha = sha256_file(GENERATED_GRAPH_PATH)
        with GENERATED_GRAPH_PATH.open("r", encoding="utf-8") as stream:
            graph = json.load(stream)
        if isinstance(graph, dict):
            node_names = tuple(
                str(node["name"])
                for node in graph.get("nodes", []) or []
                if isinstance(node, dict) and isinstance(node.get("name"), str)
            )
            keys: set[str] = set()
            for link in graph.get("links", []) or []:
                if isinstance(link, dict):
                    keys.update(link.keys())
            link_keys = tuple(sorted(keys))

    pin_commit: str | None = None
    if ENV_EXAMPLE_PATH.is_file():
        for line in ENV_EXAMPLE_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("MININET_OPTICAL_COMMIT="):
                pin_commit = line.split("=", 1)[1].strip()
                break

    return PinnedEmulatorFacts(
        generated_graph=graph,
        generated_graph_sha256=graph_sha,
        reference_topology_sha256=sha256_file(REFERENCE_TOPOLOGY_PATH),
        graph_node_names=node_names,
        graph_link_keys=link_keys,
        pin_commit=pin_commit,
        pin_source=".env.example MININET_OPTICAL_COMMIT"
        if pin_commit
        else "pin source not readable; contract pin recorded as-is",
    )


class MininetOpticalAdapter:
    """Capability adapter for the pinned Mininet-Optical emulator (7ba048f).

    Instantiation loads the pinned facts ONCE (read-only); ``assess`` is pure
    data processing and never imports mininet/mnoptical/docker. Suitability is
    capped at ``qualitative`` even for a hypothetical supported mapping: the
    emulator has no QoT engine (plan §12.5).
    """

    adapter_name = ADAPTER_MININET_OPTICAL

    def __init__(self, facts: PinnedEmulatorFacts | None = None):
        self.facts = facts if facts is not None else load_pinned_emulator_facts()
        self.adapter_version = ADAPTER_VERSION_PINS[ADAPTER_MININET_OPTICAL]

    # --- public API ----------------------------------------------------------

    def assess(self, scenario: ValidatedScenario, profile_id: str) -> CapabilityReport:
        """Produce the frozen CapabilityReport for scenario × profile.

        ``profile_id`` must be one of the scenario's referenced fiber profiles
        (the assessment SUBJECT); route-level checks still cover the whole
        route. Never raises on a capability mismatch — the mismatch IS the
        report (fail-closed lives in ``require_mapping``).
        """
        referenced = self._referenced_profile_ids(scenario)
        if profile_id not in referenced:
            raise ValueError(
                f"profile {profile_id!r} is not referenced by scenario "
                f"{scenario.scenario_id!r} (referenced: {sorted(referenced)})"
            )

        checks: list[dict] = []
        reasons: list[str] = []

        checks.append(self._check_version_pin())

        route_check = self._check_topology_route(scenario)
        checks.append(route_check)
        if not route_check["available"]:
            reasons.append(
                f"route not representable in the delivered emulator artifact: scenario nodes "
                f"{sorted(self._scenario_node_ids(scenario))} are not in the reference-diamond "
                f"graph nodes {list(self.facts.graph_node_names)}; no scenario->emulator "
                f"mapping exists in the pinned lab (the converter targets the canonical "
                f"topology only)"
            )

        for pid in sorted(referenced):
            resolved = self._resolved_for_profile(scenario, pid)
            physics_checks = self._check_fiber_physics(
                self.facts, scenario, pid, resolved
            )
            checks.extend(physics_checks)
            if any(
                c["required"] and c["fidelity"] == FIDELITY_UNSUPPORTED
                for c in physics_checks
            ):
                reasons.append(
                    f"fiber profile {pid!r}: the emulator's upstream-fixed SMF span model "
                    f"(dispersion {FIXED_SPAN_DISPERSION_PS_NM_KM} ps/(nm·km), hardcoded, "
                    f"not tunable per span) does not represent this profile's declared "
                    f"properties, and the delivered artifact format carries no attenuation "
                    f"parameter"
                )
                break

        receiver_check = self._check_receiver(scenario)
        checks.append(receiver_check)
        if not receiver_check["available"]:
            reasons.append(
                "receiver model unsupported: emulator terminal transceivers model launch "
                "power (operation_power, W) only — no APD/direct-detection sensitivity or "
                "BER model exists; the emulator has no QoT engine and must never be "
                "described as simulating receiver behaviour (plan §6.3/§12.5)"
            )

        amp_checks = self._check_amplifiers(scenario)
        if amp_checks:
            checks.extend(amp_checks)

        splitter_checks = self._check_splitters(scenario)
        if splitter_checks:
            checks.extend(splitter_checks)
            reasons.append(SPLITTER_NOT_VALIDATED_REASON)

        regen_checks = self._check_regen_3r(scenario)
        if regen_checks:
            checks.extend(regen_checks)

        verdict = aggregate_verdict(checks)
        band_ok = self._band_supported(scenario)
        if band_ok is False:
            reasons.append(
                f"band out of the delivered artifact scope: the only emulator artifact is the "
                f"C-band reference diamond; λ={scenario.operating_point.get('wavelength_nm')} nm "
                f"is outside 1530–1565 nm"
            )
        if verdict != VERDICT_SUPPORTED and not reasons:
            reasons.append(
                "material mismatch: at least one required capability check is unsupported"
            )

        return CapabilityReport(
            adapter=self.adapter_name,
            adapter_version=self.adapter_version,
            scenario_id=scenario.scenario_id,
            profile_id=profile_id,
            verdict=verdict,
            band_supported=band_ok,
            checks=checks,
            reasons=reasons,
            # Hard ceiling: the emulator can never claim quantitative suitability.
            suitability=suitability_for(verdict, quantitative_allowed=False),
            evidence=self._evidence(),
        )

    def require_mapping(self, report: CapabilityReport) -> dict:
        """Fail-closed gate: building any emulator mapping requires this.

        Raises ``CapabilityDenied`` (carrying the report) unless the verdict is
        ``supported``. Even a supported mapping is qualitative-only (no QoT
        engine); this is the designated extension point where a future,
        separately reviewed run path would lazy-import mininet/mnoptical
        INSIDE a function.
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
            "suitability_ceiling": "qualitative",
            "evidence": report.evidence,
        }

    # --- individual checks ---------------------------------------------------

    def _check_version_pin(self) -> dict:
        commit = self.facts.pin_commit
        if commit is None:
            return make_check(
                "adapter_version_pin",
                required=True,
                available=True,
                fidelity=FIDELITY_APPROXIMATE,
                note=(
                    f"contract pin {self.adapter_version!r} recorded; pin source "
                    f"({self.facts.pin_source}) not readable in this checkout"
                ),
            )
        matches = commit.startswith(self.adapter_version)
        return make_check(
            "adapter_version_pin",
            required=True,
            available=matches,
            fidelity=FIDELITY_EXACT if matches else FIDELITY_UNSUPPORTED,
            note=(
                f"contract pin {self.adapter_version!r} vs {self.facts.pin_source}: "
                f"{commit}"
            ),
        )

    def _check_topology_route(self, scenario: ValidatedScenario) -> dict:
        scenario_nodes = self._scenario_node_ids(scenario)
        canonical = set(self.facts.graph_node_names)
        representable = bool(scenario_nodes) and scenario_nodes <= canonical
        return make_check(
            "topology_route",
            required=True,
            available=representable,
            fidelity=FIDELITY_EXACT if representable else FIDELITY_UNSUPPORTED,
            note=(
                f"the only delivered emulator artifact is the reference-diamond ROADM graph "
                f"(topology/generated/mininet-optical/reference-diamond-graph.json, sha256 "
                f"{self.facts.generated_graph_sha256 or 'n/a'}); scenario nodes "
                f"{sorted(scenario_nodes)} {'are' if representable else 'are not'} within the "
                f"artifact nodes {sorted(canonical)}; building a new mn script for an "
                f"engineering route is an untested extension, not a delivered capability"
            ),
        )

    def _check_fiber_physics(
        self,
        facts: PinnedEmulatorFacts,
        scenario: ValidatedScenario,
        profile_id: str,
        resolved: Any,
    ) -> list[dict]:
        checks: list[dict] = []

        # (a) dispersion vs the UPSTREAM-FIXED span model (not tunable per span).
        dispersion = getattr(resolved, "chromatic_dispersion_ps_nm_km", None)
        if dispersion is None:
            checks.append(
                make_check(
                    f"fiber_physics[{profile_id}]",
                    required=False,
                    available=False,
                    fidelity=FIDELITY_DROPPED,
                    note=(
                        f"profile {profile_id!r} declares no chromatic dispersion at the "
                        f"operating wavelength; the emulator span model is upstream-fixed "
                        f"(SMF default) regardless"
                    ),
                )
            )
        else:
            rel = abs(float(dispersion) - FIXED_SPAN_DISPERSION_PS_NM_KM) / max(
                abs(FIXED_SPAN_DISPERSION_PS_NM_KM), 1e-300
            )
            exact = rel <= FIXED_MODEL_EXACT_REL_TOL
            checks.append(
                make_check(
                    f"fiber_physics[{profile_id}]",
                    required=True,
                    available=exact,
                    # The fixed model cannot be tuned: a different declared value
                    # would run a DIFFERENT fibre — exact-or-unsupported, never
                    # approximate (never substitute the fixed SMF model for an
                    # exam fiber on name or near-name similarity).
                    fidelity=FIDELITY_EXACT if exact else FIDELITY_UNSUPPORTED,
                    note=(
                        f"profile {profile_id!r} resolved D={dispersion} ps/(nm·km) vs the "
                        f"upstream-fixed mnoptical span dispersion "
                        f"{FIXED_SPAN_DISPERSION_PS_NM_KM} ps/(nm·km) (1.67e-5 s/m^2, "
                        f"hardcoded upstream; per-span tuning is an open Phase-4 decision); "
                        f"the fixed model coincides with the canonical baseline SSMF value — "
                        f"a coincidence, never a substitution argument"
                    ),
                )
            )

        # (b) attenuation: data probe of the delivered artifact link format.
        attenuation = getattr(resolved, "attenuation_db_per_km", None)
        has_loss_field = facts.artifact_has_loss_parameter
        if attenuation is None:
            checks.append(
                make_check(
                    f"fiber_attenuation[{profile_id}]",
                    required=False,
                    available=False,
                    fidelity=FIDELITY_DROPPED,
                    note=(
                        f"profile {profile_id!r} declares no attenuation at the operating "
                        f"wavelength; the delivered artifact link format carries no "
                        f"attenuation parameter either (link keys: "
                        f"{list(facts.graph_link_keys)})"
                    ),
                )
            )
        else:
            checks.append(
                make_check(
                    f"fiber_attenuation[{profile_id}]",
                    required=True,
                    available=has_loss_field,
                    fidelity=FIDELITY_EXACT if has_loss_field else FIDELITY_UNSUPPORTED,
                    note=(
                        f"profile {profile_id!r} declares attenuation {attenuation} dB/km; "
                        f"the delivered emulator artifact/converter format carries span "
                        f"length + amplifier gain only (link keys: "
                        f"{list(facts.graph_link_keys)}); no per-span attenuation parameter "
                        f"is evidenced in the pinned 7ba048f artifact"
                    ),
                )
            )
        return checks

    def _check_receiver(self, scenario: ValidatedScenario) -> dict:
        bit_rate = scenario.operating_point.get("bit_rate_bps")
        sensitivity = scenario.operating_point.get("receiver_sensitivity_dbm")
        return make_check(
            "transceiver_receiver",
            required=True,
            available=False,
            fidelity=FIDELITY_UNSUPPORTED,
            note=(
                f"scenario receiver: bit_rate={bit_rate} bps, sensitivity={sensitivity} dBm; "
                f"emulator terminal Transceivers expose .id/.name/.operation_power (launch "
                f"power, W) only — no sensitivity/BER/QoT model; direct-detection receiver "
                f"behaviour is never simulated (plan §6.3: do not assume a native APD "
                f"receiver model)"
            ),
        )

    def _check_amplifiers(self, scenario: ValidatedScenario) -> list[dict]:
        edfa_entries = [r for r in scenario.repeaters if r.get("kind") == "edfa"]
        if not edfa_entries:
            return []
        gains: list[float] = []
        for entry in edfa_entries:
            proposed = entry.get("proposed_gain_db") or ()
            gains.extend(float(g) for g in proposed)
        if not gains:
            return [
                make_check(
                    "amplifier",
                    required=True,
                    available=False,
                    fidelity=FIDELITY_DROPPED,
                    note=(
                        "scenario declares EDFA repeater(s) without proposed gains — no gain "
                        "values to map onto OpticalLink span amplifiers"
                    ),
                )
            ]
        return [
            make_check(
                "amplifier",
                required=True,
                available=True,
                # Documented API fact (probe-verified against the pinned build):
                # OpticalLink spans accept a trailing amplifier with target_gain
                # in dB. Approximate, not exact: fixed-gain semantics, and the
                # amplifier variety/noise behaviour is only verified on the
                # reference topology, not for newly built routes.
                fidelity=FIDELITY_APPROXIMATE,
                note=(
                    f"declared EDFA gains {sorted(set(gains))} dB map onto the documented "
                    f"OpticalLink span-amplifier parameter (Amplifier.target_gain, dB; "
                    f"to_mnoptical.py, probe-verified against pinned 7ba048f); approximate "
                    f"only — fixed-gain semantics and unverified variety behaviour outside "
                    f"the reference topology"
                ),
            )
        ]

    def _check_splitters(self, scenario: ValidatedScenario) -> list[dict]:
        if not scenario.splitters:
            return []
        return [
            make_check(
                "splitter",
                required=True,
                available=False,
                fidelity=FIDELITY_UNSUPPORTED,
                note=(
                    f"scenario declares {len(scenario.splitters)} splitter block(s); the "
                    f"delivered emulator artifact exposes no splitter primitive (link/node "
                    f"keys: {list(self.facts.graph_link_keys)}); plan §6.3 forbids assuming "
                    f"a native quantitative PON splitter model, and splitter/branch "
                    f"semantics cannot be prototyped+tested on this host (no mnoptical, "
                    f"emulator stack not running)"
                ),
            )
        ]

    def _check_regen_3r(self, scenario: ValidatedScenario) -> list[dict]:
        regen_entries = [
            r for r in scenario.repeaters if r.get("kind") == "regenerator-3r"
        ]
        if not regen_entries:
            return []
        return [
            make_check(
                "regenerator_3r",
                required=True,
                available=False,
                # Non-material: plan §11 — the emulator is "not assumed to be
                # bit-accurate"; the idealized 3R planning abstraction (plan
                # §6.4) has no bit-accurate emulator counterpart.
                fidelity=FIDELITY_DROPPED,
                note=(
                    f"scenario declares {len(regen_entries)} idealized 3R repeater(s); the "
                    f"emulator is not assumed to be bit-accurate (plan §11) — no 3R "
                    f"regeneration semantics are claimed for it"
                ),
            )
        ]

    # --- helpers -------------------------------------------------------------

    def _band_supported(self, scenario: ValidatedScenario) -> bool | None:
        """Band answer from the delivered artifact's scope (honest, documented).

        The emulator has no band-gated equipment model of its own; the only
        delivered artifact is the C-band reference diamond, so 1530–1565 nm
        (C band, house convention) is the evaluable scope. None = the scenario
        declares no wavelength.
        """
        wavelength = scenario.operating_point.get("wavelength_nm")
        if not isinstance(wavelength, (int, float)):
            return None
        return 1530.0 <= float(wavelength) <= 1565.0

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
        for edge in scenario.edges:
            if edge.fiber_profile_id == profile_id and edge.resolved is not None:
                return edge.resolved
        return None

    def _evidence(self) -> dict:
        facts = self.facts
        return {
            "adapter_version_pin": self.adapter_version,
            "pinned_commit": facts.pin_commit,
            "pin_source": facts.pin_source,
            "emulator_image": "sdon-lab/optical-emulator:local",
            "reference_topology_path": "topology/reference-diamond.yaml",
            "reference_topology_sha256": facts.reference_topology_sha256,
            "generated_graph_path": (
                "topology/generated/mininet-optical/reference-diamond-graph.json"
            ),
            "generated_graph_sha256": facts.generated_graph_sha256,
            "graph_node_names": list(facts.graph_node_names),
            "graph_link_keys": list(facts.graph_link_keys),
            "span_physics": (
                "upstream-fixed mnoptical Span model: SMF default, dispersion "
                "1.67e-5 s/m^2 (== 16.7 ps/(nm·km)), nonlinear coefficient 1.27 W^-1 km^-1 "
                "hardcoded upstream (to_mnoptical.py docstring; probe-verified against "
                "pinned 7ba048f, evidence/phase3/05-mn-smoke/)"
            ),
            "api_facts_source": "topology/converters/to_mnoptical.py (probe-verified API)",
            "evidence_class": "simulator-capability (never an analytical result; plan §12.5)",
        }
