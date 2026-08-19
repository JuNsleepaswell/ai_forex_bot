"""
Universe-attrition analysis and truncation sensitivity for Study 9 FX carry.

Produces:
  results/lowfreq/universe_size_monthly.csv  -- non-NaN currency count per month
  console output of truncation sensitivity runs

Truncation endpoints:
  A: 2025-03  last month with non-degenerate universe (>6 currencies)
  B: 2024-06  last month with >=2 flat (middle) currencies (>=8)

For each endpoint, reports:
  net Sharpe, max DD, longest underwater, annualised return, and whether the
  June 2007 equity peak is recovered within the truncated sample.

Usage:  python src/carry_universe_sensitivity.py
"""

import os
import sys

import numpy as np
import pandas as pd

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "src"))

from lowfreq_carry_momentum import (
    _carry_signal,
    _form_weights,
    _vol_target_weights,
    _backtest,
    _sharpe,
    _max_dd,
    _annualised_return,
    _load_rates,
    _load_fx_monthly,
    BASELINE_COST_BPS,
    DATA_DIR,
    N_LONG,
    N_SHORT,
    MIN_PORTFOLIO_CURRENCIES,
)
from carry_crash_filter import _longest_underwater

OUT_DIR = os.path.join(REPO_ROOT, "results", "lowfreq")
os.makedirs(OUT_DIR, exist_ok=True)

TRUNCATION_DATES = {
    "full":    None,          # no truncation -- baseline (min_currencies=6)
    "2025-03": "2025-03-31",  # last month with >6 non-USD currencies
    "2024-06": "2024-06-30",  # last month with >=2 flat currencies (8 present)
}
# Sensitivity run: full sample but exclude months with <7 currencies.
# This is the min=7 (MIN_PORTFOLIO_CURRENCIES) threshold sensitivity.
TRUNCATION_DATES_MIN7 = {"full_min7": None}


def _run_carry(fx_price: pd.DataFrame, fx_ret: pd.DataFrame,
               rates: pd.DataFrame, label: str,
               min_currencies: int = N_LONG + N_SHORT) -> dict:
    """Run carry backtest pipeline and return key metrics.

    min_currencies: passed to _form_weights.  Default N_LONG+N_SHORT (6)
    matches the published Study 9 results.  Pass MIN_PORTFOLIO_CURRENCIES (7)
    for the sensitivity run that excludes the saturated-universe months.
    """
    carry_sig = _carry_signal(rates)
    ccys = [c for c in fx_ret.columns if c in carry_sig.columns]
    carry_sig = carry_sig[ccys]
    ret_aligned = fx_ret[ccys]
    carry_income = carry_sig / 12.0 / 100.0

    base_w = _form_weights(carry_sig, min_currencies=min_currencies)
    scaled_w = _vol_target_weights(base_w, ret_aligned)
    net = _backtest(scaled_w, ret_aligned, BASELINE_COST_BPS, f"carry_{label}",
                    carry_income=carry_income)
    gross = _backtest(scaled_w, ret_aligned, 0.0, f"carry_gross_{label}",
                      carry_income=carry_income)

    valid = net.dropna()
    if len(valid) < 12:
        return {"label": label, "error": f"only {len(valid)} months — too short"}

    sharpe_net = _sharpe(valid.values)
    sharpe_gross = _sharpe(gross.loc[valid.index].dropna().values)
    dd = _max_dd(valid.values)
    ann_ret = _annualised_return(valid.values)
    uw = _longest_underwater(valid)

    # Check recovery of June 2007 peak
    cum = valid.cumsum()
    # Peak achieved on or before June 2007
    pre_peak_idx = cum.loc[:"2007-06-30"]
    if len(pre_peak_idx) == 0:
        peak_2007 = None
        recovery_date = None
    else:
        peak_2007 = float(pre_peak_idx.max())
        peak_2007_date = pre_peak_idx.idxmax()
        # Recovery: first month AFTER the peak date where cum >= peak
        post_peak = cum.loc[peak_2007_date:]
        recovered = post_peak[post_peak >= peak_2007]
        if len(recovered) <= 1:
            # Only the peak month itself; look further out
            post_drawdown = cum.loc[peak_2007_date:].iloc[1:]  # skip the peak month
            recovered2 = post_drawdown[post_drawdown >= peak_2007]
            recovery_date = recovered2.index[0] if len(recovered2) else None
        else:
            recovery_date = recovered.index[1]  # first recovery after peak

    sample_start = valid.index[0].strftime("%Y-%m")
    sample_end = valid.index[-1].strftime("%Y-%m")

    return {
        "label":           label,
        "sample_start":    sample_start,
        "sample_end":      sample_end,
        "n_months":        len(valid),
        "sharpe_gross":    sharpe_gross,
        "sharpe_net":      sharpe_net,
        "ann_ret_pct":     ann_ret,
        "max_dd_pct":      dd,
        "longest_uw":      uw,
        "peak_2007":       peak_2007,
        "recovery_date":   recovery_date.strftime("%Y-%m") if recovery_date is not None else "NOT RECOVERED",
        "net_series":      valid,
        "gross_series":    gross.loc[valid.index].dropna(),
    }


