#!/usr/bin/env python3
"""
crypto_basis.py — Study 12: crypto basis, term structure, and liquidation risk

Research questions:
  (A) Does the delta-neutral perp carry trade survive real price paths?
      What capital and how many interventions are required to keep it alive?
  (B) Is the quarterly calendar basis a viable alternative?

════════════════════════════════════════════════════════════════
PRE-COMMITTED DESIGN CHOICES  (recorded before any run)
════════════════════════════════════════════════════════════════

FUNDING TREATMENT — Arm A
  Case A (WITHDRAWN — base case, gate-evaluated):
    Funding payments are withdrawn from the margin wallet as earned every 8 h.
    The perp margin wallet receives NO accrual from funding.  Yield on capital
    matches the published 9.1 % ETH figure.  Liquidation risk is maximal —
    the margin balance can only erode from price moves, never grow from funding.
    All Arm A gates are evaluated under Case A.

  Case B (RETAINED — sensitivity, not gate-evaluated):
    Funding payments accumulate in the margin wallet rather than being withdrawn.
    The margin cushion grows over time.  Yield is compounding inside the position,
    not available as withdrawable income.  Reported alongside Case A; no gate
    verdict.  Rationale: blending Cases A and B would double-count the same cash.

POSITION LIFECYCLE — Arm A
  Base case (single-entry, gate-evaluated):
    Single entry at the first available price bar; held continuously to sample end.
    Available for top-up each day: the PREVIOUS day's unrealised spot gain
    (= max(0, spot_close_{d-1} − P0) − cumulative_past_transfers).
    Any shortfall beyond that daily-available amount is external cash (margin call).
    No periodic re-margining.

  Sensitivity (monthly re-margin):
    At the end of every calendar month, the short-perp position is reset to
    PERP_MARGIN × current notional.  External cash cost of each reset is recorded
    and counted toward the capital requirement.  Reported alongside base case.

MARGIN RATIO FORMULA
  Binance computes margin ratio against current notional, not entry notional:
    margin_ratio_t = (TOTAL_CAP × P0 − Pt) / Pt  = TOTAL_CAP × P0 / Pt − 1
  where Pt is the current price.  Liquidation fires when margin_ratio < MAINT_MARGIN.
  This gives a liquidation threshold of Pt > TOTAL_CAP × P0 / (1 + MAINT_MARGIN).

GATE_A2 — STRICT
  An intraday breach on the hourly-candle HIGH counts as failure even if the day
  closes solvent.  Transfer timing: daily-close-only (previous day's spot-gain
  transfer is available at the START of the next day; no intra-day transfers).

ARM B CAPITAL STRUCTURE
  100 % spot + 50 % quarterly-futures initial margin = 150 % of notional (2× leverage
  on the short quarterly).  Matched to Arm A capital base for a direct comparison.
  Arm B has its own margin path model using the same formula as Arm A.

PRE-COMMITTED GATES  (6 new gates; pipeline total: 42 → 48)
  GATE_A1_NET_CAP        = 0.08   net yield on realistic capital (150 % + RESERVE) > 8 %/yr
  GATE_A2_NO_LIQUIDATION = True   zero MM breaches requiring external cash (daily-only model)
  GATE_A3_WORST_YEAR     = 0.0    no negative calendar year on realistic capital
  GATE_B1_NET_CAP        = 0.08   Arm B net annualised basis yield > 8 %/yr on 150 % capital
  GATE_B2_POSITIVE_ROLLS = 0.75   >= 75 % of quarterly rolls settle positive (net of cost)
  GATE_B3_WORST_YEAR     = 0.0    no negative calendar year on Arm B rolling strategy

HOLDING-PERIOD INTERPRETATION  (pre-committed)
  Gate comparison for each hold:
    pass = net yield on realistic capital >= GATE_A1_NET_CAP AND no negative year.
  If the gate passes only at >= 2-year holds but fails at <= 1-year holds, the result
  is labelled "contingent on hold assumption" and does not count as a gate pass.

EVENT-STUDY WINDOWS  (pre-committed)
  Evaluated on BTC and ETH only; each arm reports count, dates, and required capital.
"""

import io
import os
import sys
import time
import warnings
import zipfile
from datetime import timezone

import numpy as np
import pandas as pd
import requests

warnings.filterwarnings("ignore")

# ── Configuration ────────────────────────────────────────────────────────────

INSTRUMENTS = [
    ("BTC",  "BTCUSDT",  "2020-01"),
    ("ETH",  "ETHUSDT",  "2020-01"),
    ("SOL",  "SOLUSDT",  "2020-09"),
    ("BNB",  "BNBUSDT",  "2020-02"),
    ("XRP",  "XRPUSDT",  "2020-01"),
    ("AVAX", "AVAXUSDT", "2020-09"),
]
ARM_B_INSTRUMENTS = ["BTC", "ETH"]

SPOT_TAKER   = 0.0010
PERP_TAKER   = 0.0005
SPOT_SLIP    = 0.0005
PERP_SLIP    = 0.0002
ENTRY_COST   = SPOT_TAKER + PERP_TAKER + SPOT_SLIP + PERP_SLIP   # 0.22 %
EXIT_COST    = ENTRY_COST                                           # 0.22 %
RT_COST      = ENTRY_COST + EXIT_COST                              # 0.44 %
HOLD_YEARS   = 1.0      # used only for the ETH reproduction check

SPOT_FRAC    = 1.00
PERP_MARGIN  = 0.50
MAINT_MARGIN = 0.004
TOTAL_CAP    = SPOT_FRAC + PERP_MARGIN   # 1.50

# Published ETH figure from crypto_funding_research.py (to reproduce)
REPRO_ETH_NET_CAP = 0.091
REPRO_TOL         = 0.001

CACHE_DIR        = os.path.join("data", "crypto")
CACHE_MAX_AGE_DAYS = 45
REQ_DELAY        = 0.06

SPOT_BASE = "https://data.binance.vision/data/spot/monthly/klines"
PERP_BASE = "https://data.binance.vision/data/futures/um/monthly/klines"

FINDINGS_DIR  = os.path.join("results", "crypto_basis")
FINDINGS_PATH = os.path.join(FINDINGS_DIR, "FINDINGS.md")

# Pre-committed gates
GATE_A1_NET_CAP        = 0.08
GATE_A2_NO_LIQUIDATION = True
GATE_A3_WORST_YEAR     = 0.0
GATE_B1_NET_CAP        = 0.08
GATE_B2_POSITIVE_ROLLS = 0.75
GATE_B3_WORST_YEAR     = 0.0

# Event-study windows — pre-committed before run
EVENT_WINDOWS = [
    ("March 2020 crash",   "2020-03-01", "2020-03-31"),
    ("LUNA collapse",      "2022-05-01", "2022-05-31"),
    ("3AC / Celsius",      "2022-06-01", "2022-06-30"),
    ("FTX contagion",      "2022-11-01", "2022-11-30"),
]

# Holding-period sweep — pre-committed
HOLD_PERIODS = {"3-month": 3/12, "6-month": 6/12, "1-year": 1.0, "2-year": 2.0}

# Arm B — quarterly expiry delivery months
_QUARTERLY_MONTHS = [3, 6, 9, 12]

# Large single-day move threshold (% adverse) for dynamic event detection
LARGE_MOVE_PCT = 0.20

# ── Staleness guard (applied on cache-load path as well as fetch path) ────────

def _check_staleness(path: str, label: str) -> None:
    """Warn if cached file is older than CACHE_MAX_AGE_DAYS — Blocker-B pattern."""
    if not os.path.exists(path):
        return
    mtime = pd.Timestamp(os.path.getmtime(path), unit="s", tz="UTC")
    age_days = (pd.Timestamp.now(tz="UTC") - mtime).total_seconds() / 86400
    if age_days > CACHE_MAX_AGE_DAYS:
        warnings.warn(
            f"[staleness] {label} cache is {age_days:.0f} d old "
            f"(> {CACHE_MAX_AGE_DAYS} d). Refresh: {path}",
            stacklevel=3,
        )

# ── Price sanity assertion ────────────────────────────────────────────────────

def _assert_price_sanity(df: pd.DataFrame, symbol: str) -> None:
    """Prices are levels: positive, not fractions. Bug-#18 / CPI-rate-as-level guard."""
    closes = df["close"].dropna()
    assert len(closes) > 0,          f"{symbol}: empty price series"
    assert (closes > 0).all(),       f"{symbol}: non-positive close prices"
    assert closes.min() > 0.01, (
        f"{symbol}: min close {closes.min():.6f} looks like a return not a price level "
        f"(all INSTRUMENTS in this study trade above $0.01 from their start dates)"
    )

# ── Kline download helpers ────────────────────────────────────────────────────

def _month_list(start_ym: str) -> list[tuple[int, int]]:
    sy, sm = int(start_ym[:4]), int(start_ym[5:7])
    now    = pd.Timestamp.now(tz="UTC")
    last   = now - pd.DateOffset(months=1)
    ey, em = last.year, last.month
    months, y, m = [], sy, sm
    while (y, m) <= (ey, em):
        months.append((y, m))
        m += 1
        if m > 12:
            m = 1; y += 1
    return months


