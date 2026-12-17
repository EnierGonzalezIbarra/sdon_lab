#!/usr/bin/env python3
"""workload.py — Phase 10 campaign traffic model (TASK-A6-004; pure stdlib).

The declared workload model that fills the manifest's null ``traffic``
fields (PROTOCOL.md §5 / CATALOG.yaml ``workload_model``):

  arrivals   Poisson: inter-arrival ~ Exp(1/lambda); ``lambda = A / E[hold]``
             for offered load A in Erlangs (DATA_DICTIONARY §2.1 — the model
             supports Erlangs: Poisson arrivals + exponential holding).
  holding    exponential, mean HOLD_MEAN_S, lower-truncated at
             MIN_HOLD_TIME_S (config floor); expiry is DRIVER-ENFORCED
             (the lab has no auto-teardown — PROTOCOL W5/C12).

REVISION (TASK-A6-004, measured — supersedes the Phase 9 design's 60 s):
  E[hold] = 15 s. Justification (pilot ledger, run p9-pilot-20261217T113130Z):
  one admission costs ~1.1 s wall (RECEIVED→ACTIVE ≈ 1104 ms; adapter
  provisioning leg ≈ 1031 ms, serialized). At E[hold] = 60 s the {6, 9}
  Erlang levels need lambda = {0.10, 0.15}/s → 250-request seeds take
  42/28 min → a 30-seed cell costs 21/14 h PER ARM — infeasible. At
  E[hold] = 15 s, lambda = {0.40, 0.60}/s → inter-arrival 2.5/1.67 s >
  1.1 s admission: clean Poisson pacing, no pre-reservation queueing.
  Blocking of a loss system depends on the offered load A = lambda*E[hold]
  (Erlang invariance, §2.1), not on the lambda/E[hold] split — the split is
  a lab-feasibility choice, declared here. The 60 s value remains the
  documented Option-A fallback (PROTOCOL.md §3.4-FALLBACK).

Pacing honesty (dispatch constraint 4 — no concurrent provisioning assumed):
  the driver is SEQUENTIAL — it submits arrival i only after arrival i-1
  reached its terminal state. If a sampled inter-arrival is shorter than
  the previous request's wall time, the arrival is LATE; the delay is
  RECORDED per arrival (scheduled vs actual), never hidden.

Blocking counting rule (FIXED in the design, PROTOCOL.md §3.4 — refines
DATA_DICTIONARY §2.2): the admission pipeline gives each request EXACTLY
ONE terminal state (orchestrator/statemachine.py), so blocking categories
are mutually exclusive by construction: category = terminal state; the
sum of category counts = total blocking. This lab cannot produce the
§2.2 "sum can exceed total" case (no overlapping causes); declared with
the reason.

Self-check: ``python3 experiments/campaign/workload.py --selfcheck``
(stdlib asserts; no lab).
"""

from __future__ import annotations

import argparse
import math
import random
import sys

# -------------------------------------------------------------------------- #
# Declared constants (CATALOG.yaml workload_model binds these)               #
# -------------------------------------------------------------------------- #

HOLD_MEAN_S = 15.0  # revised from 60 s (TASK-A6-004, measured)
MIN_HOLD_TIME_S = 1  # orchestrator config floor (hold_time_s >= 1)
WARMUP_ARRIVALS = 20  # excluded from measurement; occupancy still builds
MEASURED_REQUESTS = 50  # measured window per seed (declared pre-run)
E3_LEVELS_ERLANGS = (6, 9)  # {6, 9}: straddle the 8-slot capacity ceiling
ADMISSION_WALL_S = 1.1  # measured RECEIVED→ACTIVE (pilot ledger); pacing bound

# Terminal states -> blocking category (mutually exclusive by construction).
# ACTIVE = accepted; everything else that is not a blocking terminal is a
# FINDING (counted as "unknown", never silently dropped).
CATEGORY_BY_STATE = {
    "ACTIVE": "accepted",
    "BLOCKED_QOT": "qot",
    "BLOCKED_SPECTRUM": "spectrum",
    "BLOCKED_NO_ROUTE": "no_route",
    "PROVISION_FAILED": "provisioning_failure",
    "BLOCKED_INVALID": "invalid",
}
BLOCKING_CATEGORIES = ("qot", "spectrum", "no_route", "provisioning_failure", "invalid")


def erlangs_to_lambda(
    offered_erlangs: float, hold_mean_s: float = HOLD_MEAN_S
) -> float:
    """lambda (requests/s) for a target offered load A = lambda * E[hold]."""
    if offered_erlangs <= 0 or hold_mean_s <= 0:
        raise ValueError("offered load and hold mean must be positive")
    return offered_erlangs / hold_mean_s


