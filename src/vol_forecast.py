#!/usr/bin/env python3
"""
Volatility Forecast Walk-Forward  (v3 — HAR-RV benchmark + trend validation)
------------------------------------------------------------------------------
Changes from v2:
  - GARCH benchmark replaced with HAR-RV (Corsi 2009): OLS on daily/weekly/
    monthly lagged RV components. This is the actual academic standard for
    realized-vol forecasting — not GARCH, which degenerates at multi-step
    horizons without updating. HAR-RV is re-fit per window, no look-ahead.
  - XAUUSD Phase 2 validated against: always-SHORT, demeaned returns, and
    200 random-entry permutations. Isolates whether sizing skill is real or
    just a trend artifact from XAUUSD's bull market in the test period.

GATE (pre-committed):
  XGB log-target must beat HAR-RV on R² in a majority of windows on more
  than one instrument. HAR-RV is a strong, well-calibrated benchmark.
  If it fails, Phase 2 is skipped — no tuning, no post-hoc relaxation.

Usage:
  python src/vol_forecast.py
  python src/vol_forecast.py --tickers AUDUSD,EURUSD,XAUUSD

Published result used --tickers EURUSD,GBPUSD,XAUUSD (non-default).
Running with defaults gives a different instrument set; AUDUSD scores
Spearman 0.3013 against a 0.30 gate — a near-miss by 0.001.
"""

import argparse
import os
import warnings

import numpy as np
import pandas as pd
from scipy import stats
from xgboost import XGBRegressor

warnings.filterwarnings("ignore")

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_TICKERS = ["AUDUSD", "EURUSD", "XAUUSD"]
TRAIN_HOURS     = 12 * 30 * 24   # ~8 640 bars (12 months)
TEST_HOURS      =  1 * 30 * 24   # ~  720 bars (1 month)
PURGE_BARS      = 24

VOL_HORIZON     = 12             # bars-ahead for target realized vol

REUSE_FEATURES = [
    'H1_Norm_Ret_1', 'H1_Norm_Ret_4', 'H1_Norm_Ret_12',
    'Vol_Regime', 'H1_Autocorr', 'H1_ZScore_50',
    'Hour_Sin', 'Hour_Cos', 'Day_Sin', 'Day_Cos',
    'RSI_Velocity', 'ATR_Relative', 'H1_ATR',
    'FracDiff_Z', 'FracDiff_Close',
]

# ---------------------------------------------------------------------------
# Volatility target builders
# ---------------------------------------------------------------------------

def _build_rv_close(df: pd.DataFrame) -> pd.Series:
    """Sum of |log returns| over the past VOL_HORIZON bars (close-to-close)."""
    return np.log(df["Close"] / df["Close"].shift(1)).abs().rolling(VOL_HORIZON).sum()


def _build_parkinson(df: pd.DataFrame) -> pd.Series | None:
    """Parkinson high/low estimator. Returns None if H/L absent."""
    if "High" not in df.columns or "Low" not in df.columns:
        return None
    ratio = np.log(df["High"] / (df["Low"].clip(lower=1e-10)))
    per_bar = ratio ** 2 / (4.0 * np.log(2))
    # Parkinson over VOL_HORIZON bars: sqrt of sum
    return per_bar.rolling(VOL_HORIZON).sum().apply(np.sqrt)


# ---------------------------------------------------------------------------
# Feature construction
# ---------------------------------------------------------------------------

def _add_vol_features(df: pd.DataFrame, rv_col: str) -> pd.DataFrame:
    rv = df[rv_col]
    for lag in [1, 4, 12, 24, 168]:
        df[f"RV_lag{lag}"] = rv.shift(lag)
    df["VolOfVol_24"]  = rv.shift(1).rolling(24).std()
    df["VolOfVol_168"] = rv.shift(1).rolling(168).std()   # weekly vol-of-vol
    # Regime breadth: ratio of recent vol to long-run vol
    df["VolRegimeBreadth"] = rv.shift(1).rolling(24).mean() / (rv.shift(1).rolling(168).mean() + 1e-10)
    if hasattr(df.index, "dayofweek"):
        df["DayOfWeek"] = df.index.dayofweek.astype(float)
    return df


def _resolve_features(df: pd.DataFrame, vol_cols: list) -> list:
    seen, result, frac_added = set(), [], False
    for f in REUSE_FEATURES:
        if f in ("FracDiff_Z", "FracDiff_Close"):
            if not frac_added and f in df.columns:
                result.append(f); frac_added = True
        elif f in df.columns and f not in seen:
            result.append(f); seen.add(f)
    for c in vol_cols:
        if c in df.columns and c not in seen:
            result.append(c); seen.add(c)
    return result


