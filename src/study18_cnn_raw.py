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
# IMPLEMENTATION (added after the constants were committed in ebdfc82 and revised once in 4c131f2)
import hashlib
import shutil
import importlib
import json
import tempfile

import numpy as np
import pandas as pd

sys.path.insert(0, SRC)
from numpy.lib.stride_tricks import sliding_window_view  # noqa: E402
from study15_cot import marginal_str, month_thirds, sharpe_d  # noqa: E402,F401  (shared Study 15 helpers)
from study17_candlestick import (asof_d1, consec_from, d1_features, daily, load_bars,  # noqa: E402
                                 load_financing, price_day, price_trades)

OUT_DIR = os.path.join("results", "study18")
CACHE_DIR = os.path.join(OUT_DIR, "cache")           # git-ignored
DATA_DIR = os.environ.get("AI_FOREX_DATA_DIR", os.path.join(REPO, "data", "study17_demo"))
AMENDMENTS = [           # dated; outside the constants block; none of these changes a constant or a gate
    ("2026-12-15", "Architecture revision, recorded here at the user's request. The pre-commit reference for the freeze test is "
     "`4c131f2` (CNN with a last-step read-out, 7,649 parameters), NOT the first constants commit `ebdfc82` (pooling only, 6,113 "
     "parameters). The revision was made before any model was trained on market data and before any result existed. Reason: the "
     "implementation's learnability test (a synthetic pattern in the last two bars of the window) reached only 0.468 accuracy with the "
     "pooling-only network, because global average/max pooling is translation-invariant and cannot tell the newest bars from old ones, "
     "which is unsuitable for a next-4-bar target. With the read-out the same test passes. Gates, windows, recipe, costs unchanged."),
    ("2026-12-15", "Orchestration only (no constant, gate or design change): the first full run was killed at 140/189 CNN window tasks "
     "by a low-memory stop (11 worker processes each holding its own copy of the arrays; nothing had been saved). The re-run uses 4 "
     "workers, torch.set_num_threads(1) per worker, sample arrays written once to .npy and memory-mapped by the workers, and one result "
     "file per (instrument, window, seed) written atomically as it finishes, so a restart skips finished tasks. A test checks that an "
     "interrupted-then-resumed run is identical to an uninterrupted one."),
    ("2026-12-15", "BUG FIX, first complete run INVALID and discarded. The first full run reported all four gates passing (CNN median "
     "out-of-sample accuracy 0.71, fleet net Sharpe +26.7, against a null p95 of +0.72) while the XGBoost baseline sat at 0.50 -- an "
     "implausible result that was checked before being reported. Cause: main() loaded the H4 bars with study17_candlestick.load_bars(t, 'H4'), "
     "which only distinguishes H1 and returns the D1 file for any other kind. The 'H4' branch therefore received daily bars under the 4-hour "
     "completion rule, i.e. the still-forming current day (including prices after the entry time). Fix: load_h4() reads the real *_H4.csv, "
     "build_samples() now refuses inputs whose median bar spacing is not 1h/4h/24h, and the cache signature includes a checksum of the H4 "
     "inputs. No constant, gate or design element was changed; the leaky results were deleted and are not used anywhere. The earlier unit "
     "tests missed it because they pass the three frames to build_samples directly; new tests cover the loader and the spacing guard."),
]
COST_PIPS = {k: RT_COST_POINTS[k] / PIP_POINTS for k in INSTRUMENTS}
XGB_PARAMS = dict(n_estimators=100, max_depth=4, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
                  eval_metric="logloss", verbosity=0, n_jobs=1)


# --------------------------------------------------------------------------- samples ---------------
class Samples:
    """All valid samples of one instrument.  Row i = signal bar t_i; arrays are aligned."""

    def __init__(self, ticker, **kw):
        self.ticker = ticker
        self.__dict__.update(kw)

    def __len__(self):
        return len(self.y)


def _norm(p: np.ndarray, ref: np.ndarray, sigma: np.ndarray) -> np.ndarray:
    return (np.log(p / ref[:, None]) / sigma[:, None]).astype(np.float32)


def _tf_gather(df: pd.DataFrame, bar_seconds: int, T: pd.DatetimeIndex, n_bars: int):
    """Row positions of the last bar COMPLETED at T (bar open + bar_seconds <= T); ok mask for n_bars of history."""
    comp = df.index + pd.Timedelta(seconds=bar_seconds)
    pos = comp.searchsorted(T, side="right") - 1
    ok = pos >= n_bars - 1
    return pos, ok


def load_h4(ticker: str, data_dir: str) -> pd.DataFrame:
    """The real H4 file.  (study17_candlestick.load_bars only knows H1 and D1 and silently returns the D1 file for
    any other kind -- using it for H4 fed daily bars to the H4 branch; see the 2026-12-15 amendment.)"""
    p = os.path.join(data_dir, f"{ticker}_H4.csv")
    df = pd.read_csv(p, parse_dates=["time"]).drop_duplicates("time").sort_values("time").set_index("time")
    return df[["Open", "High", "Low", "Close"]].astype(float).iloc[:-1]          # last row = bar still forming


