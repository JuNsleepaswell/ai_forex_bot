#!/usr/bin/env python3
"""
trend_follow.py  v2
Diversified trend following with vol-targeted sizing.

Changes from v1:
  - Daily realized vol built via Andersen-Bollerslev (1998) from H1 data:
    RV_daily = sum of hourly |log_ret| per calendar day. This is the proper
    intraday-constructed daily RV, far less noisy than a single daily |return|.
    AC(1) should be ~0.5-0.7; single daily |ret| only achieves 0.12-0.23.
  - Vol forecast (HAR-RV and XGB) now targets this cleaner daily RV series.
  - Both the "vol-targeted" and "rolling-vol" control use AB-RV for a fair
    comparison (rolling-21d AB-RV as baseline, HAR/XGB as vol-targeted).
  - Vol-targeting now actually exercises: instruments where OOS Spearman >= 0.30
    use HAR-RV or XGB (whichever scores higher) for position sizing.

Signal:   50/200 MA crossover  |  252-day time-series momentum (Moskowitz et al.)
Universe: all instruments available from MT5 (skips missing/short series)
Walk-forward: 756d train / 252d test / 5d purge  (D1 bars, ~3yr/1yr/1wk)
Costs:    round-trip spread applied on every signal flip
Target vol: 15% annual per instrument (equal-risk contribution at portfolio level)

Pre-committed gate (unchanged from v1):
  Portfolio net Sharpe > 0.4 over the full walk-forward period.
  Vol-targeted portfolio net Sharpe > rolling-vol (control) net Sharpe.

Usage:
  python src/trend_follow.py
  python src/trend_follow.py --universe EURUSD,GBPUSD,XAUUSD
"""

import argparse
import warnings

import numpy as np
import pandas as pd
from scipy import stats
from xgboost import XGBRegressor

warnings.filterwarnings("ignore")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_UNIVERSE = [
    "EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "NZDUSD", "USDCAD", "USDCHF",
    "EURGBP", "EURJPY", "GBPJPY", "AUDJPY",
    "EURCAD", "GBPCAD", "EURAUD", "GBPAUD",
    "XAUUSD", "XAGUSD",
]

# Walk-forward (D1 bars)
WF_TRAIN_BARS    = 756    # ~3 years
WF_TEST_BARS     = 252    # 1 year
WF_PURGE_BARS    = 5      # 1 week

# Vol forecast gate
VOL_SPEARMAN_GATE = 0.30  # minimum OOS Spearman to use vol-targeted sizing

# Sizing
TARGET_VOL_ANN  = 0.15   # 15% annual vol target per instrument
DAILY_TV        = TARGET_VOL_ANN / np.sqrt(252)
MAX_SCALE       = 3.0    # cap on vol-scaling multiplier

# Trend signal parameters
MA_FAST    = 50
MA_SLOW    = 200
MOM_PERIOD = 252   # 12-month time-series momentum

# HAR-RV feature column names
HAR_COLS = ["HAR_h", "HAR_d", "HAR_w", "HAR_m"]
XGB_COLS = HAR_COLS + [f"log_{c}" for c in HAR_COLS]

# H1 → daily AB-RV construction
N_FETCH_H1          = 50_000   # H1 bars (~9 years at 22 H1 bars/day)
MIN_H1_BARS_PER_DAY = 15       # filter thin days (weekends, partial sessions)

# Round-trip cost as fraction of price (applied once per signal flip)
RT_COST: dict[str, float] = {
    "EURUSD": 0.00010, "GBPUSD": 0.00010, "USDJPY": 0.00010,
    "AUDUSD": 0.00010, "NZDUSD": 0.00015, "USDCAD": 0.00015,
    "USDCHF": 0.00015, "EURGBP": 0.00015, "EURJPY": 0.00015,
    "GBPJPY": 0.00020, "AUDJPY": 0.00015, "EURCAD": 0.00020,
    "GBPCAD": 0.00025, "EURAUD": 0.00020, "GBPAUD": 0.00025,
    "XAUUSD": 0.00020, "XAGUSD": 0.00050,
}
DEFAULT_COST = 0.00025
N_FETCH      = 6000   # D1 bars from MT5 (~24 years)

