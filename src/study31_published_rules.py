#!/usr/bin/env python3
"""
study31_published_rules.py -- Study 31: two famous published monthly timing rules (Faber 10-month SMA; Antonacci GEM) on data their authors never saw, as long-only US ETFs
or cash, monthly decisions, after the costs a Malaysian retail investor pays.  No leverage, no shorting.

Question: do R1 FABER-SPY, R2 FABER-5 and R3 GEM beat their benchmarks on post-publication data after costs?

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No signal, return or Sharpe has been computed on any data for this study.  What WAS done before this commit:
the data loader (src/study31_data.py, tests) and the raw Tiingo download to report each ticker's first date.  The implementation is added in a LATER commit;
tests/test_study31_published_rules.py fails if the constants block changes after the gates commit.  Decisions made after any result are recorded ONLY as dated
AMENDMENTS outside the constants block.  There is NO development window: the holdout is opened ONCE per rule (a second run is refused) and the producing commit hash is recorded.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-17; reviewed and resolved by the owner the same day; committed BEFORE any result)
# =============================================================================================

# ---- data -------------------------------------------------------------------------------------------------------------------------------------
DATA_SOURCE = "Tiingo end-of-day API, adjOpen / adjClose (adjusted for splits and cash dividends = total-return style; dividends gross of any withholding); key only from TIINGO_API_KEY"
TICKERS = ("SPY", "EFA", "IEF", "VNQ", "GSG", "ACWX", "AGG", "BIL")
CASH = "BIL"                                          # cash = a REAL purchase of BIL (iShares 1-3 month Treasury bills); its adjOpen return is the cash return
R2_ASSETS = ("SPY", "EFA", "IEF", "VNQ", "GSG")       # Faber's five: S&P 500, MSCI EAFE, 10-year Treasuries, NAREIT real estate, GSCI commodities
R3_US, R3_FOREIGN, R3_BOND = "SPY", "ACWX", "AGG"     # Antonacci: S&P 500, MSCI ACWI ex-US (ACWX, inception 2008-03-26), US Aggregate bonds
COMMODITY_CHOICE = "GSG (the paper's commodity index is the GSCI; DBC tracks a different index).  Limitation: GSG's index label changed over time (S&P GSCI Total Return in filings of 2017, Excess Return in 2023) and its structure changed in 2014; not tested."

# ---- rule definitions (verified against secondary sources only; primary PDFs were not reachable; NOT tuned) -----------------------------------------------
# Month-end = last trading day of a calendar month; the signal uses that day's adjClose.  An unfinished final month is never used for a signal.
# R1 FABER-SPY : hold SPY if adjClose_t(SPY) > mean(adjClose at the last 10 month-ends, INCLUDING month t) [SMA_MONTHS = 10]; else hold cash (BIL).  Tie -> cash.
#                A rule is cash until 10 month-end closes exist.
# R2 FABER-5   : R1's rule applied independently to each of the five ETFs in R2_ASSETS; target weight 20% each; a sleeve below its SMA is held in BIL.
# R3 GEM       : at each month-end compute the 12-month total return adjClose_t / adjClose_{t-12} - 1 for SPY, ACWX and BIL [GEM_LOOKBACK = 12].
#                If SPY's 12m return <= BIL's 12m return: hold AGG.  Otherwise hold whichever of SPY or ACWX has the higher 12m return (tie -> SPY).  Cash is never held.
SMA_MONTHS = 10
GEM_LOOKBACK = 12
RULE_IDS = ("R1", "R2", "R3")
RULE_NAMES = {"R1": "FABER-SPY", "R2": "FABER-5", "R3": "GEM"}

# ---- timing -------------------------------------------------------------------------------------------------------------------------------------
# Signal from the month-end close of month t; trades execute at the adjOpen of the FIRST trading day of month t+1; the holding-month return of asset i is
#   r_i = adjOpen_i(first trading day of month t+2) / adjOpen_i(first trading day of month t+1) - 1
# (open-to-open between execution days, the same series for strategy and benchmark).  A holding month is labelled by month t+1.
# Holding months: R1 and R2 from 2007-07 to 2026-11 (233 months); R3 from 2015-01 to 2026-11 (143 months).  The last holding month needs the open of the first
# trading day of 2026-12; no later bar is used.  Warm-up (first SMA / 12-month lookback) comes from data BEFORE the holdout start.  If a needed ETF (or BIL) lacks the
# warm-up or the data at the start, the rule's holdout starts at the first holding month for which every needed series exists (SMA: 10 prior month-end closes for each
# R2 ETF; GEM: 12 prior month-end closes for SPY, ACWX, BIL; BIL must have the holding month's opens); the end is unchanged.  There is NO development window.
HOLDOUT_START = {"R1": "2007-07", "R2": "2007-07", "R3": "2015-01"}
HOLDOUT_END = "2026-11"

# ---- weights, trades and costs ------------------------------------------------------------------------------------------------------------------------
# Each holding month has a target weight vector over {the ETFs, BIL} summing to 1.  Weights drift during the month with the gross asset returns:
#   w_drift_i = w_i (1 + r_i) / sum_j w_j (1 + r_j).
# Trades at the execution open: cost = COST_PER_SIDE * sum_i |w_target_i - w_drift_prev_i|, over ALL assets INCLUDING BIL, charged as a fraction of capital; the portfolio
# starts EMPTY at the holdout start, so entry costs COST * sum(w_target) once (BIL counts when the first signal is cash).  Hence SPY -> BIL = 2 sides, SPY -> AGG = 2 sides,
# an unchanged position = 0.  R2 and its benchmark rebalance back to 20% each month and pay for the drift trades.  The benchmark pays no exit cost.
#   net_m = sum_i w_i r_i - cost_m ;  equity compounds multiplicatively from 1.0.
COST_PER_SIDE = {"BASE": 0.00436, "REALISTIC": 0.00218, "STRESS": 0.00872}
#   BASE = half of the stock-hurdle 0.872% round trip (includes the FX conversion on every trade: pessimistic for USD-to-USD switches);
#   REALISTIC = half of BASE (convert once and hold USD); STRESS = 2x BASE.
BENCHMARKS = {"R1": "SPY buy-and-hold", "R2": "equal-weight SPY/EFA/IEF/VNQ/GSG rebalanced monthly to 20% each (same cost rules)", "R3": "SPY buy-and-hold"}
REPORT_ONLY_BENCHMARK = "60/40 SPY/AGG rebalanced monthly to 60/40 (same cost rules)"

# ---- statistics -----------------------------------------------------------------------------------------------------------------------------------
# ANN = 12.  Sharpe = mean(e) / sd(e, ddof=1) * sqrt(12), e = monthly net return - BIL monthly return of the same holding month (rf = BIL).  CAGR = equity_end^(12/N) - 1.
# Max drawdown on the compounded monthly net equity curve with start 1.0 (monthly sampling: intra-month drawdowns are not seen).
ANN = 12

# ---- gates (HOLDOUT only; per rule; BASE cost unless stated; 3 rules x 6 gates = 18 tests, each registered as its own row) ---------------------------------
# G1 (primary) Sharpe(rule) > Sharpe(benchmark).  PAIRED stationary block bootstrap (Politis-Romano, circular, mean block BOOT_MEAN_BLOCK months) of the pair of monthly
#    net returns (rule, benchmark) with the SAME resampled indices, BOOT_DRAWS resamples, seed BOOT_SEED, statistic = Sharpe difference on excess-over-BIL returns.
#    Recentred one-sided p = share of resamples with (diff* - diff_obs) >= diff_obs; the observed difference must also be > 0.  Holm step-down across the 3 rules at HOLM_ALPHA:
#    sort the p-values ascending; the k-th (k = 0, 1, 2) passes only if every earlier one passed and p < HOLM_ALPHA / (3 - k).
# G2 MaxDD(rule) <= G2_DD_RATIO * MaxDD(benchmark).
# G3 CAGR(rule) >= G3_CAGR_RATIO * CAGR(benchmark); if CAGR(benchmark) <= 0, require CAGR(rule) >= CAGR(benchmark).
# G4 At STRESS cost (rule and benchmark both at STRESS), Sharpe(rule) > Sharpe(benchmark), point estimate.
# G5 EXACT circular-shift null of the rule's own target-weight matrix over the N holdout months: every offset k in {NULL_MIN_OFFSET, ..., N - NULL_MIN_OFFSET}
#    (all admissible offsets, no random draws, no seed; R1/R2: 186 offsets, R3: 96), each shifted series simulated as a linear series (own drift, own entry and trade costs,
#    BASE) against the REAL returns.  Gate: Sharpe(rule) strictly above the NULL_PERCENTILE-th percentile of the null Sharpes (numpy percentile, linear interpolation).
# G6 The holdout is split at the date midpoint (first half = the first floor(N/2) holding months); Sharpe(rule) - Sharpe(benchmark) > 0 in BOTH halves, point estimates;
#    each half starts empty and pays its own entry costs.
# VERDICT per rule: CONFIRMED = G1..G6 all pass;  NOT CONFIRMED = G1 passes (after Holm) and at least one of G2..G6 fails;  KILLED = G1 fails.
GATES = ("G1", "G2", "G3", "G4", "G5", "G6")
BOOT_MEAN_BLOCK = 6
BOOT_DRAWS = 10_000
BOOT_SEED = 31
HOLM_ALPHA = 0.05
G2_DD_RATIO = 0.60
G3_CAGR_RATIO = 0.75                                   # the published claim is equity-like returns with lower risk
NULL_MIN_OFFSET = 24
NULL_PERCENTILE = 95
GATES_COUNTED_IN_TALLY = len(GATES) * len(RULE_IDS)    # 18, registered as 18 separate rows (rule x gate)

# ---- report-only (never gates) --------------------------------------------------------------------------------------------------------------------
# REALISTIC and STRESS tables for rule and benchmark; the 60/40 comparison; number of position changes (months with any trade); time in cash (share of months with BIL weight > 0);
# cost paid as % of starting capital (sum of the cost terms); worst rolling 12-month compounded net return; minimum detectable Sharpe difference at 80% power
# = (MDE_Z_ALPHA + MDE_Z_POWER) * SE with SE = the standard deviation of the bootstrap Sharpe differences; per-rule flag DRAWDOWN-REDUCTION-ONLY when G1 FAILS and G2 PASSES.
# Charts: equity curves vs benchmark (log scale), drawdown curves, G5 null histogram.
MDE_Z_ALPHA = 1.6449
MDE_Z_POWER = 0.8416
OUT_DIR = "results/study31"

# ---- limitations to state in results/study31/NOTE.md -------------------------------------------------------------------------------------------------
# (a) Rule definitions were verified against SECONDARY copies of the Faber paper (May 2006 working paper, JWM spring 2007; 10-month SMA at month-end, cash = 90-day T-bills,
#     no costs) and secondary sources for Antonacci's GEM; the primary PDFs were not reachable.  (b) Deliberate difference: next-open execution versus the paper's
#     signal-close execution.  (c) BASE charges FX conversion on every trade (pessimistic for USD-to-USD switches); REALISTIC is closer for an investor holding USD.
# (d) Dividends are gross of the 30% US withholding tax for Malaysians (affects strategy and benchmark similarly, not identically).  (e) USD returns, not MYR.
# (f) Small monthly sample: low power (the MDE is reported).  (g) GSG's index-label and structure changes.  (h) BIL's open prints are noisy at the 0.01% level.


# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study31_published_rules.py)
# =============================================================================================
