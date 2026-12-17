"""Crypto hurdle table: resampling vs source bars, adjacent-bar returns, break-even formula, sample sizes, flags.  No network."""
import io
import os
import sys
import zipfile

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import crypto_hurdle as h  # noqa: E402
import study30_data as sd  # noqa: E402


def hourly(n, start="2024-01-01", seed=0):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.004, n)))
    op = np.r_[close[0], close[:-1]]
    idx = pd.date_range(start, periods=n, freq="h")
    return pd.DataFrame({"open": op, "high": np.maximum(op, close) * 1.002, "low": np.minimum(op, close) * 0.998, "close": close, "volume": rng.uniform(1, 5, n)}, index=idx)


def daily(n, start="2024-01-01", seed=1):
    f = hourly(n, start, seed)
    f.index = pd.date_range(start, periods=n, freq="D")
    return f


class TestResample4h:
    def test_ohlc_matches_source_bars_exactly(self):
        s = hourly(24 * 10)
        out, dropped = h.to_4h(s)
        assert dropped == 0 and len(out) == 24 * 10 // 4
        for t in out.index[[0, 7, 30, -1]]:
            w = s.loc[t:t + pd.Timedelta(hours=3)]
            assert len(w) == 4
            assert out.loc[t, "open"] == w["open"].iloc[0] and out.loc[t, "close"] == w["close"].iloc[-1]
            assert out.loc[t, "high"] == w["high"].max() and out.loc[t, "low"] == w["low"].min() and abs(out.loc[t, "volume"] - w["volume"].sum()) < 1e-12

    def test_bars_are_utc_aligned_and_start_at_multiples_of_four_hours(self):
        s = hourly(100, start="2024-01-01 02:00")                  # data starting mid-bucket
        out, dropped = h.to_4h(s)
        assert (out.index.hour % 4 == 0).all() and (out.index.minute == 0).all()
        assert out.index[0] == pd.Timestamp("2024-01-01 04:00") and dropped == 2      # the first (00:00, hours 02-03 only) and last (04:00, hours 04-05 only) buckets are incomplete -> dropped, not filled

    def test_missing_hour_drops_the_bar_and_nothing_is_filled(self):
        s = hourly(48).drop(pd.Timestamp("2024-01-01 09:00"))
        out, dropped = h.to_4h(s)
        assert dropped == 1 and pd.Timestamp("2024-01-01 08:00") not in out.index and len(out) == 11


class TestResample1w:
    def test_weeks_start_monday_and_match_source(self):
        s = daily(60, start="2024-01-04")                           # a Thursday: first partial week must be dropped
        out, dropped = h.to_1w(s)
        assert (out.index.weekday == 0).all() and dropped >= 1 and out.index[0] == pd.Timestamp("2024-01-08")
        for t in out.index:
            w = s.loc[t:t + pd.Timedelta(days=6)]
            assert len(w) == 7
            assert out.loc[t, "open"] == w["open"].iloc[0] and out.loc[t, "close"] == w["close"].iloc[-1]
            assert out.loc[t, "high"] == w["high"].max() and out.loc[t, "low"] == w["low"].min() and abs(out.loc[t, "volume"] - w["volume"].sum()) < 1e-12

    def test_incomplete_final_week_dropped_and_missing_day_drops_week(self):
        s = daily(30, start="2024-01-01")                           # Monday start; 30 days = 4 full weeks + 2 days
        out, dropped = h.to_1w(s)
        assert len(out) == 4 and dropped == 1
        out2, dropped2 = h.to_1w(s.drop(pd.Timestamp("2024-01-10")))
        assert len(out2) == 3 and dropped2 == 2


class TestReturns:
    def test_returns_between_adjacent_bars_only(self):
        s = hourly(10).drop(pd.Timestamp("2024-01-01 05:00"))
        r = h.bar_returns(s, h.STEP["1h"])
        assert pd.Timestamp("2024-01-01 06:00") not in r.index and len(r) == 7       # 9 bars left -> 8 diffs, minus the one spanning the gap
        t = pd.Timestamp("2024-01-01 03:00")
        assert abs(r.loc[t] - (s.loc[t, "close"] / s.loc[t - pd.Timedelta(hours=1), "close"] - 1)) < 1e-15


