#!/usr/bin/env python3
"""
crypto_funding_research.py
Research question: does delta-neutral perpetual funding capture pay a practical
net yield after all costs and capital friction?

Data source: data.binance.vision — free monthly ZIP archives, no auth needed.
  URL pattern: .../data/futures/um/monthly/fundingRate/<SYMBOL>/<SYMBOL>-fundingRate-YYYY-MM.zip
  Earliest available: 2020-01 for BTC/ETH (2019 not in archive).

Strategy:
  Long spot + short USDT-margined perpetual → collect 8h funding payments.
  Delta-neutral: for USDT-margined linear perps, both legs are in USDT, so
  a 30% move in BTC price causes +30% spot P&L and -30% perp P&L → net zero.
  No position rebalancing required. Margin top-ups (not trades) needed if
  BTC rises sharply.

Capital structure:
  100% spot + 50% perp margin (2× leverage) = 150% of notional deployed.
  Survives ~50% adverse move before hitting maintenance margin.
  Larger moves: transfer USDT from unrealized spot gains (no fee, needs speed).

Cost model (conservative retail):
  Spot taker 0.10% + perp taker 0.05% + spot slip 0.05% + perp slip 0.02%
  = 0.22% per leg-pair entry. Same for exit. Round-trip = 0.44%.
  Amortized over a 1-year hold → 0.44%/yr drag on notional.

Pre-committed gate:
  Net yield on total capital (150% notional) > 8% full-sample.
  No calendar year with negative net yield on notional.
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

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

INSTRUMENTS = [
    ("BTC",  "BTCUSDT",  "2020-01"),
    ("ETH",  "ETHUSDT",  "2020-01"),
    ("SOL",  "SOLUSDT",  "2020-09"),
    ("BNB",  "BNBUSDT",  "2020-02"),
    ("XRP",  "XRPUSDT",  "2020-01"),
    ("AVAX", "AVAXUSDT", "2020-09"),
]

DATA_BASE = "https://data.binance.vision/data/futures/um/monthly/fundingRate"
CACHE_DIR = os.path.join("data", "crypto")
REQ_DELAY = 0.06          # seconds between HTTP requests

SPOT_TAKER  = 0.0010      # Binance spot taker fee
PERP_TAKER  = 0.0005      # Binance USDT-perp taker fee
SPOT_SLIP   = 0.0005      # spot market spread / market-impact
PERP_SLIP   = 0.0002      # perp spread (tighter, more liquid)
ENTRY_COST  = SPOT_TAKER + PERP_TAKER + SPOT_SLIP + PERP_SLIP  # 0.22%
EXIT_COST   = ENTRY_COST                                         # 0.22%
RT_COST     = ENTRY_COST + EXIT_COST                             # 0.44%
HOLD_YEARS  = 1.0         # assumed holding period for RT cost amortisation

SPOT_FRAC    = 1.00       # 100% of notional in spot
PERP_MARGIN  = 0.50       # 50% held as perp margin (2× leverage)
MAINT_MARGIN = 0.004      # Binance BTC maintenance margin at standard tier
TOTAL_CAP    = SPOT_FRAC + PERP_MARGIN   # 1.50 per unit of notional

GATE_NET_CAP = 0.08       # net yield on total capital > 8%

# ---------------------------------------------------------------------------
# Data: monthly ZIP archives from data.binance.vision
# ---------------------------------------------------------------------------

def _month_list(start_ym: str) -> list[tuple[int, int]]:
    """All (year, month) tuples from start_ym through last complete month."""
    sy, sm = int(start_ym[:4]), int(start_ym[5:7])
    now   = pd.Timestamp.now(tz="UTC")
    last  = now - pd.DateOffset(months=1)
    ey, em = last.year, last.month
    months, y, m = [], sy, sm
    while (y, m) <= (ey, em):
        months.append((y, m))
        m += 1
        if m > 12:
            m = 1; y += 1
    return months


def _dl_month(symbol: str, year: int, month: int) -> pd.DataFrame | None:
    """Download one monthly ZIP and return DataFrame or None on 404."""
    fn  = f"{symbol}-fundingRate-{year}-{month:02d}.zip"
    url = f"{DATA_BASE}/{symbol}/{fn}"
    try:
        r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            return None
        zf   = zipfile.ZipFile(io.BytesIO(r.content))
        raw  = zf.read(zf.namelist()[0]).decode()
        rows = [l.split(",") for l in raw.strip().split("\n")[1:] if l]
        if not rows:
            return None
        df = pd.DataFrame(rows, columns=["ts", "interval", "rate"])
        df["ts"]   = pd.to_datetime(df["ts"].astype(int), unit="ms", utc=True)
        df["rate"] = df["rate"].astype(float)
        return df.set_index("ts")[["rate"]].sort_index()
    except Exception:
        return None


def load_funding(ticker: str, symbol: str, start_ym: str) -> pd.DataFrame | None:
    """Load funding history from cache; download missing months."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    cache = os.path.join(CACHE_DIR, f"funding_{symbol}.csv")

    cached = None
    if os.path.exists(cache):
        try:
            cached = pd.read_csv(cache, index_col=0, parse_dates=True)
            if cached.index.tz is None:
                cached.index = cached.index.tz_localize("UTC")
        except Exception:
            cached = None

    all_months  = _month_list(start_ym)
    last_cached = cached.index[-1] if cached is not None and not cached.empty else None

    if last_cached is not None:
        to_dl = [(y, m) for y, m in all_months
                 if pd.Timestamp(year=y, month=m, day=28, tz="UTC") > last_cached]
    else:
        to_dl = all_months

    frames = [cached] if cached is not None and not cached.empty else []

    if to_dl:
        print(f"  [{ticker}] downloading {len(to_dl)} months...", end="", flush=True)
        for y, m in to_dl:
            df_m = _dl_month(symbol, y, m)
            if df_m is not None:
                frames.append(df_m)
            time.sleep(REQ_DELAY)
        print(" done")
    else:
        n = len(cached) if cached is not None else 0
        print(f"  [{ticker}] cache current ({n:,} records)")

    if not frames:
        return None
    combined = pd.concat(frames).sort_index()
    combined = combined[~combined.index.duplicated(keep="last")]
    combined.to_csv(cache)
    return combined

# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

def _annual_table(rates: pd.Series) -> pd.DataFrame:
    yr = rates.to_frame("rate")
    yr["year"] = yr.index.year
    tbl = yr.groupby("year")["rate"].agg(
        gross_yield  = "sum",
        n_periods    = "count",
        pct_positive = lambda x: float((x > 0).mean()),
    )
    first, last = tbl.index[0], tbl.index[-1]
    tbl["partial"] = False
    tbl.loc[first, "partial"] = True
    tbl.loc[last,  "partial"] = True
    return tbl


def _worst_neg_run(rates: pd.Series) -> tuple[float, int]:
    """Total yield and period count of the worst consecutive negative run."""
    wy, wn, cy, cn = 0.0, 0, 0.0, 0
    for r in rates:
        if r < 0:
            cy += r; cn += 1
        else:
            if cy < wy:
                wy, wn = cy, cn
            cy = cn = 0
    if cy < wy:
        wy, wn = cy, cn
    return wy, wn


def analyze(ticker: str, df: pd.DataFrame) -> dict:
    rates = df["rate"].dropna()
    n     = len(rates)
    if n < 50:
        return {}

    elapsed_days = (rates.index[-1] - rates.index[0]).total_seconds() / 86400
    n_years      = elapsed_days / 365.25

    gross_ann  = float(rates.sum() / n_years)
    pct_pos    = float((rates > 0).mean())
    pct_neg    = float((rates < 0).mean())
    mean_rate  = float(rates.mean())
    median_rate = float(rates.median())

    annual     = _annual_table(rates)

    worst_neg_yld, worst_neg_n = _worst_neg_run(rates)
    worst_neg_days = worst_neg_n // 3   # 8h periods → calendar days

    cum      = rates.cumsum()
    roll_max = cum.expanding().max()
    max_dd   = float((cum - roll_max).min())

    rt_annual   = RT_COST / HOLD_YEARS
    net_ann_nom = gross_ann - rt_annual      # net on notional (1.0)
    net_ann_cap = net_ann_nom / TOTAL_CAP    # net on total capital (1.5)

    # Year-by-year net on notional (for Gate B)
    annual["net_yield"] = annual["gross_yield"] - rt_annual

    return {
        "ticker":          ticker,
        "n_periods":       n,
        "n_years":         n_years,
        "gross_ann":       gross_ann,
        "pct_pos":         pct_pos,
        "pct_neg":         pct_neg,
        "mean_rate":       mean_rate,
        "median_rate":     median_rate,
        "worst_neg_yld":   worst_neg_yld,
        "worst_neg_days":  worst_neg_days,
        "max_dd":          max_dd,
        "rt_annual":       rt_annual,
        "net_ann_nom":     net_ann_nom,
        "net_ann_cap":     net_ann_cap,
        "annual":          annual,
    }

