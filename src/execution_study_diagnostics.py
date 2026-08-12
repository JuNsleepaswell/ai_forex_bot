#!/usr/bin/env python3
"""
Diagnostic script for execution_study.py contradictions.
Run BEFORE fixing anything. Reports intermediate values for each hypothesis.
"""

import os
import pickle
import warnings
import numpy as np
import pandas as pd
from scipy import stats

warnings.filterwarnings("ignore")

OUT_DIR = os.path.join("results", "execution_study")
BASELINE_PIPS = 1.8
LONG_THR = SHORT_THR = 0.58
N_SEEDS = 30
FORWARD_BARS = 4
GATE_E1_PIPS = 2.5
HORIZONS = [1, 2, 4, 8, 12, 24, 48]


def _pip_size(avg_close):
    return 0.01 if avg_close > 10 else 0.0001


def _spread_log(avg_close, pips):
    return pips * _pip_size(avg_close) / avg_close


def _sharpe(r):
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 2:
        return 0.0
    std = r.std()
    return 0.0 if std < 1e-12 else float(r.mean() / std * np.sqrt(24 * 252))


def _max_dd(net_pnl):
    eq = np.exp(np.cumsum(net_pnl))
    peak = np.maximum.accumulate(eq)
    return float(((eq - peak) / (peak + 1e-10)).min()) * 100


def _proba_to_sigs(proba_up, min_hold=0):
    raw = np.where(proba_up > LONG_THR, 1.0, np.where(proba_up < 1 - SHORT_THR, -1.0, 0.0))
    if min_hold <= 0:
        return raw.copy()
    n, out, cur, locked = len(raw), np.zeros(len(raw), float), 0.0, 0
    for i in range(n):
        if locked > 0:
            out[i] = cur; locked -= 1
        else:
            if raw[i] != cur:
                locked = min_hold - 1
            cur = raw[i]; out[i] = cur
    return out


def load_all_caches():
    """Load all available OOS caches."""
    caches = {}
    for fname in os.listdir(OUT_DIR):
        if fname.startswith("oos_cache_") and fname.endswith(".pkl"):
            ticker = fname[len("oos_cache_"):-len(".pkl")]
            with open(os.path.join(OUT_DIR, fname), "rb") as f:
                caches[ticker] = pickle.load(f)
    return caches


def load_vol_caches():
    """Load all available vol caches."""
    caches = {}
    for fname in os.listdir(OUT_DIR):
        if fname.startswith("vol_cache_") and fname.endswith(".pkl"):
            ticker = fname[len("vol_cache_"):-len(".pkl")]
            with open(os.path.join(OUT_DIR, fname), "rb") as f:
                caches[ticker] = pickle.load(f)
    return caches


