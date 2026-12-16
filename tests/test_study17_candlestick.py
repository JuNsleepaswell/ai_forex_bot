"""Study 17 (candlestick patterns + D1 trend filter): pre-commitment, pattern rules, D1 lookahead, timing, costs, engine."""
import csv
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study17_candlestick as s17  # noqa: E402

GATES_COMMIT = "3693813"
IMPL_MARK = "# IMPLEMENTATION (added after the constants were committed"
KEY = "# PRE-COMMITTED CONSTANTS AND GATES"


def _h1(rows, start="2024-01-02 00:00"):
    """rows: list of (O, H, L, C) on consecutive hourly bars."""
    idx = pd.date_range(start, periods=len(rows), freq="h")
    return pd.DataFrame(rows, index=idx, columns=["Open", "High", "Low", "Close"], dtype=float)


def _d1(closes, start="2023-01-02"):
    idx = pd.date_range(start, periods=len(closes), freq="D")
    c = np.asarray(closes, float)
    return pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c}, index=idx)


class TestPreCommit:
    def test_constants_block_unchanged_since_gate_commit(self):
        try:
            old = subprocess.run(["git", "show", f"{GATES_COMMIT}:src/study17_candlestick.py"], cwd=REPO,
                                 capture_output=True, text=True, check=True).stdout
        except Exception:
            pytest.skip("git history unavailable")
        new = open(os.path.join(REPO, "src", "study17_candlestick.py"), encoding="utf-8").read()
        a = old[old.index(KEY):].replace("\r\n", "\n").strip()
        b = new[new.index(KEY):new.index(IMPL_MARK)].replace("\r\n", "\n").strip()
        assert a == b

    def test_gate_values_and_closing_rule(self):
        assert (s17.GATE_S1_GROSS_SHARPE, s17.GATE_S2_NET_SHARPE) == (0.3, 0.2)
        assert s17.GATE_S3_MIN_POSITIVE_SUBPERIODS == 2 and s17.N_SUBPERIODS == 3
        assert (s17.GATE_S4_PERCENTILE, s17.PERM_RUNS) == (95, 500)
        assert s17.GATES_THAT_KILL == ("S1", "S4") and s17.GATES == ("S1", "S2", "S3", "S4")
        assert (s17.HOLD_BARS, s17.D1_SMA_PERIOD) == (4, 50)
        assert s17.INSTRUMENTS == ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "NZDUSD", "XAUUSD")

    def test_exactly_three_patterns(self):
        assert s17.PATTERNS == ("engulfing", "pin_bar", "inside_bar") and s17.N_PATTERNS == 3
        sig = s17.pattern_signals(_h1([(1, 2, 0.5, 1.5)] * 5))
        assert set(sig) == set(s17.PATTERNS)

    def test_gates_registered_for_all_three_patterns(self):
        rows = list(csv.DictReader(open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8")))
        r = [x for x in rows if x["study"].startswith("Study 17")]     # a later row may MENTION Study 17 (Study 21 cross-checks it)
        assert len(r) == 1 and int(r[0]["gates"]) == s17.GATES_COUNTED_IN_TALLY == 12


class TestPatterns:
    def test_bull_engulfing(self):
        bars = _h1([(10, 10.5, 9.0, 9.2),      # bearish prev: O 10 -> C 9.2
                    (9.1, 10.6, 9.0, 10.2)])   # bullish, O 9.1 <= 9.2, C 10.2 >= 10
        assert s17.pattern_signals(bars)["engulfing"][1] == 1

    def test_bear_engulfing(self):
        bars = _h1([(9.2, 10.5, 9.0, 10.0), (10.1, 10.6, 8.9, 9.1)])
        assert s17.pattern_signals(bars)["engulfing"][1] == -1

    def test_not_engulfing_when_body_does_not_cover(self):
        bars = _h1([(10, 10.5, 9.0, 9.2), (9.1, 10.6, 9.0, 9.9)])     # C 9.9 < prev open 10
        assert s17.pattern_signals(bars)["engulfing"][1] == 0
        bars = _h1([(10, 10.5, 9.0, 9.2), (9.3, 10.6, 9.0, 10.2)])    # O 9.3 > prev close 9.2
        assert s17.pattern_signals(bars)["engulfing"][1] == 0

    def test_pin_bar_two_thirds_wick(self):
        # range 3.0: lower wick = min(O,C)-L = 2.0 = exactly 2/3 of range -> pin, LONG
        bars = _h1([(5.0, 6.0, 3.0, 5.5)])
        assert s17.pattern_signals(bars)["pin_bar"][0] == 1
        bars = _h1([(5.0, 6.0, 3.0, 4.5)])                            # wick 1.5 < 2.0
        assert s17.pattern_signals(bars)["pin_bar"][0] == 0
        bars = _h1([(4.0, 7.0, 3.5, 4.5)])                            # upper wick = 7-4.5 = 2.5 of range 3.5 (0.71) -> SHORT
        assert s17.pattern_signals(bars)["pin_bar"][0] == -1

    def test_pin_bar_zero_range_never_a_pattern(self):
        assert s17.pattern_signals(_h1([(5, 5, 5, 5)]))["pin_bar"][0] == 0

    def test_inside_bar_breakout_long_short_and_inside_requirement(self):
        up = _h1([(10, 12, 9, 11), (10.5, 11.5, 9.5, 11), (11, 12.5, 10.8, 12.3)])
        assert s17.pattern_signals(up)["inside_bar"][2] == 1          # close 12.3 > mother high 12
        dn = _h1([(10, 12, 9, 11), (10.5, 11.5, 9.5, 10), (10, 10.2, 8.4, 8.6)])
        assert s17.pattern_signals(dn)["inside_bar"][2] == -1         # close 8.6 < mother low 9
        not_inside = _h1([(10, 12, 9, 11), (10.5, 12.0, 9.5, 11), (11, 12.5, 10.8, 12.3)])   # high == mother high: not strictly inside
        assert s17.pattern_signals(not_inside)["inside_bar"][2] == 0
        no_close = _h1([(10, 12, 9, 11), (10.5, 11.5, 9.5, 11), (11, 12.5, 10.8, 11.9)])     # wicks beyond, closes inside
        assert s17.pattern_signals(no_close)["inside_bar"][2] == 0

    def test_pattern_across_a_gap_is_skipped(self):
        bars = _h1([(10, 10.5, 9.0, 9.2), (9.1, 10.6, 9.0, 10.2)])
        bars.index = [bars.index[0], bars.index[0] + pd.Timedelta(hours=3)]
        assert s17.pattern_signals(bars)["engulfing"][1] == 0

    def test_signal_uses_no_future_bar(self):
        rows = [(10, 10.5, 9.0, 9.2), (9.1, 10.6, 9.0, 10.2), (10, 11, 9, 10)]
        a = s17.pattern_signals(_h1(rows))
        b = s17.pattern_signals(_h1(rows[:2] + [(1000, 2000, 1, 5)]))
        for p in s17.PATTERNS:
            assert a[p][:2].tolist() == b[p][:2].tolist()


class TestTrendFilterNoLookahead:
    def test_d1_bar_containing_entry_is_never_used(self):
        d1 = _d1(np.linspace(1.0, 2.0, 80))
        f = s17.d1_features(d1)
        T = pd.DatetimeIndex([pd.Timestamp("2023-03-20 13:00")])       # inside the D1 bar dated 2023-03-20
        got = s17.asof_d1(f, T)
        assert pd.Timestamp("2023-03-20") + pd.Timedelta(days=1) > T[0]
        want = f.loc[pd.Timestamp("2023-03-20")]                        # bar dated 03-19 completes at 03-20 00:00
        assert got["trend"].iloc[0] == want["trend"] and got["vol"].iloc[0] == pytest.approx(want["vol"])

    def test_changing_todays_or_future_d1_does_not_change_trend(self):
        c = np.linspace(1.0, 2.0, 80)
        d1 = _d1(c)
        d2 = d1.copy()
        d2.loc["2023-03-20":, "Close"] = 0.01                           # crash the D1 bar containing T and everything after
        T = pd.DatetimeIndex([pd.Timestamp("2023-03-20 13:00")])
        a = s17.asof_d1(s17.d1_features(d1), T)
        b = s17.asof_d1(s17.d1_features(d2), T)
        assert a["trend"].iloc[0] == b["trend"].iloc[0] and a["vol"].iloc[0] == pytest.approx(b["vol"].iloc[0])

    def test_trend_undefined_before_fifty_completed_bars(self):
        f = s17.d1_features(_d1(np.linspace(1, 2, 60)))
        assert f["trend"].iloc[:49].isna().all() and f["trend"].iloc[49:].notna().all()

    def test_trend_sign(self):
        up = s17.d1_features(_d1(np.linspace(1, 2, 60)))["trend"].iloc[-1]
        dn = s17.d1_features(_d1(np.linspace(2, 1, 60)))["trend"].iloc[-1]
        assert up == 1 and dn == -1


def _trade_setup(n_d1=120, drift=0.002):
    """Rising D1 (uptrend) and an H1 series with a bull engulfing at bar 1 followed by 5 consecutive bars."""
    d1 = _d1(1.0 + np.arange(n_d1) * drift, start="2023-01-02")
    start = (d1.index[-1] + pd.Timedelta(days=1)).strftime("%Y-%m-%d 00:00")
    rows = [(10, 10.5, 9.0, 9.2), (9.1, 10.6, 9.0, 10.2),            # bar 1 = bull engulfing (t)
            (10.3, 10.6, 10.0, 10.4),                                 # bar 2 = entry bar (open 10.3)
            (10.4, 10.8, 10.2, 10.6), (10.6, 10.9, 10.4, 10.7),
            (10.7, 11.0, 10.5, 10.9),                                 # bar 5 = exit bar (close 10.9)
            (10.9, 11.0, 10.8, 10.9)]
    return _h1(rows, start=start), d1


class TestTrades:
    def test_entry_open_next_bar_and_exit_after_four_bars(self):
        h1, d1 = _trade_setup()
        tr = s17.build_trades("EURUSD", h1, d1)
        e = tr[(tr["pattern"] == "engulfing")]
        assert len(e) == 1
        r = e.iloc[0]
        assert r["signal_time"] == h1.index[1] and r["entry_time"] == h1.index[2]
        assert r["entry_open"] == 10.3 and r["exit_close"] == 10.9
        assert r["exit_ts"] == h1.index[5] + pd.Timedelta(hours=1)
        assert r["direction"] == 1 and bool(r["filtered"]) is True

    def test_countertrend_signal_is_marked_unfiltered_but_present(self):
        h1 = _trade_setup()[0]
        d1 = _d1(3.0 - np.arange(120) * 0.002)                        # same dates as the setup's D1, but a downtrend
        tr = s17.build_trades("EURUSD", h1, d1)
        e = tr[tr["pattern"] == "engulfing"].iloc[0]
        assert e["direction"] == 1 and e["trend"] == -1 and bool(e["filtered"]) is False

    def test_gap_inside_hold_means_no_trade(self):
        h1, d1 = _trade_setup()
        idx = list(h1.index)
        idx[4] = idx[4] + pd.Timedelta(hours=2)
        idx[5:] = [x + pd.Timedelta(hours=2) for x in idx[5:]]
        h1.index = pd.DatetimeIndex(idx)
        tr = s17.build_trades("EURUSD", h1, d1)
        assert tr[tr["pattern"] == "engulfing"].empty

    def test_gross_cost_and_net_accounting(self):
        h1, d1 = _trade_setup()
        tr = s17.build_trades("EURUSD", h1, d1)
        tr = s17.price_trades(tr[tr["pattern"] == "engulfing"], None, 0.0)
        r = tr.iloc[0]
        assert r["gross"] == pytest.approx(r["size"] * (10.9 / 10.3 - 1))
        assert r["cost"] == pytest.approx(r["size"] * 6.00 * 1e-5 / 10.3)         # 13a EURUSD RT 6.00 points
        assert r["net"] == pytest.approx(r["gross"] - r["cost"] + r["fin"])
        assert r["gross_pips"] == pytest.approx((10.9 - 10.3) / 1e-4) and r["cost_pips"] == pytest.approx(0.6)

    def test_short_direction_signs_and_xau_pip(self):
        tr = pd.DataFrame({"ticker": ["XAUUSD"], "pattern": ["pin_bar"], "direction": [-1.0], "entry_time": [pd.Timestamp("2024-01-03 10:00")],
                           "exit_ts": [pd.Timestamp("2024-01-03 14:00")], "entry_open": [2000.0], "exit_close": [1990.0], "size": [0.5]})
        r = s17.price_trades(tr, None, 0.0).iloc[0]
        assert r["gross"] == pytest.approx(0.5 * (-1) * (1990 / 2000 - 1)) and r["gross"] > 0
        assert r["gross_pips"] == pytest.approx(100.0)                              # 10 USD move / 0.10 per pip
        assert r["cost_pips"] == pytest.approx(51.928) and r["cost"] == pytest.approx(0.5 * 519.28 * 0.01 / 2000.0)

    def test_financing_sign_for_usd_base_pair_and_gold(self):
        me = pd.Timestamp("2024-01-31")
        carry = pd.DataFrame({"JPY": [-5.0], "EUR": [-2.0]}, index=[me])           # JPY rate 5 below USD, EUR 2 below USD
        base = {"direction": [1.0], "entry_time": [pd.Timestamp("2024-01-10 10:00")], "exit_ts": [pd.Timestamp("2024-01-10 14:00")],
                "entry_open": [100.0], "exit_close": [100.0], "size": [1.0], "pattern": ["pin_bar"]}
        usdjpy = s17.price_trades(pd.DataFrame({**base, "ticker": ["USDJPY"]}), carry, 0.0).iloc[0]
        eurusd = s17.price_trades(pd.DataFrame({**base, "ticker": ["EURUSD"]}), carry, 0.0).iloc[0]
        xau = s17.price_trades(pd.DataFrame({**base, "ticker": ["XAUUSD"]}), carry, 0.0).iloc[0]
        h = 4 / (24 * 365)
        assert usdjpy["fin"] == pytest.approx(+5.0 / 100 * h)                        # long USDJPY earns the JPY gap
        assert eurusd["fin"] == pytest.approx(-2.0 / 100 * h)                        # long EURUSD pays the EUR gap
        assert xau["fin"] == 0.0
        mk = s17.price_trades(pd.DataFrame({**base, "ticker": ["XAUUSD"]}), carry, 2.0).iloc[0]
        assert mk["fin"] == pytest.approx(-2.0 / 100 * h)                            # mark-up is a cost on every instrument

    def test_weekend_completion_rolls_back_to_friday(self):
        s = pd.Series(pd.to_datetime(["2024-01-06 00:00", "2024-01-07 00:00", "2024-01-05 20:00", "2024-01-08 00:00"]))
        assert s17.price_day(s).dt.strftime("%Y-%m-%d").tolist() == ["2024-01-05", "2024-01-05", "2024-01-05", "2024-01-08"]


class TestEngineSynthetic:
    @staticmethod
    def _data(seed=3, n_days=520, drift=0.0):
        rng = np.random.default_rng(seed)
        h1s, d1s = {}, {}
        for k, t in enumerate(s17.INSTRUMENTS):
            idx = pd.bdate_range("2021-01-04", periods=n_days)
            hours = pd.DatetimeIndex([d + pd.Timedelta(hours=h) for d in idx for h in range(24)])
            r = rng.normal(drift, 0.0005, len(hours))
            c = 1.1 * np.exp(np.cumsum(r))
            o = np.concatenate([[1.1], c[:-1]])
            wig = np.abs(rng.normal(0, 0.0004, len(hours)))
            h1 = pd.DataFrame({"Open": o, "High": np.maximum(o, c) + wig, "Low": np.minimum(o, c) - wig, "Close": c}, index=hours)
            d1 = h1.resample("D").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
            h1s[t], d1s[t] = h1, d1
        return h1s, d1s

    def test_run_study_end_to_end_and_render(self, monkeypatch):
        monkeypatch.setattr(s17, "PERM_RUNS", 30)
        h1s, d1s = self._data()
        r = s17.run_study(h1s, d1s, None, 0.5)
        ev = r["eval"]
        assert set(ev["gates"]) == set(s17.GATES) and np.isfinite(ev["gross_sharpe"])
        assert r["n_trades_filtered"] > 100 and r["n_signals_total"] >= r["n_trades_filtered"]
        out = {"meta": {"sample_start": "x", "sample_end": "y", "n_days": len(r["idx"]), "n_signals_total": r["n_signals_total"],
                        "n_trades_filtered": r["n_trades_filtered"], "fx_markup_pa": 0.5, "fx_markup_n": 9, "counts_long_short": r["counts"]},
               "eval": ev, "pnl": r["pnl"], "filtered": r["filtered"], "unfiltered": r["unfiltered"],
               "null": {"p5": 0.0, "p50": 0.0, "p95": ev["gates"]["S4"]["null_p95"], "p99": 0.0}}
        md = s17.render(out)
        assert "KILLED" in md or "SCREEN GATES" in md or "not killed" in md
        assert "engulfing" in md and "XAUUSD" in md and "no filter" in md

    def test_filtered_trades_are_a_subset_with_matching_trend_direction(self):
        h1s, d1s = self._data(seed=5)
        tr = s17.build_trades("EURUSD", h1s["EURUSD"], d1s["EURUSD"])
        f = tr[tr["filtered"]]
        assert len(f) < len(tr) and ((f["trend"] * f["direction"]) > 0).all()
        assert (tr["entry_time"] > tr["signal_time"]).all() and (tr["exit_ts"] > tr["entry_time"]).all()

    def test_null_preserves_trade_counts_direction_mix_and_is_seeded(self, monkeypatch):
        monkeypatch.setattr(s17, "PERM_RUNS", 20)
        h1s, d1s = self._data(seed=7)
        elig = {t: s17.eligible_bars(h1s[t], d1s[t]) for t in s17.INSTRUMENTS}
        idx = pd.bdate_range("2021-03-01", "2022-12-30")
        counts = {t: (40, 25) for t in s17.INSTRUMENTS}
        a = s17.null_sharpes(elig, counts, idx)
        b = s17.null_sharpes(elig, counts, idx)
        assert np.allclose(a, b, equal_nan=True) and len(a) == 20
        assert np.isfinite(a).all()

    def test_null_with_zero_trades_is_nan_not_error(self, monkeypatch):
        monkeypatch.setattr(s17, "PERM_RUNS", 3)
        h1s, d1s = self._data(seed=9, n_days=200)
        elig = {t: s17.eligible_bars(h1s[t], d1s[t]) for t in s17.INSTRUMENTS}
        out = s17.null_sharpes(elig, {t: (0, 0) for t in s17.INSTRUMENTS}, pd.bdate_range("2021-06-01", "2021-12-31"))
        assert np.isnan(out).all()


class TestEvaluate:
    def test_gate_logic_and_closing_rule(self):
        idx = pd.bdate_range("2020-01-01", periods=900)
        rng = np.random.default_rng(0)
        good = rng.normal(0.0008, 0.005, len(idx))
        null = np.random.default_rng(1).normal(0.0, 0.3, 500)
        ev = s17.evaluate(good, good, null, idx)
        assert ev["gates"]["S1"]["pass"] and ev["gates"]["S2"]["pass"] and ev["gates"]["S3"]["pass"]
        bad = -good
        ev2 = s17.evaluate(bad, bad, null, idx)
        assert ev2["killed"] and not ev2["gates"]["S1"]["pass"] and not ev2["gates"]["S4"]["pass"]
        assert s17.verdict_text(ev2).startswith("KILLED")

    def test_readme_status_before_and_after_run(self, tmp_path):
        assert "not yet run" in s17.readme_status(str(tmp_path))
