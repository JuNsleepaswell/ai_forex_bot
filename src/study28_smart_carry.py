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

# AMENDMENTS (dated 2026-12-17; each made BEFORE any model, portfolio or Sharpe result unless stated; none changes a gate, a threshold or the closing rule)
#  A1. ALFRED release-lag measurement re-specified (see the comment at the measurement code): the key-free endpoint returns one vintage per request, ECBDFR is daily, and the
#      server is slow, so the lag is measured from sampled vintages of three representative series over the last 18 months and applied to the whole sample as an assumption.
#      Measured median delay 16 days -> RATE_SHIFT = 2 (the frozen formula).  ECBDFR is taken as 0 delay.
#  A2. NZD / "series ends" rule in the code.  The frozen text says the row is "missing observation month + RATE_SHIFT".  The code requires BOTH the shifted rate (for the
#      signal) and the rate of the previous month (for the carry income earned, Study 9's convention), so the binding constraint when RATE_SHIFT >= 2 is the income:
#      NZD (rate observation ends 2024-12) has its last row in 2025-01, i.e. it is dropped from row 2025-02, which is also what the frozen text gives for RATE_SHIFT = 1.
#      A currency cannot be held in a month whose carry income cannot be computed.  FINDINGS print each currency's last row.
#  A3. Random books (gate M5): with 9 currencies, replacing more than 3 names in one row forces a just-dropped name to be re-added, so the random books can have slightly
#      LOWER turnover than the model (reported in FINDINGS: model vs random base turnover).  Lower turnover makes the null stronger, so this errs against the model.
#  A4. (After the first run, report-only) FINDINGS gained the line counting the elastic-net refits that kept no cross-sectional coefficient.  The run was repeated and every
#      number is unchanged.
import datetime as dt  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import time  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, SRC)
import lowfreq_carry_momentum as s9  # noqa: E402
import study14_combined as s14  # noqa: E402

FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
RAW_ABS = os.path.join(REPO, RAW_DIR)
FX_FRED_IDS = [v[0] for v in FX_SERIES.values()]
RATE_FRED_IDS = list(RATE_SERIES.values())
OTHER_FRED_IDS = [VIX_SERIES, UST10_SERIES, UST3M_SERIES, COMMODITY_SERIES]
ALL_FRED_IDS = FX_FRED_IDS + RATE_FRED_IDS + OTHER_FRED_IDS
FRED_FETCH_TRIES = 4
FRED_FETCH_TIMEOUT_S = 90
MANIFEST = os.path.join(RAW_ABS, "manifest.json")
STUDY9_NET_SHARPE = 0.406                  # published, results/lowfreq/FINDINGS.md (net, 2.0 bps per side, no mark-up)
STUDY9_GROSS_SHARPE = 0.415
STUDY9_END = "2026-08"
BROKER_FINDINGS = "results/broker_costs/FINDINGS.md"
Z_MIN_CCYS = 3


# =============================================================================================
# DATA
# =============================================================================================
def _get(url: str, timeout: int):
    import requests
    last = None
    for k in range(FRED_FETCH_TRIES):
        try:
            r = requests.get(url, timeout=timeout)
            if r.status_code == 200:
                return r.text
            last = f"HTTP {r.status_code}"
            if r.status_code in (400, 404):
                break
        except Exception as e:  # noqa: BLE001
            last = repr(e)
        time.sleep(2 * (k + 1))
    raise RuntimeError(f"fetch failed for {url[:120]}: {last}")


def read_fred_csv(text: str, sid: str) -> pd.Series:
    df = pd.read_csv(pd.io.common.StringIO(text), index_col=0, parse_dates=True)
    s = pd.to_numeric(df.iloc[:, 0], errors="coerce")
    s.index = pd.to_datetime(s.index)
    return s.rename(sid)


def fetch_raw(refresh: bool = False) -> dict:
    """Download every FRED series (and the BIS REER) once and save under RAW_DIR; read the saved files afterwards."""
    os.makedirs(RAW_ABS, exist_ok=True)
    out = {}
    for sid in ALL_FRED_IDS:
        p = os.path.join(RAW_ABS, f"{sid}.csv")
        if refresh or not os.path.exists(p):
            text = _get(f"{FRED_URL}?id={sid}", FRED_FETCH_TIMEOUT_S)
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        out[sid] = read_fred_csv(open(p, encoding="utf-8").read(), sid)
    if refresh or not os.path.exists(MANIFEST):
        json.dump({"pull_date": dt.date.today().isoformat()}, open(MANIFEST, "w"))
    return out


def load_reer() -> pd.DataFrame:
    import fx_value as s11
    d = os.path.join(RAW_ABS, "reer")
    for ccy in CURRENCIES:
        for k in range(3):
            try:
                s11._fetch_reer(ccy, cache_dir=d)
                break
            except Exception:  # noqa: BLE001
                if k == 2:
                    raise
                time.sleep(3)
    return s11._load_reer_all(cache_dir=d)[list(CURRENCIES)]


def load_equity() -> dict:
    out = {}
    for k, rel in EQUITY_FILES.items():
        df = pd.read_csv(os.path.join(REPO, rel), index_col=0, parse_dates=True)
        out[k] = df["Close"].astype(float)
    return out


def sample_end_from_manifest() -> pd.Timestamp:
    pull = pd.Timestamp(json.load(open(MANIFEST))["pull_date"])
    return (pull.to_period("M") - 1).to_timestamp("M")


def _me_last(s: pd.Series) -> pd.Series:
    return s.dropna().resample("ME").last()


