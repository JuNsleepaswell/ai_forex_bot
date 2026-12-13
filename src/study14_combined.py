#!/usr/bin/env python3
"""
study14_combined.py -- Study 14: is a combined, vol-forecast-sized trend + carry portfolio investable?

Hypothesis (stated before any result): each piece fails alone (G10 carry: crash-risk premium,
222-month drawdown; ETF trend: Sharpe 0.46 full sample but ~0.27 after 2010), but carry and trend
do well in different regimes, and the vol forecast is the most robust result in the pipeline.

STATUS OF THIS FILE AT FIRST COMMIT: constants, gates and the closing rule ONLY.  Nothing has
been computed.  The implementation is added in a LATER commit; git history is the evidence that
the gates preceded the results, and tests/test_study14_combined.py fails if the constants block
changes after the gates commit.  Decisions made after seeing results are recorded ONLY as dated
amendments OUTSIDE the constants block, never by editing it.
"""

# ===========================================================================
# PRE-COMMITTED CONSTANTS AND GATES -- written 2026-12-14, before any result
# ===========================================================================

STUDY = "Study 14"
OUT_DIR = "results/study14"

# --- Sleeves --------------------------------------------------------------------------------
# (a) CARRY: exactly Study 9 (src/lowfreq_carry_momentum.py): rate-differential ranking, long top
#     3 / short bottom 3 of the G10 currencies vs USD, monthly, signal lagged one month.  Must
#     reproduce Study 9's published net Sharpe BEFORE anything else runs; if not, abort.
CARRY_REPRODUCE_SHARPE = 0.406
CARRY_REPRODUCE_TOL = 0.02          # assert |reproduced - 0.406| <= 0.02
# (b) FX TREND: the trend_futures.py ensemble rule (sign of the average of MA 50/200 and 252d
#     momentum; 0 when they disagree) on the SAME G10 currencies (vs USD, daily).
# (c) ETF TREND: the same rule on the 27 ETFs of trend_futures.ALL_TICKERS.
# Trend sleeves size each instrument by its rolling 21-day vol toward TREND_INSTR_VOL_TARGET,
# capped at TREND_INSTR_MAX_SCALE (the published trend_futures rule), then average across
# instruments.  NOT included: FX cross-sectional momentum (failed in Study 9).
TREND_INSTR_VOL_TARGET = 0.15
TREND_INSTR_MAX_SCALE = 3.0
TREND_VOL_WINDOW = 21
SLEEVES = ("carry", "fx_trend", "etf_trend")
# Fixed equal risk across sleeves; NO full-sample weight optimisation (any weighting scheme
# would have to be walk-forward only, and none is used).
SLEEVE_WEIGHTS = {"carry": 1 / 3, "fx_trend": 1 / 3, "etf_trend": 1 / 3}

# --- Sizing arms (sleeve level) ---------------------------------------------------------------
# Each sleeve's UNIT return series (pre-scale, pre-cost) is scaled to SLEEVE_VOL_TARGET by
#   scale = min(SLEEVE_VOL_TARGET / sigma_hat, SLEEVE_MAX_SCALE),
# sigma_hat being known at the last trading day BEFORE the month starts and held constant for the
# month.  Arms differ ONLY in sigma_hat:
#   control : trailing 21-day realised vol of the sleeve's unit returns, annualised
#   xgb     : XGBoost forecast of the next-21-day daily vol of the same series (walk-forward)
# The PRIMARY portfolio for G1-G6, G8, G9 is the xgb arm (the hypothesis); G7 compares to control.
# Study 9's own 12-month vol target is REPLACED by the arm scale inside the combined portfolio
# (the standalone Study 9 reproduction check still uses Study 9's own vol target).
SLEEVE_VOL_TARGET = 0.10
SLEEVE_MAX_SCALE = 3.0
CONTROL_VOL_WINDOW = 21
PRIMARY_ARM = "xgb"
# Exposure matching (lesson of Exp 4/4b): the xgb arm's scale for each sleeve is multiplied by one
# constant so its mean gross exposure over the evaluation sample equals the control's.  The
# constant uses full-sample information and is a DIAGNOSTIC normalisation, as in Exp 4b.
EXPOSURE_MATCH_TOL = 1e-9
# XGB vol forecast (walk-forward, strictly out of sample at every rebalance).  HAR-style features
# of the sleeve's daily |return| (log mean-|r| over 1/5/22/63 days, 21d and 63d std, 21d mean
# return); target = log of the next-21-day std; same regressor settings as vol_forecast.py.
# NOTE: vol_forecast.py itself needs H1 bars, which exist for neither the ETFs nor all G10 pairs,
# so its feature set cannot be reused literally; this is the daily analogue and is labelled so.
VOLF_HORIZON = 21
VOLF_INIT_TRAIN_DAYS = 756
VOLF_RETRAIN_EVERY = 63
VOLF_PURGE = VOLF_HORIZON            # training rows need t + VOLF_HORIZON <= retrain date
VOLF_XGB = dict(n_estimators=300, max_depth=4, learning_rate=0.05, subsample=0.8,
                colsample_bytree=0.8, min_child_weight=10, reg_lambda=2.0, random_state=42)
VOLF_FEATURE_WINDOWS = (1, 5, 22, 63)

# --- Costs (existing repo conventions, charged per UNIT OF POSITION CHANGE on every leg) -----------
# Per side, on |delta position| of every instrument, including changes caused by re-scaling
# (reversals therefore pay two sides; stricter than trend_futures, which charges a flip once).
COST_PER_SIDE_FX = 2.0 / 10_000      # Study 9 BASELINE_COST_BPS = 2 bps per leg
COST_PER_SIDE_ETF = 0.0010           # trend_futures COST_LOW: 0.10% per flip
# Bug #10 pattern assertion: realised cost / sum|delta position| == cost per side (reused from Study 9).

# --- Financing --------------------------------------------------------------------------------
# Everything is expressed as EXCESS return over USD cash.
# FX positions (carry AND fx_trend sleeves): the daily accrual is the policy-rate differential
#   (rate_ccy - rate_USD) x position, from the Study 9 FRED rates, lagged one month.  FOR THE CARRY
#   SLEEVE THIS DIFFERENTIAL *IS* THE FINANCING AND THE CARRY INCOME: the return series includes it
#   exactly ONCE.  No separate swap is added on top (that would double count).  What IS added is the
#   broker's mark-up over the interbank differential, charged on |position| notional per day:
#   FX_MARKUP_PA = -(swap_long_pct + swap_short_pct) / 2, median over the G10 pairs in the Study 13a
#   broker swap table (results/broker_costs/FINDINGS.md), parsed by code at run time.
# ETF positions: excess return = position x (ETF return - USD cash rate); the broker financing /
#   borrow spread ETF_FINANCING_SPREAD_PA is charged on |position| notional per day (long and
#   short).  No ETF swap was ever measured: this value is an ASSUMPTION, flagged in FINDINGS.
ETF_FINANCING_SPREAD_PA = 0.015
FINANCING_DAY_COUNT = "monthly rate differential spread evenly over the trading days of the month"

