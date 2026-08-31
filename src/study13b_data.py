#!/usr/bin/env python3
"""
study13b_data.py -- MT5 data pipeline for Study 13b (NDX100, DJI30, USDJPY matched window).

Usage:
  python src/study13b_data.py --date_range_only
      Query date ranges for NDX100 and DJI30 from MT5 and report viability.
      No datasets are written. Run this FIRST; share the output before building.

  python src/study13b_data.py --build [--start_date YYYY-MM-DD] [--end_date YYYY-MM-DD]
      Build SUPER datasets for NDX100, DJI30, and USDJPY (matched window).
      Requires explicit --start_date matching the shared window from --date_range_only.
      Do NOT run without first approving the date range.

MT5 symbol names at this broker: NDX100, DJI30, USDJPY.
All rate queries use _to_server_bounds (Bug #22 fix).

Feature set: same CANDIDATE_FEATURES as execution_study.py, computed from H1 bars only.
(Multi-timeframe merge not used: H4/D1 not available for indices; _resolve_features selects
 only columns that exist in each dataset.)

Gap histogram is reported per instrument BEFORE masking so the 40h threshold choice
can be verified against the actual gap distribution.
"""

import argparse
import os
import sys
import warnings
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Minimum bars for at least two walk-forward windows:
# TRAIN_HOURS + PURGE_BARS + 2 * TEST_HOURS = 8640 + 24 + 2*720 = 10 104
MIN_BARS_TWO_WINDOWS = 8640 + 24 + 2 * 720  # 10 104

# Pull start: try from earliest possible MT5 history (2005) working forward.
# For index CFDs, broker history is often limited to 2–5 years.
PULL_START_YEARS = [2005, 2010, 2015, 2019, 2020, 2021, 2022, 2023]

TARGET_TICKERS  = ["NDX100", "DJI30"]
USDJPY_SUPER    = "data/USDJPY_SUPER_dataset.csv"
USDJPY_MATCHED  = "data/USDJPY_MATCHED_SUPER_dataset.csv"

DATA_DIR = "data"

# Features computed in process_h1 below — must be a superset of
# execution_study.CANDIDATE_FEATURES so _resolve_features finds them.
H1_FEATURES = [
    "FracDiff_Close",
    "H1_Norm_Ret_1", "H1_Norm_Ret_4", "H1_Norm_Ret_12",
    "Vol_Regime", "H1_Autocorr", "H1_ZScore_50",
    "Hour_Sin", "Hour_Cos", "Day_Sin", "Day_Cos",
    "RSI_Velocity", "ATR_Relative",
    "H1_ATR",
]

# Gap histogram bands (hours) for pre-masking report
GAP_BANDS = [
    (0,    1,   "< 1h (intra-session)"),
    (1,    2,   "1–2h"),
    (2,    5,   "2–5h"),
    (5,    12,  "5–12h (maintenance)"),
    (12,   24,  "12–24h (daily close)"),
    (24,   40,  "24–40h"),
    (40,   60,  "40-60h  <- weekend target (index CFDs)"),
    (60,   100, "60–100h"),
    (100,  200, "100–200h"),
    (200,  500, "200–500h (USDJPY holiday range)"),
    (500, 9999, "> 500h"),
]


# ---------------------------------------------------------------------------
# Bug #22 fix: server-time bounds
# ---------------------------------------------------------------------------

def _to_server_bounds(from_utc: datetime, to_utc: datetime,
                      offset_hours: int) -> tuple:
    """Shift UTC datetime bounds to broker server pseudo-UTC.

    MT5 copy_rates_range interprets its from/to arguments in server time, not
    UTC. Passing raw UTC bounds silently omits the most recent offset_hours of
    data. Apply to every copy_rates_range call site.
    """
    return (
        from_utc + timedelta(hours=offset_hours),
        to_utc   + timedelta(hours=offset_hours),
    )


# ---------------------------------------------------------------------------
# MT5 initialization helpers
# ---------------------------------------------------------------------------

