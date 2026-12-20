#!/usr/bin/env python3
"""A7 TASK-A7-003 task 4 (rev4): read-only ledger re-check, gen-2 sp-ll.
ALL internal run ids per dir (union), per-dir eval counts, gen-1 control."""

import os, re, sqlite3
from collections import Counter

DB = "/workspaces/sdon_lab-wt/phase9-a6/runtime/orchestrator/orchestrator.db"
RUNS = "/workspaces/sdon_lab-wt/phase9-a6/evidence/runs"
RID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
con = sqlite3.connect("file:" + DB + "?mode=ro", uri=True)

gen2, gen1 = [], []
for d in sorted(os.listdir(RUNS)):
    if d.startswith("p10-e003-") and "shortest-path-least-loaded" in d:
        if d[-16:-8] in ("20261219", "20261220"):
            gen2.append(d)
        else:
            gen1.append(d)


def wire_prefix(dn, compact):
    return dn.replace("-shortest-path-least-loaded-", "-sp-ll-") if compact else dn


def audit(dirnames, compact, label):
    per_dir = {}
    for dn in dirnames:
        ids = [
            r[0]
            for r in con.execute(
                "SELECT DISTINCT run_id FROM requests WHERE request_id LIKE ?",
                (wire_prefix(dn, compact) + "-a%",),
            ).fetchall()
        ]
        per_dir[dn] = ids
    allids = sorted({i for ids in per_dir.values() for i in ids})
    ph = ",".join("?" * len(allids))
    rows = con.execute(
        "SELECT request_id, run_id, feasible, rejection_reasons_json, metrics_json"
        " FROM qot_evaluations WHERE run_id IN (" + ph + ")",
        allids,
    ).fetchall()
    rid2run = {r[0]: r[1] for r in rows}
    per_dir_evals = Counter()
    over = badrx = viol = feas = 0
    infeas = Counter()
    maxlen = 0
    for rid, runid, f, rej, met in rows:
        dn = next(
            (d for d in dirnames if rid.startswith(wire_prefix(d, compact) + "-a")),
            None,
        )
        if dn:
            per_dir_evals[dn] += 1
        maxlen = max(maxlen, len(rid))
        if len(rid) > 64:
            over += 1
        if not RID_RE.match(rid):
            badrx += 1
        if "contract" in ((rej or "") + (met or "")).lower():
            viol += 1
        if f:
            feas += 1
        else:
            infeas[(rid, (rej or "")[:80])] += 1
    print("\n[" + label + "]")
    print(
        "   dirs="
        + str(len(dirnames))
        + " internal-ids="
        + str(len(allids))
        + " (per dir: min="
        + str(min(len(v) for v in per_dir.values()))
        + " max="
        + str(max(len(v) for v in per_dir.values()))
        + ")"
    )
    print(
        "   evals="
        + str(len(rows))
        + " feasible="
        + str(feas)
        + " infeasible="
        + str(sum(infeas.values()))
        + " over-cap="
        + str(over)
        + " regex-bad="
        + str(badrx)
        + " contract-viol="
        + str(viol)
        + " max-id-len="
        + str(maxlen)
    )
    zero = [d for d in dirnames if per_dir_evals.get(d, 0) == 0]
    print("   dirs with 0 evals:", zero if zero else "none")
    if infeas:
        print("   infeasible detail:")
        for (rid, rej), n in infeas.items():
            print("     x" + str(n) + " " + rid + " | " + rej)
    cnts = sorted(per_dir_evals.values())
    print(
        "   evals/dir distribution: min="
        + str(cnts[0])
        + " max="
        + str(cnts[-1])
        + " distinct="
        + str(sorted(set(cnts)))
    )
    return len(rows), feas, viol


t2 = audit(gen2, True, "gen-2 sp-ll (35 dirs)")
t1 = audit(gen1, False, "gen-1 sp-ll CONTROL (expect 35,139 evals, all over-cap)")

# sealed-only gen-2 subtotal (33 dirs)
sealed2 = [d for d in gen2 if os.path.exists(os.path.join(RUNS, d, ".sealed"))]
print("\ngen-2 sealed dirs:", len(sealed2))

# gen-2 reservations/services (request_id keyed)
prefs = [wire_prefix(d, True) for d in gen2]
res = sum(
    con.execute(
        "SELECT COUNT(*) FROM reservations WHERE request_id LIKE ?", (p + "-a%",)
    ).fetchone()[0]
    for p in prefs
)
svc = sum(
    con.execute(
        "SELECT COUNT(*) FROM services WHERE request_id LIKE ?", (p + "-a%",)
    ).fetchone()[0]
    for p in prefs
)
req = sum(
    con.execute(
        "SELECT COUNT(*) FROM requests WHERE request_id LIKE ?", (p + "-a%",)
    ).fetchone()[0]
    for p in prefs
)
print("gen-2 requests:", req, "reservations:", res, "services:", svc)
print("failed_resources: no request_id column (fault tracking) — N/A for this check")

# request-state audit for gen-2: any non-ACTIVE/RELEASED terminal states?
states = Counter()
for p in prefs:
    for st, n in con.execute(
        "SELECT state, COUNT(*) FROM requests WHERE request_id LIKE ? GROUP BY state",
        (p + "-a%",),
    ).fetchall():
        states[st] += n
print("gen-2 request states:", dict(states))
con.close()
print("DONE")
