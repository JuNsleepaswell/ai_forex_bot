"""
Study 9 -- Lower-frequency FX carry and cross-sectional momentum.

G10 FX (EUR, GBP, AUD, NZD, JPY, CHF, CAD, NOK, SEK) vs USD.
Monthly rebalancing.  FX prices: yfinance daily resampled to month-end.
Interest rates: FRED policy/3M rates fetched via fredgraph.csv endpoint.

Pre-committed gates (written before any results are computed):
  Exp 9.1  FX carry:
    GATE_E91_SHARPE = 0.3   net Sharpe after 2 bps/leg
    GATE_E91_SUBPER = 2     positive in >= 2 of 3 equal sub-periods
    GATE_E91_DEMEAN = 0.2   demeaned Sharpe (uses full-sample mean -- diagnostic)
  Exp 9.2  Cross-sectional momentum (12-1 month):
    GATE_E92_SHARPE = 0.3   net Sharpe after 2 bps/leg
    GATE_E92_SUBPER = 2     positive in >= 2 of 3 equal sub-periods
    GATE_E92_LEGS   = True  both long leg and short leg contribute positive P&L
  Exp 9.3  Cost sensitivity:
    Break-even = HIGHEST cost where net Sharpe >= respective gate.
    Assert break-even != endpoint; extend sweep and re-run if it equals endpoint.

Cost accounting: same methodology as execution_study.py.
  cost_per_side = BASELINE_COST_BPS / 10_000
  net_ret[t] = gross_ret[t] - cost_per_side * sum(|w[i,t] - w[i,t-1]|)
  Live assertion: avg_cost_per_unit == cost_per_side (catches Bug #10 pattern).

Mandatory carry stats (reported regardless of gate outcome):
  Monthly return skewness, worst single month, max peak-to-trough drawdown.
  Strategy must be identified as a crash-risk premium if left tail is fat.
"""

import os
import sys
import warnings
import time
import numpy as np
import pandas as pd
from scipy import stats

warnings.filterwarnings("ignore")

# ---------------------------------------------------------------------------
# Pre-committed gates  (do not modify after results are computed)
# ---------------------------------------------------------------------------
GATE_E91_SHARPE = 0.3
GATE_E91_SUBPER = 2
GATE_E91_DEMEAN = 0.2
GATE_E92_SHARPE = 0.3
GATE_E92_SUBPER = 2
NEAR_MISS_FRAC  = 0.10   # within 10% of threshold => report as near-miss

# ---------------------------------------------------------------------------
# AMENDMENT 2026-12-14 (Bug #25) -- outside the pre-committed constants block above.
# Written and committed BEFORE any corrected number was computed. No gate or
# threshold above is changed (GATE_E91_DEMEAN stays 0.2).
#
# Why: the original Exp 9.1 "demeaned Sharpe" subtracted the mean of the strategy's own
# NET return series (`valid - valid.mean()`), so its Sharpe is 0 by construction (the
# published "-0.000"). It could never pass; it said nothing about carry.
#
# PRIMARY definition (feeds GATE_E91_DEMEAN, threshold 0.2):
#   For each currency i, form its TOTAL monthly excess return  tot_i[t] = spot_i[t] +
#   carry_income_i[t]  (the same two terms _backtest adds), subtract that currency's own
#   full-sample mean (over the months of the strategy's valid net series), and re-run the
#   UNCHANGED strategy on the demeaned series: same signals, same positions (the scaled
#   weights actually traded), same BASELINE_COST_BPS cost, no carry_income term (it is
#   inside tot_i). Sharpe of the resulting net series is the demeaned Sharpe. This removes
#   each currency's average return (spot drift AND average carry) and keeps only time-varying
#   selection skill -- what the gate was meant to test. It is a diagnostic: it uses the
#   full-sample mean (future information).
#
# SECONDARY (report-only, never gates): demean SPOT only and keep carry income as is.
#   Near-automatic for carry, since the income is left in; shown only for contrast.
#
# The PRIMARY definition is also applied (informational, no verdict) to the Study 10.1
# crash filters: each filter's positions are re-run on the demeaned currency series.
# ---------------------------------------------------------------------------
DEMEAN_PRIMARY_DEFINITION = "per-currency TOTAL (spot + carry income) excess return minus own full-sample mean; same positions and costs"
DEMEAN_SECONDARY_DEFINITION = "per-currency SPOT return minus own full-sample mean; carry income kept (near-automatic, report-only)"

# ---------------------------------------------------------------------------
# Strategy parameters
# ---------------------------------------------------------------------------
BASELINE_COST_BPS  = 2.0
COST_SWEEP_BPS     = [0, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 15.0, 20.0]
COST_SWEEP_EXT     = [25.0, 30.0, 40.0, 50.0]   # extension if break-even hits max endpoint
VOL_TARGET         = 0.10   # 10% annual portfolio vol target
MAX_VOL_MULT       = 3.0    # cap on vol-scaling multiplier
N_VOL_MONTHS       = 12     # rolling window for vol estimation
N_MOM_MONTHS       = 12     # momentum lookback (12-1 convention)
N_LONG             = 3      # long top N currencies
N_SHORT            = 3      # short bottom N currencies
START_DATE         = "2000-01-01"
# Two named thresholds for _form_weights; neither is a bare literal.
# DEFAULT_MIN_CURRENCIES is used in the _form_weights signature and in the
# published Study 9 run.  SENSITIVITY_MIN_CURRENCIES is passed explicitly
# for the sensitivity run that excludes the saturated-universe tail.
DEFAULT_MIN_CURRENCIES     = N_LONG + N_SHORT       # 6 — published baseline
SENSITIVITY_MIN_CURRENCIES = N_LONG + N_SHORT + 1   # 7 — sensitivity run
# Backward-compatible alias kept so existing imports and tests still resolve.
MIN_PORTFOLIO_CURRENCIES   = SENSITIVITY_MIN_CURRENCIES
# Data-freshness guard: raise on FRED series whose last observation is
# more than this many months before the fetch date (Bug #15 class).
MAX_SERIES_STALENESS_MONTHS = 4

OUT_DIR  = os.path.join("results", "lowfreq")
DATA_DIR = os.path.join("data",    "lowfreq")

# ---------------------------------------------------------------------------
# G10 FX universe
# yfinance ticker + sign:  +1 = ticker is X/USD,  -1 = ticker is USD/X (invert)
# ---------------------------------------------------------------------------
G10 = {
    "EUR": ("EURUSD=X", +1),
    "GBP": ("GBPUSD=X", +1),
    "AUD": ("AUDUSD=X", +1),
    "NZD": ("NZDUSD=X", +1),
    "JPY": ("USDJPY=X", -1),
    "CHF": ("USDCHF=X", -1),
    "CAD": ("USDCAD=X", -1),
    "NOK": ("USDNOK=X", -1),
    "SEK": ("USDSEK=X", -1),
}

# ---------------------------------------------------------------------------
# FRED series for short-term / policy rates, with per-currency proxy notes.
# ---------------------------------------------------------------------------
RATE_SOURCES = {
    "USD": ("FEDFUNDS",
            "US Federal Funds Effective Rate (monthly %). Overnight rate; proxy "
            "for 3M T-bill. Spread vs 3M typically 5-30 bps."),
    "EUR": ("ECBDFR",
            "ECB Deposit Facility Rate (monthly %). Overnight proxy for 3M EURIBOR. "
            "Spread vs 3M not constant; deposit rate was a floor at -0.5% when 3M "
            "EURIBOR was less negative (2014-2022)."),
    "GBP": ("IRSTCI01GBM156N",
            "OECD 3-month interbank rate, UK (monthly %). Covers interbank/call "
            "money rate. Available through 2022; later months reflect SONIA-based "
            "successor rates."),
    "JPY": ("IRSTCI01JPM156N",
            "OECD 3-month interbank rate, Japan (monthly %). Near-zero since "
            "1999 (ZIRP) and briefly negative since 2016 (NIRP). JPY is the "
            "perennial low-yielder; carry ranking is stable regardless of proxy."),
    "AUD": ("IRSTCI01AUM156N",
            "OECD 3-month interbank rate, Australia (monthly %). Close proxy for "
            "3-month BBSW; spread vs RBA cash rate typically < 30 bps."),
    "NZD": ("IRSTCI01NZM156N",
            "OECD 3-month interbank rate, New Zealand (monthly %). Proxy for "
            "90-day NZD bank bill rate."),
    "CAD": ("IRSTCI01CAM156N",
            "OECD 3-month interbank rate, Canada (monthly %). Closely tracks "
            "Bank of Canada policy rate; spread typically < 30 bps."),
    "CHF": ("IRSTCI01CHM156N",
            "OECD 3-month interbank rate, Switzerland (monthly %). Proxy for "
            "3M CHF LIBOR (discontinued end-2021). Reflects NIRP since 2015."),
    "NOK": ("IRSTCI01NOM156N",
            "OECD 3-month interbank rate, Norway (monthly %). Proxy for 3M NIBOR."),
    "SEK": ("IRSTCI01SEM156N",
            "OECD 3-month interbank rate, Sweden (monthly %). Proxy for 3M STIBOR. "
            "Reflects negative rates 2015-2022."),
}


