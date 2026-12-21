"""Markdown rendering of optical-engineering results (A3-owned, TASK-LE-005).

PRESENTATION CONTRACT (CONTRACTS.md §3.4/§5.9, task-le-005 brief — frozen):

* Rounding is DISPLAY-ONLY: dB -> 2 decimals, km -> 1 decimal, ps -> 2
  decimals, dBm -> 2 decimals, Gbps -> 3 decimals. Full precision stays in
  the A2 dataclasses and in the JSON output; every Markdown report carries
  the rounding label. Headline reach/rate numbers additionally show the
  stored full-precision value inline, so plan-truncated figures (e.g. the
  plan's "63.5" for 63.5555...) are never re-derived or confused with the
  engine value.
* Null semantics (house rule): ``None`` renders as "not evaluated" / "—"
  and the missing input is named from ``status_reasons`` /
  ``ReachConstraint.missing_input`` — a null is NEVER rendered as 0 or
  "pass".
* Ambiguity surfacing is mandatory (plan §8 Phase 4 / §12.4): ambiguous FEC
  renders BOTH interpretations + the ``fec_treatment_ambiguous`` warning;
  the splice policy is echoed verbatim with the course-convention note;
  the course-declared repeater gain is rendered as a FLAGGED declared claim
  (ruling R-LE004-1), never as a computed result, and the proposed set is
  never marked sufficient; the P5 algebraic SMF length stays distinct from
  the slide's rounded design suggestion; ``assumed_connector_count`` and
  every ``not_evaluated`` reason are shown.
* Provenance envelope (CONTRACTS §5.9) rendered in Markdown: scenario
  sha256, profile ids + hashes, formula ids + model versions, engine
  version, timestamp, canonical units.
* Analytical results NEVER carry simulator labels (plan §12.5). No
  simulator-capability section exists here: capability reports are a
  separate A4 concern and are never mixed into analytical output.

This module is presentation only: it reads frozen result dataclasses and
scenario fields and formats them. It contains NO formulas and NO
fiber-specific constants, and it imports nothing simulator-related.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .results import (
    CompensationResult,
    DispersionResult,
    PMDResult,
    PowerBudgetResult,
    ReachResult,
    RepeaterPlan,
)

__all__ = [
    "ROUNDING_LABEL",
    "canonical_json",
    "render_report",
    "render_validate_markdown",
]

#: Frozen display-rounding label, rendered at the top of every Markdown report.
ROUNDING_LABEL = (
    "Values below are ROUNDED FOR DISPLAY ONLY (dB: 2 dp, km: 1 dp, "
    "ps: 2 dp, dBm: 2 dp, Gbps: 3 dp). Full precision is preserved in the "
    "engine dataclasses and in the JSON output; rounding is never used to "
    "re-derive anything."
)

_NOT_EVALUATED = "not evaluated"
_DASH = "—"

# --- display formatting (presentation-only rounding; CONTRACTS §3.4) ----------


def _fmt(value: float | None, decimals: int, unit: str) -> str:
    """Display-rounded value with unit; None -> the not-evaluated marker."""
    if value is None:
        return _NOT_EVALUATED
    return f"{value:.{decimals}f} {unit}"


def _fmt_full(value: float | None) -> str:
    """Full-precision stored value (repr), for inline 'full precision' notes."""
    if value is None:
        return _NOT_EVALUATED
    return repr(value)


def _opt(value: Any) -> str:
    """Optional scalar: value or the not-evaluated marker (never 0/pass)."""
    return _NOT_EVALUATED if value is None else str(value)


def canonical_json(obj: Any) -> str:
    """House canonical serialisation (CONTRACTS §5.9): sort_keys + tight
    separators + ensure_ascii. Byte-deterministic for identical inputs
    (modulo the declared timestamp fields)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _table(headers: list[str], rows: list[list[str]]) -> list[str]:
    out = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join(["---"] * len(headers)) + "|",
    ]
    out += ["| " + " | ".join(row) + " |" for row in rows]
    return out


def _models_line(models: tuple[dict, ...] | list[dict]) -> str:
    rendered = ", ".join(
        f"{m.get('formula_id')}@{m.get('model_version')}" for m in models
    )
    return rendered if rendered else _NOT_EVALUATED


