"""Study 30 (crypto trend): freeze test and constants.  Implementation tests are added with the implementation commit."""
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study30_crypto_trend as m  # noqa: E402

GATES_COMMIT = "5938191"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study30_crypto_trend.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study30_crypto_trend.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_owner_approved_values(self):
        assert m.ASSETS == ("BTCUSDT", "ETHUSDT") and m.GATES == ("G1", "G2", "G3", "G4", "G5", "G6") and m.GATES_COUNTED_IN_TALLY == 12
        assert m.DEV == ("2017-08-17", "2021-12-31") and m.HOLDOUT == ("2022-01-01", "2026-11-30") and m.ANN_DAYS == 365
        assert m.COST_PER_SIDE == {"BASE": 0.005, "CHEAP": 0.002, "STRESS": 0.01}
        assert m.RULES == (("SMA", 20), ("SMA", 50), ("SMA", 100), ("TSMOM", 20), ("TSMOM", 50), ("TSMOM", 100))
        assert (m.BOOT_MEAN_BLOCK, m.BOOT_DRAWS, m.BOOT_SEED, m.HOLM_ALPHA) == (20, 10_000, 30, 0.05)
        assert (m.G2_DD_RATIO, m.G3_CAGR_RATIO, m.NULL_MIN_OFFSET, m.NULL_PERCENTILE) == (0.60, 0.50, 180, 95)

    def test_registry_has_twelve_separate_rows(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 30')]
        assert len(r) == 12 and all(",1," in x for x in r)
        for a in m.ASSETS:
            for g in m.GATES:
                assert sum(1 for x in r if f" {a} {g} " in x) == 1


# ==================================================== simulator tests (added with the implementation) ==========================================================
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

# Hand-computed toy.  Opens chosen so the open-to-open returns are exactly +10%, -10%, +10%, 0, +10%, -10%, +10%, +10%.
OPENS = [100.0, 110.0, 99.0, 108.9, 108.9, 119.79, 107.811, 118.5921, 130.45131]
DAYS = pd.date_range("2024-01-01", periods=8)
R_HAND = [0.10, -0.10, 0.10, 0.00, 0.10, -0.10, 0.10, 0.10]
POS_HAND = [0.0, 1.0, 1.0, 0.5, 0.5, 0.0, 0.0, 1.0]
COST_HAND = 0.01
# |change in position| by day: [0, 1, 0, .5, 0, .5, 0, 1]  ->  cost = 0.01 * that = [0, .01, 0, .005, 0, .005, 0, .01]
NET_HAND = [0.0, -0.11, 0.10, -0.005, 0.05, -0.005, 0.0, 0.09]      # pos*r - cost, worked by hand
EQUITY_FACTORS = [1.0, 0.89, 1.10, 0.995, 1.05, 0.995, 1.0, 1.09]


class TestToySimulator:
    def test_open_to_open_returns(self):
        r = m.open_to_open(pd.Series(OPENS, index=pd.date_range("2024-01-01", periods=9)))
        assert np.allclose(r.iloc[:8].values, R_HAND, atol=1e-12) and np.isnan(r.iloc[8])

    def test_daily_returns_costs_and_final_equity_exactly(self):
        sim = m.simulate(pd.Series(POS_HAND, index=DAYS), pd.Series(R_HAND, index=DAYS), COST_HAND)
        assert np.allclose(sim["traded"].values, [0, 1, 0, 0.5, 0, 0.5, 0, 1], atol=1e-15)
        assert np.allclose(sim["cost"].values, [0, 0.01, 0, 0.005, 0, 0.005, 0, 0.01], atol=1e-15)
        assert np.allclose(sim["net"].values, NET_HAND, atol=1e-15)
        assert np.allclose(sim["equity"].values, np.cumprod(EQUITY_FACTORS), atol=1e-14)
        assert abs(sim["equity"].iloc[-1] - 1.0 * 0.89 * 1.10 * 0.995 * 1.05 * 0.995 * 1.0 * 1.09) < 1e-14
        assert abs(sim["cost"].sum() - 0.03) < 1e-15

    def test_stats_on_the_toy(self):
        sim = m.simulate(pd.Series(POS_HAND, index=DAYS), pd.Series(R_HAND, index=DAYS), COST_HAND)
        s = m.stats(sim)
        assert s["N"] == 8 and s["position_changes"] == 4 and abs(s["time_in_market"] - 5 / 8) < 1e-15 and abs(s["total_cost_pct"] - 3.0) < 1e-12
        assert abs(m.max_drawdown(NET_HAND) - (1 - 0.89)) < 1e-12                   # 1.0 -> 0.89 on day 1 is the worst peak-to-trough
        assert abs(m.cagr(NET_HAND) - (np.prod(EQUITY_FACTORS) ** (365 / 8) - 1)) < 1e-9
        x = np.array(NET_HAND)
        assert abs(m.sharpe(NET_HAND) - x.mean() / x.std(ddof=1) * np.sqrt(365)) < 1e-12

    def test_toy_signals_by_hand(self):
        close = pd.Series([10, 11, 12, 11, 10, 9, 10, 12], dtype=float)
        sig = m.rule_signals(close, rules=(("SMA", 3), ("TSMOM", 2)))
        assert sig["SMA3"].tolist() == [0, 0, 1, 0, 0, 0, 1, 1]            # SMA3 at t=2 is 11 < 12; t=3 11.33 > 11; t=6 9.67 < 10; t=7 10.33 < 12
        assert sig["TSMOM2"].tolist() == [0, 0, 1, 0, 0, 0, 0, 1]          # t=3 and t=6 are exactly 0% (not > 0): flat
        ens = m.ensemble_signal(sig)
        assert ens.tolist() == [0, 0, 1, 0, 0, 0, 0.5, 1]
        assert m.to_return_day(ens).tolist()[1:] == [0, 0, 1, 0, 0, 0, 0.5] and np.isnan(m.to_return_day(ens).iloc[0])

    def test_rule_is_flat_until_lookback_exists(self):
        close = pd.Series(np.arange(1.0, 201.0))
        sig = m.rule_signals(close)
        assert sig["SMA100"].iloc[:99].sum() == 0 and sig["SMA100"].iloc[99] == 1
        assert sig["TSMOM100"].iloc[:100].sum() == 0 and sig["TSMOM100"].iloc[100] == 1


def random_bars(n=400, seed=0):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, n)))
    open_ = np.r_[close[0], close[:-1]] * np.exp(rng.normal(0, 0.005, n))
    return pd.DataFrame({"open": open_, "high": np.maximum(open_, close) * 1.01, "low": np.minimum(open_, close) * 0.99, "close": close, "volume": 1.0},
                        index=pd.date_range("2020-01-01", periods=n))