# --- Evaluation windows -------------------------------------------------------------------------
# Evaluation sample = every trading day on which all three sleeves are live AND both vol arms have
# a forecast.  Both arms are always compared on exactly the same days.
N_SUBPERIODS = 3                     # equal-length (by calendar month) thirds of the evaluation sample
ANN_DAYS = 252

# --- Gates (all on the PRIMARY arm, net of costs and financing) ----------------------------------
GATE_G1_SHARPE = 0.5                 # G1: net Sharpe > 0.5
GATE_G2_MAX_DD = -0.25               # G2: max drawdown better than -25% (i.e. > -0.25)
GATE_G3_MAX_UNDERWATER_MONTHS = 60   # G3: longest underwater period < 60 months
GATE_G4_MIN_POSITIVE_SUBPERIODS = 2  # G4: net Sharpe > 0 in >= 2 of 3 sub-periods
GATE_G5_RECENT_SHARPE = 0.0          # G5: net Sharpe > 0 in the MOST RECENT sub-period (recency)
GATE_G6_DEMEANED_SHARPE = 0.2        # G6: demeaned Sharpe > 0.2 (see below)
GATE_G7_SHARPE_DELTA = 0.10          # G7: xgb minus control Sharpe >= 0.10 full sample AND in >= 2/3 sub-periods
GATE_G7_MIN_SUBPERIOD_WINS = 2
GATE_G8_BEATS_BENCHMARK = True       # G8: primary net Sharpe > passive benchmark net Sharpe (strict)
GATE_G9_DSR = 0.95                   # G9: deflated Sharpe ratio > 0.95
GATES = ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9")
NEAR_MISS_FRAC = 0.10                # symmetric marginal annotation (_marginal_str pattern)

# G6 demeaned Sharpe: the full-sample mean of each instrument's PRICE/spot return is removed and the
# portfolio re-run with the SAME positions, costs and financing (diagnostic; uses future knowledge of
# the mean, like bond_trend_test._demeaned_sharpe).  NOT the Study 9 construction: Study 9 subtracted
# the mean of the PORTFOLIO's net returns, whose Sharpe is zero by construction (see README, "demeaned
# Sharpe -0.000"); that test is vacuous and is not reused.

# G8 benchmark (defined before running): the same 27 ETFs, long only, equal RISK (weight proportional to
# 1/trailing-252d vol, rebalanced monthly, buy-and-hold in between), the G10 currencies HELD FLAT IN CASH
# (zero position), charged the same ETF costs and the same ETF financing rule, then multiplied by ONE
# constant so its realised volatility over the evaluation sample equals the primary arm's.  Sharpe is
# scale-invariant except for the financing/cost terms scaled with it; both are included.
BENCH_VOL_WINDOW = 252
BENCH_REBALANCE = "monthly"

# G9 deflated Sharpe ratio (Bailey & Lopez de Prado 2014), daily returns, T = days in the evaluation
# sample, skew/kurtosis of the primary arm.  N trials = the configurations evaluated in THIS study
# (STUDY_CONFIGS below) + the pipeline's existing trial count = the sum of results/gate_registry.csv
# BEFORE Study 14's rows were added (EXISTING_TRIALS_AT_GATE_COMMIT).  The variance of trial Sharpes is
# the variance across STUDY_CONFIGS' Sharpes (the registry trials carry no Sharpe).  Any configuration
# added later (post-hoc sensitivity) increases N via an amendment.
EXISTING_TRIALS_AT_GATE_COMMIT = 61
STUDY_CONFIGS = ("combined_xgb", "combined_control",
                 "carry_xgb", "carry_control", "fx_trend_xgb", "fx_trend_control",
                 "etf_trend_xgb", "etf_trend_control")
DSR_N_TRIALS = EXISTING_TRIALS_AT_GATE_COMMIT + len(STUDY_CONFIGS)

# --- Report only (no gate) -----------------------------------------------------------------------
# Correlation of carry and trend sleeve monthly returns, overall and in the worst 10% of months for
# carry; per-sleeve Sharpe; per-year returns; control-arm statistics; gross and net side by side.
WORST_CARRY_MONTH_FRAC = 0.10

# --- Closing rule (pre-committed) ----------------------------------------------------------------
# If ANY of G1, G5, G8 or G9 fails, the combined-portfolio path is CLOSED and the README says so,
# generated from the results.  Failing other gates is reported but does not by itself close it.
GATES_THAT_CLOSE_PATH = ("G1", "G5", "G8", "G9")
# Nothing is tuned after the out-of-sample numbers are seen.  A parameter judged wrong afterwards is
# run only as a separately labelled POST-HOC sensitivity analysis and counted in N for G9.


# ===========================================================================
# IMPLEMENTATION (added after the constants were committed in 9b92e8f)
# ===========================================================================
# Amendments made after seeing results go BELOW this line, dated and labelled -- never in the
# constants block above.

import json
import os
import re
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")
RF_COL = "USD"
SQRT_D = np.sqrt(ANN_DAYS)

# ---------------------------------------------------------------------------------------------
# AMENDMENTS (dated, made after seeing results; none changes a constant, gate or the closing rule)
# ---------------------------------------------------------------------------------------------
AMENDMENTS = [
    ("2026-12-14", "BUG FIX, G8 benchmark. First run: run_benchmark() returned identically zero, so the "
                   "benchmark Sharpe was NaN and G8 was evaluated against NaN. Cause: the benchmark's trailing "
                   "252-day vol was a rolling window over the master calendar, in which ETF returns are NaN on "
                   "FX-only days (US holidays), so the window never filled. Fix: the vol is computed on each "
                   "ETF's own calendar and forward-filled. Benchmark definition (constants) unchanged. The "
                   "first-run primary-arm numbers did not depend on the benchmark and are unchanged. A "
                   "regression test with holiday gaps was added."),
]


def _out(*p) -> str:
    return os.path.join(REPO, OUT_DIR, *p)


def _lazy_imports():
    """Heavy / side-effectful imports kept out of module import so README tooling stays light."""
    if SRC not in sys.path:
        sys.path.insert(0, SRC)
    import lowfreq_carry_momentum as s9
    import trend_futures as tf
    return s9, tf


