#!/usr/bin/env python3
"""test_campaign.py — Phase 10 campaign unit tests (TASK-A6-004).

Pure stdlib; tmpdir fixtures only; NO lab, NO docker, NO network, NO
evidence/runs/ writes. Coverage (the brief's test contract):

  1. workload.py        — same-seed determinism, sampler counts, Erlang
                          math, the fixed blocking counting rule (invariants)
  2. make_variant_model — variant artifacts on the REAL canonical fixture
                          (determinism, both-direction cut semantics,
                          declared rejections)
  3. analysis/*.py      — every analysis script on synthetic fixtures +
                          byte-identical reanalysis (A7 sealed-dir-alone
                          reproduction at unit level)
  4. validate_catalog   — positive + negative schema checks
  5. run_campaign       — pure helpers only (run ids, outcome rows, traffic
                          facts, seed patching, E4 timeline mapping)

Run: python3 -m unittest discover -s experiments/campaign/tests -v
(wired into experiments/tests.sh step 5)
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAMPAIGN = HERE.parent
ANALYSIS = CAMPAIGN / "analysis"
REPO = CAMPAIGN.parents[1]
for _p in (str(CAMPAIGN), str(ANALYSIS), str(REPO), str(REPO / "observability")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import yamlmini  # noqa: E402

import e0_repeatability  # noqa: E402
import e1_sweep  # noqa: E402
import e1_sweep_executor  # noqa: E402
import e2_modes  # noqa: E402
import e3_blocking  # noqa: E402
import e4_restoration  # noqa: E402
import e6_crossmodel  # noqa: E402
import make_variant_model as mvm  # noqa: E402
import run_campaign as rc  # noqa: E402
import validate_catalog  # noqa: E402
import workload  # noqa: E402
from common import sha256_file, write_csv, write_json  # noqa: E402
from run_store import _valid_run_id  # noqa: E402


def _dump(obj) -> str:
    return json.dumps(obj, sort_keys=True, indent=1) + "\n"


# --------------------------------------------------------------------------- #
# 1. Workload model                                                            #
# --------------------------------------------------------------------------- #


class TestWorkload(unittest.TestCase):
    def test_same_seed_determinism(self):
        a = workload.generate_workload(1001, 6.0)
        b = workload.generate_workload(1001, 6.0)
        self.assertEqual(a["scheduled_s"], b["scheduled_s"])
        self.assertEqual(a["hold_s"], b["hold_s"])
        # byte-level via the declared generation payload
        self.assertEqual(_dump(a), _dump(b))

    def test_different_seed_different_sequence(self):
        a = workload.generate_workload(1001, 6.0)
        c = workload.generate_workload(1002, 6.0)
        self.assertNotEqual(a["scheduled_s"], c["scheduled_s"])

    def test_sampler_counts(self):
        wl = workload.generate_workload(1001, 6.0)
        self.assertEqual(wl["n_arrivals"], workload.WARMUP_ARRIVALS + 50)
        self.assertEqual(wl["warmup_arrivals"], 20)
        self.assertEqual(wl["measured_requests"], 50)
        self.assertEqual(len(wl["scheduled_s"]), wl["n_arrivals"])
        self.assertEqual(len(wl["hold_s"]), wl["n_arrivals"])
        # explicit n_total override
        wl2 = workload.generate_workload(1001, 6.0, n_total=30)
        self.assertEqual(wl2["n_arrivals"], 30)
        self.assertEqual(wl2["measured_requests"], 10)  # 30 - 20 warmup
        # paired-seed mechanism (common random numbers): same seed -> the
        # SAME underlying exponential draws; the schedule scales as 1/lambda
        # across levels, holdings are level-independent (mean fixed)
        p6 = workload.generate_workload(1001, 6.0)
        p9 = workload.generate_workload(1001, 9.0)
        scale = p9["lambda_per_s"] / p6["lambda_per_s"]  # = 0.6/0.4 = 1.5
        for a, b in zip(p6["scheduled_s"], p9["scheduled_s"]):
            self.assertAlmostEqual(a, b * scale, places=9)
        self.assertEqual(p6["hold_s"], p9["hold_s"])
        # but lambda differs with the level
        self.assertNotEqual(p6["lambda_per_s"], p9["lambda_per_s"])

    def test_erlang_math(self):
        self.assertAlmostEqual(workload.erlangs_to_lambda(6.0), 0.4, places=12)
        self.assertAlmostEqual(workload.erlangs_to_lambda(9.0), 0.6, places=12)
        # A = lambda * E[hold] roundtrip
        self.assertAlmostEqual(
            workload.erlangs_to_lambda(9.0) * workload.HOLD_MEAN_S, 9.0, places=12
        )
        with self.assertRaises(ValueError):
            workload.erlangs_to_lambda(0.0)

    def test_holdings_integral_truncated(self):
        wl = workload.generate_workload(7, 6.0, n_total=2000)
        self.assertTrue(all(isinstance(h, int) for h in wl["hold_s"]))
        self.assertGreaterEqual(min(wl["hold_s"]), workload.MIN_HOLD_TIME_S)
        mean_h = sum(wl["hold_s"]) / len(wl["hold_s"])
        self.assertAlmostEqual(mean_h, workload.HOLD_MEAN_S, delta=1.0)

    def test_schedule_monotone(self):
        sched = workload.generate_workload(1001, 6.0)["scheduled_s"]
        self.assertTrue(all(x < y for x, y in zip(sched, sched[1:])))

    def test_fixed_blocking_rule(self):
        # mutually exclusive categories; sum invariant; unknown preserved
        outcomes = [
            {"terminal_state": s}
            for s in (
                ["ACTIVE"] * 10
                + ["BLOCKED_QOT"] * 3
                + ["BLOCKED_SPECTRUM"] * 2
                + ["BLOCKED_NO_ROUTE"] * 1
                + ["PROVISION_FAILED"] * 1
                + ["BLOCKED_INVALID"] * 1
                + ["WEIRD_STATE"]
            )
        ]
        s = workload.summarize(outcomes)
        self.assertEqual(sum(s["counts"].values()), 19)
        self.assertEqual(s["total_blocking"], 8)  # 3+2+1+1+1
        self.assertEqual(s["counts"]["unknown"], 1)  # never folded away
        self.assertAlmostEqual(s["blocking_probability"], 8 / 19)
        # carried load = admitted_fraction * offered (DD §2.1)
        self.assertAlmostEqual(
            workload.carried_load_erlangs(outcomes, 6.0), (10 / 19) * 6.0
        )

    def test_classify_vocabulary(self):
        for state, cat in workload.CATEGORY_BY_STATE.items():
            self.assertEqual(workload.classify(state), cat)
        self.assertEqual(workload.classify("SOMETHING_NEW"), "unknown")

    def test_wilson_and_percentiles(self):
        lo, hi = workload.wilson_interval(6, 10)
        self.assertTrue(0 <= lo < hi <= 1)
        self.assertLessEqual(lo, 0.6)
        self.assertLessEqual(0.6, hi)
        pc = workload.percentiles([1.0, 2.0, 3.0, 4.0])
        self.assertAlmostEqual(pc["p50"], 2.5)
        self.assertAlmostEqual(pc["mean"], 2.5)
        self.assertEqual(pc["n"], 4)


# --------------------------------------------------------------------------- #
# 2. Variant model artifacts                                                   #
# --------------------------------------------------------------------------- #


class TestVariantModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._td = tempfile.TemporaryDirectory()
        cls.td = Path(cls._td.name)
        cls.rec4 = mvm.make_variant(
            mvm.CANONICAL_GNPY, cls.td / "v4", loss_coef_delta_db=4.0
        )
        cls.canon = json.loads(mvm.CANONICAL_GNPY.read_text())
        cls.var = json.loads((cls.td / "v4" / "network.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls._td.cleanup()

    def test_two_direction_fibers_mutated(self):
        # cut semantics: BOTH direction fibers of the span carry the delta
        self.assertEqual(len(self.rec4["changes"]), 2)
        for c in self.rec4["changes"]:
            self.assertIn("L-R2-R4", c["element"])
            self.assertEqual(c["field"], "loss_coef")
            # total-delta declaration: +4 dB over the 80 km span = +0.05/km
            self.assertAlmostEqual(c["after"], c["before"] + 4.0 / 80.0, places=9)
            self.assertEqual(c["declared_total_db"], 4.0)

    def test_only_target_span_differs(self):
        diff = [
            a["uid"]
            for a, b in zip(self.canon["elements"], self.var["elements"])
            if a != b
        ]
        self.assertEqual(len(diff), 2)
        self.assertTrue(all("L-R2-R4" in u for u in diff))
        self.assertEqual(self.canon["connections"], self.var["connections"])

    def test_deterministic_bytes(self):
        rec2 = mvm.make_variant(
            mvm.CANONICAL_GNPY, self.td / "v4-again", loss_coef_delta_db=4.0
        )
        self.assertEqual(rec2["variant"]["sha256"], self.rec4["variant"]["sha256"])
        # delta record hashes BOTH fixtures (provenance pair)
        self.assertTrue(self.rec4["canonical"]["sha256"])
        self.assertTrue(self.rec4["variant"]["sha256"])

    def test_zero_delta_is_control(self):
        rec0 = mvm.make_variant(mvm.CANONICAL_GNPY, self.td / "v0")
        self.assertEqual(rec0["changes"], [])
        v0 = json.loads((self.td / "v0" / "network.json").read_text())
        self.assertEqual(v0["elements"], self.canon["elements"])

    def test_declared_rejections(self):
        with self.assertRaises(ValueError):  # unknown span
            mvm.make_variant(
                mvm.CANONICAL_GNPY,
                self.td / "vbad",
                span_fragment="L-X9-Y9",
                loss_coef_delta_db=1.0,
            )
        with self.assertRaises(ValueError):  # NF knob absent on diamond fixture
            mvm.make_variant(mvm.CANONICAL_GNPY, self.td / "vnf", edfa_nf_delta_db=2.0)

    def test_declared_levels_all_generate(self):
        for lv in mvm.E1_LEVELS_DB:
            r = mvm.make_variant(
                mvm.CANONICAL_GNPY, self.td / f"lv{lv:g}", loss_coef_delta_db=lv
            )
            self.assertEqual(len(r["changes"]), 0 if lv == 0.0 else 2)


# --------------------------------------------------------------------------- #
# 3. Analysis scripts on synthetic fixtures                                    #
# --------------------------------------------------------------------------- #


def _e1_run_factory(root: Path, name: str, levels_qm: dict, *, algo=None) -> Path:
    """Build a synthetic E1 run dir: manifest.yaml (yamlmini) + raw/qot-sweep
    level files in executor output shape."""
    rd = root / name
    (rd / "raw" / "qot-sweep").mkdir(parents=True)
    manifest = {
        "run": {"random_seed": None},
        "algorithms": {
            "algorithm_config": algo
            or {
                "cost_weights": {"w_occ": 0.0, "w_qot": 1.0},
                "cost_refs": {"q_margin_ref_db": 5.0, "osnr_ref_db": 18.0},
            }
        },
    }
    (rd / "manifest.yaml").write_text(yamlmini.dumps(manifest))
    for lev, (qm2, f2, qm3, f3) in sorted(levels_qm.items()):
        doc = {
            "variant": {"name": f"level-{lev:g}", "sha256": f"sha{lev:g}"},
            "level_db": lev,
            "evaluations": [
                {
                    "route": "via-r2",
                    "path": ["R1", "R2", "R4"],
                    "mode": "QPSK-32GBd-RX",
                    "loading": 0,
                    "direction": "fwd",
                    "feasible": f2,
                    "osnr_db": 20.0 - lev,
                    "gsnr_db": 19.0,
                    "q_margin_db": qm2,
                    "pre_fec_ber": 1e-4,
                    "received_power_dbm": -10.0,
                    "rejection_reasons": [],
                    "topology_sha256": f"sha{lev:g}",
                },
                {
                    "route": "via-r3",
                    "path": ["R1", "R3", "R4"],
                    "mode": "QPSK-32GBd-RX",
                    "loading": 0,
                    "direction": "fwd",
                    "feasible": f3,
                    "osnr_db": 18.0,
                    "gsnr_db": 17.0,
                    "q_margin_db": qm3,
                    "pre_fec_ber": 1e-4,
                    "received_power_dbm": -10.0,
                    "rejection_reasons": [],
                    "topology_sha256": f"sha{lev:g}",
                },
            ],
        }
        (rd / "raw" / "qot-sweep" / f"level-{lev:g}.json").write_text(_dump(doc))
    return rd


class TestAnalysisE0(unittest.TestCase):
    def _run(self, root: Path, name: str, payload: dict) -> Path:
        rd = root / name
        (rd / "raw").mkdir(parents=True)
        (rd / "raw" / "e0-submit.json").write_text(_dump(payload))
        return rd

    def _payload(self, **over):
        p = {
            "final_state": "ACTIVE",
            "route": "R1-R2-R4",
            "mode": "sdon-lab-trx/QPSK-32GBd-RX",
            "slot": 1,
            "osnr_db": 19.5,
            "gsnr_db": 18.9,
            "pre_fec_ber": 1e-4,
            "q_margin_db": 4.2,
            "received_power_dbm": -12.1,
            "setup_latency_s": 1.104,
        }
        p.update(over)
        return p

    def test_identical_across_seeds(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            r1 = self._run(root, "s1", self._payload())
            r2 = self._run(root, "s2", self._payload())
            rep = e0_repeatability.analyze([r1, r2])
            self.assertTrue(rep["all_identical"])
            self.assertEqual(rep["n_seeds"], 2)
            self.assertEqual(rep["mismatches"], [])

    def test_mismatch_is_a_finding_not_dropped(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            r1 = self._run(root, "s1", self._payload())
            r2 = self._run(root, "s2", self._payload(slot=2))
            rep = e0_repeatability.analyze([r1, r2])
            self.assertFalse(rep["all_identical"])
            fields = [m["field"] for m in rep["mismatches"]]
            self.assertEqual(fields, ["slot"])
            # rc=1 on mismatch (headline signal), report still written
            rc_code = e0_repeatability.main([str(r1), str(r2)])
            self.assertEqual(rc_code, 1)

    def test_needs_two_seeds(self):
        with tempfile.TemporaryDirectory() as td:
            r1 = self._run(Path(td), "s1", self._payload())
            with self.assertRaises(ValueError):
                e0_repeatability.analyze([r1])


class TestAnalysisE1(unittest.TestCase):
    # via-r2 q_margin crosses 0 between level 4 (+0.8) and 6 (-1.0)
    LEVELS = {
        0.0: (8.0, True, 6.0, True),
        2.0: (4.0, True, 5.0, True),
        4.0: (0.8, True, 4.0, True),
        6.0: (-1.0, False, 3.0, True),
        8.0: (-3.0, False, 2.0, True),
        10.0: (-5.0, False, -1.0, False),
    }

    def test_boundary_crossing_and_predictions(self):
        with tempfile.TemporaryDirectory() as td:
            rd = _e1_run_factory(Path(td), "run", self.LEVELS)
            res = e1_sweep.analyze(rd)
            b = res["feasibility_boundary"]
            # linear interpolation: via-r2 crosses 4->6; via-r3 crosses 8->10
            # (fixture level 10 is infeasible on BOTH routes)
            self.assertAlmostEqual(
                b["via-r2"]["crossing_level_db"], 4.0 + 1.6 / 1.8, places=6
            )
            self.assertAlmostEqual(
                b["via-r3"]["crossing_level_db"], 8.0 + 4.0 / 3.0, places=6
            )
            preds = {p["level_db"]: p for p in res["predictions"]}
            # level 0: tie on cost -> fixture order -> no divergence
            self.assertFalse(preds[0.0]["divergence"])
            self.assertEqual(preds[0.0]["qot_aware_k_choice"], "via-r2")
            # level 8: via-r2 infeasible -> qot_aware_k falls to via-r3
            self.assertTrue(preds[8.0]["divergence"])
            self.assertEqual(preds[8.0]["qot_aware_k_choice"], "via-r3")
            self.assertEqual(preds[8.0]["shortest_path_choice"], "via-r2")
            # level 10: both infeasible -> BLOCKED_QOT prediction
            self.assertTrue(preds[10.0]["qot_aware_k_blocked_qot"])
            self.assertIsNone(preds[10.0]["qot_aware_k_choice"])
            # table: one row per (level, route present)
            self.assertEqual(len(res["table_rows"]), len(self.LEVELS) * 2)

    def test_cost_function_constants_travel_with_run(self):
        with tempfile.TemporaryDirectory() as td:
            # w_qot=0 -> margin term vanishes; cost = hop_count for all
            rd = _e1_run_factory(
                Path(td),
                "run",
                self.LEVELS,
                algo={
                    "cost_weights": {"w_occ": 0.0, "w_qot": 0.0},
                    "cost_refs": {"q_margin_ref_db": 5.0, "osnr_ref_db": 18.0},
                },
            )
            res = e1_sweep.analyze(rd)
            costs = {r["cost"] for r in res["table_rows"]}
            self.assertEqual(costs, {2.0})

    def test_missing_algorithm_config_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            rd = _e1_run_factory(Path(td), "run", self.LEVELS)
            (rd / "manifest.yaml").write_text(
                yamlmini.dumps({"run": {}, "algorithms": {}})
            )
            with self.assertRaises(ValueError):
                e1_sweep.analyze(rd)

    def test_reanalysis_byte_identical(self):
        with tempfile.TemporaryDirectory() as td:
            rd = _e1_run_factory(Path(td), "run", self.LEVELS)
            a = e1_sweep.analyze(rd)
            b = e1_sweep.analyze(rd)
            self.assertEqual(_dump(a), _dump(b))


class TestAnalysisE2(unittest.TestCase):
    def _factory(self, root: Path, name: str) -> Path:
        rd = root / name
        (rd / "raw" / "mode-evals").mkdir(parents=True)
        doc = {
            "variant": {"name": "baseline", "sha256": "s"},
            "level_db": 0.0,
            "evaluations": [
                {
                    "route": "via-r2",
                    "path": ["R1", "R2", "R4"],
                    "mode": m,
                    "loading": 0,
                    "direction": "fwd",
                    "feasible": m != "QPSK-32GBd",  # baseline QPSK infeasible
                    "q_margin_db": -2.0 if m == "QPSK-32GBd" else 1.0 + i,
                    "osnr_db": 19.0,
                    "gsnr_db": 18.0,
                    "pre_fec_ber": 1e-4,
                    "received_power_dbm": -10.0,
                    "rejection_reasons": [],
                    "topology_sha256": "s",
                }
                for i, m in enumerate(e2_modes.MODE_ORDER)
            ],
        }
        (rd / "raw" / "mode-evals" / "baseline.json").write_text(_dump(doc))
        (rd / "raw" / "live-mode-runs.json").write_text(
            _dump(
                {
                    "runs": [
                        # adaptive, trx-prefixed selection -> normalizes + matches
                        {
                            "request_id": "r1",
                            "adaptive": True,
                            "path": "R1-R2-R4",
                            "level_db": 0.0,
                            "selected_mode": "sdon-lab-trx/QPSK-32GBd-RX",
                        },
                        # fixed mode -> never a mismatch source
                        {
                            "request_id": "r2",
                            "adaptive": False,
                            "path": "R1-R2-R4",
                            "level_db": 0.0,
                            "selected_mode": "QPSK-32GBd-RX",
                        },
                        # adaptive but wrong -> finding
                        {
                            "request_id": "r3",
                            "adaptive": True,
                            "path": "R1-R2-R4",
                            "level_db": 0.0,
                            "selected_mode": "QAM16-32GBd-RX",
                        },
                    ]
                }
            )
        )
        return rd

    def test_table_and_adaptive_check(self):
        with tempfile.TemporaryDirectory() as td:
            rd = self._factory(Path(td), "run")
            res = e2_modes.analyze(rd)
            rows = res["table_rows"]
            self.assertEqual(len(rows), 5)
            by_mode = {r["mode"]: r for r in rows}
            # declared arithmetic (MODES.md): QPSK 64 Gb/s, QAM16 128 Gb/s
            self.assertEqual(by_mode["QPSK-32GBd"]["bits_per_slot"], 64e9)
            self.assertEqual(by_mode["QAM16-32GBd-RX"]["bits_per_slot"], 128e9)
            self.assertAlmostEqual(
                by_mode["QAM16-32GBd"]["spectral_efficiency_bps_per_hz"], 2.56
            )
            # first feasible in MODE_ORDER = QPSK-32GBd-RX (QPSK-32GBd fails)
            ac = res["adaptive_check"]
            self.assertEqual(ac["runs"][0]["predicted_first_feasible"], "QPSK-32GBd-RX")
            self.assertTrue(ac["runs"][0]["match"])  # slash-normalized selection
            self.assertTrue(ac["runs"][1]["match"])  # fixed mode
            self.assertFalse(ac["runs"][2]["match"])  # finding
            self.assertEqual(len(ac["findings"]), 1)
            self.assertEqual(ac["findings"][0]["request_id"], "r3")

    def test_undeclared_mode_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            rd = self._factory(Path(td), "run")
            bad = {
                "variant": {"name": "x"},
                "level_db": 0.0,
                "evaluations": [{"mode": "FOO-MODE", "path": ["R1"], "feasible": True}],
            }
            (rd / "raw" / "mode-evals" / "bad.json").write_text(_dump(bad))
            with self.assertRaises(ValueError):
                e2_modes.analyze(rd)

    def test_optional_live_file_absent(self):
        with tempfile.TemporaryDirectory() as td:
            rd = self._factory(Path(td), "run")
            (rd / "raw" / "live-mode-runs.json").unlink()
            e2_modes.main([str(rd)])  # must not crash on the optional input
            self.assertTrue((rd / "derived" / "mode-feasibility-table.csv").exists())


class TestAnalysisE3(unittest.TestCase):
    def _row(
        self,
        i,
        phase,
        state,
        *,
        dur=None,
        active=None,
        expiry=None,
        hold=15,
        category=None,
    ):
        return {
            "request_id": f"rid-{i:03d}",
            "arrival_index": i,
            "phase": phase,
            "scheduled_s": round(1.7 * i, 4),
            "actual_submit_s": round(1.7 * i, 4),
            "pacing_delay_s": 0.0,
            "terminal_state": state,
            "category": category if category is not None else workload.classify(state),
            "reason": "",
            "route": "R1-R2-R4" if state == "ACTIVE" else "",
            "slot": 1 if state == "ACTIVE" else "",
            "mode": "sdon-lab-trx/QPSK-32GBd" if state == "ACTIVE" else "",
            "q_margin_db": 4.0 if state == "ACTIVE" else "",
            "osnr_db": 19.0 if state == "ACTIVE" else "",
            "hold_s_enforced": hold,
            "active_s": active if active is not None else "",
            "expiry_s": expiry if expiry is not None else "",
            "duration_s": dur if dur is not None else "",
        }

    def _run(
        self, root: Path, name: str, seed: int, measured: list, n_warmup: int = 3
    ) -> Path:
        rd = root / name
        (rd / "raw").mkdir(parents=True)
        rows = [
            self._row(i, "warmup", "ACTIVE", dur=1.0, active=0.0, expiry=15.0)
            for i in range(n_warmup)
        ]
        rows += measured
        write_csv(
            rd / "raw" / "outcomes.csv",
            list(rc.OUTCOME_FIELDS),
            rows,
        )
        (rd / "raw" / "workload.json").write_text(
            _dump(workload.generate_workload(seed, 6.0))
        )
        (rd / "raw" / "cell.json").write_text(
            _dump(
                {
                    "offered_load_erlangs": 6,
                    "routing_policy": "qot_aware_k",
                    "spectrum_policy": "first_fit",
                }
            )
        )
        return rd

    def _measured_a(self):
        return [
            self._row(20, "measured", "ACTIVE", dur=1.0, active=10.0, expiry=20.0),
            self._row(21, "measured", "ACTIVE", dur=1.2, active=20.0, expiry=30.0),
            self._row(22, "measured", "ACTIVE", dur=0.9, active=30.0, expiry=35.0),
            self._row(23, "measured", "BLOCKED_SPECTRUM"),
            self._row(24, "measured", "BLOCKED_QOT"),
        ]

    def _measured_b(self):
        return [
            self._row(20, "measured", "ACTIVE", dur=1.0, active=10.0, expiry=20.0),
            self._row(21, "measured", "ACTIVE", dur=1.1, active=20.0, expiry=30.0),
            self._row(22, "measured", "ACTIVE", dur=1.3, active=30.0, expiry=40.0),
            self._row(23, "measured", "ACTIVE", dur=0.8, active=40.0, expiry=45.0),
            self._row(24, "measured", "BLOCKED_NO_ROUTE"),
        ]

    def test_rollup_breakdown_curves(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ra = self._run(root, "runA", 1001, self._measured_a())
            rb = self._run(root, "runB", 1002, self._measured_b())
            res = e3_blocking.analyze([ra, rb])
            self.assertEqual(res["n_runs"], 2)
            sa = {s["run_dir"]: s for s in res["runs"]}
            # run A: 2/5 blocked; run B: 1/5
            self.assertAlmostEqual(sa["runA"]["blocking_probability"], 0.4)
            self.assertAlmostEqual(sa["runB"]["blocking_probability"], 0.2)
            # warmup kept in rollup but excluded from measured stats
            self.assertEqual(sa["runA"]["n_measured"], 5)
            self.assertEqual(sa["runA"]["n_warmup_excluded"], 3)
            # carried load = admitted_fraction * offered
            self.assertAlmostEqual(sa["runA"]["carried_load_erlangs"], 3.6)
            self.assertAlmostEqual(sa["runB"]["carried_load_erlangs"], 4.8)
            # one curve group (same cell); run-level mean/sd + pooled Wilson
            key = "A6|qot_aware_k|first_fit"
            self.assertIn(key, res["curves"])
            curve = res["curves"][key]
            self.assertEqual(curve["n_runs"], 2)
            self.assertAlmostEqual(curve["blocking_probability"]["run_level_mean"], 0.3)
            self.assertAlmostEqual(
                curve["blocking_probability"]["run_level_sd"], (0.02) ** 0.5
            )
            self.assertEqual(curve["blocking_probability"]["pooled_blocked"], 3)
            lo, hi = curve["blocking_probability"]["wilson_pooled"]
            self.assertTrue(0 <= lo < hi <= 1)
            self.assertAlmostEqual(curve["carried_load_erlangs_mean"], 4.2)
            # utilization from (active, expiry) intervals on run A
            util = sa["runA"]["utilization"]
            self.assertIsNotNone(util)
            self.assertEqual(util["slots"], 8)
            self.assertGreater(util["peak_slots"], 0)
            # end-to-end artifacts (rollup keeps warmup rows: 8 + 8)
            e3_blocking.main([str(ra), str(rb)])
            rollup = ra / "derived" / "request-results-rollup.csv"
            self.assertTrue(rollup.exists())
            import csv as _csv

            with rollup.open(newline="") as fh:
                n = sum(1 for _ in _csv.DictReader(fh))
            self.assertEqual(n, 16)

    def test_category_column_must_match_fixed_rule(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rb = self._run(root, "runB", 1002, self._measured_b())
            # rewrite one row with a WRONG category -> the fixed rule rejects
            from common import read_csv

            path = rb / "raw" / "outcomes.csv"
            rows = read_csv(path)
            for r in rows:
                if r["terminal_state"] == "BLOCKED_NO_ROUTE":
                    r["category"] = "qot"  # deliberately wrong
            write_csv(path, list(rc.OUTCOME_FIELDS), rows)
            with self.assertRaises(AssertionError):
                e3_blocking.run_summary(rb)

    def test_reanalysis_byte_identical(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ra = self._run(root, "runA", 1001, self._measured_a())
            rb = self._run(root, "runB", 1002, self._measured_b())
            e3_blocking.main([str(ra), str(rb)])
            first = {p.name: sha256_file(p) for p in sorted((ra / "derived").iterdir())}
            shutil.rmtree(ra / "derived")
            e3_blocking.main([str(ra), str(rb)])
            second = {
                p.name: sha256_file(p) for p in sorted((ra / "derived").iterdir())
            }
            self.assertEqual(first, second)  # A7: sealed-dir-alone reproduction


class TestAnalysisE4(unittest.TestCase):
    def _run(self, root: Path, name: str, doc: dict) -> Path:
        rd = root / name
        (rd / "raw").mkdir(parents=True)
        (rd / "raw" / "e4-timeline.json").write_text(_dump(doc))
        return rd

    def _tl(self, label: str, total: float, success, reason=None):
        return {
            "seed_label": label,
            "success": success,
            "failure_reason": reason,
            "t_inject_mono_ns": 100,
            "events": [],
            "intervals_ms": {
                "detection": 500.0,
                "computation": 12.0,
                "provisioning": total - 512.0,
                "total": total,
                "interruption_probe": total - 100.0,
            },
            "path_stretch": 4 / 3,
            "affected_services": 1,
        }

    def test_distribution_over_physical_runs(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            r1 = self._run(root, "s1", self._tl("s1", 37512.0, True))
            r2 = self._run(root, "s2", self._tl("s2", 38000.0, True))
            r3 = self._run(
                root, "s3", self._tl("s3", 0.0, False, "probe never recovered")
            )
            res = e4_restoration.analyze([r1, r2, r3])
            self.assertAlmostEqual(res["success_rate"], 2 / 3)
            dist = res["total_restoration_distribution"]
            self.assertEqual(dist["n"], 2)  # failed run excluded from timing dist
            self.assertAlmostEqual(dist["median_ms"], 37756.0)
            # failed run preserved with reason in the timeline rows
            row3 = [r for r in res["rows"] if r["run_dir"] == "s3"][0]
            self.assertEqual(row3["failure_reason"], "probe never recovered")
            self.assertIs(row3["success"], False)


class TestAnalysisE6(unittest.TestCase):
    def test_matched_unmatched_and_sensitivity(self):
        with tempfile.TemporaryDirectory() as td:
            rd = Path(td) / "run"
            (rd / "raw" / "gnpy").mkdir(parents=True)
            (rd / "raw" / "mnoptical").mkdir(parents=True)

            def g(sc, path, mode, osnr, gsnr, error=None):
                e = {
                    "scenario": sc,
                    "path": path,
                    "direction": "fwd",
                    "mode": mode,
                    "spectral_loading": "baseline",
                    "osnr_db": osnr,
                    "gsnr_db": gsnr,
                    "q_margin_db": 4.0,
                    "pre_fec_ber": 1e-4,
                    "topology_sha256": "s",
                }
                if error:
                    e["error"] = error
                return e

            def m(sc, path, osnr, gosnr):
                return {
                    "scenario": sc,
                    "path": path,
                    "direction": "fwd",
                    "mode": "channel-level (N/A)",
                    "spectral_loading": "baseline",
                    "osnr_db": osnr,
                    "gosnr_db": gosnr,
                }

            CM = "QPSK-32GBd-RX"  # canonical fixed mode (CATALOG E0)
            (rd / "raw" / "gnpy" / "evals.json").write_text(
                _dump(
                    {
                        "evaluations": [
                            g("baseline", "via-r2", CM, 20.0, 19.0),
                            g("sensitivity-fiber-loss", "via-r2", CM, 12.0, 11.0),
                            g("baseline", "via-r3", CM, 18.0, 17.0),  # gnpy-only
                            # non-canonical: excluded from the cross-match but
                            # still part of the sensitivity sweep:
                            g(
                                "sensitivity-fiber-loss",
                                "via-r2",
                                "QAM16-32GBd",
                                11.0,
                                10.0,
                            ),
                            g("baseline", "via-r2", "QAM16-32GBd", 19.0, 18.0),
                            g(
                                "baseline",
                                "via-r2",
                                "QPSK-32GBd",
                                None,
                                None,
                                error="boom",
                            ),  # excluded (errored)
                        ]
                    }
                )
            )
            (rd / "raw" / "mnoptical" / "monitors.json").write_text(
                _dump(
                    {
                        "monitors": [
                            m("baseline", "via-r2", 20.5, 18.5),  # matched pair
                            m(
                                "sensitivity-fiber-loss", "via-r3", 12.4, 10.5
                            ),  # mn-only
                        ]
                    }
                )
            )
            res = e6_crossmodel.analyze(rd)
            # exactly one matched pair: mode is N/A on the mn side — the match
            # key drops mode; gnpy contributes the canonical fixed mode
            self.assertEqual(len(res["rows"]), 1)
            r = res["rows"][0]
            self.assertEqual(r["scenario"], "baseline")
            self.assertEqual(r["path"], "via-r2")
            self.assertEqual(r["mode"], CM)
            self.assertAlmostEqual(r["osnr_residual_db"], -0.5)
            self.assertAlmostEqual(r["gsnr_residual_db"], 0.5)
            # unmatched reported honestly, never silently dropped:
            # 2 gnpy-only (canonical, no mn counterpart) + 1 mn-only
            # + 1 excluded summary (3 evals: 2 non-canonical + 1 errored)
            sides = sorted(u["side"] for u in res["unmatched"])
            self.assertEqual(
                sides, ["gnpy-excluded", "gnpy-only", "gnpy-only", "mnoptical-only"]
            )
            excl = [u for u in res["unmatched"] if u["side"] == "gnpy-excluded"][0]
            self.assertEqual(excl["count"], 3)
            # sensitivity deltas: within the GNPy sweep, per
            # (path, direction, mode, spectral_loading) — canonical AND the
            # non-canonical QAM16 pair
            deltas = res["sensitivity_deltas"]["sensitivity-fiber-loss"][
                "deltas_vs_baseline"
            ]
            self.assertEqual(len(deltas), 2)
            by_mode = {d["mode"]: d for d in deltas}
            self.assertAlmostEqual(by_mode[CM]["osnr_delta_db"], -8.0)
            self.assertAlmostEqual(by_mode[CM]["gsnr_delta_db"], -8.0)
            self.assertAlmostEqual(by_mode["QAM16-32GBd"]["osnr_delta_db"], -8.0)


# --------------------------------------------------------------------------- #
# 4. Catalog validation                                                        #
# --------------------------------------------------------------------------- #


class TestCatalogValidation(unittest.TestCase):
    def test_real_catalog_valid(self):
        cat = yamlmini.loads((CAMPAIGN / "CATALOG.yaml").read_text())
        self.assertEqual(validate_catalog.validate(cat), [])
        self.assertEqual(validate_catalog.main([str(CAMPAIGN / "CATALOG.yaml")]), 0)

    def test_negative_cases(self):
        cat = yamlmini.loads((CAMPAIGN / "CATALOG.yaml").read_text())
        bad = dict(cat)
        del bad["experiments"]
        errs = validate_catalog.validate(bad)
        self.assertTrue(any("experiments" in e for e in errs))

        bad2 = dict(cat)
        bad2["experiments"] = {
            "EXP-P10-000": {
                "plan_experiment": "E0",
                "status": "MAYBE",  # not IN/OUT
                "question": "q",
            }
        }
        errs2 = validate_catalog.validate(bad2)
        self.assertTrue(any("status" in e for e in errs2))

        bad3 = dict(cat)
        bad3["a7_reproduction"] = {"catalog_id": "EXP-P10-999", "seed": 1}
        errs3 = validate_catalog.validate(bad3)
        self.assertTrue(any("a7_reproduction" in e for e in errs3))

    def test_executor_level_parsing(self):
        self.assertEqual(e1_sweep_executor.parse_level_db("level-4"), 4.0)
        self.assertEqual(e1_sweep_executor.parse_level_db("level-0.5"), 0.5)
        self.assertIsNone(e1_sweep_executor.parse_level_db("baseline"))
        self.assertIsNone(e1_sweep_executor.parse_level_db("sensitivity-fiber-loss"))
        self.assertIsNone(e1_sweep_executor.parse_level_db("level-bad"))


# --------------------------------------------------------------------------- #
# 5. Runner pure helpers (no lab)                                              #
# --------------------------------------------------------------------------- #


class _FakePath:
    roadms = ["R1", "R2", "R4"]


class _FakeQot:
    q_margin_db = 4.2
    osnr_db = 19.0


class _FakeSel:
    path = _FakePath()
    slot = 3
    mode = "sdon-lab-trx/QPSK-32GBd"
    qot_result = _FakeQot()


class _FakeResult:
    final_state = "ACTIVE"
    reason = ""
    selected = _FakeSel()


class _FakeBlocked:
    final_state = "BLOCKED_SPECTRUM"
    reason = "no slot"
    selected = None


class TestRunnerHelpers(unittest.TestCase):
    def test_run_ids_valid_charset(self):
        ids = [
            rc.run_id_for("EXP-P10-000", 1, stamp="20261217T120000Z"),
            rc.run_id_for(
                "EXP-P10-003",
                1001,
                9,
                "qot_aware_k",
                "least_loaded",
                stamp="20261217T120000Z",
            ),
            rc.run_id_for("EXP-P10-004", 3, stamp="20261217T120000Z"),
        ]
        for rid in ids:
            self.assertTrue(_valid_run_id(rid), rid)
        # grid cell id carries level + both policies
        self.assertIn("a9", ids[1])
        self.assertIn("qot-aware-k", ids[1])
        self.assertIn("least-loaded", ids[1])

    def test_outcome_row_accepted_and_blocked(self):
        wl = workload.generate_workload(1001, 9)
        row = rc.build_outcome_row(
            25, wl, "p10-e003-s1001-a9", 41.5, 42.6, _FakeResult()
        )
        self.assertEqual(row["phase"], "measured")  # 25 >= 20 warmup
        self.assertEqual(row["route"], "R1-R2-R4")
        self.assertEqual(row["q_margin_db"], 4.2)
        self.assertEqual(row["osnr_db"], 19.0)
        self.assertAlmostEqual(row["duration_s"], 1.1, places=4)
        self.assertGreaterEqual(row["pacing_delay_s"], 0.0)
        self.assertEqual(row["hold_s_enforced"], wl["hold_s"][25])
        # blocked row: no selection, no timing
        brow = rc.build_outcome_row(5, wl, "r", 10.0, 11.0, _FakeBlocked())
        self.assertIsNone(brow["route"])
        self.assertIsNone(brow["active_s"])
        self.assertEqual(brow["phase"], "warmup")  # 5 < 20
        self.assertEqual(brow["category"], "spectrum")

    def test_traffic_facts_and_seed_patch(self):
        wl = workload.generate_workload(1001, 9)
        cell = {
            "offered_load_erlangs": 9,
            "routing_policy": "qot_aware_k",
            "spectrum_policy": "least_loaded",
        }
        tf = rc.traffic_facts(wl, cell)
        self.assertEqual(tf["cell"], cell)
        self.assertIn("Poisson", tf["arrival_process"])
        self.assertIn("15", tf["holding_time_distribution"])  # E[hold] revision
        m = {"run": {}}
        rc.patch_seed(m, 1001, True)
        self.assertEqual(m["run"]["random_seed"], 1001)
        rc.patch_seed(m, 1, False)
        self.assertIsNone(m["run"]["random_seed"])
        self.assertIn("no RNG", m["run"]["random_seed_note"])

    def test_e4_timeline_mapping(self):
        meas = {
            "fault_id": "F-P8-001",
            "timestamps": {"t_fault_injected": {"mono_ns": 100}},
            "derived": {
                "detection_time_ms": 500.0,
                "computation_time_ms": 12.0,
                "restoration_provisioning_time_ms": 37000.0,
                "total_restoration_time_ms": 37500.0,
                "service_interruption_duration_ms": 37400.0,
            },
            "service": {"route": ["R1", "R3", "R4"]},
            "path_stretch": 4 / 3,
        }
        tl = rc.build_e4_timeline(meas, "s1", True)
        self.assertEqual(tl["intervals_ms"]["total"], 37500.0)
        self.assertEqual(tl["t_inject_mono_ns"], 100)
        self.assertTrue(tl["success"])
        self.assertEqual(tl["seed_label"], "s1")
        self.assertEqual(tl["restored_route"], ["R1", "R3", "R4"])

    def test_base_facts_and_catalog(self):
        facts = rc.base_facts("x", "EXP-P10-000", "2026-12-17T12:00:00Z", "x-svc", 0, 1)
        self.assertEqual(facts["deviations"], [])
        self.assertEqual(facts["failed_checks"], [])
        cat = rc.load_catalog()
        self.assertEqual(cat["schema"], "campaign-catalog-v1")
        self.assertEqual(validate_catalog.validate(cat), [])

    def test_bd_preflight_shape(self):
        # probes the contract surfaces; must not raise on any tree
        bd = rc.bd_support()
        self.assertIsInstance(bd["least_loaded"], bool)
        self.assertIsInstance(bd["route_field"], bool)

    def test_list_mode(self):
        self.assertEqual(rc.main(["--list"]), 0)


class TestRequestIdContract(unittest.TestCase):
    """TASK-A6-006 / A7 F-A7-1 + F-A7-2 (A0-ruled): request-id convention +
    preflight validation.

    Generation-1 evidence: the E3 sp*least_loaded arm built ids as
    {run_id}-a{i:03d} — 66 chars, over the QoT contract's 64-char cap
    (qot/contract.py REQUEST_ID_PATTERN). All 35,139 ledger evals died
    pre-physics; admission reclassified them BLOCKED_QOT (F-10.7). The
    qotk*least_loaded sibling sits at exactly 64 — one char from the same
    failure.
    """

    ARMS = [
        ("qot_aware_k", "first_fit"),
        ("qot_aware_k", "least_loaded"),
        ("shortest_path", "first_fit"),
        ("shortest_path", "least_loaded"),
    ]

    def test_generation1_66char_ids_fail_preflight(self):
        # the exact generation-1 construction for the failing arm
        run_id = "p10-e003-s1001-a9-shortest-path-least-loaded-20261217T142308Z"
        legacy = f"{run_id}-a000"
        self.assertEqual(len(legacy), 66)  # the documented violation
        with self.assertRaises(rc.CampaignError):
            rc.preflight_request_ids([legacy], "test")

    def test_new_convention_within_target_for_every_arm(self):
        import re

        from qot.contract import REQUEST_ID_PATTERN  # single source of truth

        for routing, spectrum in self.ARMS:
            for seed in (1001, 1030):
                run_id = rc.run_id_for("EXP-P10-003", seed, 9, routing, spectrum)
                for i in (0, 69):
                    rid = rc.e3_request_id(run_id, routing, spectrum, i)
                    self.assertLessEqual(len(rid), rc.E3_ID_TARGET_LEN)
                    self.assertTrue(re.match(REQUEST_ID_PATTERN, rid), rid)
        # documented worst case: longest arm at seed 1030 -> 45 chars
        # (target <=56; 19-char margin to the hard 64 cap — erratum F-A7-11)
        run_id = rc.run_id_for("EXP-P10-003", 1030, 9, "shortest_path", "least_loaded")
        rid = rc.e3_request_id(run_id, "shortest_path", "least_loaded", 69)
        self.assertEqual(len(rid), 45)

    def test_e3_request_id_arm_mapping_and_guards(self):
        run_id = "p10-e003-s1001-a6-qot-aware-k-first-fit-20261217T141426Z"
        self.assertEqual(
            rc.e3_request_id(run_id, "qot_aware_k", "first_fit", 5),
            "p10-e003-s1001-a6-qk-ff-20261217T141426Z-a005",
        )
        # unknown arm -> hard error, never a silently-long id
        with self.assertRaises(rc.CampaignError):
            rc.e3_request_id(run_id, "bogus", "first_fit", 0)
        # slug missing from the run id -> hard error
        with self.assertRaises(rc.CampaignError):
            rc.e3_request_id("p10-e003-s1001-a9-x", "shortest_path", "least_loaded", 0)

    def test_ids_unique_across_generations(self):
        # same cell, two stamps (invalidated gen-1 + re-run gen-2): no
        # append-only-ledger collision — the stamp stays for this reason
        r1 = "p10-e003-s1001-a9-shortest-path-least-loaded-20261217T142308Z"
        r2 = "p10-e003-s1001-a9-shortest-path-least-loaded-20261219T200000Z"
        self.assertNotEqual(
            rc.e3_request_id(r1, "shortest_path", "least_loaded", 0),
            rc.e3_request_id(r2, "shortest_path", "least_loaded", 0),
        )

    def test_checked_request_id_validates_every_caller(self):
        rid = rc.checked_request_id("p10-e001-s1-20261217T141416Z", "svc", "E0-service")
        self.assertEqual(rid, "p10-e001-s1-20261217T141416Z-svc")
        # boundary: a 61-char run id + 4-char suffix = 65 > cap -> hard fail
        long_run = "p10-e003-s1001-a9-shortest-path-least-loaded-20261217T142308Z"
        with self.assertRaises(rc.CampaignError):
            rc.checked_request_id(long_run, "svc", "test")

    def test_build_outcome_row_records_sent_id(self):
        wl = workload.generate_workload(1001, 9)
        rid = "p10-e003-s1001-a9-sp-ll-20261219T200000Z-a025"
        row = rc.build_outcome_row(25, wl, rid, 41.5, 42.6, _FakeResult())
        self.assertEqual(row["request_id"], rid)  # recorded == sent


class TestSealedCellsExclusion(unittest.TestCase):
    """TASK-A6-006 resume amendment: sealed_cells.py --exclude-dir removes
    invalidated sealed dirs from the resume count. The sealed dirs themselves
    stay untouched (immutable history) — the amendment is external metadata."""

    def _load_module(self):
        import importlib.util

        path = (
            Path(rc.__file__).resolve().parents[2]
            / "evidence"
            / "phase10"
            / "console"
            / "sealed_cells.py"
        )
        spec = importlib.util.spec_from_file_location("sealed_cells_t", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def _fake_runs(self, root: Path) -> Path:
        d = root / "p10-e003-s1001-a9-shortest-path-least-loaded-20261217T142308Z"
        (d / "raw").mkdir(parents=True)
        (d / "manifest.yaml").write_text(
            '"run":\n  "status": "PASSED"\n  "run_id": "%s"\n' % d.name
        )
        (d / "raw" / "cell.json").write_text(
            json.dumps(
                {
                    "seed": 1001,
                    "offered_load_erlangs": 9,
                    "routing_policy": "shortest_path",
                    "spectrum_policy": "least_loaded",
                }
            )
        )
        return d

    def test_excluded_dir_never_counts(self):
        import io
        from contextlib import redirect_stdout

        mod = self._load_module()
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp) / "runs"
            runs.mkdir()
            d = self._fake_runs(runs)
            mod.RUNS = runs
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(mod.main([]), 0)
            self.assertIn("e003 1001 9 shortest_path least_loaded", buf.getvalue())

            excl = Path(tmp) / "invalidated.txt"
            excl.write_text("# comment\n%s\n" % d.name)
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(mod.main(["--exclude-dir", str(excl)]), 0)
            self.assertNotIn("e003", buf.getvalue())

    def test_missing_exclusion_file_fails_hard(self):
        mod = self._load_module()
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(
                mod.main(["--exclude-dir", str(Path(tmp) / "nope.txt")]), 2
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
