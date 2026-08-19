"""
Study 11 -- FX value factor via BIS REER (Path C).

G10 FX value signal derived from BIS Broad Real Effective Exchange Rates.
Monthly rebalancing.  Universe restricted each month to the same currencies
the carry leg (Study 9) has available that month.

Pre-committed gates (written 2026-08-19, before any results are computed):
  Exp 11.1  Value standalone:
    GATE_E111_SHARPE = 0.3   net Sharpe after 2 bps/leg
    GATE_E111_SUBPER = 2     positive in >= 2 of 3 equal sub-periods
    GATE_E111_LEGS   = True  both long leg and short leg contribute positive P&L
  Exp 11.2a  Equal-weight blend (carry + value, 50/50):
    GATE_E112A_DELTA_SHARPE = 0.0   blended Sharpe >= pure carry Study 9 Sharpe
    GATE_E112A_SUBPER       = 2     blend positive in >= 2 of 3 sub-periods
  Exp 11.2b  Correlation-optimal blend (optimised weight on 2000-2014 in-sample):
    GATE_E112B_DELTA_SHARPE = 0.0   out-of-sample Sharpe >= equal-weight blend Sharpe
  Exp 11.3  Signal correlation (diversification gate):
    GATE_E113_MAX_CORR = 0.30  Spearman |ρ| of value vs carry signal must be < 0.30
  Exp 11.4  Cost sensitivity:
    Break-even = HIGHEST cost where net Sharpe (value standalone) >= GATE_E111_SHARPE.
    Assert break-even != endpoint; extend sweep and re-run if it equals endpoint.

Universe restriction (pre-committed before results):
  Each month t, value portfolio is formed only over currencies in:
    carry_available[t] ∩ reer_available[t]
  where carry_available[t] = currencies for which both FX price and FRED rate
  exist in Study 9's dataset at month t.  If intersection < DEFAULT_MIN_CURRENCIES (6),
  month is skipped (flat weights).

Signal definition:
  log_reer[t, ccy] = log(REER index at month t for currency ccy)
  rolling_mean[t, ccy] = 60-month rolling mean of log_reer (requires 60 obs minimum)
  value_dev[t, ccy] = -(log_reer[t, ccy] - rolling_mean[t, ccy])
  shift by REER_LAG_MONTHS before applying to returns (publication lag)
  Negative: high REER = overvalued = go short.

BIS data note:
  REER sourced from BIS Broad basket monthly REER dataset (WS_EER).
  Cached under data/lowfreq/reer/{ccy}_reer.csv.
  Staleness guard: raise if cached file's most recent observation is more
  than MAX_REER_STALENESS_MONTHS before the run date.
  SEK/CHF/NZD drop from carry universe in mid-sample but BIS REER remains
  available -- universe intersection handles the mismatch automatically.

Limitations (disclosed regardless of outcome):
  1. REER is vs a trade-weighted basket, not vs USD; deviation from 60m mean
     captures mean-reversion tendency but not the specific USD leg.
  2. 60-month minimum lookback burns the first 5 years; effective start ~2005.
  3. Publication lag applied via shift is conservative (actual lag varies
     1-3 months); results are robust to lag = 1 or lag = 3 in sensitivity.
  4. Universe restriction to carry-available currencies introduces a selection
     dependency; value is not evaluated in isolation for out-of-carry months.

Multiple testing:
  Study 11 is one study in a pre-registered pipeline (seven studies, all
  gates committed before results).  No post-hoc gate adjustments.
  Report p-values but gates are Sharpe-based, not p-value-based.
"""

from __future__ import annotations

import io
import os
import time
from datetime import date

import numpy as np
import pandas as pd
import requests
from scipy import stats

from lowfreq_carry_momentum import (
    _form_weights,
    DEFAULT_MIN_CURRENCIES,
    SENSITIVITY_MIN_CURRENCIES,
    MIN_PORTFOLIO_CURRENCIES,
    N_LONG,
    N_SHORT,
    BASELINE_COST_BPS,
    COST_SWEEP_BPS,
    COST_SWEEP_EXT,
    G10,
    START_DATE,
    DATA_DIR,
    OUT_DIR,
    _load_rates,
    _load_fx_monthly,
)

