#!/usr/bin/env python3
"""
study32_factor_etfs.py -- Study 32: do rule-based stock-selection ETFs (iShares MSCI factor ETFs) beat holding SPY, measured only on data after each ETF launched?

If professional rule-based stock picking cannot beat the index, a homemade retail bot is very unlikely to.  Pre-launch (backfilled) index history is ignored: it is in-sample by definition.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No return, Sharpe or comparison has been computed on any price data for this study.  What WAS done before this
commit: the data loader (src/study32_data.py, tests), the Tiingo metadata call for each ETF's first bar, and the raw download.  The implementation is added in a LATER commit;
tests/test_study32_factor_etfs.py fails if the constants block changes after the gates commit.  Decisions made after any result are recorded ONLY as dated AMENDMENTS
outside the constants block.  There is NO development window: the holdout is opened ONCE (a second run is refused) and the producing commit hash is recorded.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-18; reviewed and amended by the owner the same day; committed BEFORE any result)
# =============================================================================================

# ---- data and universe ----------------------------------------------------------------------------------------------------------------------
DATA_SOURCE = "Tiingo end-of-day API, adjOpen / adjClose (adjusted for splits and cash dividends); key only from TIINGO_API_KEY; raw prices git-ignored"
TICKERS = ("MTUM", "QUAL", "VLUE", "USMV", "SPY", "BIL")
CASH = "BIL"                                          # used ONLY for monthly excess returns (rf = BIL return of the same holding month); never held
BENCH = "SPY"
RULE_IDS = ("R1", "R2", "R3", "R4", "R5")
RULE_ETF = {"R1": "MTUM", "R2": "QUAL", "R3": "VLUE", "R4": "USMV"}
RULE_NAMES = {"R1": "MTUM", "R2": "QUAL", "R3": "VLUE", "R4": "USMV", "R5": "MULTI"}
MULTI_MEMBERS = ("MTUM", "QUAL", "VLUE", "USMV")      # R5 = equal-weight blend, rebalanced monthly to 25% each
# Step 0 facts (issuer pages, checked 2026-12-17; Tiingo metadata for first bars):
#   MTUM  inception 2013-04-16, first Tiingo bar 2013-04-18, MSCI USA Momentum SR Variant Index; index CHANGED 2020-11-23 from the MSCI USA Momentum Index (confirmed, iShares)
#   QUAL  inception 2013-07-16, first Tiingo bar 2013-07-18, MSCI USA Sector Neutral Quality Index; a 2015-09-01 index change is reported by ONE secondary source (UNVERIFIED)
#   VLUE  inception 2013-04-16, first Tiingo bar 2013-04-18, MSCI USA Enhanced Value Index; a 2015-09-01 index change is reported by ONE secondary source (UNVERIFIED)
#   USMV  inception 2011-10-18, first Tiingo bar 2011-10-20, MSCI USA Minimum Volatility Index; no change found
# No fund is dropped or swapped because of performance or because of an index change.

# ---- holdout ------------------------------------------------------------------------------------------------------------------------------------
# Holding month h executes at the adjOpen of the FIRST trading day of month h and ends at the adjOpen of the first trading day of month h+1:
#   r_i(h) = adjOpen_i(first trading day of h+1) / adjOpen_i(first trading day of h) - 1        (the same series for rule and benchmark)
# Holdout of an ETF = from the first full calendar month AFTER the month of its first Tiingo bar, to HOLDOUT_END.  R5 starts at the first holding month for which all four ETFs
# exist (the latest of the four starts).  The benchmark is SPY buy-and-hold over the SAME months.  The last holding month needs the open of the first trading day of 2026-12.
HOLDOUT_END = "2026-11"
EXPECTED_START = {"R1": "2013-05", "R2": "2013-08", "R3": "2013-05", "R4": "2011-11", "R5": "2013-08"}      # from the first bars above; the code derives them from the data and a test asserts equality
EXPECTED_N = {"R1": 163, "R2": 160, "R3": 163, "R4": 181, "R5": 160}

# ---- weights, trades and costs (Study 31 mechanics) -------------------------------------------------------------------------------------------------
# Each holding month has a target weight vector over the six tickers summing to 1; weights drift with the gross returns: w_drift_i = w_i (1 + r_i) / sum_j w_j (1 + r_j).
# Trades at the execution open: cost = COST_PER_SIDE * sum_i |w_target_i - w_drift_prev_i|, charged as a fraction of capital; the portfolio starts EMPTY (entry costs
# COST * sum(w_target) once); no exit cost.  Buy-and-hold ETF and SPY: ONE entry side each, then nothing.  R5 and nothing else also pays the monthly drift-rebalancing trades.
#   net_h = sum_i w_i r_i - cost_h ;  equity compounds multiplicatively from 1.0.
COST_PER_SIDE = {"BASE": 0.00436, "REALISTIC": 0.00218, "STRESS": 0.00872}
ANN = 12
# Sharpe = mean(e) / sd(e, ddof=1) * sqrt(12), e = monthly net return - BIL monthly return of the same holding month.  CAGR = equity_end^(12/N) - 1.
# Max drawdown on the compounded monthly net equity curve with start 1.0 (monthly sampling).

# ---- gates (HOLDOUT only; per rule; BASE cost; 5 rules x 4 gates = 20 tests, each registered as its own row) ---------------------------------------------
# G1 (primary) Sharpe(rule) > Sharpe(SPY).  PAIRED stationary block bootstrap (Politis-Romano, circular, mean block BOOT_MEAN_BLOCK months) of the pair of monthly net
#    returns (rule, SPY) with the SAME resampled indices, BOOT_DRAWS resamples, seed BOOT_SEED, statistic = Sharpe difference on excess-over-BIL returns.  Recentred one-sided
#    p = share of resamples with (diff* - diff_obs) >= diff_obs; the observed difference must also be > 0.  Holm step-down across the 5 rules: sort the five p-values ascending;
#    the thresholds in that order are HOLM_THRESHOLDS = (0.01, 0.0125, 0.0167, 0.025, 0.05) (= 0.05/5, 0.05/4, 0.05/3, 0.05/2, 0.05; the third is 0.05/3 = 0.016666...);
#    the k-th passes only if every earlier one passed (step-down: stop at the first failure; all later ones fail) and p_k < threshold_k and its observed difference is > 0.
# G2 CAGR(rule) >= CAGR(SPY).
# G3 The holdout is split at the date midpoint (first half = the first floor(N/2) holding months); Sharpe(rule) - Sharpe(SPY) > 0 in BOTH halves, point estimates; each half
#    starts empty and pays its own entry costs.
# G4 MaxDD(rule) <= MaxDD(SPY).
# VERDICT per rule: CONFIRMED = G1..G4 all pass;  NOT CONFIRMED = G1 passes (after Holm) and at least one of G2..G4 fails;  KILLED = G1 fails.
GATES = ("G1", "G2", "G3", "G4")
BOOT_MEAN_BLOCK = 6
BOOT_DRAWS = 10_000
BOOT_SEED = 32
HOLM_ALPHA = 0.05
HOLM_THRESHOLDS = (0.01, 0.0125, 0.05 / 3, 0.025, 0.05)
GATES_COUNTED_IN_TALLY = len(GATES) * len(RULE_IDS)    # 20, registered as 20 separate rows (rule x gate)

# ---- report-only (never gates) ------------------------------------------------------------------------------------------------------------------------
# REALISTIC and STRESS tables for rule and SPY; flag LOWER-RISK-ONLY per rule when G1 FAILS and G4 PASSES and the annualised volatility of the rule (sd of monthly net returns
# x sqrt(12), BASE) is lower than SPY's; annualised volatility; beta and alpha vs SPY from the monthly regression of the rule's excess return (over BIL) on SPY's excess return:
# t-statistics with Newey-West (HAC) standard errors (Bartlett weights, NW_LAGS = 6 lags, no small-sample correction) AND with plain OLS standard errors for comparison;
# alpha reported monthly and annualised (x 12); tracking error = annualised sd (x sqrt(12)) of the monthly (rule - SPY) net returns; information ratio = annualised mean
# (x 12) of (rule - SPY) / tracking error; worst rolling 12-month compounded net return; the share of rolling 36-month windows (overlapping, 36 consecutive holding months,
# compounded net return, windows ending at every month from the 36th) in which the rule's return exceeds SPY's; minimum detectable Sharpe difference at 80% power
# = (MDE_Z_ALPHA + MDE_Z_POWER) * SE with SE = the standard deviation of the bootstrap Sharpe differences.  Charts: equity curves vs SPY (log scale), drawdown curves.
NW_LAGS = 6
ROLLING_WINDOW = 36
MDE_Z_ALPHA = 1.6449
MDE_Z_POWER = 0.8416
OUT_DIR = "results/study32"

# ---- statements required in results/study32/NOTE.md ------------------------------------------------------------------------------------------------------
# Costs cancel for R1-R4 (one entry each, the same as SPY), so R1-R4 are PURE SELECTION TESTS; only R5 pays rebalancing costs.  Holm is valid under dependence and is conservative
# here (the five rules are highly correlated with SPY and with each other).  MTUM's index change on 2020-11-23 (confirmed, iShares).  QUAL's and VLUE's index change on 2015-09-01
# (reported by one secondary source, unverified).  USMV: none found.  No fund was dropped or swapped.  Limitations: US-domiciled ETFs (30% dividend withholding for Malaysians,
# the same for SPY); USD returns; about 11-15 years of monthly data = low power; one fund family (iShares MSCI factors) only; the four funds are survivors by construction;
# fund expense ratios are already inside the prices.


# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study32_factor_etfs.py)
# =============================================================================================
