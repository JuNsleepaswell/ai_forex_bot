"""
Rate source staleness diagnostic for Study 9.

Checks every series in RATE_SOURCES against the LIVE FRED endpoint.
Compares cached CSV last dates vs live endpoint last dates (Section 2 is
machine-generated, not reconciled by hand).
Also builds the rate panel exactly as _load_rates() does and reports
non-NaN currency count per month from 2024-01 onward.

Run this script and inspect the output before treating Study 9 published
numbers as reproducible from source.

Usage:  python src/rate_source_diagnostics.py
"""

import os
import sys
from datetime import date, timedelta
from io import StringIO

import numpy as np
import pandas as pd
import requests

# Rate cache lives at data/lowfreq/rates/ relative to repo root.
# This file is at src/rate_source_diagnostics.py, so repo root is one level up.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(REPO_ROOT, "data", "lowfreq", "rates")

STALENESS_CUTOFF_MONTHS = 4
TODAY = date.today()
STALENESS_CUTOFF = TODAY - timedelta(days=STALENESS_CUTOFF_MONTHS * 31)

RATE_SOURCES = {
    "USD": "FEDFUNDS",
    "EUR": "ECBDFR",
    "GBP": "IRSTCI01GBM156N",
    "JPY": "IRSTCI01JPM156N",
    "AUD": "IRSTCI01AUM156N",
    "NZD": "IRSTCI01NZM156N",
    "CAD": "IRSTCI01CAM156N",
    "CHF": "IRSTCI01CHM156N",
    "NOK": "IRSTCI01NOM156N",
    "SEK": "IRSTCI01SEM156N",
}

N_LONG = 3
N_SHORT = 3
START_DATE = "2000-01-01"


def fetch_live(series_id: str) -> pd.Series:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    df = pd.read_csv(StringIO(resp.text), index_col=0, parse_dates=True)
    df.columns = [series_id]
    df.replace(".", np.nan, inplace=True)
    df[series_id] = pd.to_numeric(df[series_id], errors="coerce")
    return df.squeeze().dropna()


def read_cache(series_id: str) -> pd.Series | None:
    path = os.path.join(CACHE_DIR, f"{series_id}.csv")
    if not os.path.exists(path):
        return None
    try:
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        return df.squeeze().dropna()
    except Exception:
        return None


def is_live(last_date: pd.Timestamp) -> bool:
    return last_date.date() >= STALENESS_CUTOFF


print("=" * 100)
print(f"Rate source diagnostics — run date {TODAY}, staleness cutoff {STALENESS_CUTOFF}")
print("=" * 100)

# ── Section 1: Live FRED endpoint ─────────────────────────────────────────────
print("\nSECTION 1: Live FRED endpoint — first date, last date, n obs, last 3 values")
print(f"{'CCY':<5} {'Series':<30} {'First':<8} {'Last':<8} {'N':>5} {'Last val':>9}  {'Last 3 (date val)':<45} Status")
print("-" * 115)

live_series: dict[str, pd.Series] = {}
for ccy, sid in RATE_SOURCES.items():
    try:
        s = fetch_live(sid)
        from_2000 = s.loc[START_DATE:].dropna()
        first = from_2000.index[0].strftime("%Y-%m") if len(from_2000) else "n/a"
        last_date = s.index[-1]
        last3 = s.tail(3)
        l3_str = "  ".join(f"{d.strftime('%Y-%m')} {float(v):.3f}" for d, v in zip(last3.index, last3.values))
        status = "LIVE" if is_live(last_date) else "DISCONTINUED"
        print(f"  {ccy:<4} {sid:<30} {first:<8} {last_date.strftime('%Y-%m'):<8} {len(from_2000):>5} "
              f"{float(s.iloc[-1]):>9.3f}  {l3_str:<45} {status}")
        live_series[ccy] = s
    except Exception as e:
        print(f"  {ccy:<4} {sid:<30} ERROR: {str(e)[:60]}")

# ── Section 2: Cache vs live (machine-generated) ───────────────────────────────
print("\n" + "=" * 100)
print("SECTION 2: Cache vs live — reproducibility check")
print(f"  Cache directory: {CACHE_DIR}")
print(f"  (Cache ahead of live → results used data FRED no longer serves)")
print("=" * 100)
print(f"{'CCY':<5} {'Series':<30} {'Cache last':<12} {'Live last':<12} {'Verdict'}")
print("-" * 80)