# --- shared sections ----------------------------------------------------------


def _status_block(result: Any) -> list[str]:
    lines = [f"**Status: {result.status}**"]
    if result.status_reasons:
        lines.append("")
        lines.append("Status reasons (verbatim):")
        lines += [f"- {reason}" for reason in result.status_reasons]
    return lines


def _warnings_assumptions_block(result: Any) -> list[str]:
    lines = []
    if result.warnings:
        lines += ["", "Warnings (verbatim):"] + [f"- {w}" for w in result.warnings]
    if result.assumptions:
        lines += [
            "",
            "Assumptions (verbatim; engine records every default it applies):",
        ]
        lines += [f"- {a}" for a in result.assumptions]
    return lines


def _inputs_section(scenario: Any) -> list[str]:
    """Input + resolved-wavelength block, rendered from the frozen A1
    ValidatedScenario fields (the CLI passes the scenario it already loaded)."""
    op = scenario.operating_point
    lines = [
        "## Inputs & operating point",
        "",
        f"- scenario: `{scenario.scenario_id}` — {scenario.purpose}",
        f"- declared wavelength: {_fmt(op.get('wavelength_nm'), 1, 'nm')}",
        f"- transmitter_power_dbm: {_fmt(op.get('transmitter_power_dbm'), 2, 'dBm')}",
        f"- receiver_sensitivity_dbm: {_fmt(op.get('receiver_sensitivity_dbm'), 2, 'dBm')}",
        f"- spectral_width_nm: "
        + (
            _fmt(op.get("spectral_width_nm"), 2, "nm")
            if op.get("spectral_width_nm") is not None
            else "not provided (null = source provides no value)"
        ),
        f"- bit_rate_gbps: {_fmt(op.get('bit_rate_gbps'), 3, 'Gbps')}",
        f"- required_ber: {_opt(op.get('required_ber'))} (informational in v1; never synthesized)",
        "",
        "Route (profile-resolved at the declared wavelength; resolution is exact/interpolation per profile, never extrapolated):",
    ]
    for edge in scenario.edges:
        resolved = edge.resolved
        if resolved is None:
            lines.append(
                f"- edge `{edge.id}`: {edge.from_node} -> {edge.to_node}, fiber `{edge.fiber_profile_id}`, length {_fmt(edge.length_km, 1, 'km')} (unresolved)"
            )
            continue
        traces = []
        for prop in ("attenuation", "dispersion", "pmd"):
            trace = resolved.resolution.get(prop)
            if trace is None:
                traces.append(f"{prop}: absent")
            else:
                traces.append(
                    f"{prop}: {trace.method}"
                    + (f" ({trace.basis})" if trace.basis else "")
                )
        lines.append(
            f"- edge `{edge.id}`: {edge.from_node} -> {edge.to_node}, fiber `{edge.fiber_profile_id}`, "
            f"length {_fmt(edge.length_km, 1, 'km')}"
            + (
                " (null per A0-5 = length not specified)"
                if edge.length_km is None
                else ""
            )
            + f", resolved @ {_fmt(resolved.wavelength_nm, 1, 'nm')} — "
            + "; ".join(traces)
        )
    connectors = scenario.connectors
    assumed_note = ""
    if connectors.get("assumed"):
        assumed_note = " — ASSUMED count (warning `assumed_connector_count` fired; not stated by the source)"
    lines += [
        "",
        f"- connectors: {connectors['count']} x {_fmt(connectors['loss_db_each'], 2, 'dB')}{assumed_note}",
    ]
    splices = scenario.splices
    splice_detail = f"policy `{splices['policy']}`"
    if splices["policy"] == "explicit_count":
        splice_detail += f", count {splices['count']}"
    if splices.get("reel_length_km") is not None:
        splice_detail += f", reel {_fmt(splices['reel_length_km'], 1, 'km')}"
    lines.append(
        f"- splices: {splice_detail}, {_fmt(splices['loss_db_each'], 2, 'dB')}/splice"
    )
    if scenario.splitters:
        for splitter in scenario.splitters:
            lines.append(
                f"- splitters: node `{splitter['node']}`, profile `{splitter['component_profile_id']}`, "
                f"selected outputs {splitter['selected_outputs']} (explicit insertion loss used AS-IS; "
                "ideal split loss never added on top — plan §4.4)"
            )
    if scenario.other_passive:
        lines.append(f"- other_passive: {scenario.other_passive}")
    reserves = scenario.reserves
    lines += [
        f"- reserves: fiber aging {_fmt(reserves['fiber_aging_db_per_km'], 2, 'dB/km')}, "
        f"equipment aging {_fmt(reserves['equipment_aging_db'], 2, 'dB')}, "
        f"ISI penalty {_fmt(reserves['isi_penalty_db'], 2, 'dB')}, "
        f"safety margin {_fmt(reserves['safety_margin_db'], 2, 'dB')}",
    ]
    if scenario.fec is None:
        lines.append(
            "- fec: not declared by the source (null = not provided; no FEC term applied)"
        )
    else:
        lines.append(
            f"- fec: value {_fmt(scenario.fec['value_db'], 2, 'dB')}, treatment `{scenario.fec['treatment']}`"
        )
    lines.append(f"- calculation_policy: `{scenario.calculation_policy}`")
    budget = scenario.dispersion_budget or {}
    lines.append(
        f"- dispersion_budget: max_pulse_broadening_ps "
        f"{_fmt(budget.get('max_pulse_broadening_ps'), 2, 'ps')}, max_residual_dispersion_ps_nm "
        f"{_fmt(budget.get('max_residual_dispersion_ps_nm'), 2, 'ps*nm/km')}"
    )
    pmd = scenario.pmd or {}
    lines.append(
        f"- pmd: combination_rule `{pmd.get('combination_rule')}`, allowable_delay_ps "
        f"{_fmt(pmd.get('allowable_delay_ps'), 2, 'ps')} (null = no stated threshold -> PMD feasibility not_evaluated)"
    )
    if scenario.compensation is not None:
        lines.append(f"- compensation: mode `{scenario.compensation.get('mode')}`")
    if scenario.repeaters:
        lines.append(
            f"- repeaters declared: {len(scenario.repeaters)} (see the repeater section for the plan)"
        )
    lines.append("")
    return lines


