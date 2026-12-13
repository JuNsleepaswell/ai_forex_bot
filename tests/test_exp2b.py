"""
tests/test_exp2b.py -- behavioural tests for execution_study Exp 2b (refined break-even).

Unit-level: no model training, no data files.  Covers the crossing finder
(Bug #11 highest-not-first, Bug #18 bound-not-number), the Sharpe matrix cost
model against the validated _backtest, cache-key coverage, and the pre-committed
constants.
"""

import ast
import os
import sys

import numpy as np
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))

import execution_study as es
from execution_study import (
    COST_SWEEP_FINE, GATE_E2B_SHARPE_HI, GATE_E2B_SHARPE_ZERO,
    MEASURED_RT_PIPS_13A, _exp2b_config_hash, _find_crossing, _marginal_str,
    _sharpe_matrix,
)


class TestConstants:
    def test_grid_is_010_to_090_step_005_and_contains_original(self):
        assert COST_SWEEP_FINE[0] == 0.10 and COST_SWEEP_FINE[-1] == 0.90
        assert len(COST_SWEEP_FINE) == 17
        assert np.allclose(np.diff(COST_SWEEP_FINE), 0.05)
        assert es.COST_SWEEP_FINE_ORIG[0] == 0.40 and es.COST_SWEEP_FINE_ORIG[-1] == 0.90
        assert set(es.COST_SWEEP_FINE_ORIG) <= set(COST_SWEEP_FINE)   # extension only adds points

    def test_index_grid_extends_beyond_measured_index_costs(self):
        g = es._grid_for("NDX100")
        assert g == sorted(g) and g[-1] > max(MEASURED_RT_PIPS_13A["NDX100"], MEASURED_RT_PIPS_13A["DJI30"])
        assert es._grid_for("EURUSD") == COST_SWEEP_FINE

    def test_levels(self):
        assert GATE_E2B_SHARPE_HI == es.GATE_E3_SHARPE == 0.4
        assert GATE_E2B_SHARPE_ZERO == 0.0

    def test_exp2_grid_untouched(self):
        assert es.COST_SWEEP == [0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.6, 0.8, 1.0, 1.4, 1.8, 2.2]

    def test_usdjpy_measured_cost_matches_study13b(self):
        from study13b import INSTR_COSTS
        assert MEASURED_RT_PIPS_13A["USDJPY"] == pytest.approx(
            INSTR_COSTS["USDJPY"]["rt_med_pts"] / 10.0, abs=1e-3)
        for t in ("NDX100", "DJI30"):      # point 0.01 == pip 0.01 -> pts == pips
            assert MEASURED_RT_PIPS_13A[t] == pytest.approx(INSTR_COSTS[t]["rt_med_pts"])


class TestFindCrossing:
    grid = [0.4, 0.5, 0.6, 0.7, 0.8]

    def test_interpolates(self):
        r = _find_crossing(self.grid, [1.0, 0.8, 0.6, 0.2, -0.2], 0.4)
        assert r["status"] == "interp"
        assert r["value"] == pytest.approx(0.65)      # 0.6 + (0.6-0.4)/(0.6-0.2)*0.1

    def test_highest_crossing_not_first_bug11(self):
        # Sharpe dips below then recovers above the level: highest cost still >= level wins.
        r = _find_crossing(self.grid, [0.9, 0.1, 0.5, 0.3, 0.0], 0.4)
        assert r["status"] == "interp"
        assert r["lo"] == 0.6 and r["non_monotone"] is True

    def test_below_grid_is_bound_not_number_bug18(self):
        r = _find_crossing(self.grid, [0.3, 0.2, 0.1, 0.0, -0.1], 0.4)
        assert r["status"] == "below_grid" and r["value"] is None

    def test_above_grid_is_bound_not_number_bug18(self):
        r = _find_crossing(self.grid, [2.0, 1.9, 1.8, 1.7, 1.6], 0.4)
        assert r["status"] == "above_grid" and r["value"] is None and r["lo"] == 0.8

    def test_nan_sharpe_never_counts_as_above_level(self):
        r = _find_crossing(self.grid, [np.nan] * 5, 0.0)
        assert r["status"] == "below_grid"

    def test_zero_level_crossing_is_beyond_gate_level_crossing(self):
        s = [1.0, 0.8, 0.6, 0.2, -0.2]
        a = _find_crossing(self.grid, s, 0.4)["value"]
        b = _find_crossing(self.grid, s, 0.0)["value"]
        assert b > a


