"""Hurdle table: formulas, non-overlapping counts, financing, derived columns (synthetic data only)."""
import os
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import hurdle_table as ht  # noqa: E402


def _bars(n_days=60, start="2020-01-06", move=0.001, drift=0.0):
    """Weekday-only synthetic market: H1 (24/day), D1, H4 from one deterministic zig-zag path."""
    days = pd.bdate_range(start, periods=n_days)
    hrs = pd.DatetimeIndex([d + pd.Timedelta(hours=h) for d in days for h in range(24)])
    c = 1.10 + move * (np.arange(len(hrs)) % 2) + drift * np.arange(len(hrs))
    o = np.concatenate([[1.10], c[:-1]])
    h1 = pd.DataFrame({"Open": o, "High": np.maximum(o, c) + 0.0002, "Low": np.minimum(o, c) - 0.0002, "Close": c}, index=hrs)
    agg = {"Open": "first", "High": "max", "Low": "min", "Close": "last"}
    return h1, h1.resample("4h").agg(agg).dropna(), h1.resample("D").agg(agg).dropna()


class TestFormulas:
    def test_p_breakeven(self):
        assert ht.p_breakeven(0.6, 6.0) == pytest.approx(0.55)
        assert ht.p_breakeven(0.0, 5.0) == 0.5
        assert ht.p_breakeven(10, 5) == pytest.approx(1.5)

    def test_breakeven_means_zero_expected_value(self):
        c, m = 1.3, 7.0
        p = ht.p_breakeven(c, m)
        assert p * m - (1 - p) * m - c == pytest.approx(0.0)

    def test_n_needed_known_values(self):
        assert ht.n_needed(0.55) == pytest.approx((1.96 + 0.84) ** 2 * 0.25 / 0.05 ** 2)       # 784
        assert ht.n_needed(0.55) == pytest.approx(784.0)
        assert ht.n_needed(0.51) == pytest.approx(19600.0)
        assert np.isnan(ht.n_needed(1.0)) and np.isnan(ht.n_needed(1.3))

    def test_min_detectable_accuracy_is_the_inverse_of_n_needed(self):
        for n in (100, 784, 5000):
            assert ht.n_needed(ht.min_detectable_accuracy(n)) == pytest.approx(n)
        assert ht.min_detectable_accuracy(784) == pytest.approx(0.55)

    def test_triple_barrier_formula(self):
        assert ht.p_breakeven(0.6, 2.0 * 10.0) == pytest.approx(0.5 + 0.6 / 40.0)


class TestNonOverlap:
    def test_all_valid(self):
        fits = lambda n, L: np.arange(n) <= n - L          # a window may start wherever it still fits  # noqa: E731
        assert list(ht.nonoverlap_starts(fits(10, 4), 4)) == [0, 4]
        assert list(ht.nonoverlap_starts(fits(12, 4), 4)) == [0, 4, 8]
        assert list(ht.nonoverlap_starts(fits(3, 4), 4)) == []

    def test_windows_never_overlap_and_respect_validity(self):
        valid = np.array([0, 1, 1, 1, 0, 1, 1, 1, 1, 1, 0, 0], bool)
        s = ht.nonoverlap_starts(valid, 3)
        assert list(s) == [1, 5, 8] and (np.diff(s) >= 3).all() and valid[s].all()

    def test_counts_on_synthetic_h1_d1(self):
        h1, h4, d1 = _bars(n_days=60)                        # 60 weekdays = 1440 H1 bars (weekends absent -> gaps)
        W = ht.windows(h1, d1)
        assert len(W["D1"]) == len(d1) == 60
        # 4 consecutive H1 bars never straddle a weekend gap here (24 h days, gaps only between days that are multiples of 4 h)
        assert len(W["H4"]) == len(h1) // 4
        assert (np.diff(W["H4"]["entry_time"].values) >= np.timedelta64(4, "h")).all()
        assert len(W["W1"]) == 12                           # 60 consecutive weekdays -> 12 whole weeks
        assert (W["W1"]["exit_ts"] - W["W1"]["entry_time"]).max() <= pd.Timedelta(days=ht.MAX_WEEK_SPAN_DAYS + 1)

    def test_week_with_missing_day_span_is_rejected(self):
        h1, _, d1 = _bars(n_days=20)
        d1 = d1.drop(d1.index[2])                            # a missing weekday does not break a window...
        d1 = d1.drop(d1.index[8:10])                         # ...but a long hole does
        W = ht.windows(h1, d1)["W1"]
        assert ((W["exit_ts"] - W["entry_time"]) <= pd.Timedelta(days=ht.MAX_WEEK_SPAN_DAYS + 1)).all()

    def test_hole_in_h1_blocks_h4_windows(self):
        h1, _, d1 = _bars(n_days=10)
        h1 = h1.drop(h1.index[50:53])
        W = ht.windows(h1, d1)["H4"]
        bad = (W["entry_time"] >= h1.index[47]) & (W["entry_time"] <= h1.index[53])
        # no window may contain the hole: every window is exactly 4 hours from first open to last completion
        assert ((W["exit_ts"] - W["entry_time"]) == pd.Timedelta(hours=4)).all() and not (bad & (W["exit_ts"] - W["entry_time"] != pd.Timedelta(hours=4))).any()


