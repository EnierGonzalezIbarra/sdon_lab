#!/usr/bin/env bash
# observability/tests.sh — TASK-A6-002 Phase 9 ONE-COMMAND test suite
# (plan §9.1-§9.5 subsystem; brief step 11: one command, non-zero on
# failure). Stdlib-only; NO LAB REQUIRED — everything runs offline against
# synthetic data (the lab runs are the evidence runs: the pilot, documented
# in evidence/phase9/COMMANDS.md).
#
# Usage:  ./observability/tests.sh          (exit 0 = all pass)
set -u
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3}
fail=0

echo "== 1/5 Phase 8 backward-compat: experiments/tests.sh (validator pos+neg, harness, probe)"
./experiments/tests.sh || fail=1

echo
echo "== 2/5 run-store self-check (lifecycle, immutability, FAILED recording, yamlmini, sanitize-in-finalize)"
$PY observability/run_store.py --selfcheck || fail=1

echo
echo "== 3/5 sanitization CLI battery (synthetic secrets MUST be caught + redacted)"
$PY - <<'EOF' || fail=1
import json, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, "observability")
SECRET1 = "SYNTH-PASS-9f3a"
SECRET2 = "SYNTH-TOKEN-7742"
B64 = "Zm9vOmJhcjo" + SECRET1  # basic-auth payload containing the secret

with tempfile.TemporaryDirectory() as td:
    d = Path(td)
    (d / "trace.txt").write_text(
        f"$ curl -u onos:{SECRET1} http://127.0.0.1:8181/onos/v1/applications\n"
        f'{{"token": "{SECRET2}"}}\n'
        f"Authorization: Basic {B64}==\n"
        "http://admin:hunter2@127.0.0.1:8181/x\n")
    (d / "clean.txt").write_text("no secrets here — just gOSNR 26.799 dB\n")

    rc = subprocess.run([sys.executable, "observability/sanitize.py", "--check", str(d)],
                        capture_output=True, text=True).returncode
    assert rc == 1, f"--check must FAIL on synthetic secrets (rc={rc})"

    rc = subprocess.run([sys.executable, "observability/sanitize.py", "--redact", str(d)],
                        capture_output=True, text=True)
    assert rc.returncode == 0, f"--redact must succeed (rc={rc.returncode})"
    report = json.loads(rc.stdout)
    assert report["files_redacted"] >= 1, report
    text = (d / "trace.txt").read_text()
    for leak in (SECRET1, SECRET2, B64, "hunter2"):
        assert leak not in text, f"LEAK: {leak} survived redaction"
    assert "<REDACTED:CREDENTIAL>" in text
    # the report itself must carry NO secret values
    assert SECRET1 not in rc.stdout and SECRET2 not in rc.stdout

    rc = subprocess.run([sys.executable, "observability/sanitize.py", "--check", str(d)],
                        capture_output=True, text=True).returncode
    assert rc == 0, f"re-check after redaction must PASS (rc={rc})"

    # clean directory untouched
    with tempfile.TemporaryDirectory() as td2:
        c = Path(td2)
        (c / "a.txt").write_text("gOSNR 26.79895683611416 dB\n")
        rc = subprocess.run([sys.executable, "observability/sanitize.py", "--check", str(c)],
                            capture_output=True, text=True).returncode
        assert rc == 0, f"clean dir must pass (rc={rc})"
        assert (c / "a.txt").read_text() == "gOSNR 26.79895683611416 dB\n"
print("ok   sanitize CLI: synthetic secrets caught, redacted, report clean; clean dirs untouched")
EOF

echo
echo "== 4/5 normalizers: lossless mapping + canonical-schema validation (synthetic sources)"
$PY - <<'EOF' || fail=1
import json, sys
sys.path.insert(0, "observability")
import normalize
from validate_schemas import validate, load

canon = load("observability/canonical_event.schema.json")

# -- orchestrator: every source field must land (top-level or details)
row = {"id": 7, "run_id": "run-x", "request_id": "req-x",
       "previous_state": "RESERVED", "new_state": "PROVISIONED",
       "reason": "verified", "utc_timestamp": "2026-12-17T00:00:00Z",
       "monotonic_timestamp": 123.456789012, "correlation_id": "cid-x"}
