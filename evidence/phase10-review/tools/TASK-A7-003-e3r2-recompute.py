#!/usr/bin/env python3
"""A7 independent re-verification of e3-r2 (TASK-A7-003 task 1+2).

Own tooling: raw outcomes.csv parsing + own Wilson/percentile/sd math.
Compares against analysis/e3-r2/ and analysis/e3/ artifacts.
"""

import csv, json, math, os, re, sys
from collections import defaultdict

RUNS = "/workspaces/sdon_lab-wt/phase9-a6/evidence/runs"
BASE = "/workspaces/sdon_lab-wt/phase10-a7/evidence/phase10"
E3R2 = os.path.join(BASE, "analysis/e3-r2")
E3 = os.path.join(BASE, "analysis/e3")
INVALIDATED = os.path.join(BASE, "console/invalidated-cells.txt")

ARM_FROM_SLUG = {
    "a6-qot-aware-k-first-fit": (6, "qot_aware_k", "first_fit"),
    "a9-qot-aware-k-first-fit": (9, "qot_aware_k", "first_fit"),
    "a9-qot-aware-k-least-loaded": (9, "qot_aware_k", "least_loaded"),
    "a9-shortest-path-first-fit": (9, "shortest_path", "first_fit"),
    "a9-shortest-path-least-loaded": (9, "shortest_path", "least_loaded"),
}
DIR_RE = re.compile(
    r"^p10-e003-s(10\d\d)-(a6-qot-aware-k-first-fit|a9-qot-aware-k-first-fit|a9-qot-aware-k-least-loaded|a9-shortest-path-first-fit|a9-shortest-path-least-loaded)-(\d{8}T\d{6}Z)$"
)


def fnum(s):
    s = (s or "").strip()
    return float(s) if s else None


def percentile(sorted_vals, p):
    """Linear-interpolation percentile (declared method, own impl)."""
    n = len(sorted_vals)
    pos = p * (n - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    frac = pos - lo
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac


def wilson(k, n, z=1.959963984540054):
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, centre - half), min(1.0, centre + half))


def manifest_status(d):
    p = os.path.join(d, "manifest.yaml")
    if not os.path.exists(p):
        return None
    with open(p, "r", errors="replace") as f:
        txt = f.read()
    m = re.search(r'"status":\s*"([A-Z_]+)"', txt)
    return m.group(1) if m else None


def load_invalidated():
    s = set()
    with open(INVALIDATED) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                s.add(line)
    return s


def parse_dir(name):
    m = DIR_RE.match(name)
    if not m:
        return None
    seed = int(m.group(1))
    erl, routing, spectrum = ARM_FROM_SLUG[m.group(2)]
    return dict(
        name=name,
        seed=seed,
        stamp=m.group(3),
        erl=erl,
        routing=routing,
        spectrum=spectrum,
        identity=(seed, float(erl), routing, spectrum),
    )


# ---------- inventory ----------
invalidated = load_invalidated()
dirs = {}
for name in sorted(os.listdir(RUNS)):
    if not name.startswith("p10-e003-"):
        continue
    info = parse_dir(name)
    if info is None:
        print(f"UNPARSED DIR: {name}")
        continue
    d = os.path.join(RUNS, name)
    info["sealed"] = os.path.exists(os.path.join(d, ".sealed"))
    info["status"] = manifest_status(d)
    info["invalidated"] = name in invalidated
    info["valid"] = (
        info["sealed"] and info["status"] == "PASSED" and not info["invalidated"]
    )
    dirs[name] = info

gen2_prefix = ("20261219", "20261220")
spll = [
    i
    for i in dirs.values()
    if i["routing"] == "shortest_path" and i["spectrum"] == "least_loaded"
]
spll_gen1 = [i for i in spll if not i["stamp"].startswith(gen2_prefix)]
spll_gen2 = [i for i in spll if i["stamp"].startswith(gen2_prefix)]

print("=== INVENTORY ===")
print(f"total e003 dirs parsed: {len(dirs)}")
for arm in sorted(set((i["erl"], i["routing"], i["spectrum"]) for i in dirs.values())):
    sub = [i for i in dirs.values() if (i["erl"], i["routing"], i["spectrum"]) == arm]
    print(
        f"  {arm}: {len(sub)} dirs, sealed={sum(i['sealed'] for i in sub)}, "
        f"invalidated={sum(i['invalidated'] for i in sub)}"
    )