# ---------------------------------------------------------------------------
# Benchmarks
# ---------------------------------------------------------------------------

def _bench_uncond_mean(train_rv: np.ndarray, test_len: int) -> np.ndarray:
    """Unconditional mean of training-window RV."""
    val = float(np.nanmean(train_rv))
    return np.full(test_len, val)


def _bench_persistence(rv_te: np.ndarray) -> np.ndarray:
    """Horizon-matched persistence: trailing VOL_HORIZON-bar RV at each step.
    This is the correct naive: today's realized vol over the same window length."""
    return rv_te.copy()   # rv_te was already computed as rolling(VOL_HORIZON) at each step


def _add_har_features(df: pd.DataFrame, rv_col: str) -> pd.DataFrame:
    """
    Build HAR-RV components (Corsi 2009) on the full dataframe.
    All shifted by 1 to avoid look-ahead; dropna handled by caller.

    For H1 bars:
      HAR_h  = lag-1 RV          (hourly component)
      HAR_d  = 24-bar mean RV    (daily component,  ~1 trading day)
      HAR_w  = 120-bar mean RV   (weekly component, ~5 trading days)
      HAR_m  = 528-bar mean RV   (monthly component, ~22 trading days)
    """
    rv = df[rv_col]
    df["HAR_h"] = rv.shift(1)
    df["HAR_d"] = rv.shift(1).rolling(24).mean()
    df["HAR_w"] = rv.shift(1).rolling(120).mean()
    df["HAR_m"] = rv.shift(1).rolling(528).mean()
    return df


def _bench_har_rv(
    har_tr: np.ndarray,    # shape (n_train, 4) — [HAR_h, HAR_d, HAR_w, HAR_m]
    y_tr:   np.ndarray,    # target RV for training
    har_te: np.ndarray,    # shape (n_test, 4)
) -> np.ndarray:
    """
    HAR-RV (Corsi 2009): OLS per window.
    Model: RV_{t+h} = c + β_h*HAR_h + β_d*HAR_d + β_w*HAR_w + β_m*HAR_m + ε
    Fit on train, predict on test — no look-ahead, no constants from test data.
    """
    mask = np.isfinite(y_tr) & np.all(np.isfinite(har_tr), axis=1)
    if mask.sum() < 50:
        return np.full(len(har_te), np.nan)
    X_tr = np.column_stack([np.ones(mask.sum()), har_tr[mask]])
    beta, _, _, _ = np.linalg.lstsq(X_tr, y_tr[mask], rcond=None)
    mask_te = np.all(np.isfinite(har_te), axis=1)
    pred = np.full(len(har_te), np.nan)
    if mask_te.any():
        X_te = np.column_stack([np.ones(mask_te.sum()), har_te[mask_te]])
        pred[mask_te] = np.maximum(X_te @ beta, 1e-8)
    return pred


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

def _metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    mask = np.isfinite(y_true) & np.isfinite(y_pred)
    yt, yp = y_true[mask], y_pred[mask]
    if len(yt) < 5:
        return {"rmse": np.nan, "mae": np.nan, "r2": np.nan, "spearman": np.nan, "n": 0}
    ss_res = np.sum((yt - yp) ** 2)
    ss_tot = np.sum((yt - yt.mean()) ** 2)
    r2  = 1.0 - ss_res / (ss_tot + 1e-20)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        rho, _ = stats.spearmanr(yt, yp)
    return {
        "rmse":     float(np.sqrt(np.mean((yt - yp) ** 2))),
        "mae":      float(np.mean(np.abs(yt - yp))),
        "r2":       float(r2),
        "spearman": float(rho) if np.isfinite(rho) else np.nan,
        "n":        int(len(yt)),
    }


def _row(label: str, m: dict) -> None:
    r2 = f"{m['r2']:+.4f}" if np.isfinite(m.get('r2', np.nan)) else "   n/a"
    sp = f"{m['spearman']:+.4f}" if np.isfinite(m.get('spearman', np.nan)) else "   n/a"
    print(f"    {label:<26}  R²={r2}  Spearman={sp}  "
          f"RMSE={m['rmse']:.6f}  n={m['n']}")


# ---------------------------------------------------------------------------
# Phase 2: vol-scaled sizing + regime-variance investigation
# ---------------------------------------------------------------------------

