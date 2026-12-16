#!/usr/bin/env python3
"""
broker_cost_audit.py — Study 13a: MT5 broker cost audit (measurement only, no gates).

Pre-committed design choices (stated here, never adjusted after results):

SESSION BUCKETS (broker-server local time — minutes since midnight):
    Rollover   23:30–00:29  — always separate; NEVER folded into weighted average
    Asian      00:30–07:59
    London     08:00–12:59
    Overlap    13:00–16:59
    NY         17:00–19:59
    Thin       20:00–23:29

ATR WINDOW:
    2 years of H1 bars via copy_rates_range. Report ATR14 median, 10th, and 90th
    percentile across that window. Cost-to-ATR is computed at MEDIAN ATR and at
    10TH-PERCENTILE ATR (the quiet-regime case where cost hurts most).

CALIBRATION:
    EURUSD is computed first and used as the reference point. Every other symbol's
    cost_to_atr_h1 is expressed relative to EURUSD's (EURUSD_relative =
    symbol_ratio / eurusd_ratio). EURUSD is known-closed by Study 2 (retail cost
    3.3% above break-even). Instruments at or above EURUSD_relative = 1.0 are
    closed by the same arithmetic; materially below are candidates for Study 13b.

COMMISSION SOURCE (in priority order):
    1. mt5.history_deals_get() — actual commission from past executed trades.
    2. --commission-per-lot CLI parameter (default 0.0).
    Commission zero is never inferred silently; source label written per symbol.

SCOPE:
    Measurement only. No strategy, no backtest, no gates, no swap arbitrage
    recommendation. Pipeline gate count remains 48.

Usage:
    python src/broker_cost_audit.py
    python src/broker_cost_audit.py --validate-ticks 86400  # live-sample 24 h
    python src/broker_cost_audit.py --commission-per-lot 7.0
    python src/broker_cost_audit.py --symbols EURUSD,GBPUSD,XAUUSD
"""

import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_guard  # noqa: E402
import time
import warnings
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

# MT5 is optional at import time so the module can be imported in tests without
# a live terminal connection.  Tests supply their own mt5 mock.
try:
    import MetaTrader5 as mt5
    _MT5_AVAILABLE = True
except ImportError:
    mt5 = None  # type: ignore
    _MT5_AVAILABLE = False

warnings.filterwarnings("ignore")

# ── Constants (pre-committed) ─────────────────────────────────────────────────

EURUSD_REFERENCE = "EURUSD"
VALIDATION_SYMBOLS = ["EURUSD", "XAUUSD"]   # third added from live inventory
ATR_YEARS        = 2
ATR_PERIODS      = 14
TICK_SAMPLE_DAYS = 10          # trading days of copy_ticks_range history to request
MIN_DAYS_PER_BUCKET = 5        # below this → partial-coverage flag
LIVE_SAMPLE_INTERVAL_S = 10    # seconds between symbol_info_tick() polls (validation)
OFFSET_STALE_MIN  = 5          # minutes; if newest EURUSD tick older than this -> raise
MAX_BAR_AGE_S     = 300        # seconds; M1 bar older than this is stale cache (not disagreement)
BAR_REFRESH_RETRIES = 2        # refresh attempts before marking Method 2 unavailable
CACHE_MAX_AGE_DAYS    = 30
MIN_TICKS_FOR_RANKING = 1_000   # below this → symbol excluded from ranking
MIN_DAYS_FOR_RANKING  = 3       # below this → symbol excluded from ranking
HISTORY_WARM_SLEEP_S  = [0, 30, 90]   # seconds before each warm-history retry attempt

CACHE_DIR    = os.path.join("data", "broker_costs")
FINDINGS_DIR = os.path.join("results", "broker_costs")
FINDINGS_PATH = os.path.join(FINDINGS_DIR, "FINDINGS.md")
SNAPSHOT_PATH = os.path.join("results", "snapshot.json")

# Session bucket definitions: (label, m_start, m_end_exclusive)
# m = hour*60 + minute.  Rollover crosses midnight: two intervals.
# All other buckets are contiguous.
SESSIONS = [
    # label        m_start  m_end   weight_hours
    ("Rollover",    None,   None,    1.0),   # special: [1410,1440) ∪ [0,30)
    ("Asian",        30,    480,     7.5),
    ("London",      480,    780,     5.0),
    ("Overlap",     780,   1020,     4.0),
    ("NY",         1020,   1200,     3.0),
    ("Thin",       1200,   1410,     3.5),
]
SESSION_WEIGHTS = {s[0]: s[3] for s in SESSIONS}

# G10 FRED series for overnight rate (base currency rate first, USD second)
# Used for swap markup computation.  Rate for USD = SOFR.
G10_FRED_SERIES = {
    "EURUSD":  ("ECBESTRVOLWGTTRMD",  "SOFR"),
    "GBPUSD":  ("IUDSOIA",            "SOFR"),
    "AUDUSD":  ("RBATCTR",            "SOFR"),
    "NZDUSD":  ("RBNZOCR",            "SOFR"),
    "USDCAD":  ("SOFR",               "CORRA"),
    "USDJPY":  ("SOFR",               "TONAR"),
    "USDCHF":  ("SOFR",               "SARONON"),
    "AUDCAD":  ("RBATCTR",            "CORRA"),
    "EURGBP":  ("ECBESTRVOLWGTTRMD",  "IUDSOIA"),
    "EURAUD":  ("ECBESTRVOLWGTTRMD",  "RBATCTR"),
}

# ── Session helpers ───────────────────────────────────────────────────────────

def _assign_session(server_hour: int, server_minute: int) -> str:
    m = server_hour * 60 + server_minute
    if m >= 1410 or m < 30:   # 23:30–00:29
        return "Rollover"
    for label, m_start, m_end, _ in SESSIONS[1:]:  # skip Rollover row
        if m_start <= m < m_end:
            return label
    return "Unknown"


def _server_dt_from_utc(utc_dt: datetime, offset_hours: int) -> datetime:
    return utc_dt + timedelta(hours=offset_hours)


def _to_server_bounds(
    from_utc: datetime, to_utc: datetime, offset_hours: int
) -> tuple:
    """
    Shift UTC datetime bounds to server pseudo-UTC before passing to MT5 range
    queries.  MT5 copy_ticks_range / copy_rates_range interpret their from/to
    arguments in SERVER time, not UTC.  Passing raw UTC bounds effectively asks
    for a window that ends offset_hours before 'now', silently omitting the most
    recent offset_hours of data.

    Apply this to every copy_ticks_range and copy_rates_range call site.
    """
    return (
        from_utc + timedelta(hours=offset_hours),
        to_utc   + timedelta(hours=offset_hours),
    )


def _symbol_category(sym: str, info) -> str:
    """
    Classify a symbol into a broad instrument category.

    Uses the broker-populated `path` field first (most reliable).
    Falls back to name/currency heuristics.  Never infers commission
    from a different category — the category label propagates to the
    commission source note in FINDINGS.
    """
    if info is None:
        return "Unknown"
    path = (getattr(info, "path", "") or "").lower()
    name = sym.upper()

    if "crypto" in path or "digital" in path:
        return "Crypto"
    if "indic" in path or "index" in path or "equit" in path:
        return "Indices"
    if "metal" in path or "precious" in path:
        return "Metals"
    if "energy" in path or "oil" in path or "gas" in path:
        return "Energy"
    if "forex" in path or "fx" in path or "currency" in path:
        base = getattr(info, "currency_base", "") or ""
        _G10 = {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "SEK", "NOK", "DKK"}
        if len(name) == 6 and name[:3] in _G10 and name[3:] in _G10:
            return "FX Majors" if name[3:] == "USD" or name[:3] == "USD" else "FX Crosses"
        return "FX"

    # Name-based fallbacks when path is empty or generic
    if any(k in name for k in ("BTC", "ETH", "BNB", "SOL", "XRP", "AVAX", "DOT", "LTC")):
        return "Crypto"
    if any(k in name for k in ("XAU", "XAG", "XPT", "XPD")):
        return "Metals"
    if any(k in name for k in ("OIL", "BRENT", "WTI", "GAS", "USOIL", "UKOIL")):
        return "Energy"
    if any(k in name for k in ("SPX", "NDX", "DJI", "GER", "FTSE", "JP2", "STX",
                                "DAX", "NAS", "NI2", "UK1", "SPA", "FRA")):
        return "Indices"
    _G10 = {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "SEK", "NOK", "DKK"}
    if len(name) == 6 and name[:3] in _G10 and name[3:] in _G10:
        return "FX Majors" if ("USD" in name) else "FX Crosses"
    return "Other"

# ── Broker offset detection ───────────────────────────────────────────────────

def _detect_broker_offset() -> dict:
    """
    Detect broker-server GMT offset using two independent methods.

    Brokers encode server-local time as a pseudo-UTC epoch in all timestamps
    (tick.time, bar.time).  The offset is recovered by comparing these pseudo-UTC
    epochs to actual UTC (via time.time()).

    IMPORTANT: never use datetime.utcnow().timestamp() — it treats a naive
    datetime as LOCAL time, inflating the result by the machine UTC offset.
    time.time() always returns the true UTC epoch regardless of locale.

    Outcomes:
      Method 2 fresh and agrees  -> proceed normally
      Method 2 fresh, disagrees  -> RAISE (genuine conflict, investigate)
      Method 2 stale/unavailable -> proceed on Method 1 alone + prominent warning

    "Stale bar" and "disagreement" are different failures.  A stale bar
    (MT5 cache not refreshed) must not silently become a disagreement — they
    have different root causes and different remedies.
    """
    now_epoch = time.time()                               # true UTC epoch — never .timestamp()
    now_utc   = datetime.utcfromtimestamp(now_epoch)

    tick = mt5.symbol_info_tick(EURUSD_REFERENCE)
    if tick is None:
        raise RuntimeError(f"Cannot get {EURUSD_REFERENCE} tick for offset detection.")

    tick_pseudo_utc = datetime.utcfromtimestamp(tick.time)
    staleness_min = (now_utc - tick_pseudo_utc).total_seconds() / 60

    if staleness_min > OFFSET_STALE_MIN:
        raise RuntimeError(
            f"Newest {EURUSD_REFERENCE} tick is {staleness_min:.1f} min old "
            f"(> {OFFSET_STALE_MIN} min). Market may be closed. "
            "Run during confirmed market hours."
        )

    # Method 1: tick pseudo-UTC epoch minus true UTC epoch, rounded to hours.
    # tick.time ~= now_epoch + offset_hours*3600 (pseudo-UTC encodes local time)
    raw1 = (tick.time - now_epoch) / 3600
    offset_tick = round(raw1)

    # Method 2: most recent M1 bar.
    # Bar age = tick.time - bar.time (both in server pseudo-UTC seconds).
    # A fresh M1 bar is 0-120 s old.  A bar older than MAX_BAR_AGE_S means the
    # MT5 cache was not refreshed (stale), not that the offset is wrong.
    # Negative bar age (bar.time > tick.time) means the bar encodes a different
    # server offset — that is a genuine disagreement, not staleness.
    bars = mt5.copy_rates_from_pos(EURUSD_REFERENCE, mt5.TIMEFRAME_M1, 0, 2)
    offset_bar     = None
    raw2           = None
    method2_status = "empty -- no bars returned"

    if bars is not None and len(bars) > 0:
        bar_age_s = tick.time - float(bars[-1]["time"])

        if bar_age_s > MAX_BAR_AGE_S:
            orig_age_s = bar_age_s
            print(
                f"[offset] Method 2: newest M1 bar is {bar_age_s/3600:.2f} h old "
                f"(> {MAX_BAR_AGE_S} s limit) -- attempting forced refresh ...",
                flush=True,
            )
            refreshed = False
            for attempt in range(BAR_REFRESH_RETRIES):
                # Bounds in server pseudo-UTC so the range covers the current minute.
                raw_from = now_utc - timedelta(minutes=10)
                srv_rfrom, srv_rto = _to_server_bounds(raw_from, now_utc, offset_tick)
                mt5.copy_rates_range(
                    EURUSD_REFERENCE, mt5.TIMEFRAME_M1,
                    srv_rfrom.replace(tzinfo=timezone.utc),
                    srv_rto.replace(tzinfo=timezone.utc),
                )
                time.sleep(2)
                bars2 = mt5.copy_rates_from_pos(EURUSD_REFERENCE, mt5.TIMEFRAME_M1, 0, 2)
                if bars2 is not None and len(bars2) > 0:
                    bar_age_s = tick.time - float(bars2[-1]["time"])
                    print(
                        f"[offset] Method 2: refresh attempt {attempt+1} -> bar age {bar_age_s:.0f} s",
                        flush=True,
                    )
                    if bar_age_s <= MAX_BAR_AGE_S:
                        bars = bars2
                        refreshed = True
                        break
                else:
                    print(
                        f"[offset] Method 2: refresh attempt {attempt+1} -> no bars returned",
                        flush=True,
                    )

            if not refreshed:
                method2_status = (
                    f"UNAVAILABLE -- newest M1 bar {orig_age_s/3600:.1f} h old, "
                    f"{BAR_REFRESH_RETRIES} refresh attempts failed. "
                    "Leave MT5 open with all symbols in Market Watch for at least "
                    "one full trading day, then re-run."
                )
                bars = None

        if bars is not None and len(bars) > 0:
            raw2       = (float(bars[-1]["time"]) - now_epoch) / 3600
            offset_bar = round(raw2)
            final_age  = tick.time - float(bars[-1]["time"])
            method2_status = f"OK (bar age {final_age:.0f} s)"

    # Print both methods always — silent disagreements are the failure mode.
    print(
        f"[offset] Method 1 (tick):   tick.time={tick.time}  now_epoch={now_epoch:.0f}"
        f"  raw={raw1:+.3f} h  -> UTC{offset_tick:+d}",
        flush=True,
    )
    if offset_bar is not None:
        print(
            f"[offset] Method 2 (M1 bar): bar.time={bars[-1]['time']}  now_epoch={now_epoch:.0f}"
            f"  raw={raw2:+.3f} h  -> UTC{offset_bar:+d}",
            flush=True,
        )
        print(
            f"[offset] Staleness (tick pseudo-UTC vs real UTC): {staleness_min:.1f} min"
            f"  (~= -offset*60 for pseudo-UTC brokers)",
            flush=True,
        )
        if abs(offset_tick - offset_bar) > 0.5:
            raise RuntimeError(
                f"Offset methods disagree by more than 0.5 h: "
                f"tick->UTC{offset_tick:+d} (raw {raw1:+.3f}), "
                f"bar->UTC{offset_bar:+d} (raw {raw2:+.3f}). "
                "Both sources are fresh. Investigate before proceeding."
            )
    else:
        print(f"[offset] Method 2 (M1 bar): {method2_status}", flush=True)
        print(
            "[offset] WARNING: proceeding on Method 1 (tick) alone. "
            "Independent bar cross-check is unavailable. "
            "Record in FINDINGS; investigate stale bar cache before the main audit.",
            flush=True,
        )

    if not (-12 <= offset_tick <= 14):
        raise RuntimeError(
            f"Detected offset {offset_tick} h is outside [-12, +14]. "
            "Check MT5 server time configuration."
        )

    info = {
        "offset_hours":           offset_tick,
        "offset_bar_cross_check": offset_bar,
        "method2_status":         method2_status,
        "raw_tick_h":             round(raw1, 4),
        "raw_bar_h":              round(raw2, 4) if raw2 is not None else None,
        "detection_utc":          now_utc.isoformat(),
        "tick_pseudo_utc":        tick_pseudo_utc.isoformat(),
        "tick_staleness_min":     round(staleness_min, 2),
        "agreement":              (abs(offset_tick - offset_bar) <= 0.5)
                                  if offset_bar is not None else "method2-unavailable",
    }
    return info

# ── Tick cache ────────────────────────────────────────────────────────────────