def _splice_policy_note(policy: str) -> str:
    """Course-convention note echoed with the policy (plan §5.3 / §8 Phase 4).
    Keyed on the policy NAME only — never on scenario or fiber identity."""
    notes = {
        "explicit_count": (
            "explicit count from the scenario: splice_loss_db = count x loss_db_each"
        ),
        "course_reel_rate": (
            "course average method (CONTINUOUS): equivalent splice attenuation "
            "loss_db_each / reel_length_km added to the fiber coefficient — e.g. "
            "T2.3 P4: 0.1 dB / 2 km = 0.05 dB/km"
        ),
        "discrete_reel_count": (
            "course discrete convention: reels = ceil(L_km / reel_length_km), "
            "splices = max(0, reels - 1) — e.g. T2.3 P2: 50 km / 2 km reels -> "
            "24 splices -> 2.4 dB"
        ),
    }
    return notes.get(
        policy,
        "policy not recognized by the presentation layer (engine value is authoritative)",
    )


def _provenance_section(result: Any) -> list[str]:
    """The §5.9 envelope in Markdown (CONTRACTS §5.9 / brief rule 4)."""
    prov = result.provenance
    lines = [
        "## Provenance & reproducibility (CONTRACTS §5.9 envelope)",
        "",
        f"- engine_version: {prov['engine_version']}",
        f"- scenario: `{prov['scenario_id']}`  scenario_sha256: `{prov['scenario_sha256']}`",
        "- fiber profiles (id -> file sha256):",
    ]
    if prov["profile_ids"]:
        lines += [
            f"  - `{pid}` -> `{prov['profile_sha256'][pid]}`"
            for pid in prov["profile_ids"]
        ]
    else:
        lines.append("  - (none referenced)")
    lines.append("- component profiles (id -> file sha256):")
    if prov["component_profile_ids"]:
        lines += [
            f"  - `{cid}` -> `{prov['component_profile_sha256'][cid]}`"
            for cid in prov["component_profile_ids"]
        ]
    else:
        lines.append("  - (none referenced)")
    lines.append(
        "- models (formula_id@model_version): per-calculation lists above; "
        f"this result: {_models_line(result.models)}"
    )
    lines.append("- resolved inputs (wavelength + resolution traces, per edge):")
    for entry in prov["resolved_inputs"]:
        lines.append(
            f"  - edge `{entry['edge_id']}` fiber `{entry['fiber_profile_id']}` @ {entry.get('wavelength_nm', _NOT_EVALUATED)} nm"
        )
    lines += [
        f"- timestamp_utc: {prov['timestamp_utc']} (the ONLY non-reproducible field; excluded from byte-identity checks)",
        "- units (canonical map): "
        + ", ".join(f"{k}={v}" for k, v in sorted(prov["units"].items())),
        "",
        "Analytical results only — no simulator labels are attached or implied (plan §12.5).",
        "",
    ]
    return lines


