#!/usr/bin/env python3
"""
study18_cnn_raw.py -- Study 18: a small 1D CNN on RAW price sequences (no indicators).  ONE SCREEN.

Hypothesis, stated before any result: a model that learns directly from raw OHLC sequences finds a
pattern larger than the XGBoost-on-features edge (~0.18 pip per bar), large enough to cover the measured
cost.  Pre-committed: one architecture, one training recipe, one target, one trading rule, walk-forward,
5 seeds, median across seeds.  Nothing here is tuned after results.

STATUS OF THIS FILE AT FIRST COMMIT: constants, gates and the closing rule ONLY.  No model has been
trained and no result computed.  The implementation is added in a LATER commit; git history is the
evidence that the gates preceded the results, and tests/test_study18_cnn_raw.py fails if the constants
block changes after the gates commit.  Decisions made after results are recorded ONLY as dated
AMENDMENTS outside the constants block.  If S1 or S4 fails the idea is KILLED; if all four pass nothing
further is built until the owner decides on a full study.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-15; committed BEFORE any result is computed)
# =============================================================================================

# ---- data -------------------------------------------------------------------------------------
# Same instruments and data as Study 17: H1, H4 and D1 CSVs pulled read-only from the MetaQuotes-Demo
# server on a second device into data/study17_demo/ (git-ignored; directory overridable with the
# AI_FOREX_DATA_DIR environment variable).  Prices, history depth and server UTC offset may differ from
# the Study 13a broker; costs remain the Study 13a measured values.  The last row of each file is the bar
# still forming at fetch time and is dropped (Study 17 amendment, reused via study17_candlestick.load_bars).
INSTRUMENTS = ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "NZDUSD", "XAUUSD")
N_INSTRUMENTS = 7
DATA_SOURCE = "MetaQuotes-Demo (second device), data/study17_demo/"
BAR_SECONDS = 3600
H4_BAR_SECONDS = 4 * 3600
D1_BAR_SECONDS = 86400

# ---- input (RAW OHLC only; no indicator of any kind) ------------------------------------------
# A sample is the signal bar t (the last COMPLETED H1 bar).  The decision time is T = open of bar t+1
# = close of bar t (the entry timestamp).  Inputs, all from information completed at or before T:
#   H1 branch: the last H1_BARS H1 bars ending at bar t (Open, High, Low, Close).
#   H4 branch: the last H4_BARS COMPLETED H4 bars (H4 bar open + 4h <= T).
#   D1 branch: the last D1_BARS COMPLETED D1 bars (D1 bar date + 24h <= T; the Study 17 completion rule;
#              the D1 bar containing T is never used).
# Every price (O, H, L, C of every bar) is expressed as log(price / C_t) where C_t is the close of bar t,
# then divided by SIGMA = the sample standard deviation (ddof=1) of the H1_BARS H1 log returns
# log(C_i / C_{i-1}) for i = t-H1_BARS+1 .. t  (scaling only; no other transformation, no clipping).
# Samples with SIGMA <= 0 or non-finite are dropped.  An input window is valid only if no gap between
# consecutive H1 bars among bars t-H1_BARS .. t exceeds MAX_INPUT_GAP_H hours (weekends and holidays are
# at most about 79 h; longer gaps are data holes).
H1_BARS = 48
H4_BARS = 20
D1_BARS = 20
N_CHANNELS = 4
MAX_INPUT_GAP_H = 100.0

# ---- target and trading rule ------------------------------------------------------------------
# Target: y = 1 if close(t+HOLD_BARS) / open(t+1) - 1 > 0 else 0, i.e. the sign of the 4-bar H1 return from
# the ENTRY (next-bar open) to the EXIT (close of bar t+4).  A sample exists only if bars t .. t+HOLD_BARS
# are consecutive H1 bars (exactly BAR_SECONDS apart); otherwise it is neither trained on nor traded.
# Trade (when p = model P(y=1) is OUTSIDE [P_FLAT_LOW, P_FLAT_HIGH]; the bounds themselves are flat):
#   p > P_FLAT_HIGH -> LONG ; p < P_FLAT_LOW -> SHORT ; entry at the open of bar t+1, exit at the close of
#   bar t+HOLD_BARS.  No stop, no target.  Signals on successive bars are independent trades and STACK (no
#   netting); costs are charged per trade.  Same convention as Study 17.
HOLD_BARS = 4
P_FLAT_LOW = 0.45
P_FLAT_HIGH = 0.55

# ---- model (fixed; small; CPU only) -----------------------------------------------------------
# Three identical-shaped branches (one per timeframe), each:
#   Conv1d(4 -> 16, kernel 3, padding 1), ReLU, Conv1d(16 -> 16, kernel 3, padding 1), ReLU,
#   then three read-outs over time concatenated (48 features): global average pool, global max pool, and the
#   features at the LAST time step (the most recent bar; without it the network is translation-invariant and
#   cannot tell the latest bars from old ones -- design revision, see DESIGN REVISION below).
# The three 48-vectors are concatenated (144) -> Dropout(0.3) -> Linear(144, 32) -> ReLU -> Linear(32, 1)
# -> logit; p = sigmoid(logit).  PyTorch default initialisation.  float32.  CPU only.
CONV_CHANNELS = 16
CONV_KERNEL = 3
HEAD_HIDDEN = 32
DROPOUT = 0.3
EXPECTED_N_PARAMS = 7649          # 3*(4*16*3+16 + 16*16*3+16) + (144*32+32) + (32*1+1)

# DESIGN REVISION (2026-12-15, made BEFORE the implementation was committed, before any model was trained on
# market data and before any result was computed): the first constants commit (ebdfc82) specified only global average + max pooling
# (6113 parameters).  A learnability check on a synthetic pattern in the last two bars showed that such a network
# cannot locate WHERE in the window a pattern is, which is unsuitable for a next-4-bar target.  The last-step
# read-out above was added; nothing else changed (gates, windows, recipe, costs are as first committed).

# ---- training recipe (fixed) -------------------------------------------------------------------
# Loss: binary cross-entropy with logits.  Optimiser: Adam, learning rate 1e-3, weight decay 1e-4.
# Batch size 256, shuffled each epoch.  Maximum 20 epochs.  Early stopping: the LAST VAL_FRAC of the
# training window's samples (in time order) is the validation set, separated from the fitting samples by a
# PURGE_BARS-sample gap; stop when validation loss has not improved for PATIENCE consecutive epochs and
# restore the best-validation-loss weights.  Seed s (0..N_SEEDS-1) sets torch's RNG (init, dropout, shuffle).
MAX_EPOCHS = 20
BATCH_SIZE = 256
LEARNING_RATE = 1e-3
WEIGHT_DECAY = 1e-4
VAL_FRAC = 0.15
PATIENCE = 3
N_SEEDS = 5
SEEDS = (0, 1, 2, 3, 4)

# ---- walk-forward (per instrument) -------------------------------------------------------------
# Windows are calendar-based and anchored at WF_ANCHOR: window k trains on signals with time in
# [anchor + 3k months, anchor + 3k + 24 months), tests on [anchor + 3k + 24 months, + 3 months), k = 0, 1, ...
# while the test window ends on or before the last available bar (only complete 3-month test windows).
# Purge: the last PURGE_BARS training samples before the test window are dropped (their 4-bar targets
# overlap the test period).  A window is skipped if the fitting set has fewer than MIN_TRAIN_SAMPLES samples
# or either class is missing.  One model per (instrument, window, seed).
WF_ANCHOR = "2018-01-01"
TRAIN_MONTHS = 24
TEST_MONTHS = 3
STEP_MONTHS = 3
PURGE_BARS = 24
MIN_TRAIN_SAMPLES = 4000

# ---- sizing, costs and financing (identical to Study 17) ---------------------------------------
# Size (fraction of NAV) = min(RISK_PER_POSITION / vol, MAX_POSITION), vol = annualised stdev of the last
# VOL_WINDOW completed D1 daily returns at T.  Costs: Study 13a median round-trip cost in broker points
# charged in full per trade; financing pro-rated by the 4 h held at the Study 14 lagged policy-rate
# differential and median G10 mark-up (XAUUSD carry term 0).  P&L is assigned to the exit bar's completion
# date (Saturday/Sunday rolled back to Friday); the daily series covers every weekday of the out-of-sample span.
VOL_WINDOW = 21
RISK_TOTAL = 0.10
RISK_PER_POSITION = RISK_TOTAL / N_INSTRUMENTS
MAX_POSITION = 3.0
ANN_DAYS = 252
RT_COST_POINTS = {"EURUSD": 6.00, "GBPUSD": 6.87, "USDJPY": 9.29, "AUDUSD": 6.72,
                  "USDCAD": 10.66, "NZDUSD": 6.85, "XAUUSD": 519.28}
POINT_SIZE = {"EURUSD": 1e-5, "GBPUSD": 1e-5, "USDJPY": 1e-3, "AUDUSD": 1e-5,
              "USDCAD": 1e-5, "NZDUSD": 1e-5, "XAUUSD": 1e-2}
PIP_POINTS = 10                   # 1 pip = 10 broker points (XAUUSD pip = 0.10 USD)

# ---- SCREEN GATES -----------------------------------------------------------------------------
# Every seed is an independent model with its own trades.  A statistic is computed PER SEED and the gate uses
# the MEDIAN over the N_SEEDS seeds ("5 seeds per window; report the median").  Evaluated on the
# out-of-sample (test-window) span only.
#   S1: average gross edge per trade (mean of direction * (exit - entry) in pips) EXCEEDS the measured cost per
#       trade (RT_COST_POINTS / PIP_POINTS pips) on at least GATE_S1_MIN_INSTRUMENTS of N_INSTRUMENTS.  An
#       instrument with fewer than GATE_S1_MIN_TRADES trades (median over seeds) fails.
#   S2: fleet net Sharpe (all instruments, trade P&L summed per day, sqrt(ANN_DAYS)) > GATE_S2_NET_SHARPE.
#   S3: net Sharpe > 0 in at least GATE_S3_MIN_POSITIVE_SUBPERIODS of N_SUBPERIODS equal thirds (by calendar
#       month) of the out-of-sample span; sub-period Sharpes are per seed, then the median over seeds.
#   S4: the median-over-seeds fleet GROSS Sharpe exceeds the GATE_S4_PERCENTILE-th percentile of PERM_RUNS
#       random-entry null fleet gross Sharpes.  Null run k replicates seed (k mod N_SEEDS)'s per-instrument
#       number of long and of short trades (same trade count and direction mix), same hold and sizing, with
#       entry bars drawn uniformly at random, without replacement, among that instrument's out-of-sample
#       samples (a valid sample = inputs valid, trade run of HOLD_BARS+1 consecutive bars, size defined).
GATE_S1_MIN_INSTRUMENTS = 3
GATE_S1_MIN_TRADES = 30
GATE_S2_NET_SHARPE = 0.2
GATE_S3_MIN_POSITIVE_SUBPERIODS = 2
N_SUBPERIODS = 3
GATE_S4_PERCENTILE = 95
PERM_RUNS = 500
PERM_SEED = 18
GATES = ("S1", "S2", "S3", "S4")
GATES_THAT_KILL = ("S1", "S4")    # CLOSING RULE: if S1 or S4 fails the idea is KILLED; record and stop
NEAR_MISS_FRAC = 0.10
GATES_COUNTED_IN_TALLY = len(GATES)

# ---- report-only (never gates) -----------------------------------------------------------------
# (a) CNN vs XGBoost gross edge per trade (pips) per instrument.  Baseline = the repo's XGBoost features model
#     (execution_study.py: XGBClassifier n_estimators=100, max_depth=4, learning_rate=0.05, subsample=0.8,
#     colsample_bytree=0.8; features = the candidate feature set of 02_multiframe_feature_engineering.process_h1
#     resolved as in execution_study._resolve_features, with its post-gap masking) on the SAME windows, the SAME
#     target, the SAME trading rule (P_FLAT bounds), N_SEEDS seeds.
# (b) out-of-sample accuracy vs 50% with a 95% Wilson confidence interval (pooled over all test samples;
#     overlapping 4-bar targets make the interval optimistic), per instrument and overall, CNN and XGBoost.
# (c) train vs test accuracy per window (to show overfitting).

# =============================================================================================