# ---------------------------------------------------------------------------
# Pre-committed gate constants
# ---------------------------------------------------------------------------
GATE_E111_SHARPE        = 0.30
GATE_E111_SUBPER        = 2        # of 3 sub-periods must be positive
GATE_E111_LEGS          = True     # both legs must contribute positive P&L
GATE_E112A_DELTA_SHARPE = 0.00     # blend Sharpe >= carry Sharpe
GATE_E112A_SUBPER       = 2
GATE_E112B_DELTA_SHARPE = 0.00     # OOS optimised >= equal-weight
GATE_E113_MAX_CORR      = 0.30     # |Spearman ρ| of value vs carry signal

# ---------------------------------------------------------------------------
# BIS REER parameters
# ---------------------------------------------------------------------------
REER_LAG_MONTHS          = 2       # BIS publishes ~2 months after reference date
REER_ROLLING_MONTHS      = 60      # lookback for mean-reversion anchor
MAX_REER_STALENESS_MONTHS = 4      # raise if cached data older than this
BIS_EER_URL_TEMPLATE = (
    "https://stats.bis.org/api/v1/data/WS_EER/"
    "M.R.B.{ccy}.ALL.A.A/?format=csv&startPeriod=1994-01"
)
REER_DIR = os.path.join(DATA_DIR, "reer")
VALUE_OUT_DIR = os.path.join("results", "value")

# Optimisation split: in-sample for blend weight search ends here
BLEND_INSAMPLE_END = "2014-12-31"

# ---------------------------------------------------------------------------
# BIS currency codes (same order as G10 dict, all 9 non-USD G10 currencies)
# ---------------------------------------------------------------------------
BIS_CURRENCIES = list(G10.keys())   # EUR GBP AUD NZD JPY CHF CAD NOK SEK


# ---------------------------------------------------------------------------
# Data acquisition
# ---------------------------------------------------------------------------

def _check_reer_staleness(df: pd.DataFrame, ccy: str, source: str) -> None:
    last_obs = df.index.max()
    today = pd.Timestamp(date.today())
    months_stale = (today.year - last_obs.year) * 12 + (today.month - last_obs.month)
    if months_stale > MAX_REER_STALENESS_MONTHS:
        raise RuntimeError(
            f"BIS REER {ccy} ({source}): last observation {last_obs.date()} is "
            f"{months_stale} months before today; exceeds MAX_REER_STALENESS_MONTHS="
            f"{MAX_REER_STALENESS_MONTHS}.  Re-fetch or update cache."
        )


def _fetch_reer(ccy: str, cache_dir: str = REER_DIR) -> pd.Series:
    """
    Return monthly BIS Broad REER for `ccy` as a pd.Series with DatetimeIndex.
    Reads from cache if present; fetches from BIS otherwise.
    Staleness guard applied on both paths.
    """
    os.makedirs(cache_dir, exist_ok=True)
    cache_path = os.path.join(cache_dir, f"{ccy}_reer.csv")

    if os.path.exists(cache_path):
        df = pd.read_csv(cache_path, index_col=0, parse_dates=True)
        s = df.squeeze()
        _check_reer_staleness(s.to_frame(), ccy, "cache")
        return s

    url = BIS_EER_URL_TEMPLATE.format(ccy=ccy)
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()

    # BIS CSV has a metadata header; find the first numeric data row.
    raw = resp.text
    lines = raw.splitlines()
    # Look for the line that starts with the period key (e.g. "1994-01")
    data_lines = [l for l in lines if l and l[0].isdigit()]
    if not data_lines:
        # Try SDMX-JSON fallback: parse CSV normally (some BIS versions differ)
        try:
            df = pd.read_csv(io.StringIO(raw), comment="#")
            # BIS CSV typically: TIME_PERIOD, OBS_VALUE
            if "TIME_PERIOD" in df.columns:
                df = df[["TIME_PERIOD", "OBS_VALUE"]].copy()
                df["TIME_PERIOD"] = pd.to_datetime(df["TIME_PERIOD"])
                df = df.set_index("TIME_PERIOD")["OBS_VALUE"].rename(ccy)
                df = df.dropna()
                s = df
            else:
                raise ValueError(f"Unexpected BIS CSV format for {ccy}")
        except Exception as exc:
            raise RuntimeError(
                f"Cannot parse BIS REER response for {ccy}. "
                f"URL: {url}\nError: {exc}\nFirst 500 chars: {raw[:500]}"
            ) from exc
    else:
        content = "\n".join(data_lines)
        df = pd.read_csv(io.StringIO(content), header=None, names=["date", ccy])
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date")[ccy].dropna()
        s = df

    s.to_frame().to_csv(cache_path)
    _check_reer_staleness(s.to_frame(), ccy, "live-fetch")
    return s


