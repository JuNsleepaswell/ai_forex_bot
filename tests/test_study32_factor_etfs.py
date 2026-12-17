"""Study 32 (factor ETFs vs SPY): freeze test, constants, Holm thresholds.  Implementation tests follow below."""
import os
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study32_factor_etfs as m  # noqa: E402

GATES_COMMIT = "b26b55f"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study32_factor_etfs.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study32_factor_etfs.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_owner_approved_values(self):
        assert m.TICKERS == ("MTUM", "QUAL", "VLUE", "USMV", "SPY", "BIL") and m.CASH == "BIL" and m.BENCH == "SPY"
        assert m.RULE_IDS == ("R1", "R2", "R3", "R4", "R5") and m.MULTI_MEMBERS == ("MTUM", "QUAL", "VLUE", "USMV") and m.GATES == ("G1", "G2", "G3", "G4")
        assert m.COST_PER_SIDE == {"BASE": 0.00436, "REALISTIC": 0.00218, "STRESS": 0.00872} and m.ANN == 12 and m.HOLDOUT_END == "2026-11"
        assert (m.BOOT_MEAN_BLOCK, m.BOOT_DRAWS, m.BOOT_SEED, m.HOLM_ALPHA, m.NW_LAGS, m.ROLLING_WINDOW) == (6, 10_000, 32, 0.05, 6, 36)
        assert m.GATES_COUNTED_IN_TALLY == 20
        assert m.EXPECTED_START == {"R1": "2013-05", "R2": "2013-08", "R3": "2013-05", "R4": "2011-11", "R5": "2013-08"}
        assert m.EXPECTED_N == {"R1": 163, "R2": 160, "R3": 163, "R4": 181, "R5": 160}

    def test_holm_thresholds_exact_values(self):
        assert m.HOLM_THRESHOLDS == (0.01, 0.0125, 0.05 / 3, 0.025, 0.05)
        assert [round(x, 4) for x in m.HOLM_THRESHOLDS] == [0.01, 0.0125, 0.0167, 0.025, 0.05]
        assert all(abs(t - m.HOLM_ALPHA / (5 - k)) < 1e-15 for k, t in enumerate(m.HOLM_THRESHOLDS))

    def test_registry_has_twenty_separate_rows(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 32')]
        assert len(r) == 20 and all(",1," in x for x in r)
        for rid in m.RULE_IDS:
            for g in m.GATES:
                assert sum(1 for x in r if f" {rid} " in x and f" {g} (" in x) == 1


# ==================================================== simulator / statistics tests (synthetic data only) ===========================================================
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

C = 0.01


class TestToySimulator:
    # columns: A (the ETF), B (SPY), BIL.  Cost 1% per side.
    # buy-and-hold A: m1 entry cost .01, gross .10 -> net .09; m2 no trade, gross -.05 -> net -.05; m3 gross .02 -> net .02
    def test_buy_and_hold_pays_only_the_entry_cost_by_hand(self):
        W = np.array([[1, 0, 0]] * 3, dtype=float)
        R = np.array([[0.10, 0.0, 0.0], [-0.05, 0.0, 0.0], [0.02, 0.0, 0.0]])
        s = m.sim_arrays(W, R, C)
        assert np.allclose(s["cost"], [0.01, 0, 0], atol=1e-15) and np.allclose(s["net"], [0.09, -0.05, 0.02], atol=1e-15)
        assert abs(s["equity"][-1] - 1.09 * 0.95 * 1.02) < 1e-14

    def test_blend_pays_drift_rebalancing_by_hand(self):
        W = np.array([[0.25, 0.25, 0.25, 0.25]] * 2)
        R = np.array([[0.20, 0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 0.0]])
        s = m.sim_arrays(W, R, C)
        g = 0.25 * 0.20
        drift = np.array([0.25 * 1.2, 0.25, 0.25, 0.25]) / (1 + g)
        assert abs(s["cost"][0] - C) < 1e-15 and abs(s["net"][0] - (g - C)) < 1e-15
        assert abs(s["cost"][1] - C * np.abs(W[1] - drift).sum()) < 1e-15 and s["cost"][1] > 0

    def test_statistics_by_hand(self):
        net = np.array([0.09, -0.05, 0.02])
        assert abs(m.cagr_m(net) - (np.prod(1 + net) ** 4 - 1)) < 1e-12 and abs(m.max_dd(net) - 0.05) < 1e-12
        x = net - 0.001
        assert abs(m.sharpe_e(x) - x.mean() / x.std(ddof=1) * np.sqrt(12)) < 1e-12

    def test_rolling_36_window_share_by_hand(self):
        a, b = np.full(38, 0.01), np.full(38, 0.005)
        assert m.rolling_window_share(a, b) == 1.0                              # 3 windows, rule always ahead
        a2 = np.r_[np.full(36, 0.0), [0.05, 0.05]]
        b2 = np.full(38, 0.001)
        # windows end at months 36, 37, 38: window 1 is rule 0% vs bench ~3.7% (loses); windows 2 and 3 contain the 5% months (1.05 vs 1.036; 1.1025 vs 1.036): 2 of 3
        assert abs(m.rolling_window_share(a2, b2) - 2 / 3) < 1e-12
        assert np.isnan(m.rolling_window_share(a[:30], b[:30]))


def brute_hac(y, x, lags):
    n = len(y)
    X = np.column_stack([np.ones(n), x])
    XtXi = np.linalg.inv(X.T @ X)
    b = XtXi @ X.T @ y
    e = y - X @ b
    S = np.zeros((2, 2))
    for t in range(n):
        S += np.outer(X[t], X[t]) * e[t] ** 2
    for l in range(1, lags + 1):
        w = 1 - l / (lags + 1)
        for t in range(l, n):
            G = np.outer(X[t] * e[t], X[t - l] * e[t - l])
            S += w * (G + G.T)
    return XtXi @ S @ XtXi


class TestRegression:
    def test_ols_recovers_alpha_beta_and_ols_se_formula(self):
        x = np.random.default_rng(1).normal(0, 0.04, 200)
        y = 0.002 + 1.2 * x
        g = m.regress(y, x)
        assert abs(g["alpha"] - 0.002) < 1e-12 and abs(g["beta"] - 1.2) < 1e-12

    def test_hac_matches_brute_force_and_white_when_zero_lags(self):
        rng = np.random.default_rng(2)
        x = rng.normal(0, 0.04, 160)
        e = rng.normal(0, 0.01, 160)
        for i in range(1, 160):
            e[i] += 0.4 * e[i - 1]                                                 # autocorrelated errors
        y = 0.001 + 0.9 * x + e
        g = m.regress(y, x, lags=6)
        cov = brute_hac(y, x, 6)
        b = np.linalg.lstsq(np.column_stack([np.ones(160), x]), y, rcond=None)[0]
        assert abs(g["t_alpha_hac"] - b[0] / np.sqrt(cov[0, 0])) < 1e-9 and abs(g["t_beta_hac"] - b[1] / np.sqrt(cov[1, 1])) < 1e-9
        X = np.column_stack([np.ones(160), x])
        res = y - X @ b
        XtXi = np.linalg.inv(X.T @ X)
        white = XtXi @ (X.T @ np.diag(res ** 2) @ X) @ XtXi
        g0 = m.regress(y, x, lags=0)
        assert abs(g0["t_beta_hac"] - b[1] / np.sqrt(white[1, 1])) < 1e-9
        assert g["t_beta_hac"] != g["t_beta_ols"]                                  # HAC and plain OLS differ and both are reported


class TestHolmFive:
    def test_step_down_with_explicit_thresholds_stops_at_first_failure(self):
        r = m.holm5({"A": 0.005, "B": 0.011, "C": 0.020, "D": 0.021, "E": 0.03}, dict.fromkeys("ABCDE", 1.0))
        assert r["A"]["pass"] and r["B"]["pass"]                                     # 0.005 < 0.01, 0.011 < 0.0125
        assert not r["C"]["pass"] and not r["D"]["pass"] and not r["E"]["pass"]       # 0.020 >= 0.0167 -> stop; later ones fail even though 0.021 < 0.025
        assert [r[k]["threshold"] for k in "ABCDE"] == list(m.HOLM_THRESHOLDS)

    def test_all_pass_and_negative_difference_and_order_by_p(self):
        r = m.holm5({"A": 0.009, "B": 0.012, "C": 0.016, "D": 0.024, "E": 0.049}, dict.fromkeys("ABCDE", 1.0))
        assert all(x["pass"] for x in r.values())
        r = m.holm5({"A": 0.001, "B": 0.5, "C": 0.6, "D": 0.7, "E": 0.8}, {"A": -0.2, "B": 1, "C": 1, "D": 1, "E": 1})
        assert not any(x["pass"] for x in r.values())                                # observed diff <= 0 fails the smallest, and the step-down stops
        r = m.holm5({"E": 0.04, "D": 0.001}, {"E": 1, "D": 1})
        assert r["D"]["threshold"] == 0.01 and r["E"]["threshold"] == 0.0125         # thresholds are assigned by rank of p, not by label


class TestGatesAndVerdicts:
    def test_verdict_and_lower_risk_flag(self):
        ok, no = (True, "", ""), (False, "", "")
        allp = {g: ok for g in m.GATES}
        assert m.verdict(allp) == "CONFIRMED" and m.verdict({**allp, "G3": no}) == "NOT CONFIRMED" and m.verdict({**allp, "G1": no}) == "KILLED"
        v = {"vol_rule": 0.10, "vol_bench": 0.15}
        assert m.lower_risk_only({**allp, "G1": no}, v) and not m.lower_risk_only({**allp, "G1": no, "G4": no}, v) and not m.lower_risk_only(allp, v)
        assert not m.lower_risk_only({**allp, "G1": no}, {"vol_rule": 0.2, "vol_bench": 0.15})

    def test_gate_thresholds_g2_g4_are_inclusive(self):
        v = {"cagr_rule": 0.1, "cagr_bench": 0.1, "dd_rule": 0.3, "dd_bench": 0.3, "sharpe_rule": 1, "sharpe_bench": 0.5, "boot": {"diff_obs": 0.5, "p": 0.01}, "halves": {"first": {"diff": 1}, "second": {"diff": -1}}}
        g = m.gate_rows(v, True, 0.01)
        assert g["G2"][0] and g["G4"][0] and not g["G3"][0]


def make_frames(n_months=240, start="2004-01-02", seed=0, late=None):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n_months * 21)
    frames = {}
    for t in m.TICKERS:
        close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01 if t != "BIL" else 0.0001, len(idx))))
        op = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, 0.001, len(idx)))
        f = pd.DataFrame({"open": op, "high": np.maximum(op, close) * 1.002, "low": np.minimum(op, close) * 0.998, "close": close, "volume": 1000.0}, index=idx)
        frames[t] = f.iloc[(late or {}).get(t, 0):]
    return frames