print(
    f"sp x ll gen-1: {len(spll_gen1)} (sealed {sum(i['sealed'] for i in spll_gen1)}, "
    f"unsealed {sum(not i['sealed'] for i in spll_gen1)})"
)
print(
    f"sp x ll gen-2: {len(spll_gen2)} (sealed {sum(i['sealed'] for i in spll_gen2)}, "
    f"unsealed {sum(not i['sealed'] for i in spll_gen2)})"
)

# ---------- task 2: invalidation rule ----------
print("\n=== TASK 2: invalidation rule ===")
inv_listed = set(invalidated)
inv_not_e003 = [n for n in inv_listed if not n.startswith("p10-e003-")]
inv_not_spll = [
    n
    for n in inv_listed
    if n in dirs
    and not (
        dirs[n]["routing"] == "shortest_path" and dirs[n]["spectrum"] == "least_loaded"
    )
]
inv_gen1_sealed = {
    n
    for n in inv_listed
    if n in dirs and dirs[n]["stamp"][:8] not in gen2_prefix and dirs[n]["sealed"]
}
gen1_sealed_all = {i["name"] for i in spll_gen1 if i["sealed"]}
print(f"invalidated-cells.txt entries: {len(inv_listed)}")
print(
    f"  non-e003 entries: {len(inv_not_e003)}; non-sp-ll entries: {len(inv_not_spll)}"
)
print(f"  listed & gen-1 & sealed: {len(inv_gen1_sealed)}")
print(f"  gen-1 sealed sp-ll dirs on disk: {len(gen1_sealed_all)}")
print(f"  listed == gen1-sealed set: {inv_listed == gen1_sealed_all}")
missing = gen1_sealed_all - inv_listed
extra = inv_listed - gen1_sealed_all
if missing:
    print(f"  sealed gen-1 NOT listed: {sorted(missing)}")
if extra:
    print(f"  listed but not gen-1 sealed: {sorted(extra)}")
unsealed_gen1 = [i["name"] for i in spll_gen1 if not i["sealed"]]
print(
    f"  unsealed gen-1 sp-ll (should NOT be listed): {unsealed_gen1} -> listed: {[n in inv_listed for n in unsealed_gen1]}"
)

# ---------- own selection: earliest valid per identity ----------
by_identity = defaultdict(list)
for i in dirs.values():
    if i["valid"]:
        by_identity[i["identity"]].append(i)
selection = {}
for ident, cands in by_identity.items():
    cands.sort(key=lambda i: i["stamp"])
    selection[ident] = cands[0]
print(f"\n=== SELECTION (earliest valid per cell identity) ===")
print(f"identities found: {len(selection)} (expect 150)")
dups = {k: len(v) for k, v in by_identity.items() if len(v) > 1}
print(f"identities with >1 valid dir (dedup exercised): {len(dups)}")
sel_spll = sorted(
    v["name"]
    for k, v in selection.items()
    if k[1] == 9.0 and k[2] == "shortest_path" and k[3] == "least_loaded"
)
print(
    f"selected sp-ll dirs: {len(sel_spll)}; all gen-2: {all(s.startswith(('20261219', '20261220')) for s in [n.split('-')[-1] for n in sel_spll])}"
)

# compare with e3-r2 artifacts
with open(os.path.join(E3R2, "blocking-breakdown.csv")) as f:
    bb = list(csv.DictReader(f))
bb_dirs_r2 = {r["run_dir"] for r in bb}
my_dirs = {v["name"] for v in selection.values()}
print(
    f"e3-r2 breakdown run_dirs: {len(bb_dirs_r2)}; my selection: {len(my_dirs)}; identical: {bb_dirs_r2 == my_dirs}"
)
if bb_dirs_r2 != my_dirs:
    print(f"  in r2 not mine: {sorted(bb_dirs_r2 - my_dirs)[:5]}")
    print(f"  in mine not r2: {sorted(my_dirs - bb_dirs_r2)[:5]}")