class TestRows:
    def test_move_cost_and_p_be_on_deterministic_path(self):
        h1, h4, d1 = _bars(n_days=60, drift=0.0001)           # +1 pip per H1 bar, no noise
        rows = ht.instrument_rows("EURUSD", h1, h4, d1, None, 0.0, cost_pips=0.6)
        r = {x["horizon"]: x for x in rows}
        assert r["H4"]["mean_move_pips"] == pytest.approx(4.0, rel=0.01)       # open = previous close -> 4 bars = 4 pips
        assert r["D1"]["mean_move_pips"] == pytest.approx(24.0, rel=0.01)
        assert r["W1"]["mean_move_pips"] == pytest.approx(120.0, rel=0.01)
        assert r["H4"]["c_pips"] == pytest.approx(0.6) and r["D1"]["fin_pips"] == 0.0
        assert ht.finish(rows).query("horizon == 'H4' and instrument == 'EURUSD'")["p_be"].iloc[0] == pytest.approx(0.5 + 0.6 / (2 * r["H4"]["mean_move_pips"]))
        assert r["D1"]["n_avail"] == 60 and r["W1"]["n_avail"] == 12

    def test_financing_is_prorated_by_time_held(self):
        h1, h4, d1 = _bars(n_days=60)
        rows = {x["horizon"]: x for x in ht.instrument_rows("EURUSD", h1, h4, d1, None, 2.0)}
        # same markup, price ~1.1: fin(D1) = 24h, fin(H4) = 4h -> ratio 6; W1 = 5 days for 5-day Mon-Fri windows
        assert rows["D1"]["fin_pips"] / rows["H4"]["fin_pips"] == pytest.approx(6.0, rel=1e-2)
        assert rows["W1"]["fin_pips"] / rows["D1"]["fin_pips"] == pytest.approx(5.0, rel=1e-2)
        yearly_pips = 2.0 / 100.0 * 1.10 / ht.PIP_SIZE["EURUSD"]
        assert rows["D1"]["fin_pips"] == pytest.approx(yearly_pips / 365.0, rel=0.02)

    def test_carry_cancels_in_mean_and_adds_on_paying_side(self):
        h1, h4, d1 = _bars(n_days=60)
        carry = pd.DataFrame({"EUR": [1.5, 1.5, 1.5]}, index=pd.DatetimeIndex(["2020-01-31", "2020-02-29", "2020-03-31"]))
        a = {x["horizon"]: x for x in ht.instrument_rows("EURUSD", h1, h4, d1, None, 1.0)}
        b = {x["horizon"]: x for x in ht.instrument_rows("EURUSD", h1, h4, d1, carry, 1.0)}
        assert b["D1"]["fin_pips"] == pytest.approx(a["D1"]["fin_pips"])
        assert b["D1"]["fin_pips_paying_side"] == pytest.approx(a["D1"]["fin_pips"] * 2.5)

    def test_atr_of_constant_range(self):
        idx = pd.date_range("2020-01-01", periods=40, freq="D")
        df = pd.DataFrame({"Open": 1.0, "High": 1.5, "Low": 1.0, "Close": 1.25}, index=idx)
        assert ht.atr_mean(df, idx[0]) == pytest.approx(0.5)

    def test_weekly_bars(self):
        _, _, d1 = _bars(n_days=15)
        w = ht.weekly_bars(d1)
        assert len(w) == 3 and w["High"].iloc[0] == d1["High"].iloc[:5].max() and w["Open"].iloc[0] == d1["Open"].iloc[0]


