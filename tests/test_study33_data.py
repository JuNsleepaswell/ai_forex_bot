"""Study 33 data loader: universe, drop-last-row convention, integrity checks, real-file summary when present."""
import os
import sys

import numpy as np
import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study33_data as d  # noqa: E402


def frame(n=30, start="2020-01-06"):
    idx = pd.bdate_range(start, periods=n)
    c = 100 + np.arange(n) * 0.1
    return pd.DataFrame({"Open": c, "High": c + 0.5, "Low": c - 0.5, "Close": c + 0.05}, index=idx)


def write(tmp, name, df):
    out = df.copy()
    out.index.name = "time"
    out.reset_index().to_csv(os.path.join(tmp, f"{name}_D1.csv"), index=False)


def test_universe_is_five_fx_pairs_plus_gold_and_excludes_usdchf():
    assert d.FX_PAIRS == ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD") and d.GOLD == "XAUUSD" and "USDCHF" not in d.ALL


def test_last_row_is_dropped_and_no_2018_cut(tmp_path):
    df = frame(30, "2010-01-04")
    write(str(tmp_path), "EURUSD", df)
    out = d.load_d1("EURUSD", str(tmp_path))
    assert len(out) == 29 and out.index[0] == pd.Timestamp("2010-01-04") and out.index[-1] == df.index[-2]


@pytest.mark.parametrize("bad", ["dup", "nan", "neg", "ohlc", "gap"])
def test_integrity_checks_reject(bad):
    df = frame()
    if bad == "dup":
        df = pd.concat([df, df.iloc[[3]]]).sort_index()
    elif bad == "nan":
        df.iloc[4, 0] = np.nan
    elif bad == "neg":
        df.iloc[4, 3] = -1.0
    elif bad == "ohlc":
        df.iloc[5, 1] = df.iloc[5, 3] - 1.0
    elif bad == "gap":
        df = df.drop(df.index[6:12])
    with pytest.raises(ValueError):
        d.check_d1(df, "T")


def test_known_gap_is_tolerated_only_for_the_listed_ticker_and_date():
    df = frame(30, "2013-06-17").drop(frame(30, "2013-06-17").index[10:14])        # hole before the 14th bar
    gap_day = f"{df.index[10]:%Y-%m-%d}"
    d.KNOWN_GAPS["TESTPAIR"] = (gap_day,)
    try:
        d.check_d1(df, "TESTPAIR")
        with pytest.raises(ValueError):
            d.check_d1(df, "OTHER")
    finally:
        del d.KNOWN_GAPS["TESTPAIR"]
    assert d.KNOWN_GAPS == {"USDJPY": ("2013-07-04",)}


def test_summary_counts_missing_weekdays():
    df = frame(20).drop(frame(20).index[7])
    s = d.summary({"EURUSD": df}).iloc[0]
    assert s.bars == 19 and s.missing_weekdays == 1


def test_real_files_when_available():
    try:
        frames = d.load_all()
    except FileNotFoundError:
        pytest.skip("D1 files not available")
    for t in d.ALL:
        assert frames[t].index[0] == pd.Timestamp("2010-01-04") and len(frames[t]) > 4300
