"""Study 31 (published monthly rules): freeze test and constants.  Implementation tests follow below."""
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study31_published_rules as m  # noqa: E402

GATES_COMMIT = "89c6a63"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study31_published_rules.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study31_published_rules.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_owner_approved_values(self):
        assert m.TICKERS == ("SPY", "EFA", "IEF", "VNQ", "GSG", "ACWX", "AGG", "BIL") and m.CASH == "BIL"
        assert m.R2_ASSETS == ("SPY", "EFA", "IEF", "VNQ", "GSG") and (m.R3_US, m.R3_FOREIGN, m.R3_BOND) == ("SPY", "ACWX", "AGG")
        assert (m.SMA_MONTHS, m.GEM_LOOKBACK, m.ANN) == (10, 12, 12)
        assert m.HOLDOUT_START == {"R1": "2007-07", "R2": "2007-07", "R3": "2015-01"} and m.HOLDOUT_END == "2026-11"
        assert m.COST_PER_SIDE == {"BASE": 0.00436, "REALISTIC": 0.00218, "STRESS": 0.00872}
        assert (m.BOOT_MEAN_BLOCK, m.BOOT_DRAWS, m.BOOT_SEED, m.HOLM_ALPHA) == (6, 10_000, 31, 0.05)
        assert (m.G2_DD_RATIO, m.G3_CAGR_RATIO, m.NULL_MIN_OFFSET, m.NULL_PERCENTILE) == (0.60, 0.75, 24, 95)
        assert m.GATES == ("G1", "G2", "G3", "G4", "G5", "G6") and m.GATES_COUNTED_IN_TALLY == 18

    def test_registry_has_eighteen_separate_rows(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 31')]
        assert len(r) == 18 and all(",1," in x for x in r)
        for rid in m.RULE_IDS:
            for g in m.GATES:
                assert sum(1 for x in r if f" {rid} " in x and f" {g} (" in x) == 1


# ==================================================== simulator / rule tests (synthetic data only) =============================================================
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

C = 0.01


class TestToySimulator:
    # columns: SPY, AGG, BIL.  Hand computation (cost 1% per side):
    #  m1 SPY=1: entry trade 1 -> cost .01, gross .10, net .09; m2 SPY->BIL: trade |0-1|+|1-0| = 2 -> .02, gross .005, net -.015;
    #  m3 BIL held: no trade, net .005; m4 BIL->AGG: trade 2 -> .02, gross .02, net 0.0
    W = np.array([[1, 0, 0], [0, 0, 1], [0, 0, 1], [0, 1, 0]], dtype=float)
    R = np.array([[0.10, 0.0, 0.005], [-0.10, 0.01, 0.005], [0.0, 0.0, 0.005], [0.0, 0.02, 0.005]])

    def test_net_cost_and_equity_by_hand(self):
        s = m.sim_arrays(self.W, self.R, C)
        assert np.allclose(s["traded"], [1, 2, 0, 2], atol=1e-15) and np.allclose(s["cost"], [0.01, 0.02, 0, 0.02], atol=1e-15)
        assert np.allclose(s["net"], [0.09, -0.015, 0.005, 0.0], atol=1e-15)
        assert abs(s["equity"][-1] - 1.09 * 0.985 * 1.005 * 1.0) < 1e-14 and abs(s["cost"].sum() - 0.05) < 1e-15

    def test_spy_to_cash_costs_two_sides_and_unchanged_position_costs_nothing(self):
        s = m.sim_arrays(self.W[:3], self.R[:3], C)
        assert abs(s["cost"][1] - 2 * C) < 1e-15 and s["cost"][2] == 0

    def test_drift_rebalance_cost_by_hand(self):
        W = np.array([[0.5, 0.5, 0.0]] * 2)
        R = np.array([[0.20, 0.0, 0.0], [0.0, 0.0, 0.0]])
        s = m.sim_arrays(W, R, C)
        drift = np.array([0.5 * 1.2 / 1.1, 0.5 / 1.1, 0.0])
        assert abs(s["cost"][0] - C) < 1e-15 and abs(s["cost"][1] - C * np.abs(W[1] - drift).sum()) < 1e-15 and abs(s["net"][0] - (0.10 - C)) < 1e-15

    def test_weights_must_sum_to_one(self):
        with pytest.raises(ValueError):
            m.sim_arrays(np.array([[0.5, 0.0, 0.0]]), np.zeros((1, 3)), C)

    def test_statistics_by_hand(self):
        net = np.array([0.09, -0.015, 0.005, 0.0])
        assert abs(m.cagr_m(net) - (np.prod(1 + net) ** 3 - 1)) < 1e-12 and abs(m.max_dd(net) - 0.015) < 1e-12
        x = net - 0.002
        assert abs(m.sharpe_e(x) - x.mean() / x.std(ddof=1) * np.sqrt(12)) < 1e-12
        assert abs(m.worst_12m(np.array([-0.1] + [0.0] * 11 + [0.2])) - (-0.1)) < 1e-12


def monthly_closes(vals, start="2020-01"):
    idx = pd.period_range(start, periods=len(vals), freq="M")
    return pd.DataFrame({t: np.array(vals, dtype=float) for t in m.TICKERS}, index=idx)


class TestSignalsByHand:
    def test_faber_includes_current_month_strict_greater_and_tie_is_cash(self):
        lc = monthly_closes([100.0] * 9 + [110.0])                        # SMA of 10 = 101, close 110 > 101
        inv, ok = m.faber_invested(lc, ["SPY"])
        assert bool(inv["SPY"].iloc[-1]) and not inv["SPY"].iloc[:9].any() and ok["SPY"].iloc[9] and not ok["SPY"].iloc[8]
        tie = monthly_closes([100.0] * 10)
        assert not m.faber_invested(tie, ["SPY"])[0]["SPY"].iloc[-1]       # price == SMA -> cash
        below = monthly_closes([100.0] * 9 + [90.0])
        assert not m.faber_invested(below, ["SPY"])[0]["SPY"].iloc[-1]

    def test_r1_weights_are_dated_to_the_following_holding_month(self):
        lc = monthly_closes([100.0] * 9 + [110.0] + [120.0] * 3)
        W, ok = m.weights_r1(lc)
        assert W.index[0] == lc.index[0] + 1 and W.loc[lc.index[9] + 1, "SPY"] == 1.0 and W.loc[lc.index[9] + 1, "BIL"] == 0.0
        assert W.loc[lc.index[8] + 1, "BIL"] == 1.0 and not ok.loc[lc.index[8] + 1]

    def test_r2_sleeves_are_independent_twenty_percent(self):
        lc = monthly_closes([100.0] * 10)
        for a in ("SPY", "IEF"):
            lc.loc[lc.index[-1], a] = 130.0                               # two sleeves above their SMA
        W, ok = m.weights_r2(lc)
        row = W.loc[lc.index[-1] + 1]
        assert abs(row["SPY"] - 0.2) < 1e-12 and abs(row["IEF"] - 0.2) < 1e-12 and row["EFA"] == 0 and abs(row["BIL"] - 0.6) < 1e-12 and abs(row.sum() - 1) < 1e-12

    def test_gem_order_and_ties(self):
        n = 14
        lc = monthly_closes([100.0] * n)
        def setlast(spy, acwx, bil):
            x = lc.copy()
            x.loc[x.index[-1], ["SPY", "ACWX", "BIL"]] = [spy, acwx, bil]
            return m.weights_r3(x)[0].loc[x.index[-1] + 1]
        assert setlast(120, 150, 101)["SPY"] == 0 and setlast(120, 150, 101)["ACWX"] == 1          # SPY beats cash, ACWX stronger
        assert setlast(150, 120, 101)["SPY"] == 1                                                  # SPY stronger
        assert setlast(150, 150, 101)["SPY"] == 1                                                  # tie -> SPY
        assert setlast(101, 150, 101)["AGG"] == 1                                                  # SPY return == cash return -> AGG (<=)
        assert setlast(90, 150, 101)["AGG"] == 1 and setlast(90, 150, 101)["ACWX"] == 0            # absolute momentum first: bonds even if ACWX is strong
        assert not m.weights_r3(monthly_closes([100.0] * 12))[1].iloc[-1]                          # 12 closes give no 12-month return yet


def make_frames(n_months=150, start="2004-01-02", seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n_months * 21)
    frames = {}
    for i, t in enumerate(m.TICKERS):
        close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01 if t != "BIL" else 0.0001, len(idx))))
        op = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, 0.001, len(idx)))
        frames[t] = pd.DataFrame({"open": op, "high": np.maximum(op, close) * 1.002, "low": np.minimum(op, close) * 0.998, "close": close, "volume": 1000.0}, index=idx)
    return frames


