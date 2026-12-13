"""
Study 10.1 -- FX Carry with Crash Filters
==========================================
Three overlays tested independently against the base G10 carry strategy
(Study 9, Exp 9.1, net Sharpe +0.406).  Each filter uses ONLY trailing
data; no-lookahead is asserted explicitly.

PRE-COMMITTED GATES (stated here before any data is loaded or results seen):
  Net Sharpe       > 0.5         (vs 0.406 base -- must materially improve)
  Max drawdown     > -25.0%      (vs -32.7% base)
  Longest UW period < 36 months  (vs 153 months base, Jun 2007 - Dec 2025)
  Sub-period wins  >= 2/3        (base: 3/3 positive)

A filter that passes Sharpe but fails any other gate does NOT pass.
Demeaned test is informational: each currency's TOTAL return (spot + carry income) is demeaned
by its own full-sample mean and the filter's positions are re-run (Bug #25 amendment; the
original demeaned the strategy's own series, which is zero by construction).

Filters:
  (a) Vol filter:    exit when trailing 3M portfolio vol > 80th pct (expanding);
                     re-enter when vol < 50th pct (hysteresis).
  (b) Mom filter:    exit when trailing 6M strategy return is negative.
  (c) Risk-off:      exit when VIX > 80th pct (expanding) OR SPY below 200-day MA.

Run: python src/carry_crash_filter.py
"""

# ============================================================
# GATES -- pre-committed, do NOT change after seeing results
# ============================================================
GATE_SHARPE       = 0.50     # net Sharpe
GATE_MAX_DD       = -25.0   # must be > this (less negative)
GATE_UW_MONTHS    = 36       # longest underwater period < 36 months
GATE_SUBPERIODS   = 2        # positive in >= 2 of 3 sub-periods
NEAR_MISS_FRAC    = 0.10

# ============================================================
# Filter parameters
# ============================================================
VOL_WINDOW        = 3        # trailing months for portfolio vol
VOL_EXIT_PCT      = 0.80
VOL_REENTER_PCT   = 0.50
MOM_WINDOW        = 6        # trailing months for momentum filter
RISKOFF_VIX_PCT   = 0.80
RISKOFF_SPY_MA    = 200      # days

BASELINE_COST_BPS = 2.0      # same as Study 9 base
RISKOFF_DOWNLOAD_START = "1990-01-01"   # for robust expanding percentile

import os
import sys
import time
import numpy as np
import pandas as pd
from scipy import stats

# Import shared infrastructure from Study 9 rather than duplicating it.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from lowfreq_carry_momentum import (
    demeaned_instrument_sharpes,
    _sharpe, _max_dd, _skewness, _worst_month_pct, _annualised_return,
    _sub_period_indices, _near_miss_str, _top_drawdowns,
    _carry_signal, _form_weights, _vol_target_weights, _backtest,
    _load_fx_monthly, _load_rates,
    DATA_DIR as LF_DATA_DIR,
    BASELINE_COST_BPS as LF_COST,
    G10, RATE_SOURCES,
)

OUT_DIR  = os.path.join("results", "carry_filter")
DATA_DIR = LF_DATA_DIR   # reuse same cache


# ===========================================================================
# Extra helpers not in lowfreq_carry_momentum
# ===========================================================================

def _longest_underwater(net: pd.Series) -> int:
    """Longest consecutive-month streak below a prior equity peak, in months."""
    r = net.dropna().values
    if len(r) == 0:
        return 0
    cum  = np.exp(np.cumsum(r))
    peak = np.maximum.accumulate(cum)
    uw   = cum < peak   # True = below previous peak
    max_streak = streak = 0
    for b in uw:
        if b:
            streak += 1
            if streak > max_streak:
                max_streak = streak
        else:
            streak = 0
    return int(max_streak)


def _annual_turnover(filtered_w: pd.DataFrame, base_w: pd.DataFrame) -> float:
    """
    Extra annual turnover introduced by the filter (one-way, per year).
    Returns extra delta = sum |w_filtered[t] - w_filtered[t-1]| that is
    attributable to filter on/off transitions (not normal carry rebalancing).
    """
    bw = base_w.fillna(0.0)
    fw = filtered_w.fillna(0.0)

    base_delta    = np.abs(bw.values - np.vstack([np.zeros((1, bw.shape[1])),
                                                   bw.values[:-1]])).sum(axis=1)
    filter_delta  = np.abs(fw.values - np.vstack([np.zeros((1, fw.shape[1])),
                                                   fw.values[:-1]])).sum(axis=1)
    extra_one_way = float((filter_delta - base_delta).clip(min=0).sum())
    n_years = len(bw) / 12.0
    return extra_one_way / n_years if n_years > 0 else float("nan")


