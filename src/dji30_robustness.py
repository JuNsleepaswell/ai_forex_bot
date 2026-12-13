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
evidence that the gates preceded the results (the implementation below the constants was
added in a later commit).  Never edit a constant after results exist -- add a dated,
labelled amendment instead.

Usage:  python src/dji30_robustness.py   # writes results/dji30_robustness/
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import execution_study as es  # noqa: E402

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


# ===========================================================================
# IMPLEMENTATION (added after the constants were committed in 257214d)
# ===========================================================================

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TICK_FILES = ["data/broker_costs/ticks_DJI30_20260811_20260826.csv",
              "data/broker_costs/ticks_DJI30_20260812_20260827.csv"]
SWAP_FALLBACK_13A = {"swap_long": -7.38, "swap_short": -0.80, "swap_mode": 5,
                     "swap_rollover3days": None,
                     "source": "Study 13a FINDINGS.md (results/broker_costs), recorded 2026-08; "
                               "swap_rollover3days not recorded there"}
ANN = np.sqrt(24 * 252)


def _out(*p) -> str:
    return os.path.join(REPO, OUT_DIR, *p)


def _marginal(actual: float, gate: float) -> str:
    return es._marginal_str(actual, gate)


# ---------------------------------------------------------------- data ------
def load_oos(ticker: str) -> dict:
    gap = es.INDEX_GAP_MASK_H if ticker in es.EXP2B_INDEX_TICKERS else es.GAP_MASK_MIN_H
    o = es._collect_oos(ticker, es.N_ESTIMATORS, True, gap_min_h=gap)
    if o is None:
        raise RuntimeError(f"no OOS data for {ticker}")
    return o


class Series:
    """Per-seed signal / return matrices for one ticker's OOS predictions (best_h=1)."""

    def __init__(self, ood: dict, best_h: int = 1):
        p, pos = ood["probas"], ood["oos_df_pos"]
        c = ood["closes_full"]
        c1 = np.where(pos + 1 < len(c), c[np.minimum(pos + 1, len(c) - 1)], np.nan)
        lr = np.log(c1 / (c[pos] + 1e-12))
        self.valid = np.isfinite(lr)
        self.lr = lr[self.valid]
        full = pd.DatetimeIndex(ood["timestamps"])
        self.ts = full[self.valid]
        nxt = np.full(len(full), np.datetime64("NaT"), dtype="datetime64[ns]")
        fv = full.values
        for j in range(len(pos) - 1):
            if pos[j + 1] == pos[j] + 1:
                nxt[j] = fv[j + 1]
        self.next_ts = pd.DatetimeIndex(nxt[self.valid])
        self.unit = es._pip_size(ood["avg_close"]) / ood["avg_close"]    # log-return per pip
        self.sig = np.stack([es._proba_to_sigs(p[:, s], min_hold=best_h)[self.valid]
                             for s in range(p.shape[1])])               # (S, n)
        self.prev = np.concatenate([np.zeros((self.sig.shape[0], 1)), self.sig[:, :-1]], axis=1)
        self.turn = np.abs(self.sig - self.prev)

    def net(self, cost_pips: float) -> np.ndarray:
        return self.sig * self.lr - self.turn * self.unit * (cost_pips / 2.0)

    def gross(self) -> np.ndarray:
        return self.sig * self.lr


def sharpes(mat: np.ndarray) -> np.ndarray:
    return np.array([es._sharpe(r) for r in mat])


def med_sharpe(mat: np.ndarray) -> float:
    return float(np.median(sharpes(mat)))


# ------------------------------------------------------------- check 1 ------
def check1(series: dict) -> dict:
    rows = []
    for t in [TICKER] + SIBLINGS:
        S = series[t]
        c = MEASURED_COST_PIPS[t]
        rows.append({"ticker": t, "window": "full OOS", "cost_pips": c,
                     "net_sharpe": med_sharpe(S.net(c)), "gross_sharpe": med_sharpe(S.gross()),
                     "n_bars": len(S.lr), "start": str(S.ts[0].date()), "end": str(S.ts[-1].date())})
    d, u = series[TICKER], series["US500"]
    m = (u.ts >= d.ts[0]) & (u.ts <= d.ts[-1])
    c = MEASURED_COST_PIPS["US500"]
    rows.append({"ticker": "US500", "window": "DJI30-matched", "cost_pips": c,
                 "net_sharpe": med_sharpe(u.net(c)[:, m]), "gross_sharpe": med_sharpe(u.gross()[:, m]),
                 "n_bars": int(m.sum()), "start": str(u.ts[m][0].date()), "end": str(u.ts[m][-1].date())})
    sib = [r for r in rows if r["ticker"] in SIBLINGS]
    isolated = not any(r["net_sharpe"] > SIBLING_SHARPE_REF for r in sib)
    return {"rows": rows, "isolated": isolated}


