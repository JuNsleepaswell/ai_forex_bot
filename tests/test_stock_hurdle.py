"""Stock hurdle table: parsing/checks, weekly/monthly aggregation vs source bars, cost derivation, key handling, raw-data-not-tracked guard.  No network."""
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import stock_hurdle as s  # noqa: E402
import study30_data as sd  # noqa: E402


def bars(n=300, start="2024-01-01", seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    op = np.r_[close[0], close[:-1]]
    return pd.DataFrame({"open": op, "high": np.maximum(op, close) * 1.002, "low": np.minimum(op, close) * 0.998, "close": close, "volume": 1000.0}, index=idx)


class TestRawDataNeverCommitted:
    def test_no_raw_price_file_is_tracked_by_git(self):
        try:
            tracked = subprocess.run(["git", "ls-files", "data/stocks"], cwd=REPO, capture_output=True, text=True, check=True).stdout.split()
        except Exception:
            pytest.skip("git unavailable")
        assert tracked == [], f"raw price files must never be committed (Tiingo terms): {tracked}"

    def test_raw_dir_is_gitignored(self):
        try:
            r = subprocess.run(["git", "check-ignore", "data/stocks/raw/SPY.json"], cwd=REPO, capture_output=True, text=True)
        except Exception:
            pytest.skip("git unavailable")
        assert r.returncode == 0

    def test_api_key_value_never_in_committed_sources_or_results(self):
        key = os.environ.get("TIINGO_API_KEY", "")
        if len(key) < 20:
            pytest.skip("key not in this process environment")
        for root in ("src", "tests", os.path.join("results", "stock_hurdle")):
            for dp, _, fs in os.walk(os.path.join(REPO, root)):
                for f in fs:
                    if f.endswith((".py", ".md", ".csv", ".json")):
                        assert key not in open(os.path.join(dp, f), encoding="utf-8", errors="ignore").read(), f


class TestKey:
    def test_missing_key_fails_with_clear_message_and_no_download(self, monkeypatch, tmp_path):
        monkeypatch.delenv("TIINGO_API_KEY", raising=False)
        with pytest.raises(SystemExit, match="TIINGO_API_KEY is not set"):
            s.fetch("SPY", str(tmp_path))
        assert os.listdir(tmp_path) == []

    def test_http_error_message_does_not_contain_the_key(self, monkeypatch, tmp_path):
        import requests
        monkeypatch.setenv("TIINGO_API_KEY", "SECRETKEY1234567890SECRETKEY1234567890")

        class R:
            status_code = 401
            text = "bad token SECRETKEY1234567890SECRETKEY1234567890"
        monkeypatch.setattr(requests, "get", lambda *a, **k: R())
        with pytest.raises(SystemExit) as e:
            s.fetch("SPY", str(tmp_path))
        assert "SECRETKEY" not in str(e.value) and "401" in str(e.value)

    def test_key_goes_in_header_not_url(self, monkeypatch, tmp_path):
        import requests
        monkeypatch.setenv("TIINGO_API_KEY", "KEYABC")
        seen = {}

        class R:
            status_code = 200
            def json(self):
                return [{"date": "2024-01-02T00:00:00.000Z", "adjOpen": 1, "adjHigh": 1, "adjLow": 1, "adjClose": 1, "adjVolume": 1}]

        def fake(url, headers=None, params=None, timeout=None):
            seen.update(url=url, headers=headers, params=params)
            return R()
        monkeypatch.setattr(requests, "get", fake)
        s.fetch("SPY", str(tmp_path))
        assert "KEYABC" not in seen["url"] and "KEYABC" not in str(seen["params"]) and seen["headers"]["Authorization"] == "Token KEYABC"
        assert s.fetch("SPY", str(tmp_path)).endswith("SPY.json")             # second call reads the file, no new request


class TestParseAndChecks:
    def rows(self):
        return [{"date": f"2024-01-0{d}T00:00:00.000Z", "adjOpen": 10.0, "adjHigh": 11.0, "adjLow": 9.0, "adjClose": 10.5, "adjVolume": 100} for d in (2, 3, 4)]

    def test_parse_uses_adjusted_columns_and_dates(self):
        df = s.parse_prices(self.rows())
        assert list(df.index) == list(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04"])) and df["close"].iloc[0] == 10.5
        with pytest.raises(sd.DataError, match="missing columns"):
            s.parse_prices([{"date": "2024-01-02T00:00:00.000Z", "close": 1}])

    def test_checks(self):
        s.check_prices(bars())
        b = bars()
        with pytest.raises(sd.DataError, match="duplicate"):
            s.check_prices(pd.concat([b, b.iloc[[0]]]))
        with pytest.raises(sd.DataError, match="increasing"):
            s.check_prices(b.iloc[::-1])
        b2 = bars()
        b2.iloc[5, b2.columns.get_loc("low")] = b2["close"].iloc[5] * 1.5
        with pytest.raises(sd.DataError, match="OHLC"):
            s.check_prices(b2)


class TestGapsAndAggregation:
    def test_holidays_are_not_gaps_but_long_runs_are_logged(self):
        b = bars(40).drop(pd.to_datetime(["2024-01-15"]))                  # one-day holiday
        assert s.weekday_gaps(b).empty
        b2 = bars(40).drop(pd.bdate_range("2024-01-10", periods=4))
        g = s.weekday_gaps(b2)
        assert len(g) == 1 and g["n_missing_weekdays"].iloc[0] == 4 and len(b2) == 36

    def test_missing_vs_reference_calendar(self):
        ref = bars(40).index
        b = bars(40).drop(ref[10])
        assert s.symbol_specific_gaps(b, ref) == 1

    def test_weekly_close_is_last_trading_day_of_week_and_matches_source(self):
        b = bars(60)
        c = s.period_closes(b, "1w")
        for per in c.index[:5]:
            week = b[b.index.to_period("W-SUN") == per]
            assert c.loc[per] == week["close"].iloc[-1]
        r, dropped = s.horizon_returns(b, "1w")
        p0, p1 = c.index[3], c.index[4]
        assert abs(r.loc[p1.to_timestamp(how="end").normalize()] - (c.loc[p1] / c.loc[p0] - 1)) < 1e-15 and dropped == 0

    def test_monthly_close_and_incomplete_final_period_dropped(self):
        b = bars(100, start="2024-01-01")                                      # ends mid-May 2024 (index 99 = 2024-05-17)
        c = s.period_closes(b, "1m")
        assert c.index[-1] == pd.Period("2024-04", "M") and c.loc[pd.Period("2024-01", "M")] == b[b.index.month == 1]["close"].iloc[-1]
        cw = s.period_closes(b, "1w")
        assert b.index[-1].dayofweek == 4 and cw.index[-1] == b.index[-1].to_period("W-SUN")      # the last day is a Friday, so that week is complete and kept

    def test_return_never_spans_a_missing_week_or_long_gap(self):
        b = bars(80).drop(pd.bdate_range("2024-02-05", "2024-02-16"))          # two whole weeks missing
        r, dropped = s.horizon_returns(b, "1w")
        assert dropped >= 1
        r1, d1 = s.horizon_returns(b, "1d")
        assert d1 == 1
        assert pd.Timestamp("2024-02-19") not in r1.index                      # first bar after the 10-business-day hole has no return


class TestCostsAndTables:
    def test_cost_derivation_exact(self):
        commission, platform, stamp, fx = 0.0006, 1.98 / 2000, 0.002, 0.005
        sst = 0.08 * (commission + platform)
        assert abs(s.US_BASE - (commission + platform + stamp + sst + fx)) < 1e-15 and abs(s.US_BASE - 0.0087172) < 1e-9
        assert abs(s.COSTS["STRESS"] - 2 * s.US_BASE) < 1e-15 and abs(s.COSTS["CHEAP"] - s.US_BASE / 2) < 1e-15
        assert abs(s.BURSA_BASE - 0.0042) < 1e-15

    def test_row_uses_trading_year_conversion(self):
        r = pd.Series([0.05, -0.05] * 60)
        row = s.ch.row_for(r, "1w", s.COSTS["BASE"], s.BARS_PER_YEAR)
        p = 0.5 + s.COSTS["BASE"] / 0.10
        assert abs(row["p_be"] - p) < 1e-12 and abs(row["years_needed"] - s.ch.n_needed(p) / 52.0) < 1e-9

    def test_build_tables_and_bursa_rows(self):
        idx = pd.date_range("2020-01-31", periods=60, freq="ME")
        r = pd.Series(np.random.default_rng(1).normal(0, 0.04, 60), index=idx)
        full, by_year = s.build_tables({("SPY", "1m"): r})
        assert len(full) == 3 and set(full["cost"]) == {"CHEAP", "BASE", "STRESS"} and set(by_year["year"]) == set(range(2020, 2025))
        bf = s.bursa_frame()
        assert len(bf) == 2 and (bf["status"] == "no data (no free source with terms allowing download)").all() and "p_be" not in bf.columns

    def test_universe(self):
        assert s.ETFS == ("SPY", "QQQ", "IWM", "EFA", "EEM", "TLT", "GLD") and s.LARGE_CAPS == ("AAPL", "MSFT", "AMZN", "JPM", "XOM", "JNJ", "KO") and len(s.TICKERS) == 14

    def test_note_states_fx_share_of_base_cost(self):
        info = pd.DataFrame({"download_date": ["2026-12-17"]})
        note = s.render_note(info)
        assert "FX conversion spread is 57% of the BASE cost" in note and "roughly the CHEAP column" in note