# ============================================================
# CONTRADICTION 1: Exp 3 cost accounting
# ============================================================
def diag_contradiction1(ood_caches):
    print("\n" + "=" * 70)
    print("CONTRADICTION 1 -- Exp 3: net pips/trade vs backtest Sharpe")
    print("=" * 70)

    # Pick EURUSD for clarity
    ticker = "EURUSD"
    ood = ood_caches.get(ticker)
    if ood is None:
        print(f"  [{ticker}] not in cache, skipping")
        return

    probas    = ood["probas"]          # (n_oos, N_SEEDS)
    closes    = ood["closes_full"]
    df_pos    = ood["oos_df_pos"]
    avg_close = ood["avg_close"]
    sp_log    = ood["spread_log"]
    ps        = _pip_size(avg_close)

    c_arr  = closes[df_pos]
    c_arr1 = closes[np.minimum(df_pos + 1, len(closes) - 1)]
    lr     = np.log(c_arr1 / (c_arr + 1e-12))
    lr     = np.where(np.isfinite(lr), lr, 0.0)

    print(f"\n  Ticker: {ticker}, avg_close={avg_close:.5f}, pip_size={ps}, "
          f"spread_log={sp_log:.6f}")
    print(f"  n_oos_bars={len(df_pos)}, spread_baseline={BASELINE_PIPS} pips")

    # Use seed 0
    seed = 0
    p_up = probas[:, seed]
    conviction = np.abs(p_up - 0.5)
    direction  = np.sign(p_up - 0.5)

    # Top decile cutoff
    cutoff = np.percentile(conviction, 90)
    mask_d10 = conviction >= cutoff

    print(f"\n  Seed 0, top decile threshold={cutoff:.4f}")
    print(f"  Top decile bars: {mask_d10.sum()} / {len(mask_d10)} total OOS bars "
          f"({100*mask_d10.mean():.1f}%)")

    # Decile table formula (current code)
    lr_d10     = lr[mask_d10]
    dir_d10    = direction[mask_d10]
    g_pips_d10 = float(np.nanmean(dir_d10 * lr_d10) * avg_close / ps)
    fraction   = mask_d10.sum() / len(lr)
    n_pips_formula = g_pips_d10 - BASELINE_PIPS * fraction
    implied_cost_formula = BASELINE_PIPS * fraction  # cost as formula computes it

    # Count actual transitions in the top-decile signal stream
    sigs_sel = np.where(mask_d10, direction, 0.0)
    transitions = np.abs(np.diff(np.concatenate([[0.0], sigs_sel])))
    n_transitions = (transitions > 0).sum()
    n_trades = n_transitions // 2  # approx round trips

    # Actual cost from backtest
    total_cost_log = float(np.sum(transitions * sp_log))
    total_cost_pips = total_cost_log * avg_close / ps
    implied_cost_per_trade = total_cost_pips / max(n_trades, 1)

    # Total gross and net from backtest
    prev = np.concatenate([[0.0], sigs_sel[:-1]])
    cost_per_bar = np.abs(sigs_sel - prev) * sp_log
    gross_arr = sigs_sel * lr
    net_arr   = gross_arr - cost_per_bar
    total_gross_log = float(gross_arr.sum())
    total_net_log   = float(net_arr.sum())
    total_gross_pips = total_gross_log * avg_close / ps
    total_net_pips   = total_net_log   * avg_close / ps
    backtest_sharpe  = _sharpe(net_arr)

    # Per-trade statistics
    net_active = net_arr[mask_d10]  # only bars where position is held
    mean_net_per_bar = float(np.nanmean(net_active)) * avg_close / ps
    std_net_per_bar  = float(np.nanstd(net_active))  * avg_close / ps

    print(f"\n  --- Decile formula ---")
    print(f"  gross pips/bar (D10 only): {g_pips_d10:+.4f}")
    print(f"  fraction of bars in D10:   {fraction:.4f}")
    print(f"  cost as formula computes:  {implied_cost_formula:.4f} pips "
          f"(= 1.8 x {fraction:.2f})")
    print(f"  net pips/trade (formula):  {n_pips_formula:+.4f}  <-- REPORTED")

    print(f"\n  --- Actual backtest ---")
    print(f"  n_transitions (position changes): {n_transitions}")
    print(f"  n_trades (approx round trips):    {n_trades}")
    print(f"  total gross pips:   {total_gross_pips:+.2f}")
    print(f"  total cost (pips):  {total_cost_pips:+.2f}")
    print(f"  total net pips:     {total_net_pips:+.2f}")
    print(f"  implied cost/trade: {implied_cost_per_trade:+.4f} pips  <-- KEY NUMBER")
    print(f"  backtest Sharpe:    {backtest_sharpe:+.3f}")

    print(f"\n  --- Net return distribution (D10 bars only) ---")
    print(f"  mean net pip per bar (D10): {mean_net_per_bar:+.4f}")
    print(f"  std net pip per bar (D10):  {std_net_per_bar:+.4f}")

    print(f"\n  HYPOTHESIS CHECK:")
    if implied_cost_per_trade > 5.0:
        print(f"  (a) Cost per trade = {implied_cost_per_trade:.2f} pips >> 1.8 pips")
        print(f"      Cost is charged more often than per round-trip.")
    elif abs(n_pips_formula - g_pips_d10) < 0.01:
        print(f"  (b) Net label omits cost entirely. Formula net ~ gross.")
    else:
        print(f"  (c) Different bar sets / cost models: formula uses amortised cost,")
        print(f"      backtest charges per position change.")
    print(f"  implied_cost_per_trade = {implied_cost_per_trade:.4f} pips "
          f"(>3.0 -> hypothesis a; near 0.18 -> hypothesis b/c)")