class TestMarginalStr:
    def test_symmetric(self):
        assert "marginal pass" in _marginal_str(0.62, 0.6)
        assert "near-miss" in _marginal_str(0.58, 0.6)
        assert _marginal_str(0.9, 0.6) == "" and _marginal_str(0.3, 0.6) == ""

    def test_nan(self):
        assert _marginal_str(float("nan"), 0.6) == ""


def _fake_ood(n=400, n_seeds=3, seed=0):
    rng = np.random.default_rng(seed)
    closes = 1.10 * np.exp(np.cumsum(rng.normal(0, 3e-4, n + 5)))
    probas = rng.uniform(0.3, 0.7, (n, n_seeds))
    return {"probas": probas, "oos_df_pos": np.arange(n), "closes_full": closes,
            "avg_close": float(closes.mean())}


class TestSharpeMatrix:
    def test_matches_validated_backtest_cost_model(self):
        """Same cost model as _backtest (spread_log built from RT/2 per side)."""
        ood = _fake_ood()
        grid = [0.4, 0.9]
        m = _sharpe_matrix(ood, best_h=1, cost_grid=grid)
        n = len(ood["oos_df_pos"])
        for s in range(3):
            sigs = es._proba_to_sigs(ood["probas"][:, s], min_hold=1)
            for ci, pips in enumerate(grid):
                sl = es._spread_log(ood["avg_close"], pips / 2)
                _, net = es._backtest(ood["closes_full"][: n + 1], sigs, sl)
                assert m[ci, s] == pytest.approx(es._sharpe(net), rel=1e-9, abs=1e-9)

    def test_sharpe_decreases_with_cost(self):
        m = _sharpe_matrix(_fake_ood(), 1, COST_SWEEP_FINE)
        assert np.all(np.diff(m, axis=0) <= 1e-12)

    def test_shape(self):
        assert _sharpe_matrix(_fake_ood(), 1, COST_SWEEP_FINE).shape == (len(COST_SWEEP_FINE), 3)


class TestCacheKey:
    def _key_src(self):
        src = open(os.path.join(REPO, "src", "execution_study.py"), encoding="utf-8").read()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.FunctionDef) and node.name == "_exp2b_config_hash":
                for st in ast.walk(node):
                    if (isinstance(st, ast.Assign)
                            and any(getattr(t, "id", "") == "key" for t in st.targets)):
                        return ast.unparse(st.value)
        raise AssertionError("_exp2b_config_hash key not found")

    def test_key_covers_grid_and_features(self):
        k = self._key_src()
        assert "cost_grid" in k and "CANDIDATE_FEATURES" in k and "best_h" in k

    def test_changing_grid_changes_hash(self):
        assert _exp2b_config_hash("x", 1, COST_SWEEP_FINE) != _exp2b_config_hash(
            "x", 1, COST_SWEEP_FINE[:-1])

    def test_changing_features_changes_hash(self, monkeypatch):
        h0 = _exp2b_config_hash("x", 1, COST_SWEEP_FINE)
        monkeypatch.setattr(es, "CANDIDATE_FEATURES", es.CANDIDATE_FEATURES + ["New_Feat"])
        assert _exp2b_config_hash("x", 1, COST_SWEEP_FINE) != h0

    def test_changing_best_h_changes_hash(self):
        assert _exp2b_config_hash("x", 1, COST_SWEEP_FINE) != _exp2b_config_hash(
            "x", 2, COST_SWEEP_FINE)