# --- per-calculation bodies ---------------------------------------------------


def _budget_body(result: PowerBudgetResult, scenario: Any) -> list[str]:
    lines = [
        "### Loss breakdown (dB; aging/reserves stay distinct from physical loss)",
        "",
    ]
    lines += _table(
        ["item", "value"],
        [
            ["fiber_loss_db", _fmt(result.fiber_loss_db, 2, "dB")],
            ["fiber_aging_db", _fmt(result.fiber_aging_db, 2, "dB")],
            ["connector_loss_db", _fmt(result.connector_loss_db, 2, "dB")],
            ["splice_loss_db", _fmt(result.splice_loss_db, 2, "dB")],
            ["splitter_loss_db", _fmt(result.splitter_loss_db, 2, "dB")],
            ["other_passive_db", _fmt(result.other_passive_db, 2, "dB")],
            [
                "**physical_loss_db** (five physical items; NOT aging, NOT reserves)",
                f"**{_fmt(result.physical_loss_db, 2, 'dB')}**",
            ],
            [
                "total_allocated_db (physical + fiber aging + equipment aging + ISI + safety)",
                _fmt(result.total_allocated_db, 2, "dB"),
            ],
        ],
    )
    lines += [
        "",
        f"Splice policy (echoed verbatim from the scenario; switching policies changes results and is never silent — CONTRACTS §5.3): `{result.splice_policy}`",
        "",
        f"Course-convention note: {_splice_policy_note(result.splice_policy)}.",
        "",
        "### Power & margins",
        "",
    ]
    lines += _table(
        ["quantity", "value"],
        [
            [
                'available_power_budget_db (transmitter - sensitivity; A0-10, the plan\'s "raw power budget")',
                _fmt(result.available_power_budget_db, 2, "dB"),
            ],
            [
                "received_power_dbm (transmitter - physical - fiber aging; A0-9)",
                _fmt(result.received_power_dbm, 2, "dBm"),
            ],
            [
                "raw_margin_db (received - sensitivity; AFTER physical loss — distinct from available_power_budget_db)",
                _fmt(result.raw_margin_db, 2, "dB"),
            ],
            [
                "residual_margin_db (raw margin minus the applied FEC term; null = not produced)",
                _fmt(result.residual_margin_db, 2, "dB"),
            ],
        ],
    )
    lines += ["", "### FEC", ""]
    if result.fec_interpretations:
        if len(result.fec_interpretations) > 1:
            # Ambiguous (dual) — the engine emits BOTH, never a picked number.
            lines += [
                "**AMBIGUOUS FEC TREATMENT — BOTH interpretations are rendered; the engine never picks one.**",
                "The source does not define whether the FEC value is a coding gain or a penalty",
                "(warning `fec_treatment_ambiguous`; plan §5.2/§12.4). Residual margin stays",
                f"indeterminate until the treatment is declared.",
                "",
            ]
        lines += _table(
            ["interpretation", "fec_effective_db", "residual_margin_db"],
            [
                [
                    f"`{interp.treatment}`",
                    _fmt(interp.fec_effective_db, 2, "dB"),
                    # residual_margin_db is float | None (None when raw margin
                    # not evaluated — never rendered as 0)
                    _fmt(interp.residual_margin_db, 2, "dB"),
                ]
                for interp in result.fec_interpretations
            ],
        )
        lines += [
            "",
            f"Top-level fec_effective_db: {_fmt(result.fec_effective_db, 2, 'dB')} — "
            f"top-level residual_margin_db: {_fmt(result.residual_margin_db, 2, 'dB')} "
            "(null = not produced: ambiguous FEC resolves to the interpretations above, never to a single picked number).",
        ]
    elif result.fec_effective_db is not None:
        lines.append(
            f"FEC: treatment applied — fec_effective_db {_fmt(result.fec_effective_db, 2, 'dB')}, "
            f"residual_margin_db {_fmt(result.residual_margin_db, 2, 'dB')}."
        )
    else:
        lines.append(
            "FEC: no value/treatment declared by the source (null = not provided; no FEC term applied)."
        )
    return lines