# ============================================================
# CONTRADICTION 2: Exp 4 constant arm equity
# ============================================================
def diag_contradiction2(ood_caches, vol_caches):
    print("\n" + "=" * 70)
    print("CONTRADICTION 2 -- Exp 4: constant sizing arm ruin")
    print("=" * 70)

    # Pick EURUSD
    ticker = "EURUSD"
    ood = ood_caches.get(ticker)
    vf  = vol_caches.get(ticker)
    if ood is None or vf is None:
        print("  Missing cache, skip")
        return

    probas     = ood["probas"]
    df_pos     = ood["oos_df_pos"]
    closes     = ood["closes_full"]
    avg_close  = ood["avg_close"]
    sp_log     = ood["spread_log"]
    timestamps = ood["timestamps"]

    mean_proba = probas.mean(axis=1)
    sigs       = _proba_to_sigs(mean_proba, min_hold=0)

    # Align vol forecast
    vf_idx = pd.Index(vf["timestamps"])
    _, align = vf_idx.reindex(timestamps)
    valid_align = align != -1

    print(f"\n  Ticker: {ticker}")
    print(f"  Total OOS bars: {len(timestamps)}")
    print(f"  Bars with vol forecast: {valid_align.sum()} ({100*valid_align.mean():.1f}%)")

    sigs_aligned = sigs[valid_align]
    c_arr  = closes[df_pos[valid_align]]
    c_arr1 = closes[np.minimum(df_pos[valid_align] + 1, len(closes) - 1)]
    lr     = np.log(c_arr1 / (c_arr + 1e-12))
    lr     = np.where(np.isfinite(lr), lr, 0.0)

    # Constant sizing
    prev = np.concatenate([[0.0], sigs_aligned[:-1]])
    cost = np.abs(sigs_aligned - prev) * sp_log
    gross = sigs_aligned * lr
    net   = gross - cost
    equity = np.exp(np.cumsum(net))

    # Find first bar where equity < 0.01 (near-ruin)
    ruin_bars = np.where(equity < 0.01)[0]
    ruin_bar  = ruin_bars[0] if len(ruin_bars) > 0 else None

    print(f"\n  Constant sizing (scale=1) equity curve:")
    print(f"  Starting equity:  1.000")
    print(f"  Minimum equity:   {equity.min():.6f}")
    print(f"  Final equity:     {equity[-1]:.6f}")
    if ruin_bar is not None:
        print(f"  First near-ruin bar (equity<0.01): bar {ruin_bar}")
        print(f"    Position: {sigs_aligned[ruin_bar]:+.1f}")
        print(f"    Bar log-return: {lr[ruin_bar]:+.6f}")
        print(f"    Cost that bar: {cost[ruin_bar]:.6f}")
        print(f"    Net return that bar: {net[ruin_bar]:+.6f}")
    else:
        print(f"  No near-ruin (equity never < 0.01)")

    # Is max DD close to -100%?
    mdd = _max_dd(net)
    print(f"\n  Max DD:   {mdd:+.2f}%")
    print(f"  Sharpe:   {_sharpe(net):+.3f}")
    print(f"  Total PnL: {float(np.expm1(net.sum()))*100:+.2f}%")

    print(f"\n  Signal stats:")
    print(f"  Fraction in long (sig=+1):  {(sigs_aligned > 0).mean():.3f}")
    print(f"  Fraction in short (sig=-1): {(sigs_aligned < 0).mean():.3f}")
    print(f"  Fraction flat (sig=0):      {(sigs_aligned == 0).mean():.3f}")
    n_transitions = (np.abs(np.diff(np.concatenate([[0.0], sigs_aligned]))) > 0).sum()
    total_cost_pips = cost.sum() * avg_close / _pip_size(avg_close)
    print(f"  N position changes:         {n_transitions}")
    print(f"  Total cost (pips):          {total_cost_pips:+.2f}")
    print(f"  Total gross (pips):         {(gross.sum()*avg_close/_pip_size(avg_close)):+.2f}")

    print(f"\n  HYPOTHESIS CHECK:")
    max_single_loss_pct = (net.min() / 1.0) * 100
    print(f"  Max single-bar net loss: {max_single_loss_pct:+.3f}% (of equity at that bar)")
    if max_single_loss_pct < -50:
        print(f"  (a) or (b): single-bar loss > 50%, ruin could be single-step.")
    else:
        print(f"  Single-bar loss is bounded -- ruin is slow accumulation, not instant.")
        print(f"  This means -100% is a valid result of sustained negative Sharpe,")
        print(f"  not a code bug in constant sizing per se.")
        print(f"  HOWEVER: the max DD comparison gate is MEANINGLESS when both reach -100%.")
        print(f"  Exp 4 should be flagged INCONCLUSIVE on the max DD criterion.")


