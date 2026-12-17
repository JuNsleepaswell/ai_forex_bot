#!/usr/bin/env python3
"""
study30_crypto_trend.py -- Study 30: long-or-flat trend following on BTC and ETH spot, after Malaysian-exchange costs, judged on a holdout the rules never saw.

Question: does a simple long-or-flat trend filter on BTCUSDT and ETHUSDT beat buy-and-hold after the costs a Malaysian retail trader pays on an SC-licensed spot
exchange?  No shorting, no leverage, no perpetuals (not available there).  Prices are USDT; Malaysian exchanges quote MYR.  Strategy and benchmark share the same
currency, so the comparison is like for like; the MYR/USD exposure is a stated limitation, not tested.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No strategy return, signal or Sharpe has been computed on any data.  What WAS done before this commit:
the data loader (src/study30_data.py, tests, a 3-file download check of checksum and timestamp units).  The implementation is added in a LATER commit;
tests/test_study30_crypto_trend.py fails if the constants block changes after the gates commit.  Decisions made after any result are recorded ONLY as dated
AMENDMENTS outside the constants block.  The DEV run is a pipeline check only; the HOLDOUT is opened ONCE and the commit hash that produced it is recorded.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-17; reviewed and amended by the owner the same day; committed BEFORE any result)
# =============================================================================================

# ---- data -------------------------------------------------------------------------------------------------------------------------------------
ASSETS = ("BTCUSDT", "ETHUSDT")
DATA_SOURCE = "data.binance.vision spot daily klines 1d (monthly zips), sha256 .CHECKSUM verified; no other source"
FIRST_MONTH = "2017-08"                      # BTC and ETH both start 2017-08-17
DATA_END = "2026-11-30"                      # last bar used; the last RETURN day is DATA_END - 1 day (a return needs the next open)
DEV = ("2017-08-17", "2021-12-31")           # DEV  = return days up to and including 2021-12-31
HOLDOUT = ("2022-01-01", "2026-11-30")       # HOLDOUT = return days 2022-01-01 .. 2026-11-29 (the 2026-11-30 open ends the last return)
ANN_DAYS = 365                               # 24/7 market; Sharpe = mean / sd(ddof=1) * sqrt(365); risk-free = 0; cash earns 0%
MAX_GAP_DAYS_HOLDOUT = 3                     # a run of MORE than 3 missing days inside the holdout is a hard failure (loader); gaps are logged, never filled

# ---- timing and returns -----------------------------------------------------------------------------------------------------------------------
# A signal is formed at the CLOSE of day t (information through close_t only) and executed at the OPEN of day t+1.  Call d = t+1 the "return day":
#   r_d = open[d+1] / open[d] - 1                                  (open-to-open; the benchmark uses the same r_d)
#   pos_d = the position decided at close[d-1]                      (a number in [0, 1]; pos before the first return day = 0, i.e. cash)
#   net_d = pos_d * r_d - COST * |pos_d - pos_{d-1}|                (cost charged on traded notional, as a fraction of capital, at open[d])
#   equity compounds multiplicatively from 1.0; cash earns 0%.
# Indicators use the FULL history (DEV is the warm-up for HOLDOUT); a rule is flat until its lookback is available.  At the start of an evaluation window both the
# ensemble and the benchmark start in cash and pay COST * (initial position) once: benchmark 1.0, ensemble its signal-implied fraction.  The benchmark pays no exit cost.

# ---- rules (NO selection: primary strategy = the equal-weight ensemble of all six) -----------------------------------------------------------------
RULES = (("SMA", 20), ("SMA", 50), ("SMA", 100), ("TSMOM", 20), ("TSMOM", 50), ("TSMOM", 100))
#   SMA(L):   long if close_t > mean(close[t-L+1 .. t])
#   TSMOM(L): long if close_t / close_{t-L} - 1 > 0
#   ENSEMBLE: position = (number of the six rules long) / 6  in {0, 1/6, ..., 1}; costs on every change in position size.
N_RULES = len(RULES)

# ---- costs: all-in per side on traded notional (fee + spread + slippage are NOT modelled separately; no tax; no funding) ------------------------
COST_PER_SIDE = {"BASE": 0.0050, "CHEAP": 0.0020, "STRESS": 0.0100}
#   BASE = Luno MY exchange taker, upper retail tier (owner-verified range 0.25-0.50%);  CHEAP = Hata-level taker (owner-verified 0.1-0.4%);  STRESS = 2x BASE.
BENCHMARK = "buy-and-hold of the same asset: one entry cost at the start of the window, no exit cost"

# ---- gates (HOLDOUT only; per asset; 2 assets x 6 gates = 12 tests, each registered as its own row) ---------------------------------------------------
# G1 (primary) Sharpe(ensemble, BASE) > Sharpe(buy-and-hold).  Test: PAIRED stationary block bootstrap (Politis-Romano, circular, mean block length BOOT_MEAN_BLOCK
#    days) of the pair (ensemble net_d, benchmark net_d) with the SAME resampled indices, BOOT_DRAWS resamples, seed BOOT_SEED, statistic = Sharpe difference.
#    Recentred one-sided p-value: p = share of resamples with (diff* - diff_obs) >= diff_obs, where diff_obs is the observed Sharpe difference.
#    Holm step-down across the 2 assets at HOLM_ALPHA: sort the two p-values ascending; if the smaller is >= HOLM_ALPHA / 2 BOTH fail; otherwise the smaller passes and
#    the larger passes iff it is < HOLM_ALPHA.  An asset also needs diff_obs > 0 to pass G1.
# G2 Max drawdown of the ensemble <= G2_DD_RATIO * max drawdown of buy-and-hold (drawdowns as positive magnitudes on the compounded equity curve, start = 1.0).
# G3 CAGR(ensemble) >= G3_CAGR_RATIO * CAGR(buy-and-hold); if CAGR(buy-and-hold) <= 0, require CAGR(ensemble) >= CAGR(buy-and-hold).  CAGR = equity_end^(365/N) - 1.
# G4 At STRESS cost (ensemble per-change cost and benchmark entry cost both at STRESS): Sharpe(ensemble) > Sharpe(buy-and-hold), point estimate.
# G5 EXACT circular-shift permutation null.  The ensemble's position series over the N holdout return days is circularly shifted by every admissible offset
#    k in {NULL_MIN_OFFSET, ..., N - NULL_MIN_OFFSET} (at least NULL_MIN_OFFSET days from zero in BOTH directions); each shifted series is evaluated as a linear series
#    (cost on its own changes, entry cost on its first position, BASE cost) against the REAL holdout returns.  This keeps the exposure fraction and the size distribution
#    exactly and the number of position changes up to the wrap point.  ALL admissible offsets are used (no random draws, no seed).  Gate: Sharpe(ensemble, BASE) is
#    strictly above the NULL_PERCENTILE-th percentile of the null Sharpes (numpy percentile, linear interpolation).
# G6 The holdout return days are split into two halves at the date midpoint (first half = the first floor(N/2) days); the Sharpe difference
#    (ensemble BASE minus buy-and-hold) is > 0 in BOTH halves, point estimates; each half starts in cash and pays its own entry costs.
# VERDICT per asset: CONFIRMED = G1..G6 all pass;  NOT CONFIRMED = G1 passes (after Holm) but at least one of G2..G6 fails;  KILLED = G1 fails.
GATES = ("G1", "G2", "G3", "G4", "G5", "G6")
BOOT_MEAN_BLOCK = 20
BOOT_DRAWS = 10_000
BOOT_SEED = 30
HOLM_ALPHA = 0.05
G2_DD_RATIO = 0.60
G3_CAGR_RATIO = 0.50
NULL_MIN_OFFSET = 180
NULL_PERCENTILE = 95
GATES_COUNTED_IN_TALLY = len(GATES) * len(ASSETS)      # 12, registered as 12 separate rows (asset x gate)

# ---- report-only (never gates) ----------------------------------------------------------------------------------------------------------------------
# Per asset at BASE, CHEAP and STRESS: CAGR, Sharpe, Sortino (downside deviation = sqrt(mean(min(net,0)^2)) * sqrt(365)), max drawdown, time in market (share of days
# with position > 0), number of position changes, total cost paid as % of starting capital (sum of cost terms), final equity.  Each of the six rules individually
# (descriptive, NOT a selection, labelled as such).  The DEV tables (pipeline check).  Minimum detectable Sharpe difference at 80% power for the holdout length:
# (z_0.95 + z_0.80) * SE, with SE = the standard deviation of the bootstrap Sharpe differences, annualised as above (z_0.95 = 1.6449, z_0.80 = 0.8416).
# DRAWDOWN-REDUCTION-ONLY flag per asset (report-only, never a gate): set when G1 FAILS and G2 PASSES, i.e. the filter cut the drawdown without beating buy-and-hold's Sharpe.
# Charts: equity curves vs buy-and-hold (log scale), drawdown curves, permutation histogram.
MDE_Z_ALPHA = 1.6449
MDE_Z_POWER = 0.8416
OUT_DIR = "results/study30"


# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study30_crypto_trend.py)
# =============================================================================================