# ---- ALFRED release-lag measurement ---------------------------------------------------------------------------------------------------------------------
# AMENDMENT 2026-12-17 (made AFTER the ALFRED probe and BEFORE any model, portfolio or Sharpe result; outside the frozen block; recorded, not a new gate).  The frozen text
# defines the delay from "the first vintage date" over "all the rate series" and "all observations".  The key-free endpoint cannot do that: a request with several vintage
# dates returns ONLY THE FIRST (checked: one column per request), a first attempt that assumed otherwise produced a meaningless median of 139 days (rejected, never used), and
# ECBDFR is a DAILY series whose observations would swamp a pooled median.  The measurement is therefore re-specified, in the same spirit:
#   * one request per (series, vintage date), vintage dates every ALFRED_GRID_DAYS days from ALFRED_FIRST to the pull date; the newest observation in the vintage is read.
#     ALFRED_FIRST is the last 18 months only: the server answers one request in about 9 s, and a first run over 2014-2026 (1183 requests) was stopped after 100 requests as too
#     slow.  The lag measured is therefore the RECENT release lag, applied to the whole 2000-2026 sample as an assumption (older release lags are not observable here);
#   * an observation month m is "first seen" at the earliest sampled vintage whose newest observation is >= m; delay = first_seen - last day of m, so the delay is an UPPER
#     bound with a resolution of ALFRED_GRID_DAYS days; observations already present at a series' earliest sampled vintage are censored;
#   * series: one per publisher pipeline (FEDFUNDS = Federal Reserve; IRSTCI01GBM156N and IR3TIB01SEM156N = the two OECD families used); the other OECD series are released
#     together with them.  ECBDFR (daily, published within a day) is taken as 0 delay and is not in the median;
#   * the median is over the pooled (series, month) delays; RATE_SHIFT = 1 + ceil(median / 30.4375) exactly as frozen; fallback when nothing is measured is unchanged.
ALFRED_REPS = ("FEDFUNDS", "IRSTCI01GBM156N", "IR3TIB01SEM156N")
ALFRED_FIRST = "2025-06-02"
ALFRED_GRID_DAYS = 7
ALFRED_COMMODITY_GRID_DAYS = 14
ALFRED_FILE = os.path.join(RAW_ABS, "alfred_samples.csv")


def _vintage_grid(end: pd.Timestamp, step: int) -> list:
    return [d.strftime("%Y-%m-%d") for d in pd.date_range(ALFRED_FIRST, end, freq=f"{step}D")]


def _alfred_one(args):
    sid, v = args
    try:
        text = _get(f"{ALFRED_URL}?id={sid}&vintage_date={v}", TIMEOUT_S)
    except RuntimeError as e:
        return sid, v, None, ("404" if "HTTP 404" in str(e) else "fail")
    df = pd.read_csv(pd.io.common.StringIO(text), index_col=0, parse_dates=True)
    s = pd.to_numeric(df.iloc[:, 0], errors="coerce").dropna()
    return sid, v, (s.index.max() if len(s) else None), "ok"


def measure_alfred(series_ids: list, refresh: bool = False) -> pd.DataFrame:
    """Newest observation per (series, sampled vintage date); cached in ALFRED_FILE.  Empty frame if ALFRED is unreachable."""
    if os.path.exists(ALFRED_FILE) and not refresh:
        return pd.read_csv(ALFRED_FILE, parse_dates=["vintage", "newest_obs"])
    end = pd.Timestamp(json.load(open(MANIFEST))["pull_date"])
    jobs = [(sid, v) for sid in series_ids for v in _vintage_grid(end, ALFRED_COMMODITY_GRID_DAYS if sid == COMMODITY_SERIES else ALFRED_GRID_DAYS)]
    rows, status = [], {"ok": 0, "404": 0, "fail": 0}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for k, (sid, v, newest, st) in enumerate(ex.map(_alfred_one, jobs)):
            status[st] += 1
            if st == "ok" and newest is not None:
                rows.append((sid, pd.Timestamp(v), newest))
            if k % 100 == 0:
                print(f"  ALFRED {k}/{len(jobs)} {status}", flush=True)
    out = pd.DataFrame(rows, columns=["series", "vintage", "newest_obs"])
    out.attrs["status"] = status
    if len(out):
        out.to_csv(ALFRED_FILE, index=False)
        json.dump(status, open(os.path.join(RAW_ABS, "alfred_status.json"), "w"))
    return out


def release_delays(samples: pd.DataFrame) -> pd.DataFrame:
    """first_seen(series, month m) = earliest sampled vintage whose newest observation is on or after m; censored if already seen at the series' earliest sampled vintage."""
    rows = []
    for sid, g in samples.sort_values("vintage").groupby("series"):
        g = g.reset_index(drop=True)
        if g.empty:
            continue
        newest_cum = g["newest_obs"].cummax()
        v0_newest = newest_cum.iloc[0]
        months = pd.date_range(pd.Timestamp(ALFRED_MEDIAN_FROM + "-01"), newest_cum.iloc[-1], freq="MS")
        for m in months:
            if m <= v0_newest:
                continue                                            # censored: released before the archive sample starts
            hit = g.index[newest_cum >= m]
            if len(hit) == 0:
                continue
            fs = g.loc[hit[0], "vintage"]
            rows.append((sid, m, fs, int((fs - (m + pd.offsets.MonthEnd(0))).days)))
    return pd.DataFrame(rows, columns=["series", "obs", "first_vintage", "delay_days"])


def rate_shift_from_alfred(samples: pd.DataFrame) -> tuple:
    """RATE_SHIFT = 1 + ceil(median delay / 30.4375) over the rate representatives; the fallback RATE_SHIFT_FALLBACK when ALFRED returned nothing usable."""
    d = release_delays(samples) if len(samples) else pd.DataFrame(columns=["series", "delay_days"])
    d = d[d["series"].isin(ALFRED_REPS)]
    if len(d) == 0:
        return RATE_SHIFT_FALLBACK, {"reachable": False, "median_delay_days": None, "n_obs": 0, "per_series": {}}
    med = float(d["delay_days"].median())
    shift = 1 + int(math.ceil(max(med, 0.0) / 30.4375))
    per = {k: {"median_delay_days": float(g["delay_days"].median()), "n_obs": int(len(g))} for k, g in d.groupby("series")}
    return shift, {"reachable": True, "median_delay_days": med, "n_obs": int(len(d)), "per_series": per, "grid_days": ALFRED_GRID_DAYS}


# =============================================================================================
# PANEL AND PREDICTORS
# =============================================================================================
def month_index(end: pd.Timestamp) -> pd.DatetimeIndex:
    return pd.date_range(pd.Timestamp(DATA_START + "-01"), end, freq="ME")


def fx_prices(raw: dict, idx: pd.DatetimeIndex) -> pd.DataFrame:
    """Month-end USD per unit of X (last non-missing daily value of the month); the (-1) series are inverted."""
    cols = {}
    for c, (sid, sign) in FX_SERIES.items():
        m = _me_last(raw[sid])
        cols[c] = (m if sign > 0 else 1.0 / m).reindex(idx)
    return pd.DataFrame(cols)[list(CURRENCIES)]


def rate_levels(raw: dict, idx: pd.DatetimeIndex) -> pd.DataFrame:
    """Monthly rate per currency and USD, labelled at month end; NO forward fill."""
    return pd.DataFrame({c: _me_last(raw[sid]).reindex(idx) for c, sid in RATE_SERIES.items()})