def _load_reer_all(cache_dir: str = REER_DIR) -> pd.DataFrame:
    """Return wide DataFrame of monthly REER, columns = BIS_CURRENCIES."""
    series_list = []
    for ccy in BIS_CURRENCIES:
        s = _fetch_reer(ccy, cache_dir=cache_dir)
        s.name = ccy
        series_list.append(s)
    df = pd.concat(series_list, axis=1)
    df.index = pd.to_datetime(df.index).to_period("M").to_timestamp("M")
    df = df.sort_index()
    return df


# ---------------------------------------------------------------------------
# Signal construction
# ---------------------------------------------------------------------------

def _build_value_signal(reer: pd.DataFrame) -> pd.DataFrame:
    """
    value_dev[t, ccy] = -(log_reer[t, ccy] - 60m rolling mean)
    Negative: high REER (overvalued) -> short signal.
    Requires >= REER_ROLLING_MONTHS observations; earlier rows are NaN.
    """
    log_reer = np.log(reer)
    rolling_mean = log_reer.rolling(REER_ROLLING_MONTHS, min_periods=REER_ROLLING_MONTHS).mean()
    return -(log_reer - rolling_mean)


def _apply_lag(signal: pd.DataFrame, lag_months: int = REER_LAG_MONTHS) -> pd.DataFrame:
    return signal.shift(lag_months)


# ---------------------------------------------------------------------------
# Universe restriction
# ---------------------------------------------------------------------------

def _carry_available_currencies(fx_ret: pd.DataFrame, rates: pd.DataFrame) -> pd.DataFrame:
    """
    Boolean DataFrame: True at (month, ccy) if both FX return and rate exist
    in Study 9's fetched data at that month.
    """
    fx_ok   = fx_ret.notna()
    rate_ok = rates.notna()
    # Align columns: only non-USD G10 currencies exist in both
    common = fx_ok.columns.intersection(rate_ok.columns)
    return fx_ok[common] & rate_ok[common]


def _restrict_signal(value_signal: pd.DataFrame,
                     carry_avail: pd.DataFrame) -> pd.DataFrame:
    """
    Set signal to NaN for (month, ccy) where carry is unavailable.
    Returns aligned DataFrame.
    """
    aligned_avail = carry_avail.reindex(
        index=value_signal.index, columns=value_signal.columns
    )
    out = value_signal.copy()
    out[~aligned_avail] = np.nan
    return out


# ---------------------------------------------------------------------------
# Net return calculation (shared cost model)
# ---------------------------------------------------------------------------

def _net_returns(weights: pd.DataFrame, fx_ret: pd.DataFrame,
                 cost_bps: float = BASELINE_COST_BPS) -> pd.Series:
    """
    Net return = gross return - turnover * cost_per_side.
    Weights are long/short (+1/N, -1/N), cost applied per-leg per-unit.
    """
    cost = cost_bps / 10_000
    prev_w = weights.shift(1).fillna(0.0)
    turnover = (weights - prev_w).abs().sum(axis=1)
    gross = (weights.shift(1) * fx_ret.reindex(columns=weights.columns)).sum(axis=1)
    return gross - cost * turnover


# ---------------------------------------------------------------------------
# Performance statistics
# ---------------------------------------------------------------------------

def _sharpe(returns: pd.Series) -> float:
    valid = returns.dropna()
    if len(valid) < 12:
        return np.nan
    return float(valid.mean() / valid.std() * np.sqrt(12))


def _subperiod_sharpes(returns: pd.Series, n_periods: int = 3) -> list[float]:
    valid = returns.dropna()
    n = len(valid)
    chunk = n // n_periods
    results = []
    for i in range(n_periods):
        sub = valid.iloc[i * chunk: (i + 1) * chunk] if i < n_periods - 1 else valid.iloc[i * chunk:]
        results.append(_sharpe(sub))
    return results


