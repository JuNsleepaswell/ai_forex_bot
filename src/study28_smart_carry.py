#!/usr/bin/env python3
"""
study28_smart_carry.py -- Study 28: "smart carry" (after Rapach et al.): elastic net and a small gradient-boosted model predict next-month G10-vs-USD currency excess
returns from fixed, month-end-known predictors; long the 3 highest predicted, short the 3 lowest, vol-targeted; against plain carry (Study 9 rules) on the SAME data.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No model has been fitted and no portfolio return has been computed.  What WAS looked at before this commit
is data availability (FRED series start/end dates; the committed index files' first/last dates) -- never a return, a signal or a Sharpe ratio -- and one attempt to reach
ALFRED, which failed (connection closed / timed out) and is therefore RE-TRIED by the implementation under the rule below.  The implementation is added in a LATER
commit; tests/test_study28_smart_carry.py fails if the constants block changes after the gates commit.  Decisions made after results are recorded ONLY as dated
AMENDMENTS outside the constants block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-17; committed BEFORE any model or portfolio result)
# =============================================================================================

# ---- universe, calendar, data -----------------------------------------------------------------------------------------------
# G10 vs USD as in Study 9: 9 currencies.  Monthly, month-end labels.  A "row t" is the portfolio month t: its predictors are known at the END of month t-1 (after the
# lags below) and its target is the total return earned over month t.
CURRENCIES = ("EUR", "GBP", "AUD", "NZD", "JPY", "CHF", "CAD", "NOK", "SEK")
DATA_START = "1990-01"                      # first month of FX data wanted
SAMPLE_END = "last complete calendar month at the data pull (2026-11 if pulled in 2026-12); written to results/study28/results.json"
TRAIN_START_ROW = "1991-01"                 # first row used for model training (earlier rows lack 12 months of history)
OOS_START = "2000-01"                       # first out-of-sample row; ALL portfolios (models, benchmarks, nulls) are formed and vol-scaled from this row
RAW_DIR = "results/study28/raw"             # every download is saved here and committed; a re-run reads these files and does NOT refetch (unless --refresh)
OUT_DIR = "results/study28"

# FX: FRED H.10 noon buying rates, daily; month-end = last non-missing daily value of the month.  (+1) = series is USD per unit of X; (-1) = units of X per USD (inverted).
# Log spot return of X vs USD in month t = log(P_t / P_{t-1}) with P in USD per X.  EUR: DEXUSEU starts 1999-01-04 (no pre-euro series is used, no synthetic DM/EUR),
# so EUR enters the universe in 1999 and the universe is 8 currencies before.  This is a DIFFERENT price source from Study 9 (yfinance closes); the agreement with Study 9
# is a report-only item below.
FX_SERIES = {"EUR": ("DEXUSEU", +1), "GBP": ("DEXUSUK", +1), "AUD": ("DEXUSAL", +1), "NZD": ("DEXUSNZ", +1), "JPY": ("DEXJPUS", -1),
             "CHF": ("DEXSZUS", -1), "CAD": ("DEXCAUS", -1), "NOK": ("DEXNOUS", -1), "SEK": ("DEXSDUS", -1)}
# Rates: Study 9's sources EXCEPT SEK (IRSTCI01SEM156N is stale on FRED, last observation 2020-10; replaced by the OECD 3-month interbank series IR3TIB01SEM156N).
# Monthly, labelled at month end (resample "ME" last, as Study 9).  NO forward-filling anywhere (Study 9 forward-filled up to 3 months; this study does not).
RATE_SERIES = {"USD": "FEDFUNDS", "EUR": "ECBDFR", "GBP": "IRSTCI01GBM156N", "JPY": "IRSTCI01JPM156N", "AUD": "IRSTCI01AUM156N", "NZD": "IRSTCI01NZM156N",
               "CAD": "IRSTCI01CAM156N", "CHF": "IRSTCI01CHM156N", "NOK": "IRSTCI01NOM156N", "SEK": "IR3TIB01SEM156N"}
VIX_SERIES = "VIXCLS"                       # daily, from 1990
UST10_SERIES = "DGS10"                      # daily
UST3M_SERIES = "DGS3MO"                     # daily, from 1981-09
COMMODITY_SERIES = "PALLFNFINDEXM"          # IMF global price index of all commodities, monthly, from 1992
EQUITY_FILES = {"US": "results/study24/gspc_daily.csv", "DE": "results/study25/DAX_daily.csv", "UK": "results/study25/FTSE100_daily.csv", "JP": "results/study25/NIKKEI225_daily.csv"}
REER_SOURCE = "src/fx_value.py (Study 11): BIS narrow REER, signal = -(log REER - 60-month rolling mean), published-lag applied as below; fetched live from BIS and saved to RAW_DIR"

# ---- universe membership rules (pre-registered) -----------------------------------------------------------------------------
# A currency is IN the universe in row t only if its FX price for months t-1 and t exists AND the rate observations it needs (its own and USD's, at the label t - RATE_SHIFT)
# exist.  Missing is missing: no forward-fill, no zero-carry substitute.  A currency whose rate or FX series ENDS is dropped from the first month in which the observation
# is missing.  The NZD rule is stated in observation months: IRSTCI01NZM156N ends 2024-12, so its first missing observation is 2025-01 and NZD is dropped from the first row
# that would use the 2025-01 observation (row 2025-01 + RATE_SHIFT months; row 2025-02 when RATE_SHIFT = 1).  The implementation prints each currency's first and last
# row in the universe so this is checkable.  Same rule for any other series.
# Minimum universe: a row needs at least MIN_UNIVERSE currencies with COMPLETE predictors (all six currency-specific predictors AND all five global predictors present,
# after the lags below); otherwise NO position is held that row (weights zero, turnover cost still charged on the unwind).  Long/short count stays N_LONG / N_SHORT; the
# number of rows with fewer than N_LONG + N_SHORT + 3 = 9 currencies is RECORDED (OOS window and whole sample), as is the number of flat rows.
# Plain carry needs only its carry signal and return (it has no other predictors); it uses the same MIN_UNIVERSE.
MIN_UNIVERSE = 6
N_LONG = 3
N_SHORT = 3
FULL_UNIVERSE = 9

# ---- predictors (FIXED list; every one is known at the end of month t-1 AFTER the stated shift) ------------------------------------------
# SHIFT = months between a month's value and the row that may use it: row t uses the observation labelled (t - SHIFT).  SHIFT 1 = "known at the end of month t-1".
# Daily series use the last value of month t-1 (SHIFT 1, no extra publication lag: same-day or next-day releases).  Monthly series are labelled by their month, and are NOT
# available until after that month ends, so the lag is stated per series:
#   rates (FEDFUNDS, ECBDFR, OECD 3-month rates): RATE_SHIFT = 1 (Study 9's inherited assumption: the rate for month m is usable from row m+1) UNLESS ALFRED is reachable,
#     in which case RATE_SHIFT = 1 + ceil(median release delay / 30.4375 days), delay = first vintage date minus the last day of the observation month, median over all
#     observations labelled 2010-01 onward of all the rate series above that ALFRED returns (alfredgraph.csv, no key).  If ALFRED is unreachable (after RETRIES attempts
#     per series, TIMEOUT_S seconds each) the assumption RATE_SHIFT = 1 STANDS AND THE FINDINGS SAY SO.  Whatever RATE_SHIFT results is used for the carry and dcarry3
#     predictors, the plain-carry benchmark and the benchmark composite, so the comparison is like for like.  Carry INCOME earned in month t is NOT shifted by this: it
#     is the Study 9 income (rate differential of month t-1 / 12 / 100), because the income is paid at the actual rate, not at the rate we could look up.
#   commodity index: COMMODITY_SHIFT = 2 (the IMF index for month m is published in the first weeks of month m+1: usable from row m+2; report-only: the same ALFRED delay
#     measurement for this series, which does NOT change the shift).
#   REER: REER_SHIFT = 2 (Study 11: BIS publishes about two months late; Study 11 tested 1 and 3 in a sensitivity run).  The shift is applied to the deviation signal.
RETRIES = 2
TIMEOUT_S = 30
RATE_SHIFT_FALLBACK = 1
COMMODITY_SHIFT = 2
REER_SHIFT = 2
ALFRED_MEDIAN_FROM = "2010-01"
ALFRED_URL = "https://alfred.stlouisfed.org/graph/alfredgraph.csv"
# Currency-specific predictors (6), one value per currency per row:
#   carry    = rate_X - rate_USD at label (t - RATE_SHIFT), % p.a.
#   dcarry3  = carry(t) - carry(t-3) (change in the rate differential over three months; both ends use the same RATE_SHIFT)
#   mom1     = log spot return of X vs USD over month t-1
#   mom3     = log spot return over months t-3..t-1
#   mom12    = log spot return over months t-12..t-1 (includes the last month; NOT the 12-1 convention of Study 9's momentum study)
#   value    = REER deviation signal of Study 11 at label (t - REER_SHIFT)
CCY_FEATURES = ("carry", "dcarry3", "mom1", "mom3", "mom12", "value")
# Global predictors (5), one value per row:
#   equity_1m     = mean over the four committed index files (US, DE, UK, JP) of the log return of the index close over month t-1 (last close of t-2 to last close of t-1);
#                   an index with no close in the window is skipped, the mean is over those present
#   vix_level     = last VIXCLS value of month t-1
#   vix_change_1m = vix_level(t) - vix_level(t-1)
#   commodity_1m  = log change of PALLFNFINDEXM, label (t - COMMODITY_SHIFT) over label (t - COMMODITY_SHIFT - 1)
#   term_spread   = last DGS10 minus last DGS3MO of month t-1, % points
GLOBAL_FEATURES = ("equity_1m", "vix_level", "vix_change_1m", "commodity_1m", "term_spread")
# Preparation: each currency-specific predictor is z-scored ACROSS the currencies present in that row (sample sd; if fewer than 3 are present or sd = 0, all set to 0).
# Any predictor still missing after that (e.g. REER before ~1999, the commodity index before ~1992) is set to 0 for TRAINING rows only; an OOS row needs complete predictors
# (MIN_UNIVERSE above) or the currency is left out of that row.  Global predictors enter raw (the linear model standardises them with training-window statistics).
# No predictor uses data dated after the end of month t-1 except through the shifts above, which are the publication lags; tests re-check each one on hand-built series.

# ---- models ---------------------------------------------------------------------------------------------------------------------------------------
# Target: total excess return of X vs USD in row t = log spot return + carry income (Study 9: carry at SHIFT 1 / 12 / 100), in PERCENT per month.  Pooled panel (all
# currencies x months), raw (not cross-sectionally demeaned).  Expanding window: the training rows for a refit are ALL universe rows from TRAIN_START_ROW to December of the
# previous year; refit every January from OOS_START (first fit 2000-01 on 1991-01..1999-12, then 2001-01, ...); the January fit predicts the 12 rows of that year.
# A training set below MIN_TRAIN_ROWS rows -> no prediction (flat) and the count is reported.
MIN_TRAIN_ROWS = 500
MODELS = ("EN", "GB")
# EN = elastic net on 11 + 6x5 = 41 columns: the 11 predictors and the 30 products of each currency-specific predictor with each global predictor; StandardScaler fit on the
#      training rows; sklearn ElasticNetCV(l1_ratio=[0.1, 0.5, 0.9], n_alphas=50, cv=TimeSeriesSplit(5) over rows sorted by month, max_iter=10000, random_state=MODEL_SEED).
# GB = sklearn HistGradientBoostingRegressor(loss="squared_error", max_depth=2, learning_rate=0.05, max_iter=150, min_samples_leaf=40, l2_regularization=1.0,
#      early_stopping=False, random_state=MODEL_SEED) on the 11 predictors (trees find the interactions).  Hyper-parameters are fixed here and NOT tuned on OOS data.
MODEL_SEED = 28
EN_L1_RATIOS = (0.1, 0.5, 0.9)
EN_N_ALPHAS = 50
EN_CV_SPLITS = 5
GB_PARAMS = {"max_depth": 2, "learning_rate": 0.05, "max_iter": 150, "min_samples_leaf": 40, "l2_regularization": 1.0}

# ---- portfolio and costs (identical for the models, the benchmarks and the null portfolios) -------------------------------------------------------------
# Each row: rank the currencies in the universe by predicted return; long the top N_LONG at +1/N_LONG each, short the bottom N_SHORT at -1/N_SHORT each (Study 9
# `_form_weights`, reused unchanged).  Vol target 10% p.a., cap 3x, 12-month window, first 12 OOS rows at scale 1.0 (Study 9 `_vol_target_weights`, reused unchanged and
# applied FROM OOS_START to every portfolio, so no portfolio borrows pre-2000 history the others lack).
# Net monthly return = spot return + carry income per position, minus BASELINE_COST_BPS per side on |change in weight| (Study 9 `_backtest`), minus the Study 14 retail swap
# mark-up: sum|w| x MARKUP_PA / 100 / 12 per month (MARKUP_PA = Study 14 `parse_fx_markup_pa` on results/broker_costs/FINDINGS.md, the median G10 mark-up of Study 13a).
# Study 13a CAVEAT: those swaps come from one prop-firm evaluation account, not a retail broker's live pricing.  Sharpe = monthly mean / sd x sqrt(12) (Study 9 `_sharpe`).
BASELINE_COST_BPS = 2.0
VOL_TARGET = 0.10
MAX_VOL_MULT = 3.0
N_VOL_MONTHS = 12
ANN_MONTHS = 12

# ---- benchmarks -------------------------------------------------------------------------------------------------------------------------------------
# B1 plain carry: Study 9 rules (signal = carry, same portfolio rule, vol target, costs) on THIS extended data, from OOS_START, SAME RATE_SHIFT and cost basis as the models.
#    This is the benchmark of gate M2.
# B2 equal-weight composite: the mean of the six currency-specific z-scores (carry, dcarry3, mom1, mom3, mom12, value; all signed so that a higher value is a higher expected
#    return, as defined above), same portfolio rule and costs.  REPORT-ONLY.
# Study 9 PUBLISHED figures (results/lowfreq/FINDINGS.md: carry gross Sharpe +0.415, net +0.406 after 2.0 bps/leg, no mark-up, 2000-01..2026-08, yfinance prices, rates
# forward-filled up to 3 months, 3 equal sub-periods) are printed NEXT TO the B1 figures on the Study 9 cost basis (2 bps only) and on this study's basis (2 bps + mark-up),
# with B1 on (a) the OOS window and (b) Study 9's window 2000-01..2026-08; plus the correlation of B1's monthly returns with a re-run of Study 9's code on its cached data
# when that cache is present.  REPORT-ONLY.

# ---- gates, per model (EN and GB), on the OOS series OOS_START..SAMPLE_END ---------------------------------------------------------------------------
# M1: net Sharpe > GATE_M1_NET_SHARPE.
# M2: net Sharpe minus B1's net Sharpe (same window, same cost basis, same RATE_SHIFT) >= GATE_M2_DELTA.
# M3: net Sharpe > 0 in at least GATE_M3_MIN_POSITIVE of the N_SUBPERIODS equal-count thirds of the OOS months (Study 9 `_sub_period_indices`).
# M4: net Sharpe > 0 over RECENT_START..SAMPLE_END.
# M5: net Sharpe beats the GATE_M5_PERCENTILE-th percentile of the net Sharpes of NULL_DRAWS random long-short portfolios with the SAME turnover, same vol target and costs.
#     Null construction: each row, the random portfolio keeps the previous row's names except (a) currencies no longer in the universe are removed, and (b) it replaces
#     the same NUMBER of names in each book as the model replaced (the model's additions to the long book and to the short book), the removed names drawn at random from
#     the book, the new names drawn at random from the universe currencies not already held in either book; vacancies left by (a) are filled the same way.  Fewer
#     than MIN_UNIVERSE currencies -> flat, as the model.  Seed NULL_SEED.
# CLOSING RULE (per model): the model is KILLED if M1, M4 or M5 fails; otherwise it SURVIVES THIS SCREEN (M2 and M3 are reported and can only soften, not kill).
# STUDY VERDICT: KILLED if BOTH models are killed; otherwise SURVIVES THIS SCREEN naming the surviving model(s).  Two models are two tests of the same idea and the
# multiplicity is paid for in the registry (10 gates) and the deflated Sharpe below.
GATES = ("M1", "M2", "M3", "M4", "M5")
GATES_THAT_KILL = ("M1", "M4", "M5")
GATE_M1_NET_SHARPE = 0.5
GATE_M2_DELTA = 0.15
GATE_M3_MIN_POSITIVE = 2
N_SUBPERIODS = 3
RECENT_START = "2017-01"
GATE_M5_PERCENTILE = 95
NULL_DRAWS = 1000
NULL_SEED = 28
GATES_COUNTED_IN_TALLY = len(GATES) * len(MODELS)   # 10: each gate of each model is a separate test, counted in results/gate_registry.csv even if both models are killed

# ---- report-only (never gates) ----------------------------------------------------------------------------------------------------------------------
# Deflated Sharpe ratio (src/dji30_robustness.py `dsr`) per model, with n_trials = the TOTAL number of gates in results/gate_registry.csv at run time (every gate ever
# registered, N/A rows excluded); predictor importance over time (EN: absolute standardised coefficient summed per predictor, products credited to both parents; GB:
# permutation importance on the training rows, 3 repeats, seed MODEL_SEED) at every refit; maximum drawdown; B1 and B2 in full; per-currency first/last universe row; the
# number of rows with fewer than 9 currencies and with fewer than MIN_UNIVERSE (flat); the number of rows without a prediction; the ALFRED release-delay table and the
# RATE_SHIFT actually used; the agreement with Study 9 above; a sensitivity run of B1 at RATE_SHIFT = 1 when the measured RATE_SHIFT is larger.


# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study28_smart_carry.py)
# =============================================================================================