def _check_spacing(df: pd.DataFrame, hours: float, name: str) -> None:
    med = float(np.median(np.diff(df.index.values).astype("timedelta64[s]").astype(float))) / 3600.0
    if abs(med - hours) > 1e-9:
        raise ValueError(f"{name} bars have median spacing {med} h, expected {hours} h (wrong file?)")


def build_samples(ticker: str, h1: pd.DataFrame, h4: pd.DataFrame, d1: pd.DataFrame) -> Samples:
    """Raw-OHLC samples; every input uses only information completed at the decision time T = open of bar t+1."""
    _check_spacing(h1, 1, "H1")
    _check_spacing(h4, 4, "H4")
    _check_spacing(d1, 24, "D1")
    times = h1.index
    n = len(h1)
    O, H, L, C = (h1[c].values.astype(float) for c in ("Open", "High", "Low", "Close"))
    ar = np.arange(n)
    ok_run = consec_from(times, HOLD_BARS + 1)
    gaps = np.zeros(n)
    gaps[1:] = np.diff(times.values).astype("timedelta64[s]").astype(float) / 3600.0
    r = np.full(n, np.nan)
    r[1:] = np.log(C[1:] / C[:-1])
    sigma = pd.Series(r).rolling(H1_BARS).std().values                    # ddof=1, the last H1_BARS returns
    gmax = pd.Series(gaps).rolling(H1_BARS).max().values                  # gaps among bars t-H1_BARS .. t
    cand = np.flatnonzero(ok_run & (ar >= H1_BARS) & np.isfinite(sigma) & (sigma > 0) & (gmax <= MAX_INPUT_GAP_H))
    cand = cand[cand + HOLD_BARS < n]
    T = times[cand + 1]
    pos4, ok4 = _tf_gather(h4, H4_BAR_SECONDS, T, H4_BARS)
    posd, okd = _tf_gather(d1, D1_BAR_SECONDS, T, D1_BARS)
    vol = asof_d1(d1_features(d1), T)["vol"].values
    keep = ok4 & okd & np.isfinite(vol) & (vol > 0)
    cand, T, pos4, posd, vol = cand[keep], T[keep], pos4[keep], posd[keep], vol[keep]
    ref, sg = C[cand], sigma[cand]

    def wnd(a):                                                            # window ends at bar t
        return sliding_window_view(a, H1_BARS)[cand - H1_BARS + 1]

    X1 = np.stack([_norm(wnd(a), ref, sg) for a in (O, H, L, C)], axis=1)

    def gather(df, pos, k):
        return np.stack([df[c].values.astype(float)[pos[:, None] + np.arange(-k + 1, 1)] for c in ("Open", "High", "Low", "Close")], axis=1)

    o4, od = gather(h4, pos4, H4_BARS), gather(d1, posd, D1_BARS)
    X4 = np.stack([_norm(o4[:, k], ref, sg) for k in range(N_CHANNELS)], axis=1)
    XD = np.stack([_norm(od[:, k], ref, sg) for k in range(N_CHANNELS)], axis=1)
    entry, exit_ = O[cand + 1], C[cand + HOLD_BARS]
    return Samples(ticker, times=times[cand], entry_time=T,
                   exit_ts=times[cand + HOLD_BARS] + pd.Timedelta(seconds=BAR_SECONDS),
                   entry_open=entry, exit_close=exit_, y=(exit_ / entry - 1.0 > 0).astype(np.int64),
                   size=np.minimum(RISK_PER_POSITION / vol, MAX_POSITION), X=(X1, X4, XD))


# --------------------------------------------------------------------------- walk-forward -----------
def make_windows(t_last: pd.Timestamp) -> list:
    """[(k, train_start, train_end, test_end)] -- complete test windows only."""
    anchor, out, k = pd.Timestamp(WF_ANCHOR), [], 0
    while True:
        ts = anchor + pd.DateOffset(months=STEP_MONTHS * k)
        te = ts + pd.DateOffset(months=TRAIN_MONTHS)
        xe = te + pd.DateOffset(months=TEST_MONTHS)
        if xe > t_last:
            return out
        out.append((k, ts, te, xe))
        k += 1


def split_window(times: pd.DatetimeIndex, ts, te, xe):
    """(fit_idx, val_idx, test_idx) sample indices; purge = PURGE_BARS samples before the test window and
    between the fitting and validation sets."""
    tr = np.flatnonzero((times >= ts) & (times < te))
    tr = tr[:max(len(tr) - PURGE_BARS, 0)]
    n_val = int(VAL_FRAC * len(tr))
    val = tr[len(tr) - n_val:]
    fit = tr[:max(len(tr) - n_val - PURGE_BARS, 0)]
    test = np.flatnonzero((times >= te) & (times < xe))
    return fit, val, test