out = normalize.norm_orchestrator_events([row], "run-x", "topo-sha")[0]
errs = validate(out, canon, canon)
assert not errs, errs
assert out["monotonic_ns"] == 123456789012, out["monotonic_ns"]
assert out["trace_id"] == "req-x" and out["event"] == "PROVISIONED"
d = out["details"]
assert d["source_row_id"] == 7 and d["previous_state"] == "RESERVED"
assert d["reason"] == "verified" and d["correlation_id"] == "cid-x"

# -- adapter: cid rows trace; "-" rows null-trace + proximity-join marker;
#    monotonic_ns honest null (adapter has no monotonic clock)
arow = {"ts_utc": "2026-12-17T00:00:01Z", "correlation_id": "req-x",
        "event": "PATH_PROVISIONED", "state": "PROVISIONED", "reason": "ok"}
arow2 = {"ts_utc": "2026-12-17T00:00:02Z", "correlation_id": "-",
         "event": "FAULT_SET", "state": "FAULT_SB_DOWN", "reason": "test"}
o1, o2 = normalize.norm_adapter_events([arow, arow2], "run-x", "topo-sha")
for o, src in ((o1, arow), (o2, arow2)):
    errs = validate(o, canon, canon)
    assert not errs, errs
    assert o["monotonic_ns"] is None
    assert o["details"]["reason"] == src["reason"]
assert o1["trace_id"] == "req-x" and not o1["details"]["fault_window_join"]
assert o2["trace_id"] is None and o2["details"]["fault_window_join"]

# -- measurement record: one row per populated timestamp + summary row;
#    the p9 sample (WITH t_provision_completed) and the phase8 sample
#    (WITHOUT) must both normalize (backward-compat at the normalizer too)
for sample in ("experiments/samples/F-P8-001.measurement.json",
               "experiments/samples/F-P8-001.measurement.p9.json"):
    rec = json.load(open(sample))
    rows = normalize.norm_measurement_record(rec, "run-x", "topo-sha")
    for r in rows:
        errs = validate(r, canon, canon)
        assert not errs, (sample, errs)
    populated = [k for k, v in rec["timestamps"].items() if v]
    events = {r["event"] for r in rows}
    for k in populated:
        assert f"measurement.{k}" in events, (sample, k, events)
    assert "measurement_record" in events
    summary = [r for r in rows if r["event"] == "measurement_record"][0]
    assert summary["details"]["derived"] == rec["derived"]

# -- probe result -> one row, measurements in details
pres = {"definition": "probe-icmp-echo-v1",
        "measurements": {"service_up_at_start": True, "lost_probes": 7,
                         "total_probes": 400, "interruption_duration_ms": 714.0,
                         "first_loss_utc": "2026-12-17T00:00:03Z",
                         "recovery_utc": "2026-12-17T00:00:04Z",
                         "recovery_mono_ns": 555},
        "params": {"count": 400}}
prow = normalize.norm_probe_result(pres, "run-x", "req-x", "topo-sha")[0]
errs = validate(prow, canon, canon)
assert not errs, errs
assert prow["details"]["measurements"]["interruption_duration_ms"] == 714.0

# -- merge order deterministic
merged = normalize.merge_canonical([[o1], [out], [prow], [o2]])
assert merged == normalize.merge_canonical([[prow], [o2], [out], [o1]])
print("ok   normalizers: lossless (all 3 sources + probe), canonical-valid, deterministic merge")
EOF

echo
echo "== 5/5 reanalysis smoke: synthetic run dir -> verify + derive (run-dir-alone contract)"
$PY - <<'EOF' || fail=1
import json, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, "observability")
from run_store import RunStore

