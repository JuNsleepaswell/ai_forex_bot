#!/usr/bin/env python3
"""
trend_robustness.py
Three robustness checks on trend_futures.py — strategy unchanged.
Loads cached data from data/futures/; no re-download.

Check 1: SHY sensitivity + vol filter (exclude realized vol < 5%/yr)
Check 2: Sub-period stability (2004-2010, 2011-2017, 2018-2024)
Check 3: Liquid-core only (15 ETFs, 0.15% round-trip)

Pre-committed gate (same as trend_futures.py):
  Portfolio net Sharpe > 0.4 at 0.10% costs
  At least 3 asset classes contributing positively
"""

import os
import sys
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from trend_futures import (
    ASSET_CLASSES, ALL_TICKERS, TICKER_TO_AC,
    SIG_FNS,
    TARGET_VOL, WARMUP,
    fetch_etf, backtest_one, port_pnl, annl_sharpe, max_dd,
)

# ---------------------------------------------------------------------------
# Robustness-check parameters
# ---------------------------------------------------------------------------

LIQUID_CORE = [
    "SPY", "QQQ", "IWM", "EFA", "EEM",      # equity (5 — no EWJ)
    "TLT", "IEF", "LQD", "HYG",              # bonds  (4 — no SHY, BNDX)
    "GLD", "SLV", "USO",                      # commodity (3 — most liquid)
    "VNQ", "XLE", "GDX",                      # real   (3 — all)
    # fx: excluded (not practical for ETF-based vol-targeting at this scale)
]
COST_LIQUID  = 0.0015   # 0.15% round-trip
MIN_VOL_ANN  = 0.05     # 5% annual realized vol floor

SUB_PERIODS = [
    ("2004-2010", "2004-01-01", "2010-12-31"),
    ("2011-2017", "2011-01-01", "2017-12-31"),
    ("2018-2024", "2018-01-01", "2024-12-31"),
]

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fmt(v, w=8):
    return format(v, f"+{w}.4f") if np.isfinite(v) else f"{'n/a':>{w}}"


def _ens_net(results, ticker, cost="0.10%"):
    return results[ticker]["ensemble"][cost]["net"]


def _ens_gross(results, ticker, cost="0.10%"):
    return results[ticker]["ensemble"][cost]["gross"]


def _port_net(results, universe, cost="0.10%"):
    series = [_ens_net(results, t, cost).dropna()
              for t in universe if t in results]
    return port_pnl(series)


def _port_net_sub(results, universe, start, end, cost="0.10%"):
    """Portfolio net PnL restricted to [start, end] (inclusive)."""
    series = []
    for t in universe:
        if t not in results:
            continue
        s = _ens_net(results, t, cost).loc[start:end].dropna()
        if len(s) >= 20:
            series.append(s)
    return port_pnl(series)