def _cache_path(symbol: str, from_date: str, to_date: str) -> str:
    os.makedirs(CACHE_DIR, exist_ok=True)
    return os.path.join(CACHE_DIR, f"ticks_{symbol}_{from_date}_{to_date}.csv")


def _fetch_ticks(
    symbol: str, from_dt: datetime, to_dt: datetime, offset_hours: int
) -> pd.DataFrame:
    from_date = from_dt.strftime("%Y%m%d")
    to_date   = to_dt.strftime("%Y%m%d")
    path = _cache_path(symbol, from_date, to_date)

    if os.path.exists(path):
        age_days = (datetime.utcnow() - datetime.utcfromtimestamp(os.path.getmtime(path))).days
        if age_days <= CACHE_MAX_AGE_DAYS:
            df = pd.read_csv(path)
            df["time_utc"] = pd.to_datetime(df["time_utc"])
            return df

    # MT5 interprets range bounds as SERVER time, not UTC — shift before querying.
    srv_from, srv_to = _to_server_bounds(from_dt, to_dt, offset_hours)
    raw = mt5.copy_ticks_range(
        symbol,
        srv_from.replace(tzinfo=timezone.utc),
        srv_to.replace(tzinfo=timezone.utc),
        mt5.COPY_TICKS_ALL,
    )
    if raw is None or len(raw) == 0:
        return pd.DataFrame(columns=["time_utc", "bid", "ask", "spread_points"])

    df = pd.DataFrame(raw)
    df["time_utc"] = pd.to_datetime(df["time"], unit="s", utc=True).dt.tz_localize(None)
    df = df[["time_utc", "bid", "ask"]].copy()
    df.to_csv(path, index=False)
    return df


def _add_spread_column(df: pd.DataFrame, point: float) -> pd.DataFrame:
    df = df.copy()
    spread = (df["ask"] - df["bid"]) / point
    bad = spread <= 0
    if bad.any():
        warnings.warn(
            f"[data-quality] {bad.sum()} ticks with spread <= 0 (bid >= ask). "
            "These are logged and excluded from statistics.",
            stacklevel=2,
        )
    df["spread_points"] = spread.where(~bad, other=np.nan)
    df["spread_neg_flag"] = bad
    return df


def _merge_tick_cache(symbol: str, paths: list[str]) -> pd.DataFrame:
    """Merge multiple cached tick files, assert no duplicate timestamps."""
    frames = [pd.read_csv(p) for p in paths if os.path.exists(p)]
    if not frames:
        return pd.DataFrame()
    merged = pd.concat(frames, ignore_index=True)
    merged["time_utc"] = pd.to_datetime(merged["time_utc"])
    merged.sort_values("time_utc", inplace=True)
    before = len(merged)
    merged.drop_duplicates(subset=["time_utc", "bid", "ask"], inplace=True)
    if len(merged) < before:
        warnings.warn(f"[{symbol}] Dropped {before - len(merged)} duplicate ticks during merge.")
    return merged.reset_index(drop=True)

# ── Coverage accounting ───────────────────────────────────────────────────────

def _coverage_days(df: pd.DataFrame) -> dict:
    """Return n_ticks and number of distinct UTC trading dates."""
    if df.empty:
        return {"n_ticks": 0, "n_trading_days": 0, "start": None, "end": None}
    dates = df["time_utc"].dt.date.unique()
    return {
        "n_ticks":        len(df),
        "n_trading_days": len(dates),
        "start":          str(dates.min()),
        "end":            str(dates.max()),
    }


def _warm_symbol_history(
    symbols:      list[str],
    from_dt:      datetime,
    to_dt:        datetime,
    offset_hours: int,
) -> tuple[list[str], list[str], list[dict]]:
    """
    Trigger MT5 tick-history downloads for every symbol and verify coverage.

    MT5 downloads history asynchronously; a symbol enabled seconds ago via
    symbol_select() typically returns empty data on the first copy_ticks_range
    call while the download proceeds in the background.  This function retries
    with increasing sleeps (HISTORY_WARM_SLEEP_S) until coverage meets the
    minimum threshold or attempts are exhausted.

    Returns:
        warm_syms:  symbols with >= MIN_TICKS_FOR_RANKING ticks AND
                    >= MIN_DAYS_FOR_RANKING distinct trading days — included in ranking
        cold_syms:  symbols that never reached the threshold — excluded from ranking,
                    listed in FINDINGS as "insufficient history"
        coverage:   per-symbol detail rows for printing and FINDINGS
    """
    warm_syms:    list[str]  = []
    cold_syms:    list[str]  = []
    coverage_rows: list[dict] = []

    print(
        f"\n[warm] Verifying tick history for {len(symbols)} symbols "
        f"({from_dt.date()} -> {to_dt.date()})...",
        flush=True,
    )

    for sym in symbols:
        info = mt5.symbol_info(sym)
        if info is None:
            coverage_rows.append({"symbol": sym, "category": "Unknown",
                                   "n_ticks": 0, "n_days": 0, "status": "NO_SYMBOL_INFO",
                                   "attempts": 0})
            cold_syms.append(sym)
            continue

        cat       = _symbol_category(sym, info)
        n_ticks   = 0
        n_days    = 0
        attempts  = 0

        for sleep_s in HISTORY_WARM_SLEEP_S:
            if sleep_s > 0:
                print(
                    f"[warm] {sym}: {n_ticks} ticks / {n_days} days -- "
                    f"sleeping {sleep_s}s before retry {attempts + 1}/{len(HISTORY_WARM_SLEEP_S)}",
                    flush=True,
                )
                time.sleep(sleep_s)

            attempts += 1
            # Bounds must be in server pseudo-UTC (MT5 interprets them as server time).
            srv_from, srv_to = _to_server_bounds(from_dt, to_dt, offset_hours)
            # H1 request first — triggers MT5 background download for the symbol
            mt5.copy_rates_range(
                sym, mt5.TIMEFRAME_H1,
                srv_from.replace(tzinfo=timezone.utc),
                srv_to.replace(tzinfo=timezone.utc),
            )
            raw = mt5.copy_ticks_range(
                sym,
                srv_from.replace(tzinfo=timezone.utc),
                srv_to.replace(tzinfo=timezone.utc),
                mt5.COPY_TICKS_ALL,
            )
            if raw is not None and len(raw) > 0:
                dates  = pd.to_datetime(pd.Series([r["time"] for r in raw]), unit="s").dt.date
                n_ticks = len(raw)
                n_days  = dates.nunique()
                if n_ticks >= MIN_TICKS_FOR_RANKING and n_days >= MIN_DAYS_FOR_RANKING:
                    break

        sufficient = n_ticks >= MIN_TICKS_FOR_RANKING and n_days >= MIN_DAYS_FOR_RANKING
        status = "OK" if sufficient else f"INSUFFICIENT ({n_ticks} ticks, {n_days} days)"
        coverage_rows.append({"symbol": sym, "category": cat,
                               "n_ticks": n_ticks, "n_days": n_days,
                               "status": status, "attempts": attempts})
        if sufficient:
            warm_syms.append(sym)
        else:
            cold_syms.append(sym)

    # Print coverage table
    print(
        f"\n[warm] Coverage table ({len(warm_syms)} sufficient / "
        f"{len(cold_syms)} excluded / {len(symbols)} total):",
        flush=True,
    )
    print(
        f"  {'Symbol':<14} {'Category':<12} {'Ticks':>8} {'Days':>5} {'Attempts':>8}  Status",
        flush=True,
    )
    print(f"  {'-'*75}", flush=True)
    for row in coverage_rows:
        print(
            f"  {row['symbol']:<14} {row['category']:<12} {row['n_ticks']:>8} "
            f"{row['n_days']:>5} {row['attempts']:>8}  {row['status']}",
            flush=True,
        )
    if cold_syms:
        print(
            f"\n[warm] Excluded from ranking ({len(cold_syms)} symbols): {cold_syms}",
            flush=True,
        )
        print(
            "[warm] Insufficient history is expected for recently-enabled symbols. "
            "MT5 backfills tick history asynchronously and can take hours to complete. "
            "Remedy: leave the MT5 terminal open with all symbols in Market Watch for "
            "at least one full trading day, then re-run the audit. "
            "Do not lengthen in-run retries — the download does not complete within a single run.",
            flush=True,
        )
    return warm_syms, cold_syms, coverage_rows

# ── Spread statistics ─────────────────────────────────────────────────────────

def _compute_spread_stats(
    df: pd.DataFrame,
    offset_hours: int,
) -> dict:
    """
    Compute per-session spread statistics (median, p5, p95, max, n_ticks, n_days).

    Rollover bucket is always present in output but never included in
    the session-weighted average.
    """
    if df.empty or "spread_points" not in df.columns:
        return {}

    df = df.copy()
    server_dt = df["time_utc"] + pd.Timedelta(hours=offset_hours)
    df["session"] = [
        _assign_session(int(dt.hour), int(dt.minute))
        for dt in server_dt
    ]
    df["server_date"] = server_dt.dt.date

    stats: dict[str, dict] = {}
    for session in ["Rollover", "Asian", "London", "Overlap", "NY", "Thin"]:
        sub = df[df["session"] == session]["spread_points"].dropna()
        dates = df[df["session"] == session]["server_date"].nunique()
        if len(sub) == 0:
            stats[session] = {
                "median": None, "p5": None, "p95": None, "p99": None,
                "max": None, "n_ticks": 0, "n_days": 0,
                "partial": True, "partial_reason": "NO DATA",
            }
        else:
            partial = dates < MIN_DAYS_PER_BUCKET
            stats[session] = {
                "median": float(np.median(sub)),
                "p5":     float(np.percentile(sub, 5)),
                "p95":    float(np.percentile(sub, 95)),
                "p99":    float(np.percentile(sub, 99)),
                "max":    float(sub.max()),
                "n_ticks": len(sub),
                "n_days":  dates,
                "partial": partial,
                "partial_reason": f"only {dates} days (< {MIN_DAYS_PER_BUCKET})" if partial else None,
            }

    # Overall non-rollover stats (used in ranking table for fixed-spread detection)
    non_rv_sub = df[df["session"] != "Rollover"]["spread_points"].dropna()
    if len(non_rv_sub) > 0:
        stats["Overall"] = {
            "median": float(np.median(non_rv_sub)),
            "p5":     float(np.percentile(non_rv_sub, 5)),
            "p95":    float(np.percentile(non_rv_sub, 95)),
            "p99":    float(np.percentile(non_rv_sub, 99)),
            "max":    float(non_rv_sub.max()),
            "n_ticks": len(non_rv_sub),
        }

    # Session-weighted average (Rollover excluded; partial sessions excluded with note)
    eligible = [
        s for s in ["Asian", "London", "Overlap", "NY", "Thin"]
        if stats.get(s, {}).get("median") is not None
        and not stats[s]["partial"]
    ]
    excluded = [
        s for s in ["Asian", "London", "Overlap", "NY", "Thin"]
        if s not in eligible
    ]

    if eligible:
        w_sum = sum(SESSION_WEIGHTS[s] * stats[s]["median"] for s in eligible)
        w_tot = sum(SESSION_WEIGHTS[s] for s in eligible)
        weighted_median = w_sum / w_tot
    else:
        weighted_median = None

    rollover_median = stats.get("Rollover", {}).get("median")
    if weighted_median is not None and rollover_median is not None:
        rollover_ratio = rollover_median / weighted_median if weighted_median > 0 else None
    else:
        rollover_ratio = None

    return {
        "by_session":              stats,
        "session_weighted_median": weighted_median,
        "excluded_from_weighted":  excluded,
        "rollover_to_overall_ratio": rollover_ratio,
        "overall":                 stats.get("Overall"),
    }

# ── ATR history ───────────────────────────────────────────────────────────────