with tempfile.TemporaryDirectory() as td:
    root = Path(td) / "runs"
    rs = RunStore.create("smoke-run", root=root, operator="selfcheck")
    rs.write("raw/canonical-events.jsonl", json.dumps({
        "schema_version": 1, "timestamp_utc": "2026-12-17T00:00:00Z",
        "monotonic_ns": 1000, "run_id": "run-x", "request_id": "req-x",
        "trace_id": "req-x", "component": "orchestrator", "event": "PROVISIONED",
        "state": "PROVISIONED", "topology_sha256": None, "details": {}}) + "\n")
    rs.copy_into("raw/measurement.json",
                 "experiments/samples/F-P8-001.measurement.p9.json")
    rs.write("raw/traffic-probes.csv",
             "seq,t_mono_ns,t_utc,ok,rtt_ms\n1,1001,2026-12-17T00:00:01Z,True,0.4\n")
    rs.write("report.md", "# smoke\n")
    rs.finalize(status="PASSED", manifest={
        "run": {"run_id": "smoke-run", "experiment_id": "smoke"},
        "deviations": ["synthetic smoke run"]})

    run_dir = root / "smoke-run"
    rc = subprocess.run([sys.executable, "observability/analysis/reanalyze.py",
                         str(run_dir), "--verify-only"],
                        capture_output=True, text=True)
    assert rc.returncode == 0, rc.stdout + rc.stderr

    out = Path(td) / "reanalysis-out"
    rc = subprocess.run([sys.executable, "observability/analysis/reanalyze.py",
                         str(run_dir), "--derive-to", str(out)],
                        capture_output=True, text=True)
    assert rc.returncode == 0, rc.stdout + rc.stderr
    csvp = out / "request-results.csv"
    sp = out / "run-summary.json"
    assert csvp.exists() and sp.exists(), "derived artifacts missing"
    text = csvp.read_text()
    assert "req-x" in text, text
    summary = json.loads(sp.read_text())
    assert summary["checksum_verification"]["ok"] is True
    rids = {r["request_id"] for r in summary["requests"]}
    assert "req-x" in rids, rids  # canonical-only request row derived
    # the measurement record binds to ITS correlation request_id (the sample's)
    bound = [r for r in summary["requests"]
             if r.get("service_interruption_duration_ms") == 714.0]
    assert bound and bound[0]["fault_id"] == "F-P8-001", bound
    # provenance sidecars record script hash + input checksums (§9.4)
    prov = json.loads((out / "run-summary.json.provenance.json").read_text())
    assert prov["generated_by"]["script_sha256"]
    assert any(i["file"] == "raw/measurement.json" and i["sha256"] for i in prov["inputs"])
    # tampered run dir -> reanalysis REFUSES (checksums first)
    (run_dir / "raw" / "traffic-probes.csv").write_text("tampered\n")
    rc = subprocess.run([sys.executable, "observability/analysis/reanalyze.py",
                         str(run_dir), "--verify-only"],
                        capture_output=True, text=True)
    assert rc.returncode != 0, "reanalysis must refuse a tampered run dir"
    # PRE-SEAL derivation (the pilot's ordering): no SHA256SUMS yet — nothing
    # to verify against; derivation MUST work (finalize() seals after and
    # checksums derived/ too). Regression: the hard checksum gate once
    # refused pre-seal derivation (pilot iteration 2 root cause).
    rs_pre = RunStore.create("pre-seal-run", root=root, operator="selfcheck")
    rs_pre.write("raw/canonical-events.jsonl", json.dumps({
        "schema_version": 1, "timestamp_utc": "2026-12-17T00:00:00Z",
        "monotonic_ns": 1000, "run_id": "run-y", "request_id": "req-y",
        "trace_id": "req-y", "component": "orchestrator", "event": "PROVISIONED",
        "state": "PROVISIONED", "topology_sha256": None, "details": {}}) + "\n")
    out_pre = Path(td) / "pre-seal-out"
    rc = subprocess.run([sys.executable, "observability/analysis/reanalyze.py",
                         str(root / "pre-seal-run"), "--derive-to", str(out_pre)],
                        capture_output=True, text=True)
    assert rc.returncode == 0, rc.stdout + rc.stderr
    assert "NOT SEALED" in rc.stdout, rc.stdout
    pre = json.loads((out_pre / "run-summary.json").read_text())
    assert pre["checksum_verification"]["state"] == "pre_seal"
    assert pre["checksum_verification"]["ok"] is None
    assert {r["request_id"] for r in pre["requests"]} == {"req-y"}
print("ok   reanalysis: verify+derive sealed; tamper refused; pre-seal derives; provenance complete")
EOF

echo
if [ "$fail" -eq 0 ]; then
  echo "PHASE9 TESTS: PASS"
else
  echo "PHASE9 TESTS: FAIL"
fi
exit $fail