# --------------------------------------------------------------------- statistics ------------
def sharpe_d(r) -> float:
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    if len(r) < 20 or r.std() < 1e-14:
        return float("nan")
    return float(r.mean() / r.std() * SQRT_D)


def equity(r: pd.Series) -> pd.Series:
    return (1.0 + r.fillna(0.0)).cumprod()


def max_drawdown(r: pd.Series) -> float:
    e = equity(r)
    return float((e / e.cummax() - 1.0).min())


def longest_underwater_months(r: pd.Series) -> float:
    """Longest span (months) from an equity peak to the date that peak is regained (or the sample end)."""
    e = equity(r)
    peak = e.cummax()
    under = e < peak - 1e-15
    longest = 0.0
    start = None
    idx = e.index
    for i, u in enumerate(under.values):
        if u and start is None:
            start = idx[i - 1] if i > 0 else idx[i]
        if (not u) and start is not None:
            longest = max(longest, (idx[i] - start).days)
            start = None
    if start is not None:
        longest = max(longest, (idx[-1] - start).days)
    return longest / (365.25 / 12.0)


def month_thirds(idx: pd.DatetimeIndex, n: int = N_SUBPERIODS) -> list:
    """Equal-length (by calendar month) thirds of a daily index -> list of boolean masks."""
    months = pd.Series(idx.to_period("M"), index=idx)
    uniq = months.drop_duplicates().values
    parts = np.array_split(np.arange(len(uniq)), n)
    out = []
    for p in parts:
        sel = set(uniq[p])
        out.append(np.array([m in sel for m in months.values]))
    return out


def marginal_str(actual: float, gate: float) -> str:
    if not np.isfinite(actual) or gate == 0:
        return ""
    rel = abs(actual - gate) / abs(gate)
    if rel > NEAR_MISS_FRAC:
        return ""
    return (f" (marginal pass; margin {actual - gate:+.3f})" if actual > gate
            else f" (near-miss; margin {actual - gate:+.3f})")


# --------------------------------------------------------------------- data ------------------
def load_fx_daily() -> pd.DataFrame:
    """Daily G10 prices in X/USD terms (same tickers/sign as Study 9).  Cached."""
    s9, _ = _lazy_imports()
    path = os.path.join(REPO, "data", "lowfreq", "fx_daily.csv")
    if os.path.exists(path):
        return pd.read_csv(path, index_col=0, parse_dates=True)
    import yfinance as yf
    cols = {}
    for ccy, (tk, sign) in s9.G10.items():
        raw = yf.download(tk, start=s9.START_DATE, interval="1d", auto_adjust=True, progress=False)
        if raw.empty:
            continue
        px = raw["Close"].squeeze().dropna()
        cols[ccy] = (1.0 / px) if sign == -1 else px
    df = pd.DataFrame(cols).sort_index()
    df.to_csv(path)
    return df


def load_etf_daily() -> pd.DataFrame:
    _, tf = _lazy_imports()
    cols = {}
    for t in tf.ALL_TICKERS:
        p = os.path.join(REPO, tf.CACHE_DIR, f"{t}.csv")
        if os.path.exists(p):
            cols[t] = pd.read_csv(p, index_col=0, parse_dates=True)["Close"]
    return pd.DataFrame(cols).sort_index()


def parse_fx_markup_pa(findings_path: str, ccys=None) -> float:
    """Median over G10 pairs of -(swap_long_pct + swap_short_pct)/2 (% p.a.) from the Study 13a swap table."""
    g10_pairs = {"EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDJPY", "USDCHF", "USDCAD", "USDNOK", "USDSEK"}
    vals = []
    for line in open(findings_path, encoding="utf-8"):
        m = re.match(r"\|\s*([A-Z]{6})\s*\|\s*[-\d.]+\s*\|\s*[-\d.]+\s*\|\s*1\s*\|\s*([-\d.]+)%\s*\|\s*([-\d.]+)%\s*\|", line)
        if m and m.group(1) in g10_pairs:
            vals.append(-(float(m.group(2)) + float(m.group(3))) / 2.0)
    if not vals:
        raise RuntimeError("no G10 swap rows parsed from the Study 13a FINDINGS table")
    return float(np.median(vals)), len(vals)


# --------------------------------------------------------------------- sleeves ----------------
class Sleeve:
    """Unit positions P (frac of sleeve NAV), price returns R, financing credit F per unit position per
    day (signed), markup K per unit |position| per day (cost), per-side trading cost c."""

    def __init__(self, name, P, R, F, K, c):
        self.name, self.P, self.R, self.F, self.K, self.c = name, P, R, F, K, c
        self.cols = list(P.columns)

    def unit_return(self) -> pd.Series:
        return (self.P * (self.R.fillna(0.0) + self.F)).sum(axis=1)

    def unit_gross_exposure(self) -> pd.Series:
        return self.P.abs().sum(axis=1)


def trend_positions(prices: pd.DataFrame) -> pd.DataFrame:
    """trend_futures ensemble rule + per-instrument vol sizing; averaged over active instruments.
    Position during day d uses signal and size known at d-1 (as trend_futures.backtest_one)."""
    _, tf = _lazy_imports()
    pos = {}
    for t in prices.columns:
        close = prices[t].dropna()
        if len(close) < tf.WARMUP + 30:
            continue
        lr = np.log(close / close.shift(1))
        vol = lr.rolling(TREND_VOL_WINDOW).std().clip(lower=1e-8)
        sz = ((TREND_INSTR_VOL_TARGET / np.sqrt(ANN_DAYS)) / vol).clip(upper=TREND_INSTR_MAX_SCALE)
        sig = tf.sig_ensemble(close)
        active = sig.shift(1)
        pos[t] = (active * sz.shift(1))
    P = pd.DataFrame(pos).reindex(prices.index)
    n_active = P.notna().sum(axis=1).replace(0, np.nan)
    return P.div(n_active, axis=0).fillna(0.0)