curves_r2 = json.load(open(os.path.join(E3R2, "blocking-curves.json")))
for gk, gv in curves_r2.items():
    ids = set(gv["run_ids"])
    mine = {
        v["name"]
        for v in selection.values()
        if (v["erl"], v["routing"], v["spectrum"])
        == (gv["offered_load_erlangs"], gv["routing_policy"], gv["spectrum_policy"])
    }
    if ids != mine:
        print(f"  curves {gk}: run_ids MISMATCH ({len(ids)} vs {len(mine)})")
    else:
        print(f"  curves {gk}: run_ids identical ({len(ids)} dirs)")

# ---------- task 1: recompute corrected arm from raw ----------
print("\n=== TASK 1: recompute A9|shortest_path|least_loaded from raw rows ===")
per_run = {}
rollup_rows_mine = []
for name in sel_spll:
    d = os.path.join(RUNS, name)
    cell = json.load(open(os.path.join(d, "raw/cell.json")))
    offered = float(cell["offered_load_erlangs"])
    n_meas_want = int(cell["measured_requests"])
    rows = list(csv.DictReader(open(os.path.join(d, "raw/outcomes.csv"))))
    meas = [r for r in rows if r["phase"] == "measured"]
    warm = [r for r in rows if r["phase"] == "warmup"]
    assert len(meas) == n_meas_want, f"{name}: measured {len(meas)} != {n_meas_want}"
    accepted = [r for r in meas if r["terminal_state"] == "ACTIVE"]
    blocked = [r for r in meas if r["terminal_state"] != "ACTIVE"]
    cats = defaultdict(int)
    for r in blocked:
        cats[r["category"]] += 1
    carried = (len(accepted) / len(meas)) * offered
    lat = sorted(float(r["duration_s"]) for r in accepted if r["duration_s"].strip())
    per_run[name] = dict(
        n_measured=len(meas),
        n_warmup=len(warm),
        accepted=len(accepted),
        blocked=len(blocked),
        cats=dict(cats),
        carried=carried,
        prob=len(blocked) / len(meas),
        offered=offered,
        lat_mean=sum(lat) / len(lat) if lat else None,
        lat_p50=percentile(lat, 0.5) if lat else None,
        lat_p95=percentile(lat, 0.95) if lat else None,
        lat_p99=percentile(lat, 0.99) if lat else None,
        lat_n=len(lat),
    )
    # rollup projection for comparison
    for r in rows:
        rollup_rows_mine.append((name, r))

pooled_n = sum(v["n_measured"] for v in per_run.values())
pooled_k = sum(v["blocked"] for v in per_run.values())
probs = [v["prob"] for v in per_run.values()]
mean = sum(probs) / len(probs)
sd = (
    (sum((p - mean) ** 2 for p in probs) / (len(probs) - 1)) ** 0.5
    if len(probs) > 1
    else 0.0
)
lo, hi = wilson(pooled_k, pooled_n)
carried_mean = sum(v["carried"] for v in per_run.values()) / len(per_run)
print(f"runs: {len(per_run)}; pooled blocked/total: {pooled_k}/{pooled_n}")
print(f"run-level mean/sd: {mean:.6f} / {sd:.6f}")
print(f"wilson pooled: [{lo:.15f}, {hi:.15f}]")
print(f"carried mean: {carried_mean:.6f} Erlangs (offered 9.0)")
lat_group = {
    k: sum(per_run[n][k] for n in per_run) / len(per_run)
    for k in ("lat_mean", "lat_p50", "lat_p95", "lat_p99")
}
print(
    f"latency group (mean of run means): mean={lat_group['lat_mean']:.7f} "
    f"p50={lat_group['lat_p50']:.7f} p95={lat_group['lat_p95']:.7f} p99={lat_group['lat_p99']:.7f}"
)