def sample_inter_arrivals(rng: random.Random, n: int, lam: float) -> list[float]:
    """n Poisson inter-arrival gaps ~ Exp(1/lam) (seconds)."""
    return [rng.expovariate(lam) for _ in range(n)]


def scheduled_times(inter_arrivals: list[float]) -> list[float]:
    """Cumulative arrival schedule from t=0 (offered times, seconds)."""
    out, t = [], 0.0
    for gap in inter_arrivals:
        t += gap
        out.append(t)
    return out


def sample_holdings(
    rng: random.Random,
    n: int,
    mean_s: float = HOLD_MEAN_S,
    min_s: int = MIN_HOLD_TIME_S,
) -> list[int]:
    """n exponential holding times, lower-truncated, INTEGER seconds.

    Integer because the admission CLI takes --hold-time as int seconds
    (config validates >= MIN_HOLD_TIME_S). Sampled and enforced values may
    differ by rounding; the driver records BOTH per request.
    """
    out = []
    for _ in range(n):
        h = rng.expovariate(1.0 / mean_s)
        out.append(max(min_s, int(round(h))))
    return out


def generate_workload(
    seed: int,
    offered_erlangs: float,
    n_total: int | None = None,
    hold_mean_s: float = HOLD_MEAN_S,
) -> dict:
    """Full declared workload for one seed. Deterministic: same seed →
    byte-identical arrivals + holdings (the determinism contract)."""
    n = n_total if n_total is not None else WARMUP_ARRIVALS + MEASURED_REQUESTS
    lam = erlangs_to_lambda(offered_erlangs, hold_mean_s)
    gaps = sample_inter_arrivals(random.Random(seed), n, lam)
    holdings = sample_holdings(random.Random(seed), n, hold_mean_s)
    return {
        "seed": seed,
        "offered_load_erlangs": offered_erlangs,
        "lambda_per_s": lam,
        "hold_mean_s": hold_mean_s,
        "n_arrivals": n,
        "warmup_arrivals": WARMUP_ARRIVALS,
        "measured_requests": MEASURED_REQUESTS
        if n_total is None
        else n - WARMUP_ARRIVALS,
        "scheduled_s": scheduled_times(gaps),
        "hold_s": holdings,
        "generation_model": "campaign-p10-v1 (experiments/campaign/workload.py; "
        "stdlib random.Random(seed); no new deps)",
    }


# -------------------------------------------------------------------------- #
# Blocking counting (the fixed rule) + run-level statistics                  #
# -------------------------------------------------------------------------- #


def classify(terminal_state: str) -> str:
    """Terminal state -> blocking category (the fixed, mutually-exclusive rule)."""
    return CATEGORY_BY_STATE.get(terminal_state, "unknown")


def summarize(outcomes: list[dict]) -> dict:
    """Per-run blocking summary from outcome dicts (each with 'terminal_state').

    Returns counts (mutually exclusive; sum invariant holds), probabilities
    over the measured window, and carried load in Erlangs (§2.1: carried =
    admitted_fraction * offered). 'unknown' categories are preserved as
    findings — never folded into another bucket.
    """
    counts = {c: 0 for c in (*BLOCKING_CATEGORIES, "accepted", "unknown")}
    for o in outcomes:
        counts[classify(o["terminal_state"])] += 1
    n = len(outcomes)
    if n == 0:
        raise ValueError("empty outcome set")
    blocked = sum(counts[c] for c in BLOCKING_CATEGORIES)
    total = counts["accepted"] + blocked + counts["unknown"]
    assert total == n, "category sum invariant violated (rule: one terminal state)"
    return {
        "requests": n,
        "counts": counts,
        "total_blocking": blocked,
        "blocking_probability": blocked / n,
        "category_probability": {c: counts[c] / n for c in BLOCKING_CATEGORIES},
        "unknown_finding": counts["unknown"],
    }


def carried_load_erlangs(outcomes: list[dict], offered_erlangs: float) -> float:
    """DATA_DICTIONARY §2.1: carried = admitted_fraction * offered (Erlangs)."""
    if not outcomes:
        raise ValueError("empty outcome set")
    admitted = sum(1 for o in outcomes if classify(o["terminal_state"]) == "accepted")
    return (admitted / len(outcomes)) * offered_erlangs


def wilson_interval(
    successes: int, n: int, z: float = 1.959963984540054
) -> tuple[float, float]:
    """Wilson 95% interval for a run-level proportion (plan §10.1)."""
    if n <= 0:
        raise ValueError("n must be positive")
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, centre - half), min(1.0, centre + half))