def _month_end(idx: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return (idx + pd.offsets.MonthEnd(0)).normalize()


def build_sleeves(master: pd.DatetimeIndex, fx_px: pd.DataFrame, etf_px: pd.DataFrame,
                  rates: pd.DataFrame, carry_sig: pd.DataFrame, base_w: pd.DataFrame,
                  fx_markup_pa: float) -> dict:
    ccys = [c for c in fx_px.columns if c in carry_sig.columns]
    fx_px = fx_px[ccys]
    R_fx = fx_px.pct_change().reindex(master)
    me = _month_end(master)
    n_m = pd.Series(1, index=master).groupby(me).transform("sum").values
    # financing credit per unit position per day: the lagged rate differential (decimal) spread evenly
    diff = carry_sig[ccys].reindex(me).fillna(0.0).values / 100.0 / 12.0
    F_fx = pd.DataFrame(diff / n_m[:, None], index=master, columns=ccys)
    K_fx = pd.DataFrame(fx_markup_pa / 100.0 / ANN_DAYS, index=master, columns=ccys)

    # carry sleeve: Study 9 base weights, held for the whole month
    P_carry = base_w.reindex(columns=ccys).reindex(me).fillna(0.0)
    P_carry.index = master
    carry = Sleeve("carry", P_carry, R_fx, F_fx, K_fx, COST_PER_SIDE_FX)

    P_fxt = trend_positions(fx_px).reindex(master).ffill().fillna(0.0)
    fx_trend = Sleeve("fx_trend", P_fxt, R_fx, F_fx, K_fx, COST_PER_SIDE_FX)

    R_etf = etf_px.pct_change().reindex(master)
    rf = rates[RF_COL].shift(1).reindex(me).fillna(0.0).values / 100.0 / 12.0
    F_etf = pd.DataFrame(-(rf / n_m)[:, None] * np.ones((1, etf_px.shape[1])), index=master, columns=etf_px.columns)
    K_etf = pd.DataFrame(ETF_FINANCING_SPREAD_PA / ANN_DAYS, index=master, columns=etf_px.columns)
    P_etf = trend_positions(etf_px).reindex(master).ffill().fillna(0.0)
    etf_trend = Sleeve("etf_trend", P_etf, R_etf, F_etf, K_etf, COST_PER_SIDE_ETF)
    return {"carry": carry, "fx_trend": fx_trend, "etf_trend": etf_trend}


# --------------------------------------------------------------------- vol forecast ------------
def vol_features(u: pd.Series) -> pd.DataFrame:
    a = u.abs()
    f = {}
    for w in VOLF_FEATURE_WINDOWS:
        f[f"logabs_{w}"] = np.log(a.rolling(w).mean() + 1e-8)
    f["std_21"] = np.log(u.rolling(21).std() + 1e-8)
    f["std_63"] = np.log(u.rolling(63).std() + 1e-8)
    f["mean_21"] = u.rolling(21).mean()
    return pd.DataFrame(f)


def vol_forecast_series(u: pd.Series) -> pd.Series:
    """Walk-forward XGB forecast, at each day d, of the next-VOLF_HORIZON-day daily std of u.

    Strictly out of sample: the model used at day d was trained at a retrain day T <= d on rows t with
    t + VOLF_HORIZON <= T, i.e. whose whole target window had been observed by T; the features at d use
    data through d only.  Returns daily std (NOT annualised); NaN until the first model exists."""
    from xgboost import XGBRegressor
    u = u.astype(float)
    X = vol_features(u)
    y = np.log(u[::-1].rolling(VOLF_HORIZON).std()[::-1].shift(-1) + 1e-8)   # std of u[t+1..t+H]
    n = len(u)
    out = np.full(n, np.nan)
    valid_x = X.notna().all(axis=1).values
    first_valid = int(np.argmax(valid_x)) if valid_x.any() else n
    T = first_valid + VOLF_INIT_TRAIN_DAYS
    Xv, yv = X.values, y.values
    while T < n:
        rows = np.where(valid_x[:T] & np.isfinite(yv[:T]))[0]
        rows = rows[rows + VOLF_HORIZON <= T]           # target window fully observed by T
        if len(rows) >= 200:
            m = XGBRegressor(**VOLF_XGB, n_jobs=1, verbosity=0)
            m.fit(Xv[rows], yv[rows])
            hi = min(T + VOLF_RETRAIN_EVERY, n)
            ok = valid_x[T:hi]
            pred = np.full(hi - T, np.nan)
            if ok.any():
                pred[ok] = np.exp(m.predict(Xv[T:hi][ok]))
            out[T:hi] = pred
        T += VOLF_RETRAIN_EVERY
    return pd.Series(out, index=u.index)


# --------------------------------------------------------------------- scales ------------------
def monthly_scale(sigma_ann: pd.Series, master: pd.DatetimeIndex) -> pd.Series:
    """Scale for each day = clip(target/sigma) using sigma known at the last day BEFORE the month starts."""
    me = _month_end(master)
    first_of_month = pd.Series(master, index=master).groupby(me).transform("min")
    is_first = master == first_of_month.values
    prev_sigma = sigma_ann.shift(1)
    s0 = pd.Series(np.where(is_first, prev_sigma.values, np.nan), index=master)
    s = s0.groupby(me).transform("first")
    return (SLEEVE_VOL_TARGET / s).clip(upper=SLEEVE_MAX_SCALE)


def control_sigma(u: pd.Series) -> pd.Series:
    return u.rolling(CONTROL_VOL_WINDOW).std() * SQRT_D


def make_scales(sleeves: dict, master: pd.DatetimeIndex, forecasts: dict | None = None) -> dict:
    """{'control': {sleeve: Series}, 'xgb': {sleeve: Series}} (unmatched)."""
    ctrl, xgb = {}, {}
    for k, sl in sleeves.items():
        u = sl.unit_return()
        ctrl[k] = monthly_scale(control_sigma(u), master)
        if forecasts is not None:
            f = forecasts[k]
        else:
            nz = np.flatnonzero(u.values != 0)
            f = vol_forecast_series(u.iloc[nz[0]:]).reindex(master) if len(nz) else pd.Series(np.nan, index=master)
        xgb[k] = monthly_scale(f * SQRT_D, master)
    return {"control": ctrl, "xgb": xgb}


def eval_mask(scales: dict, master: pd.DatetimeIndex, end: pd.Timestamp) -> np.ndarray:
    ok = np.ones(len(master), bool)
    for arm in scales.values():
        for s in arm.values():
            ok &= s.notna().values
    return ok & (master <= end)


def match_exposure(sleeves: dict, scales: dict, mask: np.ndarray) -> dict:
    """Multiply each sleeve's xgb scale by k so mean gross exposure over `mask` equals the control's."""
    out = {"control": scales["control"], "xgb": {}, "k": {}}
    for name, sl in sleeves.items():
        g = sl.unit_gross_exposure()
        ec = float((scales["control"][name] * g).values[mask].mean())
        ex = float((scales["xgb"][name] * g).values[mask].mean())
        k = ec / ex if ex > 0 else 1.0
        out["xgb"][name] = scales["xgb"][name] * k
        out["k"][name] = k
    return out


# --------------------------------------------------------------------- engine ------------------
def run_sleeve(sl: Sleeve, scale: pd.Series, weight: float, R_override: pd.DataFrame | None = None) -> dict:
    S = scale.fillna(0.0)
    P = sl.P.mul(S * weight, axis=0)
    R = (R_override if R_override is not None else sl.R).fillna(0.0)
    gross = (P * (R + sl.F)).sum(axis=1)
    markup = (P.abs() * sl.K).sum(axis=1)
    dP = P.diff().abs()
    dP.iloc[0] = P.iloc[0].abs()
    traded = dP.sum(axis=1)
    cost = sl.c * traded
    # Bug #10 pattern assertion: realised cost per unit of |delta position| == cost per side
    tot = float(traded.sum())
    if tot > 1e-12:
        assert abs(float(cost.sum()) / tot - sl.c) < 1e-12, f"[{sl.name}] cost assertion failed"
    return {"gross": gross, "markup": markup, "cost": cost, "net": gross - markup - cost,
            "gross_exposure": P.abs().sum(axis=1), "traded": traded}


def run_portfolio(sleeves: dict, scales_arm: dict, R_override: dict | None = None) -> dict:
    parts = {n: run_sleeve(sl, scales_arm[n], SLEEVE_WEIGHTS[n],
                           None if R_override is None else R_override.get(n))
             for n, sl in sleeves.items()}
    tot = {k: sum(p[k] for p in parts.values()) for k in ("gross", "markup", "cost", "net", "gross_exposure")}
    return {"sleeves": parts, **tot}


def demeaned_returns(sleeves: dict, mask: np.ndarray) -> dict:
    out = {}
    for n, sl in sleeves.items():
        R = sl.R
        mu = R[mask].mean()                                  # per instrument, over the evaluation sample
        out[n] = (R - mu).where(R.notna(), 0.0)
    return out


# --------------------------------------------------------------------- benchmark ----------------
def run_benchmark(etf_px: pd.DataFrame, master: pd.DatetimeIndex, rates: pd.DataFrame) -> pd.Series:
    """Equal-risk long-only buy-and-hold of the ETFs (monthly rebalance, 1/trailing-252d-vol weights),
    G10 FX flat in cash, ETF costs and the same ETF financing rule.  Unscaled; Sharpe is invariant to the
    vol-matching constant because every term is linear in it."""
    R_own = etf_px.pct_change()
    R = R_own.reindex(master)
    # vol on each ETF's OWN calendar (rolling over the master calendar never fills: ETF returns are NaN on FX-only days)
    vol = R_own.rolling(BENCH_VOL_WINDOW).std().reindex(master).ffill().shift(1)
    me = _month_end(master)
    first = pd.Series(master, index=master).groupby(me).transform("min").values == master
    w_raw = (1.0 / vol).where(vol > 0)
    w = w_raw.div(w_raw.sum(axis=1), axis=0)
    w0 = w.where(np.repeat(first[:, None], w.shape[1], axis=1))
    w0 = w0.groupby(me).transform("first").fillna(0.0)
    g = (1.0 + R.fillna(0.0))
    drift = g.groupby(me).cumprod().groupby(me).shift(1).fillna(1.0)     # growth since month start, as of day open
    P = w0 * drift
    rf = rates[RF_COL].shift(1).reindex(me).fillna(0.0).values / 100.0 / 12.0
    n_m = pd.Series(1, index=master).groupby(me).transform("sum").values
    gross = (P * R.fillna(0.0)).sum(axis=1) - P.sum(axis=1) * (rf / n_m)
    markup = P.abs().sum(axis=1) * ETF_FINANCING_SPREAD_PA / ANN_DAYS
    dP = P.diff().abs()
    dP.iloc[0] = P.iloc[0].abs()
    cost = COST_PER_SIDE_ETF * dP.sum(axis=1)
    return gross - markup - cost


# --------------------------------------------------------------------- DSR -------------------
def dsr(sr_ann: float, trial_sr_ann, T: int, skew: float, kurt: float, n_trials: int) -> dict:
    from scipy.stats import norm
    sr = sr_ann / SQRT_D
    v = float(np.var(np.asarray(trial_sr_ann, float) / SQRT_D, ddof=1))
    g = 0.5772156649015329
    sr0 = np.sqrt(v) * ((1 - g) * norm.ppf(1 - 1.0 / n_trials) + g * norm.ppf(1 - 1.0 / (n_trials * np.e)))
    denom = np.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4.0 * sr ** 2))
    z = (sr - sr0) * np.sqrt(T - 1) / denom
    return {"sr_period": float(sr), "sr0_period": float(sr0), "sr0_annualised": float(sr0 * SQRT_D),
            "var_trials_period": v, "z": float(z), "dsr": float(norm.cdf(z)), "T": int(T),
            "skew": float(skew), "kurtosis": float(kurt), "n_trials": int(n_trials)}