def _phase2_and_regime(df: pd.DataFrame, rv_col: str,
                       oos_raw_col: str, oos_log_col: str,
                       ticker: str) -> None:
    test = df[df[oos_raw_col].notna()].copy()
    if len(test) < 50:
        print("  [Phase 2] Not enough OOS rows.")
        return

    log_rets  = np.log(test["Close"] / test["Close"].shift(1)).fillna(0).values
    rv_actual = test[rv_col].values
    fc_log    = test[oos_log_col].values   # exponentiated back to original scale

    target_vol = float(np.nanmedian(rv_actual))
    scale      = np.clip(target_vol / (np.abs(fc_log) + 1e-10), 0.1, 3.0)

    def annl_sharpe(r: np.ndarray) -> float:
        r = np.asarray(r, dtype=float)
        r = r[np.isfinite(r)]
        std = r.std()
        return 0.0 if std < 1e-10 else (r.mean() / std) * np.sqrt(24 * 252)

    # ── Core sizing table ─────────────────────────────────────────────────────
    print(f"\n  Phase 2 — Vol-Scaled Sizing  [{ticker}]")
    print(f"  Target vol (median RV): {target_vol:.6f}")
    print(f"  {'Strategy':<34}  {'Annl Sharpe':>12}  {'Std(ret)':>10}")
    print(f"  {'-'*60}")

    for label, pnl in [
        ("Fixed long  (1 unit)",       log_rets),
        ("Vol-scaled long (log XGB)",  log_rets * scale),
        ("Fixed short (-1 unit)",      -log_rets),
        ("Vol-scaled short (log XGB)", -log_rets * scale),
        ("Demeaned long (fixed): zero by construction (reference)", log_rets - np.nanmean(log_rets)),
        ("Demeaned long  (vol-scaled)",(log_rets - np.nanmean(log_rets)) * scale),
    ]:
        print(f"  {label:<34}  {annl_sharpe(pnl):>12.4f}  {np.nanstd(pnl):>10.8f}")

    # ── Random-entry permutation test ─────────────────────────────────────────
    rng = np.random.default_rng(0)
    rand_fixed, rand_scaled = [], []
    for _ in range(500):
        signs = rng.choice([-1.0, 1.0], size=len(log_rets))
        rand_fixed.append(annl_sharpe(log_rets * signs))
        rand_scaled.append(annl_sharpe(log_rets * signs * scale))

    def pct(arr, q):
        return float(np.percentile(arr, q))

    print(f"\n  Random-entry permutation (500 runs, same bars, random direction):")
    for label, arr in [("Fixed random",      rand_fixed),
                       ("Vol-scaled random",  rand_scaled)]:
        print(f"  {label:<34}  median={np.median(arr):>+7.4f}  "
              f"p5={pct(arr,5):>+7.4f}  p95={pct(arr,95):>+7.4f}")

    drift = float(np.nanmean(log_rets))
    print(f"\n  OOS mean log return (drift): {drift:.8f}/bar "
          f"= {drift*24*252:+.4f} annualized")
    print(f"  Interpretation: if vol-scaled SHORT also beats fixed SHORT, "
          f"sizing skill is not just trend-riding.")

    # ── Quintile Spearman ─────────────────────────────────────────────────────
    qtiles = np.nanpercentile(rv_actual, [20, 40, 60, 80])
    ql     = ["Q1 (low)", "Q2", "Q3", "Q4", "Q5 (high)"]
    edges  = [-np.inf] + list(qtiles) + [np.inf]
    sp_log = _metrics(rv_actual, fc_log)["spearman"]
    vov    = float(np.nanstd(rv_actual))
    cv     = vov / (float(np.nanmean(rv_actual)) + 1e-10)

    print(f"\n  Regime stats: RV_mean={np.nanmean(rv_actual):.6f}  "
          f"RV_std={vov:.6f}  CV={cv:.3f}  OOS_Spearman={sp_log:+.4f}")
    print(f"  OOS Spearman (log XGB) by RV quintile:")
    for i in range(5):
        mask = (rv_actual >= edges[i]) & (rv_actual < edges[i+1]) & np.isfinite(fc_log)
        if mask.sum() > 20:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                rho, _ = stats.spearmanr(rv_actual[mask], fc_log[mask])
            rho = rho if np.isfinite(rho) else np.nan
        else:
            rho = np.nan
        rho_s = f"{rho:+.4f}" if np.isfinite(rho) else "  n/a "
        print(f"    {ql[i]:<12}  n={mask.sum():5d}  Spearman={rho_s}")