def percentiles(values: list[float], ps=(0.5, 0.95, 0.99)) -> dict:
    """Latency percentiles (linear interpolation; stdlib only — no numpy).
    Declared method: sorted values, fractional-rank interpolation."""
    if not values:
        raise ValueError("empty value set")
    s = sorted(values)
    out = {}
    for p in ps:
        pos = p * (len(s) - 1)
        lo, hi = int(math.floor(pos)), int(math.ceil(pos))
        frac = pos - lo
        out[f"p{int(p * 100)}"] = s[lo] + (s[hi] - s[lo]) * frac
    out["mean"] = sum(s) / len(s)
    out["n"] = len(s)
    return out


# -------------------------------------------------------------------------- #
# Self-check (no lab)                                                        #
# -------------------------------------------------------------------------- #


def selfcheck() -> int:
    def check(name, cond, detail=""):
        print(
            f"  {'OK ' if cond else 'FAIL'} {name}"
            + (f" — {detail}" if detail and not cond else "")
        )
        return cond

    ok = True
    # determinism: same seed -> identical sequences (byte-level via repr)
    a = generate_workload(1001, 6.0)
    b = generate_workload(1001, 6.0)
    ok &= check(
        "same-seed determinism (arrivals)", a["scheduled_s"] == b["scheduled_s"]
    )
    ok &= check("same-seed determinism (holdings)", a["hold_s"] == b["hold_s"])
    c = generate_workload(1002, 6.0)
    ok &= check(
        "different seed -> different sequence", a["scheduled_s"] != c["scheduled_s"]
    )
    # Erlang math
    ok &= check("lambda = A / E[hold]", abs(erlangs_to_lambda(6.0) - 0.4) < 1e-12)
    ok &= check(
        "A = lambda * E[hold] roundtrip",
        abs(erlangs_to_lambda(9.0) * HOLD_MEAN_S - 9.0) < 1e-12,
    )
    # holdings: truncation floor + integer + mean sanity
    wl = generate_workload(7, 6.0, n_total=2000)
    ok &= check("holdings >= MIN_HOLD_TIME_S", min(wl["hold_s"]) >= MIN_HOLD_TIME_S)
    ok &= check("holdings integral", all(isinstance(h, int) for h in wl["hold_s"]))
    mean_h = sum(wl["hold_s"]) / len(wl["hold_s"])
    ok &= check(
        f"holding mean ~ {HOLD_MEAN_S}s (2000 samples)",
        abs(mean_h - HOLD_MEAN_S) < 1.0,
        f"mean={mean_h:.2f}",
    )
    # monotone schedule
    ok &= check(
        "schedule strictly increasing",
        all(x < y for x, y in zip(a["scheduled_s"], a["scheduled_s"][1:])),
    )
    # blocking rule: mutually exclusive + sum invariant + unknown preserved
    outcomes = [
        {"terminal_state": s}
        for s in ["ACTIVE"] * 10
        + ["BLOCKED_QOT"] * 3
        + ["BLOCKED_SPECTRUM"] * 2
        + ["BLOCKED_NO_ROUTE"] * 1
        + ["PROVISION_FAILED"] * 1
        + ["WEIRD_STATE"]
    ]
    s = summarize(outcomes)
    ok &= check("counts sum invariant", sum(s["counts"].values()) == 18)
    ok &= check(
        "blocking = qot+spectrum+no_route+prov+invalid",
        s["total_blocking"] == 7 and s["counts"]["unknown"] == 1,
    )
    ok &= check(
        "blocking_probability = 7/18", abs(s["blocking_probability"] - 7 / 18) < 1e-12
    )
    ok &= check(
        "carried load = admitted_fraction * A",
        abs(carried_load_erlangs(outcomes, 6.0) - (10 / 18) * 6.0) < 1e-12,
    )
    # all-blocking edge
    s2 = summarize([{"terminal_state": "BLOCKED_QOT"}] * 5)
    ok &= check(
        "all-blocked edge",
        s2["blocking_probability"] == 1.0 and s2["counts"]["accepted"] == 0,
    )
    # wilson sanity
    lo, hi = wilson_interval(6, 10)
    ok &= check("wilson bounds ordered + in [0,1]", 0 <= lo < hi <= 1, f"{lo},{hi}")
    ok &= check("wilson covers p̂=0.6", lo <= 0.6 <= hi)
    # percentiles
    pc = percentiles([1.0, 2.0, 3.0, 4.0])
    ok &= check(
        "percentiles median/mean",
        abs(pc["p50"] - 2.5) < 1e-12 and abs(pc["mean"] - 2.5) < 1e-12,
    )
    ok &= check(
        "percentiles p95/p99 within range",
        1.0 <= pc["p95"] <= 4.0 and 1.0 <= pc["p99"] <= 4.0,
    )
    print("WORKLOAD SELFCHECK:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--selfcheck", action="store_true")
    args = ap.parse_args(argv)
    if args.selfcheck:
        return selfcheck()
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
