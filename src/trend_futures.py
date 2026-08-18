#!/usr/bin/env python3
"""
trend_futures.py  v1
Cross-asset trend following on ETF proxies, tested on free yfinance data.

Signals:  MA 50/200 crossover | 252-day TS momentum | ensemble (sign of average)
Sizing:   rolling-21d vol-targeted, 15% annual per instrument, capped at 3×
          (v2 finding: sophisticated vol forecasts add ~nothing over rolling vol)
Costs:    0.10% and 0.20% per flip (each flip = entry or exit; a complete round-trip
          entry+exit fires two flips, so effective RT cost = 0.20% and 0.40%)
Universe: ~26 ETFs across 5 asset classes, ~20 years (yfinance, START_DATE=2004-01-01)
Cache:    data/futures/<TICKER>.csv — reruns skip download

Pre-committed gate:
  Portfolio net Sharpe > 0.4 at 0.10% costs
  At least 3 asset classes contributing positively (ensemble net Sharpe > 0)

Usage:
  python src/trend_futures.py
  python src/trend_futures.py --force_download   # ignore cache
"""

import argparse
import os
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    HAS_MPL = True
except ImportError:
    HAS_MPL = False

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

ASSET_CLASSES: dict[str, list[str]] = {
    "equity":    ["SPY", "QQQ", "IWM", "EFA", "EEM", "EWJ"],
    "bonds":     ["TLT", "IEF", "SHY", "LQD", "HYG", "BNDX"],
    "commodity": ["GLD", "SLV", "USO", "UNG", "DBA", "DBB", "PPLT"],
    "fx":        ["UUP", "FXE", "FXY", "FXB", "FXA"],
    "real":      ["VNQ", "XLE", "GDX"],
}

ALL_TICKERS:    list[str]       = [t for ts in ASSET_CLASSES.values() for t in ts]
TICKER_TO_AC:   dict[str, str]  = {t: ac for ac, ts in ASSET_CLASSES.items() for t in ts}

MA_FAST     = 50
MA_SLOW     = 200
MOM_PERIOD  = 252
VOL_WINDOW  = 21
TARGET_VOL  = 0.15      # 15% annual vol target per instrument
MAX_SCALE   = 3.0       # cap on leverage multiplier
COST_LOW    = 0.0010    # 0.10% per flip = 0.20% effective RT (entry + exit = 2 flips)
COST_HIGH   = 0.0020    # 0.20% per flip = 0.40% effective RT
START_DATE  = "2004-01-01"
CACHE_DIR   = os.path.join("data", "futures")
RESULTS_DIR = "results"

WARMUP = max(MA_SLOW, MOM_PERIOD)   # bars before first valid signal

COST_SCENARIOS: dict[str, float] = {"0.10%": COST_LOW, "0.20%": COST_HIGH}
SIGNAL_NAMES:   list[str]        = ["ma_cross", "ts_mom", "ensemble"]

# ---------------------------------------------------------------------------
# Data (yfinance + disk cache)
# ---------------------------------------------------------------------------

def _parse_yf(raw: pd.DataFrame) -> pd.DataFrame:
    """Flatten MultiIndex columns (yfinance >= 0.2.x single-ticker quirk)."""
    if isinstance(raw.columns, pd.MultiIndex):
        lvl0 = raw.columns.get_level_values(0).tolist()
        if any(c in ["Open", "High", "Low", "Close", "Volume"] for c in lvl0):
            raw.columns = raw.columns.get_level_values(0)
        else:
            raw.columns = raw.columns.get_level_values(1)
    return raw


def fetch_etf(ticker: str, force: bool = False) -> pd.DataFrame | None:
    """
    Return daily OHLCV for ticker. Downloads via yfinance on first call;
    loads from data/futures/<ticker>.csv on subsequent runs.
    """
    path = os.path.join(CACHE_DIR, f"{ticker}.csv")
    try:
        if not force and os.path.exists(path):
            df = pd.read_csv(path, index_col=0, parse_dates=True)
        else:
            import yfinance as yf
            raw = yf.download(ticker, start=START_DATE,
                              auto_adjust=True, progress=False, threads=False)
            if raw.empty:
                return None
            raw = _parse_yf(raw)
            os.makedirs(CACHE_DIR, exist_ok=True)
            raw.to_csv(path)
            df = raw

        df = df[df.index.notna()]
        df = df.dropna(subset=["Close"])
        df = df[df["Close"] > 0]
        if len(df) < WARMUP + 60:
            return None
        return df

    except Exception as e:
        print(f"  [{ticker}] fetch error: {e}")
        return None