def zscore_rows(x: pd.DataFrame) -> pd.DataFrame:
    """Cross-sectional z-score per row over the currencies present (sample sd); fewer than Z_MIN_CCYS present or sd = 0 -> 0 for those present."""
    mu = x.mean(axis=1)
    sd = x.std(axis=1, ddof=1)
    z = x.sub(mu, axis=0).div(sd.where(sd > 0), axis=0)
    bad = (x.notna().sum(axis=1) < Z_MIN_CCYS) | ~(sd > 0)
    return z.mask(bad.to_numpy()[:, None] & x.notna().to_numpy(), 0.0)


def build_panel(raw: dict, reer: pd.DataFrame, equity: dict, rate_shift: int, end: pd.Timestamp) -> dict:
    idx = month_index(end)
    px = fx_prices(raw, idx)
    ret = np.log(px).diff()                                         # spot log return of X vs USD in month t
    rates = rate_levels(raw, idx)
    carry_raw = rates[list(CURRENCIES)].sub(rates["USD"], axis=0)    # % p.a., labelled by month
    carry_sig = carry_raw.shift(rate_shift)
    income = carry_raw.shift(1) / 12.0 / 100.0                       # Study 9: income at the rate differential of month t-1, regardless of rate_shift
    dcarry3 = carry_sig - carry_sig.shift(3)
    mom1 = ret.shift(1)
    mom3 = ret.rolling(3).sum().shift(1)
    mom12 = ret.rolling(12).sum().shift(1)
    rr = reer.copy()
    rr.index = pd.to_datetime(rr.index).to_period("M").to_timestamp("M")
    import fx_value as s11
    value = s11._build_value_signal(rr.reindex(idx)).shift(REER_SHIFT)
    ccy = {"carry": carry_sig, "dcarry3": dcarry3, "mom1": mom1, "mom3": mom3, "mom12": mom12, "value": value[list(CURRENCIES)]}
    # globals
    eq = pd.DataFrame({k: _me_last(v).reindex(idx) for k, v in equity.items()})
    equity_1m = np.log(eq).diff().mean(axis=1, skipna=True).shift(1)
    vix = _me_last(raw[VIX_SERIES]).reindex(idx)
    vix_level = vix.shift(1)
    vix_change = vix_level - vix_level.shift(1)
    comm = _me_last(raw[COMMODITY_SERIES]).reindex(idx)
    commodity_1m = np.log(comm).diff().shift(COMMODITY_SHIFT)
    term = (_me_last(raw[UST10_SERIES]).reindex(idx) - _me_last(raw[UST3M_SERIES]).reindex(idx)).shift(1)
    glob = pd.DataFrame({"equity_1m": equity_1m, "vix_level": vix_level, "vix_change_1m": vix_change, "commodity_1m": commodity_1m, "term_spread": term})
    base_ok = ret.notna() & income.notna() & carry_sig.notna()
    ccy_ok = base_ok.copy()
    for f in CCY_FEATURES:
        ccy_ok &= ccy[f].notna()
    glob_ok = glob.notna().all(axis=1)
    complete = ccy_ok & glob_ok.values[:, None]
    z = {f: zscore_rows(ccy[f].where(base_ok)) for f in CCY_FEATURES}
    return {"idx": idx, "px": px, "ret": ret, "income": income, "rates": rates, "carry_sig": carry_sig, "ccy": ccy, "z": z, "glob": glob,
            "base_ok": base_ok, "complete": complete, "rate_shift": rate_shift}


def universe_report(P: dict) -> dict:
    oos = P["idx"] >= pd.Timestamp(OOS_START + "-01")
    n_complete = P["complete"].sum(axis=1)
    n_base = P["base_ok"].sum(axis=1)
    per = {}
    for c in CURRENCIES:
        ok = P["complete"][c]
        per[c] = {"first_complete_row": (ok[ok].index.min().strftime("%Y-%m") if ok.any() else None),
                  "last_complete_row": (ok[ok].index.max().strftime("%Y-%m") if ok.any() else None),
                  "first_base_row": (P["base_ok"][c][P["base_ok"][c]].index.min().strftime("%Y-%m") if P["base_ok"][c].any() else None),
                  "last_base_row": (P["base_ok"][c][P["base_ok"][c]].index.max().strftime("%Y-%m") if P["base_ok"][c].any() else None)}
    return {"rows_oos": int(oos.sum()),
            "rows_oos_below_9_complete": int((n_complete[oos] < FULL_UNIVERSE).sum()), "rows_oos_below_min_complete": int((n_complete[oos] < MIN_UNIVERSE).sum()),
            "rows_oos_below_9_base": int((n_base[oos] < FULL_UNIVERSE).sum()), "rows_oos_below_min_base": int((n_base[oos] < MIN_UNIVERSE).sum()),
            "rows_all_below_9_base": int((n_base[n_base > 0] < FULL_UNIVERSE).sum()), "rows_all_with_base": int((n_base > 0).sum()),
            "per_currency": per}


# =============================================================================================
# MODELS
# =============================================================================================
def long_rows(P: dict, which: str = "base_ok") -> pd.DataFrame:
    """One row per (month, currency) in the universe: predictors (z-scored currency-specific, raw global; missing -> 0), target in percent."""
    mask = P[which]
    recs = []
    t_idx, c_idx = np.where(mask.values)
    cols = {f: P["z"][f].values[t_idx, c_idx] for f in CCY_FEATURES}
    for g in GLOBAL_FEATURES:
        cols[g] = P["glob"][g].values[t_idx]
    df = pd.DataFrame(cols)
    df["date"] = P["idx"][t_idx]
    df["ccy"] = [CURRENCIES[j] for j in c_idx]
    df["y"] = (P["ret"].values[t_idx, c_idx] + P["income"].values[t_idx, c_idx]) * 100.0
    df["complete"] = P["complete"].values[t_idx, c_idx]
    return df.reset_index(drop=True)


FEATURES = list(CCY_FEATURES) + list(GLOBAL_FEATURES)


def design(df: pd.DataFrame, model: str) -> tuple:
    X = df[FEATURES].fillna(0.0).values.astype(float)
    names = list(FEATURES)
    if model == "EN":
        nc, ng = len(CCY_FEATURES), len(GLOBAL_FEATURES)
        prods, pn = [], []
        for i in range(nc):
            for j in range(ng):
                prods.append(X[:, i] * X[:, nc + j])
                pn.append(f"{CCY_FEATURES[i]}*{GLOBAL_FEATURES[j]}")
        X = np.column_stack([X] + prods)
        names = names + pn
    return X, names


