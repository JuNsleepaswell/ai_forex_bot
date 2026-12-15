#!/usr/bin/env python3
"""
study17_fetch.py -- read-only MT5 history pull for Study 17 (H1, H4, D1 for the seven Study 17 instruments).

Same ingestion as src/01_mt5_multiframe_ingestion.py (copy_rates_range, widest start first, written as
time/Open/High/Low/Close/Volume with the broker's pseudo-UTC timestamps), with two fixes:
  * every datetime-bounded query goes through broker_cost_audit._to_server_bounds (Bug #22; the original
    script passed raw naive datetimes);
  * it refuses to run unless the connected account is on the expected server (default MetaQuotes-Demo), so a
    different terminal that happens to be open (e.g. a prop-firm account) is never read.
No orders, no account changes.  symbol_select() only adds a symbol to Market Watch (needed for history).

  python src/study17_fetch.py --check      # connect, verify server, detect UTC offset, symbol availability; writes nothing
  python src/study17_fetch.py --fetch      # as --check, then write data/study17_demo/{T}_{H1,H4,D1}.csv
"""
import argparse
import os
import sys
from datetime import datetime, timezone

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import MetaTrader5 as mt5  # noqa: E402
from broker_cost_audit import _detect_broker_offset, _to_server_bounds  # noqa: E402
from study17_candlestick import INSTRUMENTS  # noqa: E402

EXPECTED_SERVER = "MetaQuotes-Demo"
TIMEFRAMES = {"H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4, "D1": mt5.TIMEFRAME_D1}
START_YEARS = [2010, 2015, 2018, 2020, 2021, 2022]      # widest first, as in 01_mt5_multiframe_ingestion.py
ORIGINAL_BROKER_OFFSET_H = 3                             # Study 13a (measured 2026-08-27, summer)
DEMO_DIR = os.path.join(REPO, "data", "study17_demo")      # isolated: no other study reads demo prices
DATA_DIR = os.environ.get("AI_FOREX_DATA_DIR", DEMO_DIR)


def connect(path: str | None = None) -> dict:
    ok = mt5.initialize(path) if path else mt5.initialize()
    if not ok:
        raise SystemExit(f"initialize() failed: {mt5.last_error()}")
    a = mt5.account_info()
    if a is None or a.server != EXPECTED_SERVER:
        srv = a.server if a else None
        mt5.shutdown()
        raise SystemExit(f"REFUSING: connected server is {srv!r}, expected {EXPECTED_SERVER!r}. Nothing was read.")
    return {"server": a.server, "company": a.company, "terminal": mt5.terminal_info().name}


def fetch(symbol: str, tf_const: int, offset_h: int) -> pd.DataFrame | None:
    mt5.symbol_select(symbol, True)
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    rates = None
    for y in START_YEARS:
        srv_from, srv_to = _to_server_bounds(datetime(y, 1, 1), now_utc, offset_h)          # Bug #22
        rates = mt5.copy_rates_range(symbol, tf_const, srv_from.replace(tzinfo=timezone.utc), srv_to.replace(tzinfo=timezone.utc))
        if rates is not None and len(rates) > 0:
            break
    if rates is None or len(rates) == 0:
        return None
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s")
    df = df.set_index("time").rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "tick_volume": "Volume"})
    return df[["Open", "High", "Low", "Close", "Volume"]]


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--fetch", action="store_true")
    ap.add_argument("--path", default=None, help="explicit terminal64.exe (starts that terminal); default: attach to the running one")
    a = ap.parse_args()
    info = connect(a.path)
    print("connected:", info)
    off = _detect_broker_offset()                         # Bug #4 method (tick + M1 bar cross-check)
    h = off["offset_hours"]
    print(f"DETECTED SERVER OFFSET: UTC{h:+d}  (bar cross-check {off['offset_bar_cross_check']}, agreement {off['agreement']}); "
          f"original broker (Study 13a, Aug 2026): UTC{ORIGINAL_BROKER_OFFSET_H:+d}")
    for s in INSTRUMENTS:
        i = mt5.symbol_info(s)
        print(f"  {s}: {'found' if i else 'MISSING'}")
    if a.check:
        mt5.shutdown()
        return
    os.makedirs(DATA_DIR, exist_ok=True)
    for s in INSTRUMENTS:
        for name, tf in TIMEFRAMES.items():
            df = fetch(s, tf, h)
            if df is None:
                print(f"  {s} {name}: NO DATA")
                continue
            p = os.path.join(DATA_DIR, f"{s}_{name}.csv")
            df.to_csv(p)
            print(f"  {s} {name}: {len(df)} rows {df.index[0]} .. {df.index[-1]} -> {p}")
    mt5.shutdown()


if __name__ == "__main__":
    main()