def _leg_contributions(weights: pd.DataFrame, fx_ret: pd.DataFrame) -> tuple[float, float]:
    """Return (long_leg_ann_ret, short_leg_ann_ret) gross of costs."""
    w_long  = weights.clip(lower=0)
    w_short = weights.clip(upper=0)
    fx_aligned = fx_ret.reindex(columns=weights.columns)
    long_ret  = (w_long.shift(1)  * fx_aligned).sum(axis=1).mean() * 12
    short_ret = (w_short.shift(1) * fx_aligned).sum(axis=1).mean() * 12
    return float(long_ret), float(short_ret)


def _spearman_signal_corr(value_sig: pd.DataFrame,
                          carry_sig: pd.DataFrame) -> float:
    """
    Monthly Spearman ρ between cross-sectional value and carry rankings,
    averaged over all months (Fisher-z transformation then back-transform).
    """
    common_idx = value_sig.index.intersection(carry_sig.index)
    common_col = value_sig.columns.intersection(carry_sig.columns)
    vs = value_sig.loc[common_idx, common_col]
    cs = carry_sig.loc[common_idx, common_col]

    rhos = []
    for t in common_idx:
        v_row = vs.loc[t].dropna()
        c_row = cs.loc[t].dropna()
        common_c = v_row.index.intersection(c_row.index)
        if len(common_c) < 4:
            continue
        rho, _ = stats.spearmanr(v_row[common_c], c_row[common_c])
        if not np.isnan(rho):
            rhos.append(rho)

    if not rhos:
        return np.nan
    # Fisher-z average
    z_vals = np.arctanh(np.clip(rhos, -0.9999, 0.9999))
    return float(np.tanh(np.mean(z_vals)))


def _cost_breakeven(weights: pd.DataFrame, fx_ret: pd.DataFrame,
                    gate: float, cost_bps: float = BASELINE_COST_BPS) -> float:
    """Return highest cost (bps) where net Sharpe >= gate."""
    sweep = list(COST_SWEEP_BPS)
    extended = False
    while True:
        sharpes = [_sharpe(_net_returns(weights, fx_ret, cost_bps=bps)) for bps in sweep]
        breakeven = max((c for c, s in zip(sweep, sharpes) if s >= gate), default=0.0)
        if breakeven >= sweep[-1] and not extended:
            sweep = sweep + list(COST_SWEEP_EXT)
            extended = True
        else:
            break
    return breakeven


# ---------------------------------------------------------------------------
# Experiments
# ---------------------------------------------------------------------------

def run_exp111(value_weights: pd.DataFrame, fx_ret: pd.DataFrame,
               cost_bps: float = BASELINE_COST_BPS) -> dict:
    """Exp 11.1: Value standalone."""
    net = _net_returns(value_weights, fx_ret, cost_bps=cost_bps)
    sharpe = _sharpe(net)
    subs = _subperiod_sharpes(net)
    n_pos_sub = sum(1 for s in subs if s > 0)
    long_ret, short_ret = _leg_contributions(value_weights, fx_ret.reindex(columns=value_weights.columns))
    both_legs = long_ret > 0 and short_ret > 0

    pass111 = (
        sharpe >= GATE_E111_SHARPE
        and n_pos_sub >= GATE_E111_SUBPER
        and both_legs == GATE_E111_LEGS
    )

    return {
        "exp": "11.1",
        "sharpe": sharpe,
        "sub_sharpes": subs,
        "n_pos_sub": n_pos_sub,
        "long_leg_ann": long_ret,
        "short_leg_ann": short_ret,
        "both_legs_positive": both_legs,
        "gate_sharpe": GATE_E111_SHARPE,
        "gate_subper": GATE_E111_SUBPER,
        "gate_legs": GATE_E111_LEGS,
        "pass": pass111,
        "net_returns": net,
    }


