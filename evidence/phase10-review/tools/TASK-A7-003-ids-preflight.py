#!/usr/bin/env python3
"""A7 TASK-A7-003 task 3: id-fix spot checks (own tooling)."""

import csv, os, re, sys

REPO = "/workspaces/sdon_lab-wt/phase10-a7"
sys.path.insert(0, os.path.join(REPO, "experiments", "campaign"))
sys.path.insert(0, REPO)

import run_campaign as rc  # noqa: E402
from qot.contract import REQUEST_ID_PATTERN  # noqa: E402

print("REQUEST_ID_PATTERN =", REQUEST_ID_PATTERN)

# --- 1. synthetic 66-char gen-1-case id MUST fail pre-flight ---
gen1_run = "p10-e003-s1001-a9-shortest-path-least-loaded-20261217T142308Z"
bad = gen1_run + "-a000"
assert len(bad) == 66, len(bad)
try:
    rc.preflight_request_ids([bad], "A7-synthetic-66")
    print("FAIL: preflight ACCEPTED the 66-char id")
except rc.CampaignError as e:
    print(f"OK: preflight rejected 66-char id: {str(e)[:110]}...")

# checked_request_id path (E0/E1/E2/E4 builders) with an over-long run id
try:
    rc.checked_request_id(gen1_run, "svc", "A7-synthetic")
    print("FAIL: checked_request_id ACCEPTED 61+4=65-char id")
except rc.CampaignError:
    print("OK: checked_request_id rejected 61-char run id + '-svc' (65 chars)")

# --- 2. e3_request_id: all four arms, lengths + regex ---
stamp = "20261219T191001Z"
arms = [
    (
        "a6",
        "qot_aware_k",
        "first_fit",
        gen1_run.replace(
            "a9-shortest-path-least-loaded", "a6-qot-aware-k-first-fit"
        ).replace("20261217T142308Z", stamp),
    ),
    (
        "a9",
        "qot_aware_k",
        "first_fit",
        f"p10-e003-s1001-a9-qot-aware-k-first-fit-{stamp}",
    ),
    (
        "a9",
        "qot_aware_k",
        "least_loaded",
        f"p10-e003-s1001-a9-qot-aware-k-least-loaded-{stamp}",
    ),
    (
        "a9",
        "shortest_path",
        "first_fit",
        f"p10-e003-s1001-a9-shortest-path-first-fit-{stamp}",
    ),
    (
        "a9",
        "shortest_path",
        "least_loaded",
        f"p10-e003-s1001-a9-shortest-path-least-loaded-{stamp}",
    ),
]
maxlen = 0
for _, routing, spectrum, run_id in arms:
    rid = rc.e3_request_id(run_id, routing, spectrum, 29)  # worst suffix -a029
    ok = bool(re.match(REQUEST_ID_PATTERN, rid)) and len(rid) <= 64
    maxlen = max(maxlen, len(rid))
    print(f"  {routing}|{spectrum}: id len={len(rid)} regex_ok={ok} :: {rid}")
print(f"longest generated E3 id: {maxlen} chars; margin to 64 cap: {64 - maxlen}")
# unknown arm + slug-missing guards
try:
    rc.e3_request_id(gen1_run, "bogus", "least_loaded", 0)
    print("FAIL: unknown arm accepted")
except rc.CampaignError:
    print("OK: unknown arm rejected")
try:
    rc.e3_request_id(
        "p10-e003-s1001-a9-qot-aware-k-first-fit-20261219T191001Z",
        "shortest_path",
        "least_loaded",
        0,
    )
    print("FAIL: missing arm slug accepted")
except rc.CampaignError:
    print("OK: run id without arm slug rejected")

# --- 3. boundary: 64 ok, 65 fails ---
rc.preflight_request_ids(["a" * 64], "A7-boundary")
print("OK: 64-char id accepted")
try:
    rc.preflight_request_ids(["a" * 65], "A7-boundary")
    print("FAIL: 65-char id accepted")
except rc.CampaignError:
    print("OK: 65-char id rejected")

# --- 4. REAL ids from all 30 selected gen-2 sp-ll dirs + sample other-arm dirs ---
RUNS = "/workspaces/sdon_lab-wt/phase9-a6/evidence/runs"
sel_spll = [
    "p10-e003-s1001-a9-shortest-path-least-loaded-20261219T191001Z",
    "p10-e003-s1015-a9-shortest-path-least-loaded-20261220T001927Z",
    "p10-e003-s1030-a9-shortest-path-least-loaded-20261220T010726Z",
]
total = bad_n = 0
lens = set()
for d in sorted(os.listdir(RUNS)):
    if not d.startswith("p10-e003-"):
        continue
    is_spll_gen2 = "shortest-path-least-loaded" in d and d[-16:-8] in (
        "20261219",
        "20261220",
    )
    # sample: all gen-2 sp-ll dirs + one dir per other arm (first seed)
    other_arm_sample = any(
        d.startswith(p)
        for p in (
            "p10-e003-s1001-a6-qot-aware-k-first-fit-",
            "p10-e003-s1001-a9-qot-aware-k-first-fit-",
            "p10-e003-s1001-a9-qot-aware-k-least-loaded-",
            "p10-e003-s1001-a9-shortest-path-first-fit-",
        )
    )
    if not (is_spll_gen2 or other_arm_sample):
        continue
    p = os.path.join(RUNS, d, "raw/outcomes.csv")
    if not os.path.exists(p):
        continue
    for row in csv.DictReader(open(p)):
        total += 1
        lens.add(len(row["request_id"]))
        if (
            not re.match(REQUEST_ID_PATTERN, row["request_id"])
            or len(row["request_id"]) > 64
        ):
            bad_n += 1
            if bad_n <= 3:
                print(f"  BAD ID: {row['request_id']} ({len(row['request_id'])})")
print(
    f"real-id audit: {total} ids across gen-2 sp-ll (all 30) + 4 other-arm dirs; bad={bad_n}; lengths seen={sorted(lens)}"
)
print("DONE")