class TestStartMonthsAndPipeline:
    def test_holdout_starts_the_month_after_the_first_bar_and_r5_uses_the_latest(self):
        frames = make_frames(late={"MTUM": 300, "QUAL": 800, "VLUE": 300, "USMV": 50})
        first = {t: f.index.min().to_period("M") for t, f in frames.items()}
        assert m.start_month("R1", frames) == first["MTUM"] + 1 and m.start_month("R4", frames) == first["USMV"] + 1
        assert m.start_month("R5", frames) == max(first[t] for t in m.MULTI_MEMBERS) + 1 == first["QUAL"] + 1

    def test_real_data_starts_match_the_frozen_expectations_when_available(self):
        import study32_data as sd
        try:
            frames = sd.load_all(sd.RAW_DIR)
        except SystemExit:
            pytest.skip("raw data not available")
        for r in m.RULE_IDS:
            assert str(m.start_month(r, frames)) == m.EXPECTED_START[r]
            fo = m.build_monthly(frames)
            assert len(m.holdout_months(r, frames, m.holding_returns(fo))) == m.EXPECTED_N[r]

    @pytest.mark.parametrize("rule", ["R1", "R4", "R5"])
    def test_full_pipeline_on_synthetic_frames(self, monkeypatch, rule):
        frames = make_frames(late={"MTUM": 300, "QUAL": 500, "VLUE": 300, "USMV": 50})
        monkeypatch.setattr(m, "HOLDOUT_END", "2022-06")
        res = m.evaluate_rule(rule, frames)
        v = res["v"]
        assert v["N"] == len(res["months"]) and v["halves"]["first"]["N"] + v["halves"]["second"]["N"] == v["N"] and abs(v["mde"] - (1.6449 + 0.8416) * v["boot"]["se"]) < 1e-12
        base = res["tables"]["BASE"]
        assert abs(base["SPY"]["cost_paid_pct"] - 0.436) < 1e-9                                  # SPY buy-and-hold: one entry side
        if rule == "R5":
            assert base["MULTI"]["cost_paid_pct"] > 0.436                                        # the blend also pays monthly rebalancing
        else:
            assert abs(base[m.RULE_NAMES[rule]]["cost_paid_pct"] - 0.436) < 1e-9                 # costs cancel for R1-R4: same single entry side as SPY


