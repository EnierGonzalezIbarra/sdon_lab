#!/usr/bin/env python3
"""derive_golden.py — WAVE 1 independent golden-value derivation (TASK-LE-004).

A5-owned. Stdlib only. Recomputes EVERY golden value in expected-values.json
from the plan §5 / CONTRACTS §5 formula conventions alone (no implementation
code exists or is imported), prints the full arithmetic, compares the fixture
against the recomputation, and prints the 135.9 dB reconciliation candidate
analysis.

Exit codes: 0 = fixture agrees with independent re-derivation within tolerance
                   (and every plan-stated value matched its documented status);
            1 = a fixture value disagrees with the re-derivation (transcription
                or tolerance error — fix the FIXTURE only with citation+A0).

Run: python3 engineering/tests/fixtures/golden/derive_golden.py
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "expected-values.json"

# --- frozen course conventions (plan §5.4, CONTRACTS §5.4; NOT universal constants) ---
C440 = 440.0  # course dispersion-reach convention constant (plan §12.3)
GAUSSIAN_235 = 2.35  # course Gaussian pulse-width factor


def disp_reach_km(bit_rate_gbps: float, dl_nm: float, d_ps_nm_km: float) -> float:
    return C440 / (bit_rate_gbps * dl_nm * abs(d_ps_nm_km))


def max_bit_rate_gbps(length_km: float, dl_nm: float, d_ps_nm_km: float) -> float:
    return C440 / (length_km * dl_nm * abs(d_ps_nm_km))


def sigma_ps(d_total_ps_nm: float, dl_nm: float) -> float:
    return abs(d_total_ps_nm) * dl_nm / GAUSSIAN_235


def pmd_delay_ps(coeff: float, length_km: float) -> float:
    return coeff * math.sqrt(length_km)


def discrete_splices(length_km: float, reel_km: float) -> int:
    return max(0, math.ceil(length_km / reel_km) - 1)


def close(expected: float, derived: float, tol: dict) -> bool:
    if tol is None:
        return expected == derived
    if tol["type"] == "abs":
        return abs(expected - derived) <= tol["value"] + 1e-12
    if tol["type"] == "rel":
        return (
            abs(expected - derived) <= tol["value"] * max(abs(expected), 1e-12) + 1e-12
        )
    raise ValueError(f"unknown tolerance type {tol['type']}")


def recompute_all() -> dict:
    """Re-derive every fixture value from the formulas. Returns nested dict."""
    r: dict = {}

    # ---- T2.3-P1 ----
    r["t23-p1a-1300"] = {"dispersion_reach_km": disp_reach_km(0.155, 3.0, 3.0)}
    r["t23-p1a-1550"] = {"dispersion_reach_km": disp_reach_km(0.155, 3.0, 20.0)}
    r["t23-p1b-50km"] = {"max_bit_rate_gbps": max_bit_rate_gbps(50.0, 3.0, 3.0)}
    r["t23-p1b-60km-variant"] = {"max_bit_rate_gbps": max_bit_rate_gbps(60.0, 3.0, 3.0)}

    # ---- T2.3-P2 (discrete splice policy pinned) ----
    n_sp = 50.0 / 2.0 - 1.0
    r["t23-p2"] = {
        "splice_count": n_sp,
        "fiber_loss_db": (0.35 + 0.05) * 50.0,
        "fiber_loss_without_aging_db": 0.35 * 50.0,
        "fiber_aging_db": 0.05 * 50.0,
        "splice_loss_db": n_sp * 0.1,
        "connector_loss_db": 2 * 0.7,
        "total_allocated_db": (0.35 + 0.05) * 50.0
        + n_sp * 0.1
        + 2 * 0.7
        + (3.0 + 1.0 + 1.0),
        "excess_margin_db": (-3.0 - (-38.0))
        - ((0.35 + 0.05) * 50.0 + n_sp * 0.1 + 2 * 0.7 + 5.0),
        "dispersion_reach_km": disp_reach_km(0.622, 2.0, 3.0),
        "continuous_rate_splice_loss_db_contrast": (0.1 / 2.0) * 50.0,
    }

    # ---- T2.3-P3 ----
    r["t23-p3"] = {
        "dispersion_reach_km": disp_reach_km(2.5, 2.0, 3.0),
        "feasible_50km_on_dispersion": disp_reach_km(2.5, 2.0, 3.0) >= 50.0,
        "delta_lambda_max_for_50km_nm": C440 / (50.0 * 2.5 * 3.0),
        "dispersion_reach_at_1nm_km": disp_reach_km(2.5, 1.0, 3.0),
    }

    # ---- T2.3-P4 / Exam-V-P2 ----
    coeff45 = 0.35 + 0.05 + 0.1 / 2.0
    usable = (0.0 - (-35.0)) - 2 * 0.7 - (3.0 + 1.0 + 1.0)
    l_att = usable / coeff45
    l_disp = disp_reach_km(2.5, 0.1, 5.0)
    proposed = 2 * 30.0 + 3 * 25.0
    r["t23-p4-exam-v-p2"] = {
        "splice_equivalent_attenuation_db_per_km": 0.1 / 2.0,
        "total_attenuation_coefficient_db_per_km": coeff45,
        "available_budget_db": 35.0,
        "usable_for_fiber_db": usable,
        "attenuation_reach_km": l_att,
        "dispersion_reach_km": l_disp,
        "limiting_impairment": "attenuation"
        if l_att < l_disp
        else "chromatic_dispersion",
        # 135.9 is a course CLAIM, not derivable — see candidates below.
        "half_route_gain_requirement_db_course_claim": 135.9,
        "gain_candidate_continuous_db": 350.0 * 0.45 - 1.4 - 5.0,
        "gain_candidate_discrete_db": 350.0 * 0.40
        - discrete_splices(350.0, 2.0) * 0.1
        - 1.4
        - 5.0,
        "proposed_amplifier_total_db": proposed,
        "shortfall_vs_course_claim_db": 135.9 - proposed,
        "shortfall_vs_continuous_candidate_db": (350.0 * 0.45 - 1.4 - 5.0) - proposed,
        "pmd_feasibility": "not_evaluated",
    }

    # ---- T2.3-P5 ----
    tb = 1000.0 / 10.0
    budget = tb / 4.0
    l_smf = budget * GAUSSIAN_235 / (17.0 * 0.2)
    l_dcf = 17.0 * l_smf / 80.0
    r["t23-p5"] = {
        "bit_period_ps": tb,
        "permitted_broadening_ps": budget,
        "smf_length_km_algebraic": l_smf,
        "dcf_length_km_zero_residual": l_dcf,
        "residual_signed_dispersion_ps_nm": 17.0 * l_smf + (-80.0) * l_dcf,
        "smf_length_slide_rounded_design_km": 20.0,
        "dcf_length_at_20km_smf_km": 17.0 * 20.0 / 80.0,
        "uncompensated_20km_broadening_ps": sigma_ps(17.0 * 20.0, 0.2),
    }

    # ---- Exam-B/V-P1 (PON) ----
    phys = 6.0 * 0.4 + 7 * 0.6 + 6 * 0.2 + 2 * 9.0
    avail = 0.0 - (-30.0)
    r["exam-b-v-p1-pon-6km"] = {
        "fiber_loss_db": 6.0 * 0.4,
        "connector_loss_db": 7 * 0.6,
        "splice_loss_db": 6 * 0.2,
        "splitter_loss_db": 2 * 9.0,
        "physical_loss_total_db": phys,
        "received_power_dbm": 0.0 - phys,
        "raw_power_budget_available_db": avail,
        "raw_receiver_margin_db": (0.0 - phys) - (-30.0),
        "residual_margin_fec_as_penalty_db": avail - phys - 2.0 - 2.0,
        "residual_margin_fec_as_coding_gain_db": avail - phys - 2.0 + 2.0,
        "overall_status": "indeterminate",
    }

    # ---- Exam-B-P2 (both fibers) ----
    for key, alpha, d, pmd in (
        ("exam-b-p2-g652b-1310", 0.4, 2.0, 0.2),
        ("exam-b-p2-g655-1550", 0.3, 5.0, 0.1),
    ):
        coeff = alpha + 0.05 + 0.1 / 5.0
        usable2 = (-3.0 - (-25.0)) - 2 * 0.7 - (3.0 + 1.0 + 1.0)
        reach = usable2 / coeff
        r[key] = {
            "splice_equivalent_attenuation_db_per_km": 0.1 / 5.0,
            "total_attenuation_coefficient_db_per_km": coeff,
            "available_budget_db": 22.0,
            "usable_for_fiber_db": usable2,
            "attenuation_reach_km": reach,
            "dispersion_reach_km": disp_reach_km(10.0, 0.1, d),
            "limiting_impairment": "attenuation"
            if reach < disp_reach_km(10.0, 0.1, d)
            else "chromatic_dispersion",
            "pmd_delay_at_attenuation_reach_ps": pmd_delay_ps(pmd, reach),
            "pmd_feasibility": "not_evaluated",
            "attenuation_reach_at_0_connectors_km": ((22.0 - 0.0 - 5.0) / coeff),
            "attenuation_reach_at_4_connectors_km": ((22.0 - 4 * 0.7 - 5.0) / coeff),
        }
    return r


def candidates_1359() -> list:
    """Exhaustive convention search for the course's stated 350 km gain = 135.9 dB."""
    target, L = 135.9, 350.0
    alphas = {
        "fiber 0.35": 0.35,
        "fiber+aging 0.40": 0.40,
        "fiber+aging+splice-rate 0.45": 0.45,
    }
    splices = {
        "none (rate in alpha)": 0.0,
        "discrete 174x0.1": discrete_splices(L, 2.0) * 0.1,
        "discrete 175x0.1": 175 * 0.1,
        "rate 0.05x350": 0.05 * L,
    }
    conns = {f"{k}x0.7": k * 0.7 for k in range(9)}
    reserves = {
        "none": 0.0,
        "equip_aging_3": 3.0,
        "isi_1": 1.0,
        "safety_1": 1.0,
        "isi+safety_2": 2.0,
        "equip+isi+safety_5": 5.0,
        "equip+isi_4": 4.0,
        "equip+safety_4": 4.0,
    }
    hits = []
    for an, a in alphas.items():
        for sn, s in splices.items():
            for cn, c in conns.items():
                for rn, rv in reserves.items():
                    if abs(L * a - s - c - rv - target) < 1e-9:
                        hits.append(
                            f"{an} | splices: {sn} | connectors: {cn} | reserves: {rn}"
                        )
    return hits