# --------------------------------------------------------------------- evaluation ----------------
def stats_for(net: pd.Series, mask: np.ndarray) -> dict:
    r = net[mask]
    thirds = month_thirds(r.index)
    sub = [{"start": str(r.index[t][0].date()), "end": str(r.index[t][-1].date()),
            "n_days": int(t.sum()), "sharpe": sharpe_d(r.values[t])} for t in thirds]
    return {"sharpe": sharpe_d(r.values), "max_dd": max_drawdown(r),
            "underwater_months": longest_underwater_months(r), "sub": sub,
            "ann_return": float(r.mean() * ANN_DAYS), "ann_vol": float(r.std() * SQRT_D),
            "n_days": int(len(r)), "start": str(r.index[0].date()), "end": str(r.index[-1].date())}


def evaluate(results: dict) -> dict:
    """results: dict of intermediate objects from main(); returns gate verdicts."""
    mask = results["mask"]
    prim = results["port"][PRIMARY_ARM]
    ctrl = results["port"]["control"]
    sp = stats_for(prim["net"], mask)
    sc = stats_for(ctrl["net"], mask)
    gross = stats_for(prim["gross"], mask)
    dm = results["demeaned_net"]
    sh_dm = sharpe_d(dm[mask])
    bench = results["bench_net"]
    sh_bench = sharpe_d(bench[mask])
    # G7
    thirds = month_thirds(prim["net"][mask].index)
    deltas = [s["sharpe"] - c["sharpe"] for s, c in zip(sp["sub"], sc["sub"])]
    full_delta = sp["sharpe"] - sc["sharpe"]
    g7_wins = sum(d >= GATE_G7_SHARPE_DELTA for d in deltas)
    # G9
    r = prim["net"][mask].values
    from scipy.stats import kurtosis, skew
    trial = results["config_sharpes"]
    d9 = dsr(sp["sharpe"], list(trial.values()), len(r), float(skew(r)), float(kurtosis(r, fisher=False)),
             DSR_N_TRIALS)
    g = {
        "G1": bool(sp["sharpe"] > GATE_G1_SHARPE),
        "G2": bool(sp["max_dd"] > GATE_G2_MAX_DD),
        "G3": bool(sp["underwater_months"] < GATE_G3_MAX_UNDERWATER_MONTHS),
        "G4": bool(sum(s["sharpe"] > 0 for s in sp["sub"]) >= GATE_G4_MIN_POSITIVE_SUBPERIODS),
        "G5": bool(sp["sub"][-1]["sharpe"] > GATE_G5_RECENT_SHARPE),
        "G6": bool(sh_dm > GATE_G6_DEMEANED_SHARPE),
        "G7": bool(full_delta >= GATE_G7_SHARPE_DELTA and g7_wins >= GATE_G7_MIN_SUBPERIOD_WINS),
        "G8": bool(sp["sharpe"] > sh_bench),
        "G9": bool(d9["dsr"] > GATE_G9_DSR),
    }
    closing = [k for k in GATES_THAT_CLOSE_PATH if not g[k]]
    return {"primary": sp, "control": sc, "gross": gross, "demeaned_sharpe": sh_dm,
            "bench_sharpe": sh_bench, "g7_full_delta": full_delta, "g7_sub_deltas": deltas,
            "g7_wins": int(g7_wins), "dsr": d9, "gates": g, "closing_failures": closing,
            "path_closed": bool(closing), "all_pass": all(g.values())}