def _dispersion_body(result: DispersionResult, scenario: Any) -> list[str]:
    lines = [
        "### Signed chromatic-dispersion accumulation",
        "",
    ]
    lines += _table(
        ["edge", "D ps/(nm*km) (SIGNED)", "length km", "contribution ps*nm"],
        [
            [
                f"`{edge['edge_id']}`",
                _fmt(edge["D_ps_nm_km"], 2, "ps/(nm*km)"),
                _fmt(edge["length_km"], 1, "km"),
                _fmt(edge["contribution_ps_nm"], 2, "ps*nm"),
            ]
            for edge in result.per_edge
        ],
    )
    lines += [
        "",
        "Signed accumulation happens BEFORE any absolute value (SMF(+) + DCF(-) can",
        "cancel; per-segment abs summation is forbidden — CONTRACTS §5.4).",
        "",
        "### Dispersion outputs",
        "",
    ]
    lines += _table(
        ["quantity", "value"],
        [
            ["D_total_ps_nm (SIGNED)", _fmt(result.D_total_ps_nm, 2, "ps*nm")],
            [
                "sigma_chromatic_ps (|D_total| x spectral width / 2.35)",
                _fmt(result.sigma_chromatic_ps, 2, "ps"),
            ],
            [
                "Lmax_dispersion_km (440 / (bit_rate_Gbps x spectral width x |D|))",
                _fmt(result.Lmax_dispersion_km, 1, "km"),
            ],
            [
                "max_bit_rate_gbps (A0-3 inverse: 440 / (length x spectral width x |D|))",
                _fmt(result.max_bit_rate_gbps, 3, "Gbps")
                + (
                    f" (full precision {_fmt_full(result.max_bit_rate_gbps)})"
                    if result.max_bit_rate_gbps is not None
                    else ""
                ),
            ],
        ],
    )
    lines += [
        "",
        "Formula-convention note (plan §12.3): the 440 coefficient and the 2.35",
        "Gaussian-width factor embed the course's stated unit/convention assumptions —",
        "they are NOT universal physical constants (see the model CONVENTIONS block).",
        "Null spectral width -> broadening not_evaluated (never invented); absent",
        "dispersion_budget -> feasibility not_evaluated.",
    ]
    return lines


def _pmd_body(result: PMDResult, scenario: Any) -> list[str]:
    lines = ["### PMD accumulation", ""]
    lines += _table(
        ["edge", "coefficient ps/sqrt-km", "length km", "delay ps"],
        [
            [
                f"`{edge['edge_id']}`",
                _fmt(edge["coefficient"], 3, "ps/sqrt-km"),
                _fmt(edge["length_km"], 1, "km"),
                _fmt(edge["delay_ps"], 2, "ps"),
            ]
            for edge in result.per_edge
        ],
    )
    lines += [
        "",
        "### PMD outputs",
        "",
    ]
    lines += _table(
        ["quantity", "value"],
        [
            ["combination_rule actually used", f"`{_opt(result.combination_rule)}`"],
            ["pmd_delay_ps", _fmt(result.pmd_delay_ps, 2, "ps")],
            ["allowable_delay_ps", _fmt(result.allowable_delay_ps, 2, "ps")],
            ["feasibility", f"`{result.feasibility}`"],
        ],
    )
    lines += [
        "",
        "Arithmetic summation of coefficients is forbidden (CONTRACTS §5.5). Without a",
        "stated allowable delay (pmd.allowable_delay_ps) feasibility is NEVER reported",
        "as pass/fail — only not_evaluated (plan §5.5/§12.4: the exams give coefficients",
        "but no acceptance threshold).",
    ]
    return lines