class TestFormulas:
    def test_break_even_accuracy(self):
        assert abs(h.p_break_even(0.02, 0.01) - 0.75) < 1e-12 and abs(h.p_break_even(0.01, 0.004) - 0.70) < 1e-12

    def test_n_needed_and_years(self):
        assert abs(h.n_needed(0.55) - 2.8 ** 2 * 0.25 / 0.05 ** 2) < 1e-9
        assert np.isnan(h.n_needed(1.0)) and np.isnan(h.n_needed(1.3))

    def test_impossible_cell_reported_as_impossible_and_not_reachable(self):
        r = pd.Series([0.001, -0.001, 0.001, -0.001] * 20)
        row = h.row_for(r, "1h", 0.01)
        assert row["p_be_text"] == "impossible" and np.isnan(row["p_be"]) and not row["potentially_reachable"] and np.isnan(row["years_needed"])

    def test_reachable_flag_and_reference_gap(self):
        r = pd.Series([0.2, -0.2] * 50)                             # m = 0.2
        row = h.row_for(r, "1d", 0.01)                              # p_be = 0.5 + 0.01/0.4 = 0.525
        assert abs(row["p_be"] - 0.525) < 1e-12 and row["potentially_reachable"] and abs(row["gap_to_ref_pp"] - (0.525 - 0.509) * 100) < 1e-9
        assert abs(row["years_needed"] - h.n_needed(0.525) / 365.0) < 1e-9
        assert not h.row_for(pd.Series([0.05, -0.05] * 50), "1d", 0.01)["potentially_reachable"]      # p_be = 0.6

    def test_distribution_stats(self):
        r = pd.Series(np.arange(1, 101) / 1000.0)
        row = h.row_for(r, "1d", 0.01)
        assert abs(row["mean_abs"] - 0.0505) < 1e-12 and abs(row["median_abs"] - 0.0505) < 1e-12 and row["p25_abs"] < row["median_abs"] < row["p75_abs"]


class TestTables:
    def test_by_year_split_and_full_history_cover_all_costs(self):
        idx = pd.date_range("2022-06-01", "2024-03-01", freq="D")
        r = pd.Series(np.random.default_rng(0).normal(0, 0.03, len(idx)), index=idx)
        full, by_year = h.build_tables({("BTCUSDT", "1d"): r})
        assert len(full) == 3 and set(full["cost"]) == {"CHEAP", "BASE", "STRESS"} and set(by_year["year"]) == {2022, 2023, 2024}
        assert not by_year["thin_year"].any() and h.MIN_BARS_YEAR == 30
        assert abs(full[full.cost == "BASE"]["mean_abs"].iloc[0] - r.abs().mean()) < 1e-15
        assert abs(h.ROUND_TRIP["CHEAP"] - 0.004) < 1e-15 and abs(h.ROUND_TRIP["BASE"] - 0.01) < 1e-15 and abs(h.ROUND_TRIP["STRESS"] - 0.02) < 1e-15


class TestHourlyLoader:
    def _zip(self, rows):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("x.csv", "\n".join(",".join(str(v) for v in r) for r in rows))
        return b.getvalue()

    def row(self, ms):
        return [ms, 100, 105, 95, 102, 10, ms + 3_599_999, 1000, 5, 1, 1, 0]

    def test_hourly_parse_keeps_hours_ms_and_us(self):
        t0 = int(pd.Timestamp("2024-01-01 00:00").value // 1_000_000)
        a = sd.parse_zip(self._zip([self.row(t0 + i * 3_600_000) for i in range(3)]), "x", align_ms=3_600_000)
        b = sd.parse_zip(self._zip([self.row((t0 + i * 3_600_000) * 1000) for i in range(3)]), "x", align_ms=3_600_000)
        assert list(a.index) == list(b.index) == list(pd.date_range("2024-01-01", periods=3, freq="h"))
        with pytest.raises(sd.DataError, match="aligned"):
            sd.parse_zip(self._zip([self.row(t0 + 60_000)]), "x", align_ms=3_600_000)

    def test_gap_runs_on_hourly_grid_logged_not_filled(self):
        s = hourly(30).drop(pd.date_range("2024-01-01 05:00", periods=3, freq="h")).drop(pd.Timestamp("2024-01-01 20:00"))
        g = h.find_gaps_step(s.index, h.STEP["1h"])
        assert g["n_missing"].tolist() == [3, 1] and len(s) == 26

    def test_off_grid_hourly_bars_are_dropped_and_logged_not_snapped(self):
        t0 = int(pd.Timestamp("2024-01-01 00:00").value // 1_000_000)
        rows = [self.row(t0), self.row(t0 + 3_600_000), self.row(t0 + 2 * 3_600_000 + 28 * 60_000), self.row(t0 + 3 * 3_600_000)]
        out = sd.parse_zip(self._zip(rows), "x", align_ms=3_600_000, on_misaligned="drop")
        assert list(out.index) == [pd.Timestamp("2024-01-01 00:00"), pd.Timestamp("2024-01-01 01:00"), pd.Timestamp("2024-01-01 03:00")]
        assert out.attrs["dropped_off_grid"] == [pd.Timestamp("2024-01-01 02:28")]
        with pytest.raises(sd.DataError, match="aligned"):
            sd.parse_zip(self._zip(rows), "x", align_ms=3_600_000)               # the default stays strict


def test_empty_flat_zero_volume_bars_dropped_other_bad_bars_kept_for_the_check():
    s = hourly(10)
    s.iloc[3] = [50.0, 50.0, 50.0, 50.0, 0.0]
    out, empty = h.drop_empty_bars(s)
    assert len(out) == 9 and empty == [s.index[3]]
    s2 = hourly(10)
    s2.iloc[4, s2.columns.get_loc("volume")] = 0.0                    # zero volume but not flat: must still fail the sanity check
    out2, empty2 = h.drop_empty_bars(s2)
    assert len(out2) == 10 and empty2 == []
    with pytest.raises(sd.DataError):
        sd.check_bars(out2)