# --------------------------------------------------------------------------- model ------------------
def build_model():
    import torch
    from torch import nn

    class Branch(nn.Module):
        def __init__(self):
            super().__init__()
            self.c1 = nn.Conv1d(N_CHANNELS, CONV_CHANNELS, CONV_KERNEL, padding=CONV_KERNEL // 2)
            self.c2 = nn.Conv1d(CONV_CHANNELS, CONV_CHANNELS, CONV_KERNEL, padding=CONV_KERNEL // 2)

        def forward(self, x):
            h = torch.relu(self.c2(torch.relu(self.c1(x))))
            return torch.cat([h.mean(dim=2), h.amax(dim=2), h[:, :, -1]], dim=1)

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.b1, self.b4, self.bd = Branch(), Branch(), Branch()
            self.head = nn.Sequential(nn.Dropout(DROPOUT), nn.Linear(9 * CONV_CHANNELS, HEAD_HIDDEN), nn.ReLU(),
                                      nn.Linear(HEAD_HIDDEN, 1))

        def forward(self, x1, x4, xd):
            return self.head(torch.cat([self.b1(x1), self.b4(x4), self.bd(xd)], dim=1)).squeeze(1)

    return Net()


def n_params(model) -> int:
    return int(sum(p.numel() for p in model.parameters()))


def train_one(Xf, yf, Xv, yv, Xt, seed: int):
    """Fit one model (fixed recipe) -> (p_test float64, train_acc, val_acc, epochs_run, best_epoch)."""
    import torch
    torch.set_num_threads(1)
    torch.manual_seed(seed)
    model = build_model()
    opt = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE, weight_decay=WEIGHT_DECAY)
    bce = torch.nn.BCEWithLogitsLoss()
    tf, tv = [torch.from_numpy(x) for x in Xf], [torch.from_numpy(x) for x in Xv]
    yft, yvt = torch.from_numpy(yf.astype(np.float32)), torch.from_numpy(yv.astype(np.float32))
    n, best, best_state, bad, best_ep, ep = len(yf), float("inf"), None, 0, 0, 0
    for ep in range(MAX_EPOCHS):
        model.train()
        perm = torch.randperm(n)
        for i in range(0, n, BATCH_SIZE):
            b = perm[i:i + BATCH_SIZE]
            opt.zero_grad()
            bce(model(*[x[b] for x in tf]), yft[b]).backward()
            opt.step()
        model.eval()
        with torch.no_grad():
            vl = float(bce(model(*tv), yvt))
        if vl < best - 1e-12:
            best, bad, best_ep = vl, 0, ep
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= PATIENCE:
                break
    model.load_state_dict(best_state)
    model.eval()

    def prob(X):
        out = []
        with torch.no_grad():
            for i in range(0, len(X[0]), 4096):
                out.append(torch.sigmoid(model(*[torch.from_numpy(x[i:i + 4096]) for x in X])).numpy())
        return np.concatenate(out).astype(np.float64) if out else np.zeros(0)

    return (prob(Xt), float(((prob(Xf) > 0.5) == (yf == 1)).mean()), float(((prob(Xv) > 0.5) == (yv == 1)).mean()),
            ep + 1, best_ep + 1)


def _atomic_save(path: str, **arrays) -> None:
    """Write-then-rename so a killed process never leaves a half-written file that looks finished."""
    tmp = path + ".tmp.npz"
    np.savez(tmp, **arrays)
    os.replace(tmp, path)


def _atomic_npy(path: str, arr: np.ndarray) -> None:
    tmp = path + ".tmp.npy"
    np.save(tmp, np.ascontiguousarray(arr))
    os.replace(tmp, path)


def _cnn_job(adir: str, seed: int, fit, val, test, outp: str) -> str:
    """One task = (instrument, window, seed).  Arrays are memory-mapped from adir; the result goes to outp."""
    if os.path.exists(outp):
        return outp
    import torch
    torch.set_num_threads(1)
    X = [np.load(os.path.join(adir, f"{n}.npy"), mmap_mode="r") for n in ("X1", "X4", "XD")]
    y = np.load(os.path.join(adir, "y.npy"), mmap_mode="r")
    sub = lambda ii: tuple(np.ascontiguousarray(x[ii]) for x in X)          # noqa: E731
    p, tra, vaa, ep, _ = train_one(sub(fit), np.asarray(y[fit]), sub(val), np.asarray(y[val]), sub(test), seed)
    _atomic_save(outp, p=p, train_acc=tra, val_acc=vaa, epochs=ep)
    return outp


def _xgb_job(adir: str, seed: int, tr, te, outp: str) -> str:
    if os.path.exists(outp):
        return outp
    from xgboost import XGBClassifier
    bf = np.load(os.path.join(adir, "bf.npy"), mmap_mode="r")
    y = np.load(os.path.join(adir, "y.npy"), mmap_mode="r")
    Xf, yf = np.asarray(bf[tr]), np.asarray(y[tr])
    m = XGBClassifier(**XGB_PARAMS, random_state=seed).fit(Xf, yf)
    _atomic_save(outp, p=m.predict_proba(np.asarray(bf[te]))[:, 1], train_acc=float((m.predict(Xf) == yf).mean()))
    return outp


# --------------------------------------------------------------------------- baseline features -------
def baseline_features(ticker: str, h1: pd.DataFrame) -> pd.DataFrame:
    """The repo's XGBoost feature set for this instrument: 02_multiframe_feature_engineering.process_h1 on the
    same H1 bars, resolved and gap-masked exactly as execution_study does."""
    old, tmp = os.getcwd(), tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmp, "data"))
        h1.rename_axis("time").to_csv(os.path.join(tmp, "data", f"{ticker}_H1.csv"))
        os.chdir(tmp)
        df = importlib.import_module("02_multiframe_feature_engineering").process_h1(ticker)
    finally:
        os.chdir(old)
    import execution_study as es
    feats = es._resolve_features(df)
    df = df.dropna(subset=feats)
    df, _, _ = es._mask_gap_bars(df, es.GAP_MASK_MIN_H, es._max_feature_lookback(feats), ticker)
    return df[feats]