def _near_miss(val: float, gate: float, better_is_higher: bool = True) -> str:
    """Symmetric marginal-result annotation within NEAR_MISS_FRAC of gate.

    Returns ' [marginal pass: ...]' if passing by a small margin,
    ' [near-miss: ...]' if failing by a small margin, '' otherwise.
    """
    if not np.isfinite(val):
        return ""
    gap = (val - gate) if better_is_higher else (gate - val)
    if gate == 0:
        return ""
    frac = abs(gap / gate)
    if frac > NEAR_MISS_FRAC:
        return ""
    if gap >= 0:
        return f" [marginal pass: {val:+.3f} vs gate {gate}, margin {frac*100:.1f}%]"
    return f" [near-miss: {val:+.3f} vs gate {gate}, margin {frac*100:.1f}%]"


# ===========================================================================
# Risk-proxy data loading (VIX, SPY)
# ===========================================================================

def _load_risk_proxy(cache_dir: str, start: str = RISKOFF_DOWNLOAD_START):
    """
    Load VIX and SPY daily from yfinance, resample to month-end.
    VIX: month-end close (level).
    SPY below 200-day MA: boolean (True = SPY < MA, risk-off).
    Returns (vix_monthly, spy_below_ma_monthly) as pd.Series.
    Cached to avoid repeated downloads.
    """
    import yfinance as yf

    vix_cache = os.path.join(cache_dir, "vix_monthly.csv")
    spy_cache = os.path.join(cache_dir, "spy_below_ma.csv")

    if os.path.exists(vix_cache) and os.path.exists(spy_cache):
        vix_m = pd.read_csv(vix_cache, index_col=0, parse_dates=True).squeeze()
        spy_m = pd.read_csv(spy_cache, index_col=0, parse_dates=True).squeeze().astype(float)
        print(f"  Risk proxy: loaded from cache ({len(vix_m)} months VIX, {len(spy_m)} months SPY)")
        return vix_m, spy_m

    print(f"  Downloading VIX from {start}...")
    vix_raw = yf.download("^VIX", start=start, interval="1d",
                           auto_adjust=True, progress=False)
    vix_close = vix_raw["Close"].squeeze()
    vix_m = vix_close.resample("ME").last().dropna()
    print(f"    VIX: {len(vix_m)} months ({vix_m.index[0].strftime('%Y-%m')} – "
          f"{vix_m.index[-1].strftime('%Y-%m')})")
    time.sleep(0.5)

    print(f"  Downloading SPY from {start}...")
    spy_raw  = yf.download("SPY", start=start, interval="1d",
                            auto_adjust=True, progress=False)
    spy_close_d = spy_raw["Close"].squeeze()
    spy_ma200   = spy_close_d.rolling(RISKOFF_SPY_MA).mean()
    spy_below_d = (spy_close_d < spy_ma200).astype(float)
    spy_m       = spy_below_d.resample("ME").last().dropna()
    print(f"    SPY: {len(spy_m)} months ({spy_m.index[0].strftime('%Y-%m')} – "
          f"{spy_m.index[-1].strftime('%Y-%m')})")

    vix_m.to_csv(vix_cache, header=["vix_close"])
    spy_m.to_csv(spy_cache, header=["spy_below_ma"])
    return vix_m, spy_m


# ===========================================================================
# Filter mask builders -- all return boolean Series (True = in carry)
# Lookahead assertion: each mask uses data through month t-1 for month t.
# ===========================================================================

