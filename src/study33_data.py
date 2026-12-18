#!/usr/bin/env python3
"""
study33_data.py -- Study 33 data loader: MT5 D1 bars (MetaQuotes-Demo files pulled in Study 17, data/study17_demo/, git-ignored) for the five FX pairs and gold.

Same file convention as Studies 17/18/27: the final row of each file is the bar still forming at the pull and is dropped.  Unlike Study 27's loader this one does NOT cut the sample
to 2018 (D1 history starts 2010-01-04).  Checks: strictly increasing times, no duplicates, no NaN, positive prices, OHLC consistency, no gap longer than MAX_GAP_DAYS.
Nothing here computes a result.  Raw prices stay local (git-ignored); only derived statistics are ever committed.
"""
import os

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR_REL = "data/study17_demo"
FX_PAIRS = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD")
GOLD = "XAUUSD"
ALL = FX_PAIRS + (GOLD,)
MAX_GAP_DAYS = 5          # weekends are 3 days; holiday weeks up to 4-5
# Documented data hole (seen in Study 27/Step 0, before any result): USDJPY has no bars for 2013-07-01..2013-07-03 (next bar 2013-07-04).  It is tolerated, NOT repaired or filled; indicators and
# hold counts use the bars that exist.  Any other gap longer than MAX_GAP_DAYS fails the load.
KNOWN_GAPS = {"USDJPY": ("2013-07-04",)}


def data_dir() -> str:
    env = os.environ.get("AI_FOREX_DATA_DIR")
    if env:
        return env
    local = os.path.join(REPO, DATA_DIR_REL)
    return local if os.path.isdir(local) else os.path.join(os.path.dirname(REPO), "ai_forex_bot", DATA_DIR_REL)


def check_d1(df: pd.DataFrame, ticker: str, max_gap_days: int = MAX_GAP_DAYS) -> None:
    if not df.index.is_monotonic_increasing:
        raise ValueError(f"{ticker}: times not increasing")
    if df.index.has_duplicates:
        raise ValueError(f"{ticker}: duplicate times")
    if df[["Open", "High", "Low", "Close"]].isna().any().any():
        raise ValueError(f"{ticker}: NaN prices")
    if (df[["Open", "High", "Low", "Close"]] <= 0).any().any():
        raise ValueError(f"{ticker}: non-positive prices")
    bad = (df["High"] < df[["Open", "Close", "Low"]].max(axis=1)) | (df["Low"] > df[["Open", "Close", "High"]].min(axis=1))
    if bad.any():
        raise ValueError(f"{ticker}: {int(bad.sum())} bars with inconsistent OHLC, first {df.index[bad][0]:%Y-%m-%d}")
    gaps = df.index.to_series().diff().dt.days
    big = [x for x in df.index[gaps > max_gap_days] if f"{x:%Y-%m-%d}" not in KNOWN_GAPS.get(ticker, ())]
    if big:
        raise ValueError(f"{ticker}: gap > {max_gap_days} days at {big[0]:%Y-%m-%d}")


def load_d1(ticker: str, directory: str | None = None) -> pd.DataFrame:
    p = os.path.join(directory or data_dir(), f"{ticker}_D1.csv")
    df = pd.read_csv(p, parse_dates=["time"]).drop_duplicates("time").sort_values("time").set_index("time")
    df = df[["Open", "High", "Low", "Close"]].astype(float).iloc[:-1]      # the final row is the bar still forming at the pull
    check_d1(df, ticker)
    return df


def load_all(directory: str | None = None) -> dict:
    return {t: load_d1(t, directory) for t in ALL}


def summary(frames: dict) -> pd.DataFrame:
    rows = []
    for t, df in frames.items():
        wd = pd.bdate_range(df.index[0].normalize(), df.index[-1].normalize())
        rows.append({"ticker": t, "first_bar": f"{df.index[0]:%Y-%m-%d}", "last_bar": f"{df.index[-1]:%Y-%m-%d}", "bars": len(df),
                     "missing_weekdays": len(set(wd) - set(df.index.normalize())), "flat_bars": int((df["High"] == df["Low"]).sum())})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    print(summary(load_all()).to_string(index=False))
