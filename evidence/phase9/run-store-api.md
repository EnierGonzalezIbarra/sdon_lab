# Run-store API — the evidence run-directory subsystem (Phase 10 handoff)

Task: TASK-A6-002 (Phase 9, gate G9). Owner: A6. This is the API summary the
Phase 10 campaign builds on; full contract lives in the module docstrings
(`observability/run_store.py`, `observability/DATA_DICTIONARY.md` §4) and is
proven by the pilot run `evidence/runs/p9-pilot-*`.

## The one-paragraph version

One run = one immutable directory `evidence/runs/<run_id>/` with the plan
§9.1 layout. `RunStore.create(run_id)` starts it (fails on duplicate ids —
run ids are unique; a failed re-run gets its OWN id, Phase 8 runs 1-5
precedent). Collection writes go through the store (`write`, `write_json`,
`copy_into`, `record_command`). `finalize(status, manifest, failure_reason)`
sanitizes (credentials redacted, findings recorded without values), merges
the manifest, writes `SHA256SUMS` (sha256sum -c compatible), verifies, and
seals (`.sealed` marker). After the seal EVERY write raises
`RunSealedError`; `open()` refuses; `open_readonly()` works. FAILED runs keep
everything collected plus an explicit `failure_reason`. Reanalysis of a
completed run uses `observability/analysis/reanalyze.py` from the run
directory ALONE (gate G9): checksums verified first, then `derived/`
artifacts + provenance sidecars (script hash + raw input checksums) are
written; `--derive-to DIR` is sealed-dir safe.

## API surface (observability/run_store.py)

| Call | Behavior |
|---|---|
| `RunStore.create(run_id, root="evidence/runs", operator=..., start_utc=...)` | New run dir + skeleton + README (status RUNNING). `RunStoreError` if the id exists or is invalid (`[A-Za-z0-9][A-Za-z0-9._-]*`, no `..`). |
| `RunStore.open(run_id, root=...)` | Existing UNSEALED dir for writing. `RunSealedError` if sealed. |
| `RunStore.open_readonly(run_id, root=...)` | Sealed-safe handle; all writes raise. |
| `rs.write(relpath, str|bytes)` / `rs.write_json(relpath, obj)` | Collection writes (sealed/read-only guarded; path-escape guarded). |
| `rs.copy_into(relpath, src)` | Copy an existing file (raw material) into the run. |
| `rs.record_command(seq, name, argv, rc, stdout="", stderr="")` | Verbatim command transcript → `logs/commands/NN-name.transcript`. |
| `rs.write_manifest(manifest)` | manifest.yaml via `yamlmini` (stdlib-only subset, sorted keys, deterministic). |
| `rs.finalize(status="PASSED", manifest=None, failure_reason=None, sanitize_scan=True)` | Seal: sanitize scan → sanitize-report.json → manifest merge (run.status/start/end/failure_reason; honors a pre-set `end_utc` so the manifest stays byte-identical when written pre-derivation) → SHA256SUMS → verify → `.sealed`. FAILED without `failure_reason` raises. Returns the sanitize report. |
| `rs.verify()` / `RunStore.verify_dir(d)` | Recompute + compare SHA256SUMS. Excludes SHA256SUMS + `.sealed` themselves. Returns `(ok, mismatches)`. |
| `rs.compute_sums()` | The `(sha256, relpath)` list finalize writes. |
| module: `sha256_file`, `sha256_bytes`, `_now_utc` | Helpers (stdlib only). |
| CLI: `python3 observability/run_store.py --selfcheck` | 13-check lifecycle/immutability/FAILED/sanitize battery (no lab). |

## Sanitization (observability/sanitize.py)

`scan_dir(root, redact=True)` / `scan_file(path, redact=...)` / `scan_text`;
CLI `--check` (READ-ONLY, exit 1 on findings) / `--redact` (in place). Five
named patterns (authorization-header, curl-basic-auth, secret-field,
bearer-token, url-userinfo) → `<REDACTED:CREDENTIAL>`; findings record
pattern+file+line, NEVER values; binary files skipped (decode-guarded).
Policy is STRICT: no credential material in any captured artifact, including
the documented-public ONOS default. Already-redacted markers are never
re-reported (re-scan idempotent — tested).

