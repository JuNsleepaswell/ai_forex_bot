#!/usr/bin/env python3
"""
study32_data.py -- Study 32 data loader: Tiingo end-of-day prices for MTUM, QUAL, VLUE, USMV (iShares MSCI factor ETFs), SPY (benchmark) and BIL (cash, for excess returns).

Reuses the Study 31 / stock-hurdle loader: key ONLY from the environment variable TIINGO_API_KEY (never printed, logged or committed), raw files under data/stocks/raw/
(git-ignored; Tiingo terms are personal use, no redistribution; a test fails if any raw file is tracked), the same checks (ordering, duplicates, NaN, OHLC sanity,
gaps vs the SPY calendar), adjOpen / adjClose.  Nothing here computes a result.
"""
import json
import os
import sys

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import stock_hurdle as sh  # noqa: E402
import study31_data as sd31  # noqa: E402

TICKERS32 = ("MTUM", "QUAL", "VLUE", "USMV", "SPY", "BIL")
RAW_DIR = sh.RAW_DIR
month_first_open = sd31.month_first_open
month_last_close = sd31.month_last_close


def load_ticker(ticker: str, raw_dir: str = RAW_DIR) -> pd.DataFrame:
    path = sh.fetch(ticker, raw_dir)                       # downloads only if the raw file is absent; key from the environment only
    df = sh.parse_prices(json.load(open(path)), ticker)
    sh.check_prices(df, ticker)
    return df


def load_all(raw_dir: str = RAW_DIR) -> dict:
    return {t: load_ticker(t, raw_dir) for t in TICKERS32}


def summary(frames: dict) -> pd.DataFrame:
    ref = frames["SPY"].index
    rows = []
    for t, df in frames.items():
        g = sh.weekday_gaps(df)
        rows.append({"ticker": t, "first_bar": f"{df.index.min():%Y-%m-%d}", "last_bar": f"{df.index.max():%Y-%m-%d}", "bars": len(df),
                     "gap_runs_4plus_weekdays": len(g), "days_missing_vs_spy_calendar": sh.symbol_specific_gaps(df, ref)})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    print(summary(load_all()).to_string(index=False))