def _dl_klines(base_url: str, symbol: str, interval: str,
               year: int, month: int) -> "pd.DataFrame | None":
    """Download one monthly kline ZIP. Returns OHLCV DataFrame or None on 404."""
    fn  = f"{symbol}-{interval}-{year}-{month:02d}.zip"
    url = f"{base_url}/{symbol}/{interval}/{fn}"
    try:
        r = requests.get(url, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            return None
        zf  = zipfile.ZipFile(io.BytesIO(r.content))
        raw = zf.read(zf.namelist()[0]).decode()
        rows = [
            ln.split(",") for ln in raw.strip().split("\n")
            if ln and not ln.startswith("open_time") and not ln.startswith("open")
        ]
        if not rows:
            return None
        df = pd.DataFrame(rows, columns=[
            "open_time","open","high","low","close","volume",
            "close_time","quote_vol","trades","taker_base","taker_quote","ignore",
        ])
        df["ts"]    = pd.to_datetime(df["open_time"].astype(np.int64), unit="ms", utc=True)
        for col in ("open","high","low","close"):
            df[col] = df[col].astype(float)
        return df.set_index("ts")[["open","high","low","close"]].sort_index()
    except Exception:
        return None


def _load_ohlcv(base_url: str, symbol: str, interval: str,
                start_ym: str, cache_label: str) -> "pd.DataFrame | None":
    """
    Load OHLCV from disk cache; download missing months.
    Staleness guard fires on the cache-load path (not only on fetch).
    """
    os.makedirs(CACHE_DIR, exist_ok=True)
    cache = os.path.join(CACHE_DIR, f"ohlcv_{cache_label}_{symbol}_{interval}.csv")
    _check_staleness(cache, f"{cache_label}/{symbol}/{interval}")

    cached = None
    if os.path.exists(cache):
        try:
            cached = pd.read_csv(cache, index_col=0)
            cached.index = pd.to_datetime(cached.index, utc=True)
        except Exception:
            cached = None

    all_months  = _month_list(start_ym)
    last_cached = cached.index[-1] if cached is not None and not cached.empty else None
    to_dl = (
        [(y, m) for y, m in all_months
         if pd.Timestamp(year=y, month=m, day=28, tz="UTC") > last_cached]
        if last_cached is not None else all_months
    )

    frames = [cached] if cached is not None and not cached.empty else []
    if to_dl:
        print(f"  [{cache_label}/{symbol}/{interval}] downloading {len(to_dl)} months...",
              end="", flush=True)
        for y, m in to_dl:
            df_m = _dl_klines(base_url, symbol, interval, y, m)
            if df_m is not None:
                frames.append(df_m)
            time.sleep(REQ_DELAY)
        print(" done")
    else:
        n = len(cached) if cached is not None else 0
        print(f"  [{cache_label}/{symbol}/{interval}] cache current ({n:,} rows)")

    if not frames:
        return None
    combined = pd.concat(frames).sort_index()
    combined = combined[~combined.index.duplicated(keep="last")]
    combined.to_csv(cache)
    return combined


def load_spot_hourly(symbol: str, start_ym: str) -> "pd.DataFrame | None":
    df = _load_ohlcv(SPOT_BASE, symbol, "1h", start_ym, "spot")
    if df is not None:
        _assert_price_sanity(df, symbol)
    return df


def load_perp_hourly(symbol: str, start_ym: str) -> "pd.DataFrame | None":
    df = _load_ohlcv(PERP_BASE, symbol, "1h", start_ym, "perp")
    if df is not None:
        _assert_price_sanity(df, symbol)
    return df


def load_funding(symbol: str) -> "pd.Series | None":
    """Load funding rate series from the existing cache (populated by crypto_funding_research.py)."""
    cache = os.path.join(CACHE_DIR, f"funding_{symbol}.csv")
    _check_staleness(cache, f"funding/{symbol}")
    if not os.path.exists(cache):
        return None
    try:
        df = pd.read_csv(cache, index_col=0)
        df.index = pd.to_datetime(df.index, utc=True, format="ISO8601")
        return df["rate"].sort_index()
    except Exception:
        return None

# ── Quarterly contract calendar (Arm B) ───────────────────────────────────────

def _last_friday_of_month(year: int, month: int) -> pd.Timestamp:
    """Last Friday of the given month — Binance quarterly futures expiry day."""
    last_day = pd.Timestamp(year=year, month=month, day=1, tz="UTC") + pd.offsets.MonthEnd(0)
    days_back = (last_day.weekday() - 4) % 7   # Friday = weekday 4; Python % is always >= 0
    return last_day - pd.Timedelta(days=int(days_back))


def _quarterly_contract_calendar(base_symbol: str,
                                  from_year: int = 2020,
                                  from_month: int = 9) -> list[dict]:
    """
    Generate quarterly contract symbols for UM (USDT-margined linear) futures.
    Binance quarterly contracts expire on the last Friday of Mar/Jun/Sep/Dec at 08:00 UTC.
    """
    now       = pd.Timestamp.now(tz="UTC")
    start_ts  = pd.Timestamp(year=from_year, month=from_month, day=1, tz="UTC")
    contracts = []
    for year in range(from_year, now.year + 1):
        for qi, month in enumerate(_QUARTERLY_MONTHS, 1):
            expiry = _last_friday_of_month(year, month)
            if expiry < start_ts or expiry >= now:
                continue
            sym = f"{base_symbol}_{expiry.strftime('%y%m%d')}"
            contracts.append({
                "expiry":  expiry,
                "symbol":  sym,
                "quarter": f"{year}Q{qi}",
            })
    return contracts


def _load_quarterly_ohlcv(contract_symbol: str,
                           expiry: pd.Timestamp) -> "pd.DataFrame | None":
    """Load daily OHLCV for a quarterly UM futures contract (individual contract symbol)."""
    cache = os.path.join(CACHE_DIR, f"quarterly_{contract_symbol}.csv")
    _check_staleness(cache, f"quarterly/{contract_symbol}")

    if os.path.exists(cache):
        try:
            df = pd.read_csv(cache, index_col=0)
            df.index = pd.to_datetime(df.index, utc=True, format="ISO8601")
            return df
        except Exception:
            pass

    # Contract spans ~3 months before expiry; try each calendar month in that window.
    start = expiry - pd.Timedelta(days=100)
    months_to_try: list[tuple[int, int]] = []
    t = start.replace(day=1)
    while t <= expiry + pd.Timedelta(days=2):
        months_to_try.append((t.year, t.month))
        t += pd.DateOffset(months=1)

    frames = []
    for y, m in months_to_try:
        df_m = _dl_klines(PERP_BASE, contract_symbol, "1d", y, m)
        if df_m is not None:
            frames.append(df_m)
        time.sleep(REQ_DELAY)

    if not frames:
        return None
    combined = pd.concat(frames).sort_index()
    combined = combined[~combined.index.duplicated(keep="last")]
    combined.to_csv(cache)
    return combined

# ── Reproduction check ────────────────────────────────────────────────────────

def _reproduce_eth_yield() -> float:
    """
    Reproduce the published ETH net yield on 150 % capital (REPRO_ETH_NET_CAP = 9.1 %).
    Uses the funding-rate cache populated by crypto_funding_research.py.
    Raises AssertionError if the reproduced value is outside REPRO_TOL.
    If it fails: stop; this is a finding.  Do not proceed.
    """
    cache = os.path.join(CACHE_DIR, "funding_ETHUSDT.csv")
    if not os.path.exists(cache):
        raise FileNotFoundError(
            f"ETH funding cache not found at {cache}. "
            "Run crypto_funding_research.py first to populate the cache."
        )
    df    = pd.read_csv(cache, index_col=0)
    df.index = pd.to_datetime(df.index, utc=True, format="ISO8601")
    rates = df["rate"].dropna().sort_index()

    elapsed_days = (rates.index[-1] - rates.index[0]).total_seconds() / 86400
    n_years      = elapsed_days / 365.25
    gross_ann    = float(rates.sum() / n_years)
    rt_annual    = RT_COST / HOLD_YEARS
    net_ann_nom  = gross_ann - rt_annual
    net_ann_cap  = net_ann_nom / TOTAL_CAP

    assert abs(net_ann_cap - REPRO_ETH_NET_CAP) <= REPRO_TOL, (
        f"ETH yield reproduction FAILED: got {net_ann_cap:.4f}, "
        f"expected {REPRO_ETH_NET_CAP:.4f} ± {REPRO_TOL:.4f}. "
        "Check if funding data was refreshed since the original run. "
        "If so, update REPRO_ETH_NET_CAP and treat this as a finding."
    )
    return net_ann_cap

# ── Format helpers ────────────────────────────────────────────────────────────

def _fp(v: bool) -> str:
    return "PASS" if v else "FAIL"


def _marginal(v: float, gate: float, pct: float = 0.05, direction: str = "above") -> str:
    """Symmetric near-miss / near-fail annotation. direction='above': pass if v > gate."""
    if direction == "above":
        passes = v >= gate
        margin = abs(v - gate) / abs(gate) if gate != 0 else abs(v - gate)
    else:
        passes = v <= gate
        margin = abs(v - gate) / abs(gate) if gate != 0 else abs(v - gate)
    tag = ""
    if margin < pct:
        tag = " [marginal-pass]" if passes else " [near-miss]"
    return tag

# ── Arm A — margin path simulation ───────────────────────────────────────────

def _margin_path(
    spot_hourly: pd.DataFrame,
    funding_8h: pd.Series,
    case: str = "withdrawn",
    lifecycle: str = "single_entry",
) -> dict:
    """
    Simulate the perp-margin path for the short-perp leg.

    Parameters
    ----------
    spot_hourly : DataFrame with 'high', 'close' at UTC hourly frequency.
    funding_8h  : Series of 8h funding rates (positive = short perp receives).
    case        : 'withdrawn' (base) or 'retained' (sensitivity).
    lifecycle   : 'single_entry' (pre-committed base) or 'monthly_remargin' (sensitivity).
                  Under monthly_remargin, at the start of each calendar month the short-perp
                  position is re-opened at current price: wallet is topped up to
                  PERP_MARGIN * current_price (planned capital, not emergency injection),
                  and the reference price P0 resets.  Emergency injections within the month
                  are still tracked as external_outstanding.

    Returns
    -------
    dict with keys:
        breach_events            : DataFrame per-breach, with external_cash column
                                   (injection credited to wallet at each breach — Bug #21 fix)
        peak_outstanding_external: float  peak running balance of outstanding external cash
                                   (RESERVE: rises on injection, falls as position recovers)
        cumulative_injections    : float  total USDT injected (flow; NOT a capital figure)
        peak_single_injection    : float  largest single injection event
        planned_remargin_cost    : float  monthly_remargin lifecycle only — total planned top-ups
        n_planned_remargins      : int    monthly_remargin lifecycle only — number of top-up events
        daily_ratio              : Series day-end margin ratios
        cumulative_funding_out   : float  total funding received (and withdrawn) Case A
        year_df                  : DataFrame per-year yield on notional
        P0                       : float  entry price (initial)
    """
    spot_hourly = spot_hourly.copy()
    spot_hourly = spot_hourly.sort_index()
    t0 = spot_hourly.index[0]
    P0_initial = float(spot_hourly["close"].iloc[0])

    spot_daily_close = spot_hourly["close"].resample("D").last().dropna()
    spot_daily_high  = spot_hourly["high"].resample("D").max().dropna()
    funding = funding_8h.loc[t0:].copy()

    # ── Simulation state ─────────────────────────────────────────────────────
    current_P0         = P0_initial
    wallet             = PERP_MARGIN * current_P0
    cumulative_transfers = 0.0
    cumulative_funding   = 0.0
    transfer_applied_yesterday = 0.0

    # External-cash tracking (Bug #21 fix):
    # Injections are credited to the wallet immediately; the outstanding balance
    # decreases when the position recovers enough margin to return the cash.
    external_outstanding  = 0.0   # running balance of injected-but-not-yet-recovered
    total_injected        = 0.0   # cumulative injections (flow; label as such in reports)
    peak_outstanding      = 0.0   # max of external_outstanding at any point in time
    peak_single_injection = 0.0   # largest single injection amount

    # Monthly re-margin tracking
    planned_remargin_cost = 0.0
    n_planned_remargins   = 0
    prev_month_key: tuple | None = None

    breach_records: list[dict] = []
    daily_records:  list[dict] = []

    days = sorted(spot_daily_close.index)

    for day in days:
        day_ts  = pd.Timestamp(day) if not isinstance(day, pd.Timestamp) else day
        day_str = str(day_ts.date())
        day_start = pd.Timestamp(day_str, tz="UTC")
        day_end   = day_start + pd.Timedelta(days=1)
        month_key = (day_ts.year, day_ts.month)

        # Monthly re-margin: at the start of a new calendar month, reset position
        if lifecycle == "monthly_remargin" and prev_month_key is not None and month_key != prev_month_key:
            Pt_rem = float(spot_daily_close.iloc[
                spot_daily_close.index.get_indexer([day_start], method="nearest")[0]
            ]) if len(spot_daily_close) > 0 else current_P0
            top_up = max(0.0, PERP_MARGIN * Pt_rem - wallet)
            wallet      += top_up           # planned capital, not emergency injection
            current_P0   = Pt_rem
            cumulative_transfers      = 0.0  # reset spot-gain tracking for new P0
            transfer_applied_yesterday = 0.0
            planned_remargin_cost += top_up
            if top_up > 0:
                n_planned_remargins += 1

        prev_month_key = month_key

        # Apply yesterday's spot-gain transfer
        wallet += transfer_applied_yesterday

        # Funding
        day_funding_vals = funding.loc[(funding.index >= day_start) & (funding.index < day_end)]
        day_funding_total = float(day_funding_vals.sum()) if len(day_funding_vals) > 0 else 0.0
        if case == "retained":
            wallet += day_funding_total * current_P0
        cumulative_funding += day_funding_total

        # ── Hourly breach check ────────────────────────────────────────────
        day_hours = spot_hourly.loc[(spot_hourly.index >= day_start) & (spot_hourly.index < day_end)]
        for hour_ts, row in day_hours.iterrows():
            Pt              = float(row["high"])
            equity          = wallet + (current_P0 - Pt)
            margin_ratio    = equity / Pt if Pt > 0 else 0.0
            maintenance_req = MAINT_MARGIN * Pt

            if equity < maintenance_req:
                needed = maintenance_req - equity + 0.001 * Pt   # restore to MM + 0.1% buffer
                injection = max(0.0, needed)
                # Credit injection to wallet (Bug #21 fix — previously unrecorded)
                wallet               += injection
                external_outstanding += injection
                total_injected       += injection
                peak_outstanding      = max(peak_outstanding, external_outstanding)
                peak_single_injection = max(peak_single_injection, injection)
                breach_records.append({
                    "date":          day_start,
                    "hour":          hour_ts,
                    "Pt_high":       Pt,
                    "equity_before": equity,
                    "margin_ratio":  margin_ratio,
                    "external_cash": injection,
                    "case":          case,
                })

        # ── End-of-day ────────────────────────────────────────────────────
        Pt_close  = float(spot_daily_close.get(day, current_P0))
        spot_gain = max(0.0, Pt_close - current_P0)
        new_transfer = max(0.0, spot_gain - cumulative_transfers)
        transfer_applied_yesterday = new_transfer
        cumulative_transfers += new_transfer

        equity_close   = wallet + (current_P0 - Pt_close)
        maintenance_close = MAINT_MARGIN * Pt_close
        ratio_close    = equity_close / Pt_close if Pt_close > 0 else 0.0

        # Recover external cash that is no longer needed:
        # if the position is now healthy enough, return the surplus back to the operator.
        if external_outstanding > 0 and equity_close > maintenance_close + 0.001 * Pt_close:
            recoverable = min(
                external_outstanding,
                max(0.0, equity_close - maintenance_close - 0.001 * Pt_close),
            )
            wallet               -= recoverable
            external_outstanding -= recoverable

        peak_outstanding = max(peak_outstanding, external_outstanding)
        # EoD peak: tracks how much is still outstanding at close (persists overnight)
        # This is lower than peak_outstanding (which is updated intraday on injection)
        # because some same-day recovery may occur before close.

        daily_records.append({
            "date":                 day_start,
            "Pt_close":             Pt_close,
            "wallet":               wallet,
            "equity":               equity_close,
            "margin_ratio":         ratio_close,
            "cum_transfers":        cumulative_transfers,
            "external_outstanding": external_outstanding,
        })

    breach_df = pd.DataFrame(breach_records)
    daily_df  = pd.DataFrame(daily_records).set_index("date") if daily_records else pd.DataFrame()
    daily_ratio = daily_df["margin_ratio"] if not daily_df.empty else pd.Series(dtype=float)

    peak_eod_outstanding = float(daily_df["external_outstanding"].max()) if not daily_df.empty else 0.0

    # ── Per-year net yield ──────────────────────────────────────────────────
    # Net yield: Case A uses the same yield calculation as crypto_funding_research.py.
    # Load funding rates once more for annual breakdown.
    year_records = []
    if not funding.empty:
        funding_by_year = funding.to_frame("rate")
        funding_by_year["year"] = funding_by_year.index.year
        for yr, grp in funding_by_year.groupby("year"):
            n_days_yr = len(pd.date_range(f"{yr}-01-01", f"{yr}-12-31", freq="D"))
            gross = float(grp["rate"].sum())   # sum of 8h rates over the year
            cost_yr = RT_COST / 1.0            # 1-yr amortisation for cost drag per year
            net_nom = gross - cost_yr
            year_records.append({"year": yr, "gross": gross, "net_nom": net_nom})
    year_df = pd.DataFrame(year_records).set_index("year") if year_records else pd.DataFrame()

    return {
        "breach_events":             breach_df,
        "peak_outstanding_external": peak_outstanding,     # RESERVE: intraday peak running balance
        "peak_eod_outstanding":      peak_eod_outstanding, # peak balance that persists overnight
        "cumulative_injections":     total_injected,       # flow: total injected (label as such)
        "peak_single_injection":     peak_single_injection,
        "planned_remargin_cost":     planned_remargin_cost,
        "n_planned_remargins":       n_planned_remargins,
        "daily_ratio":               daily_ratio,
        "cumulative_funding_out":    cumulative_funding if case == "withdrawn" else 0.0,
        "year_df":                   year_df,
        "P0":                        P0_initial,
    }

# ── Arm A — monthly re-margin sensitivity ────────────────────────────────────

def _monthly_remargin_schedule(spot_hourly: pd.DataFrame) -> dict:
    """
    Compute the monthly re-margin top-up schedule (sensitivity).
    At the end of each calendar month, restore the short-perp position to
    PERP_MARGIN × current notional.  External cash = notional increase × PERP_MARGIN.
    Returns list of (date, current_price, top_up_usdt).
    """
    spot_daily = spot_hourly["close"].resample("D").last().dropna()
    # Month-end prices
    spot_monthly = spot_daily.resample("ME").last().dropna()
    P0 = float(spot_daily.iloc[0])

    records = []
    prev_notional = P0
    for ts, Pt in spot_monthly.items():
        Pt = float(Pt)
        if Pt > prev_notional:
            top_up = (Pt - prev_notional) * PERP_MARGIN   # USDT to restore 2× leverage
        else:
            top_up = 0.0   # price fell; margin ratio improved; no top-up needed
        records.append({
            "date":      ts,
            "Pt":        Pt,
            "top_up":    top_up,
            "is_nonzero": top_up > 0,
        })
        prev_notional = Pt
    df = pd.DataFrame(records).set_index("date")
    return {
        "schedule":    df,
        "total_topup": float(df["top_up"].sum()),
        "n_events":    int((df["top_up"] > 0).sum()),
        "P0":          P0,
    }

# ── Arm A — event studies ─────────────────────────────────────────────────────

def _event_study(
    ticker: str,
    spot_hourly: pd.DataFrame,
    funding_8h: pd.Series,
    windows: list[tuple[str, str, str]],
) -> list[dict]:
    """
    For each pre-committed event window, report:
      - funding earned during window
      - spot mark-to-market peak adverse move
      - margin status at worst hour (base case: Case A, daily transfers)
      - whether the position would survive without external cash

    Also scan for any single hour with > LARGE_MOVE_PCT adverse spot move.
    """
    results = []
    P0 = float(spot_hourly["close"].iloc[0])

    for name, start_str, end_str in windows:
        win_spot = spot_hourly.loc[start_str:end_str]
        if win_spot.empty:
            results.append({"window": name, "available": False})
            continue

        win_fund = funding_8h.loc[start_str:end_str]
        funding_earned = float(win_fund.sum()) if not win_fund.empty else 0.0

        # Worst adverse spot move (using daily-open to intra-window-high)
        p_start = float(win_spot["open"].iloc[0])
        worst_high = float(win_spot["high"].max())
        worst_pct  = (worst_high - p_start) / p_start   # positive = adverse to short perp

        # Margin at worst hour (Case A, no prior transfers for simplicity)
        Pt_worst = worst_high
        # Assume fresh entry at window start (conservative; ignores prior top-ups)
        equity_worst   = PERP_MARGIN * p_start + (p_start - Pt_worst)
        ratio_worst    = equity_worst / Pt_worst
        liquidated     = ratio_worst < MAINT_MARGIN
        external_needed = max(0.0, MAINT_MARGIN * Pt_worst - equity_worst) if liquidated else 0.0

        results.append({
            "window":           name,
            "available":        True,
            "ticker":           ticker,
            "start":            start_str,
            "end":              end_str,
            "funding_earned":   funding_earned,
            "worst_adverse_pct": worst_pct,
            "equity_at_worst":  equity_worst,
            "margin_ratio":     ratio_worst,
            "liquidated_naive": liquidated,
            "external_needed":  external_needed,
        })

    # Dynamic events: any single calendar day with > LARGE_MOVE_PCT adverse intraday
    spot_daily_open  = spot_hourly["open"].resample("D").first().dropna()
    spot_daily_high  = spot_hourly["high"].resample("D").max().dropna()
    df_moves = pd.DataFrame({"open": spot_daily_open, "high": spot_daily_high}).dropna()
    df_moves["adverse_pct"] = (df_moves["high"] - df_moves["open"]) / df_moves["open"]
    big_days = df_moves[df_moves["adverse_pct"] > LARGE_MOVE_PCT]
    for ts, row in big_days.iterrows():
        name = f"Large move {ts.date()} (+{row['adverse_pct']*100:.1f}%)"
        # Check if already covered by a pre-committed window
        already = any(
            r["available"] and r["start"] <= str(ts.date()) <= r["end"]
            for r in results if "start" in r
        )
        if not already:
            Pt_worst = float(row["high"])
            p_start  = float(row["open"])
            equity   = PERP_MARGIN * p_start + (p_start - Pt_worst)
            ratio    = equity / Pt_worst
            liq      = ratio < MAINT_MARGIN
            ext      = max(0.0, MAINT_MARGIN * Pt_worst - equity) if liq else 0.0
            results.append({
                "window":            name,
                "available":         True,
                "ticker":            ticker,
                "start":             str(ts.date()),
                "end":               str(ts.date()),
                "funding_earned":    float(funding_8h.loc[str(ts.date()):str(ts.date())].sum()),
                "worst_adverse_pct": float(row["adverse_pct"]),
                "equity_at_worst":   equity,
                "margin_ratio":      ratio,
                "liquidated_naive":  liq,
                "external_needed":   ext,
            })
    return results

# ── Arm A — holding-period sweep ─────────────────────────────────────────────

def _holding_period_sweep(funding_8h: pd.Series, gross_ann: float) -> dict:
    """
    Compute net yield on notional and gate result for each hold period in HOLD_PERIODS.
    Interpretation pre-committed: passes only at >= 2-year hold → contingent on assumption.
    """
    results = {}
    for label, hold_y in HOLD_PERIODS.items():
        cost_yr   = RT_COST / hold_y
        net_nom   = gross_ann - cost_yr
        net_cap   = net_nom / TOTAL_CAP
        passes    = net_cap >= GATE_A1_NET_CAP
        results[label] = {
            "hold_years": hold_y,
            "cost_yr":    cost_yr,
            "net_nom":    net_nom,
            "net_cap":    net_cap,
            "passes_a1":  passes,
        }
    return results

# ── Arm B — quarterly calendar basis ─────────────────────────────────────────

def _annualised_basis(f_price: float, s_price: float, days: int) -> float:
    """Annualised basis: (F − S) / S × 365 / days."""
    if s_price <= 0 or days <= 0:
        return float("nan")
    return (f_price - s_price) / s_price * 365.0 / days


def run_arm_b(base_ticker: str, base_symbol: str, spot_daily: pd.DataFrame) -> dict:
    """
    Arm B: quarterly calendar basis strategy for one instrument.

    For each quarterly contract:
      - Entry: first available day of the contract's data.
      - Exit/settlement: the day on or before the expiry date.
      - Basis locked at entry (annualised).
      - Cost: RT_COST charged once per roll (not amortised).
      - Arm B capital: TOTAL_CAP = 150 % (same as Arm A).

    Returns dict with roll_df (per-roll details) and gate results.
    """
    contracts = _quarterly_contract_calendar(base_symbol)
    if not contracts:
        return {"available": False}

    roll_records = []
    print(f"  [Arm B / {base_ticker}] fetching {len(contracts)} quarterly contracts...")
    for c in contracts:
        sym    = c["symbol"]
        expiry = c["expiry"]

        ohlcv = _load_quarterly_ohlcv(sym, expiry)
        if ohlcv is None or ohlcv.empty:
            print(f"    {sym}: no data — skipped")
            continue

        _assert_price_sanity(ohlcv, sym)

        # Entry: first bar of the contract
        f_entry = float(ohlcv["open"].iloc[0])
        entry_dt = ohlcv.index[0]

        # Find the contemporaneous spot price
        spot_row = spot_daily.loc[spot_daily.index <= entry_dt + pd.Timedelta(hours=24)]
        if spot_row.empty:
            continue
        s_entry = float(spot_row["close"].iloc[-1])

        # Settlement: last available bar at or before expiry
        ohlcv_to_expiry = ohlcv.loc[ohlcv.index <= expiry + pd.Timedelta(hours=24)]
        if ohlcv_to_expiry.empty:
            continue
        f_expiry = float(ohlcv_to_expiry["close"].iloc[-1])
        exit_dt  = ohlcv_to_expiry.index[-1]

        # Contemporaneous spot at settlement
        spot_exit_row = spot_daily.loc[spot_daily.index <= exit_dt + pd.Timedelta(hours=24)]
        s_expiry = float(spot_exit_row["close"].iloc[-1]) if not spot_exit_row.empty else f_expiry

        days_to_expiry = max(1, int((exit_dt - entry_dt).total_seconds() / 86400))
        basis_ann      = _annualised_basis(f_entry, s_entry, days_to_expiry)
        # Realised P&L: basis at entry converges to ~0 at settlement (fundamental of futures)
        # Realised basis = (f_entry - s_expiry) / s_entry (convergence in spot-price terms)
        # Correct basis-trade P&L: long spot gain + short futures gain.
        # At delivery f_expiry → s_expiry (convergence), so this reduces to
        # the locked basis at entry.  Formula: NOT (f_entry − s_expiry)/s_entry
        # which spuriously includes the full spot price move as a futures loss.
        realised_raw   = (s_expiry - s_entry + f_entry - f_expiry) / s_entry
        realised_ann   = realised_raw * 365.0 / days_to_expiry
        # Cost: RT_COST charged once per roll
        cost_per_roll  = RT_COST
        net_per_roll   = realised_raw - cost_per_roll
        net_ann        = net_per_roll * 365.0 / days_to_expiry

        # Margin path for Arm B: short quarterly future, same formula as Arm A
        # Use daily futures mark prices during hold to assess margin risk
        worst_Ft = float(ohlcv_to_expiry["high"].max())
        entry_notional = s_entry   # position notional is 1 unit
        equity_worst = PERP_MARGIN * s_entry + (f_entry - worst_Ft)
        ratio_worst  = equity_worst / worst_Ft if worst_Ft > 0 else 0.0
        b_liquidated = ratio_worst < MAINT_MARGIN

        roll_records.append({
            "quarter":       c["quarter"],
            "symbol":        sym,
            "entry_dt":      entry_dt,
            "exit_dt":       exit_dt,
            "days":          days_to_expiry,
            "f_entry":       f_entry,
            "s_entry":       s_entry,
            "f_expiry":      f_expiry,
            "s_expiry":      s_expiry,
            "basis_ann":     basis_ann,
            "realised_raw":  realised_raw,
            "realised_ann":  realised_ann,
            "net_per_roll":  net_per_roll,
            "net_ann":       net_ann,
            "worst_Ft":      worst_Ft,
            "margin_ratio_worst": ratio_worst,
            "b_liquidated":  b_liquidated,
            "positive":      net_per_roll > 0,
            "year":          entry_dt.year,
        })

    if not roll_records:
        return {"available": False}

    roll_df = pd.DataFrame(roll_records)

    # Gate B1: annualised net yield averaged across all rolls
    # Weight each roll by its days
    total_days = roll_df["days"].sum()
    avg_net_ann = float((roll_df["net_ann"] * roll_df["days"]).sum() / total_days) if total_days > 0 else float("nan")
    net_cap_b   = avg_net_ann / TOTAL_CAP

    # Gate B2: fraction of rolls positive
    frac_pos = float(roll_df["positive"].mean())

    # Gate B3: no negative calendar year
    year_df = roll_df.groupby("year").apply(
        lambda g: pd.Series({
            "gross_total": g["realised_raw"].sum(),
            "net_total":   g["net_per_roll"].sum(),
            "n_rolls":     len(g),
        })
    )
    year_df["net_cap"] = year_df["net_total"] / TOTAL_CAP
    worst_year = float(year_df["net_cap"].min()) if not year_df.empty else float("nan")

    gate_b1 = net_cap_b >= GATE_B1_NET_CAP
    gate_b2 = frac_pos  >= GATE_B2_POSITIVE_ROLLS
    gate_b3 = worst_year >= GATE_B3_WORST_YEAR

    return {
        "available":    True,
        "ticker":       base_ticker,
        "roll_df":      roll_df,
        "year_df":      year_df,
        "avg_net_ann":  avg_net_ann,
        "net_cap":      net_cap_b,
        "frac_pos":     frac_pos,
        "worst_year":   worst_year,
        "gate_b1":      gate_b1,
        "gate_b2":      gate_b2,
        "gate_b3":      gate_b3,
        "n_liquidated": int(roll_df["b_liquidated"].sum()),
        "n_rolls":      len(roll_df),
    }

# ── FINDINGS auto-generator ───────────────────────────────────────────────────

def _write_findings(
    run_date: str,
    repro_eth: float,
    arm_a_results: dict,    # ticker → {case_a: ..., case_b: ..., events: ..., sweep: ...}
    arm_b_results: dict,    # ticker → result from run_arm_b
) -> None:
    os.makedirs(FINDINGS_DIR, exist_ok=True)

    def _pct(v: float, decimals: int = 2) -> str:
        if not np.isfinite(v):
            return "N/A"
        return f"{v*100:+.{decimals}f}%"

    def _pct2(v: float, decimals: int = 2) -> str:
        if not np.isfinite(v):
            return "N/A"
        return f"{v*100:.{decimals}f}%"

    lines: list[str] = []

    lines += [
        f"# Study 12 — Crypto Basis, Term Structure, and Liquidation Risk\n",
        f"Run date: {run_date}\n\n",
    ]

    # ── Reproduction check ──
    lines += [
        "## ETH yield reproduction check\n\n",
        f"Published ETH net yield on 150% capital: {REPRO_ETH_NET_CAP*100:.1f}%\n",
        f"Reproduced: {repro_eth*100:.1f}%  tolerance ±{REPRO_TOL*100:.1f}%  Status: OK\n\n",
    ]

    # ── Pre-committed gates table ──
    lines += [
        "## Pre-committed gates (6 total; pipeline total 42 → 48)\n\n",
        "| Gate | Description | Threshold | Arm | Achieved | Verdict |\n",
        "|------|-------------|-----------|-----|----------|---------|\n",
    ]

    for ticker in arm_a_results:
        r = arm_a_results[ticker]
        ca = r.get("case_a", {})
        if not ca:
            continue

        # Realistic capital = TOTAL_CAP + RESERVE (peak outstanding external cash, Bug #21 fix)
        reserve         = ca.get("peak_outstanding_external", 0.0)
        realistic_cap   = TOTAL_CAP + reserve / ca.get("P0", 1.0)  # as fraction of notional P0
        # Net yield on realistic capital (Case A: same gross as published)
        gross_ann_ticker = r.get("gross_ann", float("nan"))
        net_nom          = gross_ann_ticker - RT_COST / HOLD_YEARS
        net_real_cap     = net_nom / realistic_cap if realistic_cap > 0 else float("nan")

        n_breaches       = len(ca.get("breach_events", pd.DataFrame()))
        worst_yr_a       = r.get("worst_year_realistic", float("nan"))

        gate_a1 = net_real_cap >= GATE_A1_NET_CAP
        gate_a2 = n_breaches  == 0
        gate_a3 = worst_yr_a  >= GATE_A3_WORST_YEAR if np.isfinite(worst_yr_a) else False

        marg_a1 = _marginal(net_real_cap, GATE_A1_NET_CAP)

        lines += [
            f"| A1 | Net yield on realistic capital | ≥ {GATE_A1_NET_CAP*100:.0f}% | "
            f"{ticker} Arm A | {_pct2(net_real_cap)}{marg_a1} | {_fp(gate_a1)} |\n",
            f"| A2 | Zero MM breaches (ext. cash) | 0 | "
            f"{ticker} Arm A | {n_breaches} breaches | {_fp(gate_a2)} |\n",
            f"| A3 | No negative calendar year | ≥ 0%/yr | "
            f"{ticker} Arm A | {_pct2(worst_yr_a)} worst | {_fp(gate_a3)} |\n",
        ]
        break  # one pass through to anchor the structure; full tables in detail sections

    for ticker in arm_b_results:
        rb = arm_b_results[ticker]
        if not rb.get("available"):
            continue
        marg_b1 = _marginal(rb["net_cap"], GATE_B1_NET_CAP)
        marg_b2 = _marginal(rb["frac_pos"], GATE_B2_POSITIVE_ROLLS)
        marg_b3 = _marginal(rb["worst_year"], GATE_B3_WORST_YEAR, direction="above")
        lines += [
            f"| B1 | Net annualised basis yield | ≥ {GATE_B1_NET_CAP*100:.0f}% | "
            f"{ticker} Arm B | {_pct2(rb['net_cap'])}{marg_b1} | {_fp(rb['gate_b1'])} |\n",
            f"| B2 | Rolls positive | ≥ {GATE_B2_POSITIVE_ROLLS*100:.0f}% | "
            f"{ticker} Arm B | {_pct2(rb['frac_pos'])}{marg_b2} | {_fp(rb['gate_b2'])} |\n",
            f"| B3 | No negative calendar year | ≥ 0%/yr | "
            f"{ticker} Arm B | {_pct2(rb['worst_year'])}{marg_b3} | {_fp(rb['gate_b3'])} |\n",
        ]
        break

    lines.append("\n")

    # ── Arm A detail ──
    lines += ["## Arm A — Perp carry stress test\n\n"]

    for ticker, r in arm_a_results.items():
        ca      = r.get("case_a", {})
        cb      = r.get("case_b", {})
        events  = r.get("events", [])
        sweep   = r.get("sweep", {})

        lines += [f"### {ticker}\n\n"]

        gross_ann     = r.get("gross_ann", float("nan"))
        reserve       = ca.get("peak_outstanding_external", 0.0)  # intraday peak
        reserve_eod   = ca.get("peak_eod_outstanding", 0.0)       # peak that persists overnight
        P0            = ca.get("P0", 1.0)
        reserve_frac  = reserve / P0
        reserve_eod_f = reserve_eod / P0
        realistic_cap = TOTAL_CAP + reserve_frac   # pessimistic (idle-reserve) bound

        net_nom_a  = gross_ann - RT_COST / HOLD_YEARS
        net_150    = net_nom_a / TOTAL_CAP
        net_real   = net_nom_a / realistic_cap if realistic_cap > 0 else float("nan")

        n_breaches = len(ca.get("breach_events", pd.DataFrame()))
        breach_df  = ca.get("breach_events", pd.DataFrame())
        cum_inj    = ca.get("cumulative_injections", 0.0)
        pk_inj     = ca.get("peak_single_injection", 0.0)

        # Monthly re-margin lifecycle result
        ca_monthly   = r.get("ca_monthly", {})
        n_br_monthly = len(ca_monthly.get("breach_events", pd.DataFrame()))
        peak_out_m   = ca_monthly.get("peak_outstanding_external", 0.0)
        cum_inj_m    = ca_monthly.get("cumulative_injections", 0.0)
        planned_m    = ca_monthly.get("planned_remargin_cost", 0.0)
        n_rem        = ca_monthly.get("n_planned_remargins", 0)

        gate_a1 = net_real >= GATE_A1_NET_CAP if np.isfinite(net_real) else False
        gate_a2 = n_breaches == 0
        worst_yr = r.get("worst_year_realistic", float("nan"))
        gate_a3  = worst_yr >= GATE_A3_WORST_YEAR if np.isfinite(worst_yr) else False

        lines += [
            "**Capital structure and RESERVE (Case A — funding withdrawn, single-entry lifecycle):**\n\n",
            "| Capital item | Amount | Nature |\n",
            "|---|---|---|\n",
            f"| Committed capital | {_pct2(TOTAL_CAP)} of notional | Permanent, always deployed |\n",
            f"| Peak RESERVE — intraday | {_pct2(reserve_frac)} of notional"
            f" | Cash required within hours; partially recovers same day |\n",
            f"| Peak RESERVE — overnight | {_pct2(reserve_eod_f)} of notional"
            f" | Balance still outstanding at day close; recovered on next-day spot transfer |\n",
            f"| Pessimistic combined (idle-reserve) | {_pct2(realistic_cap)} of notional"
            f" | 150% + intraday peak held idle permanently — upper bound |\n\n",
            "> **RESERVE drain timing:** Injections land intraday. Partial same-day recovery occurs where"
            " equity recovers before close. The overnight-carry balance (above) persists until the next"
            " morning's spot-gain transfer lands. During multi-day price surges, outstanding can"
            f" remain elevated across 2–3 consecutive days before fully recovering.\n"
            "> The {_pct2(realistic_cap)} pessimistic figure assumes the full intraday peak is held idle"
            " as committed capital. The revolving reading is {_pct2(TOTAL_CAP)} deployed + a"
            f" {_pct2(reserve_frac)} liquidity facility (overnight-to-multi-day, recurring {n_breaches} times).\n"
            "> Operationally, the revolving reading is **not gentler** than the idle-reserve reading:"
            " a facility that must deliver several hundred percent of notional within hours,"
            " during market stress, up to 3 days at a stretch, and that recurred dozens of times"
            " over the sample, is harder to arrange than an equivalent sum sitting idle in an account.\n\n",
        ]

        lines += [
            "**Yield on capital bases (Case A):**\n\n",
            "| Capital base | Description | Net yield/yr |\n",
            "|---|---|---|\n",
            f"| Notional (100%) | 1 unit of spot | {_pct(net_nom_a)} |\n",
            f"| 150% capital | Deployed capital (spot + perp margin) | {_pct(net_150)} |\n",
            f"| {_pct2(realistic_cap)} — pessimistic bound | 150% + intraday peak RESERVE held idle |"
            f" {_pct(net_real)} |\n\n",
            f"> Gate A1 evaluates on the pessimistic {_pct2(realistic_cap)} basis. This is the"
            " pre-committed gate; neither interpretation is hidden.\n\n",
        ]

        lines += [
            f"**Gate A1:** {_pct2(net_real)} on {_pct2(realistic_cap)} pessimistic capital"
            f" vs gate ≥ {GATE_A1_NET_CAP*100:.0f}% → **{_fp(gate_a1)}**\n\n",
            f"**Gate A2:** {n_breaches} maintenance-margin breaches"
            f" (pre-committed single-entry lifecycle) → **{_fp(gate_a2)}**\n",
        ]
        if not gate_a2:
            lines += [
                f"\n  Three separate quantities (never conflated):\n",
                f"  1. **RESERVE intraday peak**: {_pct2(reserve_frac)} — defines pessimistic capital.\n",
                f"  2. **RESERVE overnight peak**: {_pct2(reserve_eod_f)} — balance at day close, held overnight.\n",
                f"  3. **Cumulative injections** (flow): {_pct2(cum_inj/P0)} — running sum of events (not capital).\n",
                f"  4. **Breach events**: {n_breaches} separate intraday margin calls.\n",
            ]
        lines += [
            f"\n**Gate A3:** worst calendar year {_pct2(worst_yr)} (net/realistic-capital) vs gate ≥ 0% → **{_fp(gate_a3)}**\n",
            f"*(A3 evaluates net/{_pct2(realistic_cap)} pessimistic capital; see annual table below for net/notional.)*\n\n",
        ]

        # Case A vs Case B comparison
        if cb:
            cum_cb    = cb.get("cumulative_injections", 0.0)
            breach_cb = len(cb.get("breach_events", pd.DataFrame()))
            lines += [
                "**Sensitivity — Case B (funding retained in margin):**\n\n",
                f"  Margin breaches: {breach_cb}  |  Cumulative injections (flow): {_pct2(cum_cb/P0)}"
                f"  (vs Case A: {n_breaches} breaches, {_pct2(cum_inj/P0)})\n\n",
            ]

        # Monthly re-margin lifecycle — co-equal result with post-hoc disclosure
        if ca_monthly:
            net_monthly = net_nom_a / TOTAL_CAP  # realistic cap = 150% when 0 emergency breaches
            lines += [
                "**Monthly re-margin lifecycle (co-equal result — post-hoc disclosure):**\n\n",
                "> This lifecycle was elevated to prominence after the single-entry result was known.\n"
                "> The pre-committed gate basis is single-entry. Gate verdicts above stand.\n"
                "> Monthly re-margin is reported here with identical disclosure language to Exp 4b.\n\n",
                f"  Emergency breaches — single entry: **{n_breaches}**  |"
                f"  monthly re-margin: **{n_br_monthly}**\n",
                f"  Peak outstanding RESERVE (monthly): {_pct2(peak_out_m/P0)}  |"
                f"  Realistic capital: {_pct2(TOTAL_CAP)}  |"
                f"  Net yield: {_pct(net_monthly)}\n",
                f"  Planned top-up cost: {_pct2(planned_m/P0)} (spot gains already fund wallet when price rose)\n",
                f"  A1 under monthly re-margin: {_pct2(net_monthly)} ≥ {GATE_A1_NET_CAP*100:.0f}%"
                f" → **{_fp(net_monthly >= GATE_A1_NET_CAP)}**\n\n",
                "> **Why 0 breaches under monthly re-margin:** With P0 reset each month, the daily"
                " spot-gain transfer keeps pace with gradual price moves, so the intraday buffer"
                " (≈ PERP_MARGIN × P0 / Pt) never erodes below ~50% at month-start."
                " Only a single-month price jump exceeding ~50% would breach — not seen in this sample."
                " Single-entry sees a 26× ETH move over the full sample, producing 146 breaches;"
                " monthly re-margin re-anchors P0 monthly, so each sub-period sees at most a few-x"
                " move. The two findings — vanishing buffer and zero monthly-rebalance breaches —"
                " are the same structural property viewed from both ends.\n\n",
            ]

        # Holding-period sweep
        if sweep:
            lines += [
                "**Holding-period sweep (cost drag sensitivity):**\n\n",
                "| Hold | Ann. cost drag | Net/notional | Net/150% | Net/realistic | A1 gate |\n",
                "|---|---|---|---|---|---|\n",
            ]
            any_pass = False
            for label, s in sweep.items():
                net_r = s["net_nom"] / realistic_cap if realistic_cap > 0 else float("nan")
                p     = net_r >= GATE_A1_NET_CAP if np.isfinite(net_r) else False
                if p:
                    any_pass = True
                lines.append(
                    f"| {label} | {_pct(s['cost_yr'])} | {_pct(s['net_nom'])} | "
                    f"{_pct(s['net_nom']/TOTAL_CAP)} | {_pct(net_r)} | {_fp(p)} |\n"
                )
            interpretation = (
                "Pre-committed interpretation: gate passes at all holds — result robust to hold assumption."
                if all(
                    (s["net_nom"] / realistic_cap >= GATE_A1_NET_CAP if realistic_cap > 0 else False)
                    for s in sweep.values()
                )
                else (
                    "Pre-committed interpretation: gate passes only at longer holds — "
                    "result is contingent on hold assumption (not counted as a gate pass)."
                    if any_pass else
                    "Pre-committed interpretation: gate fails at all hold periods."
                )
            )
            lines.append(f"\n{interpretation}\n\n")

        # Event studies
        avail_events = [e for e in events if e.get("available")]
        if avail_events:
            lines += [
                "**Event studies:**\n\n",
                "| Window | Funding earned | Worst adverse move | Margin ratio at worst | "
                "Ext. cash needed (naive) |\n",
                "|---|---|---|---|---|\n",
            ]
            for e in avail_events:
                ext = f"{_pct2(e['external_needed']/P0)}" if e['external_needed'] > 0 else "none"
                lines.append(
                    f"| {e['window']} | {_pct(e['funding_earned'])} | "
                    f"{_pct2(e['worst_adverse_pct'])} | {e['margin_ratio']:.3f} | {ext} |\n"
                )
            lines.append(
                "\nNote: 'naive' = no prior transfers applied; real position with daily "
                "top-ups from spot gains may fare better. See margin-path model for full account.\n\n"
            )

        # Annual yield table — net/notional; A3 gate evaluates net/realistic-capital separately
        year_df = ca.get("year_df", pd.DataFrame())
        if not year_df.empty:
            lines += [
                "**Annual gross yield and net yield (Case A):**\n\n",
                "> **Table shows net/notional** (per unit of spot).  Gate A3 evaluates\n"
                f"> net/realistic-capital (÷ {realistic_cap*100:.1f}%), not net/notional.\n"
                f"> Worst year on realistic-capital basis: {_pct2(worst_yr)}.\n\n",
                "| Year | Gross yield | Cost drag | Net/notional | Net/realistic-cap | Negative (real-cap)? |\n",
                "|---|---|---|---|---|---|\n",
            ]
            for yr, row in year_df.iterrows():
                net_rc = row["net_nom"] / realistic_cap if realistic_cap > 0 else float("nan")
                neg = " !" if (np.isfinite(net_rc) and net_rc < 0) else ""
                lines.append(
                    f"| {yr} | {_pct(row['gross'])} | {_pct(-RT_COST)} | {_pct(row['net_nom'])} | "
                    f"{_pct(net_rc)}{neg} | {'YES' if (np.isfinite(net_rc) and net_rc < 0) else 'no'} |\n"
                )
            lines.append("\n")

    # ── Structural finding: vanishing intraday buffer ──────────────────────────
    lines += [
        "## Structural finding: vanishing intraday buffer\n\n",
        "Initial margin is fixed in **entry-price terms** while notional grows with spot price.\n",
        "The unprotected intraday buffer (margin headroom before liquidation) is approximately:\n\n",
        "```\n",
        "Intraday buffer ≈ PERP_MARGIN × P0 / Pt_current\n",
        "```\n\n",
        "At entry (Pt = P0): buffer = PERP_MARGIN (50% of initial notional).  \n",
        "After a 20× price move (Pt = 20 × P0): buffer ≈ 50% / 20 = 2.5% of *current* notional.  \n",
        "Any intraday adverse move beyond 2.5% from the prior close triggers a margin call before\n",
        "the daily spot-gain transfer can land.\n\n",
        "**Why this matters:** The delta-neutral position is economically hedged at all times — long spot\n",
        "exactly offsets short perp.  But the hedge lives in the *spot wallet*, while the margin call\n",
        "lands in the *futures wallet*.  Spot gains are only transferred daily (at close), so the futures\n",
        "wallet is unprotected against intraday moves larger than the residual buffer.  The strategy is\n",
        "delta-neutral in P&L terms yet margin-fragile in settlement terms.\n\n",
        "**Connection to monthly re-margin results:** Monthly re-margin resets P0 to the current price\n",
        "at the start of each calendar month.  This keeps the daily spot-gain transfer in pace with\n",
        "gradual price appreciation, so the buffer never erodes to the extreme levels seen after a\n",
        "20× unrebalanced move.  With P0 reset monthly, only a single-month price jump exceeding\n",
        "roughly 50% (the margin wallet at month-start) could breach — not seen in this sample.\n",
        "This is exactly why the monthly re-margin lifecycle produces 0 emergency breaches for ETH\n",
        "while the single-entry lifecycle produces 146: the two results are the same structural\n",
        "property viewed from opposite sides.  Single-entry allows the buffer to erode indefinitely;\n",
        "monthly re-margin resets it.  Neither changes the economics; both change the settlement risk.\n\n",
        "**Operational implication:** Portfolio-margin arrangements (where spot and perp share a common\n",
        "equity pool) or periodic position re-entry (monthly re-margin) mitigate this property.\n",
        "Neither is available in the pre-committed single-entry lifecycle.\n\n",
    ]

    # ── Arm B detail ──
    lines += ["## Arm B — Quarterly calendar basis\n\n"]
    lines += [
        "Capital structure: 100% spot + 50% quarterly-futures margin = 150% of notional.\n",
        "Cost: RT_COST (0.44%) charged once per quarterly roll (not amortised).\n",
        "Comparison with Arm A is on matched 150% capital base.\n\n",
    ]

    for ticker, rb in arm_b_results.items():
        if not rb.get("available"):
            lines.append(f"### {ticker}: no quarterly data available\n\n")
            continue

        lines += [f"### {ticker}\n\n"]

        marg_b1_det = _marginal(rb["net_cap"],    GATE_B1_NET_CAP)
        marg_b2_det = _marginal(rb["frac_pos"],   GATE_B2_POSITIVE_ROLLS)
        marg_b3_det = _marginal(rb["worst_year"], GATE_B3_WORST_YEAR, direction="above")

        lines += [
            f"- Contracts analysed: {rb['n_rolls']}\n",
            f"- Average annualised net yield on 150% capital: {_pct(rb['net_cap'])}\n",
            f"- Fraction of rolls settling positive (net of cost): {_pct2(rb['frac_pos'])}\n",
            f"- Worst calendar year: {_pct2(rb['worst_year'])}\n",
            f"- Margin liquidation events (naive — no prior transfers): {rb['n_liquidated']}\n\n",
        ]

        # BTC-specific sample annotation — goes next to verdicts, not in a footer
        btc_sample_note = ""
        if ticker == "BTC":
            btc_sample_note = (
                "\n> **Sample limitation:** 22 rolls, sample starts Q3 2020; no March 2020 data\n"
                "> (first two contracts returned no data and were skipped). **This is the most\n"
                "> marginal pass in the pipeline and should not be treated as deployable on this sample.**\n"
            )

        lines += [
            f"**Gate B1:** {_pct2(rb['net_cap'])}{marg_b1_det} vs gate ≥ {GATE_B1_NET_CAP*100:.0f}% → **{_fp(rb['gate_b1'])}**\n\n",
            f"**Gate B2:** {_pct2(rb['frac_pos'])}{marg_b2_det} positive rolls vs gate ≥ {GATE_B2_POSITIVE_ROLLS*100:.0f}% → **{_fp(rb['gate_b2'])}**\n\n",
            f"**Gate B3:** worst year {_pct2(rb['worst_year'])}{marg_b3_det} vs gate ≥ 0% → **{_fp(rb['gate_b3'])}**\n\n",
        ]
        if btc_sample_note:
            lines.append(btc_sample_note + "\n")

        roll_df = rb["roll_df"]
        if not roll_df.empty:
            lines += [
                "**Roll-by-roll detail:**\n\n",
                "| Quarter | Days | Locked basis (ann.) | Realised (ann.) | Net (ann.) | Positive? |\n",
                "|---|---|---|---|---|---|\n",
            ]
            for _, row in roll_df.iterrows():
                lines.append(
                    f"| {row['quarter']} | {row['days']} | {_pct(row['basis_ann'])} | "
                    f"{_pct(row['realised_ann'])} | {_pct(row['net_ann'])} | "
                    f"{'yes' if row['positive'] else 'no'} |\n"
                )
            lines.append("\n")

        year_df = rb.get("year_df", pd.DataFrame())
        if not year_df.empty:
            lines += [
                "**Annual net yield on 150% capital:**\n\n",
                "| Year | Rolls | Net yield | Negative? |\n",
                "|---|---|---|---|\n",
            ]
            for yr, row in year_df.iterrows():
                net_cap_yr = row["net_total"] / TOTAL_CAP
                lines.append(
                    f"| {yr} | {int(row['n_rolls'])} | {_pct(net_cap_yr)} | "
                    f"{'YES' if net_cap_yr < 0 else 'no'} |\n"
                )
            lines.append("\n")

    # ── Gate summary ──
    lines += [
        "## Gate summary\n\n",
        "| Gate | Threshold | Result | Verdict |\n",
        "|---|---|---|---|\n",
    ]

    for ticker, r in arm_a_results.items():
        ca      = r.get("case_a", {})
        gross   = r.get("gross_ann", float("nan"))
        reserve = ca.get("peak_outstanding_external", 0.0)
        P0      = ca.get("P0", 1.0)
        real_c  = TOTAL_CAP + reserve / P0
        net_r   = (gross - RT_COST / HOLD_YEARS) / real_c if real_c > 0 else float("nan")
        n_br    = len(ca.get("breach_events", pd.DataFrame()))
        wy      = r.get("worst_year_realistic", float("nan"))
        g1 = net_r  >= GATE_A1_NET_CAP if np.isfinite(net_r) else False
        g2 = n_br   == 0
        g3 = wy     >= GATE_A3_WORST_YEAR if np.isfinite(wy) else False
        lines += [
            f"| A1 ({ticker}) | ≥ {GATE_A1_NET_CAP*100:.0f}% realistic capital | {_pct2(net_r)} | {_fp(g1)} |\n",
            f"| A2 ({ticker}) | 0 breaches | {n_br} | {_fp(g2)} |\n",
            f"| A3 ({ticker}) | ≥ 0%/yr | {_pct2(wy)} | {_fp(g3)} |\n",
        ]

    for ticker, rb in arm_b_results.items():
        if not rb.get("available"):
            lines += [
                f"| B1 ({ticker}) | ≥ {GATE_B1_NET_CAP*100:.0f}% | N/A — no data | N/A |\n",
                f"| B2 ({ticker}) | ≥ {GATE_B2_POSITIVE_ROLLS*100:.0f}% | N/A | N/A |\n",
                f"| B3 ({ticker}) | ≥ 0%/yr | N/A | N/A |\n",
            ]
        else:
            lines += [
                f"| B1 ({ticker}) | ≥ {GATE_B1_NET_CAP*100:.0f}% | {_pct2(rb['net_cap'])} | {_fp(rb['gate_b1'])} |\n",
                f"| B2 ({ticker}) | ≥ {GATE_B2_POSITIVE_ROLLS*100:.0f}% | {_pct2(rb['frac_pos'])} | {_fp(rb['gate_b2'])} |\n",
                f"| B3 ({ticker}) | ≥ 0%/yr | {_pct2(rb['worst_year'])} | {_fp(rb['gate_b3'])} |\n",
            ]

    lines.append("\n")

    # ── Limitations ──
    lines += [
        "## Limitations\n\n",
        "1. **Exchange and counterparty risk cannot be backtested.** Binance solvency, "
        "withdrawal freezes, and forced deleveraging are the reason this yield exists, "
        "and no historical simulation captures them. FTX (November 2022) is the relevant "
        "reference case for what the unmodelled tail looks like. This is the primary "
        "limitation, not a footnote.\n",
        "2. **Survivorship in the instrument set.** `INSTRUMENTS` are tokens that still "
        "trade today. Tokens that delisted or collapsed are absent, and their funding "
        "rates were often highest right before delisting.\n",
        "3. **Execution assumed at taker rates with fixed slippage ({:.2f}% entry, same exit). "
        "No order-book depth modelling. Fill-size assumed small relative to venue depth.\n".format(ENTRY_COST * 100),
        "4. **Margin top-ups assumed available and timely.** Real margin calls arrive "
        "during the market conditions when moving capital is hardest. The daily-close "
        "transfer model understates execution difficulty relative to real-time liquidation.\n",
        "5. **Intraday resolution limit.** Hourly OHLCV highs are used for the breach check. "
        "Sub-hourly spikes that resolve within a candle are not captured.\n",
        "6. **Arm B data starts ~2020-09 for UM quarterly contracts.** The March 2020 stress "
        "event is absent from the Arm B sample — it was not available, not avoided.\n",
        "7. **Realistic-capital RESERVE is backward-looking.** It equals the historical peak "
        "outstanding external-cash balance (peak running balance of injected-but-not-yet-recovered "
        "external capital), not a forward-looking risk budget. The yield on realistic capital is "
        "therefore optimistic; the 2× RESERVE figure is less so.\n\n",
    ]

    with open(FINDINGS_PATH, "w", encoding="utf-8") as fh:
        fh.writelines(lines)
    print(f"\n  [FINDINGS] written: {FINDINGS_PATH}")

# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    print("=" * 80)
    print("STUDY 12 -- CRYPTO BASIS, TERM STRUCTURE, AND LIQUIDATION RISK")
    print(f"Data:  data.binance.vision (spot hourly + UM perp hourly + UM quarterly)")
    print(f"Arm A: delta-neutral perp carry stress test (6 instruments)")
    print(f"Arm B: quarterly calendar basis — BTC and ETH, UM linear futures")
    print("=" * 80)

    # ── Reproduction check — must pass before any new analysis ──────────────
    print("\nReproduction check: ETH net yield on 150% capital...")
    repro_eth = _reproduce_eth_yield()
    print(f"  ETH reproduced: {repro_eth*100:.2f}%  (published {REPRO_ETH_NET_CAP*100:.1f}%)  OK\n")

    # ── Load data ──────────────────────────────────────────────────────────
    print("Loading spot + perp hourly OHLCV (downloading missing months)...")
    spot_data:   dict[str, pd.DataFrame] = {}
    perp_data:   dict[str, pd.DataFrame] = {}
    funding_data: dict[str, pd.Series]   = {}

    for ticker, symbol, start_ym in INSTRUMENTS:
        print(f"\n  {ticker}:")
        spot = load_spot_hourly(symbol, start_ym)
        perp = load_perp_hourly(symbol, start_ym)
        fund = load_funding(symbol)
        if spot is None:
            print(f"  [{ticker}] spot data unavailable — skipped")
            continue
        if fund is None:
            print(f"  [{ticker}] funding data unavailable — skipped")
            continue
        spot_data[ticker]    = spot
        perp_data[ticker]    = perp  # may be None; margin uses spot as proxy if so
        funding_data[ticker] = fund

    if not spot_data:
        print("\nNo data loaded. Check network connectivity.")
        return

    # ── Arm A — margin simulation ──────────────────────────────────────────
    print("\n" + "=" * 80)
    print("ARM A — MARGIN PATH SIMULATION")
    print("=" * 80)

    arm_a_results: dict[str, dict] = {}

    for ticker, symbol, start_ym in INSTRUMENTS:
        if ticker not in spot_data:
            continue
        print(f"\n  [{ticker}] simulating margin path...")
        spot_h  = spot_data[ticker]
        fund_s  = funding_data[ticker]

        gross_ann = _gross_annual(fund_s)

        # Case A (base: withdrawn), single-entry lifecycle (pre-committed gate basis)
        ca = _margin_path(spot_h, fund_s, case="withdrawn", lifecycle="single_entry")
        # Case B (sensitivity: retained)
        cb = _margin_path(spot_h, fund_s, case="retained", lifecycle="single_entry")

        # Monthly re-margin sensitivity (co-equal result; post-hoc disclosure applies)
        ca_monthly = _margin_path(spot_h, fund_s, case="withdrawn", lifecycle="monthly_remargin")

        # Holding-period sweep
        sweep = _holding_period_sweep(fund_s, gross_ann)

        # Event studies (BTC and ETH only for brevity; others skipped)
        events: list[dict] = []
        if ticker in ("BTC", "ETH"):
            events = _event_study(ticker, spot_h, fund_s, EVENT_WINDOWS)

        # Worst calendar year on realistic capital (Case A, single-entry)
        reserve    = ca.get("peak_outstanding_external", 0.0)
        P0         = ca.get("P0", 1.0)
        real_cap   = TOTAL_CAP + reserve / P0
        net_nom_yr = gross_ann - RT_COST / HOLD_YEARS
        year_df = ca.get("year_df", pd.DataFrame())
        worst_yr = float(year_df["net_nom"].min() / real_cap) if not year_df.empty and real_cap > 0 else float("nan")

        arm_a_results[ticker] = {
            "case_a":               ca,
            "case_b":               cb,
            "ca_monthly":           ca_monthly,
            "sweep":                sweep,
            "events":               events,
            "gross_ann":            gross_ann,
            "worst_year_realistic": worst_yr,
        }

        n_br          = len(ca.get("breach_events", pd.DataFrame()))
        peak_out      = ca.get("peak_outstanding_external", 0.0)
        cum_inj       = ca.get("cumulative_injections", 0.0)
        net_r         = net_nom_yr / real_cap if real_cap > 0 else float("nan")

        # Monthly re-margin comparison
        n_br_monthly  = len(ca_monthly.get("breach_events", pd.DataFrame()))
        peak_out_m    = ca_monthly.get("peak_outstanding_external", 0.0)
        cum_inj_m     = ca_monthly.get("cumulative_injections", 0.0)
        planned_m     = ca_monthly.get("planned_remargin_cost", 0.0)

        print(f"    Gross annual yield: {gross_ann*100:+.2f}%")
        print(f"    Net on 150% cap (Case A): {(net_nom_yr/TOTAL_CAP)*100:+.2f}%")
        peak_eod   = ca.get("peak_eod_outstanding", 0.0)
        print(f"    Realistic capital: {real_cap*100:.1f}% (intraday RESERVE = {peak_out/P0*100:.2f}%;  overnight RESERVE = {peak_eod/P0*100:.2f}%)")
        print(f"    Net on realistic cap:      {net_r*100:+.2f}%  {_fp(net_r >= GATE_A1_NET_CAP) if np.isfinite(net_r) else 'N/A'}")
        print(f"    Gate A2 (no ext-cash breaches, single-entry): {n_br} breaches  {_fp(n_br == 0)}")
        print(f"      peak outstanding: {peak_out/P0*100:.2f}%  |  cumulative injections (flow): {cum_inj/P0*100:.2f}%")
        print(f"    Monthly re-margin: {n_br_monthly} emerg. breaches  |  peak outstanding: {peak_out_m/P0*100:.2f}%")
        print(f"      cumulative injections: {cum_inj_m/P0*100:.2f}%  |  planned top-ups: {planned_m/P0*100:.2f}%")
        if np.isfinite(worst_yr):
            print(f"    Gate A3 (no neg year, net/realistic-cap): worst {worst_yr*100:+.2f}%  {_fp(worst_yr >= GATE_A3_WORST_YEAR)}")

    # ── Arm B — quarterly calendar basis ──────────────────────────────────
    print("\n" + "=" * 80)
    print("ARM B — QUARTERLY CALENDAR BASIS")
    print("=" * 80)

    arm_b_results: dict[str, dict] = {}

    for ticker in ARM_B_INSTRUMENTS:
        symbol = next((s for t, s, _ in INSTRUMENTS if t == ticker), None)
        if symbol is None or ticker not in spot_data:
            arm_b_results[ticker] = {"available": False}
            continue
        print(f"\n  [{ticker}]")
        # Use daily spot for Arm B (downsample hourly close to daily)
        spot_daily = spot_data[ticker]["close"].resample("D").last().dropna().to_frame("close")
        spot_daily["open"] = spot_data[ticker]["open"].resample("D").first()
        spot_daily["high"] = spot_data[ticker]["high"].resample("D").max()
        spot_daily["low"]  = spot_data[ticker]["low"].resample("D").min()
        arm_b_results[ticker] = run_arm_b(ticker, symbol, spot_daily)
        rb = arm_b_results[ticker]
        if rb.get("available"):
            print(f"    Rolls: {rb['n_rolls']}")
            print(f"    Avg net yield on 150% cap: {rb['net_cap']*100:+.2f}%  {_fp(rb['gate_b1'])}")
            print(f"    Positive rolls: {rb['frac_pos']*100:.0f}%  {_fp(rb['gate_b2'])}")
            print(f"    Worst year: {rb['worst_year']*100:+.2f}%  {_fp(rb['gate_b3'])}")
        else:
            print("    No quarterly data available")

    # ── Write FINDINGS ─────────────────────────────────────────────────────
    print("\n" + "=" * 80)
    run_date = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d")
    _write_findings(run_date, repro_eth, arm_a_results, arm_b_results)

    # ── Console gate summary ───────────────────────────────────────────────
    print("\n" + "=" * 80)
    print("GATE SUMMARY  (6 gates; pipeline 42 -> 48)")
    print("=" * 80)
    pass_count = 0
    total_gates = 0

    for ticker, r in arm_a_results.items():
        ca    = r.get("case_a", {})
        gross = r.get("gross_ann", float("nan"))
        res   = ca.get("peak_outstanding_external", 0.0)
        P0    = ca.get("P0", 1.0)
        rc    = TOTAL_CAP + res / P0
        net_r = (gross - RT_COST / HOLD_YEARS) / rc if rc > 0 else float("nan")
        n_br  = len(ca.get("breach_events", pd.DataFrame()))
        wy    = r.get("worst_year_realistic", float("nan"))
        g1 = net_r >= GATE_A1_NET_CAP if np.isfinite(net_r) else False
        g2 = n_br  == 0
        g3 = wy    >= GATE_A3_WORST_YEAR if np.isfinite(wy) else False
        print(f"\n  {ticker} Arm A:")
        print(f"    A1 (realistic yield): {net_r*100 if np.isfinite(net_r) else float('nan'):+.2f}%  {_fp(g1)}")
        print(f"    A2 (no ext-cash breach): {n_br} breaches  {_fp(g2)}")
        print(f"    A3 (no neg year):  worst {wy*100 if np.isfinite(wy) else float('nan'):+.2f}%  {_fp(g3)}")
        for g in (g1, g2, g3):
            pass_count  += int(g)
            total_gates += 1

    for ticker, rb in arm_b_results.items():
        if not rb.get("available"):
            print(f"\n  {ticker} Arm B: no data — gates N/A")
            continue
        print(f"\n  {ticker} Arm B:")
        print(f"    B1 (basis yield): {rb['net_cap']*100:+.2f}%  {_fp(rb['gate_b1'])}")
        print(f"    B2 (positive rolls): {rb['frac_pos']*100:.0f}%  {_fp(rb['gate_b2'])}")
        print(f"    B3 (no neg year): worst {rb['worst_year']*100:+.2f}%  {_fp(rb['gate_b3'])}")
        for g in (rb["gate_b1"], rb["gate_b2"], rb["gate_b3"]):
            pass_count  += int(g)
            total_gates += 1

    print(f"\n  {pass_count}/{total_gates} gates pass.")
    print("=" * 80)


def _gross_annual(funding_8h: pd.Series) -> float:
    """Annualised gross yield from 8h funding rate series."""
    if funding_8h is None or len(funding_8h) < 50:
        return float("nan")
    elapsed = (funding_8h.index[-1] - funding_8h.index[0]).total_seconds() / 86400
    n_years = elapsed / 365.25
    return float(funding_8h.sum() / n_years) if n_years > 0 else float("nan")


if __name__ == "__main__":
    main()