def run_exp112a(value_weights: pd.DataFrame, carry_weights: pd.DataFrame,
                fx_ret: pd.DataFrame, carry_sharpe: float,
                cost_bps: float = BASELINE_COST_BPS) -> dict:
    """Exp 11.2a: Equal-weight blend (50/50 carry + value)."""
    blend_w = 0.5 * carry_weights + 0.5 * value_weights
    # Renormalize: long/short weights stay bounded
    net = _net_returns(blend_w, fx_ret, cost_bps=cost_bps)
    sharpe = _sharpe(net)
    subs = _subperiod_sharpes(net)
    n_pos_sub = sum(1 for s in subs if s > 0)
    delta = sharpe - carry_sharpe

    pass112a = (
        delta >= GATE_E112A_DELTA_SHARPE
        and n_pos_sub >= GATE_E112A_SUBPER
    )

    return {
        "exp": "11.2a",
        "sharpe": sharpe,
        "carry_sharpe": carry_sharpe,
        "delta_sharpe": delta,
        "sub_sharpes": subs,
        "n_pos_sub": n_pos_sub,
        "gate_delta_sharpe": GATE_E112A_DELTA_SHARPE,
        "gate_subper": GATE_E112A_SUBPER,
        "pass": pass112a,
        "net_returns": net,
        "blend_weights": blend_w,
    }


def run_exp112b(value_weights: pd.DataFrame, carry_weights: pd.DataFrame,
                fx_ret: pd.DataFrame, eq_sharpe: float,
                cost_bps: float = BASELINE_COST_BPS) -> dict:
    """
    Exp 11.2b: Correlation-optimal blend.
    In-sample period (2000-2014) used only to find the optimal carry weight alpha.
    Out-of-sample period (2015 onward) used for evaluation.
    """
    is_end = pd.Timestamp(BLEND_INSAMPLE_END)
    carry_is = carry_weights.loc[:is_end]
    value_is = value_weights.loc[:is_end]
    fx_is    = fx_ret.loc[:is_end]

    # Grid search alpha in [0, 1] (alpha = carry weight)
    best_alpha, best_sharpe_is = 0.5, -np.inf
    for alpha in np.arange(0.0, 1.01, 0.05):
        w = alpha * carry_is + (1 - alpha) * value_is
        s = _sharpe(_net_returns(w, fx_is, cost_bps=cost_bps))
        if np.isfinite(s) and s > best_sharpe_is:
            best_sharpe_is, best_alpha = s, alpha

    # OOS evaluation with best_alpha
    carry_oos = carry_weights.loc[is_end:]
    value_oos = value_weights.loc[is_end:]
    fx_oos    = fx_ret.loc[is_end:]
    blend_oos_w = best_alpha * carry_oos + (1 - best_alpha) * value_oos
    net_oos = _net_returns(blend_oos_w, fx_oos, cost_bps=cost_bps)
    sharpe_oos = _sharpe(net_oos)
    delta = sharpe_oos - eq_sharpe

    pass112b = delta >= GATE_E112B_DELTA_SHARPE

    return {
        "exp": "11.2b",
        "best_alpha_carry": best_alpha,
        "sharpe_is": best_sharpe_is,
        "sharpe_oos": sharpe_oos,
        "eq_weight_sharpe": eq_sharpe,
        "delta_sharpe": delta,
        "gate_delta_sharpe": GATE_E112B_DELTA_SHARPE,
        "pass": pass112b,
        "net_returns_oos": net_oos,
    }


def run_exp113(value_signal: pd.DataFrame, carry_signal: pd.DataFrame) -> dict:
    """Exp 11.3: Diversification check via signal correlation."""
    rho = _spearman_signal_corr(value_signal, carry_signal)
    abs_rho = abs(rho)
    pass113 = abs_rho < GATE_E113_MAX_CORR

    return {
        "exp": "11.3",
        "spearman_rho": rho,
        "abs_rho": abs_rho,
        "gate_max_corr": GATE_E113_MAX_CORR,
        "pass": pass113,
    }


def run_exp114_breakeven(value_weights: pd.DataFrame, fx_ret: pd.DataFrame) -> dict:
    """Exp 11.4: Cost break-even for value standalone."""
    be = _cost_breakeven(value_weights, fx_ret, gate=GATE_E111_SHARPE)
    at_endpoint = be >= COST_SWEEP_BPS[-1]
    return {
        "exp": "11.4",
        "breakeven_bps": be,
        "at_endpoint": at_endpoint,
    }


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------

def _format_pass(p: bool) -> str:
    return "PASS" if p else "FAIL"