def _atr14_series(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low  - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def _load_atr_history(symbol: str, offset_hours: int) -> dict:
    to_dt   = datetime.utcnow()
    from_dt = to_dt - timedelta(days=ATR_YEARS * 365 + 30)  # +30 for warmup

    srv_from, srv_to = _to_server_bounds(from_dt, to_dt, offset_hours)
    bars = mt5.copy_rates_range(
        symbol,
        mt5.TIMEFRAME_H1,
        srv_from.replace(tzinfo=timezone.utc),
        srv_to.replace(tzinfo=timezone.utc),
    )
    if bars is None or len(bars) == 0:
        return {"error": "no_data", "n_bars": 0}

    df = pd.DataFrame(bars)
    df["time"] = pd.to_datetime(df["time"], unit="s")
    df.set_index("time", inplace=True)
    df.rename(columns={"open": "o", "high": "h", "low": "l", "close": "c"}, inplace=True)

    atr = _atr14_series(df["h"], df["l"], df["c"]).dropna()
    info = mt5.symbol_info(symbol)
    point = float(info.point) if info else 1.0

    atr_pts = atr / point

    # Active-session ATR (London 08:00–12:59, Overlap 13:00–16:59, NY 17:00–19:59 server local).
    # Bar timestamps are server pseudo-UTC (bounds were shifted by offset_hours), so
    # .hour directly gives the server local hour.
    _ACTIVE_HOURS = set(range(8, 20))
    _active_mask = atr_pts.index.hour.isin(_ACTIVE_HOURS)
    atr_pts_active = atr_pts[_active_mask]

    # Bars per day: mean H1 bars across calendar dates that have at least one bar.
    dates_with_bars = df.index.normalize().nunique()
    bars_per_day_mean = float(len(df) / dates_with_bars) if dates_with_bars > 0 else None

    # D1 ATR
    df_d1 = df["c"].resample("D").ohlc()
    if len(df_d1) >= ATR_PERIODS + 1:
        h_d1 = df["h"].resample("D").max()
        l_d1 = df["l"].resample("D").min()
        c_d1 = df["c"].resample("D").last()
        atr_d1_pts = (_atr14_series(h_d1, l_d1, c_d1) / point).dropna()
        atr_d1_median = float(np.median(atr_d1_pts))
    else:
        atr_d1_median = None

    return {
        "atr14_h1_median_pts":        float(np.median(atr_pts)),
        "atr14_h1_p10_pts":           float(np.percentile(atr_pts, 10)),
        "atr14_h1_p90_pts":           float(np.percentile(atr_pts, 90)),
        "atr14_h1_median_pts_active": float(np.median(atr_pts_active))         if len(atr_pts_active) > 0 else None,
        "atr14_h1_p10_pts_active":    float(np.percentile(atr_pts_active, 10)) if len(atr_pts_active) > 0 else None,
        "atr14_d1_median_pts":        atr_d1_median,
        "n_bars":                     len(df),
        "bars_per_day_mean":          bars_per_day_mean,
        "coverage_start":             str(df.index.min().date()),
        "coverage_end":               str(df.index.max().date()),
    }

# ── Commission ────────────────────────────────────────────────────────────────

def _probe_commission_trade(sym: str, offset_hours: int) -> dict | None:
    """
    Place one minimum-lot market order on sym, close immediately, read commission.

    Called only when --probe-commission is set.  Hard-fails if the account is not
    demo (trade_mode != 0) — placing real orders on a live account is prohibited.
    Uses positions_get() to recover the actual position ticket; passing res_open.order
    as "position" would fail silently when the order ticket != position ticket.

    history_deals_get uses _to_server_bounds — deals are stamped in server pseudo-UTC
    and the query window must be shifted accordingly (same as copy_ticks_range).

    On retcode 10021 (PRICE_OFF / stale quote): refreshes the tick and retries once.
    If it still fails, the symbol is skipped with a "quote unavailable" note.
    """
    PRICE_OFF = 10021  # MT5 retcode: no valid quote to process the request

    # ── Account guard (must be demo) ─────────────────────────────────────────
    acct = mt5.account_info()
    if acct is None:
        raise RuntimeError("[probe] account_info() returned None -- refusing to trade.")
    if acct.trade_mode != 0:        # 0=demo, 1=contest, 2=real
        raise RuntimeError(
            f"[probe] REFUSING: account trade_mode={acct.trade_mode} is not demo (0). "
            "--probe-commission places real market orders and is demo-only."
        )
    print(f"[probe] Account confirmed DEMO (trade_mode=0, login={acct.login})", flush=True)

    info = mt5.symbol_info(sym)
    if info is None:
        print(f"[probe] {sym}: symbol_info=None -- cannot probe", flush=True)
        return None
    vol  = float(info.volume_min)

    # Read tick immediately before order_send — stale quotes give retcode 10021.
    tick = mt5.symbol_info_tick(sym)
    if tick is None:
        print(f"[probe] {sym}: no tick -- cannot probe", flush=True)
        return None

    print(f"[probe] {sym}: placing {vol}-lot BUY at {tick.ask}", flush=True)
    open_req = {
        "action":       mt5.TRADE_ACTION_DEAL,
        "symbol":       sym,
        "volume":       vol,
        "type":         mt5.ORDER_TYPE_BUY,
        "price":        tick.ask,
        "deviation":    50,
        "magic":        999_999,
        "comment":      "commission_probe",
        "type_time":    mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }
    res_open = mt5.order_send(open_req)
    retcode_open = getattr(res_open, "retcode", None)
    print(f"[probe] {sym}: open retcode={retcode_open}", flush=True)

    if retcode_open == PRICE_OFF:
        # Stale quote from a recently-enabled symbol — refresh and retry once.
        print(
            f"[probe] {sym}: retcode 10021 (PRICE_OFF) -- refreshing quote, retrying once",
            flush=True,
        )
        time.sleep(2)
        tick = mt5.symbol_info_tick(sym)
        if tick is None:
            print(f"[probe] {sym}: no tick on retry -- skipping (quote unavailable)", flush=True)
            return None
        open_req["price"] = tick.ask
        res_open = mt5.order_send(open_req)
        retcode_open = getattr(res_open, "retcode", None)
        print(f"[probe] {sym}: retry retcode={retcode_open}", flush=True)

    if res_open is None or retcode_open != mt5.TRADE_RETCODE_DONE:
        print(
            f"[probe] {sym}: open failed (retcode={retcode_open}) -- skipping",
            flush=True,
        )
        return None

    time.sleep(1)

    # Recover actual position ticket — order ticket != position ticket in MT5.
    positions = mt5.positions_get(symbol=sym)
    our_pos = [p for p in (positions or []) if p.magic == 999_999]
    if not our_pos:
        print(
            f"[probe] {sym}: no position found (magic=999999). "
            "May not have filled -- check MT5 and close manually if needed.",
            flush=True,
        )
        return None
    pos_ticket = our_pos[0].ticket

    tick2 = mt5.symbol_info_tick(sym)
    if tick2 is None:
        print(f"[probe] {sym}: no tick for close -- close position {pos_ticket} manually", flush=True)
        return None

    print(f"[probe] {sym}: closing position {pos_ticket} ({vol}-lot SELL at {tick2.bid})", flush=True)
    close_req = {
        "action":       mt5.TRADE_ACTION_DEAL,
        "symbol":       sym,
        "volume":       vol,
        "type":         mt5.ORDER_TYPE_SELL,
        "position":     pos_ticket,
        "price":        tick2.bid,
        "deviation":    50,
        "magic":        999_999,
        "comment":      "commission_probe_close",
        "type_time":    mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }
    res_close = mt5.order_send(close_req)
    retcode_close = getattr(res_close, "retcode", None)
    print(f"[probe] {sym}: close retcode={retcode_close}", flush=True)
    if res_close is None or retcode_close != mt5.TRADE_RETCODE_DONE:
        print(
            f"[probe] {sym}: close FAILED. CLOSE POSITION {pos_ticket} MANUALLY IN MT5.",
            flush=True,
        )
        return None

    time.sleep(2)   # let deals settle
    now_utc = datetime.utcnow()
    # history_deals_get bounds are server pseudo-UTC — shift before querying.
    srv_from, srv_to = _to_server_bounds(now_utc - timedelta(minutes=5), now_utc, offset_hours)
    recent = mt5.history_deals_get(
        srv_from.replace(tzinfo=timezone.utc),
        srv_to.replace(tzinfo=timezone.utc),
    )
    if not recent:
        print(f"[probe] {sym}: no recent deals found", flush=True)
        return None
    probe_deals = [d for d in recent if d.symbol == sym and d.volume > 0]
    if not probe_deals:
        print(f"[probe] {sym}: no probe deals in history window", flush=True)
        return None
    # Sum commission across ALL legs of the probe position (one RT = open + close).
    # This correctly handles both per-side and per-RT broker models.
    rt_comm  = sum(abs(d.commission) for d in probe_deals)
    pos_vol  = max(d.volume for d in probe_deals)
    for d in probe_deals:
        entry_lbl = {0: "IN", 1: "OUT", 2: "INOUT"}.get(d.entry, str(d.entry))
        print(
            f"[probe] {sym}: deal {d.ticket}  entry={entry_lbl}  "
            f"vol={d.volume:.4f}  comm={d.commission:.4f}  profit={d.profit:.4f}",
            flush=True,
        )
    if rt_comm == 0.0:
        print(f"[probe] {sym}: commission=0.0 (all legs) -- spread-only instrument", flush=True)
        return {"commission_per_lot": 0.0, "source": "verified_zero", "n_deals": len(probe_deals)}
    comm_per_lot_rt = rt_comm / pos_vol
    print(
        f"[probe] {sym}: RT commission {rt_comm:.4f} across {len(probe_deals)} deals, "
        f"commission_per_lot={comm_per_lot_rt:.4f}",
        flush=True,
    )
    return {"commission_per_lot": comm_per_lot_rt, "source": "probe_trade", "n_deals": len(probe_deals)}


def _dump_deals(offset_hours: int, hours_back: int = 24) -> None:
    """
    Print every field for all deals in the last hours_back hours, grouped by
    position_id.  Used to verify commission structure (per-side vs per-RT).
    """
    ENTRY_LABELS = {0: "IN", 1: "OUT", 2: "INOUT"}
    TYPE_LABELS  = {
        0: "BUY", 1: "SELL", 2: "BALANCE", 3: "CREDIT", 4: "CHARGE",
        5: "CORRECTION", 6: "BONUS", 7: "COMMISSION", 8: "DIVIDEND",
        9: "DIVIDEND_FRANKED", 10: "TAX",
    }
    now_utc = datetime.utcnow()
    srv_from, srv_to = _to_server_bounds(
        now_utc - timedelta(hours=hours_back), now_utc, offset_hours
    )
    deals = mt5.history_deals_get(
        srv_from.replace(tzinfo=timezone.utc),
        srv_to.replace(tzinfo=timezone.utc),
    )
    if not deals:
        print(f"[dump-deals] No deals found in the last {hours_back} hours.", flush=True)
        return

    by_pos: dict[int, list] = {}
    for d in deals:
        by_pos.setdefault(d.position_id, []).append(d)

    print(f"\n[dump-deals] {len(deals)} deals, {len(by_pos)} positions (last {hours_back}h):",
          flush=True)
    hdr = f"  {'ticket':>12} {'order':>12} {'time':>20} {'type':>11} {'entry':>6} " \
          f"{'vol':>8} {'comm':>10} {'swap':>10} {'profit':>10}"
    sep = "  " + "-" * 103
    for pos_id, pos_deals in sorted(by_pos.items()):
        sym = pos_deals[0].symbol if pos_deals else "?"
        total_comm   = sum(d.commission for d in pos_deals)
        total_profit = sum(d.profit     for d in pos_deals)
        pos_vol      = max(d.volume     for d in pos_deals)
        print(f"\n  Position {pos_id} ({sym}):", flush=True)
        print(hdr, flush=True)
        print(sep, flush=True)
        for d in sorted(pos_deals, key=lambda x: x.time):
            dt_str      = datetime.utcfromtimestamp(d.time).strftime("%Y-%m-%d %H:%M:%S")
            type_label  = TYPE_LABELS.get(d.type,  str(d.type))
            entry_label = ENTRY_LABELS.get(d.entry, str(d.entry))
            print(
                f"  {d.ticket:>12} {d.order:>12} {dt_str:>20} "
                f"{type_label:>11} {entry_label:>6} "
                f"{d.volume:>8.4f} {d.commission:>10.4f} "
                f"{d.swap:>10.4f} {d.profit:>10.4f}",
                flush=True,
            )
        comm_per_lot_rt = abs(total_comm) / pos_vol if pos_vol > 0 else 0.0
        print(
            f"  -- RT total: comm={total_comm:.4f}  profit={total_profit:.4f}  "
            f"vol={pos_vol:.4f}  comm/lot/RT={comm_per_lot_rt:.4f}",
            flush=True,
        )


def _survey_commission_model(
    offset_hours: int,
    probe_symbols: list[str] | None = None,
) -> tuple[dict, dict]:
    """
    Survey commission structure from deal history, grouped by instrument category.

    Pulls 365 days of deal history.  Groups by symbol, then by category.
    If probe_symbols is given, places and immediately closes minimum-lot demo trades
    on those symbols to directly measure commission for categories with no history.

    Returns:
        sym_commission:  {symbol -> {commission_per_lot, source, n_deals}}
        cat_commission:  {category -> {commission_per_lot, source, n_deals, symbols}}

    Never infers commission for a category that has no observed data.
    Unverified symbols are handled downstream by _get_commission().

    history_deals_get interprets bounds as server pseudo-UTC — bounds are shifted
    via _to_server_bounds before querying.
    """
    to_dt   = datetime.utcnow()
    from_dt = to_dt - timedelta(days=365)
    srv_from, srv_to = _to_server_bounds(from_dt, to_dt, offset_hours)
    deals = mt5.history_deals_get(
        srv_from.replace(tzinfo=timezone.utc),
        srv_to.replace(tzinfo=timezone.utc),
    )

    # Group by (symbol, position_id) and sum commission across all legs of each
    # position.  This gives commission per round trip per lot regardless of whether
    # the broker charges on entry, exit, or both.
    by_pos_sym: dict[tuple, list] = {}
    if deals:
        for d in deals:
            if d.symbol and d.volume > 0 and d.type in (0, 1):  # BUY/SELL only
                by_pos_sym.setdefault((d.symbol, d.position_id), []).append(d)

    # Separate non-zero and zero-commission positions.  Zero-commission positions are
    # "verified_zero": the broker was observed charging $0 on a real round trip.
    # This is a distinct state from "never tested" (commission unverified).
    by_sym_nonzero: dict[str, list[float]] = {}  # symbol -> [comm/lot per RT]
    by_sym_zero:    dict[str, int]          = {}  # symbol -> count of zero-RT positions
    for (sym, _pos_id), pos_deals in by_pos_sym.items():
        rt_comm = sum(abs(d.commission) for d in pos_deals)
        vol     = max(d.volume for d in pos_deals)
        if vol > 0:
            if rt_comm > 0:
                by_sym_nonzero.setdefault(sym, []).append(rt_comm / vol)
            else:
                by_sym_zero[sym] = by_sym_zero.get(sym, 0) + 1

    sym_commission: dict[str, dict] = {
        sym: {"commission_per_lot": float(np.mean(cpls)),
              "source": "history_deals_get",
              "n_deals": len(cpls)}
        for sym, cpls in by_sym_nonzero.items()
    }
    # Add verified-zero symbols (zero overrides nothing; non-zero takes precedence).
    for sym, n_pos in by_sym_zero.items():
        if sym not in sym_commission:
            sym_commission[sym] = {
                "commission_per_lot": 0.0,
                "source":             "verified_zero",
                "n_deals":            n_pos,
            }

    # Probe categories with no deal history
    if probe_symbols:
        for sym in probe_symbols:
            if sym in sym_commission:
                print(f"[commission] {sym}: already in history -- skipping probe", flush=True)
                continue
            result = _probe_commission_trade(sym, offset_hours)
            if result is not None:
                sym_commission[sym] = result

    # Build category-level view from observed data only.
    # If all observed symbols in a category are verified_zero, the category is
    # verified_zero.  If any are non-zero, use the non-zero ones for the category
    # average (zero-commission siblings are excluded from the average — they do not
    # dilute it, and unobserved siblings in the same category inherit the non-zero rate).
    by_cat_nonzero: dict[str, list[float]] = {}
    by_cat_has_nonzero: dict[str, bool]    = {}
    cat_syms: dict[str, list[str]]         = {}
    for sym, info_dict in sym_commission.items():
        info = mt5.symbol_info(sym)
        cat  = _symbol_category(sym, info)
        cat_syms.setdefault(cat, []).append(sym)
        if info_dict["source"] != "verified_zero":
            by_cat_nonzero.setdefault(cat, []).append(info_dict["commission_per_lot"])
            by_cat_has_nonzero[cat] = True

    cat_commission: dict[str, dict] = {}
    for cat, syms in cat_syms.items():
        if by_cat_has_nonzero.get(cat):
            cpls = by_cat_nonzero[cat]
            cat_commission[cat] = {
                "commission_per_lot": float(np.mean(cpls)),
                "source":             "history_deals_get",
                "n_deals":            len(cpls),
                "symbols":            syms,
            }
        else:
            # Every observed symbol in this category has zero commission.
            cat_commission[cat] = {
                "commission_per_lot": 0.0,
                "source":             "verified_zero",
                "n_deals":            sum(sym_commission[s]["n_deals"] for s in syms),
                "symbols":            syms,
            }

    # Print symbol-level table
    print("\n[commission] Survey — symbol level:", flush=True)
    print(
        f"  {'Symbol':<14} {'Category':<14} {'Comm/lot':>10} {'Deals':>6}  Source",
        flush=True,
    )
    print(f"  {'-'*70}", flush=True)
    for sym, d in sorted(sym_commission.items()):
        info = mt5.symbol_info(sym)
        cat = _symbol_category(sym, info)
        print(
            f"  {sym:<14} {cat:<14} {d['commission_per_lot']:>10.4f} "
            f"{d['n_deals']:>6}  {d['source']}",
            flush=True,
        )

    print("\n[commission] Survey — category level:", flush=True)
    print(f"  {'Category':<14} {'Comm/lot':>10} {'Deals':>6}  Symbols", flush=True)
    print(f"  {'-'*70}", flush=True)
    for cat, d in sorted(cat_commission.items()):
        print(
            f"  {cat:<14} {d['commission_per_lot']:>10.4f} "
            f"{d['n_deals']:>6}  {', '.join(d['symbols'])}",
            flush=True,
        )
    if not cat_commission:
        print("  (no deal history found -- all symbols will be labeled 'commission unverified')",
              flush=True)

    return sym_commission, cat_commission


def _get_commission(
    symbol:                    str,
    commission_per_lot_default: float,
    sym_commission:            dict,
    cat_commission:            dict,
) -> dict:
    """
    Source commission in priority order — never infers across instrument categories:

    1. Symbol-level history (exact match in sym_commission).
    2. Category-level average (same instrument class has been observed).
    3. CLI default (if non-zero, the user specified it explicitly).
    4. Unverified: 0.0, labeled 'commission unverified — spread only'.
       This label propagates to the FINDINGS Commission Sources table and the
       cost-to-ATR ranking, ensuring the gap is visible rather than silently zero.
    """
    if symbol in sym_commission:
        d = sym_commission[symbol]
        if d["source"] == "verified_zero":
            return {
                "commission_per_lot": 0.0,
                "source":             "verified zero — spread-only (confirmed)",
                "n_deals_sampled":    d["n_deals"],
            }
        return {
            "commission_per_lot": d["commission_per_lot"],
            "source":             d["source"],
            "n_deals_sampled":    d["n_deals"],
        }

    info = mt5.symbol_info(symbol)
    cat  = _symbol_category(symbol, info)
    if cat in cat_commission:
        d = cat_commission[cat]
        if d["source"] == "verified_zero":
            return {
                "commission_per_lot": 0.0,
                "source":             f"verified zero — spread-only (confirmed, category:{cat})",
                "n_deals_sampled":    d["n_deals"],
            }
        return {
            "commission_per_lot": d["commission_per_lot"],
            "source":             f"category_avg:{cat} (from {d['symbols']})",
            "n_deals_sampled":    d["n_deals"],
        }

    if commission_per_lot_default > 0.0:
        return {
            "commission_per_lot": commission_per_lot_default,
            "source":             "cli_default",
            "n_deals_sampled":    0,
        }

    return {
        "commission_per_lot": 0.0,
        "source":             "commission unverified — spread only",
        "n_deals_sampled":    0,
    }

# ── Swap markup ───────────────────────────────────────────────────────────────

def _fetch_fred_rate(series_id: str) -> float | None:
    try:
        import urllib.request
        url = (
            f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
            f"&vintage_date={datetime.utcnow().strftime('%Y-%m-%d')}"
        )
        with urllib.request.urlopen(url, timeout=10) as resp:
            lines = resp.read().decode().strip().splitlines()
        # last non-empty line with a numeric value
        for line in reversed(lines[1:]):
            parts = line.split(",")
            if len(parts) == 2 and parts[1].strip() not in (".", ""):
                return float(parts[1].strip()) / 100.0   # convert % to decimal
    except Exception:
        pass
    return None


def _compute_swap_markup(symbol: str, info, interbank_rates: dict) -> dict:
    """
    Three quantities reported separately:
    1. broker swap as reported (raw)
    2. implied annualized rate (converted)
    3. markup vs interbank differential
    """
    if info is None:
        return {"error": "no_symbol_info"}

    raw_long  = float(info.swap_long)
    raw_short = float(info.swap_short)
    mode      = int(info.swap_mode)

    # Conversion to annualized fraction
    if mode == 2:   # already percent
        ann_long  = raw_long  / 100.0
        ann_short = raw_short / 100.0
        conversion_note = "swap_mode=2 (percent; direct)"
    elif mode == 0:  # points
        point    = float(info.point)
        contract = float(info.trade_contract_size)
        tick_val = float(info.trade_tick_value)
        tick_sz  = float(info.trade_tick_size)
        if tick_sz > 0 and contract > 0:
            ann_long  = raw_long  * point / tick_sz * tick_val / contract * 365
            ann_short = raw_short * point / tick_sz * tick_val / contract * 365
        else:
            ann_long = ann_short = None
        conversion_note = "swap_mode=0 (points; converted)"
    elif mode == 1:  # currency per lot
        contract = float(info.trade_contract_size)
        if contract > 0:
            ann_long  = raw_long  / contract * 365
            ann_short = raw_short / contract * 365
        else:
            ann_long = ann_short = None
        conversion_note = "swap_mode=1 (currency; converted — assumes par-price)"
    elif mode == 3:  # margin percent
        ann_long  = raw_long  / 100.0
        ann_short = raw_short / 100.0
        conversion_note = "swap_mode=3 (margin%; conversion uncertain)"
    else:
        ann_long = ann_short = None
        conversion_note = f"swap_mode={mode} (unknown; conversion uncertain)"

    # Markup
    fred_pair = G10_FRED_SERIES.get(symbol)
    markup_long = markup_short = None
    ibk_note = "interbank rate unavailable"

    if fred_pair and symbol in interbank_rates:
        r_base, r_quote = interbank_rates[symbol]
        if r_base is not None and r_quote is not None:
            diff = r_base - r_quote   # positive: base earns more
            if ann_long is not None:
                markup_long  = ann_long  - diff     # long base earns diff; excess is markup
            if ann_short is not None:
                markup_short = ann_short + diff     # short base pays diff
            ibk_note = f"base_rate={r_base:.4f} quote_rate={r_quote:.4f} diff={diff:.4f}"

    return {
        "swap_long_raw":       raw_long,
        "swap_short_raw":      raw_short,
        "swap_mode":           mode,
        "ann_long":            ann_long,
        "ann_short":           ann_short,
        "conversion_note":     conversion_note,
        "markup_long":         markup_long,
        "markup_short":        markup_short,
        "interbank_note":      ibk_note,
    }

# ── Tick history validation (live-sample cross-check) ────────────────────────

MAX_RECONNECT  = 10     # consecutive MT5 failures before aborting
RECONNECT_SLEEP = 30    # seconds between reconnect attempts
FLUSH_EVERY    = 60     # flush to disk every N polls


def _mt5_reconnect(log: list) -> bool:
    """Shutdown, sleep, reinitialize MT5. Returns True on success."""
    mt5.shutdown()
    time.sleep(RECONNECT_SLEEP)
    ok = mt5.initialize()
    entry = {"time_utc": datetime.utcnow().isoformat(), "success": ok,
             "error": str(mt5.last_error())}
    log.append(entry)
    print(f"[mt5] reconnect {'OK' if ok else 'FAILED'}: {entry['error']}", flush=True)
    return ok


def _load_run_samples(run_tag: str) -> list[dict]:
    """
    Load all CSV files matching live_sample_{run_tag}*.csv and merge,
    deduplicating on (symbol, time_utc).  Run-tag–based so a midnight
    restart does not lose the prior segment.
    """
    import glob as _glob
    pattern = os.path.join(CACHE_DIR, f"live_sample_{run_tag}*.csv")
    files = sorted(_glob.glob(pattern))
    if not files:
        return []
    frames = [pd.read_csv(f) for f in files]
    merged = pd.concat(frames, ignore_index=True)
    before = len(merged)
    merged = merged.drop_duplicates(subset=["symbol", "time_utc"])
    if len(merged) < before:
        print(f"[validate] Dedup: removed {before - len(merged)} duplicate rows", flush=True)
    return merged.to_dict("records")


def _next_window_utc(server_h: int, server_m: int, offset_hours: int) -> datetime:
    """Return next UTC datetime when broker-server clock reads server_h:server_m."""
    now_utc = datetime.utcnow()
    now_server = now_utc + timedelta(hours=offset_hours)
    target = now_server.replace(hour=server_h, minute=server_m, second=0, microsecond=0)
    if now_server >= target:
        target += timedelta(days=1)
    return target - timedelta(hours=offset_hours)


def _sample_window(
    symbols:       list[str],
    window_label:  str,          # "Rollover" or "Baseline"
    start_h:       int,          # broker-server hour window opens
    start_m:       int,
    duration_min:  int,          # window length in minutes
    n_days:        int,
    interval_s:    int,
    run_tag:       str,
    offset_hours:  int,
) -> pd.DataFrame:
    """
    Sample live ticks for `duration_min` minutes around a fixed broker-server
    time window, repeated for `n_days` consecutive trading days.

    Flushes every FLUSH_EVERY polls.  Resumes from existing run_tag files.
    Reconnects MT5 on IPC errors.  Reports per-day row counts.
    """
    os.makedirs(CACHE_DIR, exist_ok=True)
    os.makedirs("live_logs", exist_ok=True)
    out = os.path.join(CACHE_DIR, f"live_sample_{run_tag}.csv")
    heartbeat_path = os.path.join("live_logs", f"{run_tag}_heartbeat.json")

    # ── Preflight: verify every symbol returns a valid tick before sleeping ───
    # A C-level crash here (exit code ≠ 0, log entry present) is diagnosable.
    # A silent crash inside a 4-hour sleep is not.
    print(f"[preflight:{window_label}] Checking {symbols}...", flush=True)
    preflight_ok = True
    for sym in symbols:
        tick = mt5.symbol_info_tick(sym)
        info = mt5.symbol_info(sym)
        if tick is None or info is None or info.point <= 0:
            print(
                f"[preflight:{window_label}] FAIL -- {sym}: tick={tick} "
                f"err={mt5.last_error()}",
                flush=True,
            )
            preflight_ok = False
        elif tick.ask <= tick.bid or tick.bid <= 0:
            print(
                f"[preflight:{window_label}] FAIL -- {sym}: ask={tick.ask} bid={tick.bid} "
                "(ask <= bid or bid <= 0)",
                flush=True,
            )
            preflight_ok = False
        else:
            spread_pts = (tick.ask - tick.bid) / info.point
            print(
                f"[preflight:{window_label}] OK    -- {sym}: bid={tick.bid} ask={tick.ask} "
                f"spread={spread_pts:.1f} pts",
                flush=True,
            )
    if not preflight_ok:
        print(
            f"[preflight:{window_label}] One or more symbols failed. "
            "Confirm MT5 terminal is open and demo account is connected. Exiting.",
            flush=True,
        )
        sys.exit(2)
    print(f"[preflight:{window_label}] All symbols OK -- proceeding.", flush=True)

    rows = _load_run_samples(run_tag)
    reconnect_log: list[dict] = []
    fail_streak = 0

    if rows:
        print(f"[validate:{window_label}] Resuming: {len(rows)} rows already in {run_tag}", flush=True)

    # ── Heartbeat file ────────────────────────────────────────────────────────
    # Written on startup, updated at every flush.  Lets daily checks distinguish:
    #   heartbeat missing          → task never fired
    #   started_utc yesterday      → task did not fire today
    #   last_update mid-window     → fired and crashed
    #   last_update at window-end  → completed normally
    heartbeat = {
        "pid":           os.getpid(),
        "started_utc":   datetime.utcnow().isoformat(),
        "last_update_utc": datetime.utcnow().isoformat(),
        "rows_total":    len(rows),
        "night":         0,
    }
    with open(heartbeat_path, "w") as _hb:
        json.dump(heartbeat, _hb, indent=2)

    def _update_heartbeat(night_num: int, total_rows: int) -> None:
        heartbeat["last_update_utc"] = datetime.utcnow().isoformat()
        heartbeat["rows_total"]      = total_rows
        heartbeat["night"]           = night_num
        with open(heartbeat_path, "w") as _hb:
            json.dump(heartbeat, _hb, indent=2)

    # Minimum rows to count a night as successfully collected (50% of expected polls).
    # Expected = window_duration / interval × n_symbols.
    min_rows_per_night = int(0.5 * (duration_min * 60 / interval_s) * len(symbols))
    nights_attempted = 0
    nights_collected = 0
    night_summary: list[dict] = []
    MAX_ATTEMPTS = n_days * 2   # guard against infinite retry loop

    day = 0
    while day < n_days and nights_attempted < MAX_ATTEMPTS:
        # Sleep until window opens
        window_utc = _next_window_utc(start_h, start_m, offset_hours)
        wait_s = (window_utc - datetime.utcnow()).total_seconds()
        if wait_s > 0:
            server_open = (window_utc + timedelta(hours=offset_hours)).strftime("%Y-%m-%d %H:%M")
            print(
                f"[validate:{window_label}] Night {nights_attempted+1} -- "
                f"sleeping {wait_s/60:.1f} min until server {server_open}",
                flush=True,
            )
            time.sleep(max(0, wait_s))

        end_utc = datetime.utcnow() + timedelta(minutes=duration_min)
        day_rows_start = len(rows)
        poll_count = 0
        nights_attempted += 1
        print(
            f"[validate:{window_label}] Night {nights_attempted} sampling started "
            f"(window {duration_min} min, need >={min_rows_per_night} rows to count, {symbols})",
            flush=True,
        )

        while datetime.utcnow() < end_utc:
            now_utc = datetime.utcnow()
            for sym in symbols:
                tick = mt5.symbol_info_tick(sym)
                info = mt5.symbol_info(sym)
                if tick is not None and info is not None and info.point > 0:
                    rows.append({
                        "symbol":        sym,
                        "time_utc":      now_utc.isoformat(),
                        "bid":           float(tick.bid),
                        "ask":           float(tick.ask),
                        "spread_points": (tick.ask - tick.bid) / info.point,
                    })
                    fail_streak = 0
                else:
                    fail_streak += 1
                    print(
                        f"[validate:{window_label}] {sym} tick=None streak={fail_streak} "
                        f"err={mt5.last_error()}",
                        flush=True,
                    )
                    if fail_streak >= MAX_RECONNECT:
                        pd.DataFrame(rows).to_csv(out, index=False)
                        print(
                            f"[validate:{window_label}] {MAX_RECONNECT} consecutive failures "
                            "-- flushed and skipping remainder of window",
                            flush=True,
                        )
                        break
                    _mt5_reconnect(reconnect_log)

            poll_count += 1
            if poll_count % FLUSH_EVERY == 0:
                pd.DataFrame(rows).to_csv(out, index=False)
                _update_heartbeat(nights_attempted, len(rows))
                remaining = max(0, (end_utc - datetime.utcnow()).total_seconds()) / 60
                print(
                    f"[validate:{window_label}] night {nights_attempted} poll {poll_count} "
                    f"-- {len(rows)-day_rows_start} new rows, {remaining:.0f} min left -- flushed",
                    flush=True,
                )
            if fail_streak >= MAX_RECONNECT:
                break
            time.sleep(interval_s)

        day_rows = len(rows) - day_rows_start
        collected = day_rows >= min_rows_per_night
        night_summary.append({
            "night": nights_attempted,
            "rows":  day_rows,
            "collected": collected,
            "reconnects": len(reconnect_log),
        })
        status = "OK" if collected else f"PARTIAL/FAILED ({day_rows} < {min_rows_per_night} needed)"
        print(
            f"[validate:{window_label}] Night {nights_attempted} {status}: "
            f"{day_rows} rows",
            flush=True,
        )
        if collected:
            nights_collected += 1
            day += 1
        else:
            print(
                f"[validate:{window_label}] Night not counted toward {n_days}-night target -- "
                "will retry next window.",
                flush=True,
            )

    # Night summary table
    print(f"\n[validate:{window_label}] Night summary ({nights_collected}/{n_days} collected, "
          f"{nights_attempted} attempted):", flush=True)
    print(f"  {'Night':>5}  {'Rows':>6}  {'Counted':>7}  {'Reconnects':>10}", flush=True)
    for ns in night_summary:
        counted = "YES" if ns["collected"] else "no"
        print(f"  {ns['night']:>5}  {ns['rows']:>6}  {counted:>7}  {ns['reconnects']:>10}",
              flush=True)
    if nights_attempted >= MAX_ATTEMPTS and day < n_days:
        print(f"[validate:{window_label}] WARNING: hit MAX_ATTEMPTS={MAX_ATTEMPTS} before "
              f"collecting {n_days} nights.", flush=True)

    df = pd.DataFrame(rows)
    df.to_csv(out, index=False)
    if reconnect_log:
        rlog_path = os.path.join(CACHE_DIR, f"reconnect_log_{run_tag}.json")
        with open(rlog_path, "w") as fh:
            json.dump(reconnect_log, fh, indent=2)
        print(f"[validate] {len(reconnect_log)} reconnect events -> {rlog_path}", flush=True)
    print(f"[validate:{window_label}] Complete. {len(df)} rows -> {out}", flush=True)
    return df


def _compare_tick_sources(
    hist_df: pd.DataFrame,
    live_df: pd.DataFrame,
    symbol: str,
    offset_hours: int,
) -> dict:
    """
    Compare per-session medians from historical copy_ticks_range vs live sampling.
    Returns comparison dict; warns if rollover divergence > 10%.
    """
    def _stats(df, sym):
        sub = df[df["symbol"] == sym].copy() if "symbol" in df.columns else df.copy()
        if sub.empty:
            return {}
        server_dt = pd.to_datetime(sub["time_utc"]) + pd.Timedelta(hours=offset_hours)
        sub["session"] = [_assign_session(int(d.hour), int(d.minute)) for d in server_dt]
        return sub.groupby("session")["spread_points"].median().to_dict()

    hist_stats = _stats(hist_df, symbol)
    live_stats = _stats(live_df, symbol)
    comparison = {}
    for sess in ["Rollover", "Asian", "London", "Overlap", "NY", "Thin"]:
        h = hist_stats.get(sess)
        l = live_stats.get(sess)
        if h is not None and l is not None and l > 0:
            pct_diff = abs(h - l) / l
        else:
            pct_diff = None
        comparison[sess] = {
            "historical_median": h,
            "live_median":       l,
            "pct_diff":          pct_diff,
        }
    rollover_diff = comparison.get("Rollover", {}).get("pct_diff")
    if rollover_diff is not None and rollover_diff > 0.10:
        warnings.warn(
            f"[{symbol}] Rollover spread: historical ({comparison['Rollover']['historical_median']:.2f} pts) "
            f"vs live ({comparison['Rollover']['live_median']:.2f} pts) differ by "
            f"{rollover_diff*100:.0f}% > 10%. "
            "Tick history does NOT reliably capture rollover widening. "
            "Audit must use live-sampled data for rollover statistics.",
            stacklevel=2,
        )
    return comparison

# ── Archive freshness check ───────────────────────────────────────────────────

def _check_archive_freshness(symbols: list, offset_hours: int) -> dict:
    """
    Report the age of the newest tick, M1 bar, and H1 bar for each symbol.

    tick.time and bar.time are both in server pseudo-UTC.  Converting to true
    UTC age: true_age_s = (pseudo_ts - offset_hours*3600) subtracted from now.
    Equivalently:  true_age_s = now_epoch - (pseudo_ts - offset_hours*3600).

    This is a canary: if EURUSD M1 bars are 18 h old, the tick archive used
    by the full audit is likely similarly stale for newly-enabled symbols.
    """
    now_epoch = time.time()
    now_utc   = datetime.utcnow()
    from_utc  = now_utc - timedelta(hours=24)

    result = {}
    print(
        f"\n[freshness] Archive freshness check ({len(symbols)} symbols, last 24 h):",
        flush=True,
    )
    print(
        f"  {'Symbol':<14} {'Tick age':>12} {'M1 age':>12} {'H1 age':>12}  Status",
        flush=True,
    )
    print(f"  {'-'*68}", flush=True)

    def _pseudo_to_age_h(pseudo_ts):
        true_epoch = float(pseudo_ts) - offset_hours * 3600
        return (now_epoch - true_epoch) / 3600

    def _fmt(h):
        if h is None:
            return "N/A"
        if h < 0:
            return f"{h*60:.0f} min (ahead)"
        if h < 1/60:
            return "< 1 s"
        if h < 1:
            return f"{h*60:.0f} min"
        return f"{h:.2f} h"

    # Bounds must be in server pseudo-UTC (MT5 interprets them as server time).
    srv_from, srv_to = _to_server_bounds(from_utc, now_utc, offset_hours)

    for sym in symbols:
        tick_age_h = m1_age_h = h1_age_h = None
        notes: list = []

        ticks = mt5.copy_ticks_range(
            sym,
            srv_from.replace(tzinfo=timezone.utc),
            srv_to.replace(tzinfo=timezone.utc),
            mt5.COPY_TICKS_ALL,
        )
        if ticks is not None and len(ticks) > 0:
            tick_age_h = _pseudo_to_age_h(ticks[-1]["time"])
        else:
            notes.append("no ticks in 24 h")

        m1 = mt5.copy_rates_range(
            sym, mt5.TIMEFRAME_M1,
            srv_from.replace(tzinfo=timezone.utc),
            srv_to.replace(tzinfo=timezone.utc),
        )
        if m1 is not None and len(m1) > 0:
            m1_age_h = _pseudo_to_age_h(m1[-1]["time"])
        else:
            notes.append("no M1 in 24 h")

        h1 = mt5.copy_rates_range(
            sym, mt5.TIMEFRAME_H1,
            srv_from.replace(tzinfo=timezone.utc),
            srv_to.replace(tzinfo=timezone.utc),
        )
        if h1 is not None and len(h1) > 0:
            h1_age_h = _pseudo_to_age_h(h1[-1]["time"])
        else:
            notes.append("no H1 in 24 h")

        ages = [x for x in [tick_age_h, m1_age_h, h1_age_h] if x is not None]
        max_age = max(ages) if ages else None
        if max_age is not None and max_age > 1.0:
            status = f"STALE ({max_age:.1f} h)"
        elif notes:
            status = "; ".join(notes)
        else:
            status = "OK"

        print(
            f"  {sym:<14} {_fmt(tick_age_h):>12} {_fmt(m1_age_h):>12} "
            f"{_fmt(h1_age_h):>12}  {status}",
            flush=True,
        )
        result[sym] = {
            "newest_tick_age_h": round(tick_age_h, 3) if tick_age_h is not None else None,
            "newest_m1_age_h":   round(m1_age_h, 3)  if m1_age_h  is not None else None,
            "newest_h1_age_h":   round(h1_age_h, 3)  if h1_age_h  is not None else None,
            "status":            status,
        }

    stale = [s for s, d in result.items() if d["status"].startswith("STALE")]
    if stale:
        print(
            f"\n[freshness] STALE data on: {stale}. "
            "The main audit reads from the same MT5 cache. "
            "Leave MT5 open with these symbols in Market Watch for at least one full "
            "trading day before running --probe-commission or --validate-baseline.",
            flush=True,
        )
    else:
        print("\n[freshness] All sampled symbols have fresh archive data (< 1 h).", flush=True)

    return result


# ── Symbol inventory ──────────────────────────────────────────────────────────

def _symbol_inventory() -> list[dict]:
    # Enable every available symbol in Market Watch so the audit covers the full
    # broker universe.  symbols_get() without a filter returns all symbols, but tick
    # data and contract specs are only available for visible (enabled) symbols.
    all_syms = mt5.symbols_get()
    if all_syms is None:
        return []
    newly_enabled: list[str] = []
    for s in all_syms:
        if not s.visible:
            if mt5.symbol_select(s.name, True):
                newly_enabled.append(s.name)
            else:
                print(f"[inventory] Cannot enable {s.name}: {mt5.last_error()}", flush=True)
    if newly_enabled:
        print(f"[inventory] Enabled {len(newly_enabled)} previously hidden symbols: {newly_enabled}", flush=True)

    symbols = mt5.symbols_get()
    if symbols is None:
        return []
    rows = []
    for s in symbols:
        if not s.visible:
            continue
        if getattr(s, "trade_mode", None) == mt5.SYMBOL_TRADE_MODE_DISABLED:
            continue
        rows.append({
            "name":                s.name,
            "description":         s.description,
            "currency_base":       s.currency_base,
            "currency_profit":     s.currency_profit,
            "currency_margin":     s.currency_margin,
            "digits":              s.digits,
            "point":               s.point,
            "trade_contract_size": s.trade_contract_size,
            "trade_tick_value":    s.trade_tick_value,
            "trade_tick_size":     s.trade_tick_size,
            "trade_stops_level":   s.trade_stops_level,
            "trade_freeze_level":  s.trade_freeze_level,
            "volume_min":          s.volume_min,
            "volume_step":         s.volume_step,
            "spread":              s.spread,
            "spread_float":        s.spread_float,
            "swap_mode":           s.swap_mode,
            "swap_long":           s.swap_long,
            "swap_short":          s.swap_short,
        })
    return rows

# ── FINDINGS writer ───────────────────────────────────────────────────────────

def _pct(x, digits=2) -> str:
    if x is None:
        return "N/A"
    return f"{x*100:.{digits}f}%"


def _fmt(x, digits=2) -> str:
    if x is None:
        return "N/A"
    return f"{x:.{digits}f}"


def _write_findings(
    offset_info:              dict,
    inventory:                list[dict],
    spread_results:           dict,           # symbol → spread stats
    atr_results:              dict,           # symbol → atr stats
    commission_results:       dict,           # symbol → commission info
    swap_results:             dict,           # symbol → swap markup
    validation_result:        dict | None,    # from _compare_tick_sources or None
    eurusd_ratio_median:      float | None,   # 24h basis (reference)
    eurusd_ratio_median_active: float | None, # active-session basis (primary ranking)
    eurusd_ratio_p99_active:  float | None,  # (spread_p99 + comm) / ATR_active for EURUSD
    eurusd_bars_per_day:      float | None,   # for opportunity-adjusted cost column
    crypto_contract_specs:    dict | None,    # BTCUSD/ETHUSD tick-spec verification
    out_path:                 str,
    excluded_symbols:         list[str] | None = None,  # insufficient tick history
) -> None:
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    lines = [
        "# Study 13a — MT5 Broker Cost Audit\n\n",
        "**Correction (2026-12-16): the account behind every figure in this study was a prop-firm evaluation account (it has since expired), not a retail broker's demo. Its server's execution is likely simulated rather than a retail broker's real fills, so the spread, commission and swap figures may not represent what a retail account pays. Nothing below was recomputed; see `results/study20/FINDINGS.md` for which verdicts depend on them.**\n\n",
        f"**Generated:** {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}  \n",
        "**Scope:** Measurement only. No gates, no strategy. Pipeline count: 48 (unchanged).\n\n",
        "---\n\n",

        "## Broker Server Offset\n\n",
        f"| Field | Value |\n|---|---|\n",
        f"| Detected offset | UTC{offset_info.get('offset_hours', 'N/A'):+d} |\n",
        f"| Detection UTC | {offset_info.get('detection_utc', 'N/A')} |\n",
        f"| Tick staleness (min) | {offset_info.get('tick_staleness_min', 'N/A')} |\n",
        f"| Bar cross-check offset | {offset_info.get('offset_bar_cross_check', 'N/A')} |\n",
        f"| Agreement | {offset_info.get('agreement', 'N/A')} |\n\n",

        "---\n\n",
        "## Symbol Inventory\n\n",
        "| Symbol | Description | Base | Profit | Stops Level | Freeze Level | Vol Min | Vol Step | Tick Value | Tick Size | Swap Mode | Swap Long | Swap Short |\n",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|\n",
    ]
    for row in inventory:
        lines.append(
            f"| {row['name']} | {row['description']} | {row['currency_base']} | "
            f"{row['currency_profit']} | {row['trade_stops_level']} | "
            f"{row['trade_freeze_level']} | {row['volume_min']} | {row['volume_step']} | "
            f"{row['trade_tick_value']} | {row['trade_tick_size']} | "
            f"{row['swap_mode']} | {row['swap_long']} | {row['swap_short']} |\n"
        )

    if excluded_symbols:
        lines.append(
            f"\n> **{len(excluded_symbols)} symbols excluded from ranking — insufficient tick history "
            f"(< {MIN_TICKS_FOR_RANKING} ticks or < {MIN_DAYS_FOR_RANKING} trading days):**  \n"
            f"> {', '.join(excluded_symbols)}  \n"
            "> Insufficient history is expected for symbols enabled recently via `symbol_select()`. "
            "MT5 backfills tick history asynchronously and can take hours to complete.  \n"
            "> **Remedy:** leave the MT5 terminal open with all symbols in Market Watch for at least "
            "one full trading day, then re-run the audit. Do not lengthen in-run retries — "
            "the download does not complete within a single run.  \n"
            "> All figures in this document apply only to included symbols.\n\n"
        )

    lines += ["\n---\n\n", "## Tick History Validation\n\n"]

    # ── Validation design rationale (pre-committed; must survive FINDINGS regeneration) ──
    lines.append(
        "**Validation design — baseline-only (Option B):**  \n"
        "Rollover validation (22:00–02:00 server) fires 03:00–07:00 KL. "
        "Baseline validation (09:00–11:00 server) fires 14:00–16:00 KL.  \n"
        "Baseline-only is not a reduced Option C. It is the more informative test per unit of effort:\n\n"
        "- The London session supplies most of the non-rollover cost-to-ATR ranking. "
        "If the archive is unreliable, London is where it matters.\n"
        "- If live and historical London medians agree within 10%, that is evidence the archive is not "
        "systematically normalised — which raises confidence in rollover figures without proving them.\n"
        "- If London diverges, the entire archive is suspect and rollover is moot: everything needs live sampling.\n\n"
        "Decision made on cost-benefit grounds before results. "
        "It cannot be revisited after baseline results are known — adding rollover after a favourable "
        "baseline result would be post-hoc gate selection.\n\n"
        "**Rollover scope release:** Rollover statistics are sourced from `copy_ticks_range` tick history.  \n"
        "> **Source: copy_ticks_range — NOT live-validated. May understate true widening during rollover "
        "events. Treat rollover figures with caution.**\n\n"
    )

    if validation_result is None:
        lines.append(
            "> **NOTE:** Baseline validation not yet run. "
            "London-session tick-history accuracy unverified. "
            "Run `--validate-baseline` before interpreting spread statistics.\n\n"
        )
    else:
        lines.append(
            "Cross-check of `copy_ticks_range` vs live sampling (`symbol_info_tick` every 10 s), "
            "London baseline window (09:00–11:00 server time).  \n"
            "Threshold: ≤ 10% divergence = tick history trustworthy for this session.\n\n"
        )
        for sym, comp in validation_result.items():
            lines.append(f"**{sym}**\n\n")
            lines.append("| Session | Coverage | Historical median (pts) | Live median (pts) | % diff | Trustworthy |\n")
            lines.append("|---|---|---|---|---|---|\n")
            WINDOW_PARTIAL = {"baseline": {"London"}, "rollover": {"Thin", "Asian"}}
            # Determine mode from which sessions have live data
            has_london_live = comp.get("London", {}).get("live_median") is not None
            inferred_mode = "baseline" if has_london_live else "rollover"
            partial_sessions = WINDOW_PARTIAL.get(inferred_mode, set())
            for sess, vals in comp.items():
                h = _fmt(vals.get("historical_median"))
                l = _fmt(vals.get("live_median"))
                d = f"{vals['pct_diff']*100:.0f}%" if vals.get("pct_diff") is not None else "N/A"
                trust = "YES" if (vals.get("pct_diff") or 1.0) <= 0.10 else "NO — use live sample"
                coverage = "WINDOW-PARTIAL" if sess in partial_sessions else "full"
                lines.append(f"| {sess} | {coverage} | {h} | {l} | {d} | {trust} |\n")
            lines.append("\n")

    lines += ["\n---\n\n", "## Spread by Session\n\n"]
    lines.append(
        "> Rollover = 23:30–00:29 server time. Never included in weighted average. "
        "Session-weighted average uses Asian/London/Overlap/NY/Thin with weights "
        "7.5/5.0/4.0/3.0/3.5 hours.\n\n"
    )
    for sym, sr in spread_results.items():
        lines.append(f"**{sym}**\n\n")
        by_sess = sr.get("by_session", {})
        lines.append("| Session | Median (pts) | p5 | p95 | p99 | Max | N ticks | N days | Note |\n")
        lines.append("|---|---|---|---|---|---|---|---|---|\n")
        for sess in ["Rollover", "Asian", "London", "Overlap", "NY", "Thin"]:
            st = by_sess.get(sess, {})
            note = st.get("partial_reason") or ""
            lines.append(
                f"| {sess} | {_fmt(st.get('median'))} | {_fmt(st.get('p5'))} | "
                f"{_fmt(st.get('p95'))} | {_fmt(st.get('p99'))} | {_fmt(st.get('max'))} | "
                f"{st.get('n_ticks', 0)} | {st.get('n_days', 0)} | {note} |\n"
            )
        wm  = _fmt(sr.get("session_weighted_median"))
        exc = ", ".join(sr.get("excluded_from_weighted", [])) or "none"
        rr  = _fmt(sr.get("rollover_to_overall_ratio"))
        lines.append(f"\nSession-weighted median: **{wm} pts** (excluded: {exc})  \n")
        lines.append(f"Rollover / weighted-median ratio: **{rr}**  \n")
        if sr.get("rollover_to_overall_ratio") and sr["rollover_to_overall_ratio"] < 1.1:
            lines.append(
                "> Rollover ratio near 1.0 — tick history may not preserve the "
                "rollover spread spike. Cross-check with live sampling if not done.\n"
            )
        lines.append("\n")

    lines += ["\n---\n\n", "## Cost-to-ATR Ratios\n\n"]

    # Build inventory lookup for spread_float
    inv_by_sym = {row["name"]: row for row in inventory}

    lines.append(
        f"> EURUSD is the reference (known-closed from Study 2).  \n"
        f"> **Primary ranking uses active-session ATR (London+Overlap+NY hours 08:00–19:59 server local).**  \n"
        f"> 24h ATR retained alongside for reference.  \n"
        f"> EURUSD ratio@median = {_fmt(eurusd_ratio_median_active, 4)} (active). "
        f"EURUSD ratio@p99 = {_fmt(eurusd_ratio_p99_active, 4)} (active).  \n"
        f"> **Spread type 'fixed':** spread_float=False or p99 ≈ median. "
        f"Fixed-spread instruments marked '(provisional)'.  \n"
        f"> **Tail p99/med** = spread_p99 / session-weighted median spread.  \n"
        f"> **ratio_p99** = (spread_p99 + commission_pts) / ATR_active.  \n"
        f"> **EURUSD-rel@p99** = ratio_p99 / eurusd_ratio_p99. "
        f"This is the honest cost comparison under adverse execution conditions.  \n"
        f"> Label 'unviable' (ratio_active > 0.10) is descriptive only — not a gate.\n\n"
    )
    lines.append(
        "| Symbol | Spread type | RT pts | Spread p99 | Spread max | Tail p99/med | "
        "ATR 24h med | ATR active med | Ratio@24h | Ratio@active | EURUSD-rel@med | "
        "Ratio@p99 | EURUSD-rel@p99 | Bars/day | Opp-adj | Comm source | Label |\n"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n")

    # Collect for ranking
    rows_for_table = []
    for sym, atr in atr_results.items():
        sr  = spread_results.get(sym, {})
        cr  = commission_results.get(sym, {})
        inv = inv_by_sym.get(sym, {})
        wm_pts   = sr.get("session_weighted_median")
        overall  = sr.get("overall") or {}
        comm     = cr.get("commission_per_lot", 0.0)
        info     = mt5.symbol_info(sym)
        comm_pts = 0.0
        if info and comm > 0:
            tick_val = float(info.trade_tick_value)
            tick_sz  = float(info.trade_tick_size)
            pt       = float(info.point)
            if tick_val > 0 and pt > 0:
                comm_pts = comm * tick_sz / (tick_val * pt)
        rt_pts = (wm_pts or 0.0) + comm_pts

        atr_24h    = atr.get("atr14_h1_median_pts")
        atr_active = atr.get("atr14_h1_median_pts_active")
        bars_per_day = atr.get("bars_per_day_mean")

        ratio_24h    = rt_pts / atr_24h    if (atr_24h    and atr_24h    > 0) else None
        ratio_active = rt_pts / atr_active if (atr_active and atr_active > 0) else None

        eurusd_rel_active = (ratio_active / eurusd_ratio_median_active
                             if (ratio_active and eurusd_ratio_median_active
                                 and eurusd_ratio_median_active > 0) else None)

        sp_p99 = overall.get("p99")
        sp_med = overall.get("median")
        sp_max = overall.get("max")
        rt_pts_p99    = (sp_p99 or 0.0) + comm_pts
        ratio_p99_active = (rt_pts_p99 / atr_active
                            if (atr_active and atr_active > 0) else None)
        eurusd_rel_p99 = (ratio_p99_active / eurusd_ratio_p99_active
                          if (ratio_p99_active and eurusd_ratio_p99_active
                              and eurusd_ratio_p99_active > 0) else None)
        tail_asym = (sp_p99 / wm_pts
                     if (sp_p99 is not None and wm_pts and wm_pts > 0) else None)

        opp_adj = None
        if ratio_active and eurusd_bars_per_day and bars_per_day and bars_per_day > 0:
            opp_adj = ratio_active * (eurusd_bars_per_day / bars_per_day)

        # Spread type: fixed if spread_float=False OR if p99 ≈ median (< 5% above)
        spread_float_flag = inv.get("spread_float", True)
        fixed_by_dist = (sp_p99 is not None and sp_med is not None and sp_med > 0
                         and sp_p99 < sp_med * 1.05)
        is_fixed = (not spread_float_flag) or fixed_by_dist
        spread_type = "fixed" if is_fixed else "floating"

        label = "unviable" if (ratio_active and ratio_active > 0.10) else "viable@median"
        if is_fixed:
            label += " (provisional)"

        # Tuple indices:
        # 0:sym  1:spread_type  2:rt_pts  3:rt_pts_p99
        # 4:sp_p99  5:sp_max  6:atr_24h  7:atr_active
        # 8:ratio_24h  9:ratio_active  10:ratio_p99_active
        # 11:eurusd_rel_active  12:eurusd_rel_p99
        # 13:tail_asym  14:bars_per_day  15:opp_adj
        # 16:comm_src  17:label  18:is_fixed  19:comm_pts
        rows_for_table.append((
            sym, spread_type, rt_pts, rt_pts_p99,
            sp_p99, sp_max,
            atr_24h, atr_active,
            ratio_24h, ratio_active, ratio_p99_active,
            eurusd_rel_active, eurusd_rel_p99,
            tail_asym, bars_per_day, opp_adj,
            cr.get("source", "?"), label, is_fixed, comm_pts,
        ))

    # Sort by ratio@active descending (active-session median basis)
    rows_for_table.sort(key=lambda x: x[9] or 0, reverse=True)

    def _write_ranking_row(r):
        (sym, spread_type, rt_pts, rt_pts_p99,
         sp_p99, sp_max, atr_24h, atr_active,
         ratio_24h, ratio_active, ratio_p99_active,
         eurusd_rel_active, eurusd_rel_p99,
         tail_asym, bars_per_day, opp_adj,
         comm_src, label, _is_fixed, _comm_pts) = r
        return (
            f"| {sym} | {spread_type} | {_fmt(rt_pts)} | {_fmt(sp_p99)} | {_fmt(sp_max)} | "
            f"{_fmt(tail_asym, 1)} | "
            f"{_fmt(atr_24h)} | {_fmt(atr_active)} | "
            f"{_fmt(ratio_24h, 3)} | {_fmt(ratio_active, 3)} | {_fmt(eurusd_rel_active, 2)}× | "
            f"{_fmt(ratio_p99_active, 3)} | {_fmt(eurusd_rel_p99, 2)}× | "
            f"{_fmt(bars_per_day, 1)} | {_fmt(opp_adj, 3)} | {comm_src} | {label} |\n"
        )

    for r in rows_for_table:
        lines.append(_write_ranking_row(r))

    # ── p99-sorted ranking ────────────────────────────────────────────────────
    lines += ["\n\n**Ranked by ratio@p99 (adverse-conditions ordering, ascending — cheapest first):**\n\n"]
    lines.append(
        "| Symbol | Spread type | RT pts@p99 | Ratio@p99 | EURUSD-rel@p99 | Label |\n"
    )
    lines.append("|---|---|---|---|---|---|\n")
    rows_p99 = sorted(rows_for_table, key=lambda r: r[10] if r[10] is not None else float("inf"))
    for r in rows_p99:
        (sym, spread_type, _rt, rt_pts_p99,
         _sp_p99, _sp_max, _a24, _aact,
         _r24, _ract, ratio_p99_active,
         _erel, eurusd_rel_p99,
         _ta, _bpd, _oa, comm_src, label, _isf, _cp) = r
        lines.append(
            f"| {sym} | {spread_type} | {_fmt(rt_pts_p99)} | "
            f"{_fmt(ratio_p99_active, 3)} | {_fmt(eurusd_rel_p99, 2)}× | {label} |\n"
        )

    # ── Position-change analysis ──────────────────────────────────────────────
    med_rank  = {r[0]: i+1 for i, r in enumerate(rows_for_table)}    # ascending cheapest = low rank#
    # rows_for_table is descending (expensive first), so cheapest is last
    med_rank_asc = {r[0]: len(rows_for_table)-i for i, r in enumerate(rows_for_table)}
    p99_rank_asc = {r[0]: i+1 for i, r in enumerate(rows_p99)}

    movers = []
    for sym in med_rank_asc:
        delta = p99_rank_asc.get(sym, 0) - med_rank_asc[sym]
        if abs(delta) >= 3:
            movers.append((sym, med_rank_asc[sym], p99_rank_asc[sym], delta))
    movers.sort(key=lambda x: abs(x[3]), reverse=True)

    lines.append("\n**Instruments that change rank by 3 or more positions (median → p99):**\n\n")
    if movers:
        lines.append("| Symbol | Rank@median | Rank@p99 | Δ | Direction |\n|---|---|---|---|---|\n")
        for sym, r_med, r_p99, delta in movers:
            direction = "more expensive at p99" if delta > 0 else "less expensive at p99"
            lines.append(f"| {sym} | #{r_med} | #{r_p99} | {delta:+d} | {direction} |\n")
    else:
        lines.append("No instruments moved 3 or more positions.\n")

    # ── Fixed-spread index verification note
    lines.append("\n**Index spread distributions (tail-to-median):**\n\n")
    lines.append("| Symbol | Spread type | Median | p95 | p99 | Max | Note |\n")
    lines.append("|---|---|---|---|---|---|---|\n")
    index_syms = [r[0] for r in rows_for_table if any(k in r[0] for k in
                  ("DJI", "NDX", "SPX", "GER", "FTSE", "JP2", "STX", "US30", "US500",
                   "NAS", "GER40", "STX50"))]
    for sym in index_syms:
        sr   = spread_results.get(sym, {})
        ov   = sr.get("overall") or {}
        inv  = inv_by_sym.get(sym, {})
        med  = ov.get("median")
        p95  = ov.get("p95")
        p99  = ov.get("p99")
        mx   = ov.get("max")
        sf   = inv.get("spread_float", True)
        note = ""
        if med is not None and p99 is not None and med > 0 and p99 < med * 1.05:
            note = "p5 ≈ median ≈ p99 — fixed quote; demo minimum only"
        lines.append(
            f"| {sym} | {'floating' if sf else 'fixed'} | {_fmt(med)} | {_fmt(p95)} | "
            f"{_fmt(p99)} | {_fmt(mx)} | {note} |\n"
        )

    lines += ["\n---\n\n", "## FX Swap Markup vs Interbank\n\n"]
    lines.append(
        "> Three quantities reported separately: (1) raw broker swap, "
        "(2) implied annualized rate, (3) markup vs interbank differential.  \n"
        "> Positive markup_long means broker pays less than interbank on long positions.\n\n"
    )
    lines.append(
        "| Symbol | Swap Long (raw) | Swap Short (raw) | Mode | "
        "Ann Long | Ann Short | Markup Long | Markup Short | Note |\n"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|\n")
    for sym, sw in swap_results.items():
        lines.append(
            f"| {sym} | {_fmt(sw.get('swap_long_raw'))} | {_fmt(sw.get('swap_short_raw'))} | "
            f"{sw.get('swap_mode','?')} | {_pct(sw.get('ann_long'))} | "
            f"{_pct(sw.get('ann_short'))} | {_pct(sw.get('markup_long'))} | "
            f"{_pct(sw.get('markup_short'))} | {sw.get('conversion_note','?')} |\n"
        )

    lines += ["\n---\n\n", "## Commission Sources\n\n"]
    lines.append(
        "**Commission model (confirmed 2026-08-26, UTC+3 prop-firm evaluation account server, likely simulated execution):**  \n"
        "Commission is charged **once per round trip**, on the DEAL_ENTRY_IN leg only.  \n"
        "The DEAL_ENTRY_OUT leg carries commission=0.0 on every observed position.  \n"
        "Evidence: XAUUSD probe position 69694529 -- IN deal commission=-0.0500 (0.01 lot = $5/lot), "
        "OUT deal commission=0.0000.  GER40 (position 69700649) and NDX100 (position 69694552) "
        "both zero on all legs (spread-only).  \n"
        "Formula: `rt_pts = spread_pts + comm_pts` with no factor-of-2. "
        "commission_per_lot in this table is the full round-trip cost per lot.  \n\n"
        "**Regressivity note:**  \n"
        "The flat $5/lot commission is structurally regressive against low-volatility instruments.  \n"
        "In points, the commission burden equals `$5 * tick_sz / (tick_val * pt)` per round trip.  \n"
        "For EURUSD (tick_val=$1/pt) this is 5 points = 0.5 pip.  "
        "For instruments where each point is worth less per lot, the same $5 translates to far more "
        "points -- making it harder to cover commission from a given price move.  \n"
        "Indices escape this entirely (zero commission); within the FX/Metals category the ranking "
        "already shows commission cost-to-ATR, which captures the regressivity directly.  \n\n"
    )
    lines.append("| Symbol | Commission/lot (RT) | Source | N round trips |\n|---|---|---|---|\n")
    for sym, cr in commission_results.items():
        lines.append(
            f"| {sym} | {_fmt(cr.get('commission_per_lot'))} | "
            f"{cr.get('source','?')} | {cr.get('n_deals_sampled',0)} |\n"
        )

    # ── CRYPTO commission-to-points verification ─────────────────────────────────
    if crypto_contract_specs:
        lines += ["\n---\n\n", "## Crypto Commission Arithmetic Verification\n\n"]
        lines.append(
            "Verification that 3100 pts/lot is correct for BTCUSD and ETHUSD at $31/lot commission.  \n"
            "Formula: `comm_pts = commission * tick_sz / (tick_val * pt)`\n\n"
        )
        lines.append("| Symbol | Contract size | Tick value | Tick size | Point | Comm $31 → pts | Note |\n")
        lines.append("|---|---|---|---|---|---|---|\n")
        for sym, spec in crypto_contract_specs.items():
            cs  = spec.get("contract_size")
            tv  = spec.get("tick_value")
            tsz = spec.get("tick_size")
            pt  = spec.get("point")
            comm_per_lot = spec.get("commission_per_lot", 31.0)
            comm_pts_calc = None
            note = ""
            if tv and pt and tv > 0 and pt > 0:
                comm_pts_calc = comm_per_lot * tsz / (tv * pt)
                if comm_pts_calc and spec.get("atr_median"):
                    if comm_pts_calc > spec["atr_median"]:
                        note = f"⚠ commission ({comm_pts_calc:.0f} pts) exceeds ATR14 median ({spec['atr_median']:.0f} pts)"
            lines.append(
                f"| {sym} | {_fmt(cs, 1)} | {tv} | {tsz} | {pt} | "
                f"{_fmt(comm_pts_calc, 1)} | {note} |\n"
            )

    # ── Study 13a Conclusion ────────────────────────────────────────────────────
    lines += ["\n---\n\n", "## Study 13a — Conclusion\n\n"]

    # Separate instruments by median and p99 EURUSD-relative
    def _rel(r, idx): return r[idx] if r[idx] is not None else float("inf")
    # Non-provisional rows only for firm conclusions
    firm_rows = [r for r in rows_for_table if not r[18]]
    below_at_both = [(r[0], r[11], r[12]) for r in firm_rows
                     if _rel(r, 11) < 1.0 and _rel(r, 12) < 1.0]
    below_med_above_p99 = [(r[0], r[11], r[12]) for r in firm_rows
                           if _rel(r, 11) < 1.0 and _rel(r, 12) >= 1.0]
    prov_rows = [r for r in rows_for_table if r[18]]
    prov_below_p99 = [(r[0], r[11], r[12]) for r in prov_rows if _rel(r, 12) < 1.0]

    # EURUSD row for commission fraction
    eu_row = next((r for r in rows_for_table if r[0] == "EURUSD"), None)

    lines.append("### Finding 1 — Index cost at median vs p99\n\n")
    if below_at_both:
        lines.append(
            f"**{len(below_at_both)} instrument(s) are cheaper than EURUSD at BOTH "
            f"median and p99 spread conditions (firm — not provisional):**\n\n"
        )
        lines.append("| Symbol | EURUSD-rel@median | EURUSD-rel@p99 | Verdict |\n|---|---|---|---|\n")
        for sym, rel_med, rel_p99 in sorted(below_at_both, key=lambda x: x[2]):
            lines.append(f"| {sym} | {_fmt(rel_med, 2)}× | {_fmt(rel_p99, 2)}× | robust |\n")
    if below_med_above_p99:
        lines.append(
            f"\n**{len(below_med_above_p99)} instrument(s) are cheaper at median but NOT at p99 "
            f"(advantage conditional on execution timing):**\n\n"
        )
        lines.append("| Symbol | EURUSD-rel@median | EURUSD-rel@p99 | Verdict |\n|---|---|---|---|\n")
        for sym, rel_med, rel_p99 in sorted(below_med_above_p99, key=lambda x: x[2]):
            lines.append(f"| {sym} | {_fmt(rel_med, 2)}× | {_fmt(rel_p99, 2)}× | median-only |\n")
    if prov_below_p99:
        lines.append(
            f"\n**Provisional (fixed-quote — requires live validation before any conclusion):**\n\n"
        )
        lines.append("| Symbol | EURUSD-rel@median | EURUSD-rel@p99 | Note |\n|---|---|---|---|\n")
        for sym, rel_med, rel_p99 in prov_below_p99:
            lines.append(f"| {sym} | {_fmt(rel_med, 2)}× | {_fmt(rel_p99, 2)}× | provisional |\n")

    lines.append("\n### Finding 2 — Mechanism\n\n")
    if eu_row:
        eu_rt = eu_row[2]
        eu_comm = eu_row[19]
        eu_spread_component = eu_rt - eu_comm
        comm_frac = eu_comm / eu_rt if eu_rt > 0 else 0
        lines.append(
            f"EURUSD RT cost = {_fmt(eu_rt)} pts ({_fmt(eu_spread_component)} spread + "
            f"{_fmt(eu_comm)} commission). Commission = {comm_frac*100:.0f}% of total.  \n"
            f"Indices carry zero commission (verified from deal history). Their RT cost is "
            f"spread-only.  \n"
            f"The gap between indices and FX at median is almost entirely explained by the "
            f"$5/lot ECN commission applied to FX instruments (including Metals) but not to Indices.\n\n"
        )

    lines.append("### Finding 3 — Commission regressivity\n\n")
    lines.append(
        "A flat $5/lot commission is regressive: its burden in points scales inversely with "
        "tick value. Instruments where each point is worth little (low tick_val) pay the most "
        "commission in ATR-relative terms.\n\n"
        "Extreme cases from this universe:\n\n"
        "- **ETHUSD**: $31/lot → 3100 pts commission. ATR14 active-session median = 2337 pts. "
        "Commission alone exceeds a typical hourly move. Cost-to-ATR = 1.35 (commission component "
        "alone), before any spread.\n"
        "- **EURUSD**: $5/lot → 5 pts commission. ATR14 active = 116 pts. "
        "Commission = 4.3% of ATR — meaningful but not overwhelming.\n"
        "- **DJI30**: $0 commission. Zero regressivity by construction.\n\n"
    )

    lines.append("### Limitations\n\n")
    lines.append(
        "- **Demo account**: measured on one prop-firm evaluation account's server (UTC+3; since expired; likely simulated execution, not a retail broker's real fills). "
        "Commission structure and spread distribution may differ on live accounts or other brokers.\n"
        "- **12 trading days of tick history**: spread distributions are short-sample. "
        "Major events (Fed decisions, NFP) may not be represented.\n"
        "- **Rollover bucket not live-validated**: sourced from `copy_ticks_range` archive. "
        "The archive may understate rollover spikes.\n"
        "- **Three provisional fixed-quote symbols**: ETHUSD (spread_float=False), "
        "XAGUSD (spread_float=False, p99≈median), JP225 (only two observed spread values: "
        "1000 and 2000 pts). Cost figures for these instruments are based on broker-stated "
        "minimum spreads and may not reflect live execution.\n"
        "- **Single broker**: findings are specific to this broker's instrument list, "
        "contract specs, and commission schedule. Another broker's index CFDs may carry "
        "commission, or may have different spread behaviour.\n\n"
    )

    lines.append("### Study 13b recommendation\n\n")
    study13b_warranted = [sym for sym, _, rel_p99 in below_at_both]
    study13b_prov      = [sym for sym, _, _ in prov_below_p99]
    study13b_not       = [sym for sym, rel_med, rel_p99 in below_med_above_p99]

    if study13b_warranted:
        lines.append(
            f"**Warranted (robust — below EURUSD at both median and p99):** "
            f"{', '.join(study13b_warranted)}.  \n"
            f"These instruments are genuinely cheaper than EURUSD under both calm and "
            f"adverse execution conditions. Run the execution-study signal on these instruments "
            f"to test whether the cost reduction translates to improved net returns.\n\n"
        )
    if study13b_prov:
        lines.append(
            f"**Provisional (requires live spread validation first):** "
            f"{', '.join(study13b_prov)}.  \n"
            f"Cost looks favourable but spread data is from a fixed-quote demo minimum. "
            f"Validate with live sampling before running Study 13b on these.\n\n"
        )
    if study13b_not:
        lines.append(
            f"**Not warranted (cheaper at median only):** "
            f"{', '.join(study13b_not)}.  \n"
            f"At p99 spread these instruments exceed EURUSD cost. The median advantage "
            f"is conditional on favourable execution conditions — not a sufficient basis "
            f"for Study 13b.\n\n"
        )
    lines.append(
        "**All other instruments in this universe:** cost-to-ATR at median is above EURUSD. "
        "No Study 13b case.\n\n"
        "**Study 13a is complete. Pipeline gate count: 48 (unchanged).**\n"
    )

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.writelines(lines)
    print(f"[findings] Written -> {out_path}")

# ── Snapshot update ───────────────────────────────────────────────────────────

def _update_snapshot(
    offset_info:         dict,
    spread_results:      dict,
    atr_results:         dict,
    commission_results:  dict,
    n_symbols_inventory: int,
    n_full_coverage:     int,
    eurusd_ratio_median: float | None,
) -> None:
    snap = {}
    if os.path.exists(SNAPSHOT_PATH):
        with open(SNAPSHOT_PATH, "r", encoding="utf-8") as fh:
            snap = json.load(fh)

    eurusd_sr = spread_results.get(EURUSD_REFERENCE, {})
    eurusd_sw = {}   # swap results not available here directly
    eurusd_atr = atr_results.get(EURUSD_REFERENCE, {})

    snap["study13a_broker_costs"] = {
        "_last_run":                   datetime.utcnow().strftime("%Y-%m-%d"),
        "_status":                     "measurement_only_no_gates",
        "broker_offset_hours":         offset_info.get("offset_hours"),
        "n_symbols_inventoried":       n_symbols_inventory,
        "n_symbols_full_tick_coverage": n_full_coverage,
        "eurusd_session_weighted_median_spread_pts":
            eurusd_sr.get("session_weighted_median"),
        "eurusd_atr14_h1_median_pts":  eurusd_atr.get("atr14_h1_median_pts"),
        "eurusd_cost_to_atr_h1_median": eurusd_ratio_median,
    }

    with open(SNAPSHOT_PATH, "w", encoding="utf-8") as fh:
        json.dump(snap, fh, indent=2)
    print(f"[snapshot] Updated -> {SNAPSHOT_PATH}")

# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)

    # Validation modes (mutually exclusive; run outside Claude Code in a detached window)
    vgroup = parser.add_mutually_exclusive_group()
    vgroup.add_argument(
        "--validate-rollover", action="store_true",
        help="Sample 22:00–02:00 broker-server time for --days days (4 h/day, 5 rollover obs)",
    )
    vgroup.add_argument(
        "--validate-baseline", action="store_true",
        help="Sample 09:00–11:00 broker-server time for --days days (2 h/day, London baseline)",
    )
    parser.add_argument("--days", type=int, default=5,
                        help="Number of nights to collect in validation modes (default 5)")
    parser.add_argument("--single-night", action="store_true",
                        help="Sample one window and exit (for Scheduled Task triggers). "
                             "Equivalent to --days 1 but exits cleanly after one window "
                             "regardless of run-tag resume state.")
    parser.add_argument("--run-tag", type=str, default=None,
                        help="Stable tag for CSV filename; defaults to mode+date. "
                             "Use the same tag on restart to resume.")
    parser.add_argument("--log-file", type=str, default=None,
                        help="Write all stdout/stderr to this file in addition to the terminal. "
                             "Defaults to live_logs/{run_tag}.log when a run-tag is given. "
                             "Use this instead of shell redirection when invoked from a "
                             "Scheduled Task (which has no shell).")

    # Main audit options
    parser.add_argument("--commission-per-lot", type=float, default=0.0,
                        metavar="AMOUNT", help="Commission per lot if not derivable from deal history")
    parser.add_argument("--probe-commission", action="store_true",
                        help="Place and immediately close minimum-lot demo trades on XAUUSD and "
                             "GER40 (or first available index) to directly measure commission for "
                             "instrument categories absent from deal history. Only use on a demo "
                             "account -- places real orders.")
    parser.add_argument("--check-freshness", action="store_true",
                        help="Detect broker offset, then report the age of the newest tick/M1/H1 "
                             "data for EURUSD, XAUUSD, and the first available index. Exits after "
                             "the freshness report without running the full audit. Use this as a "
                             "canary before running --probe-commission or --validate-baseline.")
    parser.add_argument("--warm-only", action="store_true",
                        help="Run symbol inventory and tick-history warm-up, print the coverage "
                             "table, then exit without running the cost audit. Useful for "
                             "pre-warming cache on newly-enabled symbols.")
    parser.add_argument("--symbols", type=str, default=None,
                        help="Comma-separated symbol subset (default: all visible)")
    parser.add_argument("--tick-days", type=int, default=TICK_SAMPLE_DAYS,
                        help=f"Trading days of tick history to request (default {TICK_SAMPLE_DAYS})")
    parser.add_argument("--dump-deals", action="store_true",
                        help="Print all deals from the last 24 h (grouped by position) and exit. "
                             "Use to verify commission per-side vs per-round-trip.")
    _flag = live_guard.consume_flag()       # --i-understand-this-trades: required only for the order-placing --probe-commission path
    args = parser.parse_args()
    if args.probe_commission and not _flag:
        live_guard.refuse(__file__, f"--probe-commission places market orders; start it with {live_guard.FLAG}")

    # ── Log-file setup (must happen before any output) ───────────────────────
    # Derive default log path from run-tag when --log-file is not given.
    log_path = args.log_file
    if log_path is None and args.run_tag:
        os.makedirs("live_logs", exist_ok=True)
        log_path = os.path.join("live_logs", f"{args.run_tag}.log")
    if log_path:
        os.makedirs(os.path.dirname(log_path) if os.path.dirname(log_path) else ".", exist_ok=True)
        _log_fh = open(log_path, "a", encoding="utf-8", buffering=1)  # line-buffered

        # Plain class — NOT a TextIOWrapper subclass.  Subclassing a C extension
        # without calling super().__init__() leaves the object uninitialized.
        class _Tee:
            def __init__(self, primary, secondary):
                self._p = primary
                self._s = secondary
            def write(self, s):
                self._p.write(s)
                self._s.write(s)
                return len(s)
            def flush(self):
                self._p.flush()
                self._s.flush()
            def __getattr__(self, name):
                return getattr(self._p, name)

        sys.stdout = _Tee(sys.stdout, _log_fh)
        sys.stderr = _Tee(sys.stderr, _log_fh)
        print(f"[log] Writing to {log_path}", flush=True)

    if not _MT5_AVAILABLE:
        print("ERROR: MetaTrader5 package not installed.", file=sys.stderr)
        sys.exit(1)

    if not mt5.initialize():
        print(f"ERROR: mt5.initialize() failed: {mt5.last_error()}", file=sys.stderr)
        sys.exit(1)

    try:
        _run(args)
    finally:
        mt5.shutdown()
        if log_path and hasattr(sys.stdout, "_s"):
            _fh = sys.stdout._s  # save ref before we restore originals
            try:
                sys.stdout.flush()
                sys.stderr.flush()
            except Exception:
                pass
            sys.stdout = sys.__stdout__
            sys.stderr = sys.__stderr__
            try:
                _fh.close()
            except Exception:
                pass


def _validation_symbols(work_syms: list[str]) -> list[str]:
    val = list({EURUSD_REFERENCE, "XAUUSD"} & set(work_syms))
    indices = [s for s in work_syms if any(k in s for k in ("500", "40", "US30", "GER", "NAS"))]
    if indices:
        val.append(indices[0])
    return val or [EURUSD_REFERENCE]


def _run_validation(args, offset_hours: int, work_syms: list[str]) -> dict | None:
    """
    Run --validate-rollover or --validate-baseline and return the comparison dict,
    or None if neither flag was passed.

    Each mode uses _sample_window() which:
      - sleeps until the target broker-server time each day
      - samples for the window duration
      - flushes every FLUSH_EVERY polls
      - reconnects MT5 on IPC errors
      - resumes from the run_tag CSV on restart

    After sampling, compares live medians against copy_ticks_range medians per session.
    """
    val_syms = _validation_symbols(work_syms)

    if args.validate_rollover:
        mode     = "rollover"
        start_h, start_m = 22, 0
        dur_min  = 240   # 22:00–02:00 = 4 h
        label    = "Rollover"
    elif args.validate_baseline:
        mode     = "baseline"
        start_h, start_m = 9, 0
        dur_min  = 120   # 09:00–11:00 = 2 h
        label    = "Baseline/London"
    else:
        return None

    n_nights = 1 if args.single_night else args.days
    run_tag = args.run_tag or f"{mode}_{datetime.utcnow().strftime('%Y%m%d')}"
    print(f"[validate] Mode={mode} tag={run_tag} symbols={val_syms} "
          f"nights={n_nights}{'  (--single-night)' if args.single_night else ''}", flush=True)

    live_df = _sample_window(
        symbols=val_syms,
        window_label=label,
        start_h=start_h,
        start_m=start_m,
        duration_min=dur_min,
        n_days=n_nights,
        interval_s=LIVE_SAMPLE_INTERVAL_S,
        run_tag=run_tag,
        offset_hours=offset_hours,
    )

    # Per-day row counts
    print("\n[validate] Per-day collection summary:", flush=True)
    if not live_df.empty:
        live_df["date"] = pd.to_datetime(live_df["time_utc"]).dt.date
        for sym in val_syms:
            sub = live_df[live_df["symbol"] == sym]
            day_counts = sub.groupby("date").size()
            print(f"  {sym}: {dict(day_counts)}", flush=True)

    # Comparison against tick history
    to_dt   = datetime.utcnow()
    from_dt = to_dt - timedelta(days=args.days * 2)
    validation_result: dict = {}
    for sym in val_syms:
        hist_df = _fetch_ticks(sym, from_dt, to_dt, offset_hours)
        info = mt5.symbol_info(sym)
        if info and not hist_df.empty:
            hist_df = _add_spread_column(hist_df, float(info.point))
        sym_live = live_df[live_df["symbol"] == sym].copy() if "symbol" in live_df.columns else live_df
        validation_result[sym] = _compare_tick_sources(hist_df, sym_live, sym, offset_hours)

    val_path = os.path.join(CACHE_DIR, f"tick_validation_{run_tag}.json")
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(val_path, "w") as fh:
        json.dump(validation_result, fh, indent=2, default=str)
    print(f"[validate] Comparison saved -> {val_path}", flush=True)

    # Print the table immediately so the user can read it from the log
    _print_validation_table(validation_result, live_df, offset_hours, n_nights, mode)
    return validation_result


def _print_validation_table(
    validation_result: dict,
    live_df: pd.DataFrame,
    offset_hours: int,
    n_days: int,
    mode: str = "",
) -> None:
    """Print the per-bucket comparison table to stdout (captured in log file)."""
    # Identify sessions that are only partially covered by the sampling window.
    # These MUST NOT be used as session-level medians in FINDINGS.
    WINDOW_PARTIAL: dict[str, set[str]] = {
        "rollover": {"Thin", "Asian"},   # 22:00–02:00 clips Thin tail + Asian head
        "baseline": {"London"},          # 09:00–11:00 is a subset of 08:00–12:59
    }
    partial_sessions = WINDOW_PARTIAL.get(mode, set())

    print("\n" + "="*70, flush=True)
    print("TICK HISTORY VALIDATION — LIVE vs HISTORICAL COMPARISON", flush=True)
    print(f"Rollover bucket = 23:30–00:29 server time (UTC{offset_hours:+d})", flush=True)
    if partial_sessions:
        print(f"NOTE: {', '.join(sorted(partial_sessions))} are WINDOW-PARTIAL "
              f"(sampled only within {mode} validation window) — "
              "do not treat as session medians.", flush=True)
    print("="*70, flush=True)

    for sym, comp in validation_result.items():
        print(f"\n  {sym}", flush=True)
        print(f"  {'Session':<12} {'Coverage':<16} {'Live med':>10} {'Hist med':>10} {'%diff':>8} {'Trust':>20}", flush=True)
        print(f"  {'-'*80}", flush=True)
        for sess in ["Rollover", "Asian", "London", "Overlap", "NY", "Thin"]:
            vals = comp.get(sess, {})
            lm   = f"{vals['live_median']:.2f}" if vals.get("live_median") is not None else "N/A"
            hm   = f"{vals['historical_median']:.2f}" if vals.get("historical_median") is not None else "N/A"
            pd_  = f"{vals['pct_diff']*100:.0f}%" if vals.get("pct_diff") is not None else "N/A"
            trust = "YES" if (vals.get("pct_diff") or 1.0) <= 0.10 else "NO — use live sample"
            coverage = "WINDOW-PARTIAL" if sess in partial_sessions else "full"
            print(f"  {sess:<12} {coverage:<16} {lm:>10} {hm:>10} {pd_:>8} {trust:>20}", flush=True)

    # Per-day breakdown for rollover if live data available
    if not live_df.empty and "time_utc" in live_df.columns:
        live_df = live_df.copy()
        live_df["time_utc"] = pd.to_datetime(live_df["time_utc"])
        server_dt = live_df["time_utc"] + pd.Timedelta(hours=offset_hours)
        live_df["session"] = [_assign_session(int(d.hour), int(d.minute)) for d in server_dt]
        live_df["server_date"] = server_dt.dt.date
        rollover = live_df[live_df["session"] == "Rollover"]
        if not rollover.empty:
            print(f"\n  Rollover per-day breakdown:", flush=True)
            print(f"  {'Date':<12} {'N rows':>8} {'Median':>10} {'p95':>10} {'Max':>10}", flush=True)
            for sym in validation_result:
                sub = rollover[rollover["symbol"] == sym]
                for date, grp in sub.groupby("server_date"):
                    sp = grp["spread_points"].dropna()
                    if len(sp):
                        print(
                            f"  {str(date):<12} {len(sp):>8} "
                            f"{np.median(sp):>10.2f} "
                            f"{np.percentile(sp, 95):>10.2f} "
                            f"{sp.max():>10.2f}",
                            flush=True,
                        )
    print("="*70 + "\n", flush=True)


def _run(args) -> None:
    # ── 1. Offset detection ──────────────────────────────────────────────────
    print("[offset] Detecting broker GMT offset...", flush=True)
    offset_info = _detect_broker_offset()
    offset_hours = offset_info["offset_hours"]
    print(f"[offset] UTC{offset_hours:+d}  (staleness {offset_info['tick_staleness_min']:.1f} min)", flush=True)
    if offset_info["agreement"] == "method2-unavailable":
        print(
            "[offset] NOTE: method2_status=" + offset_info["method2_status"],
            flush=True,
        )

    # ── 1a. Archive freshness check (early exit if requested) ─────────────────
    if args.check_freshness:
        print("\n[freshness] --check-freshness requested. Checking archive ages ...", flush=True)
        inv_tmp = _symbol_inventory()
        available = {row["name"] for row in inv_tmp}
        freshness_syms = [s for s in [EURUSD_REFERENCE, "XAUUSD"] if s in available]
        index_candidates = ["GER40", "SPX500", "NDX100", "US500", "NAS100"]
        for idx in index_candidates:
            if idx in available:
                freshness_syms.append(idx)
                break
        _check_archive_freshness(freshness_syms, offset_hours)
        print("\n[freshness] Done. Exiting (--check-freshness exit).", flush=True)
        return

    # ── 1b. Deal dump (early exit if requested) ──────────────────────────────
    if args.dump_deals:
        print("\n[dump-deals] --dump-deals requested. Pulling last 24 h of deal history ...",
              flush=True)
        _dump_deals(offset_hours, hours_back=24)
        print("\n[dump-deals] Done. Exiting (--dump-deals exit).", flush=True)
        return

    # ── 2. Symbol inventory ──────────────────────────────────────────────────
    print("[inventory] Fetching symbol list...", flush=True)
    inventory = _symbol_inventory()
    print(f"[inventory] {len(inventory)} visible tradeable symbols", flush=True)

    if args.symbols:
        work_syms = [s.strip() for s in args.symbols.split(",")]
    else:
        work_syms = [row["name"] for row in inventory]
    if EURUSD_REFERENCE in work_syms:
        work_syms = [EURUSD_REFERENCE] + [s for s in work_syms if s != EURUSD_REFERENCE]

    # ── 3. Validation modes (exit after; do not proceed to main audit) ────────
    if args.validate_rollover or args.validate_baseline:
        _run_validation(args, offset_hours, work_syms)
        return

    validation_result: dict | None = None

    # ── 3a. Commission survey ─────────────────────────────────────────────────
    # Runs before tick fetch so the commission model is known per category.
    # Commissions vary by instrument type on most brokers (FX ECN vs spread-only
    # indices/metals); using the FX rate for non-FX instruments would overstate
    # their cost and destroy the ranking.
    probe_syms: list[str] | None = None
    if args.probe_commission:
        available = {row["name"] for row in inventory}
        if args.symbols:
            # --symbols was explicit: probe exactly those symbols, nothing else.
            # A function that places market orders must only trade what was named.
            probe_syms = [s for s in work_syms if s in available]
        else:
            # No explicit --symbols: fall back to the default candidate list.
            probe_candidates = ["XAUUSD", "GER40", "SPX500", "NDX100"]
            probe_syms = [s for s in probe_candidates if s in available]
        print(
            f"[commission] --probe-commission: will trade {probe_syms} "
            f"({'explicit --symbols' if args.symbols else 'default candidates'})",
            flush=True,
        )
    if args.probe_commission:
        live_guard.startup_guard(mt5, __file__)      # account type + server first; non-demo needs the stacking audit
    sym_commission, cat_commission = _survey_commission_model(offset_hours, probe_syms)

    if args.probe_commission:
        print(
            "[commission] --probe-commission: survey complete. "
            "Exiting without running full audit (use without --probe-commission for the audit).",
            flush=True,
        )
        return

    # ── 3b. Tick history warming ──────────────────────────────────────────────
    # MT5 downloads history asynchronously for newly enabled symbols.
    # Verify coverage; exclude symbols that do not meet the minimum threshold.
    # Symbols with < MIN_TICKS_FOR_RANKING ticks or < MIN_DAYS_FOR_RANKING
    # trading days produce meaningless session medians (sentinel-as-value risk).
    to_dt   = datetime.utcnow()
    from_dt = to_dt - timedelta(days=args.tick_days * 1.5)

    warm_syms, cold_syms, _warm_coverage = _warm_symbol_history(work_syms, from_dt, to_dt, offset_hours)
    if not warm_syms:
        print("[audit] ERROR: no symbols have sufficient tick history. Exiting.", flush=True)
        sys.exit(3)
    # Keep EURUSD first as the calibration anchor
    if EURUSD_REFERENCE in warm_syms:
        warm_syms = [EURUSD_REFERENCE] + [s for s in warm_syms if s != EURUSD_REFERENCE]

    if args.warm_only:
        print(
            f"\n[warm-only] Coverage check complete. "
            f"{len(warm_syms)} warm, {len(cold_syms)} cold. "
            "Exiting (--warm-only exit).",
            flush=True,
        )
        return

    # ── 4. Tick fetch and spread stats ───────────────────────────────────────
    spread_results: dict = {}
    n_full_coverage = 0

    for sym in warm_syms:
        print(f"[spread] {sym}...")
        info = mt5.symbol_info(sym)
        if info is None:
            print(f"  [WARN] symbol_info returned None for {sym}, skipping")
            continue
        df = _fetch_ticks(sym, from_dt, to_dt, offset_hours)
        if df.empty:
            print(f"  [WARN] No tick data for {sym}")
            continue
        df = _add_spread_column(df, float(info.point))
        cov = _coverage_days(df)
        sr  = _compute_spread_stats(df, offset_hours)
        spread_results[sym] = sr
        if cov["n_trading_days"] >= MIN_DAYS_PER_BUCKET:
            n_full_coverage += 1

    # ── 5. ATR history ───────────────────────────────────────────────────────
    atr_results: dict = {}
    for sym in warm_syms:
        print(f"[atr] {sym}...")
        atr_results[sym] = _load_atr_history(sym, offset_hours)

    # ── 6. Commission ─────────────────────────────────────────────────────────
    commission_results: dict = {}
    for sym in warm_syms:
        commission_results[sym] = _get_commission(
            sym, args.commission_per_lot, sym_commission, cat_commission
        )

    # ── 6b. CRYPTO commission arithmetic verification ────────────────────────────
    crypto_contract_specs: dict | None = None
    _crypto_verify_syms = [s for s in warm_syms if s in ("BTCUSD", "ETHUSD")]
    if _crypto_verify_syms:
        crypto_contract_specs = {}
        for _cs in _crypto_verify_syms:
            _ci = mt5.symbol_info(_cs)
            if _ci:
                _comm = commission_results.get(_cs, {}).get("commission_per_lot", 31.0)
                _tv  = float(_ci.trade_tick_value)
                _tsz = float(_ci.trade_tick_size)
                _pt  = float(_ci.point)
                _comm_pts = _comm * _tsz / (_tv * _pt) if (_tv > 0 and _pt > 0) else None
                _atr_med = atr_results.get(_cs, {}).get("atr14_h1_median_pts")
                crypto_contract_specs[_cs] = {
                    "contract_size":   float(_ci.trade_contract_size),
                    "tick_value":      _tv,
                    "tick_size":       _tsz,
                    "point":           _pt,
                    "commission_per_lot": _comm,
                    "comm_pts_calc":   _comm_pts,
                    "atr_median":      _atr_med,
                }
                print(
                    f"[verify-crypto] {_cs}: contract_size={_ci.trade_contract_size}, "
                    f"tick_value={_tv}, tick_size={_tsz}, point={_pt}",
                    flush=True,
                )
                print(
                    f"[verify-crypto] {_cs}: comm_pts = ${_comm:.2f} * {_tsz} / ({_tv} * {_pt}) "
                    f"= {_comm_pts:.1f} pts  (ATR14 med: {_atr_med:.1f} pts)",
                    flush=True,
                )
                if _comm_pts and _atr_med and _comm_pts > _atr_med:
                    print(
                        f"[verify-crypto] ⚠ {_cs}: commission ({_comm_pts:.0f} pts) "
                        f"EXCEEDS ATR14 median ({_atr_med:.0f} pts)",
                        flush=True,
                    )

    # ── 7. EURUSD reference ratio ─────────────────────────────────────────────
    eurusd_ratio_median:        float | None = None
    eurusd_ratio_median_active: float | None = None
    eurusd_bars_per_day:        float | None = None

    eu_sr  = spread_results.get(EURUSD_REFERENCE, {})
    eu_atr = atr_results.get(EURUSD_REFERENCE, {})
    eu_cr  = commission_results.get(EURUSD_REFERENCE, {})
    eu_wm  = eu_sr.get("session_weighted_median")
    eu_atr_med        = eu_atr.get("atr14_h1_median_pts")
    eu_atr_med_active = eu_atr.get("atr14_h1_median_pts_active")
    eurusd_bars_per_day = eu_atr.get("bars_per_day_mean")
    eu_comm = eu_cr.get("commission_per_lot", 0.0)
    eu_info = mt5.symbol_info(EURUSD_REFERENCE)
    eu_comm_pts = 0.0
    if eu_info and eu_comm > 0:
        eu_tick_val = float(eu_info.trade_tick_value)
        eu_tick_sz  = float(eu_info.trade_tick_size)
        eu_pt       = float(eu_info.point)
        if eu_tick_val > 0 and eu_pt > 0:
            eu_comm_pts = eu_comm * eu_tick_sz / (eu_tick_val * eu_pt)
    if eu_wm and eu_atr_med and eu_atr_med > 0:
        eu_rt = eu_wm + eu_comm_pts  # commission already per-RT; no factor of 2
        eurusd_ratio_median = eu_rt / eu_atr_med
    if eu_wm and eu_atr_med_active and eu_atr_med_active > 0:
        eu_rt = eu_wm + eu_comm_pts
        eurusd_ratio_median_active = eu_rt / eu_atr_med_active

    eurusd_ratio_p99_active: float | None = None
    eu_overall = eu_sr.get("overall") or {}
    eu_spread_p99 = eu_overall.get("p99") or 0.0
    eu_rt_p99 = eu_spread_p99 + eu_comm_pts
    if eu_atr_med_active and eu_atr_med_active > 0:
        eurusd_ratio_p99_active = eu_rt_p99 / eu_atr_med_active

    print(
        f"[eurusd-ref] 24h ratio={_fmt(eurusd_ratio_median, 4)}  "
        f"active-session ratio={_fmt(eurusd_ratio_median_active, 4)}  "
        f"bars/day={_fmt(eurusd_bars_per_day, 1)}",
        flush=True,
    )

    # ── 8. Swap markup ─────────────────────────────────────────────────────────
    print("[swap] Fetching interbank rates from FRED...")
    g10_syms = [s for s in warm_syms if s in G10_FRED_SERIES]
    interbank_rates: dict = {}
    fetched_series: dict[str, float | None] = {}
    for sym in g10_syms:
        s_base, s_quote = G10_FRED_SERIES[sym]
        for sid in (s_base, s_quote):
            if sid not in fetched_series:
                fetched_series[sid] = _fetch_fred_rate(sid)
        interbank_rates[sym] = (fetched_series[s_base], fetched_series[s_quote])

    swap_results: dict = {}
    for sym in warm_syms:
        info = mt5.symbol_info(sym)
        swap_results[sym] = _compute_swap_markup(sym, info, interbank_rates)

    # ── 9. Write FINDINGS ─────────────────────────────────────────────────────
    _write_findings(
        offset_info=offset_info,
        inventory=inventory,
        spread_results=spread_results,
        atr_results=atr_results,
        commission_results=commission_results,
        swap_results=swap_results,
        validation_result=validation_result,
        eurusd_ratio_median=eurusd_ratio_median,
        eurusd_ratio_median_active=eurusd_ratio_median_active,
        eurusd_ratio_p99_active=eurusd_ratio_p99_active,
        eurusd_bars_per_day=eurusd_bars_per_day,
        crypto_contract_specs=crypto_contract_specs,
        out_path=FINDINGS_PATH,
        excluded_symbols=cold_syms if cold_syms else None,
    )

    # ── 10. Update snapshot ───────────────────────────────────────────────────
    _update_snapshot(
        offset_info=offset_info,
        spread_results=spread_results,
        atr_results=atr_results,
        commission_results=commission_results,
        n_symbols_inventory=len(inventory),
        n_full_coverage=n_full_coverage,
        eurusd_ratio_median=eurusd_ratio_median,
    )

    print(f"\n[done] Audit complete. FINDINGS -> {FINDINGS_PATH}")


if __name__ == "__main__":
    main()