# ---------------------------------------------------------------------------
# MT5 data fetch
# ---------------------------------------------------------------------------

def _init_mt5():
    import MetaTrader5 as mt5
    if not mt5.initialize():
        raise RuntimeError(f"MT5 init failed: {mt5.last_error()}")
    return mt5


def fetch_d1(ticker: str, mt5) -> pd.DataFrame | None:
    rates = mt5.copy_rates_from_pos(ticker, mt5.TIMEFRAME_D1, 0, N_FETCH)
    if rates is None or len(rates) == 0:
        return None
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    df = (
        df.set_index("time")
          .rename(columns={"open": "Open", "high": "High", "low": "Low",
                           "close": "Close", "tick_volume": "Volume"})
          [["Open", "High", "Low", "Close", "Volume"]]
          .sort_index()
    )
    return df[df["Volume"] > 0].copy()


def build_daily_rv(ticker: str, mt5) -> pd.DataFrame | None:
    """
    Andersen-Bollerslev (1998) daily realized vol from H1 bars.

    For each UTC calendar day with >= MIN_H1_BARS_PER_DAY valid H1 bars:
      RV_cc   = sum of |H1 log_ret|  (close-to-close intraday sum)
      RV_park = sqrt(sum of Parkinson per-bar estimates)

    Both are far less noisy than a single daily |log_ret|. Returns a
    daily-indexed DataFrame or None if insufficient data.
    """
    rates = mt5.copy_rates_from_pos(ticker, mt5.TIMEFRAME_H1, 0, N_FETCH_H1)
    if rates is None or len(rates) == 0:
        return None

    h1 = pd.DataFrame(rates)
    h1["time"] = pd.to_datetime(h1["time"], unit="s", utc=True)
    h1 = h1.set_index("time").sort_index()
    h1 = h1[h1["tick_volume"] > 0]

    h1["log_ret"] = np.log(h1["close"] / h1["close"].shift(1))
    h1["ret_abs"] = h1["log_ret"].abs()

    # Parkinson per H1 bar: (ln(H/L))² / (4 ln 2)
    log_hl        = np.log(h1["high"].clip(lower=1e-10) / h1["low"].clip(lower=1e-10))
    h1["park_sq"] = log_hl ** 2 / (4.0 * np.log(2))

    # Group by UTC calendar day (normalize = floor to midnight UTC)
    h1["day"] = h1.index.normalize()
    daily = h1.groupby("day").agg(
        n_bars   = ("ret_abs",  "count"),
        RV_cc    = ("ret_abs",  "sum"),
        park_sum = ("park_sq",  "sum"),
    )
    daily["RV_park"] = np.sqrt(daily["park_sum"].clip(lower=0))
    daily = daily[daily["n_bars"] >= MIN_H1_BARS_PER_DAY][["RV_cc", "RV_park"]].copy()

    needed = WF_TRAIN_BARS + WF_PURGE_BARS + WF_TEST_BARS + 10
    if len(daily) < needed:
        return None
    return daily

# ---------------------------------------------------------------------------
# Feature construction (HAR-RV and XGB)
# ---------------------------------------------------------------------------

def _har_features(rv: pd.Series) -> pd.DataFrame:
    """HAR-RV features (Corsi 2009). All lagged — no future information."""
    out = pd.DataFrame(index=rv.index)
    out["HAR_h"] = rv.shift(1)                    # 1-day lag
    out["HAR_d"] = rv.shift(1).rolling(5).mean()  # 5-day mean  (daily)
    out["HAR_w"] = rv.shift(1).rolling(21).mean() # 21-day mean (weekly)
    out["HAR_m"] = rv.shift(1).rolling(63).mean() # 63-day mean (monthly)
    return out


def _xgb_features(har: pd.DataFrame) -> pd.DataFrame:
    """XGB features: HAR components + log-transforms (RV is lognormal)."""
    xgb = har.copy()
    for col in HAR_COLS:
        xgb[f"log_{col}"] = np.log(har[col].clip(lower=1e-10))
    return xgb

# ---------------------------------------------------------------------------
# OLS HAR-RV
# ---------------------------------------------------------------------------