def report_only(results: dict) -> dict:
    mask = results["mask"]
    sl = results["port"][PRIMARY_ARM]["sleeves"]
    monthly = {n: (1.0 + p["net"][mask]).groupby(p["net"][mask].index.to_period("M")).prod() - 1.0
               for n, p in sl.items()}
    M = pd.DataFrame(monthly)
    trend = (M["fx_trend"] + M["etf_trend"]) / 2.0
    worst = M["carry"] <= M["carry"].quantile(WORST_CARRY_MONTH_FRAC)
    def corr(a, b, sel=None):
        x, y = (a[sel], b[sel]) if sel is not None else (a, b)
        return float(np.corrcoef(x, y)[0, 1]) if len(x) > 3 else float("nan")
    yr = results["port"][PRIMARY_ARM]["net"][mask]
    per_year = (1.0 + yr).groupby(yr.index.year).prod() - 1.0
    return {
        "corr_carry_fx_trend": corr(M["carry"], M["fx_trend"]),
        "corr_carry_etf_trend": corr(M["carry"], M["etf_trend"]),
        "corr_carry_trend_avg": corr(M["carry"], trend),
        "corr_carry_fx_trend_worst10": corr(M["carry"], M["fx_trend"], worst.values),
        "corr_carry_etf_trend_worst10": corr(M["carry"], M["etf_trend"], worst.values),
        "corr_carry_trend_avg_worst10": corr(M["carry"], trend, worst.values),
        "n_worst_months": int(worst.sum()),
        "sleeve_sharpe": {n: sharpe_d(p["net"][mask].values) for n, p in sl.items()},
        "sleeve_sharpe_control": {n: sharpe_d(p["net"][mask].values)
                                  for n, p in results["port"]["control"]["sleeves"].items()},
        "per_year": {int(k): float(v) for k, v in per_year.items()},
        "decomposition": {k: float(results["port"][PRIMARY_ARM][k][mask].sum() * 1.0)
                          for k in ("gross", "markup", "cost", "net")},
    }


# --------------------------------------------------------------------- report ----------------
def _pf(b) -> str:
    return "PASS" if b else "FAIL"


def failure_detail(ev: dict) -> str:
    p = ev["primary"]
    parts = []
    g = ev["gates"]
    if not g["G1"]:
        parts.append(f"G1: Sharpe (net) {p['sharpe']:.3f} vs > {GATE_G1_SHARPE}")
    if not g["G5"]:
        parts.append(f"G5: most recent sub-period Sharpe {p['sub'][-1]['sharpe']:+.3f} vs > {GATE_G5_RECENT_SHARPE}")
    if not g["G8"]:
        parts.append(f"G8: Sharpe {p['sharpe']:.3f} vs passive benchmark {ev['bench_sharpe']:.3f}")
    if not g["G9"]:
        parts.append(f"G9: deflated Sharpe {ev['dsr']['dsr']:.3f} vs > {GATE_G9_DSR}")
    return "; ".join(parts)