# ---------- compare vs e3-r2 artifacts ----------
print("\n=== COMPARISON vs analysis/e3-r2 ===")
# 1. blocking-breakdown.csv per-run rows
bb_by_dir = {r["run_dir"]: r for r in bb}
mism = 0
for name, v in per_run.items():
    r = bb_by_dir.get(name)
    if r is None:
        print(f"  MISSING in breakdown: {name}")
        mism += 1
        continue
    checks = [
        ("n_measured", int(r["n_measured"]), v["n_measured"]),
        ("accepted", int(r["accepted"]), v["accepted"]),
        ("qot", int(r["qot"]), v["cats"].get("qot", 0)),
        ("spectrum", int(r["spectrum"]), v["cats"].get("spectrum", 0)),
        ("no_route", int(r["no_route"]), v["cats"].get("no_route", 0)),
        (
            "provisioning_failure",
            int(r["provisioning_failure"]),
            v["cats"].get("provisioning_failure", 0),
        ),
        ("invalid", int(r["invalid"]), v["cats"].get("invalid", 0)),
        ("unknown", int(r["unknown"]), v["cats"].get("unknown", 0)),
        ("total_blocking", int(r["total_blocking"]), v["blocked"]),
        ("blocking_probability", float(r["blocking_probability"]), v["prob"]),
        ("carried_load_erlangs", float(r["carried_load_erlangs"]), v["carried"]),
        ("n_warmup_excluded", int(r["n_warmup_excluded"]), v["n_warmup"]),
        ("offered_erlangs", float(r["offered_erlangs"]), v["offered"]),
        ("seed", int(r["seed"]), dirs[name]["seed"]),
    ]
    for label, a, b in checks:
        if abs(a - b) > 1e-9:
            print(f"  MISMATCH {name} {label}: r2={a} mine={b}")
            mism += 1
print(f"breakdown rows compared: {len(per_run)}; mismatches: {mism}")

# 2. blocking-curves.json group
g = curves_r2["A9|shortest_path|least_loaded"]
bp = g["blocking_probability"]
cmps = [
    ("n_runs", g["n_runs"], len(per_run)),
    ("pooled_requests", bp["pooled_requests"], pooled_n),
    ("pooled_blocked", bp["pooled_blocked"], pooled_k),
    ("run_level_mean", bp["run_level_mean"], mean),
    ("run_level_sd", bp["run_level_sd"], sd),
    ("wilson_lo", bp["wilson_pooled"][0], lo),
    ("wilson_hi", bp["wilson_pooled"][1], hi),
    ("offered_load_erlangs", g["offered_load_erlangs"], 9.0),
    ("carried_mean", g["carried_load_erlangs_mean"], carried_mean),
]
for label, a, b in cmps:
    ok = abs(a - b) <= 1e-12 * max(1.0, abs(a), abs(b))
    print(f"  curves {label}: r2={a!r} mine={b!r} {'OK' if ok else '*** MISMATCH'}")

# 3. latency-percentiles.json
lat_json = json.load(open(os.path.join(E3R2, "latency-percentiles.json")))
lmis = 0
for name, v in per_run.items():
    pj = lat_json["per_run"].get(name)
    if pj is None:
        print(f"  MISSING latency per_run: {name}")
        lmis += 1
        continue
    for k_r2, k_mine in (
        ("mean", "lat_mean"),
        ("p50", "lat_p50"),
        ("p95", "lat_p95"),
        ("p99", "lat_p99"),
    ):
        a, b = pj[k_r2], v[k_mine]
        if a is None or b is None or abs(a - b) > 1e-9:
            print(f"  LAT MISMATCH {name} {k_r2}: r2={a} mine={b}")
            lmis += 1
    if pj["n"] != v["lat_n"]:
        print(f"  LAT N MISMATCH {name}: r2={pj['n']} mine={v['lat_n']}")
        lmis += 1
grp = lat_json["curve_groups"]["A9|shortest_path|least_loaded"]
for k_r2, k_mine in (
    ("mean", "lat_mean"),
    ("p50", "lat_p50"),
    ("p95", "lat_p95"),
    ("p99", "lat_p99"),
):
    a, b = grp[k_r2], lat_group[k_mine]
    ok = abs(a - b) <= 1e-9
    print(
        f"  latency group {k_r2}: r2={a!r} mine={b!r} {'OK' if ok else '*** MISMATCH'}"
    )
    if not ok:
        lmis += 1
print(f"latency mismatches: {lmis}")

# 4. request-results-rollup.csv: row counts + full field comparison for sp-ll dirs
with open(os.path.join(E3R2, "request-results-rollup.csv")) as f:
    rr = list(csv.DictReader(f))
