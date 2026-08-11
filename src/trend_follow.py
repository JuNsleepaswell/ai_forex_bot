#!/usr/bin/env python3
"""
trend_follow.py  v1
Diversified trend following with vol-targeted sizing.

Signal:   50/200 MA crossover  |  252-day time-series momentum (Moskowitz/Ooi/Pedersen)
Universe: all D1 instruments available from MT5 (skips missing/short series)
Sizing:
  - Vol-targeted (HAR-RV, Corsi 2009): instruments where OOS Spearman >= 0.30
  - Rolling-21d realized vol:           all instruments (control baseline)
  Vol forecast is D1 HAR-RV walk-forward, independent of vol_forecast.py (H1).
Walk-forward: 756d train / 252d test / 5d purge  (D1 bars, ~3yr/1yr/1wk)
Costs:    round-trip spread applied on every signal flip
Target vol: 15% annual per instrument (equal-risk contribution at portfolio level)
Gross and net both reported; gate is on net.

Pre-committed gate:
  Portfolio net Sharpe > 0.4 over the full walk-forward period.
  Vol-targeted portfolio net Sharpe > rolling-vol (control) net Sharpe.
  Both conditions must hold; neither relaxed after seeing results.

Usage:
  python src/trend_follow.py
  python src/trend_follow.py --universe EURUSD,GBPUSD,XAUUSD
"""

import argparse
import warnings

import numpy as np
import pandas as pd
from scipy import stats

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
VOL_SPEARMAN_GATE = 0.30  # minimum OOS Spearman to use HAR-RV sizing

# Sizing
TARGET_VOL_ANN  = 0.15   # 15% annual vol target per instrument
DAILY_TV        = TARGET_VOL_ANN / np.sqrt(252)
MAX_SCALE       = 3.0    # cap on vol-scaling multiplier

# Trend signal parameters
MA_FAST    = 50
MA_SLOW    = 200
MOM_PERIOD = 252   # 12-month time-series momentum

# HAR-RV features at D1 frequency
HAR_COLS = ["HAR_h", "HAR_d", "HAR_w", "HAR_m"]

# Round-trip cost as fraction of price (applied once per signal flip)
# Represents bid-ask spread on entry+exit of a reversed position.
RT_COST: dict[str, float] = {
    "EURUSD": 0.00010, "GBPUSD": 0.00010, "USDJPY": 0.00010,
    "AUDUSD": 0.00010, "NZDUSD": 0.00015, "USDCAD": 0.00015,
    "USDCHF": 0.00015, "EURGBP": 0.00015, "EURJPY": 0.00015,
    "GBPJPY": 0.00020, "AUDJPY": 0.00015, "EURCAD": 0.00020,
    "GBPCAD": 0.00025, "EURAUD": 0.00020, "GBPAUD": 0.00025,
    "XAUUSD": 0.00020, "XAGUSD": 0.00050,
}
DEFAULT_COST = 0.00025
N_FETCH      = 6000   # D1 bars requested from MT5 (~24 years)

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
    df = df[df["Volume"] > 0].copy()
    return df

# ---------------------------------------------------------------------------
# Vol forecast  —  HAR-RV walk-forward at D1
# ---------------------------------------------------------------------------

def _abs_log_ret(df: pd.DataFrame) -> pd.Series:
    return np.log(df["Close"] / df["Close"].shift(1)).abs()


def _har_features(rv: pd.Series) -> pd.DataFrame:
    """
    HAR-RV (Corsi 2009) features for daily data.
    All features are lagged so they use no future information.
    """
    out = pd.DataFrame(index=rv.index)
    out["HAR_h"] = rv.shift(1)                    # 1-day lag  (hourly proxy)
    out["HAR_d"] = rv.shift(1).rolling(5).mean()  # 5-day mean (daily)
    out["HAR_w"] = rv.shift(1).rolling(21).mean() # 21-day mean (weekly)
    out["HAR_m"] = rv.shift(1).rolling(63).mean() # 63-day mean (monthly)
    return out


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