def fit_model(df_train: pd.DataFrame, model: str):
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import ElasticNetCV
    from sklearn.model_selection import TimeSeriesSplit
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    d = df_train.sort_values("date", kind="mergesort")
    X, names = design(d, model)
    y = d["y"].values
    if model == "EN":
        m = make_pipeline(StandardScaler(), ElasticNetCV(l1_ratio=list(EN_L1_RATIOS), n_alphas=EN_N_ALPHAS, cv=TimeSeriesSplit(EN_CV_SPLITS), max_iter=10000,
                                                         random_state=MODEL_SEED))
    else:
        m = HistGradientBoostingRegressor(loss="squared_error", early_stopping=False, random_state=MODEL_SEED, **GB_PARAMS)
    m.fit(X, y)
    return m, names, X, y


def importance(m, names: list, X, y, model: str) -> dict:
    if model == "EN":
        coef = np.abs(m[-1].coef_)
        out = {f: 0.0 for f in FEATURES}
        for n, c in zip(names, coef):
            if "*" in n:
                a, b = n.split("*")
                out[a] += float(c)
                out[b] += float(c)
            else:
                out[n] += float(c)
        return out
    from sklearn.inspection import permutation_importance
    r = permutation_importance(m, X, y, n_repeats=3, random_state=MODEL_SEED)
    return {n: float(v) for n, v in zip(names, r.importances_mean)}


def predict_oos(P: dict, model: str, last_row: pd.Timestamp) -> tuple:
    """Expanding window, refit every January from OOS_START.  Returns (pred DataFrame idx x ccy, importance records, fit log)."""
    rows = long_rows(P)
    pred = pd.DataFrame(np.nan, index=P["idx"], columns=list(CURRENCIES))
    imp, log = [], []
    t0 = pd.Timestamp(TRAIN_START_ROW + "-01") + pd.offsets.MonthEnd(0)
    for year in range(int(OOS_START[:4]), last_row.year + 1):
        cut = pd.Timestamp(f"{year}-01-01")
        train = rows[(rows["date"] >= t0) & (rows["date"] < cut) & rows["y"].notna()]
        test = rows[(rows["date"] >= cut) & (rows["date"] < pd.Timestamp(f"{year + 1}-01-01")) & rows["complete"] & (rows["date"] <= last_row)]
        if len(train) < MIN_TRAIN_ROWS:
            log.append({"year": year, "train_rows": int(len(train)), "predicted": 0, "note": "below MIN_TRAIN_ROWS: no prediction"})
            continue
        m, names, Xtr, ytr = fit_model(train, model)
        if len(test):
            Xte, _ = design(test, model)
            p = m.predict(Xte)
            for d, c, v in zip(test["date"], test["ccy"], p):
                pred.loc[d, c] = v
        entry = {"year": year, "train_rows": int(len(train)), "predicted": int(len(test)), "note": ""}
        if model == "EN":
            entry["alpha"] = float(m[-1].alpha_)
            entry["l1_ratio"] = float(m[-1].l1_ratio_)
            entry["n_nonzero"] = int((m[-1].coef_ != 0).sum())
            entry["n_nonzero_cross_section"] = int(sum(1 for n, c in zip(names, m[-1].coef_) if c != 0 and n not in GLOBAL_FEATURES))
        log.append(entry)
        imp.append({"year": year, **importance(m, names, Xtr, ytr, model)})
    return pred, imp, log


# =============================================================================================
# PORTFOLIOS, COSTS, GATES
# =============================================================================================
def markup_pa() -> tuple:
    return s14.parse_fx_markup_pa(os.path.join(REPO, BROKER_FINDINGS))


def run_portfolio(signal: pd.DataFrame, P: dict, mk_pa: float, base_w: pd.DataFrame = None, start: str = OOS_START) -> dict:
    """Study 9 rules from `start` (functions reused unchanged).  Returns weights and the net monthly series on the Study 9 cost basis (net_s9: 2 bps only) and on this study's
    basis (net: 2 bps + the Study 14 mark-up)."""
    if base_w is None:
        sig = signal.loc[pd.Timestamp(start + "-01"):]
        base_w = s9._form_weights(sig, N_LONG, N_SHORT, MIN_UNIVERSE)
    ret = P["ret"].loc[base_w.index]
    w = s9._vol_target_weights(base_w, ret, VOL_TARGET, MAX_VOL_MULT, N_VOL_MONTHS)
    net9 = s9._backtest(w, P["ret"], BASELINE_COST_BPS, "s28", carry_income=P["income"])
    gross = s9._backtest(w, P["ret"], 0.0, "s28g", carry_income=P["income"])
    mk = w.abs().sum(axis=1) * mk_pa / 100.0 / ANN_MONTHS
    net = net9 - mk.reindex(net9.index)
    return {"base_w": base_w, "w": w, "net_s9": net9, "net": net, "gross": gross}


def sharpe(r) -> float:
    return s9._sharpe(np.asarray(r, dtype=float), ANN_MONTHS)


def gate_table(net: pd.Series, b1_net: pd.Series, null_sharpes) -> dict:
    sh = sharpe(net.values)
    b1 = sharpe(b1_net.reindex(net.index).values)
    subs = s9._sub_period_indices(net.index)
    sub_sh = [sharpe(net.loc[i].values) for i in subs]
    rec = net.loc[pd.Timestamp(RECENT_START + "-01"):]
    rec_sh = sharpe(rec.values)
    p95 = float(np.percentile(null_sharpes, GATE_M5_PERCENTILE))
    ok = lambda x: bool(np.isfinite(x))  # noqa: E731
    g = {"M1": ok(sh) and sh > GATE_M1_NET_SHARPE, "M2": ok(sh) and ok(b1) and (sh - b1) >= GATE_M2_DELTA,
         "M3": sum(1 for s in sub_sh if ok(s) and s > 0) >= GATE_M3_MIN_POSITIVE, "M4": ok(rec_sh) and rec_sh > 0, "M5": ok(sh) and sh > p95}
    killed = not (g["M1"] and g["M4"] and g["M5"])
    return {"net_sharpe": sh, "b1_net_sharpe": b1, "delta_vs_b1": sh - b1, "sub_sharpes": sub_sh, "sub_periods": [f"{i[0]:%Y-%m}..{i[-1]:%Y-%m}" for i in subs],
            "recent_sharpe": rec_sh, "null_p95": p95, "null_median": float(np.median(null_sharpes)), "null_pct_rank": float((np.asarray(null_sharpes) < sh).mean() * 100.0),
            "gates": g, "killed": killed, "n_months": int(len(net)), "max_dd_pct": s9._max_dd(net.values), "ann_return_pct": s9._annualised_return(net.values)}


