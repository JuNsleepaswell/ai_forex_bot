#!/usr/bin/env python3
"""
bug31_clock.py -- Bug #31: pre-2014-11-24 H1 / M15 bar labels sit one hour EARLIER than the 2015+ convention.

Evidence (results/AUDIT.md, Bug #31; tests/test_bug31_clock.py): the ECB EUR/USD-family 14:15 Berlin reference rates fall in the
H1 bar labelled one hour earlier before 2014-11-24 and in the bar of the same label after it (13 FX pairs, H1 and M15); H4 and D1
files reproduce the H1 files exactly at the same labels, so they share the offset.  XAUUSD shows no offset.  US500 is unvalidated.

correct_clock(df, pair, tf)
    H1 / M15, 13 validated FX pairs: bars labelled before SWITCH get +1 hour.  Bars that land on a Saturday after the shift are
    DROPPED: they are the feed's post-close stub bars (the last label of a pre-switch week, near-zero tick volume, median 1-8, range
    ~0-1 pip, in 2011-2013 weeks), which the 2015+ files do not contain.  XAUUSD: unchanged.  US500: rows before 2016-01-01 are
    excluded (unvalidated; its own session convention also changes around 2015-16).  H4 and D1 are NOT relabelled: rebuild them
    from the corrected H1 with rebuild_h4 / rebuild_d1 (the 2015+ files are exactly the H1 aggregation, test-verified).

KNOWN, NOT FABRICATED: after the shift a pre-switch week opens at 01:00 (label) and has no 00:00 bar.  The 2015+ files have a thin
Monday 00:00 bar; the pre-switch files never contained the true first hour, and it is NOT reconstructed.  The first H4 bar of such a
week therefore holds 3 H1 bars (01-03) and the first D1 bar 23 H1 bars.
"""
import pandas as pd

SWITCH = pd.Timestamp("2014-11-24")          # labels strictly before this get +1h
VALIDATED_FX = ("AUDCAD", "AUDNZD", "AUDUSD", "CADCHF", "EURAUD", "EURGBP", "EURUSD", "GBPUSD", "NZDCAD", "NZDUSD", "USDCAD",
                "USDCHF", "USDJPY")
UNSHIFTED = ("XAUUSD",)
US500_FIRST_VALID = pd.Timestamp("2016-01-01")
SHIFT = pd.Timedelta(hours=1)


def correct_clock(df: pd.DataFrame, pair: str, tf: str, return_report: bool = False):
    """Return a corrected COPY of an H1 / M15 frame indexed by bar label.  See the module docstring."""
    if tf in ("H4", "D1"):
        raise ValueError("H4/D1 are rebuilt from corrected H1: use rebuild_h4 / rebuild_d1")
    if tf not in ("H1", "M15"):
        raise ValueError(f"unknown timeframe {tf}")
    if not isinstance(df.index, pd.DatetimeIndex):
        raise TypeError("index must be a DatetimeIndex of bar labels")
    out = df.sort_index().copy()
    rep = {"pair": pair, "tf": tf, "n_in": int(len(out)), "n_shifted": 0, "n_saturday_stub_dropped": 0, "n_excluded_pre_2016": 0}
    if pair in VALIDATED_FX:
        pre = out.index < SWITCH
        rep["n_shifted"] = int(pre.sum())
        idx = out.index.to_series()
        idx[pre] = idx[pre] + SHIFT
        out.index = pd.DatetimeIndex(idx.values, name=df.index.name)
        assert out.index.is_unique, "shift created duplicate labels at the switch"
        assert out.index.is_monotonic_increasing, "shift broke the ordering at the switch"
        sat = out.index.dayofweek == 5
        rep["n_saturday_stub_dropped"] = int(sat.sum())
        out = out[~sat]
    elif pair in UNSHIFTED:
        pass
    elif pair == "US500":
        keep = out.index >= US500_FIRST_VALID
        rep["n_excluded_pre_2016"] = int((~keep).sum())
        out = out[keep]
    else:
        raise ValueError(f"{pair}: clock not validated, refusing to guess")
    rep["n_out"] = int(len(out))
    return (out, rep) if return_report else out


def _agg(g):
    return pd.Series({"Open": g["Open"].iloc[0], "High": g["High"].max(), "Low": g["Low"].min(), "Close": g["Close"].iloc[-1],
                      "Volume": g["Volume"].sum() if "Volume" in g else float("nan")})


def rebuild_h4(h1: pd.DataFrame) -> pd.DataFrame:
    """H4 bars = aggregation of the H1 bars whose label falls in [00,04),[04,08)...; label = the H4 start hour."""
    cols = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in h1.columns]
    g = h1[cols].groupby(h1.index.floor("4h"))
    out = pd.DataFrame({"Open": g["Open"].first(), "High": g["High"].max(), "Low": g["Low"].min(), "Close": g["Close"].last()})
    if "Volume" in cols:
        out["Volume"] = g["Volume"].sum()
    out.index.name = h1.index.name
    return out


def rebuild_d1(h1: pd.DataFrame) -> pd.DataFrame:
    """D1 bars = aggregation of the H1 bars of one label date; label = that date at 00:00."""
    cols = [c for c in ("Open", "High", "Low", "Close", "Volume") if c in h1.columns]
    g = h1[cols].groupby(h1.index.normalize())
    out = pd.DataFrame({"Open": g["Open"].first(), "High": g["High"].max(), "Low": g["Low"].min(), "Close": g["Close"].last()})
    if "Volume" in cols:
        out["Volume"] = g["Volume"].sum()
    out.index.name = h1.index.name
    return out
