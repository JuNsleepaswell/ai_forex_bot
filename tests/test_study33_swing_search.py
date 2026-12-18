"""Study 33 (cost-first FX D1 swing search): freeze test, constants, signals, simulator (hand-computed toy trades), no-lookahead, cost accounting, null, bootstrap, Holm, gates."""
import os
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study27_asian_sweep as s27  # noqa: E402
import study33_swing_search as m  # noqa: E402

GATES_COMMIT = "513bb60"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"
IMPL_MARK = "# IMPLEMENTATION (added after"


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study33_swing_search.py"], cwd=REPO, capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study33_swing_search.py"), encoding="utf-8").read()
        n = lambda t: t.replace("\r\n", "\n").strip()  # noqa: E731
        cut = lambda s: s[s.index(KEY):s.rindex("# ====", 0, s.index(IMPL_MARK))]  # noqa: E731
        assert n(cut(old)) == n(cut(new))

    def test_owner_approved_values(self):
        assert m.FX_PAIRS == ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD") and m.GOLD == "XAUUSD" and m.CANDIDATES == ("C1", "C2", "C3", "C4", "C5")
        assert (m.SL_ATR_MULT, m.TP_R_MULT, m.MAX_HOLD_BARS, m.ATR_BARS, m.COST_BUDGET_FRAC) == (1.5, 2.0, 20, 14, 0.05)
        assert (m.BOOT_DRAWS, m.BOOT_SEED, m.NULL_DRAWS, m.NULL_SEED, m.NULL_PERCENTILE, m.MIN_TRADES_HOLDOUT, m.COST_MULT_G4) == (10_000, 33, 1000, 33, 95, 100, 2.0)
        assert m.GATES_COUNTED_IN_TALLY == 20 and abs(m.THEORETICAL_WIN_RATE - 1 / 3) < 1e-12 and m.COMMISSION_USD_PER_LOT_RT == 4.0
        assert m.WINDOWS == {"DEV": ("2010-01-04", "2019-12-31"), "HOLDOUT": ("2020-01-02", "2026-12-14")}
        assert pd.Timestamp(m.WINDOWS["DEV"][1]) < pd.Timestamp(m.WINDOWS["HOLDOUT"][0])

    def test_holm_thresholds_exact(self):
        assert m.HOLM_THRESHOLDS == (0.01, 0.0125, 0.05 / 3, 0.025, 0.05) and all(abs(t - 0.05 / (5 - k)) < 1e-15 for k, t in enumerate(m.HOLM_THRESHOLDS))

    def test_frozen_cost_tables_equal_the_study27_tables_used_by_cost_price(self):
        for tk in m.FX_PAIRS + (m.GOLD,):
            assert m.RT_COST_POINTS[tk] == s27.RT_COST_POINTS[tk] and m.POINT_SIZE[tk] == s27.POINT_SIZE[tk] and m.LOT_UNITS[tk] == s27.LOT_UNITS[tk]
        assert m.QUOTE_NOT_USD == s27.QUOTE_NOT_USD and m.COMMISSION_USD_PER_LOT_RT == s27.COMMISSION_USD_PER_LOT_RT

    def test_registry_has_twenty_separate_rows(self):
        rows = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().replace("\r\n", "\n").split("\n")
        r = [x for x in rows if x.startswith('"Study 33')]
        assert len(r) == 20 and all(",1," in x for x in r)
        for c in m.CANDIDATES:
            for g in m.GATES:
                assert sum(1 for x in r if f" {c} " in x and f" {g} (" in x) == 1


# ------------------------------------------------------------------ helpers -----------------------------------------------------------------------------------------
FAKE_S17 = SimpleNamespace(CARRY_CCY={"EURUSD": "EUR", "USDJPY": "JPY"}, CARRY_SIGN={"EURUSD": 1.0, "USDJPY": -1.0, "XAUUSD": 0.0})