class TestNoLookahead:
    @pytest.mark.parametrize("seed", [1, 2, 3])
    def test_weights_through_the_next_holding_month_ignore_all_prices_after_month_end_t(self, seed):
        frames = make_frames(seed=seed)
        fo, lc = m.build_monthly(frames)
        rng = np.random.default_rng(100 + seed)
        t = lc.index[int(rng.integers(30, len(lc) - 8))]                      # a random signal month
        t_end = frames["SPY"].index[frames["SPY"].index.to_period("M") == t][-1]
        bad = {k: v.copy() for k, v in frames.items()}
        for k in bad:
            mask = bad[k].index > t_end
            bad[k].loc[mask, :] = rng.uniform(1, 1000, size=(int(mask.sum()), bad[k].shape[1]))      # overwrite every price after the month-end close, incl. the next opens
        fo2, lc2 = m.build_monthly(bad)
        for rule in m.RULE_IDS:
            Wa, _ = m.WEIGHTS[rule](lc)
            Wb, _ = m.WEIGHTS[rule](lc2)
            assert Wa.loc[:t + 1].equals(Wb.loc[:t + 1]), rule                     # positions through holding month t+1 unchanged
        assert not m.holding_returns(fo).loc[t + 1].equals(m.holding_returns(fo2).loc[t + 1])    # the RETURNS of course do change


