#!/usr/bin/env python3
"""
study38_m1_pull.py -- READ-ONLY M1 history pull for Study 38 (USDJPY, EURUSD, GBPUSD) from the demo terminal.  Approved by the owner 2026-12-31 for Study 38 ONLY.
No order function is imported or called; the account must be a DEMO account (refuses otherwise); the login number is never printed or stored.
Bug #22: copy_rates_range reads its bounds as SERVER time: pass server-naive datetimes with tzinfo=UTC.  Bar times returned are server-time epochs; saved as naive server-time labels (the repo convention).
Output: data/study38_raw/{SYMBOL}_M1.csv (git-ignored) and a depth report.
"""
import datetime as dt
import os
import sys

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "data", "study38_raw")
SYMBOLS = ("USDJPY", "EURUSD", "GBPUSD")
FIRST_YEAR = 2010


def main():
    import MetaTrader5 as mt5
    if not mt5.initialize():
        print("terminal not reachable:", mt5.last_error())
        return 2
    try:
        ai = mt5.account_info()
        if ai is None or ai.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
            print("REFUSED: not a demo account")
            return 3
        print("server:", ai.server, "| demo account | terminal build", mt5.terminal_info().build)
        os.makedirs(OUT, exist_ok=True)
        for sym in SYMBOLS:
            mt5.symbol_select(sym, True)
            parts = []
            y, m = FIRST_YEAR, 1
            today = dt.date.today()
            while (y, m) <= (today.year, today.month):                # monthly chunks: the terminal returns at most maxbars (100,000) per call
                a = dt.datetime(y, m, 1, tzinfo=dt.timezone.utc)
                b = dt.datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=dt.timezone.utc)
                r = mt5.copy_rates_range(sym, mt5.TIMEFRAME_M1, a, b)
                if r is not None and len(r):
                    parts.append(pd.DataFrame(r))
                y, m = (y + 1, 1) if m == 12 else (y, m + 1)
            if not parts:
                print(sym, "no M1 data")
                continue
            df = pd.concat(parts).drop_duplicates("time").sort_values("time")
            df["time"] = pd.to_datetime(df["time"], unit="s")          # server-time epoch -> naive server-time label
            df = df.rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "tick_volume": "Volume"})[["time", "Open", "High", "Low", "Close", "Volume", "spread"]]
            df.to_csv(os.path.join(OUT, f"{sym}_M1.csv"), index=False)
            yrs = df.groupby(df["time"].dt.year).size().to_dict()
            print(f"{sym}: {len(df)} M1 bars, first {df['time'].iloc[0]}, last {df['time'].iloc[-1]} (server time); bars per year {yrs}")
    finally:
        mt5.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