for ccy, sid in RATE_SOURCES.items():
    cached = read_cache(sid)
    live = live_series.get(ccy)

    if cached is None:
        print(f"  {ccy:<4} {sid:<30} {'NO CACHE':<12} {live.index[-1].strftime('%Y-%m') if live is not None else 'ERROR':<12} CANNOT COMPARE (no cache)")
        continue
    if live is None:
        print(f"  {ccy:<4} {sid:<30} {cached.index[-1].strftime('%Y-%m'):<12} {'ERROR':<12} CANNOT COMPARE (live fetch failed)")
        continue

    cache_last = cached.index[-1]
    live_last = live.index[-1]

    if cache_last > live_last:
        gap = (cache_last.year - live_last.year) * 12 + (cache_last.month - live_last.month)
        verdict = f"CACHE AHEAD BY {gap}m -- NOT reproducible from source"
    elif cache_last < live_last:
        gap = (live_last.year - cache_last.year) * 12 + (live_last.month - cache_last.month)
        verdict = f"live ahead by {gap}m -- re-run would extend"
    else:
        verdict = "MATCH -- reproducible"

    print(f"  {ccy:<4} {sid:<30} {cache_last.strftime('%Y-%m'):<12} {live_last.strftime('%Y-%m'):<12} {verdict}")

# ── Section 3: Rate panel non-NaN counts per month ────────────────────────────
print("\n" + "=" * 100)
print("SECTION 3: Rate panel non-NaN count per month — LIVE DATA, 2024-01 onward")
print(f"  Built with ffill(limit=3) as _load_rates() does.  N_LONG+N_SHORT = {N_LONG+N_SHORT}")
print("=" * 100)

if live_series:
    df = pd.DataFrame({ccy: s.rename(ccy) for ccy, s in live_series.items()})
    df.index = pd.to_datetime(df.index)
    df = df.resample("ME").last()
    df = df.ffill(limit=3)
    df = df.loc[START_DATE:]
    df = df.dropna(how="all")

    non_usd = [c for c in df.columns if c != "USD"]
    recent = df.loc["2024-01-01":][non_usd]

    print(f"\n  {'Month':<10} {'N':>4}  {'Currencies present'}")
    print("  " + "-" * 75)
    for t, row in recent.iterrows():
        valid = row.dropna()
        n = len(valid)
        present = " ".join(sorted(valid.index.tolist()))
        flag = ""
        if n < N_LONG + N_SHORT:
            flag = " <-- BELOW MINIMUM -- portfolio flat"
        elif n == N_LONG + N_SHORT:
            flag = " <-- AT MINIMUM -- no flat currencies"
        print(f"  {t.strftime('%Y-%m'):<10} {n:>4}  {present}{flag}")

    # Last month with >= N_LONG+N_SHORT+1 (non-degenerate)
    full = df[non_usd].dropna(how="any")
    # Find last month where we have > N_LONG+N_SHORT non-NaN currencies
    count_per_month = df[non_usd].notna().sum(axis=1)
    # With forward fill
    rate_df_for_signal = df[non_usd]
    count_with_ffill = pd.Series({t: rate_df_for_signal.loc[t].notna().sum() for t in rate_df_for_signal.index})

    last_nondegenerate = count_with_ffill[count_with_ffill > N_LONG + N_SHORT].index
    last_nondegenerate_all = count_with_ffill[count_with_ffill >= len(non_usd)].index

    print(f"\n  Last month with > {N_LONG+N_SHORT} non-USD currencies (non-degenerate): "
          f"{last_nondegenerate[-1].strftime('%Y-%m') if len(last_nondegenerate) else 'NEVER'}")
    print(f"  Last month with all {len(non_usd)} non-USD currencies: "
          f"{last_nondegenerate_all[-1].strftime('%Y-%m') if len(last_nondegenerate_all) else 'NEVER'}")
else:
    print("  No live series fetched.")

print("\n" + "=" * 100)
print("Done.")
print("=" * 100)
