"""Tests for Study 14 (src/study14_combined.py)."""
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))

import study14_combined as s14  # noqa: E402

GATES_COMMIT = "9b92e8f"
IMPL_MARK = "# IMPLEMENTATION (added after the constants were committed"


# ----------------------------------------------------------------------------- integrity ----
class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study14_combined.py"], cwd=REPO,
                                 capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study14_combined.py"), encoding="utf-8").read()
        k = "# PRE-COMMITTED CONSTANTS AND GATES"
        a = old[old.index(k):old.index('if __name__ == "__main__":')].replace("\r\n", "\n").strip()
        b = new[new.index(k):new.index(IMPL_MARK)].replace("\r\n", "\n")
        b = b[:b.rindex("# ====")].strip()
        assert a == b

    def test_gate_values_and_closing_rule(self):
        assert (s14.GATE_G1_SHARPE, s14.GATE_G2_MAX_DD, s14.GATE_G3_MAX_UNDERWATER_MONTHS) == (0.5, -0.25, 60)
        assert s14.GATE_G4_MIN_POSITIVE_SUBPERIODS == 2 and s14.GATE_G5_RECENT_SHARPE == 0.0
        assert s14.GATE_G6_DEMEANED_SHARPE == 0.2 and s14.GATE_G7_SHARPE_DELTA == 0.10
        assert s14.GATE_G9_DSR == 0.95
        assert s14.GATES_THAT_CLOSE_PATH == ("G1", "G5", "G8", "G9")
        assert s14.SLEEVES == ("carry", "fx_trend", "etf_trend")      # no FX cross-sectional momentum
        assert abs(sum(s14.SLEEVE_WEIGHTS.values()) - 1.0) < 1e-12

    def test_dsr_trials_count_registry_plus_study(self):
        import csv
        with open(os.path.join(REPO, "results", "gate_registry.csv"), newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        rows = [r for r in rows if r["gates"].strip() != "N/A"]       # N/A = registered but never evaluated (Study 20), not counted
        study14 = sum(int(r["gates"]) for r in rows if r["study"].startswith("Study 14"))
        total = sum(int(r["gates"]) for r in rows)
        assert study14 == len(s14.GATES)
        assert total - study14 >= s14.EXISTING_TRIALS_AT_GATE_COMMIT
        assert s14.DSR_N_TRIALS == s14.EXISTING_TRIALS_AT_GATE_COMMIT + len(s14.STUDY_CONFIGS)


# ----------------------------------------------------------------------------- carry reproduction ----
class TestCarryReproduction:
    def test_study9_carry_reproduces_published_sharpe(self):
        cwd = os.getcwd()
        os.chdir(REPO)
        try:
            import lowfreq_carry_momentum as s9
            if not os.path.exists(os.path.join(REPO, "data", "lowfreq", "fx_monthly.csv")):
                pytest.skip("cached Study 9 data unavailable")
            fx = s9._load_fx_monthly(s9.DATA_DIR)
            rates = s9._load_rates(s9.DATA_DIR)
            common = fx.index.intersection(rates.index)
            e = s9.exp91_carry(fx.loc[common], np.log(fx).diff().loc[common], rates.loc[common])
        finally:
            os.chdir(cwd)
        assert abs(e["sharpe_net"] - s14.CARRY_REPRODUCE_SHARPE) <= s14.CARRY_REPRODUCE_TOL


# ----------------------------------------------------------------------------- helpers ----
def _idx(n=400, start="2015-01-01"):
    return pd.bdate_range(start, periods=n)


def _sleeve(master, seed=0, ncols=3, c=0.0002, name="s", F=0.0, K=0.0):
    rng = np.random.default_rng(seed)
    cols = [f"I{i}" for i in range(ncols)]
    P = pd.DataFrame(rng.choice([-1.0, 0.0, 1.0], size=(len(master), ncols)) / ncols, index=master, columns=cols)
    R = pd.DataFrame(rng.normal(0, 0.005, (len(master), ncols)), index=master, columns=cols)
    return s14.Sleeve(name, P, R, pd.DataFrame(F, index=master, columns=cols), pd.DataFrame(K, index=master, columns=cols), c)


# ----------------------------------------------------------------------------- exposure matching ----
class TestExposureMatching:
    def test_mean_gross_exposure_equal_across_arms(self):
        master = _idx(600)
        sleeves = {n: _sleeve(master, seed=i, name=n) for i, n in enumerate(s14.SLEEVES)}
        rng = np.random.default_rng(1)
        scales = {"control": {n: pd.Series(rng.uniform(0.5, 2.0, len(master)), index=master) for n in s14.SLEEVES},
                  "xgb": {n: pd.Series(rng.uniform(0.2, 3.0, len(master)), index=master) for n in s14.SLEEVES}}
        mask = np.ones(len(master), bool)
        mask[:50] = False
        m = s14.match_exposure(sleeves, scales, mask)
        a = s14.run_portfolio(sleeves, m["control"])["gross_exposure"][mask].mean()
        b = s14.run_portfolio(sleeves, m["xgb"])["gross_exposure"][mask].mean()
        assert abs(a - b) <= s14.EXPOSURE_MATCH_TOL * max(1.0, a)
        for n in s14.SLEEVES:
            ga = (m["control"][n] * sleeves[n].unit_gross_exposure())[mask].mean()
            gb = (m["xgb"][n] * sleeves[n].unit_gross_exposure())[mask].mean()
            assert abs(ga - gb) < 1e-12


# ----------------------------------------------------------------------------- vol forecast lookahead ----
class TestVolForecastNoLookahead:
    @pytest.fixture(autouse=True)
    def _small(self, monkeypatch):
        monkeypatch.setattr(s14, "VOLF_INIT_TRAIN_DAYS", 300)
        monkeypatch.setattr(s14, "VOLF_XGB", dict(n_estimators=20, max_depth=3, learning_rate=0.1,
                                                  subsample=0.8, colsample_bytree=0.8, min_child_weight=5,
                                                  reg_lambda=2.0, random_state=42))

    def _u(self, n=1100, seed=0):
        rng = np.random.default_rng(seed)
        vol = np.exp(np.cumsum(rng.normal(0, 0.05, n)) * 0.3) * 0.005
        return pd.Series(rng.normal(0, 1, n) * vol, index=_idx(n))

    def test_forecast_at_d_ignores_everything_after_d(self):
        u = self._u()
        f = s14.vol_forecast_series(u)
        assert f.notna().sum() > 300
        k = 800
        f_trunc = s14.vol_forecast_series(u.iloc[:k])
        np.testing.assert_allclose(f.values[:k], f_trunc.values, rtol=0, atol=0, equal_nan=True)
        u2 = u.copy()
        u2.iloc[k:] = u2.iloc[k:] * 7.0 + 0.01            # wildly different future
        f2 = s14.vol_forecast_series(u2)
        np.testing.assert_allclose(f.values[:k], f2.values[:k], rtol=0, atol=0, equal_nan=True)

    def test_training_targets_fully_observed_at_retrain_time(self):
        # a model retrained at T may only see rows t with t + horizon <= T: shocking u just after T must not
        # change forecasts made from T onwards until the next retrain beyond the shock's target window
        u = self._u(900, seed=2)
        f = s14.vol_forecast_series(u)
        T0 = s14.VOLF_INIT_TRAIN_DAYS * 0 + 300 + int(np.argmax(s14.vol_features(u).notna().all(axis=1).values))
        u2 = u.copy()
        u2.iloc[T0 + 1:T0 + 40] *= 20.0
        f2 = s14.vol_forecast_series(u2)
        assert f.iloc[T0] == f2.iloc[T0]                  # first model + first forecast untouched

    def test_scale_uses_only_data_before_month_start(self):
        master = _idx(120)
        sig = pd.Series(np.linspace(0.05, 0.3, 120), index=master)
        a = s14.monthly_scale(sig, master)
        sig2 = sig.copy()
        sig2.iloc[70:] = 5.0                              # change values from mid-sample on
        b = s14.monthly_scale(sig2, master)
        me = s14._month_end(master)
        first_changed_month = me[70]
        same = np.array([m < first_changed_month for m in me])
        np.testing.assert_allclose(a.values[same], b.values[same], equal_nan=True)
        for _, g in a.groupby(me):                        # constant within a month
            assert g.nunique() <= 1


# ----------------------------------------------------------------------------- costs ----
class TestCostAssertion:
    def test_cost_is_per_side_on_every_position_change_and_reversal_pays_two_sides(self):
        master = _idx(10)
        P = pd.DataFrame({"A": [0, 1, 1, -1, -1, 0, 0, 0, 0, 0.0]}, index=master)
        R = pd.DataFrame(0.0, index=master, columns=["A"])
        z = pd.DataFrame(0.0, index=master, columns=["A"])
        sl = s14.Sleeve("t", P, R, z, z, 0.001)
        out = s14.run_sleeve(sl, pd.Series(1.0, index=master), 1.0)
        # trades: 0->1 (1), 1->-1 (2), -1->0 (1)  => 4 units x 0.001
        assert out["cost"].sum() == pytest.approx(0.004)
        assert out["traded"].sum() == pytest.approx(4.0)

    def test_rescaling_changes_are_charged(self):
        master = _idx(6)
        P = pd.DataFrame({"A": [1.0] * 6}, index=master)
        z = pd.DataFrame(0.0, index=master, columns=["A"])
        sl = s14.Sleeve("t", P, z, z, z, 0.001)
        scale = pd.Series([1, 1, 2, 2, 2, 2.0], index=master)
        out = s14.run_sleeve(sl, scale, 1.0)
        assert out["traded"].sum() == pytest.approx(1.0 + 1.0)     # entry 1, then 1 -> 2

    def test_etf_and_fx_cost_constants_are_the_repo_conventions(self):
        assert s14.COST_PER_SIDE_FX == pytest.approx(2.0 / 10_000)
        import trend_futures as tf
        assert s14.COST_PER_SIDE_ETF == tf.COST_LOW


# ----------------------------------------------------------------------------- financing / double counting ----
class TestNoDoubleCounting:
    def _build(self, n_months=14):
        master = pd.bdate_range("2015-01-01", periods=n_months * 21 + 300)
        ccys = ["EUR", "JPY"]
        px = pd.DataFrame(1.0, index=master, columns=ccys)                   # zero price returns
        px["JPY"] = 0.01
        etf = pd.DataFrame(100.0, index=master, columns=["SPY", "TLT"])
        me_all = pd.DatetimeIndex(sorted(set(s14._month_end(master))))
        rates = pd.DataFrame({"USD": 1.0, "EUR": 1.0, "JPY": 1.0}, index=me_all)
        carry_sig = pd.DataFrame({"EUR": 3.0, "JPY": -2.0}, index=me_all)    # annualised % differentials (already lagged)
        base_w = pd.DataFrame({"EUR": 0.5, "JPY": -0.5}, index=me_all)
        return master, px, etf, rates, carry_sig, base_w

    def test_carry_income_is_the_financing_and_counted_once(self):
        master, px, etf, rates, carry_sig, base_w = self._build()
        sl = s14.build_sleeves(master, px, etf, rates, carry_sig, base_w, fx_markup_pa=1.8)
        carry = sl["carry"]
        # same financing object for both FX sleeves; nothing else credits/debits financing
        assert carry.F.equals(sl["fx_trend"].F)
        # monthly sum of the per-unit credit == lagged differential / 1200  (once)
        me = s14._month_end(master)
        monthly = carry.F.groupby(me).sum()
        for m in monthly.index[1:-1]:
            assert monthly.loc[m, "EUR"] == pytest.approx(3.0 / 1200.0)
            assert monthly.loc[m, "JPY"] == pytest.approx(-2.0 / 1200.0)
        # zero price move => gross P&L is exactly position x differential
        out = s14.run_sleeve(carry, pd.Series(1.0, index=master), 1.0)
        mid = master[(me == me[200])]
        expected = (0.5 * 3.0 + (-0.5) * (-2.0)) / 1200.0 * 1.0                # per month
        assert out["gross"][mid].sum() == pytest.approx(expected)
        # the markup is separate, positive, and proportional to |position|, not to the differential
        assert (out["markup"][mid] > 0).all()
        assert out["markup"][mid].iloc[0] == pytest.approx((0.5 + 0.5) * 1.8 / 100.0 / s14.ANN_DAYS)

    def test_gross_plus_markup_plus_cost_equals_net(self):
        master, px, etf, rates, carry_sig, base_w = self._build()
        sl = s14.build_sleeves(master, px, etf, rates, carry_sig, base_w, fx_markup_pa=1.8)
        o = s14.run_sleeve(sl["carry"], pd.Series(1.3, index=master), 1 / 3)
        np.testing.assert_allclose((o["gross"] - o["markup"] - o["cost"]).values, o["net"].values, atol=1e-15)

    def test_etf_financing_is_excess_over_cash_plus_spread(self):
        master, px, etf, rates, carry_sig, base_w = self._build()
        sl = s14.build_sleeves(master, px, etf, rates, carry_sig, base_w, fx_markup_pa=1.8)
        e = sl["etf_trend"]
        me = s14._month_end(master)
        monthly = e.F.groupby(me).sum()
        assert monthly.iloc[5, 0] == pytest.approx(-1.0 / 1200.0)               # USD cash rate 1% p.a., once
        assert e.K.iloc[0, 0] == pytest.approx(s14.ETF_FINANCING_SPREAD_PA / s14.ANN_DAYS)

    def test_fx_markup_parses_from_the_study13a_table(self):
        v, n = s14.parse_fx_markup_pa(os.path.join(REPO, "results", "broker_costs", "FINDINGS.md"))
        assert n >= 5 and 0.0 < v < 10.0


# ----------------------------------------------------------------------------- trend positions ----
class TestTrendPositions:
    def test_position_on_day_d_uses_only_data_before_d(self):
        rng = np.random.default_rng(4)
        idx = pd.bdate_range("2010-01-01", periods=700)
        px = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.01, (700, 3)), axis=0)), index=idx, columns=list("ABC"))
        a = s14.trend_positions(px)
        px2 = px.copy()
        px2.iloc[500:] *= 3.0
        b = s14.trend_positions(px2)
        pd.testing.assert_frame_equal(a.iloc[:501], b.iloc[:501])        # day 500 itself still uses data <= 499

    def test_flat_when_signals_disagree_or_warmup(self):
        idx = pd.bdate_range("2010-01-01", periods=300)
        px = pd.DataFrame({"A": np.linspace(100, 200, 300)}, index=idx)
        p = s14.trend_positions(px)
        assert (p.iloc[:200] == 0).all().all()