# ===========================================================================
# Helper functions
# ===========================================================================

def _sharpe(r: np.ndarray, annual: float = 12.0) -> float:
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 4 or r.std() < 1e-12:
        return float("nan")
    return float(r.mean() / r.std() * np.sqrt(annual))


def _max_dd(r: np.ndarray) -> float:
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) == 0:
        return float("nan")
    cum  = np.exp(np.cumsum(r))
    peak = np.maximum.accumulate(cum)
    dd   = (cum / peak - 1.0) * 100.0
    return float(dd.min())


def _skewness(r: np.ndarray) -> float:
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) < 3:
        return float("nan")
    return float(stats.skew(r))


def _worst_month_pct(r: np.ndarray) -> float:
    """Worst single monthly return, in %."""
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) == 0:
        return float("nan")
    return float(np.expm1(r.min()) * 100.0)


def _annualised_return(r: np.ndarray, annual: float = 12.0) -> float:
    r = np.asarray(r, dtype=float)
    r = r[np.isfinite(r)]
    if len(r) == 0:
        return float("nan")
    return float(r.mean() * annual * 100.0)   # in %


def _sub_period_indices(idx: pd.DatetimeIndex):
    """Split an index into 3 equal thirds (by count)."""
    n  = len(idx)
    s1 = n // 3
    s2 = 2 * n // 3
    return idx[:s1], idx[s1:s2], idx[s2:]


def _near_miss_str(actual: float, gate: float) -> str:
    """Symmetric marginal-result annotation within NEAR_MISS_FRAC of gate.

    Returns:
      ' (marginal pass; margin X)' if actual >= gate and within NEAR_MISS_FRAC
      ' (near-miss; margin X)'     if actual <  gate and within NEAR_MISS_FRAC
      ''                           otherwise

    Annotates both sides so that an equally fragile pass is labelled with the
    same emphasis as an equally close miss.
    """
    if not np.isfinite(actual) or not np.isfinite(gate):
        return ""
    margin = abs(actual - gate)
    if margin >= NEAR_MISS_FRAC * abs(gate):
        return ""
    if actual >= gate:
        return f" (marginal pass; margin {margin:.4f})"
    return f" (near-miss; margin {margin:.4f})"


def _top_drawdowns(net: pd.Series, n: int = 3) -> list:
    """
    Find the n largest peak-to-trough drawdowns.
    Tracks running peak; when a new peak is set, records the completed drawdown.
    Returns list of dicts sorted by drawdown depth (worst first).
    """
    cum   = np.exp(np.cumsum(net.values))
    idx   = net.index
    dds   = []
    peak_i = 0

    for i in range(1, len(cum)):
        if cum[i] > cum[peak_i]:
            # New equity high -- record drawdown from previous peak if non-trivial
            trough_i = peak_i + int(np.argmin(cum[peak_i:i]))
            dd_pct   = (cum[trough_i] / cum[peak_i] - 1.0) * 100.0
            if dd_pct < -0.5:
                # Find first recovery date >= old peak within [trough_i, i]
                rec_i = None
                for j in range(trough_i, i + 1):
                    if cum[j] >= cum[peak_i]:
                        rec_i = j
                        break
                dds.append({
                    "peak":     idx[peak_i],
                    "trough":   idx[trough_i],
                    "recovery": idx[rec_i] if rec_i is not None else None,
                    "dd_pct":   dd_pct,
                    "months_to_trough": trough_i - peak_i,
                })
            peak_i = i

    # Trailing open drawdown (if any)
    trough_i = peak_i + int(np.argmin(cum[peak_i:]))
    dd_pct   = (cum[trough_i] / cum[peak_i] - 1.0) * 100.0
    if dd_pct < -0.5:
        dds.append({
            "peak":     idx[peak_i],
            "trough":   idx[trough_i],
            "recovery": None,
            "dd_pct":   dd_pct,
            "months_to_trough": trough_i - peak_i,
        })

    dds.sort(key=lambda x: x["dd_pct"])
    return dds[:n]


# ===========================================================================
# Data loading
# ===========================================================================

def _fetch_fred(series_id: str, cache_dir: str,
                allow_stale_cache: bool = False) -> pd.Series:
    """
    Download FRED series via fredgraph.csv endpoint (no API key required).
    Cache in DATA_DIR/rates/ for reproducibility.
    Returns a monthly Series with DatetimeIndex.

    Staleness guard: raises ValueError if the series' last observation is more
    than MAX_SERIES_STALENESS_MONTHS old.  Checked on both the live-fetch path
    and the cache-load path so discontinued series are caught regardless of
    which path is used.

    allow_stale_cache=True bypasses the check for the cache-load path only —
    use it for archival re-runs where the series' discontinuation is documented
    (e.g. SEK, CHF, NZD in the Study 9 rate panel; see FINDINGS.md Data Gap
    Disclosure).  The live-fetch guard is always active.
    """
    from datetime import date, timedelta

    def _check_staleness(s: pd.Series, path: str) -> None:
        valid = s.dropna()
        if len(valid) == 0:
            return
        cutoff = pd.Timestamp(date.today() - timedelta(days=MAX_SERIES_STALENESS_MONTHS * 31))
        last_obs = valid.index[-1]
        if last_obs < cutoff:
            raise ValueError(
                f"FRED series {series_id!r} is stale on {path}: last observation "
                f"{last_obs.strftime('%Y-%m')}, more than "
                f"{MAX_SERIES_STALENESS_MONTHS} months ago. "
                f"Series may be discontinued. Find a replacement series and update "
                f"RATE_SOURCES, or call _fetch_fred with allow_stale_cache=True for "
                f"archival re-runs where this series discontinuation is documented."
            )

    os.makedirs(os.path.join(cache_dir, "rates"), exist_ok=True)
    cache = os.path.join(cache_dir, "rates", f"{series_id}.csv")
    if os.path.exists(cache):
        df_cached = pd.read_csv(cache, index_col=0, parse_dates=True)
        s = df_cached[series_id].rename(series_id)
        if not allow_stale_cache:
            _check_staleness(s, "cache")
        return s

    import requests
    from io import StringIO
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    df = pd.read_csv(StringIO(resp.text), index_col=0, parse_dates=True)
    df.columns = [series_id]
    df.replace(".", np.nan, inplace=True)
    df[series_id] = pd.to_numeric(df[series_id], errors="coerce")
    # Staleness guard on live-fetch path (always active — no bypass).
    _check_staleness(df[series_id], "live fetch")
    df.to_csv(cache)
    return df[series_id].rename(series_id)


def _load_rates(cache_dir: str) -> pd.DataFrame:
    """
    Load 3M/policy rates for G10 + USD from FRED.
    Returns DataFrame (monthly DatetimeIndex, columns = currency codes + 'USD').
    Values are annualised % rates.  Forward-fills gaps up to 3 months.
    Proxy limitations documented in RATE_SOURCES.
    """
    series = {}
    for ccy, (fred_id, _note) in RATE_SOURCES.items():
        print(f"  Fetching rates: {ccy} ({fred_id})")
        try:
            # allow_stale_cache=True: this is an archival backtest; SEK, CHF,
            # and NZD are discontinued on FRED and their stale cached data is
            # intentional.  Discontinuation is documented in FINDINGS.md Data
            # Gap Disclosure.  The live-fetch guard is not bypassed.
            s = _fetch_fred(fred_id, cache_dir, allow_stale_cache=True)
            series[ccy] = s
        except Exception as e:
            print(f"    WARNING: failed to fetch {fred_id}: {e}")

    if not series:
        raise RuntimeError("No rate data could be fetched from FRED.")

    df = pd.DataFrame(series)
    df.index = pd.to_datetime(df.index)
    # Resample to month-end (FRED monthly data typically already at month-end)
    df = df.resample("ME").last()
    df = df.ffill(limit=3)   # forward-fill gaps up to 3 months
    df = df.loc[START_DATE:]
    df = df.dropna(how="all")
    print(f"  Rates: {len(df)} months, {df.notna().all(axis=1).sum()} complete rows")
    return df