# --------------------------------------------------------------------------- trades and statistics ----
def signals(p: np.ndarray) -> np.ndarray:
    """+1 long if p > P_FLAT_HIGH, -1 short if p < P_FLAT_LOW, else 0 (the bounds themselves are flat)."""
    return np.where(p > P_FLAT_HIGH, 1.0, np.where(p < P_FLAT_LOW, -1.0, 0.0))


def trades_for(S: Samples, idx: np.ndarray, p: np.ndarray, label: str) -> pd.DataFrame:
    d = signals(p)
    sel = d != 0
    i = idx[sel]
    return pd.DataFrame({"ticker": S.ticker, "pattern": label, "direction": d[sel], "entry_time": S.entry_time[i],
                         "exit_ts": S.exit_ts[i], "entry_open": S.entry_open[i], "exit_close": S.exit_close[i], "size": S.size[i]})


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return float("nan"), float("nan")
    ph = k / n
    den = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / den
    h = z * np.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / den
    return float(c - h), float(c + h)


def _med(x) -> float:
    x = np.asarray(x, float)
    return float(np.nanmedian(x)) if np.isfinite(x).any() else float("nan")


def seed_stats(trades_by_seed: list, idx: pd.DatetimeIndex) -> dict:
    """Per-seed fleet and per-instrument statistics on the out-of-sample weekday index."""
    thirds = month_thirds(idx)
    out = {"gross_sh": [], "net_sh": [], "sub_net": [], "sub_gross": [], "pips": [], "n": [], "gross": [], "net": []}
    for tr in trades_by_seed:
        g, n = daily(tr, "gross", idx), daily(tr, "net", idx)
        out["gross"].append(g)
        out["net"].append(n)
        out["gross_sh"].append(sharpe_d(g))
        out["net_sh"].append(sharpe_d(n))
        out["sub_net"].append([sharpe_d(n[t]) for t in thirds])
        out["sub_gross"].append([sharpe_d(g[t]) for t in thirds])
        out["pips"].append({t: (float(tr.loc[tr["ticker"] == t, "gross_pips"].mean()) if (tr["ticker"] == t).any() else float("nan")) for t in INSTRUMENTS})
        out["n"].append({t: int((tr["ticker"] == t).sum()) for t in INSTRUMENTS})
    return out


def null_sharpes(S_by: dict, oos_idx: dict, counts: list, idx: pd.DatetimeIndex) -> np.ndarray:
    """Random-entry null (see GATE S4).  counts[s][ticker] = (n_long, n_short) of seed s."""
    rng = np.random.default_rng(PERM_SEED)
    prep = {}
    for t, S in S_by.items():
        i = oos_idx[t]
        if len(i) == 0:
            continue
        day = price_day(pd.Series(S.exit_ts[i]))
        pos = idx.searchsorted(day.values)
        okk = pos < len(idx)
        prep[t] = (np.where(okk, pos, 0), (S.size[i] * (S.exit_close[i] / S.entry_open[i] - 1.0)) * okk)
    out = np.empty(PERM_RUNS)
    for k in range(PERM_RUNS):
        cs, d = counts[k % N_SEEDS], np.zeros(len(idx))
        for t, (pos, unit) in prep.items():
            nl, ns = cs.get(t, (0, 0))
            m = min(nl + ns, len(pos))
            if m == 0:
                continue
            pick = rng.choice(len(pos), size=m, replace=False)
            sgn = np.concatenate([np.ones(min(nl, m)), -np.ones(m - min(nl, m))])
            d += np.bincount(pos[pick], weights=unit[pick] * sgn, minlength=len(idx))
        out[k] = sharpe_d(d)
    return out


