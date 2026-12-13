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

if __name__ == "__main__":
    raise SystemExit("study14_combined: gates committed; implementation not yet added.")