def _universe_size_series(rates_df: pd.DataFrame) -> pd.Series:
    """Non-NaN non-USD currency count per month (after ffill(limit=3))."""
    non_usd = [c for c in rates_df.columns if c != "USD"]
    return rates_df[non_usd].notna().sum(axis=1).rename("n_currencies")


# ── Load data from cache ───────────────────────────────────────────────────────
print("Loading FX prices from cache...")
fx_price_full = _load_fx_monthly(DATA_DIR)

print("Loading rates from cache...")
rates_full = _load_rates(DATA_DIR)

fx_ret_full = np.log(fx_price_full).diff()

common = fx_price_full.index.intersection(rates_full.index)
fx_price_full = fx_price_full.loc[common]
fx_ret_full = fx_ret_full.loc[common]
rates_full = rates_full.loc[common]

print(f"Full sample: {common[0].strftime('%Y-%m')} – {common[-1].strftime('%Y-%m')} ({len(common)} months)")

# ── Universe size time series ──────────────────────────────────────────────────
univ = _universe_size_series(rates_full)
univ_path = os.path.join(OUT_DIR, "universe_size_monthly.csv")
univ.to_csv(univ_path, index_label="date")
print(f"\nUniverse size time series saved: {univ_path}")

# Summary
for threshold in [9, 8, 7, 6]:
    count = (univ >= threshold).sum()
    first = univ[univ >= threshold].index[0].strftime("%Y-%m") if count > 0 else "never"
    last = univ[univ >= threshold].index[-1].strftime("%Y-%m") if count > 0 else "never"
    print(f"  Months with >= {threshold} non-USD currencies: {count}  ({first} – {last})")
print(f"  Months with exactly 6 (minimum): {(univ == 6).sum()}")
print(f"  Months with < 6 (portfolio flat): {(univ < 6).sum()}")

# ── Truncation sensitivity ────────────────────────────────────────────────────
print("\n" + "=" * 90)
print("TRUNCATION SENSITIVITY — carry backtest at different end dates")
print("=" * 90)

results = {}
for label, end_date in TRUNCATION_DATES.items():
    print(f"\n--- {label} (end_date={end_date or 'none'}) ---")
    if end_date:
        fp = fx_price_full.loc[:end_date]
        fr = fx_ret_full.loc[:end_date]
        ra = rates_full.loc[:end_date]
    else:
        fp = fx_price_full
        fr = fx_ret_full
        ra = rates_full

    r = _run_carry(fp, fr, ra, label)
    results[label] = r

    if "error" in r:
        print(f"  ERROR: {r['error']}")
        continue

    print(f"  Sample:          {r['sample_start']} – {r['sample_end']} ({r['n_months']} months)")
    print(f"  Gross Sharpe:    {r['sharpe_gross']:+.3f}")
    print(f"  Net Sharpe:      {r['sharpe_net']:+.3f}  (gate: 0.3 — {'PASSES' if r['sharpe_net'] >= 0.3 else 'FAILS'})")
    print(f"  Ann. return:     {r['ann_ret_pct']:+.1f}%")
    print(f"  Max DD:          {r['max_dd_pct']:.1f}%")
    print(f"  Longest UW:      {r['longest_uw']} months")
    if r.get("peak_2007") is not None:
        print(f"  Jun 2007 peak:   {r['peak_2007']:+.4f} (log cum)")
        print(f"  Recovery:        {r['recovery_date']}")
    else:
        print("  Jun 2007 peak:   not applicable (sample starts after Jun 2007)")