def _reach_body(result: ReachResult, scenario: Any) -> list[str]:
    lines = [
        "### Reach = minimum over DISTINCT evaluated constraints (never merged)",
        "",
        f"- max_unregenerated_reach_km: {_fmt(result.max_unregenerated_reach_km, 1, 'km')}"
        + (
            f" (full precision {_fmt_full(result.max_unregenerated_reach_km)})"
            if result.max_unregenerated_reach_km is not None
            else ""
        ),
        f"- limiting_impairment: `{_opt(result.limiting_impairment)}`",
        "",
    ]
    lines += _table(
        ["constraint", "status", "value", "missing input (named, never 0/pass)"],
        [
            [
                f"`{c.name}`",
                f"`{c.status}`",
                _fmt(c.value_km, 1, "km")
                + (
                    f" (full precision {_fmt_full(c.value_km)})"
                    if c.value_km is not None and c.status == "evaluated"
                    else ""
                ),
                # evaluated constraints miss nothing; the others NAME the input
                _opt(c.missing_input) if c.status != "evaluated" else "—",
            ]
            for c in result.constraints
        ],
    )
    lines += ["", "Attenuation-reach detail (A0-6):", ""]
    if result.attenuation_detail is None:
        lines.append(f"- {_NOT_EVALUATED} (see status reasons)")
    else:
        detail = result.attenuation_detail
        lines += _table(
            ["quantity", "value"],
            [
                [
                    "available_db (power budget minus reserves, FEC as §5.2)",
                    _fmt(detail.get("available_db"), 2, "dB"),
                ],
                [
                    "fixed_db (connector + splitter + other passive + explicit splices)",
                    _fmt(detail.get("fixed_db"), 2, "dB"),
                ],
                [
                    "per_km_db (fiber attenuation + fiber aging + continuous splice rate)",
                    _fmt(detail.get("per_km_db"), 2, "dB/km"),
                ],
                ["formula_id", f"`{_opt(detail.get('formula_id'))}`"],
            ],
        )
        lines.append("")
        lines.append(
            "L_atten = (available_db - fixed_db) / per_km_db (course-atten-reach-v1)."
        )
    lines += [
        "",
        "Notes: this is the UNREGENERATED reach — repeater-declared routes still report",
        "unregenerated reach (CONTRACTS §5.6); 3R/amplifier segments truncate it and",
        "repeaters.py owns placement. A not_evaluated constraint keeps the overall",
        "status indeterminate — the overall status is NEVER collapsed to feasible",
        "(CONTRACTS §5.1).",
    ]
    return lines


# The P5 slide's rounded design suggestion is declared course text (the
# scenario assumptions), not an engine field. Surface it ONLY when the
# scenario declares it; never invent it.
# shortcut: anchored to the landed course phrasing "rounded design suggestion
# <N> km"; if scenario wording changes the line is simply not rendered —
# upgrade to a structured scenario field if the course data ever grows one.
_ROUNDED_DESIGN_RE = re.compile(r"rounded design suggestion\s*(\d+(?:\.\d+)?)\s*km")


def _rounded_design_suggestion_km(
    assumptions: tuple[str, ...] | list[str],
) -> float | None:
    for assumption in assumptions:
        match = _ROUNDED_DESIGN_RE.search(assumption)
        if match:
            return float(match.group(1))
    return None