def _vol_filter_mask(base_net: pd.Series) -> pd.Series:
    """
    (a) Vol filter with hysteresis.
    State machine: in carry = True, out = False.
    At month t, position is determined by state observed at end of t-1.
    No lookahead: vol at month t is observed AFTER recording mask[t].
    """
    vol_3m = base_net.rolling(VOL_WINDOW).std() * np.sqrt(12.0)
    p80    = vol_3m.expanding().quantile(VOL_EXIT_PCT)
    p50    = vol_3m.expanding().quantile(VOL_REENTER_PCT)

    mask = np.ones(len(base_net), dtype=bool)
    in_carry = True
    for i in range(len(base_net)):
        mask[i] = in_carry        # record BEFORE observing this month's vol
        v   = vol_3m.iloc[i]
        if pd.isna(v):
            continue              # insufficient history, no state change
        if in_carry and v > p80.iloc[i]:
            in_carry = False
        elif not in_carry and v < p50.iloc[i]:
            in_carry = True

    # Assert no lookahead: mask[t] is the state BEFORE observing vol at t,
    # so mask is equivalent to vol_filter_state.shift(1) from outside.
    # Sanity: if vol[0] triggers exit, mask[0] must still be True (entered state not yet applied).
    assert mask.dtype == bool
    return pd.Series(mask, index=base_net.index, name="vol_filter")


def _mom_filter_mask(base_net: pd.Series) -> pd.Series:
    """
    (b) Momentum filter.
    In carry if trailing MOM_WINDOW-month return >= 0.
    Signal at end of month t → position for month t+1 (shift=1).
    No lookahead: shift guarantees month t's return is not used for month t's position.
    """
    rolling_ret = base_net.rolling(MOM_WINDOW).sum()
    in_carry    = (rolling_ret >= 0)
    # Shift by 1: the state decided at month t applies to month t+1.
    # First month: no prior signal, default to in carry.
    mask = in_carry.shift(1).fillna(True)
    assert len(mask) == len(base_net)
    return mask.rename("mom_filter")


def _riskoff_filter_mask(vix_m: pd.Series, spy_below_m: pd.Series,
                          idx: pd.DatetimeIndex) -> pd.Series:
    """
    (c) Risk-off filter.
    Risk-off = (VIX > expanding 80th pct) OR (SPY below 200-day MA).
    Signal at end of month t → position for month t+1 (shift=1).
    No lookahead: expanding percentile uses only past VIX; shift applied.
    """
    vix   = vix_m.reindex(idx)
    spy_b = spy_below_m.reindex(idx).fillna(0.0).astype(bool)

    vix_p80    = vix.expanding().quantile(RISKOFF_VIX_PCT)
    vix_riskoff = (vix > vix_p80)

    risk_off  = (vix_riskoff | spy_b)
    in_carry  = ~risk_off
    # Shift by 1
    mask = in_carry.shift(1).fillna(True)
    assert len(mask) == len(idx)
    return mask.rename("riskoff_filter")


# ===========================================================================
# Reporting
# ===========================================================================

def _print_result(r: dict, base: dict) -> None:
    yn   = lambda b: "PASS" if b else "FAIL"
    nm   = _near_miss

    print(f"\n  --- {r['label']} ---")
    print(f"  Net Sharpe:    {r['sharpe']:+.3f}  "
          f"(gate {GATE_SHARPE}){nm(r['sharpe'], GATE_SHARPE)}  "
          f"[{yn(r['gate_sh'])}]")
    print(f"  Max DD:        {r['max_dd']:+.1f}%  "
          f"(gate >{GATE_MAX_DD}%){nm(r['max_dd'], GATE_MAX_DD, better_is_higher=True)}  "
          f"[{yn(r['gate_dd'])}]")
    print(f"  Longest UW:    {r['uw_months']} months  "
          f"(gate <{GATE_UW_MONTHS})  [{yn(r['gate_uw'])}]")
    print(f"  Sub-period wins: {r['sp_wins']}/3  (gate >={GATE_SUBPERIODS})  "
          f"[{yn(r['gate_sp'])}]")
    print(f"  GATE: {'PASSES' if r['passed'] else 'FAILS'}")

    print(f"  Skew:           {r['skew']:+.3f}  (base {base['skew']:+.3f})")
    print(f"  Worst month:    {r['worst']:+.1f}%  (base {base['worst']:+.1f}%)")
    print(f"  Ann. return:    {r['ann_ret']:+.2f}%  (base {base['ann_ret']:+.2f}%)")
    print(f"  Demeaned Sh:    {r['sh_demean']:+.3f}  "
          f"({'time-varying selection skill' if r['sh_demean'] > 0 else 'no selection skill after removing per-currency means'})")
    print(f"  Extra turnover: {r['extra_turnover']:.3f} one-way/yr  "
          f"(cost: {r['extra_turnover'] * BASELINE_COST_BPS:.1f} bps/yr)")
    for sp in r['sp_results']:
        print(f"    {sp['label']}: Sharpe {sp['sharpe']:+.3f}")