def _init_mt5():
    try:
        import MetaTrader5 as mt5
    except ImportError:
        print("[ERROR] MetaTrader5 package not installed.")
        sys.exit(1)
    if not mt5.initialize():
        print(f"[ERROR] mt5.initialize() failed: {mt5.last_error()}")
        sys.exit(1)
    return mt5


def _detect_offset(mt5) -> int:
    """Detect broker UTC offset by comparing server time to UTC now."""
    srv = mt5.symbol_info_tick("EURUSD")
    if srv is None:
        print("[WARN] Cannot detect UTC offset — defaulting to +3")
        return 3
    srv_dt  = datetime.fromtimestamp(srv.time, tz=timezone.utc)
    now_utc = datetime.now(timezone.utc)
    # Offset is the nearest integer hour difference (server leads UTC by offset)
    offset = round((srv_dt - now_utc).total_seconds() / 3600)
    return int(offset)


# ---------------------------------------------------------------------------
# MT5 H1 data pull (fallback through start years)
# ---------------------------------------------------------------------------

def _pull_h1(mt5, symbol: str, offset_h: int,
             start_year: int | None = None,
             end_utc: datetime | None = None) -> pd.DataFrame | None:
    """Pull H1 bars from MT5 for symbol.

    Tries PULL_START_YEARS in order if start_year is None; stops at first success.
    Returns DataFrame with DatetimeIndex (UTC timestamps) and OHLCV columns,
    or None on failure.
    """
    if end_utc is None:
        end_utc = datetime.now(timezone.utc)

    years_to_try = [start_year] if start_year else PULL_START_YEARS

    for year in years_to_try:
        from_utc = datetime(year, 1, 1, tzinfo=timezone.utc)
        srv_from, srv_to = _to_server_bounds(from_utc, end_utc, offset_h)
        rates = mt5.copy_rates_range(
            symbol, mt5.TIMEFRAME_H1,
            srv_from.replace(tzinfo=timezone.utc),
            srv_to.replace(tzinfo=timezone.utc),
        )
        if rates is not None and len(rates) > 0:
            df = pd.DataFrame(rates)
            df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
            df.set_index("time", inplace=True)
            df.index = df.index.tz_localize(None)  # strip tz for consistency with existing datasets
            df.rename(columns={
                "open": "Open", "high": "High", "low": "Low",
                "close": "Close", "tick_volume": "Volume",
            }, inplace=True)
            for col in ["spread", "real_volume"]:
                if col in df.columns:
                    df.drop(columns=[col], inplace=True)
            return df

    return None


# ---------------------------------------------------------------------------
# Gap histogram
# ---------------------------------------------------------------------------

def _gap_histogram(df: pd.DataFrame, ticker: str) -> None:
    """Print a gap histogram of inter-bar time differences before any masking.

    This is the diagnostic the user must approve before choosing a threshold.
    If NDX100 or DJI30 shows no gaps in the 40-60h band, weekend bars may be
    synthetic (broker gap-fills). Report that finding explicitly.
    """
    dt_h = df.index.to_series().diff().dt.total_seconds() / 3600
    dt_h = dt_h.dropna()

    gaps_above_1 = dt_h[dt_h > 1.0]
    total_gaps   = len(gaps_above_1)

    print(f"\n  Gap histogram for {ticker} (gaps > 1h, n={total_gaps:,}):")
    print(f"  {'Band':50s}  {'Count':>7}  {'% of gaps':>10}")
    for lo, hi, label in GAP_BANDS:
        if lo == 0:
            continue  # skip < 1h
        count = int(((dt_h > lo) & (dt_h <= hi)).sum())
        pct   = 100.0 * count / total_gaps if total_gaps > 0 else 0.0
        marker = ""
        if lo == 40 and count == 0 and ticker in ("NDX100", "DJI30"):
            marker = "  *** ZERO — possible synthetic gap-fill ***"
        print(f"  {label:50s}  {count:>7,}  {pct:>9.1f}%{marker}")

    # Specific check: does broker gap-fill weekends?
    weekend_gaps = int(((dt_h > 40) & (dt_h <= 60)).sum())
    if ticker in ("NDX100", "DJI30"):
        if weekend_gaps == 0:
            print(
                f"\n  [WARNING] {ticker}: zero gaps in 40–60h band.\n"
                f"  Index CFDs trade ~23h/day with ~48h weekend gaps.\n"
                f"  Zero detections means the broker's H1 series has NO weekend gaps —\n"
                f"  this typically indicates synthetic gap-fill (continuous weekend bars).\n"
                f"  In that case there is NOTHING to mask and the bars themselves are\n"
                f"  synthetic. This is a data quality issue, not a threshold issue.\n"
                f"  Do NOT proceed without confirming whether weekend bars represent\n"
                f"  real prices or broker interpolation."
            )
        else:
            print(f"\n  {ticker}: {weekend_gaps} gaps in 40–60h band (expected weekend gaps). "
                  f"40h masking threshold is appropriate.")