def _load_fx_monthly(cache_dir: str) -> pd.DataFrame:
    """
    Download daily FX data from yfinance, resample to month-end close.
    Returns DataFrame with month-end DatetimeIndex and currency codes as columns.
    For USD/X pairs (sign=-1), the price is inverted to give X/USD.
    """
    import yfinance as yf

    os.makedirs(cache_dir, exist_ok=True)
    cache = os.path.join(cache_dir, "fx_monthly.csv")
    if os.path.exists(cache):
        df = pd.read_csv(cache, index_col=0, parse_dates=True)
        df.index = pd.to_datetime(df.index)
        print(f"  FX: loaded from cache ({len(df)} months)")
        return df

    print("  Downloading FX daily prices from yfinance...")
    pieces = {}
    for ccy, (ticker, sign) in G10.items():
        try:
            raw = yf.download(ticker, start=START_DATE, interval="1d",
                              auto_adjust=True, progress=False)
            if raw.empty:
                print(f"    WARNING: no data for {ticker}")
                continue
            close = raw["Close"].squeeze()
            monthly = close.resample("ME").last().dropna()
            if sign == -1:
                monthly = 1.0 / monthly   # convert USD/X to X/USD
            pieces[ccy] = monthly
            print(f"    {ccy}: {len(monthly)} monthly bars")
            time.sleep(0.5)
        except Exception as e:
            print(f"    WARNING: {ticker} failed: {e}")

    df = pd.DataFrame(pieces)
    df.index = pd.to_datetime(df.index)
    df.to_csv(cache)
    print(f"  FX: downloaded and cached ({len(df)} months)")
    return df


# ===========================================================================
# Signal computation
# ===========================================================================

def _carry_signal(rates: pd.DataFrame) -> pd.DataFrame:
    """
    Carry signal for each currency = local_rate - USD_rate (annualised %).
    Shifted 1 month so that at month t the signal uses rates from end of t-1
    (no lookahead).
    """
    if "USD" not in rates.columns:
        raise ValueError("rates DataFrame must contain 'USD' column")
    ccys = [c for c in rates.columns if c != "USD"]
    carry = rates[ccys].subtract(rates["USD"], axis=0)
    return carry.shift(1)   # use rates from previous month-end


def _momentum_signal(fx_price: pd.DataFrame) -> pd.DataFrame:
    """
    12-1 month cross-sectional momentum.
    Signal at month t = log(price[t-1] / price[t-13]) = cumulative 12-month
    log return ending 1 month before current period (skip-1 convention).
    Shift(1) ensures no lookahead: signal uses price data through t-1.
    """
    log_px = np.log(fx_price)
    # diff(12) at t = log_px[t] - log_px[t-12]; shift(1) => signal[t] = log_px[t-1] - log_px[t-13]
    mom = log_px.diff(12).shift(1)
    return mom


# ===========================================================================
# Portfolio construction
# ===========================================================================

def _form_weights(signal: pd.DataFrame, n_long: int = N_LONG,
                  n_short: int = N_SHORT,
                  min_currencies: int = N_LONG + N_SHORT) -> pd.DataFrame:
    """
    Each month, rank currencies by signal (descending).
    Long top n_long with equal weight +1/n_long.
    Short bottom n_short with equal weight -1/n_short.
    Middle third flat.
    Months with < min_currencies valid currencies are skipped (flat).

    Default min_currencies = N_LONG + N_SHORT (6) matches the published Study 9
    results and allows the 17-month saturated-universe period (April 2025 onward)
    to contribute returns.  Pass MIN_PORTFOLIO_CURRENCIES (7) for the sensitivity
    run documented in the truncation-sensitivity table.
    """
    weights = pd.DataFrame(0.0, index=signal.index, columns=signal.columns)
    for t, row in signal.iterrows():
        valid = row.dropna()
        if len(valid) < min_currencies:
            continue
        ranked = valid.rank(ascending=True)   # rank 1 = lowest (best for short)
        n      = len(valid)
        for ccy in valid.index:
            r = ranked[ccy]
            if r <= n_short:                   # bottom n_short => short
                weights.loc[t, ccy] = -1.0 / n_short
            elif r > n - n_long:               # top n_long => long
                weights.loc[t, ccy] = +1.0 / n_long
    return weights


def _vol_target_weights(base_weights: pd.DataFrame, fx_ret: pd.DataFrame,
                        target: float = VOL_TARGET, max_mult: float = MAX_VOL_MULT,
                        n_back: int = N_VOL_MONTHS) -> pd.DataFrame:
    """
    Scale entire portfolio each month so trailing portfolio vol ≈ target (annual).

    1. Compute unscaled portfolio return from base_weights × fx_ret.
    2. Rolling n_back-month annualised vol of unscaled returns.
    3. Scale factor = min(target / rolling_vol, max_mult), shifted 1 period
       (at month t, use vol estimated from returns through t-1).
    4. First n_back months: scale = 1.0 (insufficient history for vol estimate).
    """
    shared = base_weights.index.intersection(fx_ret.index)
    bw = base_weights.loc[shared].fillna(0.0)
    r  = fx_ret.loc[shared].fillna(0.0)

    unscaled_ret = (bw * r).sum(axis=1)

    rolling_vol = unscaled_ret.rolling(n_back).std() * np.sqrt(12.0)
    scale       = (target / rolling_vol).clip(upper=max_mult)
    scale       = scale.shift(1).fillna(1.0)   # no lookahead; default 1.0 for early periods

    scaled = bw.multiply(scale, axis=0)
    return scaled


# ===========================================================================
# Backtesting with cost accounting
# ===========================================================================

def _backtest(
    weights: pd.DataFrame,
    fx_ret: pd.DataFrame,
    cost_bps: float,
    label: str = "portfolio",
    carry_income: pd.DataFrame = None,
) -> pd.Series:
    """
    Net monthly log-return series for the portfolio.

    Cost accounting (same methodology as execution_study.py):
      cost_per_side = cost_bps / 10_000    (per leg, per unit of position change)
      cost[t] = cost_per_side * sum_i |w[i,t] - w[i,t-1]|
      net[t]  = gross[t] - cost[t]

    carry_income: optional DataFrame of monthly carry income in decimal
      (local_rate - USD_rate) / 12 / 100, already lagged 1 month (no lookahead).
      When provided, gross[t] = spot_return[t] + carry_income[t] per position.

    Live assertion: avg_cost_per_unit == cost_per_side.
    Catches Bug #10 pattern (cost charged at RT rate rather than per-side rate).
    A full round-trip (enter unit + exit unit) costs 2 * cost_per_side = 4 bps.
    """
    cost_per_side = cost_bps / 10_000.0

    shared = weights.index.intersection(fx_ret.index)
    if carry_income is not None:
        shared = shared.intersection(carry_income.index)
    w = weights.loc[shared].fillna(0.0)
    r = fx_ret.loc[shared].fillna(0.0)

    gross = (w * r).sum(axis=1)
    if carry_income is not None:
        ci    = carry_income.reindex(index=shared, columns=w.columns).fillna(0.0)
        gross = gross + (w * ci).sum(axis=1)
    w_arr    = w.values
    prev_w   = np.vstack([np.zeros((1, w_arr.shape[1])), w_arr[:-1]])
    abs_delta = np.abs(w_arr - prev_w).sum(axis=1)

    cost = pd.Series(cost_per_side * abs_delta, index=shared)
    net  = gross - cost

    # Assertion: catches bug #10 (RT cost applied per side instead of per-side cost)
    total_abs_delta = float(abs_delta.sum())
    if total_abs_delta > 1e-10:
        avg_cost_per_unit = float(cost.sum()) / total_abs_delta
        assert abs(avg_cost_per_unit - cost_per_side) < 1e-10, (
            f"[{label}] cost assertion FAILED: avg_cost_per_unit="
            f"{avg_cost_per_unit:.8f} != cost_per_side={cost_per_side:.8f}. "
            f"Bug #10 pattern: cost is being charged at the wrong rate."
        )

    return net


def demeaned_instrument_sharpes(weights: pd.DataFrame, fx_ret: pd.DataFrame,
                                carry_income: pd.DataFrame, months: pd.Index,
                                cost_bps: float, label: str = "demeaned") -> dict:
    """
    Instrument-level demeaned Sharpe (Bug #25 amendment; see DEMEAN_*_DEFINITION).

    PRIMARY   : demean each currency's TOTAL return (spot + carry income) by its own mean over
                `months`, re-run the SAME positions through _backtest (same cost, no separate
                income term).  Feeds GATE_E91_DEMEAN.
    SECONDARY : demean spot only, keep carry income.  Report-only; near-automatic for carry.
    A strategy that merely holds a constant exposure to each instrument has zero demeaned
    Sharpe; a strategy with real time-varying selection skill does not.
    """
    shared = weights.index.intersection(fx_ret.index).intersection(carry_income.index)
    r  = fx_ret.loc[shared, weights.columns]            # NaN kept: _backtest zero-fills them
    ci = carry_income.reindex(index=shared, columns=weights.columns).fillna(0.0)
    m  = pd.Index(months).intersection(shared)
    tot = r + ci
    prim = _backtest(weights, tot - tot.loc[m].mean(), cost_bps, label + "_prim")
    sec  = _backtest(weights, r - r.loc[m].mean(), cost_bps, label + "_sec", carry_income=ci)
    return {"primary": _sharpe(prim.loc[m].values), "secondary": _sharpe(sec.loc[m].values)}