## Canonical events (observability/normalize.py + canonical_event.schema.json)

Lossless normalizers for the three event stores + probe results:
`norm_orchestrator_events`, `norm_adapter_events`, `norm_measurement_record`,
`norm_probe_result`, `merge_canonical` (deterministic order). Field mapping
+ `trace_id` join chain: `DATA_DICTIONARY.md` §3.5-§3.6. Emitters are never
modified. Honest nulls where a source lacks a value (adapter rows carry no
monotonic clock → `monotonic_ns: null`).

## Manifest (observability/manifest.py)

`build_manifest(repo_root, facts)` — every field derived LIVE at collection
time (§9.2): git, host, software versions, image digests, file hashes
(topology/equipment/spectrum/config/fault instance), GNPy identity (worker
/health), ONOS version+apps (auth never written), emulator pins, orchestrator
run_manifests ledger row + algorithm config, fault citation, probe cadence
(A0-ratified ruling), deviations/failed_checks/excluded_data. `facts` = the
pilot-supplied run identity + counts (the only non-derivable inputs).
Traffic model fields are explicit nulls until Phase 10 (reserved, never
fabricated).

## Reanalysis (observability/analysis/reanalyze.py)

```
reanalyze.py RUN_DIR                  # derive into RUN_DIR/derived (pre-seal)
reanalyze.py RUN_DIR --derive-to DIR  # sealed-dir safe
reanalyze.py RUN_DIR --verify-only    # checksums only
```
Exit non-zero on checksum failure (refuses suspect data). Outputs:
`request-results.csv` + `run-summary.json` + `*.provenance.json` sidecars
(script path+sha256; every raw input filename+sha256).

## What Phase 10 needs (campaign integration)

1. **Run ids**: one per campaign run; pattern free (`[A-Za-z0-9._-]+`).
   Suggested: `<experiment>-<UTC stamp>` (pilot precedent `p9-pilot-<stamp>`).
2. **Lifecycle per run**: `create` → collect (environment/inputs/snapshots/
   logs/commands + raw/ stores) → `build_manifest(repo, facts)` → write
   manifest → `reanalyze.py RUN_DIR` (fills derived/) → `report.md` →
   `finalize(status, manifest, failure_reason)`. Status PASSED/FAILED is the
   run's honest verdict; FAILED keeps everything + the reason.
3. **Traffic fields to fill** (currently null placeholders): `traffic.
   generation_model`, `arrival_process`, `holding_time_distribution`,
   `demand_size_distribution`, `offered_load` (Erlangs definition declared in
   DATA_DICTIONARY.md §2.1), plus the workload declaration file
   `inputs/traffic-workload.yaml`. Blocking categories + denominator + path
   stretch definitions: DATA_DICTIONARY.md §2.2-§2.3 (Phase 10 protocol fixes
   the exact counting rule before first use).
4. **Canonical events**: extend `normalize.py` with any NEW store Phase 10
   introduces (keep the losslessness table + tests.sh battery green); the
   schema's `component` enum may need a new member (A0 schema approval).
   `t_provision_completed` is OPTIONAL in the measurement schema — populate
   it when the control-plane completion point is known (window-gating caveat:
   DATA_DICTIONARY.md §3.3).
5. **Prometheus seam**: the export machinery exists (pilot: `raw/metrics/`);
   Phase 10 wires scrape targets + declares the metric set (DATA_DICTIONARY
   .md §3.9). Until then exports are honestly empty — do not fabricate.
6. **Immutability is absolute**: never write into a sealed dir (use
   `--derive-to`); a corrected re-run is a NEW run id, never an edit.
7. **Tests**: `./observability/tests.sh` (Phase 9 offline suite) +
   `./experiments/tests.sh` (Phase 8 backward-compat) must stay green; both
   are stdlib-only, no lab.