# Sensitivity run: full sample, min_currencies=7 (excludes saturated months).
print(f"\n--- full_min7 (full sample, min_currencies=MIN_PORTFOLIO_CURRENCIES={MIN_PORTFOLIO_CURRENCIES}) ---")
r_min7 = _run_carry(fx_price_full, fx_ret_full, rates_full, "full_min7",
                    min_currencies=MIN_PORTFOLIO_CURRENCIES)
results["full_min7"] = r_min7
if "error" in r_min7:
    print(f"  ERROR: {r_min7['error']}")
else:
    print(f"  Sample:          {r_min7['sample_start']} – {r_min7['sample_end']} ({r_min7['n_months']} months)")
    print(f"  Gross Sharpe:    {r_min7['sharpe_gross']:+.3f}")
    print(f"  Net Sharpe:      {r_min7['sharpe_net']:+.3f}  (gate: 0.3 — {'PASSES' if r_min7['sharpe_net'] >= 0.3 else 'FAILS'})")
    print(f"  Ann. return:     {r_min7['ann_ret_pct']:+.1f}%")
    print(f"  Max DD:          {r_min7['max_dd_pct']:.1f}%")
    print(f"  Longest UW:      {r_min7['longest_uw']} months")
    print(f"  Recovery:        {r_min7['recovery_date']}")

# ── Summary table ──────────────────────────────────────────────────────────────
print("\n" + "=" * 90)
print("SUMMARY TABLE")
print("=" * 90)
print(f"  {'Run':<20} {'End date':<12} {'N':<5} {'Net SR':>8} {'Ann ret':>9} "
      f"{'Max DD':>8} {'Longest UW':>12} {'Jun07 recovery'}")
print("  " + "-" * 85)
for label, r in results.items():
    if "error" in r:
        print(f"  {label:<20} {'ERROR'}")
        continue
    rec = r["recovery_date"]
    print(f"  {label:<20} {(r['sample_end']):<12} {r['n_months']:<5} "
          f"{r['sharpe_net']:>8.3f} {r['ann_ret_pct']:>8.1f}% "
          f"{r['max_dd_pct']:>7.1f}% {r['longest_uw']:>12} months  {rec}")

# ── Universe in the critical window ───────────────────────────────────────────
print("\n" + "=" * 90)
print("UNIVERSE SIZE IN CRITICAL WINDOW (2024-01 to end)")
print("=" * 90)
critical = univ.loc["2024-01-01":]
print(f"\n  {'Month':<10} {'N':>4}  {'Regime'}")
print("  " + "-" * 50)
prev_n = None
for t, n in critical.items():
    if n != prev_n:
        regime = {
            9: "full universe",
            8: "SEK absent",
            7: "CHF absent (forward-filled into 8 → now 7)",
            6: "NZD absent — AT MINIMUM, no flat currencies",
        }.get(int(n), f"{int(n)} currencies")
        print(f"  {t.strftime('%Y-%m'):<10} {int(n):>4}  {regime}")
        prev_n = n

# ── Save truncation sensitivity results for _write_findings ───────────────────
import json

def _serialise(r: dict) -> dict:
    """Strip non-JSON-serialisable fields (Series) for JSON save."""
    return {k: v for k, v in r.items() if k not in ("net_series", "gross_series")}

sensitivity_path = os.path.join(OUT_DIR, "truncation_sensitivity.json")
with open(sensitivity_path, "w") as f:
    json.dump({label: _serialise(r) for label, r in results.items()}, f, indent=2)
print(f"\nTruncation sensitivity results saved: {sensitivity_path}")

print("\nDone.")
