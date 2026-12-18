#!/usr/bin/env python3
"""
study34_selective_confirm.py -- Study 34: ONE pre-registered confirmation test of a selection-half finding in Study 18's XGBoost GBPUSD H1 predictions.

Origin.  A descriptive selective-prediction check (not committed, no gates) took the Study 18 out-of-sample predictions for all 27 walk-forward test windows, split them
chronologically (SELECTION = windows 0-13, test periods 2020-01-01..2023-07-01; CONFIRMATION = windows 14-26, 2023-07-01..2026-10-01) and looked at accuracy and pips among the
most confident predictions, SELECTION HALF ONLY.  Of about 60 FX (model x pair x coverage) slices, one cleared break-even by more than 2 SE: XGBoost, GBPUSD, top 1% confidence
(211 trades, accuracy 0.597 +- 0.034 vs break-even 0.510, z = +2.6; net +10.97 pips/trade).  That slice is a post-hoc pick from many; the same table showed XGBoost USDJPY at the
same coverage 3.6 SE BELOW break-even.  This study tests that single slice on the untouched confirmation half.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  What was looked at before this commit: the SELECTION half in full (accuracy, pips, break-even, trade counts for all
instruments and coverages), and for the CONFIRMATION half ONLY the number of trades per coverage slice (no outcome of any confirmation trade).  The implementation is added in a LATER
commit; tests/test_study34_selective_confirm.py fails if the constants block changes after the gates commit.  The confirmation half is opened ONCE for this slice only (a second run
is refused) and the producing commit is recorded.  Decisions made after any result are recorded ONLY as dated AMENDMENTS outside the constants block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-18; committed BEFORE any confirmation outcome was opened)
# =============================================================================================
STUDY = "Study 34"
MODEL = "xgb"                        # Study 18 XGBoost (frozen code and recipe, unchanged)
TICKER = "GBPUSD"                    # H1 samples, 4-bar holds, as in Study 18
N_SEEDS = 5

# PREDICTIONS.  The out-of-sample probabilities were regenerated with Study 18's frozen code (src/study18_cnn_raw.py, run_models, 5 seeds, all windows) by
# src/study34_gen_predictions.py and stored OUTSIDE the repo (a local pickle).  Its SHA-256 is pinned here; the runner refuses a file with a different hash.
PRED_SHA256 = "47c2236cec3e6bde3952cbaca0c60e8a459956a6ca8a8024436b2b427b91e934"

# WINDOWS.  Walk-forward windows k = 0..26 of Study 18 (3-month test windows from 2020-01-01).  Split chronologically in half.
SELECTION_WINDOWS = tuple(range(0, 14))      # 2020-01-01 .. 2023-07-01   (used ONLY to fix the threshold below)
CONFIRMATION_WINDOWS = tuple(range(14, 27))  # 2023-07-01 .. 2026-10-01   (opened ONCE)

# ENSEMBLE AND THRESHOLD.  The 5-seed ensemble probability of a sample is the MEDIAN over the five seeds of that sample's predicted P(up).  Direction = sign(p - 0.5); confidence =
# |p - 0.5|.  The trade rule is: take every confirmation-window sample with confidence >= CONF_THRESHOLD.  CONF_THRESHOLD is the 99th percentile (numpy linear interpolation) of the
# ensemble confidence over the SELECTION windows of GBPUSD XGBoost, computed from selection data only; it is a fixed number and is NOT recomputed on confirmation data.
# (The selection analysis took per-seed 99th percentiles and the median of per-seed statistics; the ensemble-median definition used here gives a single trade set and a single
# p-value, and on the selection half selects the same number of trades, 211 of 21,055.  Per-seed 99th percentiles, for reference: 0.1964 0.2038 0.1895 0.1895 0.1920.)
SELECTION_QUANTILE = 0.99
CONF_THRESHOLD = 0.18896979093551636
N_SELECTION_SAMPLES = 21055                  # GBPUSD samples in windows 0-13 (sanity check on the data loaded)
N_SELECTION_TRADES_AT_THRESHOLD = 211        # selection samples at or above CONF_THRESHOLD (sanity check)

# COSTS.  Exactly Study 18's pricing (src/study18_cnn_raw.py price_trades): Study 13a median round-trip cost 6.87 broker points for GBPUSD (spread plus the $5/lot commission that the
# 13a round-trip figure already contains), plus financing at the Study 14 lagged policy-rate differential and median G10 mark-up pro-rated by hours held.  The Fusion $4/lot
# commission is slightly lower than 13a's $5, so this is slightly conservative.  Fusion spread was never measured; spreads are 13a's, from a prop-firm evaluation account.
COST_SOURCE = "Study 18 price_trades (13a RT 6.87 points for GBPUSD + financing pro rata)"

# BREAK-EVEN ACCURACY of the traded slice: per trade, gross pips = (+1 if correct else -1) * |exit - entry| in pips; with m = mean |move| (pips) and c = mean cost
# (13a round trip + financing paid, pips) over the traded slice, break-even accuracy = 0.5 + c / (2 m).  Computed on the confirmation trades themselves (costs are known
# ex ante; m is the unsigned move, independent of the prediction's direction).
# GATE A: accuracy > break-even, ONE-SIDED p < ALPHA.  T = mean(correct) - break-even.  Block bootstrap: blocks are ISO calendar weeks (year, week) of the entry time that
# contain at least one trade (handles overlapping 4-bar holds and the clustering of high-confidence signals); weeks resampled with replacement, BOOT_DRAWS draws, BOOT_SEED;
# T* = mean(correct*) - break-even (break-even held fixed); recentred one-sided p = fraction of draws with (T* - T) >= T.  PASS if T > 0 and p < ALPHA.
# GATE B: mean NET pips per trade > 0 (point estimate; spread + commission + financing as above).
# BOTH must pass.  MIN_TRADES: fewer than MIN_TRADES confirmation trades -> NOT EVALUABLE (both gates FAIL, p = 1).
ALPHA = 0.05
BOOT_DRAWS = 10_000
BOOT_SEED = 34
BLOCK = "ISO calendar week of entry_time"
MIN_TRADES = 50
GATES = ("A", "B")
GATES_COUNTED_IN_TALLY = 2
# VERDICT: CONFIRMED if A and B both pass; NOT EVALUABLE if trades < MIN_TRADES; KILLED if A fails; NOT CONFIRMED if A passes and B fails.
# REPORT-ONLY (no gate): trades, weeks (blocks), accuracy with naive and bootstrap SE, break-even, mean gross and net pips, net-pips bootstrap SE, the same statistics on the
# selection half with the same fixed threshold, accuracy among all confirmation trades (100% coverage) for context.
# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study34_selective_confirm.py)
# =============================================================================================