def evaluate(st: dict, null: np.ndarray) -> dict:
    s1 = {}
    for t in INSTRUMENTS:
        e, n = _med([x[t] for x in st["pips"]]), _med([x[t] for x in st["n"]])
        s1[t] = {"edge_pips": e, "cost_pips": COST_PIPS[t], "n_trades": n,
                 "pass": bool(np.isfinite(e) and n >= GATE_S1_MIN_TRADES and e > COST_PIPS[t])}
    n_pass = sum(v["pass"] for v in s1.values())
    gs, ns = _med(st["gross_sh"]), _med(st["net_sh"])
    sub = [_med([x[j] for x in st["sub_net"]]) for j in range(N_SUBPERIODS)]
    n_pos = int(sum(bool(x > 0) for x in sub))
    fin = null[np.isfinite(null)]
    p95 = float(np.percentile(fin, GATE_S4_PERCENTILE)) if len(fin) else float("nan")
    gates = {
        "S1": {"value": n_pass, "pass": bool(n_pass >= GATE_S1_MIN_INSTRUMENTS),
               "rule": f"gross edge/trade > cost/trade on >= {GATE_S1_MIN_INSTRUMENTS}/{N_INSTRUMENTS} instruments", "per_instrument": s1},
        "S2": {"value": ns, "pass": bool(ns > GATE_S2_NET_SHARPE), "rule": f"fleet net Sharpe > {GATE_S2_NET_SHARPE}"},
        "S3": {"value": n_pos, "pass": bool(n_pos >= GATE_S3_MIN_POSITIVE_SUBPERIODS),
               "rule": f"net Sharpe > 0 in >= {GATE_S3_MIN_POSITIVE_SUBPERIODS}/{N_SUBPERIODS} sub-periods", "sub_net": sub},
        "S4": {"value": gs, "pass": bool(np.isfinite(gs) and gs > p95),
               "rule": f"median-seed gross Sharpe > {GATE_S4_PERCENTILE}th pct of null ({PERM_RUNS} runs)", "null_p95": p95,
               "null_median": float(np.nanmedian(null)) if len(fin) else float("nan"),
               "pctile_of_strategy": float((fin < gs).mean() * 100) if len(fin) and np.isfinite(gs) else float("nan")},
    }
    killed = any(not gates[k]["pass"] for k in GATES_THAT_KILL)
    return {"gates": gates, "killed": killed, "all_pass": all(v["pass"] for v in gates.values()),
            "gross_sharpe": gs, "net_sharpe": ns}


def verdict_text(ev: dict) -> str:
    if ev["killed"]:
        why = ", ".join(f"{k} ({ev['gates'][k]['rule']}: {ev['gates'][k]['value']:.3f})" for k in GATES_THAT_KILL if not ev["gates"][k]["pass"])
        return f"KILLED -- closing-rule gate(s) failed: {why}. Nothing further will be built."
    if ev["all_pass"]:
        return "ALL FOUR SCREEN GATES PASS. Nothing further is built; the owner decides on a full study."
    return "S1 and S4 pass but S2 and/or S3 fail: not killed by the closing rule, but not a pass; owner to decide."


def readme_status(repo: str) -> str:
    p = os.path.join(repo, OUT_DIR, "results.json")
    if not os.path.exists(p):
        return "Study 18 (raw-price 1D CNN walk-forward screen): not yet run."
    r = json.load(open(p, encoding="utf-8"))
    g = r["eval"]["gates"]
    gs = ", ".join(f"{k} {'PASS' if g[k]['pass'] else 'FAIL'}" for k in GATES)
    return (f"Study 18 (raw-price 1D CNN one-screen test, `{OUT_DIR.replace(os.sep, '/')}/FINDINGS.md`): "
            f"median-seed gross Sharpe {r['eval']['gross_sharpe']:+.3f}, net {r['eval']['net_sharpe']:+.3f}; {gs} -- "
            f"{'idea KILLED' if r['eval']['killed'] else 'not killed'}")


# --------------------------------------------------------------------------- orchestration ------------
def _cfg_sig(n_samples: dict) -> str:
    keys = ["H1_BARS", "H4_BARS", "D1_BARS", "HOLD_BARS", "MAX_EPOCHS", "BATCH_SIZE", "LEARNING_RATE", "WEIGHT_DECAY", "VAL_FRAC",
            "PATIENCE", "SEEDS", "WF_ANCHOR", "TRAIN_MONTHS", "TEST_MONTHS", "STEP_MONTHS", "PURGE_BARS", "MIN_TRAIN_SAMPLES",
            "DROPOUT", "CONV_CHANNELS", "HEAD_HIDDEN"]
    return hashlib.sha1(json.dumps([[k, repr(globals()[k])] for k in keys] + [sorted(n_samples.items())]).encode()).hexdigest()[:12]


N_WORKERS = 4        # orchestration setting (not a design constant): CNN processes in parallel


