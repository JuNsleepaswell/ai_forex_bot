"""Study 31 data loader: month conventions, tracked-raw-file guard, key never in committed files.  No network."""
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study31_data as d  # noqa: E402


def bars(n=120, start="2024-01-01", seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    op = np.r_[close[0], close[:-1]]
    return pd.DataFrame({"open": op, "high": np.maximum(op, close) * 1.002, "low": np.minimum(op, close) * 0.998, "close": close, "volume": 1000.0}, index=idx)


class TestMonthHelpers:
    def test_first_open_is_first_trading_day_of_month(self):
        b = bars(80)
        fo = d.month_first_open(b)
        for per in fo.index[:3]:
            m = b[b.index.to_period("M") == per]
            assert fo.loc[per] == m["open"].iloc[0]

    def test_last_close_is_last_trading_day_and_final_incomplete_month_dropped(self):
        b = bars(80)                                                    # ends in April 2024 mid-month
        lc = d.month_last_close(b)
        assert lc.index[-1] == pd.Period("2024-03", "M")
        assert lc.loc[pd.Period("2024-01", "M")] == b[b.index.month == 1]["close"].iloc[-1]
        full = bars(23, start="2024-01-01")                             # 23 business days = ends 2024-01-31 (a Wednesday): month complete
        assert full.index[-1] == pd.Timestamp("2024-01-31") and d.month_last_close(full).index[-1] == pd.Period("2024-01", "M")

    def test_month_last_date(self):
        b = bars(80)
        md = d.month_last_date(b)
        assert md.loc[pd.Period("2024-01", "M")] == pd.Timestamp("2024-01-31")


class TestSummaryAndGuards:
    def test_summary_reports_first_date_and_gaps_vs_spy(self):
        spy = bars(60)
        efa = spy.iloc[10:].drop(spy.index[20])
        s = d.summary({"SPY": spy, "EFA": efa})
        assert s.loc[s.ticker == "EFA", "first_bar"].iloc[0] == f"{spy.index[10]:%Y-%m-%d}" and s.loc[s.ticker == "EFA", "days_missing_vs_spy_calendar"].iloc[0] == 1

    def test_universe(self):
        assert d.TICKERS31 == ("SPY", "EFA", "IEF", "VNQ", "GSG", "ACWX", "AGG", "BIL")

    def test_no_raw_price_file_is_tracked_by_git(self):
        try:
            tracked = subprocess.run(["git", "ls-files", "data/stocks"], cwd=REPO, capture_output=True, text=True, check=True).stdout.split()
        except Exception:
            pytest.skip("git unavailable")
        assert tracked == [], f"raw price files must never be committed (Tiingo terms): {tracked}"

    def test_api_key_value_never_in_committed_sources_or_results(self):
        key = os.environ.get("TIINGO_API_KEY", "")
        if len(key) < 20:
            pytest.skip("key not in this process environment")
        for root in ("src", "tests", "results"):
            for dp, _, fs in os.walk(os.path.join(REPO, root)):
                for f in fs:
                    if f.endswith((".py", ".md", ".csv", ".json")):
                        assert key not in open(os.path.join(dp, f), encoding="utf-8", errors="ignore").read(), f