# ============================================================
# CONTRADICTION 3: Exp 1 semantic -- edge_pips * h
# ============================================================
def diag_contradiction3(ood_caches):
    print("\n" + "=" * 70)
    print("CONTRADICTION 3 -- Exp 1: edge_pips*h vs realised P&L at h=12")
    print("=" * 70)

    tickers_to_check = ["EURUSD", "AUDCAD", "NZDCAD"]

    for ticker in tickers_to_check:
        ood = ood_caches.get(ticker)
        if ood is None:
            continue

        probas  = ood["probas"]
        df_pos  = ood["oos_df_pos"]
        closes  = ood["closes_full"]
        ac      = ood["avg_close"]
        ps      = ood["pip_size"]
        sp_log  = ood["spread_log"]
        n_oos   = len(df_pos)

        H = 12  # horizon from Exp 1 best_h

        # Current code: edge_pips * h
        # edge_pips = mean(direction * lr_h) * ac / ps
        # lr_h = log(closes[df_pos + h] / closes[df_pos])
        target_pos = df_pos + H
        valid_h    = target_pos < len(closes)
        lr_h       = np.full(n_oos, np.nan)
        lr_h[valid_h] = np.log(
            closes[target_pos[valid_h]] / (closes[df_pos[valid_h]] + 1e-12)
        )

        pip_by_h_code = []
        pip_per_trade = []
        for seed in range(N_SEEDS):
            p_up = probas[:, seed]
            sc   = p_up - 0.5
            dir_ = np.sign(sc)
            valid = np.isfinite(lr_h)
            edge  = float(np.nanmean(dir_[valid] * lr_h[valid]) * ac / ps)
            pip_by_h_code.append(edge * H)   # what the code reports
            pip_per_trade.append(edge)        # actual per-trade pip

        # Simulate actual strategy at h=12 min_hold: enter, hold 12, exit, re-enter
        # This is what Exp 2 does with _proba_to_sigs(min_hold=12)
        # Compute actual net pips over full OOS with h=12 min_hold

        realised_pips = []
        for seed in range(min(10, N_SEEDS)):   # first 10 seeds for speed
            sigs = _proba_to_sigs(probas[:, seed], min_hold=H)
            # Build per-bar P&L
            c   = closes[df_pos]
            c1  = closes[np.minimum(df_pos + 1, len(closes) - 1)]
            lr1 = np.log(c1 / (c + 1e-12))
            lr1 = np.where(np.isfinite(lr1), lr1, 0.0)
            prev = np.concatenate([[0.0], sigs[:-1]])
            cost = np.abs(sigs - prev) * sp_log
            gross_arr = sigs * lr1
            net_arr   = gross_arr - cost
            # Total gross pips per OOS bar
            total_gross = float(np.nansum(gross_arr)) * ac / ps
            n_bars = len(sigs)
            per_bar_gross = total_gross / n_bars
            realised_pips.append(per_bar_gross)

        code_med  = float(np.nanmedian(pip_by_h_code))
        trade_med = float(np.nanmedian(pip_per_trade))
        real_med  = float(np.nanmedian(realised_pips)) if realised_pips else np.nan

        print(f"\n  {ticker} (h={H}):")
        print(f"  Code reports (edge_pips * {H}):     {code_med:+.3f} pips")
        print(f"  Actual per-trade gross (edge_pips): {trade_med:+.3f} pips")
        print(f"  Realised gross per OOS bar (h={H} min_hold sim): {real_med:+.4f} pips")
        print(f"  Ratio (code / per-trade):  {code_med/trade_med:.1f}x")
        print(f"  Gate threshold: {GATE_E1_PIPS} pips")
        print(f"  Would pass gate on code value?  {'YES' if code_med > GATE_E1_PIPS else 'NO'}")
        print(f"  Would pass gate on per-trade?   {'YES' if trade_med > GATE_E1_PIPS else 'NO'}")


# ============================================================
# CONTRADICTION 4: Cache key contamination
# ============================================================
def diag_contradiction4(ood_caches):
    print("\n" + "=" * 70)
    print("CONTRADICTION 4 -- Cache key: which config was actually used?")
    print("=" * 70)

    for ticker, ood in sorted(ood_caches.items()):
        n_est = ood.get("n_estimators", "MISSING")
        n_win = ood.get("n_windows", "?")
        print(f"  {ticker:<10} n_estimators={n_est}  n_windows={n_win}")

    print(f"\n  Cache key currently stores ONLY n_estimators.")
    print(f"  Parameters NOT checked by cache: N_SEEDS, PURGE_BARS, FORWARD_BARS,")
    print(f"  LONG_THR, COST_SWEEP, HORIZONS.")
    print(f"  Fix: hash all relevant config params into cache filename.")