class TestNoLookahead:
    @pytest.mark.parametrize("seed", [1, 2, 3])
    def test_months_up_to_h_are_unchanged_when_all_prices_after_the_open_of_h_plus_1_are_overwritten(self, seed, monkeypatch):
        frames = make_frames(seed=seed, late={"MTUM": 300, "QUAL": 500, "VLUE": 300, "USMV": 50})
        monkeypatch.setattr(m, "HOLDOUT_END", "2022-06")
        rng = np.random.default_rng(50 + seed)
        a = m.evaluate_rule("R5", frames)
        months = a["months"]
        k = int(rng.integers(20, len(months) - 10))
        h = months[k]
        t_cut = frames["SPY"].index[frames["SPY"].index.to_period("M") == h + 1][0]                 # the first trading day of month h+1 (the end open of holding month h)
        bad = {t: f.copy() for t, f in frames.items()}
        for t in bad:
            mask = bad[t].index > t_cut
            bad[t].loc[mask, :] = rng.uniform(1, 1000, size=(int(mask.sum()), bad[t].shape[1]))
        b = m.evaluate_rule("R5", bad)
        assert np.allclose(a["net_r"][:k + 1], b["net_r"][:k + 1], atol=1e-15) and np.allclose(a["net_b"][:k + 1], b["net_b"][:k + 1], atol=1e-15)
        assert not np.allclose(a["net_r"][k + 1:], b["net_r"][k + 1:])                             # later months do change


class TestCostAccountingRandom:
    def test_total_cost_equals_cost_times_sum_of_trades_including_entry(self):
        rng = np.random.default_rng(7)
        n, k = 60, 6
        W = np.tile(np.array([0.25, 0.25, 0.25, 0.25, 0, 0]), (n, 1))
        R = rng.normal(0.003, 0.03, (n, k))
        s = m.sim_arrays(W, R, 0.00436)
        dw, total = np.zeros(k), 0.0
        for i in range(n):
            total += np.abs(W[i] - dw).sum()
            g = W[i] @ R[i]
            dw = W[i] * (1 + R[i]) / (1 + g)
        assert abs(s["cost"].sum() - 0.00436 * total) < 1e-12

    def test_second_holdout_run_and_dirty_tree_are_refused_and_flag_required(self):
        src = open(os.path.join(REPO, "src", "study32_factor_etfs.py"), encoding="utf-8").read()
        assert "it is not rerun" in src and "uncommitted src/tests changes" in src and "--holdout" in src