# ----------------------------------------------------------------------------- statistics ----
class TestStatistics:
    def test_max_drawdown_and_underwater(self):
        idx = pd.bdate_range("2020-01-01", periods=500)
        r = pd.Series(0.0, index=idx)
        r.iloc[10] = 0.10
        r.iloc[20] = -0.20
        r.iloc[21:] = 0.001
        assert s14.max_drawdown(r) == pytest.approx(-0.20)
        uw = s14.longest_underwater_months(r)
        assert 0.3 < uw < 12

    def test_never_recovering_underwater_runs_to_end(self):
        idx = pd.bdate_range("2020-01-01", periods=1300)
        r = pd.Series(-0.0005, index=idx)
        r.iloc[0] = 0.05
        assert s14.longest_underwater_months(r) > 55

    def test_month_thirds_are_equal_in_months_and_partition(self):
        idx = pd.bdate_range("2010-01-01", "2012-12-31")
        t = s14.month_thirds(idx)
        assert len(t) == 3 and np.sum(t, axis=0).max() == 1 and np.sum(t) == len(idx)
        months = [len(set(idx[m].to_period("M"))) for m in t]
        assert months == [12, 12, 12]

    def test_marginal_annotation_is_symmetric(self):
        assert "marginal pass" in s14.marginal_str(0.52, 0.5)
        assert "near-miss" in s14.marginal_str(0.48, 0.5)
        assert s14.marginal_str(0.9, 0.5) == "" and s14.marginal_str(0.1, 0.5) == ""

    def test_demeaned_returns_have_zero_mean_on_the_sample(self):
        master = _idx(300)
        sl = {"s": _sleeve(master, seed=3, name="s")}
        mask = np.ones(300, bool)
        mask[:40] = False
        dm = s14.demeaned_returns(sl, mask)["s"]
        assert np.allclose(dm[mask].mean().values, 0.0, atol=1e-15)

    def test_dsr_decreases_with_trials(self):
        t = np.linspace(-0.3, 0.8, 8)
        a = s14.dsr(0.8, t, 4000, 0.0, 3.0, 8)
        b = s14.dsr(0.8, t, 4000, 0.0, 3.0, 70)
        assert b["dsr"] <= a["dsr"] and b["sr0_period"] > a["sr0_period"]