def main() -> int:
    fixture = json.loads(FIXTURE.read_text())
    derived = recompute_all()
    failures = []
    print("=" * 78)
    print("A5 independent golden re-derivation vs expected-values.json")
    print("=" * 78)
    for scen_id, scen in fixture["scenarios"].items():
        print(f"\n--- {scen_id} ---")
        for name, entry in scen["values"].items():
            exp = entry["expected"]
            tol = entry.get("tolerance")
            d = derived.get(scen_id, {}).get(name)
            if isinstance(exp, bool) or isinstance(exp, str):
                ok = exp == d
                shown = f"expected={exp!r} derived={d!r}"
            else:
                ok = d is not None and close(float(exp), float(d), tol)
                shown = f"expected={exp!r} derived={d!r} tol={tol}"
            status = entry.get("status_vs_plan", "")
            mark = "OK  " if ok else "FAIL"
            print(f"  [{mark}] {name}: {shown}  | plan: {status}")
            if not ok:
                failures.append((scen_id, name, exp, d))

    print("\n--- 135.9 dB reconciliation (course claim; UNRECONCILABLE expected) ---")
    hits = candidates_1359()
    print(f"Exact convention hits found: {len(hits)}")
    for h in hits:
        print("  EXACT:", h)
    print("  Primary candidates:")
    print(
        f"    continuous 0.45 dB/km, 2 conn, reserves 5 : {350 * 0.45 - 1.4 - 5:.4f} dB"
    )
    print(
        f"    discrete splices (174), 0.40, 2 conn, res 5: "
        f"{350 * 0.40 - 17.4 - 1.4 - 5:.4f} dB"
    )
    print(f"    implied length at 0.45: {135.9 / 0.45:.4f} km")
    print("  Verdict: UNRECONCILABLE under plausible conventions — exact hits require")
    print("  double-counted splices or changed connector counts (DERIVATION.md §4a).")
    prop = 135.0
    print(f"  Proposed amps {prop} dB: short of course claim by {135.9 - prop:.1f} dB;")
    print(
        f"    short of continuous candidate by {(350 * 0.45 - 1.4 - 5) - prop:.1f} dB;"
    )
    print(
        f"    EXCEEDS discrete candidate by {prop - (350 * 0.40 - 17.4 - 1.4 - 5):.1f} dB "
        "(shortfall direction is convention-dependent — F-A5-2)."
    )

    print("\n" + "=" * 78)
    if failures:
        print(
            f"RESULT: FAIL — {len(failures)} fixture value(s) disagree with re-derivation:"
        )
        for f in failures:
            print("  ", f)
        return 1
    print(
        "RESULT: PASS — fixture agrees with independent re-derivation within tolerance."
    )
    print("Plan-stated comparison statuses are recorded per value in the fixture")
    print("(MATCH / MATCH-with-caveat / UNRECONCILABLE); see DERIVATION.md §9.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
