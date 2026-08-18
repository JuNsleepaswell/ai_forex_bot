#!/usr/bin/env python3
"""
bond_trend_test.py
Focused test: is the bond trend result real skill or duration exposure?

Five diagnostic tests per instrument:
  1. Trend net Sharpe vs buy-and-hold Sharpe (same vol-targeting, B&H no cost)
  2. Fraction of time LONG vs SHORT — high long% → duration proxy, not system
  3. Demeaned returns: subtract full-sample mean, re-run trend. Collapses if drift-driven.
  4. Sub-period: 2004-2021 (falling rates) vs 2022-2024 (rising rates). Must be + in both.
  5. Long-side vs short-side P&L decomposition. Genuine trend makes money on both sides.

Pre-committed gate:
  a) Trend net Sharpe > B&H net Sharpe
  b) Demeaned Sharpe > 0.30
  c) Positive net Sharpe in BOTH falling-rate AND rising-rate sub-periods
"""

import os
import sys
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from trend_futures import (
    SIG_FNS, TARGET_VOL, VOL_WINDOW, MAX_SCALE,
    fetch_etf, backtest_one, annl_sharpe, max_dd,
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BOND_TICKERS = ["TLT", "IEF", "SHY", "LQD", "HYG", "BNDX", "TIP", "MUB", "EMB"]
TNX_TICKER   = "^TNX"
START_DATE   = "2004-01-01"
CACHE_DIR    = os.path.join("data", "futures")

COST_RT      = 0.0010   # 0.10% per flip = 0.20% effective RT (entry + exit = 2 flips)
FALLING      = ("2004-01-01", "2021-12-31")   # 18 years of falling/low rates
RISING       = ("2022-01-01", "2024-12-31")   # hiking cycle

GATE_DEMEANED = 0.30

# ---------------------------------------------------------------------------
# Data helpers (bond-specific; also handles ^TNX)
# ---------------------------------------------------------------------------

def _fetch(ticker: str) -> pd.DataFrame | None:
    """Fetch from cache or yfinance. ^TNX uses a separate path."""
    safe = ticker.replace("^", "HAT_")
    path = os.path.join(CACHE_DIR, f"{safe}.csv")
    try:
        if os.path.exists(path):
            df = pd.read_csv(path, index_col=0, parse_dates=True)
            df = df.dropna(subset=["Close"])
            df = df[df["Close"] > 0]
            return df if len(df) > 100 else None

        import yfinance as yf
        raw = yf.download(ticker, start=START_DATE,
                          auto_adjust=True, progress=False, threads=False)
        if raw.empty:
            return None
        if isinstance(raw.columns, pd.MultiIndex):
            lvl0 = raw.columns.get_level_values(0).tolist()
            if any(c in ["Open", "High", "Low", "Close", "Volume"] for c in lvl0):
                raw.columns = raw.columns.get_level_values(0)
            else:
                raw.columns = raw.columns.get_level_values(1)
        os.makedirs(CACHE_DIR, exist_ok=True)
        raw.to_csv(path)
        df = raw.dropna(subset=["Close"])
        return df if len(df) > 100 else None
    except Exception as e:
        print(f"  [{ticker}] fetch error: {e}")
        return None

# ---------------------------------------------------------------------------
# Decomposition helpers
# ---------------------------------------------------------------------------

def _bah_sharpe(log_r: pd.Series) -> float:
    """Vol-targeted buy-and-hold Sharpe (always long, no cost)."""
    constant_long = pd.Series(1.0, index=log_r.index)
    res = backtest_one(log_r, constant_long, cost_rt=0.0)
    return annl_sharpe(res["net"].dropna().values)


def _demeaned_sharpe(log_r: pd.Series, signal: pd.Series) -> float:
    """
    Trend Sharpe on demeaned returns (full-sample mean removed).
    Diagnostic only — demeaning uses future knowledge of the mean.
    If this collapses toward 0, the raw Sharpe was drift, not timing.
    """
    mean_lr = float(log_r.dropna().mean())
    log_r_dm = log_r - mean_lr
    res = backtest_one(log_r_dm, signal, cost_rt=COST_RT)
    return annl_sharpe(res["net"].dropna().values)


def _long_short_decompose(log_r: pd.Series, signal: pd.Series) -> dict:
    """
    Split gross PnL into long-day and short-day contributions.
    Returns total cumulative PnL and conditional info ratio for each side.
    """
    vol    = log_r.rolling(VOL_WINDOW).std().clip(lower=1e-8)
    sz     = ((TARGET_VOL / np.sqrt(252)) / vol).clip(upper=MAX_SCALE)
    act    = signal.shift(1)
    sz_act = sz.shift(1)
    pnl_g  = (act * sz_act * log_r)

    valid   = act.notna()
    act_v   = act[valid]
    pnl_v   = pnl_g[valid]

    n_active = int(valid.sum())
    n_long   = int((act_v == 1.0).sum())
    n_short  = int((act_v == -1.0).sum())
    n_flat   = int((act_v == 0.0).sum())

    long_pnl  = pnl_v[act_v == 1.0].dropna()
    short_pnl = pnl_v[act_v == -1.0].dropna()

    def _cir(pnl):
        """Conditional info ratio: mean/std of selected bars, annualized."""
        pnl = np.asarray(pnl, float)
        pnl = pnl[np.isfinite(pnl)]
        if len(pnl) < 10:
            return np.nan
        s = pnl.std()
        return float(pnl.mean() / s * np.sqrt(252)) if s > 1e-12 else np.nan

    return {
        "n_active":    n_active,
        "n_long":      n_long,
        "n_short":     n_short,
        "n_flat":      n_flat,
        "frac_long":   n_long  / n_active if n_active > 0 else np.nan,
        "frac_short":  n_short / n_active if n_active > 0 else np.nan,
        "frac_flat":   n_flat  / n_active if n_active > 0 else np.nan,
        "long_total":  float(long_pnl.sum()),
        "short_total": float(short_pnl.sum()),
        "long_cir":    _cir(long_pnl),
        "short_cir":   _cir(short_pnl),
    }


def _sub_sharpe(net_pnl: pd.Series, start: str, end: str) -> float:
    sliced = net_pnl.loc[start:end].dropna()
    return annl_sharpe(sliced.values)


def _fmt(v, w=8, dec=4):
    return format(v, f"+{w}.{dec}f") if np.isfinite(v) else f"{'n/a':>{w}}"


def _pct(v, w=6):
    if np.isfinite(v):
        return f"{v*100:>{w}.1f}%"
    return f"{'n/a':>{w}}"

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    print("=" * 76)
    print("BOND TREND TEST — SKILL vs DURATION EXPOSURE")
    print(f"Ensemble signal, {COST_RT*100:.2f}% per flip ({COST_RT*2*100:.2f}% effective RT)")
    print(f"Falling rates: {FALLING[0]} to {FALLING[1]}")
    print(f"Rising rates:  {RISING[0]} to {RISING[1]}")
    print("=" * 76)

    # ── 10Y yield context ─────────────────────────────────────────────────────
    print("\n10-YEAR YIELD CONTEXT (^TNX):")
    tnx_df = _fetch(TNX_TICKER)
    if tnx_df is not None:
        tnx = tnx_df["Close"].dropna()
        def _tnx_at(date):
            ts  = pd.Timestamp(date)
            pos = tnx.index.get_indexer([ts], method="nearest")[0]
            return float(tnx.iloc[pos]) if pos >= 0 else np.nan

        y_fall_start = _tnx_at(FALLING[0])
        y_fall_end   = _tnx_at(FALLING[1])
        y_rise_start = _tnx_at(RISING[0])
        y_rise_end   = _tnx_at(RISING[1])
        print(f"  {FALLING[0]}:  {y_fall_start:.2f}%")
        print(f"  {FALLING[1]}:  {y_fall_end:.2f}%"
              f"   change = {(y_fall_end - y_fall_start)*100:+.0f} bps  [FALLING RATES]")
        print(f"  {RISING[0]}:  {y_rise_start:.2f}%")
        print(f"  {RISING[1]}:  {y_rise_end:.2f}%"
              f"   change = {(y_rise_end - y_rise_start)*100:+.0f} bps  [RISING RATES]")
    else:
        print("  (^TNX unavailable)")

    # ── Load bond ETF data ────────────────────────────────────────────────────
    print(f"\nLoading {len(BOND_TICKERS)} bond ETFs...")
    data:    dict[str, pd.DataFrame] = {}
    log_rs:  dict[str, pd.Series]    = {}
    signals: dict[str, pd.Series]    = {}
    nets:    dict[str, pd.Series]    = {}

    for ticker in BOND_TICKERS:
        df = _fetch(ticker)
        if df is None:
            print(f"  [{ticker}] skipped — no data")
            continue
        data[ticker]    = df
        log_rs[ticker]  = np.log(df["Close"] / df["Close"].shift(1))
        signals[ticker] = SIG_FNS["ensemble"](df["Close"])
        res = backtest_one(log_rs[ticker], signals[ticker], COST_RT)
        nets[ticker]    = res["net"]
        start_yr = df.index[0].strftime("%Y-%m")
        print(f"  [{ticker}] {len(df)} bars from {start_yr}")

    loaded = list(data)
    if not loaded:
        print("No bond ETF data available.")
        return

    # ═════════════════════════════════════════════════════════════════════════
    # TEST 1: TREND vs BUY-AND-HOLD
    # ═════════════════════════════════════════════════════════════════════════
    print("\n" + "=" * 76)
    print("TEST 1 — TREND vs BUY-AND-HOLD")
    print("  B&H: always long, vol-targeted (same sizing), no trading cost.")
    print("  Trend: ensemble signal, 0.10%/flip (0.20% effective RT).")
    print("  If trend ≈ B&H, the system adds no timing value over passive exposure.")
    print("=" * 76)
    print(f"\n  {'Ticker':<6}  {'Start':>7}  {'Trend Net':>10}  {'B&H Net':>8}  {'Δ':>8}  {'Beats?':>7}")
    print("  " + "-" * 54)

    t1 = {}
    for ticker in loaded:
        lr    = log_rs[ticker]
        sig   = signals[ticker]
        res_t = backtest_one(lr, sig, COST_RT)
        sp_t  = annl_sharpe(res_t["net"].dropna().values)
        sp_b  = _bah_sharpe(lr)
        delta = sp_t - sp_b
        beats = "YES" if (np.isfinite(delta) and delta > 0) else "NO "
        start = data[ticker].index[0].strftime("%Y-%m")
        t1[ticker] = {"trend": sp_t, "bah": sp_b, "delta": delta}
        print(f"  {ticker:<6}  {start:>7}  {_fmt(sp_t,10)}  {_fmt(sp_b,8)}  "
              f"{_fmt(delta,8)}  {beats:>7}")

    # ═════════════════════════════════════════════════════════════════════════
    # TEST 2: FRACTION LONG vs SHORT
    # ═════════════════════════════════════════════════════════════════════════
    print("\n" + "=" * 76)
    print("TEST 2 — FRACTION OF DAYS LONG vs SHORT")
    print("  >80% long → duration proxy. ~50/50 → trend system.")
    print("  Ensemble: flat (0) when MA and momentum signals disagree.")
    print("=" * 76)
    print(f"\n  {'Ticker':<6}  {'% Long':>7}  {'% Short':>8}  {'% Flat':>7}  {'N active':>9}  {'Flag':>20}")
    print("  " + "-" * 64)

    t2 = {}
    for ticker in loaded:
        d = _long_short_decompose(log_rs[ticker], signals[ticker])
        t2[ticker] = d
        flag = ""
        if d["frac_long"] >= 0.80:
            flag = "<-- long >80%: duration proxy"
        elif d["frac_long"] >= 0.70:
            flag = "<-- long 70-80%: borderline"
        print(f"  {ticker:<6}  {_pct(d['frac_long'],7)}  {_pct(d['frac_short'],8)}  "
              f"{_pct(d['frac_flat'],7)}  {d['n_active']:>9}  {flag}")

    # ═════════════════════════════════════════════════════════════════════════
    # TEST 3: DEMEANED RETURNS
    # ═════════════════════════════════════════════════════════════════════════
    print("\n" + "=" * 76)
    print("TEST 3 — DEMEANED RETURNS (drift removed)")
    print("  Subtract full-sample mean daily return, re-run trend.")
    print("  If Sharpe collapses, the raw result was drift (bull-market tailwind),")
    print("  not timing skill. Gate: demeaned Sharpe > 0.30.")
    print("  NOTE: demeaning uses full-sample mean — diagnostic only, not production.")
    print("=" * 76)
    print(f"\n  {'Ticker':<6}  {'Raw Net':>8}  {'Demeaned':>9}  {'Drop':>7}  "
          f"{'Mean lr/day':>12}  {'Gate(>0.3)':>11}")
    print("  " + "-" * 62)

    t3 = {}
    for ticker in loaded:
        lr    = log_rs[ticker]
        sig   = signals[ticker]
        sp_r  = t1[ticker]["trend"]
        sp_dm = _demeaned_sharpe(lr, sig)
        drop  = sp_dm - sp_r
        mean_lr = float(lr.dropna().mean())
        gate  = "PASS" if (np.isfinite(sp_dm) and sp_dm >= GATE_DEMEANED) else "FAIL"
        t3[ticker] = {"raw": sp_r, "demeaned": sp_dm, "gate": gate == "PASS"}
        print(f"  {ticker:<6}  {_fmt(sp_r,8)}  {_fmt(sp_dm,9)}  {_fmt(drop,7)}  "
              f"{mean_lr*100:>+10.4f}%  {gate:>11}")

    # ═════════════════════════════════════════════════════════════════════════
    # TEST 4: SUB-PERIOD STABILITY (rate regime split)
    # ═════════════════════════════════════════════════════════════════════════
    print("\n" + "=" * 76)
    print("TEST 4 — RATE REGIME STABILITY")
    print(f"  Falling rates: {FALLING[0]}–{FALLING[1]}  (18 years)")
    print(f"  Rising rates:  {RISING[0]}–{RISING[1]}  (3 years — 2022 worst bond year since 1994)")
    print("  Gate: net Sharpe positive in BOTH regimes.")
    print("=" * 76)
    print(f"\n  {'Ticker':<6}  {'Falling Net':>12}  {'Rising Net':>11}  {'Both+?':>7}  Note")
    print("  " + "-" * 60)

    t4 = {}
    for ticker in loaded:
        net = nets[ticker]
        sp_f = _sub_sharpe(net, FALLING[0], FALLING[1])
        sp_r = _sub_sharpe(net, RISING[0],  RISING[1])
        both = (np.isfinite(sp_f) and sp_f > 0) and (np.isfinite(sp_r) and sp_r > 0)
        note = ""
        if not np.isfinite(sp_r):
            note = "(insufficient data in rising period)"
        elif sp_r < 0:
            note = "<-- FAILS in rising rates"
        elif sp_r < 0.2:
            note = "<-- barely positive in rising rates"
        t4[ticker] = {"falling": sp_f, "rising": sp_r, "both_pos": both}
        print(f"  {ticker:<6}  {_fmt(sp_f,12)}  {_fmt(sp_r,11)}  {'YES' if both else 'NO ':>7}  {note}")

    # ═════════════════════════════════════════════════════════════════════════
    # TEST 5: LONG-SIDE vs SHORT-SIDE P&L
    # ═════════════════════════════════════════════════════════════════════════
    print("\n" + "=" * 76)
    print("TEST 5 — LONG-SIDE vs SHORT-SIDE P&L")
    print("  Conditional info ratio (CIR): Sharpe of returns on active-direction days only.")
    print("  Total PnL: cumulative gross log-return contribution from each side.")
    print("  A genuine trend system makes money on BOTH sides.")
    print("=" * 76)
    print(f"\n  {'Ticker':<6}  {'Long CIR':>9}  {'Short CIR':>10}  "
          f"{'Long total':>11}  {'Short total':>12}  {'Short+?':>8}")
    print("  " + "-" * 66)

    t5 = {}
    for ticker in loaded:
        d  = t2[ticker]   # already computed in Test 2
        lc = d["long_cir"]
        sc = d["short_cir"]
        lt = d["long_total"]
        st = d["short_total"]
        short_pos = np.isfinite(sc) and sc > 0 and np.isfinite(st) and st > 0
        flag = "YES" if short_pos else "NO "
        t5[ticker] = {"long_cir": lc, "short_cir": sc,
                      "long_total": lt, "short_total": st, "short_pos": short_pos}
        print(f"  {ticker:<6}  {_fmt(lc,9)}  {_fmt(sc,10)}  "
              f"{_fmt(lt,11,3)}  {_fmt(st,12,3)}  {flag:>8}")

    # ═════════════════════════════════════════════════════════════════════════
    # GATE SUMMARY
    # ═════════════════════════════════════════════════════════════════════════
    print("\n" + "=" * 76)
    print("GATE SUMMARY")
    print("  a) Trend net Sharpe > B&H Sharpe (timing adds value)")
    print("  b) Demeaned Sharpe > 0.30 (survives drift removal)")
    print("  c) Positive net Sharpe in BOTH falling and rising rate regimes")
    print("=" * 76)

    # Header
    print(f"\n  {'Ticker':<6}  {'(a) Beats B&H':>14}  {'(b) Demean>0.3':>15}  "
          f"{'(c) Both regimes':>17}  {'All 3?':>7}")
    print("  " + "-" * 68)

    gate_pass_count = 0
    for ticker in loaded:
        a = t1[ticker]["delta"] > 0           if np.isfinite(t1[ticker]["delta"]) else False
        b = t3[ticker]["gate"]
        c = t4[ticker]["both_pos"]
        all3 = a and b and c
        if all3:
            gate_pass_count += 1
        def yn(v): return "YES" if v else "NO "
        print(f"  {ticker:<6}  {yn(a):>14}  {yn(b):>15}  {yn(c):>17}  {yn(all3):>7}")

    print(f"\n  {gate_pass_count}/{len(loaded)} instruments pass all three gate conditions.")

    # Plain verdict
    print("\n  VERDICT:")
    # Count how many instruments fail each gate condition
    n_beats_bah  = sum(1 for t in loaded if np.isfinite(t1[t]["delta"]) and t1[t]["delta"] > 0)
    n_dm_pass    = sum(1 for t in loaded if t3[t]["gate"])
    n_both_reg   = sum(1 for t in loaded if t4[t]["both_pos"])
    n_short_pos  = sum(1 for t in loaded if t5[t]["short_pos"])
    print(f"  Beats B&H:          {n_beats_bah}/{len(loaded)} instruments")
    print(f"  Demeaned > 0.30:    {n_dm_pass}/{len(loaded)} instruments")
    print(f"  Both rate regimes:  {n_both_reg}/{len(loaded)} instruments")
    print(f"  Short side positive:{n_short_pos}/{len(loaded)} instruments")

    print("=" * 76)


if __name__ == "__main__":
    main()
