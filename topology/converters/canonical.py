"""Canonical topology loader + validator (schema_version 1) — TASK-A2-001.

Implements every plan §3.4 validation class. Error strings are prefixed with the
rule class so the negative-test matrix can assert the class that fired:

  duplicate_id | dangling_endpoint | invalid_port_map |
  asymmetric_directional_link | unsupported_spectrum | amplifier_placement |
  invalid_units_ranges | missing_provenance | unrepresentable_target_name
  (+ extra classes: unsupported_schema_version, invalid_transceiver_config,
   invalid_traffic)

Baseline constants below are cited from the pinned GNPy 3.0.1 example data
(topology/provenance-baseline.json -> evidence/spikes/gnpy-v3/inputs/SHA256SUMS.txt)
and the A4 model set (models/gnpy/eqpt_config_spike.json, sha256 df18f400...).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import yaml

SCHEMA_VERSION = 1

# Identifier rule for all target adapters (mn switch names, GNPy uids, ONOS ids).
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")

# --- pinned baseline constants (citations in topology/provenance-baseline.json) ---
GNPY_REVISION = (
    "GNPy v3.0.1 (tag v3.0.1, commit fd32bf544310ac76172224bf2c2054a7d4e6d87a)"
)
FIBER_TYPES = {"SSMF", "NZDF", "LOF"}  # pinned eqpt_config.json Fiber type_varieties
EDFA_GAIN_RANGES_DB = {  # pinned eqpt_config.json Edfa gain_min/gain_flatmax (dB)
    "std_medium_gain": (15.0, 26.0),
    "std_low_gain": (8.0, 16.0),
}
# Pinned baseline SSMF fiber physics (eqpt_config.json Fiber.SSMF), SI units GNPy uses.
BASELINE_SSMF = {
    "dispersion_s_per_m2": 1.67e-05,  # = 16.7 ps/(nm·km)
    "effective_area_m2": 8.3e-11,
    "pmd_coef": 1.265e-15,
}
ALLOWED_SOURCE_TYPES = {"gnpy_example", "datasheet", "standard", "paper", "synthetic"}
MAX_LENGTH_KM = 1000.0
MAX_LOSS_DB_PER_KM = 10.0

# Every physical parameter that MUST carry a §3.3 provenance record (scope, parameter).
REQUIRED_PROVENANCE = [
    ("all", "topology.structure"),
    ("all links", "fiber.length_km"),
    ("all links", "fiber.loss_db_per_km"),
    ("all links", "fiber.fiber_type"),
    ("all links", "fiber.dispersion_ps_nm_km"),
    ("all links", "fiber.dispersion_slope_ps_nm2_km"),
    ("all links", "fiber.effective_area_m2"),
    ("all links", "fiber.pmd_coef"),
    ("all links", "fiber.connector_loss_db"),
    ("all links", "amplifier.edfa_variety"),
    ("all links", "amplifier.gain_db"),
    ("all links", "amplifier.gain_range_db"),
    ("all links", "amplifier.noise_figure_db"),
    ("all links", "amplifier.operating_band"),
    ("all", "roadm_model.insertion_loss_db"),
    ("all", "roadm_model.equalization"),
    ("all", "spectrum.band_range_hz"),
    ("all", "spectrum.slot_width_hz"),
    ("all", "spectrum.channel_spacing_hz"),
    ("all", "spectrum.start_frequency_hz"),
    ("all", "spectrum.slot_count"),
    ("all", "spectrum.baud_rate_hz"),
    ("all", "spectrum.roll_off"),
    ("all", "spectrum.slots_per_lightpath"),
    ("all", "spectrum.guard_band_policy"),
    ("all terminals", "terminals.tx_power_dbm"),
    ("all transceivers", "transceivers.equipment_profile"),
    ("all transceivers", "transceivers.supported_modes"),
    ("all traffic", "traffic.service_rates_bps"),
]


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def load_topology(path: str | Path) -> dict:
    """Load a canonical topology YAML file (must be a mapping)."""
    with open(path, "r", encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    if not isinstance(doc, dict):
        raise ValueError(f"{path}: canonical topology file must be a YAML mapping")
    return doc


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check_id(errors: list, cls: str, where: str, value: Any) -> None:
    if not isinstance(value, str) or not ID_RE.match(value):
        errors.append(
            f"unrepresentable_target_name: {where} id {value!r} does not match "
            f"{ID_RE.pattern} (unrepresentable as mn/GNPy/ONOS identifiers)"
        )


def _check_positive_num(
    errors: list,
    where: str,
    field: str,
    value: Any,
    lo: float,
    hi: float,
    inclusive_hi: bool = True,
) -> None:
    if not _is_num(value):
        errors.append(
            f"invalid_units_ranges: {where}.{field} must be a number, got {value!r}"
        )
        return
    ok = (lo < value <= hi) if inclusive_hi else (lo < value < hi)
    if not ok:
        errors.append(
            f"invalid_units_ranges: {where}.{field}={value} outside ({lo}, {hi}{']' if inclusive_hi else ')'}"
        )


def validate_topology(doc: dict) -> list[str]:
    """Validate a canonical topology document. Returns a list of prefixed errors
    (empty list == valid). ALL rule classes are checked; nothing short-circuits."""
    errors: list[str] = []

    # ---- identity / schema version --------------------------------------
    sv = doc.get("schema_version")
    if sv != SCHEMA_VERSION:
        errors.append(
            f"unsupported_schema_version: schema_version={sv!r}, this validator supports {SCHEMA_VERSION}"
        )
    _check_id(errors, "identity", "topology", doc.get("topology_id"))
    for k in ("kind", "description"):
        if not isinstance(doc.get(k), str) or not doc.get(k):
            errors.append(
                f"invalid_units_ranges: missing/empty required string field {k!r}"
            )

    nodes = doc.get("nodes") or []
    terminals = doc.get("terminals") or []
    links = doc.get("links") or []
    for name, lst in (("nodes", nodes), ("terminals", terminals), ("links", links)):
        if not isinstance(lst, list):
            errors.append(f"invalid_units_ranges: {name} must be a list")
            return errors

    node_ids = [n.get("id") for n in nodes]
    link_ids = [l.get("id") for l in links]
    terminal_ids = [t.get("id") for t in terminals]
    trx_ids: list[str] = []
    amp_ids: list[str] = []
    for t in terminals:
        for tr in t.get("transceivers") or []:
            trx_ids.append(tr.get("id"))
    for l in links:
        amp = l.get("amplifier")
        if isinstance(amp, dict):
            amp_ids.append(amp.get("id"))

    # ---- rule 1: duplicate IDs -------------------------------------------
    for label, ids in (
        ("node", node_ids),
        ("link", link_ids),
        ("terminal", terminal_ids),
        ("transceiver", trx_ids),
        ("amplifier", amp_ids),
    ):
        seen = set()
        for i in ids:
            if i in seen:
                errors.append(f"duplicate_id: duplicate {label} id {i!r}")
            seen.add(i)

    # ---- rule 9 (part 1): representable names -----------------------------
    for i in node_ids:
        _check_id(errors, "name", "node", i)
    for i in link_ids:
        _check_id(errors, "name", "link", i)
    for i in terminal_ids:
        _check_id(errors, "name", "terminal", i)
    for i in trx_ids:
        _check_id(errors, "name", "transceiver", i)
    for i in amp_ids:
        _check_id(errors, "name", "amplifier", i)

    node_by_id = {n.get("id"): n for n in nodes if isinstance(n, dict)}
    link_by_id = {l.get("id"): l for l in links if isinstance(l, dict)}
    terminal_by_id = {t.get("id"): t for t in terminals if isinstance(t, dict)}

    # ---- nodes: type + port maps ------------------------------------------
    for n in nodes:
        nid = n.get("id")
        if n.get("type") != "roadm":
            errors.append(
                f"invalid_units_ranges: node {nid!r} type={n.get('type')!r}; schema v1 supports 'roadm' only"
            )
        ports = n.get("ports") or {}
        declared: dict[int, str] = {}
        for entry in ports.get("degrees") or []:
            lid, p = entry.get("link"), entry.get("port")
            if lid not in link_by_id:
                errors.append(
                    f"dangling_endpoint: node {nid!r} degree references unknown link {lid!r}"
                )
            if not isinstance(p, int) or isinstance(p, bool) or p <= 0:
                errors.append(
                    f"invalid_port_map: node {nid!r} degree port for {lid!r} must be a positive integer, got {p!r}"
                )
                continue
            if p in declared:
                errors.append(
                    f"invalid_port_map: node {nid!r} port {p} declared twice (degree {lid!r} vs {declared[p]})"
                )
            declared[p] = f"degree {lid!r}"
        for entry in ports.get("add_drop") or []:
            tid, p = entry.get("terminal"), entry.get("port")
            if tid not in terminal_by_id:
                errors.append(
                    f"dangling_endpoint: node {nid!r} add_drop references unknown terminal {tid!r}"
                )
            if not isinstance(p, int) or isinstance(p, bool) or p <= 0:
                errors.append(
                    f"invalid_port_map: node {nid!r} add_drop port for {tid!r} must be a positive integer, got {p!r}"
                )
                continue
            if p in declared:
                errors.append(
                    f"invalid_port_map: node {nid!r} port {p} declared twice (add_drop {tid!r} vs {declared[p]})"
                )
            declared[p] = f"add_drop {tid!r}"

    # ---- terminals ----------------------------------------------------------
    for t in terminals:
        tid = t.get("id")
        if t.get("node") not in node_by_id:
            errors.append(
                f"dangling_endpoint: terminal {tid!r} references unknown node {t.get('node')!r}"
            )
        wp = t.get("wdm_port")
        if not isinstance(wp, int) or isinstance(wp, bool) or wp <= 0:
            errors.append(
                f"invalid_port_map: terminal {tid!r} wdm_port must be a positive integer, got {wp!r}"
            )
        trxs = t.get("transceivers") or []
        if not trxs:
            errors.append(
                f"invalid_transceiver_config: terminal {tid!r} has no transceivers (plan §3.1 requires ≥1 per site)"
            )
        for tr in trxs:
            rid = tr.get("id")
            prof = tr.get("equipment_profile")
            if not isinstance(prof, str) or not prof:
                errors.append(
                    f"invalid_transceiver_config: transceiver {rid!r} missing equipment_profile"
                )
            modes = tr.get("supported_modes") or []
            if not isinstance(modes, list) or not modes:
                errors.append(
                    f"invalid_transceiver_config: transceiver {rid!r} missing supported_modes"
                )
            elif tr.get("default_mode") not in modes:
                errors.append(
                    f"invalid_transceiver_config: transceiver {rid!r} default_mode {tr.get('default_mode')!r} not in supported_modes {modes}"
                )
            _check_positive_num(
                errors,
                f"transceiver {rid!r}",
                "tx_power_dbm",
                tr.get("tx_power_dbm"),
                -50.0,
                30.0,
            )

    # ---- links: endpoints, directionality, fiber, amplifier ------------------
    for l in links:
        lid = l.get("id")
        eps = l.get("endpoints") or []
        if len(eps) != 2:
            errors.append(
                f"dangling_endpoint: link {lid!r} must have exactly 2 endpoints, got {len(eps)}"
            )
            continue
        ep_nodes = []
        for ep in eps:
            node, p = ep.get("node"), ep.get("port")
            ep_nodes.append(node)
            if node not in node_by_id:
                errors.append(
                    f"dangling_endpoint: link {lid!r} endpoint node {node!r} is not declared"
                )
                continue
            if not isinstance(p, int) or isinstance(p, bool) or p <= 0:
                errors.append(
                    f"invalid_port_map: link {lid!r} endpoint port on {node!r} must be a positive integer, got {p!r}"
                )
                continue
            # cross-consistency: the node's degree map must declare this link at this port
            found = None
            for entry in (node_by_id[node].get("ports") or {}).get("degrees") or []:
                if entry.get("link") == lid:
                    found = entry.get("port")
            if found is None:
                errors.append(
                    f"invalid_port_map: link {lid!r} endpoint {node!r}:{p} not declared in node {node!r} degree map"
                )
            elif found != p:
                errors.append(
                    f"invalid_port_map: link {lid!r} endpoint {node!r}:{p} disagrees with node degree map port {found}"
                )
        if len(set(ep_nodes)) != 2:
            errors.append(
                f"dangling_endpoint: link {lid!r} endpoints must be two distinct nodes, got {ep_nodes}"
            )

        if l.get("directionality") != "bidirectional":
            errors.append(
                f"asymmetric_directional_link: link {lid!r} directionality={l.get('directionality')!r}; "
                "schema v1 requires 'bidirectional' (a unidirectional link needs a paired reverse link, not supported in v1)"
            )

        # fiber units/ranges
        fib = l.get("fiber") or {}
        where = f"link {lid!r} fiber"
        if fib.get("fiber_type") not in FIBER_TYPES:
            errors.append(
                f"invalid_units_ranges: {where}.fiber_type={fib.get('fiber_type')!r} not in pinned baseline varieties {sorted(FIBER_TYPES)}"
            )
        _check_positive_num(
            errors, where, "length_km", fib.get("length_km"), 0.0, MAX_LENGTH_KM
        )
        _check_positive_num(
            errors,
            where,
            "loss_db_per_km",
            fib.get("loss_db_per_km"),
            0.0,
            MAX_LOSS_DB_PER_KM,
        )
        _check_positive_num(
            errors,
            where,
            "dispersion_ps_nm_km",
            fib.get("dispersion_ps_nm_km"),
            0.0,
            1000.0,
        )
        slope = fib.get("dispersion_slope_ps_nm2_km")
        if not _is_num(slope) or slope < 0:
            errors.append(
                f"invalid_units_ranges: {where}.dispersion_slope_ps_nm2_km must be a number >= 0, got {slope!r}"
            )
        _check_positive_num(
            errors, where, "effective_area_m2", fib.get("effective_area_m2"), 0.0, 1e-08
        )
        _check_positive_num(errors, where, "pmd_coef", fib.get("pmd_coef"), 0.0, 1e-10)
        for cf in ("connector_loss_in_db", "connector_loss_out_db"):
            v = fib.get(cf)
            if not _is_num(v) or v < 0:
                errors.append(
                    f"invalid_units_ranges: {where}.{cf} must be a number >= 0, got {v!r}"
                )
        # GNPy target passes per-element fiber physics; canonical values must equal
        # the cited baseline variety (a different value would need a custom eqpt variety).
        if fib.get("fiber_type") == "SSMF":
            if (
                _is_num(fib.get("dispersion_ps_nm_km"))
                and abs(
                    fib["dispersion_ps_nm_km"] * 1e-6
                    - BASELINE_SSMF["dispersion_s_per_m2"]
                )
                > 1e-12
            ):
                errors.append(
                    f"invalid_units_ranges: {where}.dispersion_ps_nm_km={fib.get('dispersion_ps_nm_km')} does not match pinned baseline SSMF (16.7 ps/(nm·km)); schema v1 GNPy target emits only baseline-variety physics"
                )
            if (
                _is_num(fib.get("effective_area_m2"))
                and abs(fib["effective_area_m2"] - BASELINE_SSMF["effective_area_m2"])
                > 1e-15
            ):
                errors.append(
                    f"invalid_units_ranges: {where}.effective_area_m2={fib.get('effective_area_m2')} does not match pinned baseline SSMF (8.3e-11)"
                )
            if (
                _is_num(fib.get("pmd_coef"))
                and abs(fib["pmd_coef"] - BASELINE_SSMF["pmd_coef"]) > 1e-19
            ):
                errors.append(
                    f"invalid_units_ranges: {where}.pmd_coef={fib.get('pmd_coef')} does not match pinned baseline SSMF (1.265e-15)"
                )

        # amplifier placement
        amp = l.get("amplifier")
        awhere = f"link {lid!r} amplifier"
        if not isinstance(amp, dict):
            errors.append(
                f"amplifier_placement: {awhere} missing (exactly one amplifier per link is required)"
            )
            continue
        if amp.get("type") != "edfa":
            errors.append(
                f"amplifier_placement: {awhere}.type={amp.get('type')!r}; schema v1 supports 'edfa' only"
            )
        variety = amp.get("edfa_variety")
        if variety not in EDFA_GAIN_RANGES_DB:
            errors.append(
                f"amplifier_placement: {awhere}.edfa_variety={variety!r} not a pinned baseline allowed_for_design variety {sorted(EDFA_GAIN_RANGES_DB)}"
            )
        else:
            lo, hi = EDFA_GAIN_RANGES_DB[variety]
            rng = amp.get("gain_range_db")
            if not (
                isinstance(rng, list)
                and len(rng) == 2
                and abs(rng[0] - lo) < 1e-9
                and abs(rng[1] - hi) < 1e-9
            ):
                errors.append(
                    f"amplifier_placement: {awhere}.gain_range_db={rng!r} disagrees with pinned baseline {variety} range [{lo}, {hi}] dB"
                )
            g = amp.get("gain_db")
            if not _is_num(g) or not (lo <= g <= hi):
                errors.append(
                    f"amplifier_placement: {awhere}.gain_db={g!r} outside {variety} range [{lo}, {hi}] dB"
                )
            # declared design rule: gain == span loss
            if (
                _is_num(g)
                and _is_num(fib.get("length_km"))
                and _is_num(fib.get("loss_db_per_km"))
            ):
                expected = fib["length_km"] * fib["loss_db_per_km"]
                if abs(g - expected) > 1e-6:
                    errors.append(
                        f"amplifier_placement: {awhere}.gain_db={g} violates the declared design rule gain_db == length_km * loss_db_per_km (expected {expected})"
                    )
        if amp.get("operating_band") != "C":
            errors.append(
                f"amplifier_placement: {awhere}.operating_band={amp.get('operating_band')!r}; schema v1 supports 'C' only"
            )

    # ---- roadm_model -------------------------------------------------------
    rm = doc.get("roadm_model") or {}
    il = rm.get("insertion_loss_db")
    if not _is_num(il) or il < 0:
        errors.append(
            f"invalid_units_ranges: roadm_model.insertion_loss_db must be a number >= 0, got {il!r}"
        )
    if rm.get("equalization") not in ("none", "fixed", "adaptive"):
        errors.append(
            f"invalid_units_ranges: roadm_model.equalization={rm.get('equalization')!r} not in ('none','fixed','adaptive')"
        )

    # ---- spectrum -----------------------------------------------------------
    sp = doc.get("spectrum") or {}
    if sp.get("grid") != "fixed":
        errors.append(
            f"unsupported_spectrum: spectrum.grid={sp.get('grid')!r}; schema v1 supports 'fixed' only (flex-grid deferred, plan §3.1)"
        )
    if sp.get("band") != "C":
        errors.append(
            f"unsupported_spectrum: spectrum.band={sp.get('band')!r}; schema v1 supports 'C' only"
        )
    band = sp.get("band_range_hz")
    sw, cs = sp.get("slot_width_hz"), sp.get("channel_spacing_hz")
    n_slots, f0 = sp.get("slot_count"), sp.get("start_frequency_hz")
    f_last = sp.get("last_frequency_hz")
    baud, ro = sp.get("baud_rate_hz"), sp.get("roll_off")
    spl = sp.get("slots_per_lightpath")
    if not (
        isinstance(band, list)
        and len(band) == 2
        and all(_is_num(x) and x > 0 for x in band)
    ):
        errors.append(
            f"unsupported_spectrum: spectrum.band_range_hz must be [f_min, f_max] positive numbers, got {band!r}"
        )
    else:
        f_min, f_max = band
        for label, v in (
            ("slot_width_hz", sw),
            ("channel_spacing_hz", cs),
            ("start_frequency_hz", f0),
            ("last_frequency_hz", f_last),
            ("baud_rate_hz", baud),
        ):
            if not _is_num(v) or v <= 0:
                errors.append(
                    f"unsupported_spectrum: spectrum.{label} must be a positive number, got {v!r}"
                )
        if _is_num(sw) and _is_num(cs) and sw != cs:
            errors.append(
                f"unsupported_spectrum: slot_width_hz ({sw}) != channel_spacing_hz ({cs}); fixed grid requires equality"
            )
        if all(
            _is_num(x) for x in (f_min, f_max, sw, cs, f0, f_last, baud)
        ) and isinstance(n_slots, int):
            for label, v in (("start_frequency_hz", f0), ("last_frequency_hz", f_last)):
                if not (f_min <= v <= f_max):
                    errors.append(
                        f"unsupported_spectrum: spectrum.{label}={v} outside declared band [{f_min}, {f_max}]"
                    )
            if n_slots < 1:
                errors.append(
                    f"unsupported_spectrum: slot_count={n_slots} must be >= 1"
                )
            else:
                expected_last = f0 + (n_slots - 1) * cs
                if abs(f_last - expected_last) > 1e-6:
                    errors.append(
                        f"unsupported_spectrum: last_frequency_hz={f_last} != start + (slot_count-1)*spacing = {expected_last}"
                    )
                if f0 + (n_slots - 1) * cs > f_max:
                    errors.append(
                        f"unsupported_spectrum: grid of {n_slots} slots exceeds band_range_hz upper edge"
                    )
        if not _is_num(ro) or not (0.0 <= ro < 1.0):
            errors.append(
                f"unsupported_spectrum: spectrum.roll_off={ro!r} outside [0, 1)"
            )
        if spl != 1:
            errors.append(
                f"unsupported_spectrum: slots_per_lightpath={spl!r}; schema v1 allows 1 only (single slot per lightpath, plan §3.1)"
            )
        if _is_num(baud) and _is_num(ro) and _is_num(sw):
            occupied = baud * (1.0 + ro)
            if occupied > sw:
                errors.append(
                    f"unsupported_spectrum: occupied bandwidth baud*(1+roll_off)={occupied} Hz exceeds slot_width_hz={sw}"
                )
    if (
        not isinstance(sp.get("guard_band_policy"), str)
        or not sp.get("guard_band_policy", "").strip()
    ):
        errors.append(
            "unsupported_spectrum: spectrum.guard_band_policy must be declared (non-empty string)"
        )

    # ---- traffic -------------------------------------------------------------
    tr = doc.get("traffic") or {}
    eps = tr.get("endpoints") or []
    if not eps:
        errors.append(
            "invalid_traffic: traffic.endpoints must list ≥1 transceiver endpoint"
        )
    for e in eps:
        if e not in trx_ids:
            errors.append(
                f"dangling_endpoint: traffic endpoint {e!r} is not a declared transceiver"
            )
    rates = tr.get("service_rates_bps") or {}
    all_modes = {
        m
        for t in terminals
        for trX in (t.get("transceivers") or [])
        for m in (trX.get("supported_modes") or [])
    }
    if not rates:
        errors.append(
            "invalid_traffic: traffic.service_rates_bps must map mode -> bit/s"
        )
    for mode, rate in rates.items():
        if not _is_num(rate) or rate <= 0:
            errors.append(
                f"invalid_units_ranges: traffic.service_rates_bps[{mode!r}] must be a positive number, got {rate!r}"
            )
        if mode not in all_modes:
            errors.append(
                f"invalid_traffic: service rate declared for mode {mode!r} which no transceiver supports"
            )

    # ---- provenance (§3.3) ----------------------------------------------------
    prov = doc.get("provenance") or {}
    base = prov.get("baseline") or {}
    if not base.get("gnpy_revision") or not base.get("hash_manifest"):
        errors.append(
            "missing_provenance: provenance.baseline must cite gnpy_revision + hash_manifest"
        )
    records = prov.get("records")
    if not isinstance(records, list) or not records:
        errors.append("missing_provenance: provenance.records must be a non-empty list")
        records = []
    have = set()
    for rec in records:
        if not isinstance(rec, dict):
            errors.append("missing_provenance: provenance record must be a mapping")
            continue
        for field in (
            "parameter",
            "scope",
            "value",
            "unit",
            "source_type",
            "uncertainty",
        ):
            if field not in rec or rec[field] in (None, ""):
                errors.append(
                    f"missing_provenance: record {rec.get('parameter', '?')!r} missing required field {field!r}"
                )
        st = rec.get("source_type")
        if st not in ALLOWED_SOURCE_TYPES:
            errors.append(
                f"missing_provenance: record {rec.get('parameter', '?')!r} source_type={st!r} not in {sorted(ALLOWED_SOURCE_TYPES)}"
            )
        elif st != "synthetic":
            # §3.3: source_url REQUIRED_IF_EXTERNAL, source_revision REQUIRED_IF_RELEVANT
            for field in ("source_url", "source_revision"):
                if field not in rec or rec[field] in (None, ""):
                    errors.append(
                        f"missing_provenance: external-source record {rec.get('parameter', '?')!r} missing {field}"
                    )
        key = (rec.get("scope"), rec.get("parameter"))
        if key in have:
            errors.append(f"missing_provenance: duplicate provenance record for {key}")
        have.add(key)
    for key in REQUIRED_PROVENANCE:
        if key not in have:
            errors.append(
                f"missing_provenance: no provenance record for required parameter scope={key[0]!r} parameter={key[1]!r}"
            )

    return errors


def validate_file(path: str | Path) -> list[str]:
    return validate_topology(load_topology(path))