class TestExp2bEndToEnd:
    def _run(self, tmp_path, monkeypatch, use_cache):
        monkeypatch.setattr(es, "OUT_DIR", str(tmp_path))
        monkeypatch.setattr(es, "MEASURED_RT_PIPS_13A", {"EURUSD": 0.6})
        ood = _fake_ood(n=800, n_seeds=es.N_SEEDS)
        ood.update(ticker="EURUSD", n_estimators=100, gap_min_h=es.GAP_MASK_MIN_H)
        return es.exp2b_fine_breakeven([ood], best_h=1, n_estimators=100, use_cache=use_cache)

    def test_runs_writes_artifacts_and_renders_section(self, tmp_path, monkeypatch):
        r = self._run(tmp_path, monkeypatch, use_cache=True)
        assert r["fleet_be_hi"]["status"] in ("interp", "above_grid", "below_grid")
        assert len(r["fleet_rows"]) == len(COST_SWEEP_FINE)
        for f in ("exp2b_fine_sweep.csv", "exp2b_pair_breakeven.csv", "exp2b_fine_sweep.png"):
            assert (tmp_path / f).exists()
        import pandas as pd
        pair = pd.read_csv(tmp_path / "exp2b_pair_breakeven.csv")
        assert {"best_h", "grid_lo", "grid_hi"} <= set(pair.columns)
        md = "\n".join(es._exp2b_section(r, {"breakeven_cost": 0.6}))
        assert "Exp 2b" in md and "EURUSD" in md
        assert "median net Sharpe at the measured cost 0.600" in md
        assert "Post-hoc disclosures" in md and "Decision rule" in md
        assert r["tickers_clearing"] == [] or isinstance(r["tickers_clearing"], list)

    def test_index_ticker_gets_index_grid_and_stays_out_of_the_fleet(self, tmp_path, monkeypatch):
        monkeypatch.setattr(es, "OUT_DIR", str(tmp_path))
        o1 = _fake_ood(n=800, n_seeds=es.N_SEEDS); o1.update(ticker="EURUSD", n_estimators=100, gap_min_h=200.0)
        o2 = _fake_ood(n=800, n_seeds=es.N_SEEDS, seed=5); o2.update(ticker="DJI30", n_estimators=100, gap_min_h=100.0)
        solo = es.exp2b_fine_breakeven([o1], 1, 100, False)
        both = es.exp2b_fine_breakeven([o1], 1, 100, False, extra_data=[o2])
        assert both["fleet_rows"] == solo["fleet_rows"]          # index not pooled
        assert both["n_pairs"] == 1 and both["index_tickers"] == ["DJI30"]
        dji = next(p for p in both["pair_rows"] if p["ticker"] == "DJI30")
        assert dji["grid"][-1] == es.INDEX_COST_GRID_EXTRA[-1]

    def test_second_run_hits_the_cache_and_is_identical(self, tmp_path, monkeypatch, capsys):
        a = self._run(tmp_path, monkeypatch, use_cache=True)
        capsys.readouterr()
        b = self._run(tmp_path, monkeypatch, use_cache=True)
        assert "1 cache hit" in capsys.readouterr().out
        assert a["fleet_rows"] == b["fleet_rows"]

    def test_bounds_are_never_rendered_as_numbers(self):
        s = es._crossing_str({"status": "below_grid", "value": None, "lo": None, "hi": 0.4})
        t = es._crossing_str({"status": "above_grid", "value": None, "lo": 0.9, "hi": None})
        assert s.startswith("<") and t.startswith(">=")

    def test_interp_at_outside_grid_is_nan(self):
        assert np.isnan(es._interp_at([0.4, 0.9], [1.0, 0.0], 0.929))
        assert es._interp_at([0.4, 0.9], [1.0, 0.0], 0.65) == pytest.approx(0.5)