# ------------------------------------------------------------- check 2 ------
def check2(S: Series) -> dict:
    c = MEASURED_COST_PIPS[TICKER]
    net = S.net(c)
    parts = np.array_split(np.arange(net.shape[1]), N_SUBPERIODS)
    sub = []
    for k, ix in enumerate(parts):
        sub.append({"sub_period": k + 1, "start": str(S.ts[ix[0]].date()), "end": str(S.ts[ix[-1]].date()),
                    "n_bars": len(ix), "net_sharpe": med_sharpe(net[:, ix])})
    yrs = []
    for y in sorted(set(S.ts.year)):
        ix = np.where(S.ts.year == y)[0]
        partial = bool(S.ts[ix[0]].month > 1 or S.ts[ix[-1]].month < 12)
        yrs.append({"year": int(y), "n_bars": len(ix), "partial": partial,
                    "net_sharpe": med_sharpe(net[:, ix])})
    n_pos = sum(r["net_sharpe"] > G2_SHARPE_MIN for r in sub)
    return {"sub": sub, "years": yrs, "n_positive": int(n_pos),
            "passed": bool(n_pos >= G2_MIN_POSITIVE_SUBPERIODS)}


# ------------------------------------------------------------- check 3 ------
def load_ticks() -> pd.DataFrame:
    frames = [pd.read_csv(os.path.join(REPO, f), parse_dates=["time_utc"]) for f in TICK_FILES]
    t = pd.concat(frames).drop_duplicates(subset=["time_utc", "bid", "ask"]).sort_values("time_utc")
    t["spread_pips"] = (t["ask"] - t["bid"]) / 0.01
    return t[t["spread_pips"] > 0]


def entry_hours(S: Series) -> np.ndarray:
    """Server hour-of-day at the bar CLOSE (= decision time) of every entry, pooled over seeds."""
    ent = (S.turn > 0) & (S.sig != 0)
    closes = S.ts + pd.Timedelta(hours=1)
    return np.concatenate([closes.hour.values[ent[s]] for s in range(ent.shape[0])])


def weighted_quantile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    o = np.argsort(values)
    v, w = values[o], weights[o]
    cw = np.cumsum(w) / w.sum()
    return float(v[min(int(np.searchsorted(cw, q / 100.0)), len(v) - 1)])


def signal_time_cost(ticks: pd.DataFrame, hours: np.ndarray) -> dict:
    t = ticks[(ticks.time_utc.dt.minute == 0) & (ticks.time_utc.dt.second < TICK_WINDOW_S)]
    h_t = t.time_utc.dt.hour.values
    share = pd.Series(hours).value_counts(normalize=True)
    have = set(int(h) for h in np.unique(h_t))
    use = {int(h): w for h, w in share.items() if int(h) in have}
    lost = float(sum(w for h, w in share.items() if int(h) not in have))
    wsum = sum(use.values())
    vals, wts = [], []
    for h, w in use.items():
        m = h_t == h
        vals.append(t.spread_pips.values[m])
        wts.append(np.full(int(m.sum()), (w / wsum) / m.sum()))
    vals, wts = np.concatenate(vals), np.concatenate(wts)
    return {"p50": weighted_quantile(vals, wts, 50), "p90": weighted_quantile(vals, wts, 90),
            "n_ticks": int(len(vals)), "hours_used": sorted(use),
            "share_signals_at_hours_without_ticks": lost,
            "tick_days": int(ticks.time_utc.dt.date.nunique()),
            "tick_range": f"{ticks.time_utc.min()} .. {ticks.time_utc.max()}",
            "all_tick_median_pips": float(np.median(ticks.spread_pips))}


def check3(S: Series, ticks: pd.DataFrame) -> dict:
    sc = signal_time_cost(ticks, entry_hours(S))
    sh50, sh90 = med_sharpe(S.net(sc["p50"])), med_sharpe(S.net(sc["p90"]))
    sc.update(sharpe_p50=sh50, sharpe_p90=sh90,
              passed=bool(sh50 > G3_SHARPE_MIN_P50 and sh90 > G3_SHARPE_MIN_P90),
              measured_session_median_pips=MEASURED_COST_PIPS[TICKER])
    return sc


# ------------------------------------------------------------- check 4 ------
# AMENDMENT 2026-12-14 (user decision, post-results): do NOT re-read swap from MT5; use the
# Study 13a recorded values.  The first run tried MT5 and the terminal was unreachable.
SWAP_REREAD_FROM_MT5 = False