def run_models(S_by: dict, h1s: dict, n_jobs: int = N_WORKERS, use_cache: bool = True) -> dict:
    """Train/predict CNN and XGBoost over all instruments, windows and seeds.  Every (model, instrument, window,
    seed) result is written to its own file as soon as it finishes; a restart skips files that already exist.
    Sample arrays are written once to .npy and memory-mapped by the workers.  Returns per model, per ticker:
    {'idx': OOS sample indices, 'p': (N_SEEDS, n_oos), 'win': per-window records}."""
    from joblib import Parallel, delayed
    root = os.path.join(CACHE_DIR, _cfg_sig({t: [len(S), round(float(S.X[1].sum(dtype=float)), 3)] for t, S in S_by.items()}))
    if not use_cache:
        shutil.rmtree(root, ignore_errors=True)
    os.makedirs(root, exist_ok=True)
    plans, bf, okb, adir = {}, {}, {}, {}
    for t, S in S_by.items():
        plans[t] = []
        for (k, ts, te, xe) in make_windows(S.times[-1] + pd.Timedelta(seconds=BAR_SECONDS)):
            fit, val, test = split_window(S.times, ts, te, xe)
            if len(fit) < MIN_TRAIN_SAMPLES or len(test) == 0 or len(np.unique(S.y[fit])) < 2 or len(val) == 0:
                continue
            plans[t].append((k, fit, val, test))
        adir[t] = os.path.join(root, "arrays", t)
        os.makedirs(adir[t], exist_ok=True)
        for name, arr in (("X1", S.X[0]), ("X4", S.X[1]), ("XD", S.X[2]), ("y", S.y)):
            if not os.path.exists(os.path.join(adir[t], f"{name}.npy")):
                _atomic_npy(os.path.join(adir[t], f"{name}.npy"), arr)
        if not os.path.exists(os.path.join(adir[t], "bf.npy")):
            _atomic_npy(os.path.join(adir[t], "bf.npy"), baseline_features(t, h1s[t]).reindex(S.times).values)
        bfv = np.load(os.path.join(adir[t], "bf.npy"), mmap_mode="r")
        okb[t] = np.isfinite(np.asarray(bfv)).all(axis=1)
        del bfv
    tdir = os.path.join(root, "tasks")
    os.makedirs(tdir, exist_ok=True)
    out = lambda m, t, k, s: os.path.join(tdir, f"{m}_{t}_{k:03d}_{s}.npz")     # noqa: E731
    jobs_c, jobs_x, xplan = [], [], {}
    for t, S in S_by.items():
        for (k, fit, val, test) in plans[t]:
            for s in SEEDS:
                if not os.path.exists(out("cnn", t, k, s)):
                    jobs_c.append(delayed(_cnn_job)(adir[t], s, fit, val, test, out("cnn", t, k, s)))
            tr = np.concatenate([fit, val])
            tr, te_ = tr[okb[t][tr]], test[okb[t][test]]
            if len(tr) >= MIN_TRAIN_SAMPLES and len(te_) and len(np.unique(S.y[tr])) == 2:
                xplan[(t, k)] = te_
                for s in SEEDS:
                    if not os.path.exists(out("xgb", t, k, s)):
                        jobs_x.append(delayed(_xgb_job)(adir[t], s, tr, te_, out("xgb", t, k, s)))
    done = len(os.listdir(tdir))
    print(f"  task files already present: {done}; CNN tasks to run: {len(jobs_c)}; XGB tasks to run: {len(jobs_x)}", flush=True)
    if jobs_c:
        Parallel(n_jobs=n_jobs, backend="loky", verbose=5 if n_jobs > 1 else 0)(jobs_c)
    if jobs_x:
        Parallel(n_jobs=n_jobs, backend="threading")(jobs_x)
    res = {"cnn": {}, "xgb": {}}
    for model in ("cnn", "xgb"):
        for t, S in S_by.items():
            idxs, ps, win = [], [], []
            for (k, fit, val, test) in plans[t]:
                te_ = test if model == "cnn" else xplan.get((t, k))
                if te_ is None:
                    continue
                zs = [np.load(out(model, t, k, s)) for s in SEEDS]
                p = np.stack([z["p"] for z in zs])
                idxs.append(te_)
                ps.append(p)
                win.append({"k": int(k), "n_test": int(len(te_)), "train_acc": [float(z["train_acc"]) for z in zs],
                            "test_acc": [float(((p[i] > 0.5) == (S.y[te_] == 1)).mean()) for i in range(len(SEEDS))],
                            "epochs": [int(z["epochs"]) for z in zs] if model == "cnn" else None})
            if idxs:
                res[model][t] = {"idx": np.concatenate(idxs), "p": np.concatenate(ps, axis=1), "win": win}
    return res


def run_study(S_by: dict, res: dict, carry_sig, markup_pa: float) -> dict:
    """Pure function of samples + predictions (testable on synthetic data)."""
    cnn_idx = {t: res["cnn"][t]["idx"] for t in S_by if t in res["cnn"]}
    if not cnn_idx:
        raise RuntimeError("no out-of-sample predictions")
    start = min(S_by[t].entry_time[i].min() for t, i in cnn_idx.items() if len(i)).normalize()
    end = max(price_day(pd.Series(S_by[t].exit_ts[i])).max() for t, i in cnn_idx.items() if len(i))
    idx = pd.bdate_range(start, end)
    out = {"idx": idx}
    for model in ("cnn", "xgb"):
        by_seed, counts, acc = [], [], {}
        for s in range(len(SEEDS)):
            frames = [trades_for(S_by[t], res[model][t]["idx"], res[model][t]["p"][s], model) for t in S_by if t in res[model]]
            tr = price_trades(pd.concat(frames, ignore_index=True), carry_sig, markup_pa)
            by_seed.append(tr)
            counts.append({t: (int(((tr["ticker"] == t) & (tr["direction"] > 0)).sum()), int(((tr["ticker"] == t) & (tr["direction"] < 0)).sum()))
                           for t in INSTRUMENTS})
        for t in S_by:
            if t in res[model]:
                y = S_by[t].y[res[model][t]["idx"]]
                accs = [float(((res[model][t]["p"][s] > 0.5) == (y == 1)).mean()) for s in range(len(SEEDS))]
                acc[t] = {"n": int(len(y)), "acc": _med(accs), "ci": wilson(int(round(_med(accs) * len(y))), len(y)),
                          "windows": res[model][t]["win"]}
        out[model] = {"stats": seed_stats(by_seed, idx), "counts": counts, "acc": acc, "trades": by_seed}
    null = null_sharpes({t: S_by[t] for t in cnn_idx}, cnn_idx, out["cnn"]["counts"], idx)
    out["null"] = null
    out["eval"] = evaluate(out["cnn"]["stats"], null)
    out["eval_xgb"] = evaluate(out["xgb"]["stats"], null)
    return out