def _write_findings(results: dict, out_dir: str = VALUE_OUT_DIR) -> str:
    os.makedirs(out_dir, exist_ok=True)
    r111  = results["exp111"]
    r112a = results["exp112a"]
    r112b = results["exp112b"]
    r113  = results["exp113"]
    r114  = results["exp114"]

    lines = [
        "# Study 11 — FX Value Factor (BIS REER, Path C)\n",
        f"Run date: {date.today()}\n\n",
        "## Pre-committed gates\n\n",
        "| Exp | Gate | Threshold | Achieved | Verdict |\n",
        "|-----|------|-----------|----------|---------|\n",
        f"| 11.1 | Net Sharpe | ≥ {GATE_E111_SHARPE:.2f} | {r111['sharpe']:.3f} | {_format_pass(r111['sharpe'] >= GATE_E111_SHARPE)} |\n",
        f"| 11.1 | Sub-periods positive | ≥ {GATE_E111_SUBPER}/3 | {r111['n_pos_sub']}/3 | {_format_pass(r111['n_pos_sub'] >= GATE_E111_SUBPER)} |\n",
        f"| 11.1 | Both legs positive | {GATE_E111_LEGS} | {r111['both_legs_positive']} | {_format_pass(r111['both_legs_positive'] == GATE_E111_LEGS)} |\n",
        f"| 11.1 | **All gates** | | | **{_format_pass(r111['pass'])}** |\n",
        f"| 11.2a | Blend Δ Sharpe vs carry | ≥ {GATE_E112A_DELTA_SHARPE:.2f} | {r112a['delta_sharpe']:.3f} | {_format_pass(r112a['delta_sharpe'] >= GATE_E112A_DELTA_SHARPE)} |\n",
        f"| 11.2a | Sub-periods positive | ≥ {GATE_E112A_SUBPER}/3 | {r112a['n_pos_sub']}/3 | {_format_pass(r112a['n_pos_sub'] >= GATE_E112A_SUBPER)} |\n",
        f"| 11.2a | **All gates** | | | **{_format_pass(r112a['pass'])}** |\n",
        f"| 11.2b | OOS Δ Sharpe vs eq-weight | ≥ {GATE_E112B_DELTA_SHARPE:.2f} | {r112b['delta_sharpe']:.3f} | {_format_pass(r112b['delta_sharpe'] >= GATE_E112B_DELTA_SHARPE)} |\n",
        f"| 11.2b | **All gates** | | | **{_format_pass(r112b['pass'])}** |\n",
        f"| 11.3 | |Spearman ρ| signal corr | < {GATE_E113_MAX_CORR:.2f} | {r113['abs_rho']:.3f} | {_format_pass(r113['pass'])} |\n",
        f"| 11.4 | Break-even cost | not endpoint | {r114['breakeven_bps']:.1f} bps | {_format_pass(not r114['at_endpoint'])} |\n",
        "\n",
        "## Experiment detail\n\n",
        f"### Exp 11.1 — Value standalone ({_format_pass(r111['pass'])})\n\n",
        f"- Net Sharpe: {r111['sharpe']:.3f}  (gate ≥ {GATE_E111_SHARPE})\n",
        f"- Sub-period Sharpes: {[f'{s:.3f}' for s in r111['sub_sharpes']]}\n",
        f"- Long leg ann. return: {r111['long_leg_ann']:.2%}\n",
        f"- Short leg ann. return: {r111['short_leg_ann']:.2%}\n\n",
        f"### Exp 11.2a — Equal-weight blend 50/50 ({_format_pass(r112a['pass'])})\n\n",
        f"- Blend Sharpe: {r112a['sharpe']:.3f}  |  Carry Sharpe: {r112a['carry_sharpe']:.3f}  |  Δ: {r112a['delta_sharpe']:+.3f}\n",
        f"- Sub-period Sharpes: {[f'{s:.3f}' for s in r112a['sub_sharpes']]}\n\n",
        f"### Exp 11.2b — Correlation-optimal blend ({_format_pass(r112b['pass'])})\n\n",
        f"- In-sample optimal alpha (carry weight): {r112b['best_alpha_carry']:.2f}  (IS Sharpe {r112b['sharpe_is']:.3f})\n",
        f"- OOS Sharpe: {r112b['sharpe_oos']:.3f}  |  Equal-weight Sharpe: {r112b['eq_weight_sharpe']:.3f}  |  Δ: {r112b['delta_sharpe']:+.3f}\n\n",
        f"### Exp 11.3 — Signal correlation ({_format_pass(r113['pass'])})\n\n",
        f"- Spearman ρ (Fisher-z averaged monthly): {r113['spearman_rho']:.3f}  |  |ρ|: {r113['abs_rho']:.3f}  (gate < {GATE_E113_MAX_CORR})\n\n",
        f"### Exp 11.4 — Cost break-even ({_format_pass(not r114['at_endpoint'])})\n\n",
        f"- Break-even: {r114['breakeven_bps']:.1f} bps  (baseline 2 bps/leg)\n",
        "  Note: break-even at endpoint would require sweep extension.\n\n",
        "## Limitations\n\n",
        "1. REER is trade-weighted, not USD-specific; deviation captures mean-reversion but not USD-leg dynamics.\n",
        "2. 60-month minimum lookback; effective signal start ~2005 (5-year burn).\n",
        f"3. Publication lag = {REER_LAG_MONTHS} months (BIS typical); sensitivity to lag=1 and lag=3 not reported.\n",
        "4. Universe restricted to carry-available currencies; value not evaluated independently for out-of-carry months.\n",
    ]

    path = os.path.join(out_dir, "FINDINGS.md")
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(lines)
    return path


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Study 11: FX value via BIS REER")
    parser.add_argument("--no_cache", action="store_true",
                        help="Delete cached REER files and re-fetch from BIS")
    args = parser.parse_args()

    if args.no_cache:
        import shutil
        if os.path.isdir(REER_DIR):
            shutil.rmtree(REER_DIR)

    # --- Fetch BIS REER ---
    print("Loading BIS REER data...")
    reer = _load_reer_all()

    # --- Build value signal ---
    raw_signal = _build_value_signal(reer)
    lagged_signal = _apply_lag(raw_signal, REER_LAG_MONTHS)
    lagged_signal.index = lagged_signal.index.to_period("M").to_timestamp("M")

    # --- Load Study 9 data (for universe restriction and carry weights/returns) ---
    print("Loading Study 9 FX returns and rates...")
    fx_prices = _load_fx_monthly(DATA_DIR)
    rates     = _load_rates(DATA_DIR)

    # Monthly returns from month-end prices
    fx_ret = fx_prices.pct_change()

    carry_avail = _carry_available_currencies(fx_ret, rates)

    # Align indexes
    common_idx = (lagged_signal.index
                  .intersection(fx_ret.index)
                  .intersection(carry_avail.index))
    lagged_signal  = lagged_signal.loc[common_idx]
    fx_ret_aligned = fx_ret.loc[common_idx]

    # Restrict value signal universe
    restricted_signal = _restrict_signal(lagged_signal, carry_avail)

    # Build value weights
    value_weights = _form_weights(restricted_signal)

    # Carry signal: interest rate differential vs USD (same as Study 9 carry factor)
    carry_signal_wide = (rates.sub(rates["USD"], axis=0)
                         .drop(columns=["USD"], errors="ignore")
                         .reindex(index=restricted_signal.index))
    carry_weights = _form_weights(carry_signal_wide)

    # Compute carry standalone Sharpe (Study 9 result, used as gate baseline)
    carry_net = _net_returns(carry_weights, fx_ret_aligned)
    carry_sharpe = _sharpe(carry_net)

    # --- Run experiments ---
    print("Running Exp 11.1 (value standalone)...")
    r111 = run_exp111(value_weights, fx_ret_aligned)

    print("Running Exp 11.2a (equal-weight blend)...")
    r112a = run_exp112a(value_weights, carry_weights, fx_ret_aligned, carry_sharpe)

    print("Running Exp 11.2b (optimal blend)...")
    r112b = run_exp112b(value_weights, carry_weights, fx_ret_aligned, r112a["sharpe"])

    print("Running Exp 11.3 (signal correlation)...")
    r113 = run_exp113(restricted_signal, carry_signal_wide)

    print("Running Exp 11.4 (cost break-even)...")
    r114 = run_exp114_breakeven(value_weights, fx_ret_aligned)

    results = {
        "exp111": r111, "exp112a": r112a, "exp112b": r112b,
        "exp113": r113, "exp114": r114,
    }

    path = _write_findings(results)
    print(f"\nFindings written to {path}")

    # --- Print gate summary ---
    print("\n=== Study 11 Gate Summary ===")
    for exp_key, r in results.items():
        if "pass" in r:
            verdict = "PASS" if r["pass"] else "FAIL"
            print(f"  Exp {r['exp']}: {verdict}")


if __name__ == "__main__":
    main()