def _har_ols(har_tr: np.ndarray, y_tr: np.ndarray,
             har_te: np.ndarray) -> np.ndarray:
    mask = np.isfinite(y_tr) & np.all(np.isfinite(har_tr), axis=1)
    if mask.sum() < 30:
        return np.full(len(har_te), np.nan)
    X = np.column_stack([np.ones(mask.sum()), har_tr[mask]])
    beta, *_ = np.linalg.lstsq(X, y_tr[mask], rcond=None)
    m = np.all(np.isfinite(har_te), axis=1)
    pred = np.full(len(har_te), np.nan)
    if m.any():
        pred[m] = np.maximum(
            np.column_stack([np.ones(m.sum()), har_te[m]]) @ beta, 1e-8
        )
    return pred

# ---------------------------------------------------------------------------
# XGB (log-target, exponentiated back)
# ---------------------------------------------------------------------------

def _xgb_pred(X_tr: np.ndarray, y_tr: np.ndarray,
              X_te: np.ndarray) -> np.ndarray:
    log_y  = np.log(np.maximum(y_tr, 1e-10))
    mask   = np.isfinite(log_y) & np.all(np.isfinite(X_tr), axis=1)
    if mask.sum() < 30:
        return np.full(len(X_te), np.nan)
    clf = XGBRegressor(
        n_estimators=100, max_depth=2, learning_rate=0.05,
        subsample=0.8, colsample_bytree=0.8,
        random_state=42, verbosity=0,
    )
    clf.fit(X_tr[mask], log_y[mask])
    m = np.all(np.isfinite(X_te), axis=1)
    pred = np.full(len(X_te), np.nan)
    if m.any():
        pred[m] = np.maximum(np.exp(clf.predict(X_te[m])), 1e-8)
    return pred

# ---------------------------------------------------------------------------
# Walk-forward vol forecast on daily AB-RV
# ---------------------------------------------------------------------------

def _wf_spearman(y: np.ndarray, pred: np.ndarray) -> float:
    valid = np.isfinite(y) & np.isfinite(pred)
    if valid.sum() < 20:
        return np.nan
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        rho, _ = stats.spearmanr(y[valid], pred[valid])
    return float(rho) if np.isfinite(rho) else np.nan


def vol_forecast_wf_ab(rv: pd.Series) -> dict:
    """
    Walk-forward HAR-RV + XGB forecasts on daily Andersen-Bollerslev RV.

    Both models are fit on [tr_end-756 : tr_end] and evaluated on
    [tr_end+5 : tr_end+257], rolling forward by 252 days each step.

    Returns
    -------
    dict with:
      oos_har, sp_har  — HAR-RV OOS forecasts and aggregate Spearman
      oos_xgb, sp_xgb  — XGB OOS forecasts and aggregate Spearman
      ac1              — AC(1) of the input daily RV series
    """
    har     = _har_features(rv)
    xgb_f   = _xgb_features(har)
    rv_arr  = rv.values
    har_arr = har.values
    xgb_arr = xgb_f.values
    n       = len(rv)

    oos_har = pd.Series(np.nan, index=rv.index, dtype=float)
    oos_xgb = pd.Series(np.nan, index=rv.index, dtype=float)
    sp_har_list: list[float] = []
    sp_xgb_list: list[float] = []

    start = WF_TRAIN_BARS
    while start + WF_PURGE_BARS + WF_TEST_BARS <= n:
        tr_end   = start
        te_start = tr_end + WF_PURGE_BARS
        te_end   = te_start + WF_TEST_BARS

        y_tr  = rv_arr[tr_end - WF_TRAIN_BARS : tr_end]
        h_tr  = har_arr[tr_end - WF_TRAIN_BARS : tr_end]
        x_tr  = xgb_arr[tr_end - WF_TRAIN_BARS : tr_end]
        y_te  = rv_arr[te_start : te_end]
        h_te  = har_arr[te_start : te_end]
        x_te  = xgb_arr[te_start : te_end]

        p_har = _har_ols(h_tr, y_tr, h_te)
        p_xgb = _xgb_pred(x_tr, y_tr, x_te)

        oos_har.iloc[te_start:te_end] = p_har
        oos_xgb.iloc[te_start:te_end] = p_xgb

        rho_har = _wf_spearman(y_te, p_har)
        rho_xgb = _wf_spearman(y_te, p_xgb)
        if np.isfinite(rho_har): sp_har_list.append(rho_har)
        if np.isfinite(rho_xgb): sp_xgb_list.append(rho_xgb)

        start += WF_TEST_BARS

    ac1 = float(rv.dropna().autocorr(lag=1))
    return {
        "oos_har": oos_har,
        "sp_har":  float(np.nanmean(sp_har_list)) if sp_har_list else np.nan,
        "oos_xgb": oos_xgb,
        "sp_xgb":  float(np.nanmean(sp_xgb_list)) if sp_xgb_list else np.nan,
        "ac1":     ac1,
    }