def _acc_table(acc: dict) -> list:
    L = ["| Instrument | n OOS samples | accuracy (median seed) | 95% Wilson CI | CI excludes 50%? |", "|---|---|---|---|---|"]
    for t in INSTRUMENTS:
        if t in acc:
            a = acc[t]
            lo, hi = a["ci"]
            L.append(f"| {t} | {a['n']} | {a['acc']:.4f} | [{lo:.4f}, {hi:.4f}] | {'YES' if (lo > 0.5 or hi < 0.5) else 'no'} |")
    n = sum(a["n"] for a in acc.values())
    if n:
        k = int(round(sum(a["acc"] * a["n"] for a in acc.values())))
        lo, hi = wilson(k, n)
        L.append(f"| **all** | {n} | {k / n:.4f} | [{lo:.4f}, {hi:.4f}] | {'YES' if (lo > 0.5 or hi < 0.5) else 'no'} |")
    return L


def _overfit_table(acc: dict) -> list:
    L = ["| Instrument | windows | mean train acc | mean test acc | train - test | windows with test acc > 50% |", "|---|---|---|---|---|---|"]
    for t in INSTRUMENTS:
        if t in acc:
            w = acc[t]["windows"]
            tr = [_med(x["train_acc"]) for x in w]
            te = [_med(x["test_acc"]) for x in w]
            L.append(f"| {t} | {len(w)} | {np.mean(tr):.4f} | {np.mean(te):.4f} | {np.mean(tr) - np.mean(te):+.4f} | {sum(x > 0.5 for x in te)}/{len(te)} |")
    return L


def to_out(r: dict) -> dict:
    idx = r["idx"]

    def f(m):
        return {k: v for k, v in r[m]["stats"].items() if k not in ("gross", "net")}

    return {"meta": {"sample_start": str(idx[0].date()), "sample_end": str(idx[-1].date()), "n_days": int(len(idx)), "data_source": DATA_SOURCE},
            "eval": r["eval"], "eval_xgb": r["eval_xgb"], "cnn": {"stats": f("cnn"), "counts": r["cnn"]["counts"], "acc": r["cnn"]["acc"]},
            "xgb": {"stats": f("xgb"), "counts": r["xgb"]["counts"], "acc": r["xgb"]["acc"]},
            "null": {"p5": float(np.nanpercentile(r["null"], 5)), "p50": float(np.nanmedian(r["null"])),
                     "p95": r["eval"]["gates"]["S4"]["null_p95"], "p99": float(np.nanpercentile(r["null"], 99))}}