class TestNoLookahead:
    @pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
    def test_positions_up_to_t_ignore_everything_after_close_t(self, seed):
        rng = np.random.default_rng(100 + seed)
        bars = random_bars(seed=seed)
        t = int(rng.integers(120, 380))                       # a random day, after the longest lookback
        a_rules, a_ens, _ = m.strategy_positions(bars)
        bad = bars.copy()
        bad.iloc[t + 1:, :] = rng.uniform(1, 1000, size=bad.iloc[t + 1:, :].shape)       # overwrite every price after close t (open of t+1 included)
        b_rules, b_ens, _ = m.strategy_positions(bad)
        sig_a, sig_b = m.rule_signals(bars["close"]), m.rule_signals(bad["close"])
        assert sig_a.iloc[:t + 1].equals(sig_b.iloc[:t + 1])                              # signals decided at or before close t
        assert m.ensemble_signal(sig_a).iloc[:t + 1].equals(m.ensemble_signal(sig_b).iloc[:t + 1])
        # return-day positions: pos_d is decided at close[d-1]; positions for d <= t+1 use only closes through t
        assert a_ens.iloc[:t + 2].equals(b_ens.iloc[:t + 2])
        assert a_rules.iloc[:t + 2].equals(b_rules.iloc[:t + 2])

    def test_dev_evaluation_never_reads_bars_after_the_dev_end(self):
        bars = random_bars(n=800, seed=9)
        bars.index = pd.date_range("2020-01-01", periods=800)
        d1 = m.evaluate_window(m.dev_bars(bars), "2020-06-01", "2021-12-31")["tables"]
        bad = bars.copy()
        bad.loc[bad.index > pd.Timestamp(m.DEV_BARS_END)] = 5.0                           # destroy everything after the DEV bars
        d2 = m.evaluate_window(m.dev_bars(bad), "2020-06-01", "2021-12-31")["tables"]
        assert d1 == d2