class TestCostAccountingRandom:
    def test_total_cost_equals_cost_times_sum_of_trades_including_entry(self):
        rng = np.random.default_rng(7)
        n, k = 60, 8
        W = np.zeros((n, k))
        for i in range(n):
            W[i, rng.integers(0, k)] = 1.0
        R = rng.normal(0.003, 0.03, (n, k))
        for c in m.COST_PER_SIDE.values():
            s = m.sim_arrays(W, R, c)
            dw, total = np.zeros(k), 0.0
            for i in range(n):
                total += np.abs(W[i] - dw).sum()
                g = W[i] @ R[i]
                dw = W[i] * (1 + R[i]) / (1 + g)
            assert abs(s["cost"].sum() - c * total) < 1e-12

    def test_constant_single_asset_pays_only_the_entry_cost(self):
        W = np.zeros((24, 8))
        W[:, 0] = 1.0
        s = m.sim_arrays(W, np.random.default_rng(1).normal(0, 0.03, (24, 8)), 0.00436)
        assert abs(s["cost"].sum() - 0.00436) < 1e-15 and s["cost"][0] == 0.00436 and (s["cost"][1:] == 0).all()


class TestGateMachinery:
    def test_null_offsets_counts(self):
        assert len(m.null_offsets(233)) == 186 and len(m.null_offsets(143)) == 96 and m.null_offsets(143).min() == 24 and m.null_offsets(143).max() == 119

    def test_holm_three_rules(self):
        r = m.holm({"A": 0.01, "B": 0.02, "C": 0.20}, {"A": 1, "B": 1, "C": 1})
        assert r["A"]["pass"] and r["B"]["pass"] and not r["C"]["pass"]            # 0.01 < .05/3; 0.02 < .05/2; 0.20 >= .05
        r = m.holm({"A": 0.02, "B": 0.03, "C": 0.04}, {"A": 1, "B": 1, "C": 1})
        assert not any(x["pass"] for x in r.values())                               # smallest 0.02 >= 0.05/3 -> all fail
        r = m.holm({"A": 0.001, "B": 0.5, "C": 0.6}, {"A": -0.1, "B": 1, "C": 1})
        assert not r["A"]["pass"]                                                  # negative observed difference

    def test_verdict_and_flag(self):
        ok, no = (True, "", ""), (False, "", "")
        allp = {g: ok for g in m.GATES}
        assert m.verdict(allp) == "CONFIRMED" and m.verdict({**allp, "G5": no}) == "NOT CONFIRMED" and m.verdict({**allp, "G1": no}) == "KILLED"
        assert m.drawdown_reduction_only({**allp, "G1": no}) and not m.drawdown_reduction_only({**allp, "G1": no, "G2": no})

    def test_g3_rule(self):
        v = {"cagr_bench": -0.1, "cagr_rule": -0.05, "dd_rule": .3, "dd_bench": .6, "sharpe_rule": 1, "sharpe_bench": .5, "sharpe_rule_stress": 1, "sharpe_bench_stress": .5, "null_p95": .5, "null_n": 10,
             "boot": {"diff_obs": .5, "p": .01}, "halves": {"first": {"diff": 1}, "second": {"diff": 1}}}
        assert m.gate_rows(v, True)["G3"][0]
        v.update(cagr_bench=0.4, cagr_rule=0.29)
        assert not m.gate_rows(v, True)["G3"][0]
        v["cagr_rule"] = 0.31
        assert m.gate_rows(v, True)["G3"][0]

    @pytest.mark.parametrize("rule", ["R1", "R2", "R3"])
    def test_full_pipeline_on_synthetic_frames(self, monkeypatch, rule):
        frames = make_frames(n_months=150)
        monkeypatch.setattr(m, "HOLDOUT_START", {"R1": "2010-01", "R2": "2010-01", "R3": "2010-01"})
        monkeypatch.setattr(m, "HOLDOUT_END", "2015-12")
        res = m.evaluate_rule(rule, frames)
        v = res["v"]
        assert v["N"] == len(res["months"]) and v["halves"]["first"]["N"] + v["halves"]["second"]["N"] == v["N"]
        assert v["null_n"] == v["N"] - 48 + 1 and abs(v["mde"] - (1.6449 + 0.8416) * v["boot"]["se"]) < 1e-12
        assert set(res["tables"]) == {"BASE", "REALISTIC", "STRESS"} and "60/40 (report-only)" in res["tables"]["BASE"]
        bc = res["tables"]["BASE"]["BENCHMARK"]["cost_paid_pct"]
        assert (bc > 0.436) if rule == "R2" else abs(bc - 0.436) < 1e-9                      # R2 benchmark: entry plus drift rebalancing; SPY buy-and-hold: entry only

    def test_second_holdout_run_and_dirty_tree_are_refused_and_flag_required(self):
        src = open(os.path.join(REPO, "src", "study31_published_rules.py"), encoding="utf-8").read()
        assert "it is not rerun" in src and "uncommitted src/tests changes" in src and "--holdout" in src