class TestFinish:
    def _frame(self):
        rows = []
        for t, c, m in (("EURUSD", 0.6, 6.0), ("GBPUSD", 1.0, 10.0), ("XAUUSD", 60.0, 40.0)):
            for h, n in (("H4", 800), ("D1", 4000), ("W1", 800)):
                rows.append(dict(instrument=t, horizon=h, n_avail=n, span_years=10.0, trades_per_year=n / 10, cost_rt_pips=c, fin_pips=0.0,
                                 fin_pips_paying_side=0.0, c_pips=c, mean_move_pips=m, median_move_pips=m, atr_pips=m))
        return ht.finish(rows)

    def test_derived_columns(self):
        df = self._frame()
        e = df[(df.instrument == "EURUSD") & (df.horizon == "H4")].iloc[0]
        assert e["p_be"] == pytest.approx(0.55)
        assert e["n_needed"] == pytest.approx(784.0) and e["years_needed"] == pytest.approx(784.0 / 80.0)
        assert bool(e["detectable"]) is True                          # 800 >= 784
        assert e["min_detectable_acc"] == pytest.approx(0.5 + 1.4 / np.sqrt(800))
        assert e["p_be_k2.0"] == pytest.approx(0.5 + 0.6 / (2 * 2.0 * 6.0))
        x = df[(df.instrument == "XAUUSD") & (df.horizon == "H4")].iloc[0]
        assert x["p_be"] > 1.0 and not x["reachable"] and not x["detectable"] and np.isnan(x["n_needed"])

    def test_pooled_row_excludes_gold_and_sums_trades(self):
        df = self._frame()
        p = df[(df.instrument == ht.POOLED) & (df.horizon == "D1")].iloc[0]
        assert p["n_avail"] == 8000 and p["trades_per_year"] == pytest.approx(800.0)
        assert p["mean_move_pips"] == pytest.approx(8.0) and p["c_pips"] == pytest.approx(0.8)      # equal-weight of EURUSD and GBPUSD

    def test_reading_and_render_are_generated_from_numbers(self):
        df = self._frame()
        txt = ht.reading(df)
        assert "0.550" in txt and "EURUSD" in txt and "unreachable" in txt
        md = ht.render(df, {"EURUSD": {"cnn": 0.5075, "xgb": 0.5048}}, {"h1_start": "2018-01-02", "d1_start": "2010-01-04"})
        assert "descriptive only" in md and "| EURUSD | H4 |" in md and "0.5075" in md and "UNREACHABLE" in md

    def test_chart_is_written(self, tmp_path):
        out = tmp_path / "c.png"
        ht.make_chart(self._frame(), str(out))
        assert out.stat().st_size > 5000


class TestScope:
    def test_nothing_registered_and_no_gates(self):
        reg = open(os.path.join(REPO, "results", "gate_registry.csv"), encoding="utf-8").read().lower()
        assert "hurdle" not in reg
        assert not hasattr(ht, "GATES")

    def test_loader_reads_exact_file_and_refuses_fallback(self, tmp_path):
        _, h4, d1 = _bars(n_days=10)
        d1.rename_axis("time").to_csv(tmp_path / "EURUSD_D1.csv")
        h4.rename_axis("time").to_csv(tmp_path / "EURUSD_H4.csv")
        assert len(ht.load_ohlc("EURUSD", "H4", str(tmp_path))) == len(h4) - 1
        assert len(ht.load_ohlc("EURUSD", "D1", str(tmp_path))) == len(d1) - 1
        with pytest.raises(FileNotFoundError):
            ht.load_ohlc("EURUSD", "H1", str(tmp_path))


class TestReadme:
    def test_status_before_and_after(self, tmp_path):
        assert "not yet run" in ht.readme_status(str(tmp_path))
        d = tmp_path / "results" / "hurdle_table"
        d.mkdir(parents=True)
        df = TestFinish()._frame()
        df.to_csv(d / "hurdle_table.csv", index=False)
        s = ht.readme_status(str(tmp_path))
        assert "0.550" in s and "descriptive only" in s and "of 9" in s