# ---------------------------------------------------------------------------
# Feature computation
# ---------------------------------------------------------------------------

def _apply_frac_diff(series: pd.Series, d: float = 0.4) -> pd.Series:
    """4-tap fractional differentiation. Matches 02_multiframe_feature_engineering.py."""
    weights = np.array([1.0, -d, d*(d-1)/2, -d*(d-1)*(d-2)/6])
    return series.rolling(window=len(weights)).apply(
        lambda x: np.dot(x[::-1], weights), raw=True
    ).fillna(0)


def _atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder ATR. Matches pandas_ta.atr(length=period) output."""
    prev_c = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_c).abs(),
        (low  - prev_c).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()


def _rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder RSI. Matches pandas_ta.rsi(length=period) output."""
    delta = close.diff(1)
    gain  = delta.clip(lower=0)
    loss  = (-delta).clip(lower=0)
    avg_g = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_l = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs    = avg_g / (avg_l + 1e-10)
    return 100.0 - (100.0 / (1.0 + rs))


def _compute_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute H1 CANDIDATE_FEATURES in place on OHLCV DataFrame.

    Feature definitions match execution_study.py's FEATURE_LOOKBACK and
    02_multiframe_feature_engineering.py. No pandas_ta dependency.
    """
    df = df.copy()
    atr = _atr(df["High"], df["Low"], df["Close"], period=14)
    atr = atr.fillna(method="bfill").fillna(1.0)
    df["H1_ATR"] = atr

    # H1_Norm_Ret_*: diff / ATR (lookback = 14 via ATR)
    df["H1_Norm_Ret_1"]  = df["Close"].diff(1)  / (atr + 1e-9)
    df["H1_Norm_Ret_4"]  = df["Close"].diff(4)  / (atr + 1e-9)
    df["H1_Norm_Ret_12"] = df["H1_Norm_Ret_1"].shift(12)  # lag-12 of the 1-bar return

    # Vol_Regime and ATR_Relative: ATR / ATR.rolling(168).mean() (lookback = 182)
    atr_168 = atr.rolling(168).mean()
    df["Vol_Regime"]   = atr / (atr_168 + 1e-9)
    df["ATR_Relative"] = df["Vol_Regime"].copy()  # identical definition

    # FracDiff_Close: 4-tap frac diff with d=0.4 (lookback = 4)
    df["FracDiff_Close"] = _apply_frac_diff(df["Close"], d=0.4)

    # H1_Autocorr: rolling(10) autocorr of pct_change(1) (lookback = 11)
    ret1 = df["Close"].pct_change(1)
    df["H1_Autocorr"] = ret1.rolling(10).apply(
        lambda x: x.autocorr() if x.std() > 0 else 0, raw=False
    )

    # H1_ZScore_50: (Close - mean50) / std50 (lookback = 50)
    m50 = df["Close"].rolling(50).mean()
    s50 = df["Close"].rolling(50).std()
    df["H1_ZScore_50"] = (df["Close"] - m50) / (s50 + 1e-9)

    # RSI_Velocity: RSI(14).diff(1) (lookback = 15)
    rsi = _rsi(df["Close"], period=14)
    df["RSI_Velocity"] = rsi.diff(1)

    # Time features (no lookback)
    df["Hour_Sin"] = np.sin(2 * np.pi * df.index.hour     / 24)
    df["Hour_Cos"] = np.cos(2 * np.pi * df.index.hour     / 24)
    df["Day_Sin"]  = np.sin(2 * np.pi * df.index.dayofweek / 7)
    df["Day_Cos"]  = np.cos(2 * np.pi * df.index.dayofweek / 7)

    return df


# ---------------------------------------------------------------------------
# Mode 1: date range only
# ---------------------------------------------------------------------------

def mode_date_range_only() -> None:
    """Pull H1 history for NDX100 and DJI30, report dates and viability."""
    mt5      = _init_mt5()
    offset_h = _detect_offset(mt5)
    print(f"\n[MT5] Connected. Server UTC offset: +{offset_h}h")

    results: dict = {}

    for ticker in TARGET_TICKERS:
        print(f"\n[{ticker}] Pulling H1 history...")
        df = _pull_h1(mt5, ticker, offset_h)
        if df is None or df.empty:
            print(f"  [FAIL] No data returned for {ticker}.")
            continue
        earliest = df.index[0]
        latest   = df.index[-1]
        n_bars   = len(df)
        print(f"  Earliest : {earliest}")
        print(f"  Latest   : {latest}")
        print(f"  Total    : {n_bars:,} bars")
        results[ticker] = {"earliest": earliest, "latest": latest,
                           "n_bars": n_bars, "df": df}
        _gap_histogram(df, ticker)

    mt5.shutdown()

    if not results:
        print("\n[ERROR] No data retrieved for any target instrument.")
        return

    # Shared window
    shared_start = max(r["earliest"] for r in results.values())
    shared_end   = min(r["latest"]   for r in results.values())
    print("\n" + "=" * 60)
    print("SHARED WINDOW SUMMARY")
    print("=" * 60)
    print(f"  Shared start : {shared_start}  (later of the two earliest timestamps)")
    print(f"  Shared end   : {shared_end}")
    print(f"  Span         : {(shared_end - shared_start).days} days")
    print()

    for ticker, r in results.items():
        df_shared = r["df"][r["df"].index >= shared_start]
        n_shared  = len(df_shared)
        viable    = n_shared >= MIN_BARS_TWO_WINDOWS
        print(f"  {ticker}: {n_shared:,} bars from shared start  "
              f"(min {MIN_BARS_TWO_WINDOWS:,} for 2 WFO windows)  "
              f"-> {'VIABLE' if viable else 'INSUFFICIENT'}")

    # USDJPY from existing SUPER dataset
    if os.path.exists(USDJPY_SUPER):
        usdjpy = pd.read_csv(USDJPY_SUPER, index_col="time", parse_dates=True)
        usdjpy_shared = usdjpy[usdjpy.index >= shared_start]
        n_usdjpy = len(usdjpy_shared)
        viable   = n_usdjpy >= MIN_BARS_TWO_WINDOWS
        print(f"  USDJPY (matched from existing SUPER): {n_usdjpy:,} bars  "
              f"-> {'VIABLE' if viable else 'INSUFFICIENT'}")
    else:
        print("  USDJPY: existing SUPER dataset not found — run execution_study first.")

    print()
    print("  Next step: share this output, confirm the window, then run:")
    print(f"    python src/study13b_data.py --build --start_date {shared_start.date()}")


# ---------------------------------------------------------------------------
# Mode 2: build datasets (requires explicit approval via --start_date)
# ---------------------------------------------------------------------------

def mode_build(start_date: str, end_date: str | None) -> None:
    """Build SUPER datasets for NDX100, DJI30, and USDJPY (matched window).

    start_date: ISO string — the shared start from --date_range_only.
    end_date:   ISO string, defaults to today.
    """
    start_dt = pd.Timestamp(start_date)
    end_dt   = pd.Timestamp(end_date) if end_date else pd.Timestamp.now()

    print(f"\n[study13b_data] Build mode: {start_date} → {end_dt.date()}")

    # --- USDJPY matched window (filter existing SUPER dataset) ---
    print(f"\n[USDJPY] Filtering existing SUPER dataset to matched window...")
    if not os.path.exists(USDJPY_SUPER):
        print(f"  [ERROR] {USDJPY_SUPER} not found. Run execution_study first.")
        sys.exit(1)

    usdjpy_full = pd.read_csv(USDJPY_SUPER, index_col="time", parse_dates=True)
    usdjpy_match = usdjpy_full[
        (usdjpy_full.index >= start_dt) & (usdjpy_full.index <= end_dt)
    ].copy()
    os.makedirs(DATA_DIR, exist_ok=True)
    usdjpy_match.to_csv(USDJPY_MATCHED)
    print(f"  Saved {len(usdjpy_match):,} bars ({usdjpy_match.index[0]} → "
          f"{usdjpy_match.index[-1]}) -> {USDJPY_MATCHED}")

    # --- NDX100 and DJI30 ---
    mt5      = _init_mt5()
    offset_h = _detect_offset(mt5)
    print(f"\n[MT5] Connected. Server UTC offset: +{offset_h}h")

    end_utc = datetime(end_dt.year, end_dt.month, end_dt.day, 23, 59, tzinfo=timezone.utc)

    for ticker in TARGET_TICKERS:
        print(f"\n[{ticker}] Pulling H1 history from {start_date}...")
        # Pull from a year before start_date for feature warmup (ATR168 needs 168 bars)
        warmup_dt = start_dt - pd.Timedelta(days=30 * 8)  # ~8 months warmup
        from_utc  = datetime(warmup_dt.year, warmup_dt.month, warmup_dt.day,
                             tzinfo=timezone.utc)
        df = _pull_h1(mt5, ticker, offset_h, start_year=from_utc.year, end_utc=end_utc)
        if df is None or df.empty:
            print(f"  [FAIL] No data returned for {ticker}.")
            continue

        # Gap histogram BEFORE masking or filtering
        _gap_histogram(df, ticker)

        # Compute features on full pull (including warmup, so rolling windows are valid
        # at the start_date boundary)
        print(f"  Computing features on {len(df):,} bars (including warmup)...")
        df = _compute_features(df)

        # Filter to the matched window AFTER feature computation
        df_window = df[df.index >= pd.Timestamp(start_date)].copy()
        if end_date:
            df_window = df_window[df_window.index <= end_dt]

        # Report
        n_raw  = len(df_window)
        n_nan  = df_window[H1_FEATURES].isna().any(axis=1).sum()
        print(f"  Window: {len(df_window):,} bars "
              f"({df_window.index[0]} → {df_window.index[-1]})")
        print(f"  Rows with any NaN in features: {n_nan} "
              f"({'will be dropped by _collect_oos' if n_nan else 'clean'})")

        # Viability check
        if len(df_window) < MIN_BARS_TWO_WINDOWS:
            print(
                f"  [FAIL] {ticker}: {len(df_window):,} bars < minimum "
                f"{MIN_BARS_TWO_WINDOWS:,}. Cannot run WFO on this window."
            )
            continue

        out_path = f"data/{ticker}_SUPER_dataset.csv"
        df_window.index.name = "time"
        df_window.to_csv(out_path)
        print(f"  Saved -> {out_path}  ({n_raw:,} bars)")

    mt5.shutdown()
    print("\n[study13b_data] Build complete.")
    print("  Next: run study13b.py with --start_date to confirm gap masking applies.")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _run(args: argparse.Namespace) -> None:
    if args.date_range_only:
        mode_date_range_only()
    elif args.build:
        if not args.start_date:
            print("[ERROR] --build requires --start_date (from --date_range_only output).")
            sys.exit(1)
        mode_build(args.start_date, args.end_date or None)
    else:
        print("Specify --date_range_only or --build. See --help.")
        sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Study 13b data pipeline: MT5 → SUPER datasets for NDX100, DJI30, USDJPY."
    )
    parser.add_argument("--date_range_only", action="store_true",
                        help="Query date ranges and viability only. No files written.")
    parser.add_argument("--build",           action="store_true",
                        help="Build SUPER datasets. Requires --start_date.")
    parser.add_argument("--start_date",      default="",
                        help="ISO start date for matched window (e.g. 2024-01-01).")
    parser.add_argument("--end_date",        default="",
                        help="ISO end date for matched window (default: today).")
    args = parser.parse_args()
    _run(args)