def render(r: dict) -> str:
    ev, ro, meta = r["eval"], r["report_only"], r["meta"]
    p, c = ev["primary"], ev["control"]
    L = [f"# {STUDY}: combined vol-forecast-sized trend + carry portfolio (auto-generated)", "",
         f"Gates, sizing, cost, financing and the closing rule are constants at the top of `src/study14_combined.py`, "
         f"committed (9b92e8f) before any number below existed. Evaluation sample {p['start']} .. {p['end']} "
         f"({p['n_days']} trading days). All returns are EXCESS over USD cash, net of costs, financing and broker mark-up. "
         f"Primary arm: **{PRIMARY_ARM}** (XGB vol forecast); control: trailing 21-day vol; arms exposure-matched. "
         f"Study 9 reproduction: carry net Sharpe {meta['carry_reproduced']:.3f} (required {CARRY_REPRODUCE_SHARPE} +/- {CARRY_REPRODUCE_TOL}).", "",
         "## Verdict", "", "| Gate | Rule | Result |", "|---|---|---|",
         f"| G1 net Sharpe | > {GATE_G1_SHARPE} | **{_pf(ev['gates']['G1'])}** ({p['sharpe']:.3f}){marginal_str(p['sharpe'], GATE_G1_SHARPE)} |",
         f"| G2 max drawdown | better than {GATE_G2_MAX_DD:.0%} | **{_pf(ev['gates']['G2'])}** ({p['max_dd']:.1%}) |",
         f"| G3 longest underwater | < {GATE_G3_MAX_UNDERWATER_MONTHS} months | **{_pf(ev['gates']['G3'])}** ({p['underwater_months']:.0f} months) |",
         f"| G4 sub-periods | net Sharpe > 0 in >= {GATE_G4_MIN_POSITIVE_SUBPERIODS}/3 | **{_pf(ev['gates']['G4'])}** ({sum(s['sharpe'] > 0 for s in p['sub'])}/3) |",
         f"| G5 recency | most recent sub-period net Sharpe > {GATE_G5_RECENT_SHARPE} | **{_pf(ev['gates']['G5'])}** ({p['sub'][-1]['sharpe']:+.3f}) |",
         f"| G6 demeaned Sharpe | > {GATE_G6_DEMEANED_SHARPE} | **{_pf(ev['gates']['G6'])}** ({ev['demeaned_sharpe']:+.3f}){marginal_str(ev['demeaned_sharpe'], GATE_G6_DEMEANED_SHARPE)} |",
         f"| G7 vol forecast vs control | delta >= {GATE_G7_SHARPE_DELTA} full sample and in >= {GATE_G7_MIN_SUBPERIOD_WINS}/3 sub-periods | **{_pf(ev['gates']['G7'])}** (full {ev['g7_full_delta']:+.3f}; sub-periods {', '.join(f'{d:+.3f}' for d in ev['g7_sub_deltas'])}) |",
         f"| G8 passive benchmark | net Sharpe > benchmark | **{_pf(ev['gates']['G8'])}** ({p['sharpe']:.3f} vs {ev['bench_sharpe']:.3f}) |",
         f"| G9 deflated Sharpe | > {GATE_G9_DSR} | **{_pf(ev['gates']['G9'])}** ({ev['dsr']['dsr']:.4f}; N = {ev['dsr']['n_trials']}) |", ""]
    if ev["path_closed"]:
        L += [f"**CLOSED: the combined-portfolio path is closed ({failure_detail(ev)}).** Pre-committed closing rule: failure of any of "
              f"{', '.join(GATES_THAT_CLOSE_PATH)}.", ""]
    else:
        L += ["No closing gate failed (" + ", ".join(GATES_THAT_CLOSE_PATH) + "). "
              + ("All nine gates pass." if ev["all_pass"] else
                 "Failed non-closing gates: " + ", ".join(k for k, v in ev["gates"].items() if not v) + "."), ""]
    L += ["## Primary arm vs control, gross and net side by side", "",
          "| Arm | Gross Sharpe | Net Sharpe | Ann. return (net) | Ann. vol | Max DD | Longest underwater (months) |", "|---|---|---|---|---|---|---|",
          f"| {PRIMARY_ARM} (primary) | {ev['gross']['sharpe']:+.3f} | {p['sharpe']:+.3f} | {p['ann_return']:+.2%} | {p['ann_vol']:.2%} | {p['max_dd']:.1%} | {p['underwater_months']:.0f} |",
          f"| control | {r['control_gross_sharpe']:+.3f} | {c['sharpe']:+.3f} | {c['ann_return']:+.2%} | {c['ann_vol']:.2%} | {c['max_dd']:.1%} | {c['underwater_months']:.0f} |", "",
          f"Primary net P&L decomposition over the sample (sum of daily fractions): gross {ro['decomposition']['gross']:+.3f}, "
          f"broker mark-up/financing spread {-ro['decomposition']['markup']:+.3f}, trading cost {-ro['decomposition']['cost']:+.3f}, net {ro['decomposition']['net']:+.3f}.", "",
          "## Sub-periods (equal thirds by calendar month)", "", "| Sub-period | Dates | Primary net Sharpe | Control net Sharpe | Delta |", "|---|---|---|---|---|"]
    for i, (s, cc) in enumerate(zip(p["sub"], c["sub"]), 1):
        L.append(f"| {i} | {s['start']} .. {s['end']} | {s['sharpe']:+.3f} | {cc['sharpe']:+.3f} | {s['sharpe'] - cc['sharpe']:+.3f} |")
    L += ["", "## Report only", "",
          f"- Carry vs trend sleeve monthly return correlation: carry/FX-trend {ro['corr_carry_fx_trend']:+.2f}, carry/ETF-trend {ro['corr_carry_etf_trend']:+.2f}, carry/average-trend {ro['corr_carry_trend_avg']:+.2f}.",
          f"- In carry's worst 10% of months (n = {ro['n_worst_months']}): carry/FX-trend {ro['corr_carry_fx_trend_worst10']:+.2f}, carry/ETF-trend {ro['corr_carry_etf_trend_worst10']:+.2f}, carry/average-trend {ro['corr_carry_trend_avg_worst10']:+.2f}.", "",
          "| Sleeve | Net Sharpe (xgb arm, own scale) | Net Sharpe (control) |", "|---|---|---|"]
    for n in SLEEVES:
        L.append(f"| {n} | {ro['sleeve_sharpe'][n]:+.3f} | {ro['sleeve_sharpe_control'][n]:+.3f} |")
    L += ["", "| Year | Primary net return |", "|---|---|"]
    for y, v in ro["per_year"].items():
        L.append(f"| {y} | {v:+.2%} |")
    d9 = ev["dsr"]
    L += ["", "## Deflated Sharpe ratio (G9)", "",
          f"N = {d9['n_trials']} = {EXISTING_TRIALS_AT_GATE_COMMIT} existing registry trials + {len(STUDY_CONFIGS)} configurations in this study. "
          f"Observed per-period Sharpe {d9['sr_period']:.5f}; benchmark SR0 {d9['sr0_period']:.5f} (annualised {d9['sr0_annualised']:+.3f}); "
          f"variance of the study's configuration Sharpes {d9['var_trials_period']:.3e}; T = {d9['T']}, skew {d9['skew']:.2f}, kurtosis {d9['kurtosis']:.1f}.", "",
          "| Configuration | Net Sharpe |", "|---|---|"]
    for k, v in r["config_sharpes"].items():
        L.append(f"| {k} | {v:+.3f} |")
    L += ["", "## Exposure matching and financing", "",
          "Exposure-match constants applied to the xgb scale (control mean gross / xgb mean gross): "
          + ", ".join(f"{n} {k:.3f}" for n, k in meta["k"].items()) + ". Mean gross exposure: "
          f"xgb {meta['mean_gross']['xgb']:.4f}, control {meta['mean_gross']['control']:.4f}.",
          f"FX broker mark-up {meta['fx_markup_pa']:.2f}% p.a. (median of {meta['fx_markup_n']} G10 pairs, Study 13a swap table); ETF financing spread {ETF_FINANCING_SPREAD_PA:.1%} p.a. (ASSUMPTION; never measured). "
          "For the carry sleeve the rate differential is the carry income AND the financing and is included once.", "",
          "## Amendments (dated, after results; no constant, gate or closing rule changed)", ""]
    L += [f"- {d}: {t}" for d, t in AMENDMENTS]
    L += ["", "## Limits and assumptions", "",
          "- The XGB vol forecast is the daily analogue of `vol_forecast.py` (which needs H1 bars unavailable for ETFs): same regressor settings, HAR-style daily features, applied at SLEEVE level, not per instrument.",
          "- Study 9's 12-month vol target is replaced by the arm scale inside the combined portfolio.",
          "- Excess-over-cash basis: ETF trend Sharpe is therefore not directly comparable with the published raw-return 0.46.",
          "- ETF financing spread is an assumption; FX mark-up comes from one broker's Aug-2026 swap snapshot applied to the whole history.",
          "- Costs charge every position change including re-scaling; reversals pay two sides (stricter than trend_futures).",
          "- Study 9's published 'demeaned Sharpe' is vacuous (the Sharpe of a mean-subtracted series is zero by construction); G6 here demeans instrument returns instead.", ""]
    return "\n".join(L)