def ctx(carry_eur=0.0, markup=0.0):
    me = pd.date_range("2010-01-31", periods=250, freq="ME")
    sig = pd.DataFrame({"EUR": carry_eur, "JPY": 0.0}, index=me)
    return m.Ctx(sig, markup, FAKE_S17)


def toy(n=40, start="2020-01-06", price=1.10):
    idx = pd.bdate_range(start, periods=n)
    O = np.full(n, price); H = O + 0.0005; L = O - 0.0005; C = O.copy()
    df = pd.DataFrame({"Open": O, "High": H, "Low": L, "Close": C}, index=idx)
    return df


def P_of(df):
    return m.prep(df)


class TestSimulatorToy:
    # EURUSD: spread 6.00 points x 1e-5 = 6e-5, commission 4/100000 = 4e-5 -> sc = 1.0e-4 exactly.  Entry bar k=2, entry open 1.10, sd = 0.0020 (stop 1.098, target 1.104).
    def base(self):
        df = toy()
        return df.copy()

    def test_take_profit_hit_with_swap_by_hand(self):
        df = self.base()
        df.iloc[4, df.columns.get_loc("High")] = 1.1045                              # bar k+2 touches the target 1.104
        P = P_of(df)
        c = ctx(carry_eur=3.0, markup=1.0)                                            # long EURUSD: (+1 x 3.0 - 1.0) = +2.0 % p.a. credit
        t = m.sim_trade("EURUSD", P, 2, 1, 0.0020, c)
        days = 3                                                                      # bars k, k+1, k+2 are Wed..Fri -> (Fri - Wed) + 1 = 3 calendar days
        fin = 2.0 / 100 * days / 365 * 1.10
        assert t["reason"] == "target" and t["xb"] == 4 and t["days"] == days and abs(t["exit"] - 1.104) < 1e-12
        assert abs(t["gross"] - 0.004) < 1e-12 and abs(t["sc"] - 1.0e-4) < 1e-15 and abs(t["fin"] - fin) < 1e-15
        assert abs(t["R"] - (0.004 - 1.0e-4 + fin) / 0.0020) < 1e-12

    def test_stop_loss_hit_short_with_paid_swap_and_g4_doubling(self):
        df = self.base()
        df.iloc[3, df.columns.get_loc("High")] = 1.1025                              # short: stop = 1.10 + 0.002 = 1.102 hit in bar k+1
        P = P_of(df)
        c = ctx(carry_eur=3.0, markup=1.0)                                            # short: (-1 x 3.0 - 1.0) = -4.0 % p.a. PAID
        t = m.sim_trade("EURUSD", P, 2, -1, 0.0020, c)
        days = 2
        fin = -4.0 / 100 * days / 365 * 1.10
        assert t["reason"] == "stop" and t["xb"] == 3 and t["days"] == days and abs(t["exit"] - 1.102) < 1e-12
        assert abs(t["gross"] + 0.002) < 1e-12 and abs(t["fin"] - fin) < 1e-15 and fin < 0
        assert abs(t["R"] - (-0.002 - 1.0e-4 + fin) / 0.0020) < 1e-12
        assert abs(t["R2"] - (-0.002 - 2.0e-4 + 2 * fin) / 0.0020) < 1e-12            # spread, commission and PAID swap doubled

    def test_swap_credit_is_not_doubled_in_g4(self):
        df = self.base()
        df.iloc[3, df.columns.get_loc("Low")] = 1.0975                               # long: stop 1.098 hit
        t = m.sim_trade("EURUSD", P_of(df), 2, 1, 0.0020, ctx(carry_eur=3.0, markup=1.0))
        assert t["fin"] > 0 and abs(t["R2"] - (-0.002 - 2.0e-4 + t["fin"]) / 0.0020) < 1e-12

    def test_time_exit_at_close_of_20th_bar_and_days_held(self):
        df = self.base()
        P = P_of(df)
        t = m.sim_trade("EURUSD", P, 2, 1, 0.0020, ctx())
        last = 2 + m.MAX_HOLD_BARS - 1
        assert t["reason"] == "time" and t["xb"] == last and t["exit"] == P.C[last]
        assert t["days"] == (P.dates[last] - P.dates[2]).days + 1 and abs(t["gross"]) < 1e-12 and abs(t["R"] + 1.0e-4 / 0.0020) < 1e-12

    def test_same_bar_stop_and_target_stop_first(self):
        df = self.base()
        df.iloc[3, df.columns.get_loc("High")] = 1.105
        df.iloc[3, df.columns.get_loc("Low")] = 1.097                                # the same bar reaches target 1.104 and stop 1.098
        t = m.sim_trade("EURUSD", P_of(df), 2, 1, 0.0020, ctx())
        assert t["reason"] == "stop" and abs(t["exit"] - 1.098) < 1e-12

    def test_gap_fills(self):
        df = self.base()
        df.iloc[3, df.columns.get_loc("Open")] = 1.095; df.iloc[3, df.columns.get_loc("Low")] = 1.094
        t = m.sim_trade("EURUSD", P_of(df), 2, 1, 0.0020, ctx())
        assert t["reason"] == "stop" and abs(t["exit"] - 1.095) < 1e-12                # stop fills at the worse of stop and open

    def test_jpy_commission_is_converted_with_the_entry_price(self):
        df = toy(price=150.0)
        t = m.sim_trade("USDJPY", P_of(df), 2, 1, 0.50, ctx())
        assert abs(t["sc"] - (9.29e-3 + 4.0 / 100_000 * 150.0)) < 1e-12

    def test_pip_sizes(self):
        assert m.pip_size("EURUSD") == pytest.approx(1e-4) and m.pip_size("USDJPY") == pytest.approx(0.01) and m.pip_size("XAUUSD") == pytest.approx(0.1)