def read_swap() -> dict:
    """Swap parameters.  With SWAP_REREAD_FROM_MT5 False (current decision) MT5 is never contacted."""
    if not SWAP_REREAD_FROM_MT5:
        d = dict(SWAP_FALLBACK_13A)
        d["source"] += ("; MT5 unavailable on the first run (terminal unreachable) and a re-read was "
                        "deliberately not performed (decision 2026-12-14)")
        return d
    try:
        import MetaTrader5 as mt5
        if not mt5.initialize():
            raise RuntimeError(f"mt5.initialize failed: {mt5.last_error()}")
        try:
            mt5.symbol_select(TICKER, True)
            i = mt5.symbol_info(TICKER)
            if i is None:
                raise RuntimeError("symbol_info returned None")
            return {"swap_long": float(i.swap_long), "swap_short": float(i.swap_short),
                    "swap_mode": int(i.swap_mode), "swap_rollover3days": int(i.swap_rollover3days),
                    "source": f"mt5.symbol_info({TICKER}) read {datetime.now():%Y-%m-%d %H:%M} (read-only)"}
        finally:
            mt5.shutdown()
    except Exception as e:                                    # noqa: BLE001
        d = dict(SWAP_FALLBACK_13A)
        d["source"] += f"; MT5 unavailable ({type(e).__name__}: {e})"
        return d


def rollover_weights(ts: pd.DatetimeIndex, next_ts: pd.DatetimeIndex, triple_day) -> np.ndarray:
    """Weighted number of rollovers each bar's return interval spans.

    Bar timestamp = open; interval i runs close(t_i)=t_i+1h -> close(t_{i+1})=t_{i+1}+1h.
    A rollover is a server midnight M with t_i+1h < M <= t_{i+1}+1h whose ENDING day
    (M - 1 day) has weekday in SWAP_CHARGED_WEEKDAYS; weight 3 if that weekday == triple_day.
    """
    w = np.zeros(len(ts))
    one_h, one_d = pd.Timedelta(hours=1), pd.Timedelta(days=1)
    for k in range(len(ts)):
        if pd.isna(next_ts[k]):
            continue
        a, b = ts[k] + one_h, next_ts[k] + one_h
        m = a.normalize() + one_d
        while m <= b:
            d = (m - one_d).weekday()
            if d in SWAP_CHARGED_WEEKDAYS:
                w[k] += 3.0 if (triple_day is not None and d == triple_day) else 1.0
            m += one_d
    return w


def trade_runs(sg: np.ndarray) -> list:
    """(start, end_exclusive) of every contiguous run of one non-zero direction."""
    runs, i, n = [], 0, len(sg)
    while i < n:
        if sg[i] == 0:
            i += 1
            continue
        j = i
        while j < n and sg[j] == sg[i]:
            j += 1
        runs.append((i, j))
        i = j
    return runs


def check4(S: Series, swap: dict) -> dict:
    assert swap["swap_mode"] == EXPECTED_SWAP_MODE, f"unexpected swap_mode {swap['swap_mode']}"
    triple = swap["swap_rollover3days"]
    triple_assumed = triple is None
    if triple_assumed:
        triple = 4      # Friday: documented assumption (value not recorded by Study 13a); labelled
    w = rollover_weights(S.ts, S.next_ts, triple)
    # MT5 mode 5: annual % of price; negative = debit.  Cost = log-return per weighted rollover.
    rate_long = -swap["swap_long"] / 100.0 / SWAP_YEAR_DAYS
    rate_short = -swap["swap_short"] / 100.0 / SWAP_YEAR_DAYS
    charge = np.where(S.sig > 0, rate_long, np.where(S.sig < 0, rate_short, 0.0)) * w[None, :]
    net0 = S.net(MEASURED_COST_PIPS[TICKER])
    net1 = net0 - charge
    n_tr, n_cr = [], []
    for s in range(S.sig.shape[0]):
        runs = trade_runs(S.sig[s])
        n_tr.append(len(runs))
        n_cr.append(sum(1 for a, b in runs if w[a:b].sum() > 0))
    sh0, sh1 = med_sharpe(net0), med_sharpe(net1)
    tot_pips = float(np.median(charge.sum(axis=1)) / S.unit)
    return {"swap": swap, "triple_day": int(triple), "triple_day_assumed": bool(triple_assumed),
            "sharpe_before": sh0, "sharpe_after": sh1, "passed": bool(sh1 > G4_SHARPE_MIN),
            "median_trades": float(np.median(n_tr)),
            "median_trades_crossing_rollover": float(np.median(n_cr)),
            "bars_with_rollover": int((w > 0).sum()), "median_total_swap_pips": tot_pips,
            "median_swap_pips_per_trade": tot_pips / max(1.0, float(np.median(n_tr)))}


# ------------------------------------------------------------- check 5 ------
def check5(S: Series) -> dict:
    c = MEASURED_COST_PIPS[TICKER]
    obs = med_sharpe(S.net(c))
    rng = np.random.default_rng(G5_SEED)
    n = S.sig.shape[1]
    half = c / 2.0 * S.unit
    null = np.empty(G5_N_PERM)
    for k in range(G5_N_PERM):
        off = int(rng.integers(G5_MIN_SHIFT_BARS, n - G5_MIN_SHIFT_BARS))
        sg = np.roll(S.sig, off, axis=1)
        prev = np.concatenate([np.zeros((sg.shape[0], 1)), sg[:, :-1]], axis=1)
        net = sg * S.lr - np.abs(sg - prev) * half
        sd = net.std(axis=1)
        null[k] = np.median(np.where(sd < 1e-12, 0.0, net.mean(axis=1) / np.maximum(sd, 1e-12) * ANN))
    long_net = S.lr.copy()
    long_net[0] -= half
    thr = float(np.percentile(null, G5_PERCENTILE))
    return {"observed": obs, "null_p95": thr, "null_median": float(np.median(null)),
            "null_min": float(null.min()), "null_max": float(null.max()),
            "frac_null_ge_obs": float((null >= obs).mean()), "n_perm": G5_N_PERM,
            "always_long_sharpe": float(es._sharpe(long_net)), "passed": bool(obs > thr)}