# ---------------------------------------------------------------------------
# Signals
# ---------------------------------------------------------------------------

def sig_ma(close: pd.Series) -> pd.Series:
    """MA 50/200 crossover. +1 long, -1 short. NaN during warmup."""
    fast = close.rolling(MA_FAST).mean()
    slow = close.rolling(MA_SLOW).mean()
    s = pd.Series(np.where(fast > slow, 1.0, -1.0), index=close.index)
    s[fast.isna() | slow.isna()] = np.nan
    return s


def sig_mom(close: pd.Series) -> pd.Series:
    """Sign of 252-day log return (Moskowitz et al. 2012). NaN during warmup."""
    r = np.log(close / close.shift(MOM_PERIOD))
    s = pd.Series(np.where(r >= 0, 1.0, -1.0), index=close.index)
    s[r.isna()] = np.nan
    return s


def sig_ensemble(close: pd.Series) -> pd.Series:
    """
    Average of MA and momentum signals; trade its sign.
    +1 when both agree long, -1 when both agree short, 0 (flat) when they disagree.
    """
    ma  = sig_ma(close)
    mom = sig_mom(close)
    avg = (ma + mom) / 2.0
    s   = pd.Series(np.sign(avg.values), index=close.index)
    s[ma.isna() | mom.isna()] = np.nan
    return s


SIG_FNS: dict = {
    "ma_cross": sig_ma,
    "ts_mom":   sig_mom,
    "ensemble": sig_ensemble,
}

# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def annl_sharpe(r) -> float:
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    if len(r) < 20:
        return np.nan
    std = r.std()
    return float(r.mean() / std * np.sqrt(252)) if std > 1e-12 else 0.0


def max_dd(r) -> float:
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    if not len(r):
        return np.nan
    cum = np.cumprod(1.0 + r)
    return float((cum / np.maximum.accumulate(cum) - 1.0).min())

# ---------------------------------------------------------------------------
# Backtest (single instrument, vectorized)
# ---------------------------------------------------------------------------

def backtest_one(
    log_r:   pd.Series,
    signal:  pd.Series,
    cost_rt: float,
) -> dict[str, pd.Series]:
    """
    Vectorized vol-targeted backtest for one instrument.

    Size at bar t = (TARGET_VOL/sqrt(252)) / roll_21d_std(t), capped at MAX_SCALE.
    Signal and size from bar t drive the position held on bar t+1.
    Cost is charged at every bar where the signal changes.

    Returns gross and net daily PnL series.
    """
    vol = log_r.rolling(VOL_WINDOW).std().clip(lower=1e-8)
    sz  = ((TARGET_VOL / np.sqrt(252)) / vol).clip(upper=MAX_SCALE)

    active_sig = signal.shift(1)     # signal at t-1 → position for bar t
    sz_act     = sz.shift(1)

    pnl_g = active_sig * sz_act * log_r

    prev_sig = signal.shift(2)
    flip     = ((active_sig != prev_sig)
                & active_sig.notna()
                & prev_sig.notna())
    cost_vec = flip.astype(float) * cost_rt * sz_act.fillna(0.0)

    pnl_n = pnl_g - cost_vec

    return {"gross": pnl_g, "net": pnl_n}

# ---------------------------------------------------------------------------
# Portfolio aggregation
# ---------------------------------------------------------------------------

def port_pnl(series_list: list[pd.Series]) -> pd.Series:
    """Equal-weight mean of instrument PnL (each already vol-scaled)."""
    if not series_list:
        return pd.Series(dtype=float)
    mat = pd.concat(series_list, axis=1).sort_index()
    return mat.mean(axis=1)


def avg_pairwise_corr(series_list: list[pd.Series]) -> float:
    """Mean upper-triangle pairwise correlation of daily PnL series."""
    if len(series_list) < 2:
        return np.nan
    mat  = pd.concat(series_list, axis=1).sort_index()
    corr = mat.corr().values
    n    = corr.shape[0]
    idx  = np.triu_indices(n, k=1)
    return float(np.nanmean(corr[idx]))