def walk(n=700, seed=1, drift=0.0004):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2012-01-02", periods=n)
    c = 1.10 * np.exp(np.cumsum(rng.normal(drift, 0.006, n)))
    o = np.r_[c[0], c[:-1]] * (1 + rng.normal(0, 0.0005, n))
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.003, n)))
    l = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.003, n)))
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c}, index=idx)


class TestSignals:
    @pytest.mark.parametrize("c", ["C1", "C2", "C3", "C5"])
    def test_mirror_symmetry(self, c):
        df = walk(900, 3)
        mir = df.copy()
        for col in ("Open", "High", "Low", "Close"):
            mir[col] = 2 * 1.10 - df[col]
        mir["High"], mir["Low"] = 2 * 1.10 - df["Low"], 2 * 1.10 - df["High"]
        a, b = m.SIGNALS[c](P_of(df)), m.SIGNALS[c](P_of(mir))
        assert a.any() and np.array_equal(a, -b)

    def test_c2_breakout_by_hand(self):
        idx = pd.bdate_range("2020-01-01", periods=70)
        c = np.full(70, 100.0); c[60] = 101.0; c[65] = 99.0                          # bar 60 breaks above the prior 55 closes, bar 65 breaks below
        df = pd.DataFrame({"Open": c, "High": c + 0.1, "Low": c - 0.1, "Close": c}, index=idx)
        s = m.c2_signals(P_of(df))
        assert s[60] == 1 and s[65] == -1 and s[59] == 0 and s[:55].sum() == 0 and np.count_nonzero(s) == 2

    def test_c1_pullback_by_hand(self):
        n = 260
        idx = pd.bdate_range("2019-01-01", periods=n)
        c = 100 + np.arange(n) * 0.5                                                 # steady uptrend: close > SMA20, SMA50 > SMA200
        c[240] = c[239] - 8.0                                                        # dips below SMA20 ...
        c[241] = c[239] + 0.5                                                        # ... and closes back above it
        df = pd.DataFrame({"Open": c, "High": c + 0.2, "Low": c - 0.2, "Close": c}, index=idx)
        s = m.c1_signals(P_of(df))
        assert s[241] == 1 and s[240] == 0 and np.count_nonzero(s[:240]) == 0

    def test_c3_uses_week_end_bars_and_sign_of_12_week_return(self):
        idx = pd.bdate_range("2020-01-06", periods=140)                             # Mon-start, 28 full weeks
        c = 100 * np.exp(np.arange(140) * 0.001)
        df = pd.DataFrame({"Open": c, "High": c * 1.001, "Low": c * 0.999, "Close": c}, index=idx)
        s = m.c3_signals(P_of(df))
        fri = [i for i in range(139) if idx[i].dayofweek == 4]
        assert set(np.flatnonzero(s)) == set(fri[m.MOMENTUM_WEEKS:]) and all(s[i] == 1 for i in np.flatnonzero(s))
        s2 = m.c3_signals(P_of(df.assign(**{col: 200 - df[col] for col in df.columns})))
        assert all(v == -1 for v in s2[np.flatnonzero(s2)]) and np.count_nonzero(s2) == np.count_nonzero(s)

    def test_c5_range_extremes(self):
        n = 120
        idx = pd.bdate_range("2020-01-01", periods=n)
        c = 100 + np.sin(np.arange(n) * 0.9) * 0.5
        df = pd.DataFrame({"Open": c, "High": c + 1.0, "Low": c - 1.0, "Close": c}, index=idx)
        s = m.c5_signals(P_of(df))
        P = P_of(df)
        for t in np.flatnonzero(s):
            assert abs(P.slope50[t]) < 0.5 * P.atr[t] and (s[t] == -1) == (P.C[t] >= P.hi20[t])

    @pytest.mark.parametrize("c", ["C1", "C2", "C3", "C5"])
    def test_no_lookahead_signals_do_not_change_when_later_prices_change(self, c):
        df = walk(900, 5)
        full = m.SIGNALS[c](P_of(df))
        for cut in (400, 555, 700):
            bad = df.copy()
            rng = np.random.default_rng(cut)
            bad.iloc[cut + 1:, :] = rng.uniform(0.5, 3.0, size=bad.iloc[cut + 1:, :].shape)
            sb = m.SIGNALS[c](P_of(bad))
            lim = cut if c != "C3" else cut - 1                                      # a week-end bar needs the NEXT bar's date (calendar, not price) -- the cut bar itself is excluded
            assert np.array_equal(full[:lim + 1], sb[:lim + 1])