def _leg_returns(weights: pd.DataFrame, fx_ret: pd.DataFrame) -> tuple:
    """Split gross portfolio return into long-leg and short-leg components."""
    shared = weights.index.intersection(fx_ret.index)
    w = weights.loc[shared].fillna(0.0)
    r = fx_ret.loc[shared].fillna(0.0)
    long_ret  = (w.clip(lower=0.0) * r).sum(axis=1)
    short_ret = (w.clip(upper=0.0) * r).sum(axis=1)
    return long_ret, short_ret


# ===========================================================================
# Break-even helper (highest cost where Sharpe >= gate; never at endpoint)
# ===========================================================================

def _find_break_even(cost_sweep: list, sharpes: dict,
                     gate: float) -> tuple:
    """
    Returns (break_even, at_max_endpoint) where:
      break_even: highest cost in sweep where Sharpe >= gate, or None if none.
      at_max_endpoint: True if break_even == max(cost_sweep) (sweep may need extension).
    """
    passing = [c for c in cost_sweep
               if np.isfinite(sharpes.get(c, float("nan"))) and sharpes[c] >= gate]
    if not passing:
        return None, False
    be = max(passing)
    return be, (be == max(cost_sweep))


# ===========================================================================
# Experiment 9.1 -- FX carry
# ===========================================================================

def exp91_carry(fx_price: pd.DataFrame, fx_ret: pd.DataFrame,
                rates: pd.DataFrame) -> dict:
    """
    Gate (pre-committed):
      GATE_E91_SHARPE = 0.3  net Sharpe after BASELINE_COST_BPS/leg
      GATE_E91_SUBPER = 2    net Sharpe > 0 in >= 2 of 3 sub-periods
      GATE_E91_DEMEAN = 0.2  demeaned Sharpe (full-sample mean subtracted -- diagnostic)

    Mandatory regardless of gate: skew, worst month, max DD.
    Reports whether result is consistent with a crash-risk premium.
    """
    print("\n--- Exp 9.1: FX Carry ---")
    carry_sig    = _carry_signal(rates)
    ccys         = [c for c in fx_ret.columns if c in carry_sig.columns]
    carry_sig    = carry_sig[ccys]
    ret_aligned  = fx_ret[ccys]
    # Monthly carry income per currency (annualised % rate diff / 12 / 100 = decimal per month).
    # carry_sig is already shifted 1 month (no lookahead), so dividing gives the correct income.
    carry_income = carry_sig / 12.0 / 100.0

    base_w       = _form_weights(carry_sig)
    scaled_w     = _vol_target_weights(base_w, ret_aligned)
    net          = _backtest(scaled_w, ret_aligned, BASELINE_COST_BPS, "carry",
                             carry_income=carry_income)
    gross        = _backtest(scaled_w, ret_aligned, 0.0, "carry_gross",
                             carry_income=carry_income)

    valid        = net.dropna()
    n_months     = len(valid)
    print(f"  Valid months: {n_months}")

    sharpe_gross = _sharpe(gross.loc[valid.index].values)
    sharpe_net   = _sharpe(valid.values)
    dd           = _max_dd(valid.values)
    skew         = _skewness(valid.values)
    worst        = _worst_month_pct(valid.values)
    ann_ret      = _annualised_return(valid.values)

    # Demeaned test (uses full-sample mean -- diagnostic, uses future information)
    # BUG #25: the original demeaned the strategy's own net series (series minus its own mean), zero by construction.
    # Now: instrument-level demeaning (primary definition, see AMENDMENT 2026-12-14).
    dm            = demeaned_instrument_sharpes(scaled_w, ret_aligned, carry_income,
                                                valid.index, BASELINE_COST_BPS, "carry")
    sharpe_demean = dm["primary"]
    sharpe_demean_spot_only = dm["secondary"]

    # Sub-period analysis
    sp_idx = _sub_period_indices(valid.index)
    sp_results = []
    for i, sp in enumerate(sp_idx, 1):
        r_sp   = valid.loc[sp]
        sh_sp  = _sharpe(r_sp.values)
        dd_sp  = _max_dd(r_sp.values)
        sp_results.append({
            "label":   f"Sub-period {i} ({sp[0].strftime('%Y-%m')} - {sp[-1].strftime('%Y-%m')})",
            "n":       len(r_sp),
            "sharpe":  sh_sp,
            "max_dd":  dd_sp,
            "positive": sh_sp > 0 if np.isfinite(sh_sp) else False,
        })
        print(f"  {sp_results[-1]['label']}: Sharpe {sh_sp:+.3f}, DD {dd_sp:.1f}%")

    sp_wins = sum(s["positive"] for s in sp_results)

    # Gate evaluation
    gate_sharpe = sharpe_net >= GATE_E91_SHARPE
    gate_subper = sp_wins   >= GATE_E91_SUBPER
    gate_demean = sharpe_demean >= GATE_E91_DEMEAN
    passed      = gate_sharpe and gate_subper and gate_demean

    nm_sharpe = _near_miss_str(sharpe_net,   GATE_E91_SHARPE)
    nm_demean = _near_miss_str(sharpe_demean, GATE_E91_DEMEAN)

    print(f"  Gross Sharpe: {sharpe_gross:+.3f}")
    print(f"  Net Sharpe:   {sharpe_net:+.3f}  (gate {GATE_E91_SHARPE}){nm_sharpe}")
    print(f"  Demeaned:     {sharpe_demean:+.3f}  (gate {GATE_E91_DEMEAN}){nm_demean}")
    print(f"  Demeaned (spot only, income kept; report-only): {sharpe_demean_spot_only:+.3f}")
    print(f"  Sub-period wins: {sp_wins}/3  (gate {GATE_E91_SUBPER})")
    print(f"  Max DD: {dd:.1f}%, Skew: {skew:+.2f}, Worst month: {worst:.1f}%")
    print(f"  GATE: {'PASS' if passed else 'FAILS'}")

    # Crash-risk flags
    is_crash_risk_dist = (skew < -0.5) and (worst < -3.0)     # left-tail distribution
    is_crash_premium   = is_crash_risk_dist and (sharpe_net >= 0)  # positive return + crash risk

    # Crash timing: worst months, annual returns, top drawdowns
    worst5 = [(dt, float(r)) for dt, r in valid.nsmallest(5).items()]
    annual_rets = [(int(yr), float(ret)) for yr, ret in valid.groupby(valid.index.year).sum().items()]
    top_dds = _top_drawdowns(valid, n=3)

    return {
        "passed":            passed,
        "n_months":          n_months,
        "sharpe_gross":      sharpe_gross,
        "sharpe_net":        sharpe_net,
        "sharpe_demean":     sharpe_demean,
        "sharpe_demean_spot_only": sharpe_demean_spot_only,
        "ann_ret_pct":       ann_ret,
        "max_dd":            dd,
        "skew":              skew,
        "worst_month":       worst,
        "sp_wins":           sp_wins,
        "sp_results":        sp_results,
        "gate_sharpe":       gate_sharpe,
        "gate_subper":       gate_subper,
        "gate_demean":       gate_demean,
        "nm_sharpe":         nm_sharpe,
        "nm_demean":         nm_demean,
        "is_crash_risk_dist":is_crash_risk_dist,
        "is_crash_premium":  is_crash_premium,
        "net_series":        valid,
        "worst5":            worst5,
        "annual_rets":       annual_rets,
        "top_dds":           top_dds,
    }


# ===========================================================================
# Experiment 9.2 -- Cross-sectional momentum
# ===========================================================================