def _compensation_body(result: CompensationResult, scenario: Any) -> list[str]:
    lines = [
        f"Mode (echoed from scenario): `{result.mode}`",
        "",
        "### Solver inputs",
        "",
    ]
    lines += _table(
        ["quantity", "value"],
        [
            ["bit_period_ps", _fmt(result.bit_period_ps, 2, "ps")],
            [
                "permitted_broadening_ps (dispersion_budget.max_pulse_broadening_ps)",
                _fmt(result.permitted_broadening_ps, 2, "ps"),
            ],
        ],
    )
    lines += [
        "",
        "### Algebraic result (engine-solved; SIGNED dispersion accumulation)",
        "",
    ]
    lines += _table(
        ["quantity", "value"],
        [
            [
                "L_smf_km (ALGEBRAIC result)",
                _fmt(result.L_smf_km, 1, "km")
                + (
                    f" (full precision {_fmt_full(result.L_smf_km)})"
                    if result.L_smf_km is not None
                    else ""
                ),
            ],
            [
                "L_dcf_km (zero-residual solve)",
                _fmt(result.L_dcf_km, 1, "km")
                + (
                    f" (full precision {_fmt_full(result.L_dcf_km)})"
                    if result.L_dcf_km is not None
                    else ""
                ),
            ],
            [
                "residual_dispersion_ps_nm (signed D_smf x L_smf + D_dcf x L_dcf)",
                _fmt(result.residual_dispersion_ps_nm, 2, "ps*nm/km"),
            ],
            [
                "residual_broadening_ps (|residual D| x spectral width / 2.35)",
                _fmt(result.residual_broadening_ps, 2, "ps"),
            ],
        ],
    )
    lines.append("")
    if result.residual_dispersion_ps_nm == 0.0:
        lines.append(
            "Signed accumulated dispersion cancels (zero residual) — the signed-"
            "accumulation convention, not per-segment absolute values."
        )
        lines.append("")
    suggestion = _rounded_design_suggestion_km(result.assumptions)
    if suggestion is not None:
        lines += [
            "### Algebraic vs rounded design (kept DISTINCT — plan §8 Phase 4 T2.3 P5,",
            "CONTRACTS §5.7)",
            "",
            f"- Algebraic SMF length (engine result): {_fmt(result.L_smf_km, 1, 'km')}"
            + (
                f" (full precision {_fmt_full(result.L_smf_km)})"
                if result.L_smf_km is not None
                else ""
            ),
            f"- Course slide's rounded design suggestion: {_fmt(suggestion, 1, 'km')} — DECLARED design",
            "  rounding from the course material, NOT an engine result; it must never be",
            "  presented as the computed value (the two stay distinct and labelled).",
            "",
        ]
    return lines


def _repeater_body(result: RepeaterPlan, scenario: Any) -> list[str]:
    lines = [
        f"evidence_class: `{result.evidence_class}` — textbook gain-budget planning;",
        "NEVER a validated QoT result (plan §5.8/§12.5).",
        "",
        "### Repeater placement / per-segment plan",
        "",
    ]
    lines += _table(
        [
            "#",
            "node",
            "EDFA profile",
            "segment loss dB",
            "required gain dB",
            "gain range ok",
            "band ok",
            "output power ok",
            "violations",
        ],
        [
            [
                str(seg["index"]),
                _opt(seg["node"]),
                f"`{seg['edfa_profile_id']}`",
                _fmt(seg["segment_loss_db"], 2, "dB"),
                _fmt(seg["required_gain_db"], 2, "dB"),
                _opt(seg["gain_range_ok"]),
                _opt(seg["band_ok"]),
                _opt(seg["output_power_ok"]),
                "; ".join(seg["violations"]) if seg["violations"] else "none",
            ]
            for seg in result.segments
        ],
    )
    lines += [
        "",
        "3R semantics: a 3R regenerator resets ONLY the impairments its profile declares",
        "(v1: chromatic_dispersion) and re-transmits at declared power; it is explicitly",
        "NOT vendor-calibrated or bit-accurate (plan §6.4). An EDFA does NOT reset",
        "dispersion (plan §5.8).",
        "",
        "### Aggregate gain check (A0-7 dual reporting — no silent substitution)",
        "",
    ]
    engine_note = _fmt(result.engine_required_gain_db, 2, "dB")
    lines += [
        f"- engine_required_gain_db (engine-computed from the frozen per-segment loss",
        f"  formulas): {engine_note}",
        f"- course_required_gain_db: {_fmt(result.course_required_gain_db, 2, 'dB')} — "
        "**FLAGGED declared course claim** (declared by the course material, NOT "
        "engine-derived; course gain claims are recorded as flagged claims per ruling "
        "R-LE004-1 and are NEVER presented as computed results)",
    ]
    if scenario is not None:
        for entry in scenario.repeaters:
            note = entry.get("course_required_gain_provenance")
            if note:
                lines.append(f'  - scenario-declared claim provenance: "{note}"')
    lines += [
        f"- proposed_gain_db_sum (the slide's proposed amplifier set): "
        f"{_fmt(result.proposed_gain_db_sum, 2, 'dB')}",
        f"- shortfall_db (vs the declared requirement): {_fmt(result.shortfall_db, 2, 'dB')} — "
        "claim-scoped: asserted ONLY against the stated course claim (ruling R-LE004-2; "
        "it does not assert physical insufficiency under all splice conventions)",
        f"- requirement_divergence_db (|engine - course|): "
        f"{_fmt(result.requirement_divergence_db, 2, 'dB')}",
    ]
    if result.shortfall_db is not None and result.shortfall_db > 0.0:
        lines += [
            "",
            "**The proposed amplifier combination is SHORT and is NEVER marked sufficient**",
            "(A0-7, plan §12.4: the discrepancy is a source fact to preserve and flag).",
        ]
    return lines