rr_spll = [r for r in rr if r["run_dir"] in set(sel_spll)]
mine_spll = [(n, r) for n, r in rollup_rows_mine if n in set(sel_spll)]
print(
    f"rollup: total rows {len(rr)}; sp-ll rows r2={len(rr_spll)} mine={len(mine_spll)}"
)
rmis = 0
rr_by_key = {}
for r in rr_spll:
    rr_by_key[(r["run_dir"], r["request_id"], r["arrival_index"], r["phase"])] = r
for n, raw in mine_spll:
    key = (n, raw["request_id"], raw["arrival_index"], raw["phase"])
    r2 = rr_by_key.get(key)
    if r2 is None:
        print(f"  ROLLUP MISSING {key}")
        rmis += 1
        continue
    for col in (
        "terminal_state",
        "category",
        "reason",
        "route",
        "slot",
        "mode",
        "hold_s_enforced",
    ):
        a, b = (r2[col] or "").strip(), (raw[col] or "").strip()
        if a != b:
            print(f"  ROLLUP MISMATCH {key} {col}: r2={a!r} mine={b!r}")
            rmis += 1
    for col in ("q_margin_db", "osnr_db", "duration_s"):
        a, b = fnum(r2[col]), fnum(raw[col])
        if (a is None) != (b is None) or (a is not None and abs(a - b) > 1e-12):
            print(f"  ROLLUP MISMATCH {key} {col}: r2={r2[col]!r} mine={raw[col]!r}")
            rmis += 1
print(f"rollup row mismatches (sp-ll): {rmis}")

# ---------- task 2b: other four arms e3-r2 vs e3 ----------
print("\n=== TASK 2b: other arms e3-r2 vs analysis/e3 ===")
with open(os.path.join(E3, "blocking-breakdown.csv")) as f:
    bb_e3 = list(csv.DictReader(f))
e3_dirs = {r["run_dir"] for r in bb_e3}
r2_other = {
    r["run_dir"] for r in bb if "shortest-path-least-loaded" not in r["run_dir"]
}
e3_other = {
    r["run_dir"] for r in bb_e3 if "shortest-path-least-loaded" not in r["run_dir"]
}
print(
    f"e3 breakdown dirs: {len(e3_dirs)}; e3-r2 other-arm dirs: {len(r2_other)}; e3 other-arm dirs: {len(e3_other)}"
)
print(f"other-arm selection identical: {r2_other == e3_other}")
# row-level equality of the 120 shared dirs
bb_r2_other = {r["run_dir"]: r for r in bb if r["run_dir"] in e3_other}
bb_e3_other = {r["run_dir"]: r for r in bb_e3 if r["run_dir"] in e3_other}
rowmis = 0
for dn in sorted(e3_other):
    r2r, e3r = bb_r2_other.get(dn), bb_e3_other.get(dn)
    if r2r is None or e3r is None:
        print(f"  breakdown row missing for {dn}")
        rowmis += 1
        continue
    for col in e3r:
        if col in r2r and r2r[col] != e3r[col]:
            print(
                f"  BREAKDOWN ROW MISMATCH {dn} {col}: e3={e3r[col]!r} r2={r2r[col]!r}"
            )
            rowmis += 1
print(f"breakdown row mismatches (120 other dirs): {rowmis}")
curves_e3 = json.load(open(os.path.join(E3, "blocking-curves.json")))
cmis = 0
for gk in curves_e3:
    if gk == "A9|shortest_path|least_loaded":
        continue
    a, b = curves_e3[gk], curves_r2.get(gk)
    if b is None:
        print(f"  curves group missing in r2: {gk}")
        cmis += 1
        continue
    if json.dumps(a, sort_keys=True) != json.dumps(b, sort_keys=True):
        print(f"  CURVES MISMATCH {gk}")
        cmis += 1
print(f"curves groups (4 arms) identical: {cmis == 0} ({4 - cmis}/4)")
lat_e3 = json.load(open(os.path.join(E3, "latency-percentiles.json")))
lmis2 = 0
for gk in lat_e3["curve_groups"]:
    if gk == "A9|shortest_path|least_loaded":
        continue
    if json.dumps(lat_e3["curve_groups"][gk], sort_keys=True) != json.dumps(
        lat_json["curve_groups"].get(gk), sort_keys=True
    ):
        print(f"  LATENCY GROUP MISMATCH {gk}")
        lmis2 += 1
print(f"latency groups (4 arms) identical: {lmis2 == 0}")

print("\nDONE")