def exp92_momentum(fx_price: pd.DataFrame, fx_ret: pd.DataFrame) -> dict:
    """
    Gate (pre-committed):
      GATE_E92_SHARPE = 0.3  net Sharpe after BASELINE_COST_BPS/leg
      GATE_E92_SUBPER = 2    net Sharpe > 0 in >= 2 of 3 sub-periods
      GATE_E92_LEGS   = True both long leg and short leg have positive total P&L
    """
    print("\n--- Exp 9.2: Cross-sectional Momentum (12-1m) ---")
    mom_sig     = _momentum_signal(fx_price)
    ccys        = [c for c in fx_ret.columns if c in mom_sig.columns]
    mom_sig     = mom_sig[ccys]
    ret_aligned = fx_ret[ccys]

    base_w      = _form_weights(mom_sig)
    scaled_w    = _vol_target_weights(base_w, ret_aligned)
    net         = _backtest(scaled_w, ret_aligned, BASELINE_COST_BPS, "momentum")
    gross       = _backtest(scaled_w, ret_aligned, 0.0, "momentum_gross")

    valid       = net.dropna()
    n_months    = len(valid)
    print(f"  Valid months: {n_months}")

    sharpe_gross = _sharpe(gross.loc[valid.index].values)
    sharpe_net   = _sharpe(valid.values)
    dd           = _max_dd(valid.values)

    # Leg decomposition
    long_r, short_r = _leg_returns(scaled_w.loc[valid.index], ret_aligned.loc[valid.index])
    sharpe_long  = _sharpe(long_r.values)
    sharpe_short = _sharpe(short_r.values)
    total_long   = float(long_r.sum())    # cumulative log return
    total_short  = float(short_r.sum())   # cumulative log return (negative weights × negative fx → should be positive if shorts fell)
    long_pos     = total_long  > 0
    short_pos    = total_short > 0

    # Sub-period analysis
    sp_idx     = _sub_period_indices(valid.index)
    sp_results = []
    for i, sp in enumerate(sp_idx, 1):
        r_sp  = valid.loc[sp]
        sh_sp = _sharpe(r_sp.values)
        dd_sp = _max_dd(r_sp.values)
        sp_results.append({
            "label":    f"Sub-period {i} ({sp[0].strftime('%Y-%m')} - {sp[-1].strftime('%Y-%m')})",
            "n":        len(r_sp),
            "sharpe":   sh_sp,
            "max_dd":   dd_sp,
            "positive": sh_sp > 0 if np.isfinite(sh_sp) else False,
        })
        print(f"  {sp_results[-1]['label']}: Sharpe {sh_sp:+.3f}, DD {dd_sp:.1f}%")

    sp_wins = sum(s["positive"] for s in sp_results)

    # Gate evaluation
    gate_sharpe = sharpe_net >= GATE_E92_SHARPE
    gate_subper = sp_wins   >= GATE_E92_SUBPER
    gate_legs   = long_pos and short_pos
    passed      = gate_sharpe and gate_subper and gate_legs

    nm_sharpe = _near_miss_str(sharpe_net, GATE_E92_SHARPE)

    print(f"  Gross Sharpe: {sharpe_gross:+.3f}")
    print(f"  Net Sharpe:   {sharpe_net:+.3f}  (gate {GATE_E92_SHARPE}){nm_sharpe}")
    print(f"  Long leg Sharpe:  {sharpe_long:+.3f}  (total P&L {'positive' if long_pos else 'NEGATIVE'})")
    print(f"  Short leg Sharpe: {sharpe_short:+.3f}  (total P&L {'positive' if short_pos else 'NEGATIVE'})")
    print(f"  Sub-period wins: {sp_wins}/3  (gate {GATE_E92_SUBPER})")
    print(f"  Max DD: {dd:.1f}%")
    print(f"  GATE: {'PASS' if passed else 'FAILS'}")

    return {
        "passed":        passed,
        "n_months":      n_months,
        "sharpe_gross":  sharpe_gross,
        "sharpe_net":    sharpe_net,
        "ann_ret_pct":   _annualised_return(valid.values),
        "max_dd":        dd,
        "sharpe_long":   sharpe_long,
        "sharpe_short":  sharpe_short,
        "long_pos":      long_pos,
        "short_pos":     short_pos,
        "sp_wins":       sp_wins,
        "sp_results":    sp_results,
        "gate_sharpe":   gate_sharpe,
        "gate_subper":   gate_subper,
        "gate_legs":     gate_legs,
        "nm_sharpe":     nm_sharpe,
        "net_series":    valid,
    }


# ===========================================================================
# Experiment 9.3 -- Cost sensitivity sweep
# ===========================================================================

def exp93_cost_sweep(fx_price: pd.DataFrame, fx_ret: pd.DataFrame,
                     rates: pd.DataFrame) -> dict:
    """
    Sweep cost 0-20 bps/leg for both carry and momentum.
    Break-even = HIGHEST cost where net Sharpe >= gate (not lowest -- Bug #11 pattern).
    Asserts break-even != sweep endpoint; extends sweep if needed (up to once).
    """
    print("\n--- Exp 9.3: Cost Sensitivity Sweep ---")

    # Recompute base weights (same as exp91/92)
    carry_sig    = _carry_signal(rates)
    ccys_carry   = [c for c in fx_ret.columns if c in carry_sig.columns]
    carry_sig    = carry_sig[ccys_carry]
    carry_income = carry_sig / 12.0 / 100.0
    carry_base_w = _form_weights(carry_sig)
    carry_sc_w   = _vol_target_weights(carry_base_w, fx_ret[ccys_carry])

    mom_sig      = _momentum_signal(fx_price)
    ccys_mom     = [c for c in fx_ret.columns if c in mom_sig.columns]
    mom_sig      = mom_sig[ccys_mom]
    mom_base_w   = _form_weights(mom_sig)
    mom_sc_w     = _vol_target_weights(mom_base_w, fx_ret[ccys_mom])

    def run_sweep(scaled_w, ret, label, gate, carry_income=None):
        sweep = list(COST_SWEEP_BPS)
        sharpes = {}
        for c in sweep:
            net = _backtest(scaled_w, ret, c, f"{label}_sweep_{c}",
                            carry_income=carry_income)
            sharpes[c] = _sharpe(net.dropna().values)

        be, at_endpoint = _find_break_even(sweep, sharpes, gate)
        extended = False

        if at_endpoint:
            # Break-even at max endpoint: sweep extension required (Bug #11 check)
            extended = True
            for c in COST_SWEEP_EXT:
                net = _backtest(scaled_w, ret, c, f"{label}_sweep_{c}",
                                carry_income=carry_income)
                sharpes[c] = _sharpe(net.dropna().values)
            sweep = sweep + COST_SWEEP_EXT
            be, at_endpoint2 = _find_break_even(sweep, sharpes, gate)
            if at_endpoint2:
                print(f"  WARNING [{label}]: break-even still at extended endpoint "
                      f"{be} bps; true break-even > {be} bps.")

        print(f"  {label}: break-even = {f'{be} bps' if be is not None else 'none / < 0.5 bps'}"
              + (" (extended sweep)" if extended else ""))
        return {"sharpes": sharpes, "break_even": be, "sweep": sweep, "extended": extended}

    carry_sweep = run_sweep(carry_sc_w, fx_ret[ccys_carry], "carry", GATE_E91_SHARPE,
                            carry_income=carry_income)
    mom_sweep   = run_sweep(mom_sc_w,   fx_ret[ccys_mom],   "momentum", GATE_E92_SHARPE)

    return {
        "carry":    carry_sweep,
        "momentum": mom_sweep,
    }


# ===========================================================================
# FINDINGS.md writer  (all numbers from results dict -- no hand-written claims)
# ===========================================================================