# --------------------------------------------------------------------- status for README ----------
def readme_status(repo: str = REPO) -> str:
    rp = os.path.join(repo, OUT_DIR, "results.json")
    if not os.path.exists(rp):
        return "Study 14 (combined trend + carry portfolio): gates committed, not yet run"
    r = json.load(open(rp, encoding="utf-8"))
    ev = r["eval"]
    g = ", ".join(f"{k} {_pf(b)}" for k, b in ev["gates"].items())
    head = (f"Study 14 (combined vol-forecast-sized trend + carry portfolio, `{OUT_DIR}/FINDINGS.md`): Sharpe (net) "
            f"{ev['primary']['sharpe']:.3f}, passive benchmark {ev['bench_sharpe']:.3f}, deflated Sharpe {ev['dsr']['dsr']:.3f}; {g}")
    if ev["path_closed"]:
        return head + f" -- path CLOSED ({failure_detail(ev)})"
    return head + (" -- all gates pass" if ev["all_pass"] else " -- no closing gate failed")


# --------------------------------------------------------------------- main ---------------------
def main() -> None:
    os.chdir(REPO)
    s9, tf = _lazy_imports()
    os.makedirs(_out(), exist_ok=True)

    # 0. Study 9 reproduction -- BEFORE anything else (hard assertion).
    fx_m = s9._load_fx_monthly(s9.DATA_DIR)
    rates = s9._load_rates(s9.DATA_DIR)
    common = fx_m.index.intersection(rates.index)
    fx_ret_m = np.log(fx_m).diff()
    e91 = s9.exp91_carry(fx_m.loc[common], fx_ret_m.loc[common], rates.loc[common])
    carry_reproduced = float(e91["sharpe_net"])
    assert abs(carry_reproduced - CARRY_REPRODUCE_SHARPE) <= CARRY_REPRODUCE_TOL, (
        f"Study 9 carry net Sharpe reproduced as {carry_reproduced:.4f}, expected "
        f"{CARRY_REPRODUCE_SHARPE} +/- {CARRY_REPRODUCE_TOL}; Study 14 aborted before running anything else")
    print(f"[ok] Study 9 carry reproduced: net Sharpe {carry_reproduced:.4f}")

    # 1. Inputs
    rates_al = rates.loc[common]
    carry_sig = s9._carry_signal(rates_al)
    ccys = [c for c in fx_ret_m.columns if c in carry_sig.columns]
    base_w = s9._form_weights(carry_sig[ccys])
    fx_px, etf_px = load_fx_daily(), load_etf_daily()
    master = fx_px.index.union(etf_px.index).sort_values()
    master = master[master >= pd.Timestamp("2001-01-01")]
    markup_pa, markup_n = parse_fx_markup_pa(os.path.join(REPO, "results", "broker_costs", "FINDINGS.md"))
    sleeves = build_sleeves(master, fx_px, etf_px, rates_al, carry_sig, base_w, markup_pa)

    # 2. Scales, evaluation sample, exposure matching
    scales = make_scales(sleeves, master)
    end = min(etf_px.index[-1], fx_px.index[-1], carry_sig.index[-1])
    mask = eval_mask(scales, master, end)
    assert mask.sum() > 1000, "evaluation sample too short"
    matched = match_exposure(sleeves, scales, mask)

    # 3. Portfolios
    port = {"control": run_portfolio(sleeves, matched["control"]),
            "xgb": run_portfolio(sleeves, matched["xgb"])}
    mg = {a: float(port[a]["gross_exposure"][mask].mean()) for a in port}
    assert abs(mg["xgb"] - mg["control"]) <= EXPOSURE_MATCH_TOL * max(1.0, mg["control"]), mg

    # G6 demeaned and G8 benchmark
    dm = demeaned_returns(sleeves, mask)
    dm_net = run_portfolio(sleeves, matched[PRIMARY_ARM], R_override=dm)["net"]
    bench_net = run_benchmark(etf_px, master, rates_al)

    # 4. Config Sharpes (for DSR) -- every configuration evaluated in this study
    cfg = {}
    for arm_name, label in (("xgb", "xgb"), ("control", "control")):
        cfg[f"combined_{label}"] = sharpe_d(port[arm_name]["net"][mask].values)
        for n in SLEEVES:
            cfg[f"{n}_{label}"] = sharpe_d(port[arm_name]["sleeves"][n]["net"][mask].values)
    assert set(cfg) == set(STUDY_CONFIGS), set(cfg) ^ set(STUDY_CONFIGS)

    res = {"mask": mask, "port": port, "demeaned_net": dm_net, "bench_net": bench_net, "config_sharpes": cfg}
    ev = evaluate(res)
    ro = report_only(res)
    out = {"eval": ev, "report_only": ro, "config_sharpes": cfg,
           "control_gross_sharpe": sharpe_d(port["control"]["gross"][mask].values),
           "meta": {"carry_reproduced": carry_reproduced, "k": matched["k"], "mean_gross": mg,
                    "fx_markup_pa": markup_pa, "fx_markup_n": markup_n}}
    json.dump(out, open(_out("results.json"), "w", encoding="utf-8"), indent=1,
              default=lambda o: o.item() if hasattr(o, "item") else str(o))
    with open(_out("FINDINGS.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render(out))
    daily = pd.DataFrame({"xgb_net": port["xgb"]["net"], "control_net": port["control"]["net"],
                          "benchmark_net": bench_net, "in_sample": mask}, index=master)
    daily.to_csv(_out("daily_returns.csv"))
    print(json.dumps({"gates": ev["gates"], "closing_failures": ev["closing_failures"],
                      "path_closed": ev["path_closed"]}, indent=1))
    print("Written:", _out("FINDINGS.md"))


if __name__ == "__main__":
    main()