def books(base_w: pd.DataFrame) -> tuple:
    L = [frozenset(base_w.columns[(base_w.loc[t] > 0).values]) for t in base_w.index]
    S = [frozenset(base_w.columns[(base_w.loc[t] < 0).values]) for t in base_w.index]
    return L, S


def random_base_weights(model_base: pd.DataFrame, universe: pd.DataFrame, rng: np.random.RandomState) -> pd.DataFrame:
    """Random long-short books with the SAME number of additions to each book per row as the model (null rule M5)."""
    L, S = books(model_base)
    cols = list(model_base.columns)
    out = np.zeros(model_base.shape)
    prevL, prevS = frozenset(), frozenset()
    pL, pS = frozenset(), frozenset()      # the model's previous books
    uni = universe.reindex(model_base.index)
    for i, t in enumerate(model_base.index):
        U = frozenset(c for c in cols if bool(uni.loc[t, c]))
        if len(L[i]) == 0 and len(S[i]) == 0:
            prevL, prevS = frozenset(), frozenset()
            pL, pS = L[i], S[i]
            continue
        aL, aS = len(L[i] - pL), len(S[i] - pS)
        keepL, keepS = set(prevL & U), set(prevS & U)
        dropped = set()
        for keep, a, tag in ((keepL, aL, "L"), (keepS, aS, "S")):
            need = N_LONG - len(keep) if tag == "L" else N_SHORT - len(keep)
            extra = max(0, a - need)
            if extra > 0:
                drop = rng.choice(sorted(keep), size=min(extra, len(keep)), replace=False)
                for d in drop:
                    keep.discard(d)
                    dropped.add(d)
        for keep, tag in ((keepL, "L"), (keepS, "S")):
            want = N_LONG if tag == "L" else N_SHORT
            pool = sorted(U - keepL - keepS - dropped)
            if len(pool) < want - len(keep):                 # more than 3 names replaced in one row with only 9 currencies: re-adding a just-dropped name is then unavoidable
                pool = sorted(U - keepL - keepS)             # (the realised mean turnover of the random books is reported next to the model's)
            k = want - len(keep)
            if k > 0:
                add = rng.choice(pool, size=k, replace=False)
                keep.update(add)
        for c in keepL:
            out[i, cols.index(c)] = 1.0 / N_LONG
        for c in keepS:
            out[i, cols.index(c)] = -1.0 / N_SHORT
        prevL, prevS = frozenset(keepL), frozenset(keepS)
        pL, pS = L[i], S[i]
    return pd.DataFrame(out, index=model_base.index, columns=cols)


def base_turnover(base_w: pd.DataFrame) -> float:
    """Mean monthly sum |change in (unscaled) weight|, over the rows from the first position on."""
    d = base_w.diff().abs().sum(axis=1)
    d.iloc[0] = base_w.iloc[0].abs().sum()
    return float(d.mean())


def null_sharpes_for(model_base: pd.DataFrame, P: dict, mk_pa: float, seed: int, draws: int = NULL_DRAWS) -> tuple:
    """(net Sharpes of `draws` random books, their mean base turnover)."""
    rng = np.random.RandomState(seed)
    out = np.empty(draws)
    turn = np.empty(draws)
    for d in range(draws):
        rb = random_base_weights(model_base, P["complete"], rng)
        r = run_portfolio(None, P, mk_pa, base_w=rb)
        out[d] = sharpe(r["net"].values)
        turn[d] = base_turnover(rb)
    return out, float(turn.mean())


# =============================================================================================
# RUN, REPORT
# =============================================================================================
def registry_gate_total(repo: str = REPO) -> int:
    import csv
    n = 0
    for row in csv.DictReader(open(os.path.join(repo, "results", "gate_registry.csv"), encoding="utf-8", newline="")):
        try:
            n += int(row["gates"])
        except (ValueError, KeyError):
            pass
    return n


def composite_signal(P: dict) -> pd.DataFrame:
    z = sum(P["z"][f] for f in CCY_FEATURES) / len(CCY_FEATURES)
    return z.where(P["complete"])


def carry_signal_frame(P: dict) -> pd.DataFrame:
    return P["carry_sig"].where(P["base_ok"])


def dsr_for(net: pd.Series, nulls, n_trials: int) -> dict:
    """Bailey-Lopez de Prado deflated Sharpe ratio, same formula as src/dji30_robustness.py `dsr`, in MONTHLY units (annualised by sqrt(12))."""
    from scipy.stats import kurtosis, norm, skew
    r = net.values
    ann = math.sqrt(ANN_MONTHS)
    sr = sharpe(r) / ann
    v = float(np.var(np.asarray(nulls) / ann, ddof=1))
    g = 0.5772156649015329
    sr0 = math.sqrt(v) * ((1 - g) * norm.ppf(1 - 1.0 / n_trials) + g * norm.ppf(1 - 1.0 / (n_trials * math.e)))
    sk, ku = float(skew(r)), float(kurtosis(r, fisher=False))
    denom = math.sqrt(max(1e-12, 1 - sk * sr + (ku - 1) / 4.0 * sr ** 2))
    z = (sr - sr0) * math.sqrt(len(r) - 1) / denom
    return {"sr0_annualised": float(sr0 * ann), "z": float(z), "dsr": float(norm.cdf(z)), "T": int(len(r)), "skew": sk, "kurtosis": ku, "n_trials": int(n_trials)}