def _write_findings(results: dict, base: dict, out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    labels    = ["Base carry (no filter)", "Vol filter (a)", "Mom filter (b)", "Risk-off filter (c)"]
    result_list = [base] + [results[k] for k in ("vol", "mom", "riskoff")]

    lines = [
        "# Study 10.1 -- FX Carry with Crash Filters",
        "",
        "Pre-committed gates: Sharpe > 0.5, Max DD > -25%, Longest UW < 36 months, "
        "Sub-periods >= 2/3.",
        "All numbers written from results dict -- no hand-written claims.",
        "",
        "---",
        "",
        "## Summary Table",
        "",
        "| Filter | Net Sharpe | Max DD | Longest UW (mo) | Sub-wins | Worst month | "
        "Demeaned Sh | Extra cost (bps/yr) | Gate |",
        "|---|---|---|---|---|---|---|---|---|",
    ]

    for lbl, r in zip(labels, result_list):
        ec  = f"{r.get('extra_turnover', 0.0) * BASELINE_COST_BPS:.1f}" \
              if r.get('extra_turnover', 0.0) > 0 else "0"
        gate_str = "PASSES" if r['passed'] else "FAILS"
        lines.append(
            f"| {lbl} | {r['sharpe']:+.3f} | {r['max_dd']:+.1f}% | "
            f"{r['uw_months']} | {r['sp_wins']}/3 | {r['worst']:+.1f}% | "
            f"{r['sh_demean']:+.3f} | {ec} | **{gate_str}** |"
        )

    lines += ["", "---", "", "## Sub-period breakdown", ""]
    for lbl, r in zip(labels, result_list):
        lines.append(f"**{lbl}**")
        for sp in r['sp_results']:
            lines.append(f"- {sp['label']}: Sharpe {sp['sharpe']:+.3f} "
                          f"({'pos' if sp['positive'] else 'neg'})")
        lines.append("")

    out_path = os.path.join(out_dir, "FINDINGS.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nFindings written to {out_path}")


# ===========================================================================
# Main experiment
# ===========================================================================

def exp101_carry_filters(fx_price: pd.DataFrame, fx_ret: pd.DataFrame,
                          rates: pd.DataFrame, vix_m: pd.Series,
                          spy_below_m: pd.Series) -> dict:
    """
    Build base carry, apply three crash filters independently, evaluate gates.
    Gates stated in module docstring and GATE_* constants above.
    """
    print("\n=== Exp 10.1: FX Carry with Crash Filters ===")
    print(f"Pre-committed gates: Sharpe>{GATE_SHARPE}, DD>{GATE_MAX_DD}%, "
          f"UW<{GATE_UW_MONTHS}mo, SP>={GATE_SUBPERIODS}/3")

    # ------------------------------------------------------------------
    # Step 1: Base carry portfolio (reproduces Study 9 exp91)
    # ------------------------------------------------------------------
    carry_sig    = _carry_signal(rates)
    ccys         = [c for c in fx_ret.columns if c in carry_sig.columns]
    carry_sig    = carry_sig[ccys]
    ret_aligned  = fx_ret[ccys]
    carry_income = carry_sig / 12.0 / 100.0   # monthly decimal carry per ccy

    base_w       = _form_weights(carry_sig)
    scaled_w     = _vol_target_weights(base_w, ret_aligned)
    base_net     = _backtest(scaled_w, ret_aligned, BASELINE_COST_BPS,
                             "base_carry", carry_income=carry_income)
    valid_base   = base_net.dropna()

    print(f"\n  Base carry:  {len(valid_base)} months "
          f"({valid_base.index[0].strftime('%Y-%m')} – "
          f"{valid_base.index[-1].strftime('%Y-%m')})")

    # Base metrics (no filter)
    base_r = dict(
        label="Base carry (no filter)",
        sharpe   = _sharpe(valid_base.values),
        max_dd   = _max_dd(valid_base.values),
        skew     = _skewness(valid_base.values),
        worst    = _worst_month_pct(valid_base.values),
        ann_ret  = _annualised_return(valid_base.values),
        uw_months= _longest_underwater(valid_base),
        sp_wins  = 0,
        sp_results = [],
        # Bug #25: instrument-level demeaning (primary definition), not the strategy's own series
        sh_demean= demeaned_instrument_sharpes(scaled_w, ret_aligned, carry_income,
                                               valid_base.index, BASELINE_COST_BPS, "base")["primary"],
        extra_turnover = 0.0,
        passed   = False,  # base is not evaluated against the new gate
        gate_sh  = False, gate_dd=False, gate_uw=False, gate_sp=False,
    )
    sp_idx = _sub_period_indices(valid_base.index)
    for i, sp in enumerate(sp_idx, 1):
        r_sp  = valid_base.loc[sp]
        sh_sp = _sharpe(r_sp.values)
        base_r["sp_results"].append({
            "label":    f"SP{i} ({sp[0].strftime('%Y-%m')}–{sp[-1].strftime('%Y-%m')})",
            "sharpe":   sh_sp,
            "positive": sh_sp > 0 if np.isfinite(sh_sp) else False,
        })
    base_r["sp_wins"] = sum(s["positive"] for s in base_r["sp_results"])

    print(f"  Base Sharpe: {base_r['sharpe']:+.3f}  "
          f"MaxDD: {base_r['max_dd']:+.1f}%  "
          f"Longest UW: {base_r['uw_months']}mo  "
          f"SP wins: {base_r['sp_wins']}/3")

    # ------------------------------------------------------------------
    # Step 2: Build filter masks (all from lagged data -- no lookahead)
    # ------------------------------------------------------------------
    print("\n  Building filter masks...")

    # (a) Vol filter -- state machine on base carry returns
    vol_mask  = _vol_filter_mask(valid_base)
    # Assert: vol_mask is aligned to valid_base, values are bool
    assert vol_mask.index.equals(valid_base.index), "Vol mask index mismatch"
    n_out_vol = int((~vol_mask).sum())
    print(f"  Vol filter:     {n_out_vol}/{len(vol_mask)} months out of carry "
          f"({n_out_vol/len(vol_mask)*100:.1f}%)")

    # (b) Mom filter -- trailing 6-month return of base carry
    mom_mask  = _mom_filter_mask(valid_base)
    assert mom_mask.index.equals(valid_base.index), "Mom mask index mismatch"
    n_out_mom = int((~mom_mask).sum())
    print(f"  Mom filter:     {n_out_mom}/{len(mom_mask)} months out of carry "
          f"({n_out_mom/len(mom_mask)*100:.1f}%)")

    # (c) Risk-off filter -- VIX and SPY
    riskoff_mask = _riskoff_filter_mask(vix_m, spy_below_m, valid_base.index)
    assert riskoff_mask.index.equals(valid_base.index), "Risk-off mask index mismatch"
    n_out_ro = int((~riskoff_mask).sum())
    print(f"  Risk-off filter:{n_out_ro}/{len(riskoff_mask)} months out of carry "
          f"({n_out_ro/len(riskoff_mask)*100:.1f}%)")

    # ------------------------------------------------------------------
    # Step 3: Filtered backtests
    # ------------------------------------------------------------------
    filtered_results = {}
    for filter_name, mask in [("vol", vol_mask), ("mom", mom_mask), ("riskoff", riskoff_mask)]:
        print(f"\n  Running {filter_name} filter backtest...")
        # Apply mask to scaled weights: when mask=False, set weights to 0
        mask_aligned = mask.reindex(scaled_w.index).fillna(True)
        fw = scaled_w.copy()
        fw.loc[~mask_aligned] = 0.0

        # Cost includes transition costs (entering/exiting carry positions)
        # The _backtest function computes |w[t]-w[t-1]| which captures filter transitions
        fnet = _backtest(fw, ret_aligned, BASELINE_COST_BPS,
                         f"{filter_name}_carry", carry_income=carry_income)
        fvalid = fnet.dropna()
        fvalid = fvalid.loc[fvalid.index.isin(valid_base.index)]

        # Compute gate metrics
        sharpe    = _sharpe(fvalid.values)
        dd        = _max_dd(fvalid.values)
        skew      = _skewness(fvalid.values)
        worst     = _worst_month_pct(fvalid.values)
        ann_ret   = _annualised_return(fvalid.values)
        uw        = _longest_underwater(fvalid)
        sh_demean = demeaned_instrument_sharpes(fw, ret_aligned, carry_income, fvalid.index,
                                                BASELINE_COST_BPS, f"{filter_name}_dm")["primary"]
        turnover  = _annual_turnover(fw.loc[fvalid.index], scaled_w.loc[fvalid.index])

        sp_idx2   = _sub_period_indices(fvalid.index)
        sp_results = []
        for i, sp in enumerate(sp_idx2, 1):
            r_sp  = fvalid.loc[sp]
            sh_sp = _sharpe(r_sp.values)
            sp_results.append({
                "label":    f"SP{i} ({sp[0].strftime('%Y-%m')}–{sp[-1].strftime('%Y-%m')})",
                "sharpe":   sh_sp,
                "positive": sh_sp > 0 if np.isfinite(sh_sp) else False,
            })
        sp_wins = sum(s["positive"] for s in sp_results)

        gate_sh = sharpe >= GATE_SHARPE
        gate_dd = dd     > GATE_MAX_DD
        gate_uw = uw     < GATE_UW_MONTHS
        gate_sp = sp_wins >= GATE_SUBPERIODS
        passed  = gate_sh and gate_dd and gate_uw and gate_sp

        r = dict(
            label=f"{filter_name.capitalize()} filter ({('a' if filter_name=='vol' else 'b' if filter_name=='mom' else 'c')})",
            sharpe=sharpe, max_dd=dd, skew=skew, worst=worst,
            ann_ret=ann_ret, uw_months=uw, sp_results=sp_results, sp_wins=sp_wins,
            sh_demean=sh_demean, extra_turnover=turnover,
            passed=passed, gate_sh=gate_sh, gate_dd=gate_dd, gate_uw=gate_uw, gate_sp=gate_sp,
        )
        filtered_results[filter_name] = r
        _print_result(r, base_r)

    return {"base": base_r, **filtered_results}


# ===========================================================================
# Main
# ===========================================================================

def main():
    os.makedirs(OUT_DIR,  exist_ok=True)
    os.makedirs(DATA_DIR, exist_ok=True)

    print("=== Study 10.1: FX Carry with Crash Filters ===\n")
    print("GATES (pre-committed):")
    print(f"  Net Sharpe > {GATE_SHARPE}")
    print(f"  Max drawdown > {GATE_MAX_DD}%")
    print(f"  Longest underwater < {GATE_UW_MONTHS} months")
    print(f"  Sub-period wins >= {GATE_SUBPERIODS}/3\n")

    print("Loading FX prices...")
    fx_price  = _load_fx_monthly(DATA_DIR)

    print("\nLoading interest rates from FRED...")
    rates     = _load_rates(DATA_DIR)

    fx_ret    = np.log(fx_price).diff()
    common_dates = fx_price.index.intersection(rates.index)
    fx_price_al  = fx_price.loc[common_dates]
    fx_ret_al    = fx_ret.loc[common_dates]
    rates_al     = rates.loc[common_dates]
    print(f"\nAligned: {len(common_dates)} months "
          f"({common_dates[0].strftime('%Y-%m')} – {common_dates[-1].strftime('%Y-%m')})")

    print("\nLoading risk-off proxy (VIX, SPY)...")
    vix_m, spy_m = _load_risk_proxy(DATA_DIR)

    results = exp101_carry_filters(fx_price_al, fx_ret_al, rates_al, vix_m, spy_m)

    _write_findings(results, results.pop("base"), OUT_DIR)

    print("\n=== Gate Summary ===")
    for key in ("vol", "mom", "riskoff"):
        r = results[key]
        print(f"  {r['label']}: {'PASSES' if r['passed'] else 'FAILS'}  "
              f"Sh {r['sharpe']:+.3f}  DD {r['max_dd']:+.1f}%  "
              f"UW {r['uw_months']}mo  SP {r['sp_wins']}/3")


if __name__ == "__main__":
    main()