class TestRunCandidate:
    def fx_frame(self):
        return walk(1500, 11)

    def test_one_position_per_pair_and_ignored_signals_counted(self):
        df = self.fx_frame()
        P = P_of(df)
        sig = np.zeros(len(df), dtype=np.int8)
        sig[300:320] = 1                                                            # a signal every day for 20 days
        tr, rej = m.run_candidate("C2", "EURUSD", P, "DEV", ctx(), budget=False, sig=sig)
        assert len(tr) >= 1 and all(tr[i + 1]["k"] > tr[i]["xb"] for i in range(len(tr) - 1))
        assert rej[("EURUSD", "long", "position_open")] == 20 - len(tr) or sum(v for k, v in rej.items() if k[2] == "position_open") == 20 - len(tr)

    def test_cost_budget_rejects_when_spread_plus_commission_exceeds_5pct_of_sd(self):
        df = self.fx_frame()
        P = P_of(df)
        sig = np.zeros(len(df), dtype=np.int8)
        t = 400
        sig[t] = 1
        sd_ = 1.5 * P.atr[t]
        sc = s27.cost_price("EURUSD", float(P.O[t + 1]))[0]
        tr, rej = m.run_candidate("C2", "EURUSD", P, "DEV", ctx(), budget=True, sig=sig)
        assert (len(tr) == 1) == (sc <= 0.05 * sd_) and (rej[("EURUSD", "long", "cost_budget")] == 1) == (sc > 0.05 * sd_)
        # gold: spread 519.28 points x 0.01 = 5.19 USD against a ~16 pip (1.6 USD) budget -> always rejected
        g = walk(1500, 2)
        g[["Open", "High", "Low", "Close"]] = g[["Open", "High", "Low", "Close"]] * 1800
        PG = P_of(g)
        sg = np.zeros(len(g), dtype=np.int8)
        sg[400:420] = 1
        trg, rejg = m.run_candidate("C2", "XAUUSD", PG, "DEV", ctx(), budget=True, sig=sg)
        assert len(trg) == 0 and rejg[("XAUUSD", "long", "cost_budget")] == 20
        trn, _ = m.run_candidate("C2", "XAUUSD", PG, "DEV", ctx(), budget=False, sig=sg)
        assert len(trn) >= 1

    def test_swap_does_not_enter_the_budget_but_is_charged_in_pnl(self):
        df = self.fx_frame()
        P = P_of(df)
        sig = np.zeros(len(df), dtype=np.int8)
        sig[400] = 1
        t0, _ = m.run_candidate("C2", "EURUSD", P, "DEV", ctx(0.0, 0.0), budget=False, sig=sig)
        t1, _ = m.run_candidate("C2", "EURUSD", P, "DEV", ctx(-50.0, 0.0), budget=False, sig=sig)       # a huge paid swap: trade still taken, R lower
        assert len(t0) == len(t1) == 1 and t1[0]["R"] < t0[0]["R"] and t1[0]["fin"] < 0

    def test_c4_keeps_only_the_swap_credit_direction(self):
        df = walk(1500, 4)
        P = P_of(df)
        sig = c1 = m.c1_signals(P)
        n1, _ = m.run_candidate("C1", "EURUSD", P, "DEV", ctx(0.0, 0.0), budget=False, sig=c1)
        c4_zero, rej0 = m.run_candidate("C4", "EURUSD", P, "DEV", ctx(0.0, 0.0), budget=False, sig=c1)
        assert len(n1) > 0 and len(c4_zero) == 0 and sum(v for k, v in rej0.items() if k[2] == "swap_not_credit") > 0            # zero carry, zero markup: no credit anywhere
        c4_pos, _ = m.run_candidate("C4", "EURUSD", P, "DEV", ctx(5.0, 1.0), budget=False, sig=c1)
        assert len(c4_pos) > 0 and all(t["d"] == 1 for t in c4_pos)                                                                # +5 - 1 > 0 only for longs
        assert sig is c1

    def test_windows_never_share_a_bar_and_dev_hold_stays_inside_dev(self):
        df = walk(1500, 8)
        df.index = pd.bdate_range("2016-01-04", periods=1500)
        P = P_of(df)
        ok_d, _ = m.entry_ok(P, *m.WINDOWS["DEV"])
        ok_h, _ = m.entry_ok(P, *m.WINDOWS["HOLDOUT"])
        assert not (ok_d & ok_h).any()
        k = np.flatnonzero(ok_d).max()
        assert P.dates[k + m.MAX_HOLD_BARS - 1] <= pd.Timestamp(m.WINDOWS["DEV"][1])
        assert ok_h[np.flatnonzero(ok_h).min()] and P.dates[np.flatnonzero(ok_h).min()] >= pd.Timestamp(m.WINDOWS["HOLDOUT"][0])
        assert np.flatnonzero(ok_h).max() + m.MAX_HOLD_BARS - 1 <= len(df) - 1

    def test_trades_before_a_cut_do_not_change_when_bars_after_their_exit_change(self):
        df = walk(1500, 9)
        df.index = pd.bdate_range("2012-01-02", periods=1500)
        P = P_of(df)
        a, _ = m.run_candidate("C2", "EURUSD", P, "DEV", ctx(1.0, 0.5), budget=False)
        assert len(a) > 6
        j = 4
        cut = a[j]["xb"]
        bad = df.copy()
        bad.iloc[cut + 1:, :] = np.random.default_rng(1).uniform(0.5, 3.0, size=bad.iloc[cut + 1:, :].shape)
        b, _ = m.run_candidate("C2", "EURUSD", P_of(bad), "DEV", ctx(1.0, 0.5), budget=False)
        for x, y in zip(a[:j + 1], b[:j + 1]):
            assert x["k"] == y["k"] and x["xb"] == y["xb"] and abs(x["R"] - y["R"]) < 1e-15