# ---------------------------------------------------------------------------
# Trend signals
# ---------------------------------------------------------------------------

def sig_ma_crossover(df: pd.DataFrame) -> pd.Series:
    fast = df["Close"].rolling(MA_FAST).mean()
    slow = df["Close"].rolling(MA_SLOW).mean()
    s = pd.Series(np.where(fast > slow, 1.0, -1.0), index=df.index)
    s[fast.isna() | slow.isna()] = np.nan
    return s


def sig_ts_momentum(df: pd.DataFrame) -> pd.Series:
    r = np.log(df["Close"] / df["Close"].shift(MOM_PERIOD))
    s = pd.Series(np.where(r >= 0, 1.0, -1.0), index=df.index)
    s[r.isna()] = np.nan
    return s

# ---------------------------------------------------------------------------
# Statistics helpers
# ---------------------------------------------------------------------------

def annl_sharpe(r) -> float:
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 20:
        return np.nan
    std = r.std()
    return float(r.mean() / std * np.sqrt(252)) if std > 1e-12 else 0.0


def max_drawdown(r) -> float:
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    if not len(r):
        return np.nan
    cum = np.cumprod(1.0 + r)
    return float((cum / np.maximum.accumulate(cum) - 1.0).min())

# ---------------------------------------------------------------------------
# Backtest (vectorized)
# ---------------------------------------------------------------------------

def backtest(
    df: pd.DataFrame,
    signal: pd.Series,
    oos_vol: pd.Series,    # vol-targeted forecast (AB-RV units), aligned to df.index
    roll_vol: pd.Series,   # rolling-21d AB-RV (control), aligned to df.index
    spearman: float,
    cost_rt: float,
) -> dict:
    """
    Backtest one instrument under two sizing regimes.

    Signal determined at close of bar t; position and size held on bar t+1.
    Costs applied at the bar where a reversal occurs.

    Both "roll" (rolling-21d AB-RV) and "targeted" (HAR-RV/XGB) use
    the same AB-RV-based denominators for a fair comparison.
    Where OOS forecast is NaN (pre-warm-up period), falls back to roll_vol.
    """
    log_r   = np.log(df["Close"] / df["Close"].shift(1))

    use_targeted = (spearman >= VOL_SPEARMAN_GATE) and oos_vol.notna().any()

    # Fill NaN OOS forecast (pre-window period) with rolling vol fallback
    vol_tgt = oos_vol.fillna(roll_vol).clip(lower=1e-8) if use_targeted else roll_vol
    vol_ctl = roll_vol.clip(lower=1e-8)

    sz_tgt = (DAILY_TV / vol_tgt).clip(upper=MAX_SCALE)
    sz_ctl = (DAILY_TV / vol_ctl).clip(upper=MAX_SCALE)

    # Shift: size/signal decided at t-1 drives return at t
    active_sig = signal.shift(1)
    sz_tgt_act = sz_tgt.shift(1)
    sz_ctl_act = sz_ctl.shift(1)

    pnl_ctl_g = active_sig * sz_ctl_act * log_r
    pnl_tgt_g = active_sig * sz_tgt_act * log_r

    # Cost on flip: active_sig[t] != active_sig[t-1]  →  pay cost at t
    prev_sig  = signal.shift(2)
    flip      = (active_sig != prev_sig) & active_sig.notna() & prev_sig.notna()
    cost_ctl  = flip.astype(float) * cost_rt * sz_ctl_act.fillna(0.0)
    cost_tgt  = flip.astype(float) * cost_rt * sz_tgt_act.fillna(0.0)

    pnl_ctl_n = pnl_ctl_g - cost_ctl
    pnl_tgt_n = pnl_tgt_g - cost_tgt

    return {
        "roll_gross": pnl_ctl_g,
        "roll_net":   pnl_ctl_n,
        "tgt_gross":  pnl_tgt_g,
        "tgt_net":    pnl_tgt_n,
        "use_tgt":    use_targeted,
        "spearman":   spearman,
    }