# ---------------------------------------------------------------------------
# Format helpers
# ---------------------------------------------------------------------------

def _sp(v, w=10, dec=2) -> str:
    if not np.isfinite(float(v)):
        return f"{'n/a':>{w}}"
    s = format(float(v) * 100, f"+.{dec}f") + "%"
    return f"{s:>{w}}"


def _p(v, w=7, dec=1) -> str:
    if not np.isfinite(float(v)):
        return f"{'n/a':>{w}}"
    return f"{float(v)*100:>{w}.{dec}f}%"

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    print("=" * 80)
    print("CRYPTO PERPETUAL FUNDING RESEARCH")
    print("Data:     Binance USDT-perp, data.binance.vision (free archive, no auth)")
    print(f"Strategy: long spot + short perp, collect 8h funding")
    print(f"Capital:  {SPOT_FRAC*100:.0f}% spot + {PERP_MARGIN*100:.0f}% perp margin "
          f"= {TOTAL_CAP*100:.0f}% of notional (2× leverage on perp)")
    print(f"Costs:    {ENTRY_COST*100:.2f}% entry + {EXIT_COST*100:.2f}% exit "
          f"= {RT_COST*100:.2f}% RT, amortised over {HOLD_YEARS:.0f}yr hold")
    print(f"\nPre-committed gate:")
    print(f"  Gate A: net yield on 150%-capital > {GATE_NET_CAP*100:.0f}%/yr (full sample)")
    print(f"  Gate B: no calendar year with net yield < 0% on notional")
    print("=" * 80)

    print(f"\nLoading funding rates from data.binance.vision...")
    results: dict[str, dict] = {}
    for ticker, symbol, start_ym in INSTRUMENTS:
        df = load_funding(ticker, symbol, start_ym)
        if df is None or len(df) < 50:
            print(f"  [{ticker}] insufficient data — skipped")
            continue
        r = analyze(ticker, df)
        if r:
            results[ticker] = r

    if not results:
        print("\nNo data loaded. Check network connectivity to data.binance.vision.")
        return

    loaded = list(results)

    # ═══════════════════════════════════════════════════════════════════════
    # SECTION 1 — RAW YIELD SUMMARY
    # ═══════════════════════════════════════════════════════════════════════
    print("\n" + "=" * 80)
    print("SECTION 1 — RAW FUNDING YIELD (gross, on notional, pre-cost)")
    print("  Rate > 0 → longs pay shorts → you receive funding when short perp.")
    print("  Rate < 0 → shorts pay longs → you pay funding.")
    print("=" * 80)
    print(f"\n  {'':6}  {'History':>12}  {'Periods':>8}  "
          f"{'Gross ann':>10}  {'% Pos':>6}  {'Mean/8h':>9}  {'Median/8h':>10}")
    print("  " + "-" * 68)

    for t in loaded:
        r  = results[t]
        yr = r["annual"]
        span = f"{yr.index[0]}–{yr.index[-1]}"
        print(f"  {t:<6}  {span:>12}  {r['n_periods']:>8,d}  "
              f"{_sp(r['gross_ann'],10)}  {_p(r['pct_pos'],6)}  "
              f"{_sp(r['mean_rate'],9,4)}  {_sp(r['median_rate'],10,4)}")

    # ═══════════════════════════════════════════════════════════════════════
    # SECTION 2 — ANNUAL YIELD (has it decayed?)
    # ═══════════════════════════════════════════════════════════════════════
    print("\n" + "=" * 80)
    print("SECTION 2 — ANNUAL YIELD (gross, % of notional per year)")
    print("  Format: [gross yield]  [% periods positive]  P=partial year")
    print("  Gate B threshold: net = gross − 0.44%/yr (cost) must be ≥ 0%")
    print("=" * 80)

    all_years = sorted({yr for t in loaded for yr in results[t]["annual"].index})
    col_w = 16
    hdr   = f"  {'Year':>4}  {'N pds':>5}" + "".join(f"  {t:>{col_w}}" for t in loaded)
    print(f"\n{hdr}")
    print("  " + "-" * (12 + (col_w + 2) * len(loaded)))

    for yr in all_years:
        n_pds = next((int(results[t]["annual"].loc[yr, "n_periods"])
                      for t in loaded if yr in results[t]["annual"].index), 0)
        row = f"  {yr:>4}  {n_pds:>5}"
        for t in loaded:
            ann = results[t]["annual"]
            if yr not in ann.index:
                row += f"  {'—':>{col_w}}"
            else:
                gy  = float(ann.loc[yr, "gross_yield"])
                pp  = float(ann.loc[yr, "pct_positive"])
                tag = "P" if bool(ann.loc[yr, "partial"]) else " "
                # flag negative net years
                ny  = gy - results[t]["rt_annual"]
                neg = " !" if ny < 0 else "  "
                cell = f"{gy*100:>+6.2f}% {pp*100:>3.0f}%{tag}{neg}"
                row += f"  {cell:>{col_w}}"
        print(row)

    print(f"\n  ! = net yield negative after {RT_COST*100:.2f}% cost drag")

    # ═══════════════════════════════════════════════════════════════════════
    # SECTION 3 — NEGATIVE FUNDING RISK
    # ═══════════════════════════════════════════════════════════════════════
    print("\n" + "=" * 80)
    print("SECTION 3 — NEGATIVE FUNDING RISK")
    print("  Max DD: worst peak-to-trough decline in cumulative funding P&L.")
    print("  Worst run: longest unbroken stretch of negative 8h periods.")
    print("=" * 80)
    print(f"\n  {'':6}  {'Max DD':>12}  {'Worst run yield':>16}  "
          f"{'Worst run days':>15}  {'% Negative':>11}")
    print("  " + "-" * 68)

    for t in loaded:
        r = results[t]
        print(f"  {t:<6}  {_sp(r['max_dd'],12)}  "
              f"{_sp(r['worst_neg_yld'],16)}  "
              f"{r['worst_neg_days']:>15d}  "
              f"{_p(r['pct_neg'],11)}")

    # ═══════════════════════════════════════════════════════════════════════
    # SECTION 4 — COSTS, NET YIELD, CAPITAL EFFICIENCY
    # ═══════════════════════════════════════════════════════════════════════
    print("\n" + "=" * 80)
    print("SECTION 4 — COSTS & NET YIELD")
    print(f"  Round-trip: {RT_COST*100:.2f}%/yr drag (1-yr hold assumption)")
    print(f"    Spot: {SPOT_TAKER*100:.2f}% taker + {SPOT_SLIP*100:.2f}% slippage")
    print(f"    Perp: {PERP_TAKER*100:.2f}% taker + {PERP_SLIP*100:.2f}% slippage")
    print(f"  Rebalancing: ZERO extra trades needed for delta. USDT-margined linear")
    print(f"    perps maintain perfect delta neutrality at all prices. Margin")
    print(f"    top-ups are internal USDT transfers, not trades — no fee.")
    print(f"  Capital structure: {TOTAL_CAP*100:.0f}% per unit notional "
          f"({SPOT_FRAC*100:.0f}% spot + {PERP_MARGIN*100:.0f}% margin buffer)")
    print(f"    Survives {(PERP_MARGIN-MAINT_MARGIN)*100:.0f}% adverse spot move "
          f"before maintenance margin hit.")
    print("=" * 80)
    print(f"\n  {'':6}  {'Gross ann':>10}  {'Cost drag':>10}  "
          f"{'Net (notional)':>15}  {'Net (150% cap)':>15}  {'Gate A':>8}")
    print("  " + "-" * 68)

    for t in loaded:
        r    = results[t]
        gate = "PASSES" if r["net_ann_cap"] >= GATE_NET_CAP else "FAILS "
        print(f"  {t:<6}  {_sp(r['gross_ann'],10)}  "
              f"{_sp(-r['rt_annual'],10)}  "
              f"{_sp(r['net_ann_nom'],15)}  "
              f"{_sp(r['net_ann_cap'],15)}  "
              f"{gate:>8}")

    # Margin buffer table
    print(f"\n  MARGIN BUFFER vs ADVERSE MOVE (perp leg, 50% initial margin):")
    print(f"  {'Spot move up':>13}  {'Margin needed':>14}  "
          f"{'Equiv leverage':>15}  {'50% buffer sufficient?':>22}")
    print("  " + "-" * 68)
    for adv in [0.20, 0.30, 0.50, 0.60, 0.75]:
        needed   = adv + MAINT_MARGIN
        lev      = 1.0 / needed
        ok       = "YES" if needed <= PERP_MARGIN else f"NO  (need {needed*100:.0f}% margin)"
        print(f"  {adv*100:>+12.0f}%  {needed*100:>13.1f}%  "
              f"{lev:>14.1f}×  {ok:>22}")

    # Typical top-up frequency estimate
    print(f"\n  TOP-UP FREQUENCY ESTIMATE:")
    print(f"  BTC realized vol ≈ 60-80%/yr → daily ≈ 3-4%, weekly ≈ 8-10%.")
    print(f"  A 20% adverse move depletes 40% of the 50% buffer (10pp remaining).")
    print(f"  Based on historical BTC vol, expect 6-10 margin top-ups per year")
    print(f"  for BTC. Each top-up is a wallet→margin transfer, no trade fee.")
    print(f"  CRITICAL: must monitor 24/7 or use exchange auto-margin-transfer")
    print(f"  feature. A flash 50% move (e.g. March 2020: -50% in 24h) with no")
    print(f"  monitoring → liquidation → spot position stranded, massive loss.")

    # ═══════════════════════════════════════════════════════════════════════
    # GATE EVALUATION
    # ═══════════════════════════════════════════════════════════════════════
    print("\n" + "=" * 80)
    print("GATE EVALUATION")
    print("  Gate A: net yield on 150% capital > 8%/yr (full sample)")
    print("  Gate B: no calendar year with net yield < 0% on notional")
    print("=" * 80)

    any_pass = False
    for t in loaded:
        r   = results[t]
        ann = r["annual"]
        neg_yrs = sorted(ann[ann["net_yield"] < 0].index.tolist())
        gate_a  = r["net_ann_cap"] >= GATE_NET_CAP
        gate_b  = len(neg_yrs) == 0
        both    = gate_a and gate_b
        if both:
            any_pass = True

        print(f"\n  {t}:")
        print(f"    Gate A — net > 8%/total cap: {r['net_ann_cap']*100:>+.2f}%  "
              f"{'PASSES' if gate_a else 'FAILS'}")
        if gate_b:
            print(f"    Gate B — no negative year:   PASSES")
        else:
            print(f"    Gate B — no negative year:   FAILS  (negative years: {neg_yrs})")
        print(f"    Year-by-year net on notional:")
        for yr, row in ann.sort_index().iterrows():
            gy  = float(row["gross_yield"])
            ny  = float(row["net_yield"])
            pp  = float(row["pct_positive"])
            tag = "P" if bool(row["partial"]) else " "
            neg = "  <-- NEGATIVE" if ny < 0 else ""
            print(f"      {yr}{tag}  gross {gy*100:>+7.2f}%  net {ny*100:>+7.2f}%  "
                  f"({pp*100:.0f}% pos periods){neg}")
        print(f"    OVERALL: {'PASSES' if both else 'FAILS'}")

    print("\n" + "=" * 80)
    print("SUMMARY")
    print("=" * 80)
    pass_count = sum(
        1 for t in loaded
        if results[t]["net_ann_cap"] >= GATE_NET_CAP
        and len(results[t]["annual"][results[t]["annual"]["net_yield"] < 0]) == 0
    )
    print(f"  {pass_count}/{len(loaded)} instruments pass both gate conditions.")
    if not any_pass:
        print("  VERDICT: Gate fails. Key blockers to check in the output above.")
    print("=" * 80)


if __name__ == "__main__":
    main()