def summarise_importance(imp: list) -> dict:
    if not imp:
        return {}
    df = pd.DataFrame(imp).set_index("year")
    share = df.div(df.sum(axis=1).replace(0, np.nan), axis=0)
    n = len(share)
    thirds = [share.iloc[: n // 3], share.iloc[n // 3: 2 * n // 3], share.iloc[2 * n // 3:]]
    return {"share_by_third": [t.mean().round(4).to_dict() for t in thirds], "third_years": [f"{t.index.min()}-{t.index.max()}" for t in thirds],
            "share_all_years": share.mean().round(4).to_dict()}


def run_all(refresh: bool = False, draws: int = NULL_DRAWS) -> dict:
    raw = fetch_raw(refresh)
    reer = load_reer()
    eq = load_equity()
    end = sample_end_from_manifest()
    first = measure_alfred(list(ALFRED_REPS) + [COMMODITY_SERIES], refresh)
    shift, alfred = rate_shift_from_alfred(first)
    dly = release_delays(first) if len(first) else pd.DataFrame(columns=["series", "delay_days"])
    alfred["commodity_median_delay_days"] = float(dly[dly["series"] == COMMODITY_SERIES]["delay_days"].median()) if (dly["series"] == COMMODITY_SERIES).any() else None
    P = build_panel(raw, reer, eq, shift, end)
    mk, mk_n = markup_pa()
    n_trials = registry_gate_total()
    res = {"pull_date": json.load(open(MANIFEST))["pull_date"], "sample_end": f"{end:%Y-%m}", "rate_shift": shift, "alfred": alfred, "markup_pa": mk, "markup_n_pairs": mk_n,
           "n_trials_registry": n_trials, "universe": universe_report(P), "models": {}, "benchmarks": {}, "series": {}}
    b1 = run_portfolio(carry_signal_frame(P), P, mk)
    b2 = run_portfolio(composite_signal(P), P, mk)
    series = {"B1_net": b1["net"], "B1_net_s9basis": b1["net_s9"], "B1_gross": b1["gross"], "B2_net": b2["net"]}
    s9w = b1["net_s9"].loc[:pd.Timestamp(STUDY9_END + "-01") + pd.offsets.MonthEnd(0)]
    s9wg = b1["gross"].loc[s9w.index]
    res["benchmarks"]["B1"] = {"net_sharpe": sharpe(b1["net"].values), "net_sharpe_s9_basis": sharpe(b1["net_s9"].values), "gross_sharpe": sharpe(b1["gross"].values),
                               "max_dd_pct": s9._max_dd(b1["net"].values), "n_months": int(len(b1["net"])),
                               "study9_window": {"end": STUDY9_END, "n_months": int(len(s9w)), "net_sharpe_s9_basis": sharpe(s9w.values), "gross_sharpe": sharpe(s9wg.values),
                                                 "study9_published_net": STUDY9_NET_SHARPE, "study9_published_gross": STUDY9_GROSS_SHARPE},
                               "sub_sharpes": [sharpe(b1["net"].loc[i].values) for i in s9._sub_period_indices(b1["net"].index)]}
    res["benchmarks"]["B2"] = {"net_sharpe": sharpe(b2["net"].values), "max_dd_pct": s9._max_dd(b2["net"].values), "n_months": int(len(b2["net"])),
                               "sub_sharpes": [sharpe(b2["net"].loc[i].values) for i in s9._sub_period_indices(b2["net"].index)],
                               "recent_sharpe": sharpe(b2["net"].loc[pd.Timestamp(RECENT_START + "-01"):].values)}
    if shift != 1:
        P1 = build_panel(raw, reer, eq, 1, end)
        b1s = run_portfolio(carry_signal_frame(P1), P1, mk)
        res["benchmarks"]["B1_shift1"] = {"net_sharpe": sharpe(b1s["net"].values), "net_sharpe_s9_basis": sharpe(b1s["net_s9"].values)}
        series["B1_shift1_net"] = b1s["net"]
    for model in MODELS:
        pred, imp, log = predict_oos(P, model, end)
        R = run_portfolio(pred, P, mk)
        nulls, null_turn = null_sharpes_for(R["base_w"], P, mk, NULL_SEED, draws)
        g = gate_table(R["net"], b1["net"], nulls)
        g["base_turnover"] = base_turnover(R["base_w"])
        g["null_base_turnover"] = null_turn
        g["net_sharpe_s9_basis"] = sharpe(R["net_s9"].values)
        g["gross_sharpe"] = sharpe(R["gross"].values)
        g["dsr"] = dsr_for(R["net"], nulls, n_trials)
        g["flat_rows"] = int((R["base_w"].abs().sum(axis=1) == 0).sum())
        g["fit_log"] = log
        g["importance"] = summarise_importance(imp)
        g["verdict"] = "KILLED" if g["killed"] else "SURVIVES THIS SCREEN"
        g["avg_turnover_per_month"] = float(R["w"].diff().abs().sum(axis=1).mean())
        res["models"][model] = g
        series[f"{model}_net"] = R["net"]
        series[f"{model}_gross"] = R["gross"]
        res["_imp_" + model] = imp
    res["study_verdict"] = "KILLED" if all(res["models"][m]["killed"] for m in MODELS) else "SURVIVES THIS SCREEN (" + ", ".join(m for m in MODELS if not res["models"][m]["killed"]) + ")"
    res["_series"] = pd.DataFrame(series)
    return res


def _f(x, nd=3):
    return "n/a" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:+.{nd}f}"


def render(r: dict) -> str:
    L = []
    a = L.append
    a("# Study 28 -- smart carry (elastic net and gradient-boosted predictors of G10-vs-USD currency excess returns)")
    a("")
    a("Auto-generated by `src/study28_smart_carry.py`; no hand-entered numbers.  Gates, predictors, lags and the closing rule were committed BEFORE any result (constants block of that file, frozen by `tests/test_study28_smart_carry.py`).")
    a("")
    a(f"**Study verdict: {r['study_verdict']}.**  Data pulled {r['pull_date']}; last complete month {r['sample_end']}; out-of-sample rows {OOS_START} to {r['sample_end']} ({r['models']['EN']['n_months']} months).")
    a("")
    a("## Gates (per model; closing rule: a model is KILLED if M1, M4 or M5 fails; M2 and M3 can only soften)")
    a("")
    a("| Gate | Rule | " + " | ".join(MODELS) + " |")
    a("|---|---|" + "---|" * len(MODELS))
    rules = {"M1": f"net Sharpe > {GATE_M1_NET_SHARPE}", "M2": f"net Sharpe - plain carry (same data, lag, costs) >= {GATE_M2_DELTA}", "M3": f"net Sharpe > 0 in >= {GATE_M3_MIN_POSITIVE} of {N_SUBPERIODS} equal-count thirds",
             "M4": f"net Sharpe > 0 from {RECENT_START}", "M5": f"net Sharpe > {GATE_M5_PERCENTILE}th percentile of {NULL_DRAWS} turnover-matched random books"}
    for gname in GATES:
        cells = []
        for m in MODELS:
            x = r["models"][m]
            val = {"M1": x["net_sharpe"], "M2": x["delta_vs_b1"], "M3": None, "M4": x["recent_sharpe"], "M5": x["net_sharpe"]}[gname]
            extra = {"M3": "[" + ", ".join(_f(s, 2) for s in x["sub_sharpes"]) + "]", "M5": f"vs p{GATE_M5_PERCENTILE} {_f(x['null_p95'], 3)}"}.get(gname, _f(val, 3))
            cells.append(f"{'PASS' if x['gates'][gname] else 'FAIL'} ({extra})")
        a(f"| {gname}{' (kills)' if gname in GATES_THAT_KILL else ''} | {rules[gname]} | " + " | ".join(cells) + " |")
    a("")
    a("| | " + " | ".join(MODELS) + " |")
    a("|---|" + "---|" * len(MODELS))
    for lab, key in (("Verdict", "verdict"),):
        a(f"| {lab} | " + " | ".join(r["models"][m][key] for m in MODELS) + " |")
    for lab, key, nd in (("Net Sharpe (2 bps + mark-up)", "net_sharpe", 3), ("Net Sharpe, Study 9 cost basis (2 bps only)", "net_sharpe_s9_basis", 3), ("Gross Sharpe", "gross_sharpe", 3),
                         ("Plain carry (B1) net Sharpe, same basis", "b1_net_sharpe", 3), ("Annualised net return, %", "ann_return_pct", 2), ("Max drawdown, %", "max_dd_pct", 1),
                         ("Average monthly turnover (sum |change in weight|)", "avg_turnover_per_month", 3), ("Null median / 95th percentile Sharpe", None, 0)):
        if key is None:
            a(f"| {lab} | " + " | ".join(f"{_f(r['models'][m]['null_median'], 3)} / {_f(r['models'][m]['null_p95'], 3)}" for m in MODELS) + " |")
        else:
            a(f"| {lab} | " + " | ".join(_f(r["models"][m][key], nd) for m in MODELS) + " |")
    a("| Mean base turnover per month, model / random books (sum |change in unscaled weight|) | " + " | ".join(f"{r['models'][m]['base_turnover']:.3f} / {r['models'][m]['null_base_turnover']:.3f}" for m in MODELS) + " |")
    a("| Flat rows (no position) | " + " | ".join(str(r["models"][m]["flat_rows"]) for m in MODELS) + " |")
    a("| Percentile rank of the model among the null books | " + " | ".join(f"{r['models'][m]['null_pct_rank']:.1f}" for m in MODELS) + " |")
    a("")
    a("Sub-periods (equal-count thirds of the OOS months): " + "; ".join(f"{p}" for p in r["models"]["EN"]["sub_periods"]) + ".")
    a("")
    b1 = r["benchmarks"]["B1"]
    b2 = r["benchmarks"]["B2"]
    w = b1["study9_window"]
    a("## Benchmarks and agreement with Study 9")
    a("")
    a(f"- **B1, plain carry (Study 9 rules on THIS extended data; rate shift {r['rate_shift']}; gate M2 benchmark):** net Sharpe {_f(b1['net_sharpe'])} (2 bps + mark-up), {_f(b1['net_sharpe_s9_basis'])} on Study 9's cost basis (2 bps only), gross {_f(b1['gross_sharpe'])}, max drawdown {b1['max_dd_pct']:.1f}%, {b1['n_months']} months from {OOS_START}; equal-count thirds {', '.join(_f(s, 2) for s in b1['sub_sharpes'])}.")
    a(f"- **Financing effect on plain carry (same trades, same 2 bps per side):** net Sharpe {_f(b1['net_sharpe_s9_basis'])} on the 2 bps-only basis and {_f(b1['net_sharpe'])} with the retail swap mark-up ({r['markup_pa']:.3f}% p.a. of gross position), a change of {_f(b1['net_sharpe'] - b1['net_sharpe_s9_basis'])} Sharpe from the mark-up alone" + ("; the mark-up alone removes the carry premium in this sample." if b1["net_sharpe_s9_basis"] > 0 >= b1["net_sharpe"] else "."))
    a(f"- **Same B1 on Study 9's window ({OOS_START} to {w['end']}, {w['n_months']} months), Study 9's cost basis:** net {_f(w['net_sharpe_s9_basis'])}, gross {_f(w['gross_sharpe'])}.  **Study 9 published: net {_f(w['study9_published_net'])}, gross {_f(w['study9_published_gross'])}** (yfinance closes, rates forward-filled up to 3 months, SEK series stale after 2020-10, vol-scaling history from 2000-01 as here).")
    a(f"  Differences between the two runs come from the price source (FRED H.10 noon buying rates here), the SEK rate series, no forward-filling, NZD dropped from 2025 on, and RATE_SHIFT {r['rate_shift']} (Study 9: 1).  The re-run of Study 9's own code was not possible: its cache (`data/lowfreq`, git-ignored) is not in the repository, so the agreement is with the PUBLISHED figures only.")
    if "B1_shift1" in r["benchmarks"]:
        s1 = r["benchmarks"]["B1_shift1"]
        a(f"- Sensitivity: B1 at RATE_SHIFT 1 (Study 9's assumption): net {_f(s1['net_sharpe'])} (2 bps + mark-up), {_f(s1['net_sharpe_s9_basis'])} (2 bps only).")
    a(f"- **B2, equal-weight composite of the six currency-specific z-scores (report-only):** net Sharpe {_f(b2['net_sharpe'])}, max drawdown {b2['max_dd_pct']:.1f}%, from {RECENT_START} {_f(b2['recent_sharpe'])}; thirds {', '.join(_f(s, 2) for s in b2['sub_sharpes'])}.")
    a(f"- Swap mark-up charged: {r['markup_pa']:.3f}% p.a. of gross position (Study 14 `parse_fx_markup_pa`, median of {r['markup_n_pairs']} G10 pairs, Study 13a swap table; Study 13a CAVEAT: one prop-firm evaluation account, not a retail broker's live pricing).")
    a("")
    al = r["alfred"]
    a("## Publication lags")
    a("")
    if al["reachable"]:
        a(f"- ALFRED was reachable.  Median delay between the end of an observation month and the first vintage containing it: **{al['median_delay_days']:.0f} days** over {al['n_obs']} observations of the rate series (observations present at a series' earliest sampled vintage are censored).  RATE_SHIFT = 1 + ceil({al['median_delay_days']:.0f} / 30.4375) = **{r['rate_shift']}**.")
        a(f"  Measurement amended before any result (see the AMENDMENT in the source): one request per sampled vintage every {ALFRED_GRID_DAYS} days, so each delay is an upper bound with that resolution; FEDFUNDS, IRSTCI01GBM156N and IR3TIB01SEM156N stand for their publisher pipelines; ECBDFR is daily and taken as 0 delay.")
        a("")
        a("  | Series | median delay (days) | observations |")
        a("  |---|---|---|")
        for k, v in sorted(al["per_series"].items()):
            a(f"  | {k} | {v['median_delay_days']:.0f} | {v['n_obs']} |")
    else:
        a(f"- ALFRED was NOT reachable; the stated one-month assumption stands (RATE_SHIFT = {RATE_SHIFT_FALLBACK}, Study 9's).")
    if al.get("commodity_median_delay_days") is not None:
        a(f"- Commodity index (report-only): median first-release delay {al['commodity_median_delay_days']:.0f} days; COMMODITY_SHIFT stays {COMMODITY_SHIFT}.  REER shift {REER_SHIFT} (Study 11 assumption, not measured).")
    a("")
    u = r["universe"]
    a("## Universe")
    a("")
    a(f"- OOS rows: {u['rows_oos']}.  Rows with fewer than {FULL_UNIVERSE} currencies with complete predictors: {u['rows_oos_below_9_complete']} (OOS); with fewer than {MIN_UNIVERSE} (flat): {u['rows_oos_below_min_complete']} (OOS).")
    a(f"- Currencies with a return, income and carry signal (the training universe), whole sample: {u['rows_all_below_9_base']} of {u['rows_all_with_base']} rows had fewer than {FULL_UNIVERSE}.  OOS: {u['rows_oos_below_9_base']} below {FULL_UNIVERSE}, {u['rows_oos_below_min_base']} below {MIN_UNIVERSE}.")
    a("")
    a("| Currency | first / last row in the training universe | first / last row with complete predictors |")
    a("|---|---|---|")
    for c, v in u["per_currency"].items():
        a(f"| {c} | {v['first_base_row']} / {v['last_base_row']} | {v['first_complete_row']} / {v['last_complete_row']} |")
    a("")
    a("NZD: its rate observations end 2024-12, so its last row is 2025-01 (the carry income of that row uses the 2024-12 observation) and it is dropped from 2025-02 (amendment A2 in the source).  EUR enters in 1999 (8 currencies before), and has complete predictors from the row shown above (the BIS euro-area REER and its 60-month window).")
    a("")
    a("## Deflated Sharpe ratio (report-only)")
    a("")
    a(f"Trials = {r['n_trials_registry']} (every gate in `results/gate_registry.csv` at run time, N/A rows excluded); trial Sharpe variance from the model's {NULL_DRAWS} random books.")
    a("")
    a("| Model | net Sharpe (annualised) | SR0 (annualised) | DSR |")
    a("|---|---|---|---|")
    for m in MODELS:
        d = r["models"][m]["dsr"]
        a(f"| {m} | {_f(r['models'][m]['net_sharpe'])} | {_f(d['sr0_annualised'])} | {d['dsr']:.3f} |")
    a("")
    a("## Predictor importance over time (report-only)")
    a("")
    a("Share of total importance per predictor, averaged over the refits in each third of the OOS years (EN: |standardised coefficient|, products credited to both parents; GB: permutation importance on the training rows).")
    for m in MODELS:
        im = r["models"][m]["importance"]
        if not im:
            continue
        a("")
        a(f"**{m}**")
        a("")
        a("| Predictor | " + " | ".join(im["third_years"]) + " | all |")
        a("|---|" + "---|" * (len(im["third_years"]) + 1))
        for f in FEATURES:
            a(f"| {f} | " + " | ".join(f"{t.get(f, 0):.3f}" for t in im["share_by_third"]) + f" | {im['share_all_years'].get(f, 0):.3f} |")
    a("")
    a("## Fits")
    a("")
    for m in MODELS:
        lg = r["models"][m]["fit_log"]
        if m == "EN":
            zero = sum(1 for x in lg if x.get("n_nonzero_cross_section", 1) == 0)
            a(f"- EN refits with NO non-zero coefficient on any currency-specific predictor or product (only a global predictor and the intercept, so every currency gets the same predicted return, the ranking is tied and no position is held): {zero} of {len(lg)}.  [Report-only line added after the first run; no gate, rule or number changed.]")
        a(f"- {m}: {len(lg)} annual refits, training rows {lg[0]['train_rows']} to {lg[-1]['train_rows']}; years without a fit: {sum(1 for x in lg if x['note'])}." + (f"  EN alpha median {np.median([x['alpha'] for x in lg if 'alpha' in x]):.4f}, non-zero coefficients median {int(np.median([x['n_nonzero'] for x in lg if 'n_nonzero' in x]))} of 41." if m == "EN" else ""))
    a("")
    a("## Caveats stated in the pre-registration")
    a("")
    a("- FX prices are FRED H.10 noon buying rates, not the closes Study 9 used; H.10 has no euro series before 1999.")
    a("- REER is the BIS narrow index fetched live from BIS and saved under `results/study28/raw/reer`; BIS revises history, and the saved file is what a re-run reads.")
    a("- Missing predictors are set to 0 in TRAINING rows only (REER before 1999, the commodity index before 1992); OOS rows need complete predictors.")
    a("- Study 13a swap caveat as stated above; no financing is charged beyond the mark-up and the carry income.")
    a("- The first 12 OOS rows run at vol-target scale 1.0 for every portfolio (models, benchmarks, random books).")
    return "\n".join(L) + "\n"


def readme_status(repo: str) -> str:
    p = os.path.join(repo, OUT_DIR, "results.json")
    if not os.path.exists(p):
        return "Study 28 (smart carry): not yet run."
    r = json.load(open(p, encoding="utf-8"))
    cells = []
    for m in MODELS:
        x = r["models"][m]
        cells.append(f"{m} {x['verdict']} (net Sharpe {x['net_sharpe']:+.3f} vs plain carry {x['b1_net_sharpe']:+.3f}; " + ", ".join(f"{k} {'PASS' if x['gates'][k] else 'FAIL'}" for k in GATES) + ")")
    return f"Study 28 (smart carry: elastic net and gradient-boosted predictors of G10 currency excess returns, OOS {OOS_START} to {r['sample_end']}, `{OUT_DIR}/FINDINGS.md`): study verdict {r['study_verdict']}; " + "; ".join(cells)


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items() if not str(k).startswith("_")}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, np.floating):
        return float(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def main() -> None:
    os.chdir(REPO)
    refresh = "--refresh" in sys.argv
    res = run_all(refresh)
    out = os.path.join(REPO, OUT_DIR)
    os.makedirs(out, exist_ok=True)
    clean = _clean(res)
    json.dump(clean, open(os.path.join(out, "results.json"), "w", encoding="utf-8"), indent=1, default=str)
    res["_series"].to_csv(os.path.join(out, "oos_monthly_returns.csv"), index_label="month")
    for m in MODELS:
        pd.DataFrame(res["_imp_" + m]).to_csv(os.path.join(out, f"importance_{m}.csv"), index=False)
    open(os.path.join(out, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render(clean))
    print(readme_status(REPO))


if __name__ == "__main__":
    main()
