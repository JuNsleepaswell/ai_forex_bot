#!/usr/bin/env python3
"""
dji30_robustness.py -- POST-HOC robustness study of the DJI30 directional result.

LABEL: POST-HOC.  Triggered by Exp 2b (execution_study.py), in which DJI30 was the only
ticker whose Sharpe-0.4 cost break-even (134.4 pips RT) exceeded its Study 13a measured
cost (100 pips RT).  That finding came out of an extended grid and an extended ticker
list chosen after seeing earlier results, so it is a selected result; this study asks
whether it survives scrutiny BEFORE any live run.

STATUS OF THIS FILE AT FIRST COMMIT (2026-12-14): constants and gates only.  No check
has been computed.  The implementation is added in a LATER commit; git history is the
evidence that the gates preceded the results.  Never edit a constant below after results
exist -- add a dated, labelled amendment instead.
"""

# ===========================================================================
# PRE-COMMITTED CONSTANTS AND GATES -- written 2026-12-14, before any result
# ===========================================================================

TICKER = "DJI30"

# Cost at which every "net Sharpe" below is evaluated unless a check says otherwise.
# Study 13a measured session-weighted median round trip, spread only, zero commission
# (study13b.INSTR_COSTS).  1 pip = 0.01 index points for these instruments, so pts == pips.
MEASURED_COST_PIPS = {"DJI30": 100.0, "NDX100": 160.0,
                      # US500 has no own row in Study 13a; the broker's S&P 500 cash CFD is
                      # symbol SPX500 there (RT median 130.00 pts, results/broker_costs/
                      # FINDINGS.md).  ASSUMPTION: US500 (dataset) == SPX500 (broker).
                      "US500": 130.0}

# Every net Sharpe used by a gate is the MEDIAN ACROSS THE 30 SEEDS of the per-seed Sharpe
# (the Exp 2b convention), never the Sharpe of the median-probability ensemble.
SHARPE_AGGREGATE = "median_over_seeds_of_per_seed_sharpe"

# --- Check 1: sibling consistency (REPORT ONLY, no gate) ----------------------------
SIBLINGS = ["US500", "NDX100"]       # NDX100 is re-reported; DJI30 is the subject
# FINDINGS must state whether DJI30 is "isolated" among US indices: it is isolated iff
# NEITHER sibling has median net Sharpe at its own measured cost > SIBLING_SHARPE_REF.
SIBLING_SHARPE_REF = 0.0
# US500 is reported on its full OOS and on the DJI30-matched OOS window (DJI30 data start
# 2019-01-02; US500 history is longer), because the windows differ.

# --- Check 2: sub-period stability (GATE G2) ----------------------------------------
N_SUBPERIODS = 3                     # equal OOS bar-count thirds, as Exp 4
G2_MIN_POSITIVE_SUBPERIODS = 2       # PASS iff >= 2 of 3 sub-periods have net Sharpe > 0
G2_SHARPE_MIN = 0.0                  # strictly greater than
# Per-calendar-year net Sharpe is REPORTED (partial years flagged) but is not gated.

# --- Check 3: cost at signal time (GATE G3) -----------------------------------------
# Study 13a tick history covers ONLY 2026-08-11..2026-08-27, after the OOS window ends
# (2026-03-03), so no OOS signal timestamp has a tick.  Signal-time cost is therefore
# estimated by HOUR-OF-DAY MATCHING in broker-server time: for every OOS entry-signal
# timestamp take its server hour-of-day h; the signal-time spread distribution is the
# mixture over h (weights = share of OOS entry signals at h) of the spreads of ticks in
# the first TICK_WINDOW_S seconds after each hour in the tick history.  This is a PROXY
# for the true distribution and is labelled as such in FINDINGS.
TICK_WINDOW_S = 60
G3_PERCENTILES = (50, 90)
G3_SHARPE_MIN_P50 = 0.4              # PASS needs net Sharpe  > 0.4 at the p50 cost
G3_SHARPE_MIN_P90 = 0.0              # AND net Sharpe        > 0   at the p90 cost
# Round-trip cost at signal time := spread at signal time (one spread per round trip,
# i.e. half per side), the same convention as the measured 100-pip session median.

# --- Check 4: financing (GATE G4) ---------------------------------------------------
G4_SHARPE_MIN = 0.4                  # PASS iff net Sharpe > 0.4 after swap, at MEASURED cost
# Swap is read from mt5.symbol_info (swap_long, swap_short, swap_mode, swap_rollover3days).
# If MT5 is unreachable, the Study 13a recorded values are used and the source is labelled.
EXPECTED_SWAP_MODE = 5               # SYMBOL_SWAP_MODE_INTEREST_CURRENT: annual % of price
SWAP_YEAR_DAYS = 360                 # MT5 documents a 360-day year for mode 5
# A rollover is the server midnight ending a Mon..Fri day.  A position is charged once per
# rollover it is held across; weight 3 on the day == swap_rollover3days.  Sat/Sun midnights
# are not rollovers.  Negative swap value = debit.
SWAP_CHARGED_WEEKDAYS = (0, 1, 2, 3, 4)   # weekday of the day that ENDS at the midnight

# --- Check 5: timing skill (GATE G5) ------------------------------------------------
G5_N_PERM = 500
G5_PERCENTILE = 95                   # PASS iff observed > this percentile of the null
G5_SEED = 20261214
# Null: circular shift of each seed's signal series by an offset drawn uniformly from
# [G5_MIN_SHIFT_BARS, n - G5_MIN_SHIFT_BARS]; the same offset is used for all seeds of a
# permutation, and the null statistic is the median-over-seeds net Sharpe, matching the
# observed statistic.  Preserves trade count, hold-length distribution and direction mix.
G5_MIN_SHIFT_BARS = 24 * 21
# Always-long benchmark is reported (same cost model), not gated.

# --- Check 6: deflated Sharpe ratio (REPORT ONLY) -----------------------------------
# Bailey & Lopez de Prado (2014).  N trials = every ticker the directional signal has been
# run on: the 15 Exp 1-5 tickers + NDX100 + DJI30.  Trial Sharpes are per-seed-median net
# Sharpe at each ticker's measured cost where one exists (EURUSD 0.6, USDJPY 0.929 pip,
# NDX100 160, DJI30 100, US500 130) and at 0.6 pip RT otherwise.  Skew/kurtosis are those
# of DJI30's net returns for the seed whose Sharpe is the median.
DSR_N_TRIALS = 17
FX_DEFAULT_COST_PIPS = 0.6

# --- Check 7: session gaps (REPORT ONLY) --------------------------------------------
# A bar "crosses a gap" iff the next OOS bar is more than GAP_CROSS_H hours later (daily
# index close, weekend, holiday).  Reported: gap-crossing bars, their share of gross and
# net P&L, and net Sharpe with those bars' returns set to zero.
GAP_CROSS_H = 1.5
FEATURE_GAP_MASK_H = 100.0           # study13b.GAP_THRESH for indices (data outages only)

# --- Verdict rules ------------------------------------------------------------------
GATES_THAT_CLOSE_H1 = ("G2", "G3", "G5")   # FAIL on any => H1 path closed on ALL instruments,
                                           # README updated, live study NOT run
OVERALL_PASS_REQUIRES = ("G2", "G3", "G4", "G5")
NEAR_MISS_FRAC = 0.10                # symmetric marginal annotation, as _marginal_str
OUT_DIR = "results/dji30_robustness"


if __name__ == "__main__":
    raise SystemExit("dji30_robustness: gates committed; implementation not yet added.")
