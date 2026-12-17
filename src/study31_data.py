#!/usr/bin/env python3
"""
study31_data.py -- Study 31 data loader: Tiingo end-of-day prices for SPY, EFA, IEF, VNQ, GSG, ACWX, AGG, BIL (adjusted for splits and dividends: adjOpen / adjClose).

Reuses the stock-hurdle loader (src/stock_hurdle.py): key ONLY from the environment variable TIINGO_API_KEY (never printed, logged or committed), raw files under
data/stocks/raw/ (git-ignored; Tiingo terms are personal use, no redistribution; a test fails if any raw file is tracked), the same checks (ordering, duplicates,
NaN, OHLC sanity, gaps vs the SPY calendar).  Nothing here computes a strategy result.

Month conventions: month-end = last trading day of each calendar month (the signal uses that day's adjClose); the first trading day of each month is the execution
day (adjOpen).  An unfinished final calendar month is never used for a signal.
"""
import json
import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import stock_hurdle as sh  # noqa: E402
import study30_data as sd  # noqa: E402

TICKERS31 = ("SPY", "EFA", "IEF", "VNQ", "GSG", "ACWX", "AGG", "BIL")
RAW_DIR = sh.RAW_DIR


def load_ticker(ticker: str, raw_dir: str = RAW_DIR) -> pd.DataFrame:
    path = sh.fetch(ticker, raw_dir)                       # downloads only if the raw file is absent; key from the environment only
    df = sh.parse_prices(json.load(open(path)), ticker)
    sh.check_prices(df, ticker)
    return df


def load_all(raw_dir: str = RAW_DIR) -> dict:
    return {t: load_ticker(t, raw_dir) for t in TICKERS31}


def summary(frames: dict) -> pd.DataFrame:
    ref = frames["SPY"].index
    rows = []
    for t, df in frames.items():
        g = sh.weekday_gaps(df)
        rows.append({"ticker": t, "first_bar": f"{df.index.min():%Y-%m-%d}", "last_bar": f"{df.index.max():%Y-%m-%d}", "bars": len(df),
                     "gap_runs_4plus_weekdays": len(g), "days_missing_vs_spy_calendar": sh.symbol_specific_gaps(df, ref)})
    return pd.DataFrame(rows)


# ---- month helpers ------------------------------------------------------------------------------------------------------------------------------------
def month_first_open(df: pd.DataFrame) -> pd.Series:
    """adjOpen on the first trading day of each calendar month, indexed by the month (Period 'M')."""
    return df["open"].groupby(df.index.to_period("M")).first()


def month_last_close(df: pd.DataFrame) -> pd.Series:
    """adjClose on the last trading day of each COMPLETE calendar month, indexed by the month.  The final month is dropped unless the next business day falls in a new month."""
    c = df["close"].groupby(df.index.to_period("M")).last()
    last = df.index[-1]
    complete = (last + pd.offsets.BDay(1)).to_period("M") != last.to_period("M")
    return c if complete else c.iloc[:-1]


def month_last_date(df: pd.DataFrame) -> pd.Series:
    d = pd.Series(df.index, index=df.index).groupby(df.index.to_period("M")).last()
    return d


if __name__ == "__main__":
    fr = load_all()
    print(summary(fr).to_string(index=False))