# ---------------------------------------------------------------------------
# Portfolio aggregation
# ---------------------------------------------------------------------------

def portfolio_stats(series_list: list[pd.Series]) -> dict:
    if not series_list:
        return {"sharpe": np.nan, "maxdd": np.nan}
    mat  = pd.concat(series_list, axis=1).sort_index()
    port = mat.mean(axis=1).values
    return {"sharpe": annl_sharpe(port), "maxdd": max_drawdown(port)}

# ---------------------------------------------------------------------------
# Per-instrument runner
# ---------------------------------------------------------------------------

def _align_to_d1(series: pd.Series, d1_index: pd.DatetimeIndex) -> pd.Series:
    """
    Align a daily AB-RV series (indexed at UTC midnight) to the D1 bar index.

    MT5 D1 bars may be stamped at midnight UTC or at server close (e.g. 22:00
    UTC).  We match on normalized UTC date (floor to midnight) so both sides
    compare the same calendar day.
    """
    d1_norm = d1_index.normalize()                  # midnight UTC version of D1 index
    aligned = series.reindex(d1_norm)               # lookup by midnight UTC
    aligned.index = d1_index                        # restore original D1 timestamps
    return aligned


def run_ticker(ticker: str, mt5) -> dict | None:
    # ── D1 OHLCV (for signals and log returns) ───────────────────────────────
    df_d1 = fetch_d1(ticker, mt5)
    min_d1 = WF_TRAIN_BARS + WF_PURGE_BARS + WF_TEST_BARS + MA_SLOW + 10
    if df_d1 is None or len(df_d1) < min_d1:
        n = len(df_d1) if df_d1 is not None else 0
        print(f"  [{ticker}] skip — {n} D1 bars (need ≥{min_d1})")
        return None

    # ── H1 → daily AB-RV ─────────────────────────────────────────────────────
    daily_rv_df = build_daily_rv(ticker, mt5)
    if daily_rv_df is None:
        print(f"  [{ticker}] skip — insufficient H1 data for daily RV construction")
        return None

    rv = daily_rv_df["RV_cc"]   # primary: sum of |H1 log_ret|

    # ── Vol forecast walk-forward on daily AB-RV ──────────────────────────────
    fc     = vol_forecast_wf_ab(rv)
    sp_har = fc["sp_har"]
    sp_xgb = fc["sp_xgb"]
    ac1    = fc["ac1"]

    # Select better model
    if np.isfinite(sp_xgb) and sp_xgb > sp_har:
        best_oos   = fc["oos_xgb"]
        best_sp    = sp_xgb
        best_model = "XGB"
    else:
        best_oos   = fc["oos_har"]
        best_sp    = sp_har
        best_model = "HAR-RV"

    # Rolling 21d AB-RV for control (fair baseline — same series as targeted)
    roll_rv_daily = rv.rolling(21).mean()

    # Align both vol series to D1 index
    oos_aligned  = _align_to_d1(best_oos,       df_d1.index)
    roll_aligned = _align_to_d1(roll_rv_daily,  df_d1.index)

    # Fall back to D1 abs|log_ret| rolling vol where AB-RV has no coverage
    d1_roll_fallback = (np.log(df_d1["Close"] / df_d1["Close"].shift(1))
                        .abs().rolling(21).mean())
    roll_aligned = roll_aligned.fillna(d1_roll_fallback).clip(lower=1e-8)

    cost = RT_COST.get(ticker, DEFAULT_COST)
    use_flag = (f"[{best_model}]" if best_sp >= VOL_SPEARMAN_GATE
                else "[roll-fallback]")

    sp_h = f"{sp_har:+.4f}" if np.isfinite(sp_har) else "  n/a"
    sp_x = f"{sp_xgb:+.4f}" if np.isfinite(sp_xgb) else "  n/a"
    print(f"\n  [{ticker}]  D1={len(df_d1)} bars  AB-RV={len(rv)} days  "
          f"AC(1)={ac1:+.4f}")
    print(f"    HAR-RV Spearman={sp_h}  XGB Spearman={sp_x}  "
          f"best={best_model} {best_sp:+.4f}  {use_flag}")

    out: dict = {
        "ticker":     ticker,
        "spearman":   best_sp,
        "sp_har":     sp_har,
        "sp_xgb":     sp_xgb,
        "ac1":        ac1,
        "best_model": best_model,
        "signals":    {},
    }

    for name, fn in [("ma_cross", sig_ma_crossover), ("ts_mom", sig_ts_momentum)]:
        signal = fn(df_d1)
        r      = backtest(df_d1, signal, oos_aligned, roll_aligned, best_sp, cost)

        def _s(key):
            v = annl_sharpe(r[key].values)
            return f"{v:>+6.3f}" if np.isfinite(v) else "   n/a"

        dd_ctl = max_drawdown(r["roll_net"].values)
        dd_tgt = max_drawdown(r["tgt_net"].values)
        print(f"    {name:<10}  "
              f"roll gross={_s('roll_gross')}  net={_s('roll_net')}  DD={dd_ctl:>+6.3f}  |  "
              f"tgt  gross={_s('tgt_gross')}   net={_s('tgt_net')}  DD={dd_tgt:>+6.3f}"
              f"  {use_flag}")

        out["signals"][name] = r

    return out

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--universe", type=str, default=None,
                        help="Comma-separated tickers (default: all)")
    args = parser.parse_args()

    universe = args.universe.split(",") if args.universe else DEFAULT_UNIVERSE

    print("=" * 80)
    print("DIVERSIFIED TREND FOLLOWING  v2")
    print(f"Universe : {len(universe)} instruments")
    print(f"Signals  : MA {MA_FAST}/{MA_SLOW} crossover  |  {MOM_PERIOD}-day TS momentum")
    print(f"Walk-fwd : {WF_TRAIN_BARS}d train / {WF_TEST_BARS}d test / {WF_PURGE_BARS}d purge  (D1)")
    print(f"Vol src  : Andersen-Bollerslev daily RV from H1  (sum of |H1 log_ret|/day)")
    print(f"Sizing   : HAR-RV or XGB (best OOS Spearman) where Spearman ≥ "
          f"{VOL_SPEARMAN_GATE}, rolling-21d AB-RV otherwise")
    print(f"Target vol: {TARGET_VOL_ANN*100:.0f}% annual per instrument")
    print(f"\nPre-committed gate:")
    print(f"  Portfolio net Sharpe > 0.4  AND  vol-targeted > rolling-vol")
    print("=" * 80)

    mt5    = _init_mt5()
    loaded = []
    for ticker in universe:
        r = run_ticker(ticker, mt5)
        if r:
            loaded.append(r)
    mt5.shutdown()

    if not loaded:
        print("\nNo instruments loaded — check MT5 connection and symbol names.")
        return

    n_tgt = sum(1 for r in loaded if r["spearman"] >= VOL_SPEARMAN_GATE)
    print(f"\n{len(loaded)}/{len(universe)} loaded  "
          f"| {n_tgt} use vol-targeted sizing (Spearman ≥ {VOL_SPEARMAN_GATE})")

    sig_labels = {
        "ma_cross": f"MA {MA_FAST}/{MA_SLOW} crossover",
        "ts_mom":   f"{MOM_PERIOD}-day TS momentum",
    }

    # ── Portfolio results ─────────────────────────────────────────────────────
    print("\n" + "=" * 80)
    print("PORTFOLIO RESULTS  (equal-risk contribution, D1 signals, AB-RV sizing)")
    print("=" * 80)

    gate_pass: dict[str, bool] = {}

    for sig in ["ma_cross", "ts_mom"]:
        roll_net_l, tgt_net_l   = [], []
        roll_grs_l, tgt_grs_l   = [], []

        for r in loaded:
            sr = r["signals"].get(sig)
            if sr is None:
                continue
            roll_net_l.append(sr["roll_net"].dropna())
            tgt_net_l.append(sr["tgt_net"].dropna())
            roll_grs_l.append(sr["roll_gross"].dropna())
            tgt_grs_l.append(sr["tgt_gross"].dropna())

        ps_roll_n = portfolio_stats(roll_net_l)
        ps_tgt_n  = portfolio_stats(tgt_net_l)
        ps_roll_g = portfolio_stats(roll_grs_l)
        ps_tgt_g  = portfolio_stats(tgt_grs_l)

        beats   = ps_tgt_n["sharpe"] > ps_roll_n["sharpe"]
        gate_ok = ps_tgt_n["sharpe"] > 0.4 and beats
        gate_pass[sig] = gate_ok

        n_tgt_sig = sum(1 for r in loaded
                        if r["signals"].get(sig, {}).get("use_tgt", False))

        print(f"\n  Signal: {sig_labels[sig]}")
        print(f"  {'Method':<30}  {'Gross Sharpe':>13}  {'Net Sharpe':>11}  {'Max DD':>8}")
        print(f"  {'-'*67}")
        print(f"  {'Rolling-21d AB-RV (control)':<30}  "
              f"{ps_roll_g['sharpe']:>+13.4f}  "
              f"{ps_roll_n['sharpe']:>+11.4f}  "
              f"{ps_roll_n['maxdd']:>+8.4f}")
        print(f"  {'Vol-targeted (HAR-RV/XGB)':<30}  "
              f"{ps_tgt_g['sharpe']:>+13.4f}  "
              f"{ps_tgt_n['sharpe']:>+11.4f}  "
              f"{ps_tgt_n['maxdd']:>+8.4f}")
        print(f"  Instruments using vol-targeted: {n_tgt_sig}/{len(loaded)}")
        print(f"  Vol-targeted beats rolling:     {'YES' if beats else 'NO'}")
        print(f"  GATE: {'PASSES' if gate_ok else 'FAILS'}  "
              f"(net Sharpe {ps_tgt_n['sharpe']:+.3f} vs threshold 0.4)")

    # ── Per-instrument summary ────────────────────────────────────────────────
    print("\n" + "=" * 80)
    print("PER-INSTRUMENT  (AC(1) of daily AB-RV, Spearman, net Sharpe)")
    print(f"  {'Ticker':<8}  {'AC(1)':>6}  {'Spearman':>8}  {'Model':>6}  "
          f"{'MA roll':>8}  {'MA tgt':>7}  "
          f"{'Mom roll':>9}  {'Mom tgt':>8}  {'Tgt?':>5}")
    print("  " + "-" * 78)

    for r in sorted(loaded, key=lambda x: x["ticker"]):
        ticker = r["ticker"]
        sp     = r["spearman"]
        ac1    = r["ac1"]
        model  = r["best_model"][:3]
        sp_s   = f"{sp:>+8.4f}" if np.isfinite(sp) else "     n/a"
        ac_s   = f"{ac1:>+6.4f}" if np.isfinite(ac1) else "   n/a"
        tgt    = "YES" if sp >= VOL_SPEARMAN_GATE else " no"

        def _col(sig, key):
            sr = r["signals"].get(sig)
            if sr is None:
                return "     n/a"
            v = annl_sharpe(sr[key].values)
            return f"{v:>+8.4f}" if np.isfinite(v) else "     n/a"

        print(f"  {ticker:<8}  {ac_s}  {sp_s}  {model:>6}  "
              f"{_col('ma_cross','roll_net'):>8}  {_col('ma_cross','tgt_net'):>7}  "
              f"{_col('ts_mom','roll_net'):>9}  {_col('ts_mom','tgt_net'):>8}  {tgt:>5}")

    # ── Gate summary ──────────────────────────────────────────────────────────
    print("\n" + "=" * 80)
    print("GATE SUMMARY")
    print("  Condition: portfolio net Sharpe > 0.4  AND  vol-targeted > rolling-vol")
    for sig, ok in gate_pass.items():
        print(f"  {sig_labels[sig]:<34}  {'PASSES' if ok else 'FAILS'}")
    overall = any(gate_pass.values())
    print(f"\n  OVERALL: {'PASSES' if overall else 'FAILS'} "
          f"({'at least one signal passes' if overall else 'no signal passes'})")
    print("=" * 80)


if __name__ == "__main__":
    main()