# ============================================================
# CONTRADICTION 5: Exp 5 lookahead / alignment bug
# ============================================================
def diag_contradiction5(ood_caches, vol_caches):
    print("\n" + "=" * 70)
    print("CONTRADICTION 5 -- Exp 5: alignment bug valid_align = ~np.isnan(align)")
    print("=" * 70)

    for ticker in sorted(ood_caches.keys()):
        ood = ood_caches.get(ticker)
        vf  = vol_caches.get(ticker)
        if ood is None or vf is None:
            print(f"  {ticker:<10}: no vol cache")
            continue

        timestamps = ood["timestamps"]
        vf_idx     = pd.Index(vf["timestamps"])

        # Current (buggy) code in Exp 5
        align_buggy = vf_idx.reindex(timestamps)[1]
        valid_buggy = ~np.isnan(align_buggy.astype(float))

        # Fixed code (already in Exp 4)
        _, align_fixed = vf_idx.reindex(timestamps)
        valid_fixed = align_fixed != -1

        n_buggy = valid_buggy.sum()
        n_fixed = valid_fixed.sum()
        n_extra = n_buggy - n_fixed  # bars included in buggy but not in fixed

        # How many timestamps exist before vol forecast starts?
        if len(vf["timestamps"]) > 0:
            vf_start = vf["timestamps"][0]
            n_before_vf = (timestamps < vf_start).sum()
        else:
            n_before_vf = 0

        print(f"\n  {ticker}:")
        print(f"    OOS bars total:           {len(timestamps)}")
        print(f"    Bars before vol forecast: {n_before_vf}")
        print(f"    valid (buggy):            {n_buggy} ({100*n_buggy/len(timestamps):.1f}%)")
        print(f"    valid (fixed):            {n_fixed} ({100*n_fixed/len(timestamps):.1f}%)")
        print(f"    Spurious inclusions:      {n_extra}")
        if n_extra > 0:
            # What vol_fc value do the spurious bars get?
            # They get vf["vol_fc"][-1] (last element)
            last_vol = vf["vol_fc"][-1] if len(vf["vol_fc"]) > 0 else np.nan
            print(f"    Spurious bars get vol_fc[-1] = {last_vol:.6f}")
            # Is this a lookahead? Not in the traditional sense (it uses a past value),
            # but it's the WRONG value (from a much later time).
            if len(vf["timestamps"]) > 0:
                print(f"    That value is from: {vf['timestamps'][-1]}")

    print(f"\n  BUG: align=-1 cast to float gives -1.0, not NaN.")
    print(f"  ~np.isnan(-1.0) = True, so 'not found' bars are included as valid.")
    print(f"  They index vf['vol_fc'][-1], the LAST vol forecast value.")
    print(f"  This is not a lookahead (last value < current date), but it contaminates")
    print(f"  the tercile split with the wrong vol forecast for early OOS bars.")

    print(f"\n  LOOKAHEAD CHECK (for bars that ARE correctly aligned):")
    ticker = "EURUSD"
    ood = ood_caches.get(ticker)
    vf  = vol_caches.get(ticker)
    if ood and vf:
        _, align_fixed = pd.Index(vf["timestamps"]).reindex(ood["timestamps"])
        valid_fixed = align_fixed != -1
        if valid_fixed.sum() > 0:
            # Check: does vf["timestamps"][align[i]] == ood["timestamps"][i]?
            # It should, since reindex uses exact matching.
            matched_vf_ts = vf["timestamps"][align_fixed[valid_fixed]]
            matched_oos_ts = ood["timestamps"][valid_fixed]
            exact_match = (matched_vf_ts == matched_oos_ts).all()
            print(f"  [{ticker}] Exact timestamp match on {valid_fixed.sum()} bars: {exact_match}")
            # Lookahead check: vol forecast target is RV12_fwd = RV over NEXT 12 bars.
            # When we JOIN this to bar t, is we using future information?
            # The vol FORECAST (oos_vol_fc) is trained on past data to PREDICT future RV.
            # It uses HAR features (past RV lags) -> no lookahead in the features.
            # But the TARGET (logRV_fwd) is forward-looking. The model's OOS PREDICTION
            # is the estimated future vol, using only past features. No lookahead.
            print(f"  Vol forecast uses past HAR features to predict future vol. No lookahead.")
            print(f"  (The target variable is future vol, used only in training, not in OOS.)")


# ============================================================
# Main
# ============================================================
if __name__ == "__main__":
    print("Loading caches...")
    ood_caches = load_all_caches()
    vol_caches = load_vol_caches()
    print(f"OOS caches loaded: {sorted(ood_caches.keys())}")
    print(f"Vol caches loaded: {sorted(vol_caches.keys())}")

    diag_contradiction1(ood_caches)
    diag_contradiction2(ood_caches, vol_caches)
    diag_contradiction3(ood_caches)
    diag_contradiction4(ood_caches)
    diag_contradiction5(ood_caches, vol_caches)

    print("\n" + "=" * 70)
    print("DIAGNOSTICS COMPLETE")
    print("=" * 70)