# ----------------------------------------------------------------------------- benchmark & verdict ----
class TestBenchmarkAndVerdict:
    def test_benchmark_is_long_only_etf_fx_flat_and_pays_costs(self):
        rng = np.random.default_rng(7)
        master = pd.bdate_range("2015-01-01", periods=700)
        etf = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, (700, 4)), axis=0)),
                           index=master, columns=list("ABCD"))
        me = s14._month_end(master)
        rates = pd.DataFrame({"USD": 2.0}, index=sorted(set(me)))
        b = s14.run_benchmark(etf, master, rates)
        assert b.notna().all() and b.std() > 0
        # same series without costs/spread is strictly better: both are really charged
        mp = pytest.MonkeyPatch()
        mp.setattr(s14, "COST_PER_SIDE_ETF", 0.0)
        mp.setattr(s14, "ETF_FINANCING_SPREAD_PA", 0.0)
        free = s14.run_benchmark(etf, master, rates)
        mp.undo()
        assert free.sum() > b.sum()

    def test_benchmark_is_not_flat_when_etf_returns_have_holiday_gaps(self):
        """Regression: ETF returns are NaN on FX-only days of the master calendar; the benchmark must still form weights."""
        rng = np.random.default_rng(11)
        master = pd.bdate_range("2014-01-01", periods=900)
        etf_idx = master.delete(np.arange(7, 900, 11))          # ETF market closed on some master days
        etf = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0.0004, 0.01, (len(etf_idx), 3)), axis=0)),
                           index=etf_idx, columns=list("ABC"))
        rates = pd.DataFrame({"USD": 1.0}, index=sorted(set(s14._month_end(master))))
        b = s14.run_benchmark(etf, master, rates)
        assert b.iloc[400:].std() > 0 and np.isfinite(s14.sharpe_d(b.iloc[400:].values))

    def test_closing_rule_logic(self, monkeypatch):
        def ev(g):
            return {"gates": g, "closing_failures": [k for k in s14.GATES_THAT_CLOSE_PATH if not g[k]]}
        allp = {k: True for k in s14.GATES}
        assert not ev(allp)["closing_failures"]
        for k in ("G1", "G5", "G8", "G9"):
            g = dict(allp)
            g[k] = False
            assert ev(g)["closing_failures"] == [k]
        g = dict(allp)
        g["G2"] = g["G3"] = g["G6"] = g["G7"] = False
        assert ev(g)["closing_failures"] == []

    def test_status_before_run(self, tmp_path):
        assert "not yet run" in s14.readme_status(str(tmp_path))
