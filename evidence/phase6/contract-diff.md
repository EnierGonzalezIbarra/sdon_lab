# contract-diff.md — plan §6.3 request/response vs TASK-A4-002 implementation

Reconciliation of the implemented QoT contract (`qot/contract.py`,
`QOT_REQUEST_SCHEMA` / `QOT_RESULT_SCHEMA`) against the plan §6.3 example.
Deviations are recorded here and in `ADR-002-amendment-1.md` (docs/ is
read-only for this task; A0 merges the amendment).

## Request fields (plan §6.3 example → implementation)

| plan field | implemented | reconciliation |
|---|---|---|
| `schema_version` | accepted, validated when present (must be `1`) | **optional**, not required — allows version-less internal callers; documented deviation D1 |
| `request_id` | required, `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$` | pattern added: the id is used as a raw-result file name when `--results-dir` is set; path-hostile ids rejected (D2) |
| `topology_id` | required; cross-checked against the loaded topology's `network_name` (`diamond-v1`) | exact |
| `topology_sha256` | required; must equal sha256 of the loaded topology artifact | exact + enforced (stale-worker guard: mismatch → 400/QoTInputError, never a silently stale evaluation) |
| `active_services_snapshot_sha256` | required; worker recomputes `sha256(canonical(active_spectrum))` and rejects mismatch | semantics defined in D3 (canonical serialisation below); requires the `active_spectrum` extension to be verifiable |
| `source` / `destination` | required, non-empty strings | exact. **Exact element uids required** (plan example uses shorthand `"R1"`; real uids are `"trx R1"`, `"roadm R1"`, …) — D4 |
| `candidate_path` | required, list ≥ 2 of non-empty strings (STRICT-resolved by GNPy) | exact (uid caveat as D4) |
| `spectrum.center_frequency_hz` / `slot_width_hz` | required, numbers > 0 | exact. Worker does NOT enforce the fixture grid (191.35–191.70 THz, 8 × 50 GHz); grid-compliant allocation is the admission layer's job (A5) — D5 |
| `transceiver_mode` | required, `"<trx_type>/<trx_mode>"` (e.g. `sdon-lab-trx/QPSK-32GBd`) | **deviation D6**: plan example is flat `"QPSK-32GBd"`; GNPy modes are unique only within a transceiver type, so the type is carried explicitly. Response `mode` echoes the same string |
| `directionality` | required, `"unidirectional"` \| `"bidirectional"` | exact values; bidirectional semantics = D7 |

### Extensions beyond the plan example (documented, additive)

| field | purpose |
|---|---|
| `active_spectrum` (list) | the active-service snapshot CONTENT; the declared `active_services_snapshot_sha256` is verified against its canonical re-serialisation (plan §6.4 dynamic state). Each entry: `frequency_hz`, optional `slot_width_hz`/`tx_power_dbm`, `transceiver{trx_type, trx_mode}` |
| `tx_power_dbm` (number) | candidate transmit power; defaults to the SI reference (`tx_power_dbm` of the equipment model) |

### D3 — `active_services_snapshot_sha256` canonical semantics (defined here)

`sha256` over: services sorted by `frequency_hz`; each service's
`frequency_hz` / `slot_width_hz` / `tx_power_dbm` coerced to float (int/float
spellings of the same value hash identically); serialised with
`json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=True)`,
UTF-8 encoded. Empty snapshot = the JSON text `[]`
(sha256 `4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945`).
Hash is order-independent (verified in-suite). Callers must not add volatile
fields to snapshot entries.

### D7 — directionality aggregation policy

`transmission_simulation` propagates ONE direction only (GNPy 3.0.1), so
`bidirectional` is implemented as TWO real evaluations (forward = candidate_path
as given; reverse = reversed candidate_path with source/destination swapped)
and conservative aggregation over the two GNPy results:
`feasible = AND`; each metric present only if BOTH directions produced it,
then worst case (min osnr_db/gsnr_db/q_margin_db/received_power_dbm,
max pre_fec_ber); `rejection_reasons` = union. Nothing is synthesised;
per-direction detail (paths, per-carrier spectrum) is in the raw result file.

## Response fields

Unchanged from the TASK-A4-001 spike, which already matches the plan §6.3
response example exactly: `schema_version, request_id, candidate_path, mode,
feasible, osnr_db, gsnr_db, pre_fec_ber, q_margin_db, received_power_dbm,
rejection_reasons, gnpy_version, model_sha256, raw_result_file`.

- Nulls are semantic: "GNPy did not produce this metric for this mode" —
  never "unknown measurement". The worker never synthesises or infers metrics.
- Units/metric definitions are documented in `qot/contract.py` module
  docstring (osnr_db = ASE-limited OSNR in signal bandwidth; gsnr_db =
  ASE+NLI; pre_fec_ber = recomputed via the pinned BER model function,
  null for OSNR-only modes; q_margin_db = Q(ber) − Q(BER-threshold),
  detailed modes only; received_power_dbm = destination rx channel power).
- `gnpy_version` pattern `X.Y.Z` (plan example shows `"3.0"`; actual pin is
  `"3.0.1"` — the example value was illustrative).
- `raw_result_file` populated only when the service runs with `--results-dir`;
  otherwise null (plan permits: "populated only when …").
- Validated against the project schema before every HTTP response
  (`validate_result`; schema exported at `qot/qot_result_schema.json`).

## Rejection vocabulary (project-defined, ADR-002)

`NO_FEASIBILITY_MARGIN`, `Q_MARGIN_NEGATIVE`, `RX_POWER_OUT_OF_RANGE`,
`MODE_NOT_FEASIBLE`, `ACTIVE_CARRIER_INFEASIBLE`, `RECEIVER_MODEL_UNDEFINED`
(non-finite margins e.g. NaN from receiver SNR outside BER-model validity —
never reported as a number, never a fabricated BER).

## Contradictions / decisions needed for A0

1. **Fixture `supported_modes` vs production model set.**
   `topology/reference-diamond.yaml` declares
   `[QPSK-32GBd, QPSK-32GBd-RX, QPSK-32GBd-RX-HS, QAM16-32GBd]` — no
   QAM16-RX variant. TASK-A4-002 adds `QAM16-32GBd-RX` (SYNTHETIC) to satisfy
   the §6.2 two-modulation-modes-with-receiver requirement. Fixture update is
   A0-gated (topology/ is read-only here).
2. **Plan §6.3 example frequency 193.1 THz lies outside the fixture grid**
   (191.35–191.70 THz, 8 × 50 GHz). Templates in
   `models/gnpy/service_templates.json` use the fixture grid (191.35 THz).
   The contract stays frequency-generic; the example frequency was illustrative.
3. **ADR-002 amendment** (D1–D7 above + stale-state guard + HTTP surface) must
   be merged into `docs/decisions/ADR-002-gnpy-integration.md` by A0; the text
   is prepared in `ADR-002-amendment-1.md`.