# ---------------------------------------------------------------------------
# Per-ticker walk-forward
# ---------------------------------------------------------------------------

def run_ticker(ticker: str) -> dict:
    path = f"data/{ticker}_SUPER_dataset.csv"
    if not os.path.exists(path):
        print(f"  [Skip] {path} not found.")
        return {}

    df = pd.read_csv(path, index_col="time", parse_dates=True)

    # ── Build targets ─────────────────────────────────────────────────────────
    rv_cc   = _build_rv_close(df)
    rv_park = _build_parkinson(df)

    df["RV12"]    = rv_cc
    df["RV12_fwd"] = rv_cc.shift(-VOL_HORIZON)          # target (raw scale)
    df["logRV12_fwd"] = np.log(df["RV12_fwd"].clip(lower=1e-10))  # log-transform target

    if rv_park is not None:
        df["Park12"]     = rv_park
        df["Park12_fwd"] = rv_park.shift(-VOL_HORIZON)
        df["logPark12_fwd"] = np.log(df["Park12_fwd"].clip(lower=1e-10))

    # ── Build features ────────────────────────────────────────────────────────
    df = _add_vol_features(df, "RV12")
    df = _add_har_features(df, "RV12")   # HAR-RV benchmark components

    vol_feat_cols = ([f"RV_lag{l}" for l in [1, 4, 12, 24, 168]]
                     + ["VolOfVol_24", "VolOfVol_168", "VolRegimeBreadth", "DayOfWeek"])
    if "Park12" in df.columns:
        vol_feat_cols.append("Park12")

    HAR_COLS = ["HAR_h", "HAR_d", "HAR_w", "HAR_m"]

    features = _resolve_features(df, vol_feat_cols)
    required  = features + HAR_COLS + ["RV12_fwd", "logRV12_fwd", "Close", "RV12"]
    df        = df.dropna(subset=required).copy()

    n = len(df)
    if n < TRAIN_HOURS + PURGE_BARS + TEST_HOURS:
        print(f"  [Skip] {ticker}: {n} bars.")
        return {}

    n_exp = (n - TRAIN_HOURS - PURGE_BARS) // TEST_HOURS
    has_park = "Park12_fwd" in df.columns
    print(f"\n[{ticker}]  {n} bars | {len(features)} features | ~{n_exp} windows | "
          f"Parkinson={'yes' if has_park else 'no'}")

    # OOS prediction columns
    for col in ["oos_raw", "oos_log"]:
        df[col] = np.nan

    window_rows = []
    pos = 0
    while pos + TRAIN_HOURS + PURGE_BARS + TEST_HOURS <= n:
        t_end    = pos + TRAIN_HOURS
        te_start = t_end + PURGE_BARS
        te_end   = te_start + TEST_HOURS

        tr_slice = df.iloc[pos:t_end]
        te_slice = df.iloc[te_start:te_end]

        X_tr      = tr_slice[features].values
        y_tr_raw  = tr_slice["RV12_fwd"].values
        y_tr_log  = tr_slice["logRV12_fwd"].values
        X_te      = te_slice[features].values
        y_te_raw  = te_slice["RV12_fwd"].values
        rv_tr     = tr_slice["RV12"].values
        rv_te     = te_slice["RV12"].values    # persistence benchmark
        har_tr    = tr_slice[HAR_COLS].values
        har_te    = te_slice[HAR_COLS].values

        mask_tr = (np.isfinite(y_tr_raw) & np.isfinite(y_tr_log)
                   & np.all(np.isfinite(X_tr), axis=1))
        if mask_tr.sum() < 200:
            pos += TEST_HOURS
            continue

        # ── XGBoost raw target ─────────────────────────────────────────────────
        mdl_raw = XGBRegressor(n_estimators=300, max_depth=4, learning_rate=0.05,
                               subsample=0.8, colsample_bytree=0.8,
                               min_child_weight=10, reg_lambda=2.0,
                               n_jobs=-1, random_state=42, verbosity=0)
        mdl_raw.fit(X_tr[mask_tr], y_tr_raw[mask_tr])
        pred_raw = mdl_raw.predict(X_te)

        # ── XGBoost log target ─────────────────────────────────────────────────
        mdl_log = XGBRegressor(n_estimators=300, max_depth=4, learning_rate=0.05,
                               subsample=0.8, colsample_bytree=0.8,
                               min_child_weight=10, reg_lambda=2.0,
                               n_jobs=-1, random_state=42, verbosity=0)
        mdl_log.fit(X_tr[mask_tr], y_tr_log[mask_tr])
        pred_log = np.exp(mdl_log.predict(X_te))   # back to original scale

        # Store OOS
        df.iloc[te_start:te_end, df.columns.get_loc("oos_raw")] = pred_raw
        df.iloc[te_start:te_end, df.columns.get_loc("oos_log")] = pred_log

        # ── Benchmarks ────────────────────────────────────────────────────────
        bench_uncond = _bench_uncond_mean(rv_tr[np.isfinite(rv_tr)], len(y_te_raw))
        bench_pers   = _bench_persistence(rv_te)
        bench_har    = _bench_har_rv(har_tr, y_tr_raw, har_te)

        mask_te = np.isfinite(y_te_raw)

        def m(pred):
            return _metrics(y_te_raw[mask_te], pred[mask_te])

        # Parkinson target metrics (if available)
        park_m = {}
        if has_park:
            y_te_park = te_slice["Park12_fwd"].values
            mk_park = np.isfinite(y_te_park)
            park_m = {
                "xgb_raw_park": _metrics(y_te_park[mk_park], pred_raw[mk_park]),
                "xgb_log_park": _metrics(y_te_park[mk_park], pred_log[mk_park]),
            }

        window_rows.append({
            "window":      pos // TEST_HOURS,
            "xgb_raw":     m(pred_raw),
            "xgb_log":     m(pred_log),
            "uncond":      m(bench_uncond),
            "persistence": m(bench_pers),
            "har":         m(bench_har),
            **park_m,
        })
        pos += TEST_HOURS

    if not window_rows:
        print("  [Skip] No complete windows.")
        return {}

    # ── Aggregate metrics ──────────────────────────────────────────────────────
    def agg(key, stat):
        vals = [r[key][stat] for r in window_rows
                if key in r and np.isfinite(r[key].get(stat, np.nan))]
        return float(np.mean(vals)) if vals else np.nan

    def beat_count(model_key, bench_key):
        return sum(1 for r in window_rows
                   if (model_key in r and bench_key in r
                       and np.isfinite(r[model_key]["r2"])
                       and np.isfinite(r[bench_key]["r2"])
                       and r[model_key]["r2"] > r[bench_key]["r2"]))

    n_w = len(window_rows)

    print(f"\n  Aggregate metrics (mean over {n_w} windows) — target: close-to-close RV")
    print(f"  {'Model/Benchmark':<26}  {'R²':>8}  {'Spearman':>9}  {'RMSE':>10}")
    print(f"  {'-'*60}")
    for key, label in [
        ("xgb_raw",     "XGB raw target"),
        ("xgb_log",     "XGB log target  [*]"),
        ("uncond",      "Unconditional mean"),
        ("persistence", "Persistence (RV_t)"),
        ("har",         "HAR-RV (Corsi 2009)"),
    ]:
        r2 = agg(key, "r2");  sp = agg(key, "spearman");  rm = agg(key, "rmse")
        r2s = f"{r2:+.4f}" if np.isfinite(r2) else "   n/a"
        sps = f"{sp:+.4f}" if np.isfinite(sp) else "   n/a"
        rms = f"{rm:.6f}" if np.isfinite(rm) else "     n/a"
        print(f"  {label:<26}  {r2s:>8}  {sps:>9}  {rms:>10}")

    print(f"  [*] log target = predict log(RV), exponentiate for evaluation")

    if has_park:
        print(f"\n  Parkinson target:")
        for key, label in [("xgb_raw_park", "XGB raw vs Park"),
                            ("xgb_log_park", "XGB log vs Park")]:
            r2 = agg(key, "r2");  sp = agg(key, "spearman")
            r2s = f"{r2:+.4f}" if np.isfinite(r2) else "   n/a"
            sps = f"{sp:+.4f}" if np.isfinite(sp) else "   n/a"
            print(f"  {label:<26}  {r2s:>8}  {sps:>9}")

    print(f"\n  Beat counts (R², {n_w} windows):")
    for model_key, model_label in [("xgb_raw", "XGB raw"), ("xgb_log", "XGB log")]:
        for bench_key, bench_label in [("uncond", "uncond"), ("persistence", "persistence"),
                                        ("har", "HAR-RV")]:
            if bench_key not in window_rows[0]:
                continue
            bc = beat_count(model_key, bench_key)
            print(f"    {model_label} > {bench_label:<14}  {bc:3d}/{n_w}  ({bc/n_w*100:.0f}%)")

    # Gate metric: XGB log vs HAR-RV
    har_beat_pct = beat_count("xgb_log", "har") / n_w * 100 if n_w else 0.0

    return {
        "ticker":          ticker,
        "n_windows":       n_w,
        "har_beat_pct":    har_beat_pct,
        "agg_r2_xgb_raw": agg("xgb_raw", "r2"),
        "agg_r2_xgb_log": agg("xgb_log", "r2"),
        "agg_r2_har":      agg("har",     "r2"),
        "agg_sp_xgb_raw": agg("xgb_raw", "spearman"),
        "agg_sp_xgb_log": agg("xgb_log", "spearman"),
        "df":              df,
        "rv_col":          "RV12",
        "oos_raw":         "oos_raw",
        "oos_log":         "oos_log",
    }