class TestCostAccounting:
    def test_total_cost_is_cost_times_sum_of_position_changes_including_entry(self):
        rng = np.random.default_rng(7)
        pos = pd.Series(rng.choice([0, 1 / 6, 0.5, 1.0], 300), index=pd.date_range("2024-01-01", periods=300))
        r = pd.Series(rng.normal(0, 0.03, 300), index=pos.index)
        for c in m.COST_PER_SIDE.values():
            sim = m.simulate(pos, r, c)
            expect = c * (abs(pos.iloc[0] - 0.0) + pos.diff().abs().iloc[1:].sum())
            assert abs(sim["cost"].sum() - expect) < 1e-12

    def test_constant_position_pays_the_cost_only_once(self):
        r = pd.Series(np.random.default_rng(3).normal(0, 0.02, 100), index=pd.date_range("2024-01-01", periods=100))
        sim = m.simulate(pd.Series(1.0, index=r.index), r, 0.005)
        assert abs(sim["cost"].sum() - 0.005) < 1e-15 and sim["cost"].iloc[0] == 0.005 and (sim["cost"].iloc[1:] == 0).all()
        half = m.simulate(pd.Series(0.5, index=r.index), r, 0.01)
        assert abs(half["cost"].sum() - 0.005) < 1e-15

    def test_flat_series_pays_nothing(self):
        r = pd.Series(0.01, index=pd.date_range("2024-01-01", periods=10))
        sim = m.simulate(pd.Series(0.0, index=r.index), r, 0.01)
        assert sim["cost"].sum() == 0 and (sim["net"] == 0).all()

    def test_benchmark_row_in_evaluate_window_pays_one_entry_cost(self):
        bars = random_bars(n=300, seed=11)
        out = m.evaluate_window(bars, "2020-03-01", "2020-10-01")["tables"]
        for cname, c in m.COST_PER_SIDE.items():
            assert abs(out[cname]["BUY_AND_HOLD"]["total_cost_pct"] - c * 100) < 1e-9 and out[cname]["BUY_AND_HOLD"]["position_changes"] == 1