def _count_ac_positive(results, universe, cost="0.10%", n_ac=5):
    count = 0
    for ac in ASSET_CLASSES:
        tickers_in = [t for t in ASSET_CLASSES[ac] if t in results and t in universe]
        if not tickers_in:
            continue
        pnls = [_ens_net(results, t, cost).dropna() for t in tickers_in]
        sp = annl_sharpe(port_pnl(pnls).values)
        if np.isfinite(sp) and sp > 0:
            count += 1
    return count

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    # ── Load cached data ──────────────────────────────────────────────────────
    print("Loading cached ETF data (no re-download)...")
    data: dict = {}
    for ticker in ALL_TICKERS:
        df = fetch_etf(ticker)
        if df is not None:
            data[ticker] = df
        else:
            print(f"  [{ticker}] missing — skipped")
    loaded = list(data)
    print(f"Loaded {len(loaded)}/{len(ALL_TICKERS)} instruments.\n")

    # ── Compute PnL — ensemble only, three cost levels ────────────────────────
    COST_EXT = {"0.10%": 0.0010, "0.15%": 0.0015, "0.20%": 0.0020}
    results: dict = {}
    for ticker, df in data.items():
        log_r = np.log(df["Close"] / df["Close"].shift(1))
        sig   = SIG_FNS["ensemble"](df["Close"])
        results[ticker] = {"ensemble": {}}
        for cost_label, cost_rt in COST_EXT.items():
            results[ticker]["ensemble"][cost_label] = backtest_one(log_r, sig, cost_rt)

    # Realized annual vol per instrument (full sample)
    realized_vols: dict[str, float] = {}
    for ticker, df in data.items():
        lr = np.log(df["Close"] / df["Close"].shift(1)).dropna()
        realized_vols[ticker] = float(lr.std() * np.sqrt(252))

    # ─────────────────────────────────────────────────────────────────────────
    # CHECK 1: SHY sensitivity + vol filter
    # ─────────────────────────────────────────────────────────────────────────
    print("=" * 76)
    print("ROBUSTNESS CHECK 1:  SHY SENSITIVITY  +  VOL FILTER (≥5%/yr)")
    print("=" * 76)

    print("\nRealized annual vol per instrument (full sample, ascending):")
    print(f"  {'Ticker':<7}  {'Class':<10}  {'RV ann':>8}")
    print("  " + "-" * 32)
    for ticker, rv in sorted(realized_vols.items(), key=lambda x: x[1]):
        ac  = TICKER_TO_AC.get(ticker, "?")
        flag = "  ← BELOW 5% FLOOR" if rv < MIN_VOL_ANN else ""
        print(f"  {ticker:<7}  {ac:<10}  {rv*100:>6.1f}%{flag}")

    excluded_vf = sorted([t for t in loaded if realized_vols.get(t, 1.0) < MIN_VOL_ANN])
    print(f"\nExcluded by vol filter: {excluded_vf if excluded_vf else ['none']}")

    # Three universes to compare
    no_shy_list = [t for t in loaded if t != "SHY"]
    vf_list     = [t for t in loaded if realized_vols.get(t, 0.0) >= MIN_VOL_ANN]

    universes = [
        ("Original (all)",     loaded,      "0.10%"),
        ("Drop SHY",           no_shy_list, "0.10%"),
        (f"Vol-filter ≥5%/yr", vf_list,     "0.10%"),
    ]

    print(f"\nPortfolio — ensemble signal, 0.10% round-trip:\n")
    print(f"  {'Universe':<24}  {'N':>3}  {'Gross Sharpe':>13}  {'Net Sharpe':>12}  {'Max DD':>9}")
    print("  " + "-" * 68)

    for label, universe, cost in universes:
        g_list = [_ens_gross(results, t, cost).dropna() for t in universe if t in results]
        n_list = [_ens_net(results, t, cost).dropna()   for t in universe if t in results]
        p_g = port_pnl(g_list)
        p_n = port_pnl(n_list)
        sp_g = annl_sharpe(p_g.values)
        sp_n = annl_sharpe(p_n.values)
        dd_n = max_dd(p_n.values)
        print(f"  {label:<24}  {len(universe):>3}  {_fmt(sp_g,13)}  {_fmt(sp_n,12)}  {_fmt(dd_n,9)}")

    # Per-asset-class breakdown for the two filtered universes
    for label, universe in [("Drop SHY", no_shy_list), (f"Vol-filter ≥5%/yr", vf_list)]:
        print(f"\n  Per-class breakdown — {label}:")
        ac_pos = 0
        for ac in ASSET_CLASSES:
            tickers_in = [t for t in ASSET_CLASSES[ac] if t in results and t in universe]
            if not tickers_in:
                print(f"    {ac:<12}  (0 instr)")
                continue
            pnls = [_ens_net(results, t, "0.10%").dropna() for t in tickers_in]
            sp   = annl_sharpe(port_pnl(pnls).values)
            flag = " ✓" if (np.isfinite(sp) and sp > 0) else " ✗"
            if np.isfinite(sp) and sp > 0:
                ac_pos += 1
            print(f"    {ac:<12}  ({len(tickers_in)} instr)  Sharpe = {_fmt(sp)}{flag}")
        print(f"    Positive classes: {ac_pos}/{len(ASSET_CLASSES)}")

    # ─────────────────────────────────────────────────────────────────────────
    # CHECK 2: Sub-period stability
    # ─────────────────────────────────────────────────────────────────────────
    print("\n" + "=" * 76)
    print("ROBUSTNESS CHECK 2:  SUB-PERIOD STABILITY")
    print("  Ensemble, 0.10% cost, net Sharpe — original universe")
    print("  Signals use only past data at each bar: sub-period slice is clean.")
    print("  2004-2010 effective start ≈ early 2005 (252-bar warmup for MA/momentum).")
    print("=" * 76)

    acs = list(ASSET_CLASSES.keys())
    # Build header row
    ac_hdr = "".join(f"  {a[:5]:>7}" for a in acs)
    print(f"\n  {'Period':<12}  {'Portfolio':>10}{ac_hdr}  {'N bars':>8}")
    print("  " + "-" * (26 + 9 * len(acs) + 10))

    for period_name, start, end in SUB_PERIODS:
        p    = _port_net_sub(results, loaded, start, end)
        sp_p = annl_sharpe(p.values)
        n_b  = int(p.dropna().notna().sum())
        ac_sps = []
        for ac in acs:
            tickers_in = [t for t in ASSET_CLASSES[ac] if t in results]
            p_ac = _port_net_sub(results, tickers_in, start, end)
            ac_sps.append(annl_sharpe(p_ac.values))
        ac_str = "".join(f"  {_fmt(v, 7)}" for v in ac_sps)
        print(f"  {period_name:<12}  {_fmt(sp_p,10)}{ac_str}  {n_b:>8}")

    # Full-sample reference row
    p_full = _port_net(results, loaded)
    sp_full = annl_sharpe(p_full.values)
    ac_full = []
    for ac in acs:
        tickers_in = [t for t in ASSET_CLASSES[ac] if t in results]
        pnls = [_ens_net(results, t).dropna() for t in tickers_in]
        ac_full.append(annl_sharpe(port_pnl(pnls).values) if pnls else np.nan)
    ac_str = "".join(f"  {_fmt(v, 7)}" for v in ac_full)
    n_full  = int(p_full.dropna().notna().sum())
    print(f"  {'Full sample':<12}  {_fmt(sp_full,10)}{ac_str}  {n_full:>8}")
    print(f"\n  Columns: Portfolio | {' | '.join(a[:5] for a in acs)}")

    # ─────────────────────────────────────────────────────────────────────────
    # CHECK 3: Liquid-core only
    # ─────────────────────────────────────────────────────────────────────────
    print("\n" + "=" * 76)
    print("ROBUSTNESS CHECK 3:  LIQUID-CORE ONLY  (15 ETFs, 0.15% round-trip)")
    print("=" * 76)

    lc_available = [t for t in LIQUID_CORE if t in results]
    print(f"\nUniverse ({len(lc_available)}/15): {' '.join(lc_available)}")
    print("(4 asset classes; FX dropped — no liquid FX ETF in original liquid-core spec)")

    # Per-instrument
    print(f"\nPer-instrument — ensemble, 0.15%:")
    print(f"  {'Ticker':<7}  {'Class':<10}  {'RV ann':>8}  {'Net Sharpe':>11}")
    print("  " + "-" * 44)
    for ac in ASSET_CLASSES:
        for ticker in LIQUID_CORE:
            if TICKER_TO_AC.get(ticker) != ac or ticker not in results:
                continue
            rv = realized_vols.get(ticker, np.nan)
            sp = annl_sharpe(_ens_net(results, ticker, "0.15%").dropna().values)
            print(f"  {ticker:<7}  {ac:<10}  {rv*100:>6.1f}%  {_fmt(sp, 11)}")
        # separator between classes
        has_any = any(TICKER_TO_AC.get(t) == ac and t in results for t in LIQUID_CORE)
        if has_any:
            print("  " + "·" * 44)

    # Per-asset-class
    print(f"\nPer-class — ensemble, 0.15%:")
    lc_ac_positive = 0
    for ac in ASSET_CLASSES:
        tickers_in = [t for t in LIQUID_CORE if TICKER_TO_AC.get(t) == ac and t in results]
        if not tickers_in:
            print(f"  {ac:<12}  (0 instruments — class excluded from liquid core)")
            continue
        pnls = [_ens_net(results, t, "0.15%").dropna() for t in tickers_in]
        sp   = annl_sharpe(port_pnl(pnls).values)
        flag = " ✓" if (np.isfinite(sp) and sp > 0) else " ✗"
        if np.isfinite(sp) and sp > 0:
            lc_ac_positive += 1
        tlist = " ".join(tickers_in)
        print(f"  {ac:<12}  {len(tickers_in)} instr ({tlist})  Sharpe = {_fmt(sp)}{flag}")

    # Portfolio
    lc_g_list = [_ens_gross(results, t, "0.15%").dropna() for t in lc_available]
    lc_n_list = [_ens_net(results, t, "0.15%").dropna()   for t in lc_available]
    lc_p_g = port_pnl(lc_g_list)
    lc_p_n = port_pnl(lc_n_list)
    sp_lc_g = annl_sharpe(lc_p_g.values)
    sp_lc_n = annl_sharpe(lc_p_n.values)
    dd_lc   = max_dd(lc_p_n.values)
    print(f"\nPortfolio (liquid core, 0.15%):")
    print(f"  Gross Sharpe : {_fmt(sp_lc_g)}")
    print(f"  Net Sharpe   : {_fmt(sp_lc_n)}")
    print(f"  Max DD       : {_fmt(dd_lc)}")
    print(f"  Classes positive: {lc_ac_positive}/4")

    # ─────────────────────────────────────────────────────────────────────────
    # GATE SUMMARY
    # ─────────────────────────────────────────────────────────────────────────
    print("\n" + "=" * 76)
    print("GATE SUMMARY  (original gate: net Sharpe > 0.4 at 0.10%, ≥3 classes positive)")
    print("=" * 76)

    p_orig   = _port_net(results, loaded)
    sp_orig  = annl_sharpe(p_orig.values)
    dd_orig  = max_dd(p_orig.values)
    orig_pos = _count_ac_positive(results, set(loaded))

    p_noshy  = _port_net(results, no_shy_list)
    sp_noshy = annl_sharpe(p_noshy.values)
    dd_noshy = max_dd(p_noshy.values)
    noshy_pos = _count_ac_positive(results, set(no_shy_list))

    p_vf     = _port_net(results, vf_list)
    sp_vf    = annl_sharpe(p_vf.values)
    dd_vf    = max_dd(p_vf.values)
    vf_pos   = _count_ac_positive(results, set(vf_list))

    rows = [
        ("Original",            sp_orig,  dd_orig,  orig_pos,  5, "0.10%"),
        ("Drop SHY",            sp_noshy, dd_noshy, noshy_pos, 5, "0.10%"),
        ("Vol-filter ≥5%/yr",   sp_vf,    dd_vf,    vf_pos,    5, "0.10%"),
        ("Liquid-core 0.15%",   sp_lc_n,  dd_lc,    lc_ac_positive, 4, "0.15%"),
    ]

    print(f"\n  {'Scenario':<24}  {'Net Sharpe':>11}  {'Max DD':>9}  {'AC+':>5}  Gate")
    print("  " + "-" * 62)
    for label, sp, dd, ac_pos, ac_total, cost_s in rows:
        gate_a = np.isfinite(sp) and sp > 0.4
        gate_b = ac_pos >= 3
        gate   = "PASSES" if (gate_a and gate_b) else "FAILS "
        print(f"  {label:<24}  {_fmt(sp,11)}  {_fmt(dd,9)}  {ac_pos}/{ac_total}  {gate}")

    print("\n  Notes:")
    print("  - AC+ = asset classes with positive ensemble net Sharpe in that scenario")
    print("  - Liquid-core gate uses ≥3 of 4 available classes (FX excluded from universe)")
    print("  - Sub-period stability shown in Check 2 above — check for regime concentration")
    print("=" * 76)


if __name__ == "__main__":
    main()