def vol_forecast_wf(df: pd.DataFrame) -> tuple[pd.Series, float]:
    """
    Walk-forward HAR-RV vol forecast at D1.

    Returns
    -------
    oos_vol   : Series (NaN outside test windows)
    spearman  : aggregate OOS Spearman across all windows
    """
    rv      = _abs_log_ret(df)
    har     = _har_features(rv)
    rv_arr  = rv.values
    har_arr = har.values
    n       = len(df)

    oos = pd.Series(np.nan, index=df.index, dtype=float)
    spearmans: list[float] = []

    start = WF_TRAIN_BARS
    while start + WF_PURGE_BARS + WF_TEST_BARS <= n:
        tr_end   = start
        te_start = tr_end + WF_PURGE_BARS
        te_end   = te_start + WF_TEST_BARS

        y_tr  = rv_arr[tr_end - WF_TRAIN_BARS : tr_end]
        h_tr  = har_arr[tr_end - WF_TRAIN_BARS : tr_end]
        y_te  = rv_arr[te_start : te_end]
        h_te  = har_arr[te_start : te_end]

        pred = _har_ols(h_tr, y_tr, h_te)
        oos.iloc[te_start:te_end] = pred

        valid = np.isfinite(pred) & np.isfinite(y_te)
        if valid.sum() > 20:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                rho, _ = stats.spearmanr(y_te[valid], pred[valid])
            if np.isfinite(rho):
                spearmans.append(float(rho))

        start += WF_TEST_BARS

    agg_sp = float(np.nanmean(spearmans)) if spearmans else np.nan
    return oos, agg_sp

# ---------------------------------------------------------------------------
# Trend signals
# ---------------------------------------------------------------------------

def sig_ma_crossover(df: pd.DataFrame) -> pd.Series:
    """Long when MA50 > MA200, short otherwise. NaN before enough bars."""
    fast = df["Close"].rolling(MA_FAST).mean()
    slow = df["Close"].rolling(MA_SLOW).mean()
    s = pd.Series(np.where(fast > slow, 1.0, -1.0), index=df.index)
    s[fast.isna() | slow.isna()] = np.nan
    return s


def sig_ts_momentum(df: pd.DataFrame) -> pd.Series:
    """Sign of 252-day log return (Moskowitz et al. 2012). NaN before enough bars."""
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
    oos_vol: pd.Series,
    spearman: float,
    cost_rt: float,
) -> dict:
    """
    Backtest one instrument under two sizing regimes.

    Mechanics
    ---------
    - Signal determined at close of bar t; position held on bar t+1.
    - Vol estimate at bar t used for sizing bar t+1.
    - Cost is applied at the bar where a reversal occurs.
    - Both gross (no cost) and net returned.

    Returns
    -------
    dict with keys: roll_gross, roll_net, har_gross, har_net (all pd.Series),
                    use_har (bool), spearman (float)
    """
    log_r   = np.log(df["Close"] / df["Close"].shift(1))
    rv_raw  = _abs_log_ret(df)
    roll_v  = rv_raw.rolling(21).mean().clip(lower=1e-8)

    use_har = (spearman >= VOL_SPEARMAN_GATE) and oos_vol.notna().any()
    vol_har = oos_vol.clip(lower=1e-8) if use_har else roll_v

    # Position size at bar t (applied to bar t+1 return)
    sz_roll = (DAILY_TV / roll_v).clip(upper=MAX_SCALE)
    sz_har  = (DAILY_TV / vol_har).clip(upper=MAX_SCALE)

    # Shift by 1: the size and signal active on bar t come from bar t-1
    active_sig   = signal.shift(1)       # sig[t-1] drives return[t]
    sz_roll_act  = sz_roll.shift(1)
    sz_har_act   = sz_har.shift(1)

    pnl_roll_g = active_sig * sz_roll_act * log_r
    pnl_har_g  = active_sig * sz_har_act  * log_r

    # Flip detection: active signal changed from bar t-2 to bar t-1
    prev_sig  = signal.shift(2)
    flip      = (active_sig != prev_sig) & active_sig.notna() & prev_sig.notna()
    cost_roll = flip.astype(float) * cost_rt * sz_roll_act.fillna(0.0)
    cost_har  = flip.astype(float) * cost_rt * sz_har_act.fillna(0.0)

    pnl_roll_n = pnl_roll_g - cost_roll
    pnl_har_n  = pnl_har_g  - cost_har

    return {
        "roll_gross": pnl_roll_g,
        "roll_net":   pnl_roll_n,
        "har_gross":  pnl_har_g,
        "har_net":    pnl_har_n,
        "use_har":    use_har,
        "spearman":   spearman,
    }