class TestNullAndStats:
    def test_null_draws_distinct_days_with_candidate_counts_and_is_deterministic(self):
        elig = {("A", 1): np.arange(10.0), ("A", -1): np.arange(5.0)}
        counts = {("A", 1): 4, ("A", -1): 5}
        a = m.null_means(counts, elig, draws=200, seed=3)
        b = m.null_means(counts, elig, draws=200, seed=3)
        assert np.array_equal(a, b) and abs(a.mean() - (4 * 4.5 + 5 * 2.0) / 9) < 0.5
        full = m.null_means({("A", 1): 10, ("A", -1): 5}, elig, draws=5, seed=1)       # as many as eligible -> all of them
        assert np.allclose(full, (45 + 10) / 15)
        over = m.null_means({("A", 1): 50, ("A", -1): 0}, elig, draws=3, seed=1)       # more than eligible -> capped, never replicated
        assert np.allclose(over, 4.5)

    def test_block_bootstrap_by_calendar_month(self):
        d = pd.DataFrame({"entry_date": pd.to_datetime(["2020-01-03", "2020-01-20", "2020-02-05", "2020-03-02", "2020-03-30"]), "R": [1.0, 3.0, -2.0, 0.5, 0.5]})
        s, n = m.month_blocks(d)
        assert list(s) == [4.0, -2.0, 1.0] and list(n) == [2, 1, 2]
        pos = pd.DataFrame({"entry_date": pd.date_range("2020-01-01", periods=240, freq="7D"), "R": np.r_[np.full(240, 0.5)] + np.random.default_rng(1).normal(0, 0.05, 240)})
        assert m.block_bootstrap(pos, 2000)["p"] < 0.01
        noise = pd.DataFrame({"entry_date": pd.date_range("2020-01-01", periods=240, freq="7D"), "R": np.random.default_rng(2).normal(0, 1, 240)})
        assert 0.0 < m.block_bootstrap(noise, 2000)["p"] <= 1.0

    def test_holm_step_down_stops_at_first_failure(self):
        r = m.holm5({"C1": 0.005, "C2": 0.011, "C3": 0.020, "C4": 0.021, "C5": 0.03}, dict.fromkeys(m.CANDIDATES, 1.0))
        assert r["C1"]["pass"] and r["C2"]["pass"] and not r["C3"]["pass"] and not r["C4"]["pass"] and not r["C5"]["pass"]
        assert [r[c]["threshold"] for c in ("C1", "C2", "C3", "C4", "C5")] == list(m.HOLM_THRESHOLDS)
        r = m.holm5({"C1": 0.001, "C2": 0.5, "C3": 0.6, "C4": 0.7, "C5": 0.8}, {"C1": -0.1, "C2": 1, "C3": 1, "C4": 1, "C5": 1})
        assert not any(x["pass"] for x in r.values())

    def test_describe_by_hand(self):
        df = pd.DataFrame({"R": [2.0, -1.0, -1.0, 1.0], "R2": [1.9, -1.1, -1.1, 0.9], "gross": [0.0042, -0.0019, -0.0019, 0.0021], "sc": [1e-4] * 4, "fin": [0.0, 0.0, 0.0, 0.0],
                           "net": [0.004, -0.002, -0.002, 0.002], "sd": [0.002] * 4, "pip": [1e-4] * 4, "reason": ["target", "stop", "stop", "time"],
                           "entry_date": pd.date_range("2020-01-01", periods=4), "exit_date": pd.date_range("2020-01-03", periods=4), "carry_missing": [False] * 4})
        s = m.describe(df)
        assert s["trades"] == 4 and s["win_rate"] == 0.5 and abs(s["avg_win_R"] - 1.5) < 1e-12 and abs(s["avg_loss_R"] + 1.0) < 1e-12
        assert abs(s["avg_win_pips"] - 30.0) < 1e-9 and abs(s["avg_loss_pips"] + 20.0) < 1e-9 and abs(s["cost_pct_of_SL"] - 5.0) < 1e-9
        assert s["longest_losing_streak"] == 2 and abs(s["max_dd_1pct"] - (1 - 0.99 * 0.99 / 1.0)) < 1e-12

    def test_gates_and_verdict_logic(self):
        ok, no = (True, "", ""), (False, "", "")
        allp = {g: ok for g in m.GATES}
        assert m.verdict(allp) == "CONFIRMED" and m.verdict({**allp, "G3": no}) == "NOT CONFIRMED" and m.verdict({**allp, "G4": no}) == "NOT CONFIRMED"
        assert m.verdict({**allp, "G1": no}) == "KILLED" and m.verdict({**allp, "G2": no}) == "KILLED"
        r = {"stats": {"trades": 99}}
        g = m.gate_rows(r, {})
        assert all(not x[0] for x in g.values()) and "NOT EVALUABLE" in g["G1"][1]

    def test_split_halves_at_the_date_midpoint(self):
        d = pd.DataFrame({"entry_date": pd.to_datetime(["2020-01-02", "2021-06-01", "2023-06-30", "2023-07-01", "2026-11-16"])})
        a, b, mid = m.split_halves(d, "2020-01-02", "2026-11-16")
        assert mid == pd.Timestamp("2020-01-02") + (pd.Timestamp("2026-11-16") - pd.Timestamp("2020-01-02")) / 2 and len(a) + len(b) == 5 and (a["entry_date"] <= mid).all() and (b["entry_date"] > mid).all()


