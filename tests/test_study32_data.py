"""Study 32 data loader: universe, summary, tracked-raw-file and key-leak guards, missing-key message.  No network."""
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study32_data as d  # noqa: E402


def bars(n=60, start="2024-01-01", seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    op = np.r_[close[0], close[:-1]]
    return pd.DataFrame({"open": op, "high": np.maximum(op, close) * 1.002, "low": np.minimum(op, close) * 0.998, "close": close, "volume": 1000.0}, index=idx)


def test_universe():
    assert d.TICKERS32 == ("MTUM", "QUAL", "VLUE", "USMV", "SPY", "BIL")


def test_summary_reports_first_dates_and_gaps_vs_spy():
    spy = bars()
    qual = spy.iloc[10:].drop(spy.index[20])
    s = d.summary({"SPY": spy, "QUAL": qual})
    row = s[s.ticker == "QUAL"].iloc[0]
    assert row.first_bar == f"{spy.index[10]:%Y-%m-%d}" and row.days_missing_vs_spy_calendar == 1


def test_missing_key_fails_with_clear_message(monkeypatch, tmp_path):
    monkeypatch.delenv("TIINGO_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="TIINGO_API_KEY is not set"):
        d.load_ticker("MTUM", str(tmp_path))
    assert os.listdir(tmp_path) == []


def test_month_helpers_are_the_study31_ones():
    b = bars(80)
    assert d.month_first_open(b).iloc[0] == b["open"].iloc[0]
    assert d.month_last_close(b).index[-1] == pd.Period("2024-03", "M")


def test_no_raw_price_file_is_tracked_by_git():
    try:
        tracked = subprocess.run(["git", "ls-files", "data/stocks"], cwd=REPO, capture_output=True, text=True, check=True).stdout.split()
    except Exception:
        pytest.skip("git unavailable")
    assert tracked == [], f"raw price files must never be committed (Tiingo terms): {tracked}"


def test_api_key_value_never_in_committed_sources_or_results():
    key = os.environ.get("TIINGO_API_KEY", "")
    if len(key) < 20:
        pytest.skip("key not in this process environment")
    for root in ("src", "tests", "results"):
        for dp, _, fs in os.walk(os.path.join(REPO, root)):
            for f in fs:
                if f.endswith((".py", ".md", ".csv", ".json")):
                    assert key not in open(os.path.join(dp, f), encoding="utf-8", errors="ignore").read(), f