def render(o: dict) -> str:
    ev, g, m = o["eval"], o["eval"]["gates"], o["meta"]
    L = ["# Study 18 -- a small 1D CNN on raw price sequences (ONE SCREEN)", "",
         "Auto-generated by `src/study18_cnn_raw.py`; no hand-entered numbers. Gates were committed in `ebdfc82` before any result existed; the CNN architecture was revised once, before any model was trained on market data, in `4c131f2` (see DESIGN REVISION in the constants block).", "",
         f"Out-of-sample span: {m['sample_start']} .. {m['sample_end']} ({m['n_days']} weekdays). Instruments: {', '.join(INSTRUMENTS)}. "
         f"Walk-forward: train {TRAIN_MONTHS} months / test {TEST_MONTHS} months, rolling by {STEP_MONTHS}, {PURGE_BARS}-bar purge; "
         f"{N_SEEDS} seeds per window, median across seeds. Data: {m['data_source']}.", "",
         "## Verdict", "", verdict_text(ev), "", "| Gate | Rule | Result |", "|---|---|---|"]
    for k in GATES:
        v = g[k]
        val = {"S1": f"{v['value']}/{N_INSTRUMENTS}", "S3": f"{v['value']}/{N_SUBPERIODS}"}.get(k, f"{v['value']:+.3f}")
        extra = marginal_str(v["value"], GATE_S2_NET_SHARPE) if k == "S2" else ""
        if k == "S4":
            extra = f"; null p95 {v['null_p95']:+.3f}, null median {v['null_median']:+.3f}, strategy at {v['pctile_of_strategy']:.1f}th pct"
        L.append(f"| {k} | {v['rule']} | **{'PASS' if v['pass'] else 'FAIL'}** ({val}{extra}) |")
    L += ["", "### S1 per instrument (median over seeds)", "", "| Instrument | trades | gross edge pips/trade | cost pips/trade | pass |", "|---|---|---|---|---|"]
    for t, v in g["S1"]["per_instrument"].items():
        L.append(f"| {t} | {v['n_trades']:.0f} | {v['edge_pips']:+.3f} | {v['cost_pips']:.3f} | {'PASS' if v['pass'] else 'FAIL'} |")
    L += ["", "### Sub-periods (equal thirds by calendar month; median over seeds)", "", "| Sub-period | CNN net Sharpe |", "|---|---|"]
    L += [f"| {i} | {x:+.3f} |" for i, x in enumerate(g["S3"]["sub_net"], 1)]
    n = o["null"]
    L += ["", "## Report only (no gate)", "", f"- Random-entry null gross Sharpe: p5 {n['p5']:+.3f}, median {n['p50']:+.3f}, p95 {n['p95']:+.3f}, p99 {n['p99']:+.3f}.",
          f"- CNN median-seed fleet gross Sharpe {ev['gross_sharpe']:+.3f}, net {ev['net_sharpe']:+.3f}."]
    if o.get("eval_xgb"):
        ex = o["eval_xgb"]
        L.append(f"- XGBoost features baseline (same windows, target, rule): median-seed fleet gross Sharpe {ex['gross_sharpe']:+.3f}, net {ex['net_sharpe']:+.3f}.")
    L += ["", "### CNN vs XGBoost: gross edge per trade (pips, median over seeds) vs cost", "",
          "| Instrument | CNN trades | CNN gross pips | XGB trades | XGB gross pips | cost pips |", "|---|---|---|---|---|---|"]
    for t in INSTRUMENTS:
        cs, xs = o["cnn"]["stats"], o["xgb"]["stats"]
        L.append(f"| {t} | {_med([x[t] for x in cs['n']]):.0f} | {_med([x[t] for x in cs['pips']]):+.3f} | "
                 f"{_med([x[t] for x in xs['n']]):.0f} | {_med([x[t] for x in xs['pips']]):+.3f} | {o['eval']['gates']['S1']['per_instrument'].get(t, {'cost_pips': COST_PIPS[t]})['cost_pips']:.3f} |")
    L += ["", "### Out-of-sample accuracy vs 50% (all test samples; overlapping 4-bar targets make the interval optimistic)", "", "**CNN**", ""]
    L += _acc_table(o["cnn"]["acc"]) + ["", "**XGBoost baseline**", ""] + _acc_table(o["xgb"]["acc"])
    L += ["", "### Train vs test accuracy per window (mean over windows of the median-over-seeds accuracy)", "", "**CNN**", ""]
    L += _overfit_table(o["cnn"]["acc"]) + ["", "**XGBoost baseline**", ""] + _overfit_table(o["xgb"]["acc"])
    L += ["", "## Amendments (dated, after results)", ""] + ([f"- {d}: {t}" for d, t in AMENDMENTS] or ["- none"])
    L += ["", "## Limits and assumptions", "",
          f"- Data: {DATA_SOURCE}; prices, history depth and the server UTC offset may differ from the Study 13a broker; costs are the Study 13a measured values (median, charged in full per trade).",
          "- Each seed is an independent model; the gates use the median over 5 seeds. One design on one data set.",
          "- The 24-sample purge and next-bar-open entry remove the obvious label overlap; the accuracy confidence intervals ignore the overlap of successive 4-bar targets.",
          f"- Signals on successive hourly bars stack (no netting); costs are per trade. XAUUSD cost is ~{o['eval']['gates']['S1']['per_instrument'].get('XAUUSD', {'cost_pips': COST_PIPS.get('XAUUSD', float('nan'))})['cost_pips']:.1f} pips per trade.",
          "- NZD carry is 0 after its FRED series ended (2024-12); gold has no carry term; financing is negligible for a 4-hour hold.", ""]
    if o.get("bug30_note"):
        L[2:2] = [f"**{o['bug30_note']}**", ""]
    return "\n".join(L)


def main() -> None:
    os.chdir(REPO)
    h1s = {t: load_bars(t, "H1", DATA_DIR) for t in INSTRUMENTS}
    h4s = {t: load_h4(t, DATA_DIR) for t in INSTRUMENTS}
    d1s = {t: load_bars(t, "D1", DATA_DIR) for t in INSTRUMENTS}
    S_by = {t: build_samples(t, h1s[t], h4s[t], d1s[t]) for t in INSTRUMENTS}
    print({t: len(S) for t, S in S_by.items()}, flush=True)
    res = run_models(S_by, h1s)
    carry_sig, mk, _ = load_financing()
    r = run_study(S_by, res, carry_sig, mk)
    o = to_out(r)
    os.makedirs(OUT_DIR, exist_ok=True)
    json.dump(o, open(os.path.join(OUT_DIR, "results.json"), "w", encoding="utf-8"), indent=1, default=float)
    cols = {f"cnn_gross_s{s}": r["cnn"]["stats"]["gross"][s] for s in range(len(SEEDS))}
    cols.update({f"cnn_net_s{s}": r["cnn"]["stats"]["net"][s] for s in range(len(SEEDS))})
    cols.update({f"xgb_gross_s{s}": r["xgb"]["stats"]["gross"][s] for s in range(len(SEEDS))})
    pd.DataFrame(cols, index=r["idx"]).to_csv(os.path.join(OUT_DIR, "daily_returns.csv"))
    open(os.path.join(OUT_DIR, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render(o))
    print(verdict_text(r["eval"]))
    print(json.dumps({k: r["eval"]["gates"][k] for k in GATES if k != "S1"}, indent=1, default=float))


if __name__ == "__main__":
    main()