# ---------------------------------------------------------------------------
# Equity curve
# ---------------------------------------------------------------------------

def save_equity_curves(
    port_by_signal: dict[str, dict[str, pd.Series]],
) -> str | None:
    """
    Save a 3-panel equity curve: one subplot per signal, two lines per cost.
    Returns the file path or None if matplotlib unavailable.
    """
    if not HAS_MPL:
        return None
    os.makedirs(RESULTS_DIR, exist_ok=True)
    fig, axes = plt.subplots(1, 3, figsize=(18, 5), sharey=False)

    colors = {"0.10%": "#1f77b4", "0.20%": "#ff7f0e"}
    titles = {"ma_cross": f"MA {MA_FAST}/{MA_SLOW} Crossover",
              "ts_mom":   f"{MOM_PERIOD}-day Momentum",
              "ensemble": "Ensemble (avg of both)"}

    for ax, sig in zip(axes, SIGNAL_NAMES):
        for cost_label, pnl in port_by_signal.get(sig, {}).items():
            pnl_clean = pnl.dropna()
            if pnl_clean.empty:
                continue
            cum = (1 + pnl_clean).cumprod()
            ax.plot(cum.index, cum.values,
                    label=cost_label, color=colors[cost_label], linewidth=1.1)
        ax.set_yscale("log")
        ax.set_title(titles.get(sig, sig))
        ax.set_ylabel("Growth of $1  (log scale)")
        ax.legend(fontsize=9)
        ax.grid(alpha=0.25)

    fig.suptitle(
        f"Cross-asset trend following  —  {TARGET_VOL*100:.0f}% vol-target, "
        f"equal-weight  ({START_DATE} – present)",
        fontsize=11,
    )
    fig.tight_layout()
    path = os.path.join(RESULTS_DIR, "trend_futures_equity.png")
    fig.savefig(path, dpi=110, bbox_inches="tight")
    plt.close(fig)
    return path

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force_download", action="store_true",
                        help="Re-download all data, ignoring cache")
    args = parser.parse_args()

    print("=" * 82)
    print("CROSS-ASSET TREND FOLLOWING  v1  (yfinance ETF proxies)")
    print(f"Universe : {len(ALL_TICKERS)} ETFs  |  {len(ASSET_CLASSES)} asset classes")
    print(f"Signals  : MA {MA_FAST}/{MA_SLOW} | {MOM_PERIOD}-day momentum | ensemble")
    print(f"Sizing   : rolling-{VOL_WINDOW}d vol-targeted, {TARGET_VOL*100:.0f}%/yr, cap {MAX_SCALE}×")
    print(f"Costs    : {COST_LOW*100:.2f}% and {COST_HIGH*100:.2f}% round-trip per flip")
    print(f"Start    : {START_DATE}  (~20 years)")
    print(f"\nPre-committed gate:")
    print(f"  Portfolio net Sharpe > 0.4 at 0.10% costs")
    print(f"  ≥ 3 asset classes with positive ensemble net Sharpe at 0.10%")
    print("=" * 82)

    # ── Load data ─────────────────────────────────────────────────────────────
    print(f"\nLoading {len(ALL_TICKERS)} ETFs "
          f"({'re-downloading' if args.force_download else 'cache preferred'})...")
    data: dict[str, pd.DataFrame] = {}
    for ticker in ALL_TICKERS:
        df = fetch_etf(ticker, force=args.force_download)
        if df is not None:
            data[ticker] = df
        else:
            print(f"  [{ticker}] skipped (no data or insufficient history)")

    loaded = list(data)
    print(f"Loaded {len(loaded)}/{len(ALL_TICKERS)} instruments")
    if not loaded:
        print("No data — check yfinance installation and internet connection.")
        return

    # ── Compute per-instrument PnL ────────────────────────────────────────────
    # results[ticker][signal_name][cost_label] = {"gross": Series, "net": Series}
    results: dict = {}
    for ticker, df in data.items():
        log_r = np.log(df["Close"] / df["Close"].shift(1))
        results[ticker] = {}
        for sig_name in SIGNAL_NAMES:
            signal = SIG_FNS[sig_name](df["Close"])
            results[ticker][sig_name] = {}
            for cost_label, cost_rt in COST_SCENARIOS.items():
                results[ticker][sig_name][cost_label] = backtest_one(log_r, signal, cost_rt)

    # ── Per-instrument table ──────────────────────────────────────────────────
    print("\n" + "=" * 82)
    print("PER-INSTRUMENT  (ensemble signal, 0.10% cost, net Sharpe)")
    print(f"  {'Ticker':<7}  {'Class':<10}  "
          f"{'MA Sharpe':>10}  {'Mom Sharpe':>11}  {'Ens Sharpe':>11}  "
          f"{'Max DD':>8}  {'Bars':>6}  {'Start':>12}")
    print("  " + "-" * 78)

    for ac in ASSET_CLASSES:
        any_printed = False
        for ticker in ASSET_CLASSES[ac]:
            if ticker not in results:
                continue
            any_printed = True
            r  = results[ticker]
            df = data[ticker]
            n  = len(df)
            start_yr = df.index[0].strftime("%Y-%m")

            def _sp(sig):
                arr = r.get(sig, {}).get("0.10%", {}).get("net")
                v   = annl_sharpe(arr.values) if arr is not None else np.nan
                return f"{v:>+7.3f}" if np.isfinite(v) else "    n/a"

            def _dd():
                arr = r.get("ensemble", {}).get("0.10%", {}).get("net")
                v   = max_dd(arr.values) if arr is not None else np.nan
                return f"{v:>+7.3f}" if np.isfinite(v) else "    n/a"

            print(f"  {ticker:<7}  {ac:<10}  "
                  f"{_sp('ma_cross'):>10}  {_sp('ts_mom'):>11}  {_sp('ensemble'):>11}  "
                  f"{_dd():>8}  {n:>6}  {start_yr:>12}")
        if any_printed:
            print("  " + "·" * 78)

    # ── Per-asset-class table ─────────────────────────────────────────────────
    print("\n" + "=" * 82)
    print("PER-ASSET-CLASS  (equal-weight within class, net Sharpe)")
    print(f"  {'Class':<12}  {'N loaded':>8}  "
          f"{'MA 0.1%':>9}  {'Mom 0.1%':>9}  "
          f"{'Ens 0.1%':>9}  {'Ens 0.2%':>9}  {'Ens MaxDD':>10}")
    print("  " + "-" * 72)

    ac_positive_count = 0
    ac_sharpes: dict[str, float] = {}

    for ac in ASSET_CLASSES:
        tickers_in = [t for t in ASSET_CLASSES[ac] if t in results]
        n          = len(tickers_in)

        def ac_sp(sig, cost):
            pnls = [results[t][sig][cost]["net"].dropna()
                    for t in tickers_in
                    if sig in results.get(t, {}) and cost in results[t][sig]]
            return annl_sharpe(port_pnl(pnls).values) if pnls else np.nan

        def ac_dd(sig, cost):
            pnls = [results[t][sig][cost]["net"].dropna()
                    for t in tickers_in
                    if sig in results.get(t, {}) and cost in results[t][sig]]
            return max_dd(port_pnl(pnls).values) if pnls else np.nan

        sp_ma  = ac_sp("ma_cross", "0.10%")
        sp_mom = ac_sp("ts_mom",   "0.10%")
        sp_e_l = ac_sp("ensemble", "0.10%")
        sp_e_h = ac_sp("ensemble", "0.20%")
        dd_e   = ac_dd("ensemble", "0.10%")

        ac_sharpes[ac] = sp_e_l
        if np.isfinite(sp_e_l) and sp_e_l > 0:
            ac_positive_count += 1

        def f(v): return f"{v:>+8.3f}" if np.isfinite(v) else "     n/a"

        print(f"  {ac:<12}  {n:>8}  "
              f"{f(sp_ma):>9}  {f(sp_mom):>9}  "
              f"{f(sp_e_l):>9}  {f(sp_e_h):>9}  {f(dd_e):>10}")

    # ── Portfolio table ───────────────────────────────────────────────────────
    print("\n" + "=" * 82)
    print("PORTFOLIO RESULTS  (all instruments equal-weight)")
    print(f"  {'Signal':<12}  {'Cost':>7}  "
          f"{'Gross Sharpe':>13}  {'Net Sharpe':>11}  {'Max DD':>8}  {'N instr':>8}")
    print("  " + "-" * 66)

    port_by_signal: dict[str, dict[str, pd.Series]] = {s: {} for s in SIGNAL_NAMES}

    for sig in SIGNAL_NAMES:
        for cost_label, cost_rt in COST_SCENARIOS.items():
            gross_l, net_l = [], []
            for ticker in loaded:
                if sig not in results[ticker]:
                    continue
                if cost_label not in results[ticker][sig]:
                    continue
                gross_l.append(results[ticker][sig][cost_label]["gross"].dropna())
                net_l.append(results[ticker][sig][cost_label]["net"].dropna())

            p_gross = port_pnl(gross_l)
            p_net   = port_pnl(net_l)
            port_by_signal[sig][cost_label] = p_net

            sp_g = annl_sharpe(p_gross.values)
            sp_n = annl_sharpe(p_net.values)
            dd_n = max_dd(p_net.values)

            def f(v): return f"{v:>+8.3f}" if np.isfinite(v) else "     n/a"

            print(f"  {sig:<12}  {cost_label:>7}  "
                  f"{f(sp_g):>13}  {f(sp_n):>11}  {f(dd_n):>8}  {len(net_l):>8}")

    # ── Correlation ───────────────────────────────────────────────────────────
    print("\n" + "=" * 82)
    print("DIVERSIFICATION — average pairwise correlation of daily net PnL")
    print("  (ensemble, 0.10%;  lower = more diversification;  CTA ~0.0–0.15)")

    all_net = [results[t]["ensemble"]["0.10%"]["net"].dropna()
               for t in loaded
               if "ensemble" in results[t] and "0.10%" in results[t]["ensemble"]]
    print(f"  All {len(all_net)} instruments:  avg corr = {avg_pairwise_corr(all_net):+.4f}")

    for ac in ASSET_CLASSES:
        tickers_in = [t for t in ASSET_CLASSES[ac]
                      if t in results
                      and "ensemble" in results[t]
                      and "0.10%" in results[t]["ensemble"]]
        pnls = [results[t]["ensemble"]["0.10%"]["net"].dropna() for t in tickers_in]
        c    = avg_pairwise_corr(pnls)
        c_s  = f"{c:+.4f}" if np.isfinite(c) else "  n/a"
        print(f"  {ac:<12}  ({len(pnls)} instruments)   within-class avg corr = {c_s}")

    # ── Equity curve ──────────────────────────────────────────────────────────
    path = save_equity_curves(port_by_signal)
    if path:
        print(f"\n  Equity curve: {path}")
    elif not HAS_MPL:
        print("\n  (matplotlib not available — equity curve skipped)")

    # ── Gate evaluation ───────────────────────────────────────────────────────
    ens_low_pnl  = port_by_signal["ensemble"].get("0.10%", pd.Series(dtype=float))
    ens_sp       = annl_sharpe(ens_low_pnl.values)
    ens_dd       = max_dd(ens_low_pnl.values)

    cond_a = np.isfinite(ens_sp) and ens_sp > 0.4
    cond_b = ac_positive_count >= 3

    print("\n" + "=" * 82)
    print("GATE SUMMARY")
    print("  Condition A: portfolio net Sharpe (ensemble, 0.10%) > 0.4")
    print("  Condition B: ≥ 3 asset classes with positive ensemble net Sharpe at 0.10%")
    print()
    for ac, sp in ac_sharpes.items():
        flag = "✓" if (np.isfinite(sp) and sp > 0) else "✗"
        sp_s = f"{sp:+.4f}" if np.isfinite(sp) else "   n/a"
        print(f"    {flag}  {ac:<12}  Sharpe = {sp_s}")
    print()
    print(f"  Portfolio net Sharpe:  {ens_sp:+.4f}  Max DD: {ens_dd:+.4f}")
    print(f"  Asset classes positive: {ac_positive_count}/{len(ASSET_CLASSES)}")
    print()
    print(f"  Condition A: {'PASSES' if cond_a else 'FAILS'}  "
          f"({ens_sp:+.3f} vs threshold 0.4)")
    print(f"  Condition B: {'PASSES' if cond_b else 'FAILS'}  "
          f"({ac_positive_count} positive, need ≥3)")
    print(f"\n  OVERALL GATE: {'PASSES' if (cond_a and cond_b) else 'FAILS'}")
    print("=" * 82)


if __name__ == "__main__":
    main()