# ------------------------------------------------------------- check 6 ------
def trial_sharpes() -> list:
    rows = []
    for t in list(es.ALL_TICKERS) + list(es.EXP2B_INDEX_TICKERS):
        o = load_oos(t)
        c = MEASURED_COST_PIPS.get(t, es.MEASURED_RT_PIPS_13A.get(t, FX_DEFAULT_COST_PIPS))
        rows.append({"ticker": t, "cost_pips": c,
                     "net_sharpe": float(np.median(es._sharpe_matrix(o, 1, [c])[0]))})
    return rows


def dsr(sr_ann: float, trial_sr_ann, T: int, skew: float, kurt: float, n_trials: int) -> dict:
    from scipy.stats import norm
    sr = sr_ann / ANN
    v = float(np.var(np.asarray(trial_sr_ann) / ANN, ddof=1))
    g = 0.5772156649015329
    sr0 = np.sqrt(v) * ((1 - g) * norm.ppf(1 - 1.0 / n_trials) + g * norm.ppf(1 - 1.0 / (n_trials * np.e)))
    denom = np.sqrt(max(1e-12, 1 - skew * sr + (kurt - 1) / 4.0 * sr ** 2))
    z = (sr - sr0) * np.sqrt(T - 1) / denom
    return {"sr_period": float(sr), "sr0_period": float(sr0), "sr0_annualised": float(sr0 * ANN),
            "var_trials_period": v, "z": float(z), "dsr": float(norm.cdf(z)), "T": int(T),
            "skew": float(skew), "kurtosis": float(kurt), "n_trials": int(n_trials)}