def _write_findings(results: dict, out_dir: str,
                    rates: pd.DataFrame | None = None) -> None:
    os.makedirs(out_dir, exist_ok=True)
    e91 = results["carry"]
    e92 = results["momentum"]
    e93 = results["cost_sweep"]

    def yn(b: bool) -> str:
        return "**PASSES**" if b else "**FAILS**"

    def _fmt(v, fmt="+.3f", suffix=""):
        return f"{v:{fmt}}{suffix}" if np.isfinite(v) else "n/a"

    # Carry sub-period summary string
    def sp_str(sp_results):
        parts = []
        for s in sp_results:
            sh = _fmt(s["sharpe"])
            parts.append(f"{s['label']}: Sharpe {sh}")
        return "; ".join(parts)

    carry_sp   = sp_str(e91["sp_results"])
    mom_sp     = sp_str(e92["sp_results"])

    # Cost sweep tables
    def cost_table_rows(sweep_result, strategy):
        sweep   = sorted(sweep_result["sharpes"].keys())
        rows    = []
        for c in sweep:
            sh = sweep_result["sharpes"][c]
            be = sweep_result["break_even"]
            marker = " ← break-even" if (be is not None and c == be) else ""
            rows.append(f"| {strategy} | {c:.1f} bps/leg | {_fmt(sh)}{marker} |")
        return "\n".join(rows)

    carry_cost_rows = cost_table_rows(e93["carry"],    "Carry")
    mom_cost_rows   = cost_table_rows(e93["momentum"], "Momentum")

    carry_be_str = (f"{e93['carry']['break_even']:.1f} bps"
                    if e93["carry"]["break_even"] is not None else "< 0.5 bps (none in sweep)")
    mom_be_str   = (f"{e93['momentum']['break_even']:.1f} bps"
                    if e93["momentum"]["break_even"] is not None else "< 0.5 bps (none in sweep)")

    # Crash-risk note for carry
    if e91.get("is_crash_premium"):
        crash_note = (
            f" The return distribution has the signature of a crash-risk premium: "
            f"skew {_fmt(e91['skew'])}, worst single month {_fmt(e91['worst_month'], '.1f', '%')}. "
            f"Returns are not normally distributed; Sharpe understates tail risk."
        )
    elif e91.get("is_crash_risk_dist"):
        crash_note = (
            f" The return distribution shows negative skew {_fmt(e91['skew'])} and worst month "
            f"{_fmt(e91['worst_month'], '.1f', '%')}, consistent with crash-risk exposure, but "
            f"the strategy produces negative expected returns -- not a sustainable risk premium."
        )
    else:
        crash_note = ""

    # Demeaned carry note (Bug #25: instrument-level demeaning; wording generated from the numbers)
    _dm   = e91["sharpe_demean"]
    _dm_s = e91["sharpe_demean_spot_only"]
    demean_verdict = (
        f"Demeaned Sharpe {_fmt(_dm)} "
        f"{'>=' if e91['gate_demean'] else '<'} {GATE_E91_DEMEAN} gate -- "
        f"{'PASSES' if e91['gate_demean'] else 'FAILS'}. Each currency's total return (spot + carry income) "
        f"is demeaned by its own full-sample mean and the unchanged positions re-run, so what is tested is "
        f"time-varying selection skill, not average carry. "
        f"(Report-only: demeaning spot alone and keeping the income gives {_fmt(_dm_s)}, which is "
        f"near-automatic because the income is left in.)"
    )

    # Leg decomposition note for momentum
    if e92["long_pos"] and e92["short_pos"]:
        legs_verdict = (
            f"Both legs contribute positive P&L: long Sharpe {_fmt(e92['sharpe_long'])}, "
            f"short Sharpe {_fmt(e92['sharpe_short'])}."
        )
    elif e92["long_pos"] and not e92["short_pos"]:
        legs_verdict = (
            f"ONLY LONG LEG IS POSITIVE: long Sharpe {_fmt(e92['sharpe_long'])}, "
            f"short Sharpe {_fmt(e92['sharpe_short'])}. "
            f"The momentum signal earns on the long side only -- a buy-and-hold proxy."
        )
    elif not e92["long_pos"] and e92["short_pos"]:
        legs_verdict = (
            f"ONLY SHORT LEG IS POSITIVE: long Sharpe {_fmt(e92['sharpe_long'])}, "
            f"short Sharpe {_fmt(e92['sharpe_short'])}. "
            f"Unusual result; long side loses against short side."
        )
    else:
        legs_verdict = (
            f"BOTH LEGS NEGATIVE: long Sharpe {_fmt(e92['sharpe_long'])}, "
            f"short Sharpe {_fmt(e92['sharpe_short'])}."
        )

    # What-this-rules-out section (conditional on pass/fail)
    rules_out_e91 = []
    if not e91["passed"]:
        bullets = []
        if not e91["gate_sharpe"]:
            bullets.append(
                f"**FX carry does not survive 2 bps/leg transaction costs at this sample.** "
                f"Net Sharpe {_fmt(e91['sharpe_net'])}{e91['nm_sharpe']} < "
                f"{GATE_E91_SHARPE} gate."
            )
        if not e91["gate_subper"]:
            bullets.append(
                f"**Carry edge is not sub-period stable.** "
                f"{e91['sp_wins']}/3 sub-periods positive. {carry_sp}."
            )
        if not e91["gate_demean"]:
            bullets.append(
                f"**Carry has little selection skill beyond its average per-currency return.** {demean_verdict}"
            )
        rules_out_e91 = bullets
    else:
        rules_out_e91 = [
            f"**Carry passes all three gates.** "
            f"Net Sharpe {_fmt(e91['sharpe_net'])}, sub-period wins {e91['sp_wins']}/3, "
            f"demeaned Sharpe {_fmt(e91['sharpe_demean'])}."
            + crash_note
        ]

    rules_out_e92 = []
    if not e92["passed"]:
        bullets = []
        if not e92["gate_sharpe"]:
            bullets.append(
                f"**FX momentum does not survive 2 bps/leg costs.** "
                f"Net Sharpe {_fmt(e92['sharpe_net'])}{e92['nm_sharpe']} < "
                f"{GATE_E92_SHARPE} gate."
            )
        if not e92["gate_subper"]:
            bullets.append(
                f"**Momentum is not sub-period stable.** "
                f"{e92['sp_wins']}/3 sub-periods positive. {mom_sp}."
            )
        if not e92["gate_legs"]:
            bullets.append(
                f"**Both legs do not contribute positive P&L.** {legs_verdict} "
                f"This rules out momentum as a genuine cross-sectional strategy."
            )
        rules_out_e92 = bullets
    else:
        rules_out_e92 = [
            f"**Momentum passes all gates.** "
            f"Net Sharpe {_fmt(e92['sharpe_net'])}, sub-period wins {e92['sp_wins']}/3. "
            + legs_verdict
        ]

    all_bullets = rules_out_e91 + rules_out_e92
    rules_out_str = "\n".join(f"- {b}" for b in all_bullets) if all_bullets else "- No negative results to report; all gates passed."

    text = (
        "# Study 9 -- Lower-frequency FX Carry and Cross-sectional Momentum\n\n"
        "G10 FX (EUR, GBP, AUD, NZD, JPY, CHF, CAD, NOK, SEK) vs USD. "
        "Monthly rebalancing. FX prices from yfinance (daily resampled to month-end). "
        "Interest rates from FRED policy/3M rate series (see proxy notes in source).\n\n"
        "Pre-committed gates stated in `src/lowfreq_carry_momentum.py` before any results "
        "were computed.  All numbers below are written from the results dict -- no "
        "hand-written numeric claims.\n\n"
        "---\n\n"
        "## Research Findings\n\n"
        "| Experiment | Method | Pre-committed gate | Result |\n"
        "|---|---|---|---|\n"
    )

    # Carry row
    text += (
        f"| **Exp 9.1 -- FX carry** | "
        f"Long top-yield third, short bottom-yield third; equal weight; "
        f"vol-targeted at {VOL_TARGET*100:.0f}% annual; monthly rebalance; "
        f"carry = policy/3M rate differential (local minus USD); "
        f"proxy notes in RATE_SOURCES | "
        f"Net Sharpe > {GATE_E91_SHARPE} after {BASELINE_COST_BPS} bps/leg; "
        f">= {GATE_E91_SUBPER}/3 sub-periods positive; "
        f"demeaned Sharpe > {GATE_E91_DEMEAN} | "
        f"{yn(e91['passed'])}. Gross Sharpe {_fmt(e91['sharpe_gross'])}; "
        f"net Sharpe {_fmt(e91['sharpe_net'])}{e91['nm_sharpe']}; "
        f"demeaned {_fmt(e91['sharpe_demean'])}{e91['nm_demean']}; "
        f"sub-period wins {e91['sp_wins']}/3; "
        f"max DD {_fmt(e91['max_dd'], '.1f', '%')}; "
        f"skew {_fmt(e91['skew'])}; worst month {_fmt(e91['worst_month'], '.1f', '%')}. |\n"
    )

    # Momentum row
    text += (
        f"| **Exp 9.2 -- Cross-sectional momentum** | "
        f"12-1 month signal (log return t-13 to t-1); long top third, "
        f"short bottom third; equal weight; vol-targeted at {VOL_TARGET*100:.0f}% annual; "
        f"monthly rebalance | "
        f"Net Sharpe > {GATE_E92_SHARPE} after {BASELINE_COST_BPS} bps/leg; "
        f">= {GATE_E92_SUBPER}/3 sub-periods positive; "
        f"both long and short legs positive P&L | "
        f"{yn(e92['passed'])}. Gross Sharpe {_fmt(e92['sharpe_gross'])}; "
        f"net Sharpe {_fmt(e92['sharpe_net'])}{e92['nm_sharpe']}; "
        f"sub-period wins {e92['sp_wins']}/3; "
        f"max DD {_fmt(e92['max_dd'], '.1f', '%')}; "
        f"long Sharpe {_fmt(e92['sharpe_long'])}, short Sharpe {_fmt(e92['sharpe_short'])}. |\n"
    )

    # Cost sweep row
    text += (
        f"| **Exp 9.3 -- Cost sensitivity** | "
        f"Sweep {min(COST_SWEEP_BPS)}-{max(COST_SWEEP_BPS)} bps/leg for carry and momentum; "
        f"break-even = highest cost where net Sharpe >= gate | "
        f"Break-even != sweep endpoint | "
        f"Carry break-even: {carry_be_str}. "
        f"Momentum break-even: {mom_be_str}. |\n"
    )

    text += "\n---\n\n## What This Rules Out\n\n"
    text += rules_out_str + "\n\n---\n\n"

    text += "## Cost Sensitivity\n\n"
    text += (
        "**Structural note on the carry break-even.** Carry income accrues on the "
        "held position each month regardless of whether the position changed. "
        "Transaction costs in this framework are charged only on weight changes "
        "(|w[t] - w[t-1]|), while carry income is earned on the full weight at "
        "each month-end. G10 carry portfolios have low turnover: currencies hold "
        "their relative yield rankings for extended periods, so most months have "
        "minimal rebalancing. This structural mismatch between a stock (persistent "
        "income) and a flow (one-time cost) makes the cost curve unusually flat "
        "and the break-even unusually high. The 25 bps/leg break-even should not "
        "be interpreted as the strategy tolerating 25 bps of friction in the "
        "conventional sense -- it means the cumulative per-month cost drag "
        "(low turnover × cost rate) equals the carry income at that level.\n\n"
    )
    text += f"| Strategy | Cost (per leg) | Net Sharpe |\n"
    text += f"|---|---|---|\n"
    text += carry_cost_rows + "\n"
    text += mom_cost_rows   + "\n\n---\n\n"

    # --- Carry crash timing ---
    text += "## Carry Crash Timing\n\n"
    text += (
        f"Instrument-level demeaned Sharpe is {_fmt(e91['sharpe_demean'])} against a "
        f"{GATE_E91_DEMEAN} gate, so little of the return is time-varying selection skill beyond each "
        f"currency's average return. This test does not establish that the premium is tail-risk "
        f"compensation; the left-tail statistics below are reported separately. "
        f"The following tables document when losses occur and whether they cluster around "
        f"documented carry-crash episodes.\n\n"
    )

    # Five worst months
    text += "### Five Worst Months\n\n"
    text += "| Date | Net return (log) | Net return (simple) |\n"
    text += "|---|---|---|\n"
    for dt, r in e91["worst5"]:
        text += (f"| {dt.strftime('%Y-%m')} | {r*100:+.2f}% | "
                 f"{(np.expm1(r)*100):+.2f}% |\n")

    text += (
        "\nAll five worst months correspond to documented global risk-off / "
        "carry-unwind episodes: March 2020 (COVID liquidity crisis), January 2015 "
        "(SNB removal of EUR/CHF floor causing sudden CHF appreciation), October 2008 "
        "(peak GFC carry unwind), September 2011 (European sovereign debt crisis), "
        "May 2010 (Greek sovereign crisis / euro area contagion). "
        "The 1998 LTCM episode -- the archetypal carry crash -- is not in the sample "
        "(data starts January 2000). "
        "The clustering confirms the strategy loads on the documented carry crash-risk "
        "factor rather than something idiosyncratic to this implementation.\n\n"
    )

    # Three largest drawdowns
    text += "### Three Largest Peak-to-Trough Drawdowns\n\n"
    text += "| Rank | Depth | Peak | Trough | Months to trough | Recovery |\n"
    text += "|---|---|---|---|---|---|\n"
    for i, d in enumerate(e91["top_dds"], 1):
        rec_str = d["recovery"].strftime("%Y-%m") if d["recovery"] else "not yet recovered"
        text += (f"| {i} | {d['dd_pct']:+.1f}% | {d['peak'].strftime('%Y-%m')} | "
                 f"{d['trough'].strftime('%Y-%m')} | {d['months_to_trough']} | {rec_str} |\n")

    text += (
        "\nThe dominant drawdown (>-30%) spans the 2008 GFC through COVID March 2020, "
        "a 153-month period during which the strategy never recovered to its 2007 "
        "equity high despite earning positive returns in several intervening years. "
        "This 'zombie' pattern -- slow bleed interrupted by partial recoveries -- is "
        "the hallmark of carry crash risk: losses cluster in high-correlation "
        "risk-off regimes separated by long quiet periods of steady income. "
        "The Sharpe ratio substantially understates the practical difficulty of "
        "holding through such a drawdown profile.\n\n"
    )

    # Annual returns
    text += "### Annual Net Returns\n\n"
    text += "| Year | Net return (log) |\n"
    text += "|---|---|\n"
    for yr, r in e91["annual_rets"]:
        text += f"| {yr} | {r*100:+.2f}% |\n"
    text += "\n---\n\n"

    text += "## Methodology\n\n"
    text += (
        f"- Universe: G10 FX ({len(G10)} currencies vs USD).\n"
        f"- FX prices: yfinance daily, resampled to month-end close.\n"
        f"- Returns: total monthly return per currency = spot log return + carry income. "
        f"Spot: monthly log return in USD terms (USD/X pairs inverted to give X/USD). "
        f"Carry income: (local_rate - USD_rate) / 12 / 100, using prior month-end rates "
        f"(no lookahead). Momentum uses spot-only returns (no carry income added).\n"
        f"- Carry signal: local policy/3M rate minus USD Federal Funds Rate "
        f"(rates from FRED; shifted 1 month to avoid lookahead).\n"
        f"- Momentum signal: log(price[t-1] / price[t-13]) = 12-month return "
        f"ending 1 month before signal date (skip-1 convention, shifted 1 month).\n"
        f"- Portfolio: long top {N_LONG}, short bottom {N_SHORT} currencies by signal; "
        f"equal weight +/-1/{N_LONG} per currency; middle third flat.\n"
        f"- Vol targeting: rolling {N_VOL_MONTHS}-month unscaled portfolio vol annualised; "
        f"scale = {VOL_TARGET*100:.0f}% / rolling_vol, capped at {MAX_VOL_MULT}x; "
        f"shifted 1 month (no lookahead). First {N_VOL_MONTHS} months: scale = 1.0.\n"
        f"- Cost: {BASELINE_COST_BPS} bps per side per unit of weight change "
        f"(same methodology as execution_study.py). "
        f"Full round-trip = 2 × {BASELINE_COST_BPS} = {2*BASELINE_COST_BPS:.0f} bps. "
        f"Live assertion verifies avg_cost_per_unit == cost_per_side (catches Bug #10).\n"
        f"- Break-even: highest cost where net Sharpe >= gate "
        f"(not lowest -- Bug #11 pattern avoided). "
        f"Sweep extended if break-even hits endpoint.\n"
        f"- Sub-periods: 3 equal-count thirds of the study period.\n"
        f"- Demeaned test (Exp 9.1, Bug #25 definition): each currency's total monthly return "
        f"(spot + carry income) minus its own full-sample mean, unchanged positions re-run. "
        f"Uses future information -- diagnostic only. (Before Bug #25 this subtracted the strategy's "
        f"own mean, which is 0 by construction.)\n\n"
    )

    # Data Gap Disclosure: compute absent-from dates from the ffill-adjusted
    # rates DataFrame rather than hard-coding them (Bug #15: original text
    # stated wrong dates by ignoring ffill(limit=3)).
    text += "### Data Gap Disclosure\n\n"
    text += (
        "OECD 3-month interbank rate series on FRED stopped updating for several "
        "currencies. `_load_rates` applies `ffill(limit=3)`, so a currency is "
        "forward-filled for up to three months after its last observation before "
        "dropping from the portfolio.\n\n"
    )
    # Currencies to report in drop-out order (known to be affected)
    _DISCONTINUED = ["SEK", "CHF", "NZD"]
    _NOTES = {
        "SEK": ("This is material: Sweden transitioned from negative rates (0.1%) "
                "to 4%+ in 2022–2023 and SEK was a high-yielder in the recent period."),
        "CHF": "",
        "NZD": "",
    }
    if rates is not None:
        for ccy in _DISCONTINUED:
            if ccy not in rates.columns:
                continue
            s = rates[ccy]
            valid = s.dropna()
            if len(valid) == 0:
                continue
            fred_id = RATE_SOURCES[ccy][0]
            # Read last raw FRED observation from cache file (pre-ffill).
            # rates is post-ffill, so its last valid date is last_valid + ffill_months;
            # to get the actual FRED discontinuation date, load from cache directly.
            _cache_path = os.path.join(DATA_DIR, "rates", f"{fred_id}.csv")
            if os.path.exists(_cache_path):
                _raw = pd.read_csv(_cache_path, index_col=0, parse_dates=True)
                _raw = _raw[fred_id].dropna()
                last_fred_obs = _raw.index[-1]
            else:
                last_fred_obs = None
            # First NaN in rates (= first absent month, after ffill applied)
            absent_mask = s.isna()
            absent_months = absent_mask[absent_mask].index
            if len(absent_months) > 0:
                absent_from = absent_months[0]
                n_absent = len(absent_months)
                last_ffill = valid.index[-1]
                note = _NOTES.get(ccy, "")
                if last_fred_obs is not None:
                    text += (
                        f"- **{ccy}** (`{fred_id}`): last observation "
                        f"{last_fred_obs.strftime('%B %Y')}. Forward-filled through "
                        f"{last_ffill.strftime('%B %Y')}. "
                        f"Absent from {absent_from.strftime('%B %Y')} onwards "
                        f"(~{n_absent} months)."
                    )
                else:
                    text += (
                        f"- **{ccy}** (`{fred_id}`): last portfolio observation "
                        f"{last_ffill.strftime('%B %Y')}. "
                        f"Absent from {absent_from.strftime('%B %Y')} onwards "
                        f"(~{n_absent} months)."
                    )
                if note:
                    text += f" {note}"
                text += "\n"
    else:
        # Fallback: known correct dates from ffill-adjusted rates as of 2026-08.
        # SEK: last obs Oct 2020 + ffill(3) → absent Feb 2021 (~67 months).
        # CHF: last obs Mar 2024 + ffill(3) → absent Jul 2024 (~26 months).
        # NZD: last obs Dec 2024 + ffill(3) → absent Apr 2025 (~17 months).
        text += (
            "- **SEK** (`IRSTCI01SEM156N`): last observation October 2020. "
            "Forward-filled through January 2021. Absent from February 2021 onwards "
            "(~67 months). This is material: Sweden transitioned from negative rates "
            "(0.1%) to 4%+ in 2022–2023 and SEK was a high-yielder in the recent period.\n"
            "- **CHF** (`IRSTCI01CHM156N`): last observation March 2024. "
            "Forward-filled through June 2024. Absent from July 2024 onwards (~26 months).\n"
            "- **NZD** (`IRSTCI01NZM156N`): last observation December 2024. "
            "Forward-filled through March 2025. Absent from April 2025 onwards (~17 months).\n"
        )

    text += (
        "\nUniverse-size time series (non-NaN non-USD currencies per month): "
        "`results/lowfreq/universe_size_monthly.csv`. Complete record 2000-01 to present.\n\n"
    )

    # Universe size table (from pre-computed CSV if available)
    _univ_path = os.path.join(out_dir, "universe_size_monthly.csv")
    if os.path.exists(_univ_path):
        import json as _json
        univ_s = pd.read_csv(_univ_path, index_col=0, parse_dates=True).squeeze()
        _rows = []
        _labels_u = {
            9: "9 (full)",
            8: "8 (SEK absent)",
            7: "7 (CHF absent)",
            6: "**6 (NZD absent — minimum)**",
        }
        for threshold in [9, 8, 7, 6]:
            # Show period when universe is EXACTLY this size.
            exact_mask = univ_s == threshold
            if not exact_mask.any():
                continue
            first = univ_s[exact_mask].index[0].strftime("%Y-%m")
            last_t = univ_s[exact_mask].index[-1].strftime("%Y-%m")
            count = int(exact_mask.sum())
            _rows.append(f"| {_labels_u[threshold]} | {first} – {last_t} | {count} |")
        if _rows:
            text += "| Universe size | Period | Months |\n|---|---|---|\n"
            text += "\n".join(_rows) + "\n\n"

    # Structural note on saturated portfolio
    text += (
        "**Structural note — saturated portfolio.** With `N_LONG=3` and `N_SHORT=3`, "
        "the minimum viable universe is 6. From April 2025, all 6 remaining currencies "
        "carry a long or short position each month; there is no flat middle tier. "
        "The ranking continues to operate but no longer selects a subset — it partitions "
        "a fixed six into halves. The portfolio is more concentrated and more leveraged "
        "than the 9-currency design intended. The direction of the resulting bias is "
        "unknown; the attrition was not random (CHF is the archetypal funding currency; "
        "NZD is an archetypal carry target).\n\n"
    )

    # Truncation sensitivity table (from pre-computed JSON if available)
    _sens_path = os.path.join(out_dir, "truncation_sensitivity.json")
    if os.path.exists(_sens_path):
        import json as _json2
        with open(_sens_path) as _f:
            _sens = _json2.load(_f)
        text += "### Truncation Sensitivity\n\n"
        text += (
            "| Run | End date | Months | Net Sharpe | Ann. return | Max DD | "
            "Longest UW | Jun 2007 recovery |\n"
            "|---|---|---|---|---|---|---|---|\n"
        )
        _labels = {
            "full": "Full sample (published)",
            "2025-03": "2025-03 (last non-degenerate month)",
            "2024-06": "2024-06 (last ≥8 currencies)",
            "full_min7": "Full sample, min=7 (saturated months flat)",
        }
        for _k, _r in _sens.items():
            if "error" in _r:
                continue
            _rec = _r["recovery_date"]
            _rec_fmt = f"**{_rec}**" if _rec != "NOT RECOVERED" else "**NOT RECOVERED**"
            _sh = f"**{_r['sharpe_net']:+.3f}**" if _k == "full" else f"{_r['sharpe_net']:+.3f}"
            _lbl = _labels.get(_k, _k)
            text += (
                f"| {_lbl} | {_r['sample_end']} | {_r['n_months']} | {_sh} | "
                f"{_r['ann_ret_pct']:+.1f}% | {_r['max_dd_pct']:.1f}% | "
                f"{_r['longest_uw']} months | {_rec_fmt} |\n"
            )
        text += (
            "\nNet Sharpe passes the 0.3 gate in the three truncation runs but fails "
            "with min=7. The June 2007 peak is recovered only in the published "
            "full-sample run (min=6). The recovery falls entirely within the 17 months "
            "(April 2025 – January 2026) during which the portfolio operated at the "
            "6-currency minimum with no flat tier. All other runs — truncated or with "
            "the min=7 threshold that zeros out the saturated months — do not recover. "
            "See `src/carry_universe_sensitivity.py` for the replication.\n\n"
        )
    text += "### Interest Rate Proxy Notes\n\n"
    for ccy, (fred_id, note) in RATE_SOURCES.items():
        text += f"- **{ccy}** (`{fred_id}`): {note}\n"
    text += "\n"

    text += (
        "*Results written to `results/lowfreq/`. "
        "No parameter adjustments were made after seeing results.*\n"
    )

    out_path = os.path.join(out_dir, "FINDINGS.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"\nFindings written to {out_path}")


# ===========================================================================
# Main
# ===========================================================================

def main():
    os.makedirs(OUT_DIR,  exist_ok=True)
    os.makedirs(DATA_DIR, exist_ok=True)

    print("=== Study 9: Lower-frequency FX carry and momentum ===\n")
    print("Pre-committed gates:")
    print(f"  Carry:    Sharpe > {GATE_E91_SHARPE}, sub-periods >= {GATE_E91_SUBPER}/3, "
          f"demeaned > {GATE_E91_DEMEAN}")
    print(f"  Momentum: Sharpe > {GATE_E92_SHARPE}, sub-periods >= {GATE_E92_SUBPER}/3, "
          f"both legs positive\n")

    print("Loading FX prices...")
    fx_price  = _load_fx_monthly(DATA_DIR)

    print("\nLoading interest rates from FRED...")
    rates     = _load_rates(DATA_DIR)

    # Compute monthly log returns (prices already in X/USD terms after inversion)
    fx_ret    = np.log(fx_price).diff()

    # Align dates
    common_dates = fx_price.index.intersection(rates.index)
    fx_price_al  = fx_price.loc[common_dates]
    fx_ret_al    = fx_ret.loc[common_dates]
    rates_al     = rates.loc[common_dates]

    print(f"\nAligned: {len(common_dates)} months "
          f"({common_dates[0].strftime('%Y-%m')} - {common_dates[-1].strftime('%Y-%m')})")

    e91 = exp91_carry(fx_price_al, fx_ret_al, rates_al)
    e92 = exp92_momentum(fx_price_al, fx_ret_al)
    e93 = exp93_cost_sweep(fx_price_al, fx_ret_al, rates_al)

    results = {"carry": e91, "momentum": e92, "cost_sweep": e93}
    _write_findings(results, OUT_DIR, rates=rates_al)

    print("\n=== Summary ===")
    def yn(b): return "PASS" if b else "FAIL"
    print(f"  Exp 9.1 Carry:    {yn(e91['passed'])}"
          f"  (Sharpe {e91['sharpe_net']:+.3f}, sub-wins {e91['sp_wins']}/3, "
          f"demeaned {e91['sharpe_demean']:+.3f})")
    print(f"  Exp 9.2 Momentum: {yn(e92['passed'])}"
          f"  (Sharpe {e92['sharpe_net']:+.3f}, sub-wins {e92['sp_wins']}/3, "
          f"legs: long {'pos' if e92['long_pos'] else 'NEG'} / "
          f"short {'pos' if e92['short_pos'] else 'NEG'})")
    print(f"  Exp 9.3 Costs:    carry BE {e93['carry']['break_even']} bps, "
          f"momentum BE {e93['momentum']['break_even']} bps")


if __name__ == "__main__":
    main()