# ==================================================== holdout machinery tests (synthetic data only) ===========================================================
class TestHoldoutMachinery:
    def test_null_offsets_enumerate_all_admissible(self):
        n = 1000
        k = m.null_offsets(n)
        assert k.min() == 180 and k.max() == n - 180 and len(k) == n - 360 + 1 and (np.diff(k) == 1).all()

    def test_null_is_deterministic_and_unseeded(self):
        rng = np.random.default_rng(1)
        pos, r = rng.choice([0, 0.5, 1.0], 500), rng.normal(0, 0.02, 500)
        a, b = m.circular_null(pos, r, 0.005), m.circular_null(pos, r, 0.005)
        assert len(a) == 500 - 360 + 1 and np.array_equal(a, b)

    def test_shift_preserves_exposure_and_size_distribution(self):
        pos = np.random.default_rng(2).choice([0, 1 / 6, 0.5, 1.0], 400)
        for k in (180, 200, 220):
            s = np.roll(pos, k)
            assert abs(s.mean() - pos.mean()) < 1e-12 and sorted(s) == sorted(pos)

    def test_stationary_bootstrap_shape_block_length_and_seed(self):
        idx = m.stationary_indices(500, 200, 20, np.random.default_rng(5))
        assert idx.shape == (200, 500) and idx.min() >= 0 and idx.max() < 500
        cont = np.mean(np.diff(idx, axis=1) % 500 == 1)             # continuation share ~ 1 - 1/20 (+ chance)
        assert 0.93 < cont < 0.97
        a = m.paired_bootstrap(np.random.default_rng(1).normal(0.001, 0.02, 300), np.random.default_rng(2).normal(0.0, 0.02, 300), draws=2000)
        b = m.paired_bootstrap(np.random.default_rng(1).normal(0.001, 0.02, 300), np.random.default_rng(2).normal(0.0, 0.02, 300), draws=2000)
        assert a == b and 0 <= a["p"] <= 1

    def test_bootstrap_identical_series_gives_zero_diff_and_large_p(self):
        x = np.random.default_rng(3).normal(0.0005, 0.02, 300)
        o = m.paired_bootstrap(x, x.copy(), draws=2000)
        assert o["diff_obs"] == 0 and o["p"] > 0.5

    def test_holm_step_down(self):
        r = m.holm_g1({"A": 0.01, "B": 0.04}, {"A": 0.3, "B": 0.2})
        assert r["A"]["pass"] and r["B"]["pass"]                       # 0.01 < 0.025 and 0.04 < 0.05
        r = m.holm_g1({"A": 0.03, "B": 0.04}, {"A": 0.3, "B": 0.2})
        assert not r["A"]["pass"] and not r["B"]["pass"]               # smaller fails 0.025 -> both fail
        r = m.holm_g1({"A": 0.01, "B": 0.06}, {"A": 0.3, "B": 0.2})
        assert r["A"]["pass"] and not r["B"]["pass"]
        r = m.holm_g1({"A": 0.001, "B": 0.5}, {"A": -0.3, "B": 0.2})
        assert not r["A"]["pass"]                                      # negative observed difference cannot pass

    def test_verdict_and_flag_logic(self):
        ok = (True, "", "")
        no = (False, "", "")
        allp = {g: ok for g in m.GATES}
        assert m.verdict(allp) == "CONFIRMED"
        assert m.verdict({**allp, "G5": no}) == "NOT CONFIRMED"
        assert m.verdict({**allp, "G1": no}) == "KILLED"
        assert m.drawdown_reduction_only({**allp, "G1": no}) and not m.drawdown_reduction_only({**allp, "G1": no, "G2": no}) and not m.drawdown_reduction_only(allp)

    def test_g3_rule_when_buyhold_cagr_not_positive(self):
        v = {"cagr_bh": -0.1, "cagr_ens": -0.05, "dd_ens": .3, "dd_bh": .6, "sharpe_ens": 1, "sharpe_bh": .5, "sharpe_ens_stress": 1, "sharpe_bh_stress": .5, "null_p95": .5, "null_n": 10,
             "boot": {"diff_obs": .5, "p": .01}, "halves": {"first": {"diff": 1}, "second": {"diff": 1}}}
        assert m.gate_rows(v, True)["G3"][0]
        v["cagr_ens"] = -0.2
        assert not m.gate_rows(v, True)["G3"][0]
        v.update(cagr_bh=0.4, cagr_ens=0.19)
        assert not m.gate_rows(v, True)["G3"][0]
        v["cagr_ens"] = 0.2
        assert m.gate_rows(v, True)["G3"][0]

    def test_holdout_asset_on_synthetic_bars_runs_and_halves_start_in_cash(self):
        n = 1400
        bars = random_bars(n=n, seed=21)
        bars.index = pd.date_range("2019-03-01", periods=n)
        res = m.holdout_asset(bars)
        v = res["v"]
        assert v["N"] == len(res["days"]) and v["halves"]["first"]["N"] + v["halves"]["second"]["N"] == v["N"]
        assert v["null_n"] == v["N"] - 360 + 1 and abs(v["mde"] - (1.6449 + 0.8416) * v["boot"]["se"]) < 1e-12

    def test_holdout_guard_refuses_a_second_run(self):
        src = open(os.path.join(REPO, "src", "study30_crypto_trend.py"), encoding="utf-8").read()
        assert "it is not rerun" in src and "uncommitted src/tests changes" in src