def check6(S: Series, trials: list) -> dict:
    from scipy.stats import kurtosis, skew
    net = S.net(MEASURED_COST_PIPS[TICKER])
    sh = sharpes(net)
    k = int(np.argsort(sh)[len(sh) // 2])        # the seed at the median rank
    r = net[k]
    t_sr = np.array([x["net_sharpe"] for x in trials])
    d = dsr(float(np.median(sh)), t_sr, len(r), float(skew(r)), float(kurtosis(r, fisher=False)), DSR_N_TRIALS)
    d["median_rank_seed"] = k
    d["n_trial_rows"] = len(trials)
    return d


# ------------------------------------------------------------- check 7 ------
def check7(S: Series) -> dict:
    dt_h = ((S.next_ts - S.ts) / pd.Timedelta(hours=1)).values.astype(float)
    cross = np.where(np.isnan(dt_h), False, dt_h > GAP_CROSS_H)
    net, gross = S.net(MEASURED_COST_PIPS[TICKER]), S.gross()
    gc, gn = gross[:, cross].sum(axis=1), gross[:, ~cross].sum(axis=1)
    nc, nn = net[:, cross].sum(axis=1), net[:, ~cross].sum(axis=1)
    net_zero = net.copy()
    net_zero[:, cross] = 0.0
    buckets = {"daily/short gap (1.5-12h)": int(((dt_h > GAP_CROSS_H) & (dt_h <= 12)).sum()),
               "weekend/holiday (>12h)": int((dt_h > 12).sum())}
    return {"n_bars": int(len(cross)), "n_cross": int(cross.sum()), "buckets": buckets,
            "median_gross_pnl_cross": float(np.median(gc)), "median_gross_pnl_other": float(np.median(gn)),
            "median_net_pnl_cross": float(np.median(nc)), "median_net_pnl_other": float(np.median(nn)),
            "sharpe_all": med_sharpe(net), "sharpe_cross_zeroed": med_sharpe(net_zero),
            "n_unknown_next_bar": int(np.isnan(dt_h).sum()),
            "feature_gap_mask_h": FEATURE_GAP_MASK_H,
            "max_gap_h_in_oos": float(np.nanmax(dt_h)),
            "n_gaps_above_feature_mask": int((dt_h > FEATURE_GAP_MASK_H).sum())}


# ---------------------------------------------------------------- verdict ---
# AMENDMENT 2026-12-14 (made AFTER the results, by the user; recorded, not a new gate):
# the pre-committed closing rule (GATES_THAT_CLOSE_H1 = G2/G3/G5) was narrower than the
# pre-committed pass rule (OVERALL_PASS_REQUIRES = G2..G5).  The user decided that failing
# the study's own pass rule closes the H1 path.  No gate, threshold or pass rule was added
# or changed after the results; only the consequence of the existing overall FAIL was set.
CLOSE_ON_OVERALL_FAIL = True


def verdict(r: dict) -> dict:
    g = {"G2": r["check2"]["passed"], "G3": r["check3"]["passed"],
         "G4": r["check4"]["passed"], "G5": r["check5"]["passed"]}
    closes = [k for k in GATES_THAT_CLOSE_H1 if not g[k]]
    overall = all(g[k] for k in OVERALL_PASS_REQUIRES)
    return {"gates": g, "overall_pass": overall, "study_failed": not overall,
            "failed_gates": [k for k in OVERALL_PASS_REQUIRES if not g[k]],
            "closing_failures": closes,
            "h1_closed_on_all_instruments": bool(closes) or (CLOSE_ON_OVERALL_FAIL and not overall)}


def failure_detail(r: dict) -> str:
    """Why the study failed, generated from results (e.g. 'G4: Sharpe 0.297 after financing vs 0.4 gate')."""
    parts = []
    v = r["verdict"]
    if "G2" in v["failed_gates"]:
        parts.append(f"G2: {r['check2']['n_positive']}/{N_SUBPERIODS} sub-periods positive vs {G2_MIN_POSITIVE_SUBPERIODS} required")
    if "G3" in v["failed_gates"]:
        parts.append(f"G3: Sharpe {r['check3']['sharpe_p50']:.3f} at p50 / {r['check3']['sharpe_p90']:.3f} at p90 "
                     f"vs {G3_SHARPE_MIN_P50} / {G3_SHARPE_MIN_P90} gates")
    if "G4" in v["failed_gates"]:
        parts.append(f"G4: Sharpe {r['check4']['sharpe_after']:.3f} after financing vs {G4_SHARPE_MIN} gate")
    if "G5" in v["failed_gates"]:
        parts.append(f"G5: Sharpe {r['check5']['observed']:.3f} vs permutation p{G5_PERCENTILE} {r['check5']['null_p95']:.3f}")
    return "; ".join(parts)


def context_line(r: dict) -> str:
    """Report-only context, generated from results.json."""
    c1, c2, c5, c6 = r["check1"], r["check2"], r["check5"], r["check6"]
    bits = []
    al, obs = c5["always_long_sharpe"], c5["observed"]
    bits.append(f"always-long Sharpe {al:.3f} {'>' if al > obs else '<='} strategy {obs:.3f}")
    bits.append(f"deflated Sharpe ratio {c6['dsr']:.3f} over {c6['n_trials']} trials")
    sib = [x for x in c1["rows"] if x["window"] == "full OOS" and x["ticker"] in SIBLINGS]
    fails = [x["ticker"] for x in sib if x["net_sharpe"] <= SIBLING_SHARPE_REF]
    bits.append("sibling indices fail (" + ", ".join(f"{x['ticker']} {x['net_sharpe']:+.2f}" for x in sib) + ")"
                if len(fails) == len(sib) else
                "sibling indices: " + ", ".join(f"{x['ticker']} {x['net_sharpe']:+.2f}" for x in sib))
    last = c2["sub"][-1]["net_sharpe"]
    bits.append(f"sub-period {len(c2['sub'])} Sharpe {last:+.3f}" + (" (negative)" if last < 0 else ""))
    return "; ".join(bits)


def swap_note(r: dict) -> str:
    sw = r["check4"]["swap"]
    if "MT5 unavailable" in sw["source"]:
        return ("The swap value is the Study 13a recorded fallback (MT5 terminal unreachable); a re-read from "
                "MT5 was deliberately NOT done (decision 2026-12-14), so the verdict rests on the recorded values "
                f"(swap_long {sw['swap_long']}, swap_short {sw['swap_short']}, mode {sw['swap_mode']}; triple-swap day "
                f"{'assumed Friday' if r['check4']['triple_day_assumed'] else r['check4']['triple_day']}).")
    return f"Swap read from MT5 ({sw['source']})."


# ----------------------------------------------------------------- report ---
def _pf(b: bool) -> str:
    return "PASS" if b else "FAIL"


def render(r: dict) -> str:
    c1, c2, c3, c4, c5, c6, c7, v = (r["check1"], r["check2"], r["check3"], r["check4"], r["check5"],
                                      r["check6"], r["check7"], r["verdict"])
    L = ["# DJI30 robustness study -- POST-HOC (auto-generated)", "",
         "**Label: POST-HOC.** Triggered by Exp 2b: DJI30 was the only ticker whose Sharpe-0.4 break-even exceeded its "
         "measured cost, found on a grid and ticker list extended after earlier results. Gates are constants at the top of "
         "`src/dji30_robustness.py`, committed (257214d) before any number below existed. Every net Sharpe is the "
         f"**median across 30 seeds of the per-seed Sharpe** (not the ensemble's). Measured cost: {MEASURED_COST_PIPS['DJI30']:.0f} pips RT "
         "(1 pip = 0.01 index points). No number here is hand-entered.", "",
         "## Verdict", "",
         "| Gate | Rule | Result |", "|---|---|---|",
         f"| G2 sub-period stability | >= {G2_MIN_POSITIVE_SUBPERIODS}/{N_SUBPERIODS} sub-periods net Sharpe > {G2_SHARPE_MIN} | **{_pf(v['gates']['G2'])}** ({c2['n_positive']}/{N_SUBPERIODS}) |",
         f"| G3 cost at signal time | net Sharpe > {G3_SHARPE_MIN_P50} at p50 AND > {G3_SHARPE_MIN_P90} at p90 | **{_pf(v['gates']['G3'])}** ({c3['sharpe_p50']:.3f} / {c3['sharpe_p90']:.3f}){_marginal(c3['sharpe_p50'], G3_SHARPE_MIN_P50)} |",
         f"| G4 financing | net Sharpe > {G4_SHARPE_MIN} after swap | **{_pf(v['gates']['G4'])}** ({c4['sharpe_after']:.3f}){_marginal(c4['sharpe_after'], G4_SHARPE_MIN)} |",
         f"| G5 timing skill | observed > p{G5_PERCENTILE} of {G5_N_PERM} permutations | **{_pf(v['gates']['G5'])}** ({c5['observed']:.3f} vs {c5['null_p95']:.3f}){_marginal(c5['observed'], c5['null_p95'])} |",
         "", f"Overall (G2, G3, G4, G5 all required): **{_pf(v['overall_pass'])}**.", ""]
    if v["study_failed"]:
        L += [f"**STUDY FAILS ({failure_detail(r)}).**", "",
              f"Report-only context (generated from results): {context_line(r)}.", "",
              swap_note(r), "",
              "**Closing rule.** The closing rule specified before the results (G2/G3/G5 only) was narrower than the study's own "
              "pass rule (G2-G5 all required) and narrower than it should have been. On 2026-12-14, after the results, the failure of the "
              "pass rule was ruled to close the H1 directional path on all instruments. No gate, threshold or pass rule was added or "
              "changed after the results; only the consequence of the already-pre-committed overall FAIL was decided, and it is "
              "recorded here.", ""]
    else:
        L += ["Study passes all required gates.", ""]
    L += ["## 1. Sibling consistency (report only)", "",
          "| Ticker | Window | Bars | Cost (pips RT) | Net Sharpe at measured cost | Gross Sharpe |", "|---|---|---|---|---|---|"]
    for x in c1["rows"]:
        L.append(f"| {x['ticker']} | {x['window']} ({x['start']} .. {x['end']}) | {x['n_bars']} | {x['cost_pips']:.0f} | {x['net_sharpe']:+.3f} | {x['gross_sharpe']:+.3f} |")
    L += ["", f"DJI30 is **{'isolated' if c1['isolated'] else 'NOT isolated'}** among US indices (isolated iff neither sibling has net Sharpe > {SIBLING_SHARPE_REF} at its own measured cost). "
          "US500's cost is the broker's SPX500 row (assumed same instrument).", "",
          "## 2. Sub-period stability (G2)", "", "| Sub-period | Dates | Bars | Net Sharpe |", "|---|---|---|---|"]
    for x in c2["sub"]:
        L.append(f"| {x['sub_period']} | {x['start']} .. {x['end']} | {x['n_bars']} | {x['net_sharpe']:+.3f} |")
    L += ["", "Per calendar year (report only; partial years flagged):", "", "| Year | Bars | Net Sharpe | Note |", "|---|---|---|---|"]
    for x in c2["years"]:
        L.append(f"| {x['year']} | {x['n_bars']} | {x['net_sharpe']:+.3f} | {'partial year' if x['partial'] else ''} |")
    L += ["", "## 3. Cost at signal time (G3)", "",
          f"Tick history: {c3['tick_range']} ({c3['tick_days']} days) -- AFTER the OOS window, so signal-time cost is an **hour-of-day-matched proxy** "
          f"(mixture over the server hours of OOS entry signals; ticks in the first {TICK_WINDOW_S}s after each hour; {c3['n_ticks']} ticks). "
          f"{c3['share_signals_at_hours_without_ticks']:.1%} of entry signals fall at hours with no ticks and are dropped (renormalised).", "",
          "| Statistic | Spread, pips (= RT cost) | Net Sharpe |", "|---|---|---|",
          f"| Study 13a session median (measured) | {c3['measured_session_median_pips']:.0f} | {r['sharpe_at_measured']:+.3f} |",
          f"| Signal-time p50 | {c3['p50']:.1f} | {c3['sharpe_p50']:+.3f} |",
          f"| Signal-time p90 | {c3['p90']:.1f} | {c3['sharpe_p90']:+.3f} |", "",
          f"Median of all ticks in the tick history: {c3['all_tick_median_pips']:.1f} pips.", "",
          "## 4. Financing (G4)", "",
          f"Swap source: {c4['swap']['source']}. swap_long = {c4['swap']['swap_long']}, swap_short = {c4['swap']['swap_short']}, "
          f"swap_mode = {c4['swap']['swap_mode']} (interpreted as MT5 SYMBOL_SWAP_MODE_INTEREST_CURRENT: annual % of price, {SWAP_YEAR_DAYS}-day year; Study 13a flagged this conversion as uncertain). "
          f"Triple-swap weekday = {c4['triple_day']}{' (ASSUMED Friday; not available)' if c4['triple_day_assumed'] else ''}.", "",
          "| Item | Value |", "|---|---|",
          f"| Median trades per seed | {c4['median_trades']:.0f} |",
          f"| Median trades held across >= 1 rollover | {c4['median_trades_crossing_rollover']:.0f} ({c4['median_trades_crossing_rollover'] / max(1, c4['median_trades']):.1%}) |",
          f"| Bars whose interval spans a rollover | {c4['bars_with_rollover']} |",
          f"| Median total swap charge, pips | {c4['median_total_swap_pips']:.0f} |",
          f"| Median swap per trade, pips | {c4['median_swap_pips_per_trade']:.2f} |",
          f"| Net Sharpe before swap | {c4['sharpe_before']:+.3f} |",
          f"| Net Sharpe after swap | {c4['sharpe_after']:+.3f} |", "",
          "## 5. Timing skill (G5)", "",
          f"{c5['n_perm']} circular-shift permutations (same trade count, hold distribution, direction mix; seed {G5_SEED}). Null statistic = median-over-seeds net Sharpe.", "",
          "| Statistic | Net Sharpe |", "|---|---|",
          f"| Observed (DJI30) | {c5['observed']:+.3f} |",
          f"| Null median | {c5['null_median']:+.3f} |", f"| Null p{G5_PERCENTILE} | {c5['null_p95']:+.3f} |",
          f"| Null min / max | {c5['null_min']:+.3f} / {c5['null_max']:+.3f} |",
          f"| Share of permutations >= observed | {c5['frac_null_ge_obs']:.3f} |",
          f"| Always-long benchmark | {c5['always_long_sharpe']:+.3f} |", "",
          "## 6. Deflated Sharpe ratio (report only)", "",
          f"N trials = {c6['n_trials']} (15 Exp 1-5 tickers + NDX100 + DJI30). Trial Sharpes are per-seed-median net Sharpe at each ticker's measured cost, else {FX_DEFAULT_COST_PIPS} pip RT (table below).", "",
          f"- Observed per-period Sharpe {c6['sr_period']:.5f}; expected-max benchmark SR0 {c6['sr0_period']:.5f} (annualised {c6['sr0_annualised']:+.3f}); variance of trial Sharpes {c6['var_trials_period']:.3e}.",
          f"- T = {c6['T']} hourly observations, skew {c6['skew']:.3f}, kurtosis {c6['kurtosis']:.1f}.",
          f"- **Deflated Sharpe ratio = {c6['dsr']:.4f}** (probability the true Sharpe exceeds the selection-adjusted benchmark).", "",
          "| Trial ticker | Cost, pips RT | Net Sharpe |", "|---|---|---|"]
    for x in r["trials"]:
        L.append(f"| {x['ticker']} | {x['cost_pips']:g} | {x['net_sharpe']:+.3f} |")
    L += ["", "Caveat: trial costs are in each ticker's own 'pip' units and the 0.6-pip default is not each pair's measured cost.", "",
          "## 7. Session gaps (report only)", "",
          f"Bars whose next OOS bar is > {GAP_CROSS_H} h later: **{c7['n_cross']} of {c7['n_bars']}** "
          f"({', '.join(f'{k}: {n}' for k, n in c7['buckets'].items())}). Longest OOS gap {c7['max_gap_h_in_oos']:.0f} h; "
          f"the feature gap-mask threshold ({c7['feature_gap_mask_h']:.0f} h) masks only data outages, and {c7['n_gaps_above_feature_mask']} OOS gaps exceed it. "
          "Daily-close and weekend gaps are therefore NOT masked: they are inside the backtest, and a position held across one earns the gap return.", "",
          "| Quantity (log-return units, median over seeds) | Gap-crossing bars | Other bars |", "|---|---|---|",
          f"| Gross P&L | {c7['median_gross_pnl_cross']:+.4f} | {c7['median_gross_pnl_other']:+.4f} |",
          f"| Net P&L at measured cost | {c7['median_net_pnl_cross']:+.4f} | {c7['median_net_pnl_other']:+.4f} |", "",
          f"Net Sharpe, all bars {c7['sharpe_all']:+.3f}; with gap-crossing bars' returns zeroed (costs kept) {c7['sharpe_cross_zeroed']:+.3f}.", "",
          "## Assumptions and limits", "",
          "- Bar timestamp = bar open (server time); decision = bar close; rollover = server midnight. SUPER and the tick files both lack hour 0.",
          "- Signal-time cost is a proxy (tick history is Aug 2026; OOS ends before that).",
          "- Swap interpretation follows MT5 documentation; no executed trade verified it.",
          "- The backtest has no stop-loss and holds through gaps and rollovers.", ""]
    return "\n".join(L)


# ---------------------------------------------------- README status line ---
def dji30_status(repo: str = REPO) -> str:
    """One line for README, generated from the CSV / results.json (never hand-written)."""
    try:
        pb = pd.read_csv(os.path.join(repo, "results", "execution_study", "exp2b_pair_breakeven.csv"))
        row = pb[pb.ticker == TICKER].iloc[0]
        be, meas = float(row.be_sharpe_hi), float(row.measured_rt_pips)
        base = (f"DJI30 Exp 2b Sharpe-0.4 break-even {be:.1f} pips RT vs measured {meas:.0f} "
                f"({'clears' if be >= meas else 'does not clear'}; found post-hoc)")
    except Exception:                                          # noqa: BLE001
        return "DJI30 status unavailable (exp2b_pair_breakeven.csv missing)"
    rp = os.path.join(repo, "results", "dji30_robustness", "results.json")
    if not os.path.exists(rp):
        return base + "; post-hoc robustness study not yet run"
    r = json.load(open(rp, encoding="utf-8"))
    v = r["verdict"]
    g = ", ".join(f"{k} {_pf(b)}" for k, b in v["gates"].items())
    if v["study_failed"]:
        return (f"{base}; post-hoc robustness study (`results/dji30_robustness/FINDINGS.md`) FAILS "
                f"({failure_detail(r)}); {g}. Report-only context: {context_line(r)}. "
                f"{swap_note(r)}")
    return f"{base}; post-hoc robustness gates all passed ({g}); live study awaits review"


def h1_verdict(repo: str = REPO) -> str:
    """H1 directional-path verdict, generated from exp2b_pair_breakeven.csv + results.json."""
    try:
        pb = pd.read_csv(os.path.join(repo, "results", "execution_study", "exp2b_pair_breakeven.csv"))
        pb = pb[pb.measured_rt_pips.notna()]
        fails = [r.ticker for r in pb.itertuples() if not (float(r.be_sharpe_hi) >= float(r.measured_rt_pips))]
        clears = [r.ticker for r in pb.itertuples() if float(r.be_sharpe_hi) >= float(r.measured_rt_pips)]
        parts = [f"{t}: break-even {float(pb[pb.ticker == t].be_sharpe_hi.iloc[0]):.3g} vs measured "
                 f"{float(pb[pb.ticker == t].measured_rt_pips.iloc[0]):.3g} pips RT" for t in pb.ticker]
        r = json.load(open(os.path.join(repo, "results", "dji30_robustness", "results.json"), encoding="utf-8"))
    except Exception:                                          # noqa: BLE001
        return "verdict unavailable (Exp 2b CSV or robustness results missing)"
    closed = r["verdict"]["h1_closed_on_all_instruments"]
    s = (f"Exp 2b (Sharpe-0.4 break-even vs Study 13a measured cost): {'; '.join(parts)}. "
         f"Does not clear: {', '.join(fails) if fails else 'none'}; clears: {', '.join(clears) if clears else 'none'}"
         f" (post-hoc). The clearing ticker was then put through the post-hoc DJI30 robustness study, which "
         f"{'FAILS' if r['verdict']['study_failed'] else 'passes'} ({failure_detail(r) or 'all gates'})")
    return s + (" -- the H1 directional path is CLOSED on all instruments." if closed else ".")


# ------------------------------------------------------------------- main ---
def main() -> None:
    os.makedirs(_out(), exist_ok=True)
    series = {t: Series(load_oos(t)) for t in [TICKER] + SIBLINGS}
    S = series[TICKER]
    ticks = load_ticks()
    trials = trial_sharpes()
    r = {"check1": check1(series), "check2": check2(S), "check3": check3(S, ticks),
         "check4": check4(S, read_swap()), "check5": check5(S), "trials": trials}
    r["check6"] = check6(S, trials)
    r["check7"] = check7(S)
    r["sharpe_at_measured"] = med_sharpe(S.net(MEASURED_COST_PIPS[TICKER]))
    r["verdict"] = verdict(r)
    with open(_out("results.json"), "w", encoding="utf-8") as f:
        json.dump(r, f, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    pd.DataFrame(r["check1"]["rows"]).to_csv(_out("check1_siblings.csv"), index=False)
    pd.DataFrame(r["check2"]["sub"]).to_csv(_out("check2_subperiods.csv"), index=False)
    pd.DataFrame(r["check2"]["years"]).to_csv(_out("check2_years.csv"), index=False)
    pd.DataFrame(trials).to_csv(_out("check6_trials.csv"), index=False)
    with open(_out("FINDINGS.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render(r))
    print(json.dumps(r["verdict"], indent=1))
    print("Written:", _out("FINDINGS.md"))


if __name__ == "__main__":
    main()