_BODIES = {
    PowerBudgetResult: _budget_body,
    DispersionResult: _dispersion_body,
    PMDResult: _pmd_body,
    ReachResult: _reach_body,
    CompensationResult: _compensation_body,
    RepeaterPlan: _repeater_body,
}


# --- top-level composers -------------------------------------------------------


def render_report(
    title: str, scenario: Any, entries: list[tuple[str, Any, str | None]]
) -> str:
    """Compose one Markdown report.

    ``entries`` is the ordered list of ``(section_name, result_or_None,
    error_or_None)`` — a single calculation passes one entry; ``all`` passes
    every calculation in the frozen order (one envelope). A section whose
    calculation raised a structured CalculationError renders as NOT COMPUTED
    with the rule-class-prefixed message (the scenario is valid; the section
    is simply not applicable to it).
    """
    lines = [
        f"# linkcalc {title} — {scenario.scenario_id}",
        "",
        f"> {ROUNDING_LABEL}",
        "",
    ]
    lines += _inputs_section(scenario)
    computed: list[Any] = []
    for number, (name, result, error) in enumerate(entries, start=1):
        lines.append(f"## {number}. {name}")
        lines.append("")
        if result is None:
            lines += [
                f"**NOT COMPUTED** — this calculation does not apply to this scenario",
                f"(structured error, rule-class-prefixed): {error}",
                "",
            ]
            continue
        computed.append(result)
        lines += _status_block(result)
        lines.append("")
        lines += _models_line_entry(result)
        lines.append("")
        lines += _BODIES[type(result)](result, scenario)
        lines.append("")
        lines += _warnings_assumptions_block(result)
        lines.append("")
    if computed:
        lines += _provenance_section(computed[0])
    else:
        lines += [
            "## Provenance",
            "",
            f"- scenario: `{scenario.scenario_id}`  scenario_sha256: `{scenario.scenario_sha256}`",
            f"- engine_version: (see engine package)",
            "",
        ]
    return "\n".join(lines) + "\n"


def _models_line_entry(result: Any) -> list[str]:
    return [f"models (formula_id@model_version): {_models_line(result.models)}"]


def render_validate_markdown(path: Path, scenario: Any) -> str:
    """Markdown view of `linkcalc validate` (validation only — no computation)."""
    fiber_refs = sorted(
        {edge.fiber_profile_id for edge in scenario.edges if edge.fiber_profile_id}
    )
    lines = [
        f"linkcalc scenario validation: {path}",
        f"  scenario_id: {scenario.scenario_id}",
        f"  sha256: {scenario.scenario_sha256}",
        f"  schema_version: {scenario.scenario_schema_version}",
        f"  nodes: {len(scenario.nodes)}  edges: {len(scenario.edges)}",
        f"  route: {scenario.source} -> {scenario.destination} (endpoints exist; exactly one simple path validated)",
        f"  fiber profile references: {', '.join(fiber_refs) if fiber_refs else '(none)'} (all resolved in the catalogue)",
        f"  wavelength: {scenario.operating_point.get('wavelength_nm')} nm (edge resolution at load; never extrapolated)",
    ]
    if scenario.warnings:
        lines.append("  warnings:")
        lines += [f"    - {w}" for w in scenario.warnings]
    else:
        lines.append("  warnings: (none)")
    lines.append(
        "VALIDATE RESULT: PASS (0 errors; validation only — no computation performed)"
    )
    return "\n".join(lines) + "\n"