# ---------------------------------------------------------------------------
# Portfolio aggregation
# ---------------------------------------------------------------------------

def portfolio_stats(series_list: list[pd.Series]) -> dict:
    """
    Equal-weight mean of all instrument PnL series (each already vol-scaled).
    Instruments enter when their data starts; outer join pads missing with NaN.
    """
    if not series_list:
        return {"sharpe": np.nan, "maxdd": np.nan}
    mat  = pd.concat(series_list, axis=1).sort_index()
    port = mat.mean(axis=1).values
    return {"sharpe": annl_sharpe(port), "maxdd": max_drawdown(port)}

# ---------------------------------------------------------------------------
# Per-instrument runner
# ---------------------------------------------------------------------------

def run_ticker(ticker: str, mt5) -> dict | None:
    df = fetch_d1(ticker, mt5)
    min_needed = WF_TRAIN_BARS + WF_PURGE_BARS + WF_TEST_BARS + MA_SLOW + 10
    if df is None or len(df) < min_needed:
        n = len(df) if df is not None else 0
        print(f"  [{ticker}] skip — {n} bars (need ≥{min_needed})")
        return None

    # Vol forecast walk-forward
    oos_vol, spearman = vol_forecast_wf(df)
    har_flag = "HAR-RV" if spearman >= VOL_SPEARMAN_GATE else "roll  "

    cost   = RT_COST.get(ticker, DEFAULT_COST)
    sigs   = [("ma_cross", sig_ma_crossover), ("ts_mom", sig_ts_momentum)]
    ticker_res: dict = {"ticker": ticker, "spearman": spearman, "signals": {}}

    sp_str = f"{spearman:+.4f}" if np.isfinite(spearman) else "  n/a "
    print(f"\n  [{ticker}]  {len(df)} bars  "
          f"({df.index[0].date()} – {df.index[-1].date()})  "
          f"Spearman={sp_str}  sizing={har_flag}  cost={cost*100:.3f}%")

    for name, fn in sigs:
        signal = fn(df)
        r      = backtest(df, signal, oos_vol, spearman, cost)

        def _s(key):
            v = annl_sharpe(r[key].values)
            return f"{v:>+6.3f}" if np.isfinite(v) else "   n/a"

        dd_roll = max_drawdown(r["roll_net"].values)
        dd_har  = max_drawdown(r["har_net"].values)

        print(f"    {name:<10}  "
              f"roll gross={_s('roll_gross')}  net={_s('roll_net')}  DD={dd_roll:>+6.3f}  |  "
              f"HAR  gross={_s('har_gross')}   net={_s('har_net')}  DD={dd_har:>+6.3f}"
              f"  {'[HAR-RV]' if r['use_har'] else '[roll]  '}")

        ticker_res["signals"][name] = r

    return ticker_res

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--universe", type=str, default=None,
                        help="Comma-separated tickers (default: all)")
    args = parser.parse_args()

    universe = (args.universe.split(",") if args.universe
                else DEFAULT_UNIVERSE)

    print("=" * 80)
    print("DIVERSIFIED TREND FOLLOWING  v1")
    print(f"Universe : {len(universe)} instruments")
    print(f"Signals  : MA {MA_FAST}/{MA_SLOW} crossover  |  {MOM_PERIOD}-day TS momentum")
    print(f"Walk-fwd : {WF_TRAIN_BARS}d train / {WF_TEST_BARS}d test / {WF_PURGE_BARS}d purge  (D1)")
    print(f"Sizing   : HAR-RV where OOS Spearman ≥ {VOL_SPEARMAN_GATE}, "
          f"rolling-21d otherwise")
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

    n_har_eligible = sum(1 for r in loaded
                         if r["spearman"] >= VOL_SPEARMAN_GATE)
    print(f"\n{len(loaded)}/{len(universe)} instruments loaded  "
          f"| {n_har_eligible} use HAR-RV sizing (Spearman ≥ {VOL_SPEARMAN_GATE})")

    sig_labels = {
        "ma_cross": f"MA {MA_FAST}/{MA_SLOW} crossover",
        "ts_mom":   f"{MOM_PERIOD}-day TS momentum",
    }

    # ── Portfolio results ────────────────────────────────────────────────────
    print("\n" + "=" * 80)
    print("PORTFOLIO RESULTS  (equal-risk contribution, D1)")
    print("=" * 80)

    gate_pass: dict[str, bool] = {}

    for sig in ["ma_cross", "ts_mom"]:
        roll_net_list, har_net_list = [], []
        roll_grs_list, har_grs_list = [], []

        for r in loaded:
            sr = r["signals"].get(sig)
            if sr is None:
                continue
            roll_net_list.append(sr["roll_net"].dropna())
            har_net_list.append(sr["har_net"].dropna())
            roll_grs_list.append(sr["roll_gross"].dropna())
            har_grs_list.append(sr["har_gross"].dropna())

        ps_roll_net = portfolio_stats(roll_net_list)
        ps_har_net  = portfolio_stats(har_net_list)
        ps_roll_grs = portfolio_stats(roll_grs_list)
        ps_har_grs  = portfolio_stats(har_grs_list)

        beats   = ps_har_net["sharpe"] > ps_roll_net["sharpe"]
        gate_ok = ps_har_net["sharpe"] > 0.4 and beats
        gate_pass[sig] = gate_ok

        n_har = sum(1 for r in loaded
                    if r["signals"].get(sig, {}).get("use_har", False))

        print(f"\n  Signal: {sig_labels[sig]}")
        print(f"  {'Method':<28}  {'Gross Sharpe':>13}  {'Net Sharpe':>11}  {'Max DD':>8}")
        print(f"  {'-'*65}")
        print(f"  {'Rolling-vol (control)':<28}  "
              f"{ps_roll_grs['sharpe']:>+13.4f}  "
              f"{ps_roll_net['sharpe']:>+11.4f}  "
              f"{ps_roll_net['maxdd']:>+8.4f}")
        print(f"  {'HAR-RV vol-targeted':<28}  "
              f"{ps_har_grs['sharpe']:>+13.4f}  "
              f"{ps_har_net['sharpe']:>+11.4f}  "
              f"{ps_har_net['maxdd']:>+8.4f}")
        print(f"  Instruments using HAR-RV sizing: {n_har}/{len(loaded)}")
        print(f"  HAR-RV net Sharpe beats rolling: {'YES' if beats else 'NO'}")
        print(f"  GATE: {'PASSES' if gate_ok else 'FAILS'}  "
              f"(net Sharpe {ps_har_net['sharpe']:+.3f} vs threshold 0.4)")

    # ── Per-instrument summary ───────────────────────────────────────────────
    print("\n" + "=" * 80)
    print("PER-INSTRUMENT  (net Sharpe, both signals)")
    print(f"  {'Ticker':<8}  {'Spearman':>8}  "
          f"{'MA roll':>8}  {'MA HAR':>7}  "
          f"{'Mom roll':>9}  {'Mom HAR':>8}  {'HAR?':>5}")
    print("  " + "-" * 66)

    for r in sorted(loaded, key=lambda x: x["ticker"]):
        ticker = r["ticker"]
        sp     = r["spearman"]
        sp_s   = f"{sp:>+8.4f}" if np.isfinite(sp) else "     n/a"
        har    = "YES" if sp >= VOL_SPEARMAN_GATE else " no"

        def _col(sig, key):
            sr = r["signals"].get(sig)
            if sr is None:
                return "     n/a"
            v = annl_sharpe(sr[key].values)
            return f"{v:>+8.4f}" if np.isfinite(v) else "     n/a"

        print(f"  {ticker:<8}  {sp_s}  "
              f"{_col('ma_cross','roll_net'):>8}  {_col('ma_cross','har_net'):>7}  "
              f"{_col('ts_mom','roll_net'):>9}  {_col('ts_mom','har_net'):>8}  {har:>5}")

    # ── Gate summary ─────────────────────────────────────────────────────────
    print("\n" + "=" * 80)
    print("GATE SUMMARY")
    print("  Condition: portfolio net Sharpe > 0.4  AND  HAR-RV > rolling-vol")
    for sig, ok in gate_pass.items():
        print(f"  {sig_labels[sig]:<34}  {'PASSES' if ok else 'FAILS'}")
    overall = any(gate_pass.values())
    print(f"\n  OVERALL: {'PASSES' if overall else 'FAILS'} "
          f"({'at least one signal passes' if overall else 'no signal passes'})")
    print("=" * 80)


if __name__ == "__main__":
    main()