class TestPipelineSynthetic:
    def test_evaluate_runs_end_to_end_and_costs_are_consistent(self, monkeypatch):
        frames = {t: walk(1700, i + 20) for i, t in enumerate(m.FX_PAIRS)}
        for t in frames:
            frames[t].index = pd.bdate_range("2012-01-02", periods=1700)
        monkeypatch.setitem(m.WINDOWS, "DEV", ("2012-01-02", "2016-12-30"))
        monkeypatch.setitem(m.WINDOWS, "HOLDOUT", ("2017-01-02", "2018-08-31"))
        res = m.evaluate("HOLDOUT", frames, ctx(0.5, 1.0), null_draws=50)
        for c in m.CANDIDATES:
            r = res[c]
            if r["stats"]["trades"]:
                df = r["trades"]
                assert np.allclose(df["R"], (df["gross"] - df["sc"] + df["fin"]) / df["sd"]) and (df["entry_date"] >= pd.Timestamp("2017-01-02")).all()
                assert (df["R2"] <= df["R"] + 1e-15).all() or (df["fin"] > 0).any()
                assert r["halves"]["first"].get("trades", 0) + r["halves"]["second"].get("trades", 0) == r["stats"]["trades"]
        assert res["C1"]["stats"]["trades"] >= res["C4"]["stats"]["trades"]

    def test_holdout_guards_present(self):
        src = open(os.path.join(REPO, "src", "study33_swing_search.py"), encoding="utf-8").read()
        assert "it is not rerun" in src and "uncommitted src/tests changes" in src and "--holdout" in src