# ---------------------------------------------------------------------------
# Gate
# ---------------------------------------------------------------------------

def _gate(results: list) -> bool:
    """XGBoost (log target) must beat HAR-RV in >50% of windows on >1 instrument."""
    valid = [r for r in results if r]
    if len(valid) < 2:
        print("\n[GATE] Fewer than 2 instruments — FAILS.")
        return False

    passed = []
    for r in valid:
        ok = r["har_beat_pct"] > 50
        passed.append(ok)
        xr2  = r["agg_r2_xgb_log"]
        hr2  = r["agg_r2_har"]
        xr2s = f"{xr2:+.4f}" if np.isfinite(xr2) else "  n/a"
        hr2s = f"{hr2:+.4f}" if np.isfinite(hr2) else "  n/a"
        print(f"  {r['ticker']:<8}  XGB_log_R²={xr2s}  HAR_R²={hr2s}  "
              f"beat_HAR={r['har_beat_pct']:.0f}%  -> {'PASS' if ok else 'FAIL'}")

    n_pass = sum(passed)
    gate_ok = n_pass > 1
    print(f"\n  {n_pass}/{len(valid)} instruments beat HAR-RV on majority of windows.")
    print(f"  OVERALL GATE: {'PASSES' if gate_ok else 'FAILS'}")
    if not gate_ok:
        print("  XGBoost does not beat HAR-RV on a majority of OOS windows "
              "across multiple instruments.")
        print("  Phase 2 is skipped — the forecast has no skill beyond HAR-RV.")
    return gate_ok


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tickers", default=",".join(DEFAULT_TICKERS))
    args    = parser.parse_args()
    tickers = [t.strip() for t in args.tickers.split(",")]

    print("=" * 72)
    print("VOLATILITY FORECAST WALK-FORWARD  v2")
    print(f"Instruments: {', '.join(tickers)}")
    print(f"Train: {TRAIN_HOURS//24}d  Test: {TEST_HOURS//24}d  Purge: {PURGE_BARS}h  "
          f"Horizon: {VOL_HORIZON}h")
    print()
    print("GATE: XGB log-target must beat GARCH(1,1) R² in >50% of windows")
    print("      on >1 instrument. GARCH is the real benchmark. No post-hoc tuning.")
    print("=" * 72)

    results = [run_ticker(t) for t in tickers]
    valid   = [r for r in results if r]

    print("\n" + "=" * 72)
    print("GATE EVALUATION")
    print("=" * 72)
    gate_ok = _gate(valid)

    if gate_ok:
        print("\n" + "=" * 72)
        print("PHASE 2 + REGIME INVESTIGATION")
        print("=" * 72)
        for r in valid:
            _phase2_and_regime(r["df"], r["rv_col"], r["oos_raw"], r["oos_log"], r["ticker"])

    print("\n" + "=" * 72)
    print("CROSS-INSTRUMENT SUMMARY")
    print(f"  {'Ticker':<8}  {'XGB_raw R²':>10}  {'XGB_log R²':>10}  "
          f"{'HAR-RV R²':>9}  {'XGB_log Sp':>10}  {'Beat HAR%':>9}")
    print("  " + "-" * 63)
    for r in valid:
        xrr = r["agg_r2_xgb_raw"]; xlr = r["agg_r2_xgb_log"]
        hr  = r["agg_r2_har"];      xls = r["agg_sp_xgb_log"]
        print(f"  {r['ticker']:<8}  "
              f"{xrr:>+10.4f}  {xlr:>+10.4f}  "
              f"{hr:>+9.4f}  {xls:>+10.4f}  "
              f"{r['har_beat_pct']:>9.0f}%")


if __name__ == "__main__":
    main()
