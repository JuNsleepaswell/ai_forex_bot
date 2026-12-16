#!/usr/bin/env python3
"""
study23_retail_cost.py -- Study 23: retail broker cost re-check (Fusion Markets Zero, demo).

Purpose, stated before any measurement: Study 18's XGBoost features baseline had a positive GROSS edge on two pairs (USDJPY +0.533 and
USDCAD +0.750 pips per trade, 4-bar hold) that lost to the Study 13a cost (0.929 and 1.066 pips), but Study 13a was an expired prop-firm
evaluation account whose execution was likely simulated.  This study measures the real all-in cost (hour-weighted spread + commission)
on a retail broker's demo account and asks whether either edge can clear it.  It does NOT start a forward test: if the gate passes, the
margin and the implied net Sharpe are reported to the owner first.

STATUS OF THIS FILE AT FIRST COMMIT: constants and the decision rule ONLY.  Nothing on the Fusion server has been measured (no ticks read,
no order placed) and Study 18's XGBoost trades have not been regenerated.  What WAS read before this commit: the committed Study 18
FINDINGS (gross edges and the Study 13a costs, public numbers) and, read-only, the account's mode (demo, hedging, USD) and the symbols'
swap fields; no price, spread or commission was looked at.  tests/test_study23_retail_cost.py fails if the constants block changes
after the gates commit.  Decisions made after results are recorded ONLY as dated AMENDMENTS outside the constants block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-16; committed BEFORE any measurement)
# =============================================================================================

# ---- account guard: abort (before any tick read or order) unless ALL three hold -----------------------------------
REQUIRED_SERVER = "FusionMarkets-Demo"
REQUIRED_TRADE_MODE = 0                 # mt5.ACCOUNT_TRADE_MODE_DEMO
REQUIRED_MARGIN_MODE = 2                # mt5.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING
# There is no bypass flag or environment variable.  The account login is never pinned, printed, logged or written to any file.
BROKER_NOTE = "Fusion Markets demo account (Zero account type), created 2026-12-16"

# ---- instruments -----------------------------------------------------------------------------------------------
GATED_PAIRS = ("USDJPY", "USDCAD")      # C1 is evaluated on these two
REFERENCE_PAIR = "EURUSD"               # measured and reported, never gated
ALL_SYMBOLS = GATED_PAIRS + (REFERENCE_PAIR,)
PIP_SIZE = {"USDJPY": 0.01, "USDCAD": 0.0001, "EURUSD": 0.0001}        # price units per pip
PIP_POINTS = 10                         # 1 pip = 10 points on every symbol here (3- and 5-digit quotes)
CONTRACT_SIZE = 100_000                 # units of base currency per lot
QUOTE_CCY = {"USDJPY": "JPY", "USDCAD": "CAD", "EURUSD": "USD"}

# ---- gross edge to beat: Study 18 XGBoost features baseline, median over 5 seeds, pips per trade (committed FINDINGS) ----
GROSS_EDGE_PIPS = {"USDJPY": 0.533, "USDCAD": 0.750}
STUDY18_TRADES = {"USDJPY": 19672, "USDCAD": 16171}      # trade counts of that run; the regenerated trade list must reproduce them
HOLD_BARS = 4                           # Study 18: entry at the open of bar t+1, exit at the close of bar t+4 (H1 bars)
STUDY13A_COST_PIPS = {"USDJPY": 0.929, "USDCAD": 1.066}  # the assumption being re-checked (expired prop-firm account), for reference

# ---- measurement 1: tick history ---------------------------------------------------------------------------------
MIN_TRADING_DAYS = 10                   # fewer distinct trading days than this for any of the three symbols -> measurement INCOMPLETE
REQUEST_DAYS = 60                       # calendar days of ticks requested ("as many recent days as the server provides", capped here)
WEEKEND_RULE = "drop ticks whose UTC weekday is Saturday or Sunday; keep ticks with ask > bid only"
# Per-session statistics and the session-weighted median are broker_cost_audit._compute_spread_stats (tick-weighted medians; the
# Rollover bucket is excluded from the session-weighted figure).  p90 is the 90th percentile of the same non-rollover ticks.

# ---- measurement 2: signal-hour spread ---------------------------------------------------------------------------
# Hour weights come from the regenerated Study 18 XGBoost trade list (median-seed independent: ALL five seeds pooled).  Each trade
# contributes its ENTRY moment and its EXIT moment, weight 1/2 each, as a UTC hour-of-day (the MetaQuotes-Demo server clock of the
# Study 18 bars is mapped to UTC with the Study 22 rule: Eastern+7 following US daylight saving until 2022-06-30, UTC+2/+3 following EU
# daylight saving after).  The signal-hour spread is the weighted median of the pooled tick spreads: every tick in UTC hour h carries
# weight w_h / n_h (n_h = number of ticks in that hour on the Fusion server), so each hour counts in proportion to its weight.
# A round trip pays one full quoted spread (half at entry, half at exit), so this single number is the spread part of the cost.
SPREAD_STAT = "weighted median"         # the gate uses the median; p90 and the unweighted session-weighted median are report-only

# ---- measurement 3: commission (3 minimum-lot round trips per symbol, market in then market out) -----------------------
N_ROUND_TRIPS = 3
HOLD_SECONDS = 5                        # seconds between the entry fill and the exit order
ORDER_VOLUME = "symbol_info.volume_min"
MAGIC = 230_023
COMMISSION_GROUPING = "history_deals_get filtered to the position_id of OUR position (Bug #23); sum of |commission| over its IN and OUT deals"
COMMISSION_STAT = "median over the 3 round trips of (round-trip commission in account currency / lots)"
MIN_SUCCESSFUL_ROUND_TRIPS = 3          # fewer for a gated pair -> its commission is unmeasured -> C1 INCOMPLETE; never filled from a website

# ---- measurement 4: conversion to pips ----------------------------------------------------------------------------
# pip value per lot in USD = CONTRACT_SIZE * PIP_SIZE / rate for USD-base pairs (USDJPY, USDCAD: rate = mid of the newest tick at
# measurement time); EURUSD = 10.  commission_pips = commission per lot (USD) / pip value per lot (USD).
# ALL_IN_COST_PIPS = signal-hour median spread (pips) + commission (pips), per round trip.

# ---- measurement 5: swap, for reference ---------------------------------------------------------------------------
# symbol_info.swap_long / swap_short are reported with swap_mode as read.  A Study 18 trade "crosses rollover" if the interval from its
# entry moment to its exit moment contains 17:00 America/New_York (the FX day roll).  The count and share are reported per pair.

# ---- decision rule (gate C1) ----------------------------------------------------------------------------------------
# A pair PASSES if ALL_IN_COST_PIPS < GROSS_EDGE_PIPS for that pair (a cost equal to the edge fails).
# C1 PASSES if at least one of GATED_PAIRS passes; C1 FAILS if both fail.
#   C1 FAILS  -> forward test CLOSED: no retail broker found is cheap enough.  Stop.
#   C1 PASSES -> report the margin (gross edge - all-in cost, pips) and the implied net Sharpe of the regenerated Study 18 trade list
#                re-costed at the measured all-in cost; do NOT start a forward test; show the owner first.
# C1 is INCOMPLETE (neither pass nor fail, not a closing result) if the guard fails, fewer than MIN_TRADING_DAYS days are available for
# any symbol, commission is unmeasured for a gated pair, or the regenerated trade list does not reproduce STUDY18_TRADES and the gross
# edges (STUDY18_REPRO_TOL below).  A pair that cannot be costed is never assumed to pass or fail.
GATES = ("C1",)
GATES_COUNTED_IN_TALLY = 1
GATES_THAT_KILL = ("C1",)               # fail -> forward test closed
STUDY18_REPRO_TOL = {"trades_rel": 0.005, "edge_pips_abs": 0.005}   # regenerated counts within 0.5%, gross edges within 0.005 pips

# ---- implied net Sharpe (only if C1 passes; report-only) ------------------------------------------------------------
# Study 18 sizing and financing are used unchanged (study17_candlestick.price_trades); the cost term is replaced by size * ALL_IN_COST_PIPS
# * pip / entry_open per trade.  One daily series per pair (P&L assigned to the exit day, weekdays), Sharpe = mean/std(ddof=1)*sqrt(252),
# median over the 5 seeds.
ANN_DAYS = 252
N_SEEDS = 5
OUT_DIR = os.path.join("results", "study23")
DATA_NOTES = (
    "Broker entity and server: Fusion Markets demo account on server FusionMarkets-Demo, created 2026-12-16.",
    "Demo pricing may differ from live pricing (spreads, commission and fills).",
    "Study 18's gross edges were measured on MetaQuotes-Demo bar data, not on Fusion Markets prices.",
)

# =============================================================================================
# IMPLEMENTATION (added after the constants were committed in af6d515; the constants block above is frozen)
# =============================================================================================
import datetime as dt  # noqa: E402
import importlib  # noqa: E402
import json  # noqa: E402
import pickle  # noqa: E402
import time  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, SRC)
import live_guard  # noqa: E402
import order_state  # noqa: E402
EDGE_COST_MULTIPLE_MIN = 2.0       # report-only standard from the owner (gross edge >= 2-3x cost); not a gate
AMENDMENTS: list = [       # dated, post-constants decisions ONLY (outside the frozen block)
    ("2026-12-16", "Note, not a rule change: because spread >= 0, all-in cost >= commission.  If a pair's measured commission alone is >= its gross edge, "
                   "C1 is decided as FAIL for that pair regardless of spread (a logical bound; the 10-day tick requirement is untouched and still governs every "
                   "pair that is not decided this way).  For an undecided pair the maximum possible margin (gross edge - commission) is reported and C1 stays INCOMPLETE; "
                   "no tick recorder was started."),
    ("2026-12-16", "Owner decision after the probe, recorded as an amendment (not a rule change): C1 stays INCOMPLETE; USDJPY is FAIL by the commission bound; USDCAD is undecided "
                   "but its maximum possible margin at zero spread is below the 2-3x standard (see the table), so no forward test is warranted.  The measured commission was "
                   "$4.00 per lot per round trip ($2.00 per side) on all three symbols.  The demo quotes showed a zero spread at every probe open; that is a feed artefact "
                   "and is NOT used as Fusion's spread."),
    ("2026-12-16", "Probe incident (Bug #28): earlier probe attempts got retcode 10012 (request timeout) and I treated them as unplaced; they filled late, leaving 7 untracked "
                   "0.01-lot positions (6 USDJPY, 1 USDCAD).  All 7 were closed on the demo; no positions or pending orders remain.  The probe now reconciles after any "
                   "non-DONE result (src/order_state.py), closes anything that appeared, and stops without retry; the close position is chosen by the order's own deal / "
                   "position id, not by 'first position with our magic'.  The commission numbers rest on deals grouped by position id (2 deals per trip), so they are unaffected."),
]
CACHE = os.path.join(OUT_DIR, "cache")
NY = ZoneInfo("America/New_York")
SERVER_SWITCH = dt.date(2022, 6, 30)     # Study 22 clock rule for the MetaQuotes-Demo bars (Eastern+7 before, EU-DST UTC+2/+3 after)


# --------------------------------------------------------------------------- guard ---------------------------------------
def guard_problems(acct) -> list:
    """Reasons the account is NOT acceptable (empty list = acceptable).  Never touches the login."""
    if acct is None:
        return ["account_info() returned None (terminal not logged in)"]
    out = []
    if getattr(acct, "server", None) != REQUIRED_SERVER:
        out.append(f"server is {getattr(acct, 'server', None)!r}, required {REQUIRED_SERVER!r}")
    if getattr(acct, "trade_mode", None) != REQUIRED_TRADE_MODE:
        out.append(f"trade_mode is {getattr(acct, 'trade_mode', None)}, required {REQUIRED_TRADE_MODE} (demo)")
    if getattr(acct, "margin_mode", None) != REQUIRED_MARGIN_MODE:
        out.append(f"margin_mode is {getattr(acct, 'margin_mode', None)}, required {REQUIRED_MARGIN_MODE} (hedging)")
    return out


def require_guard(mt5) -> dict:
    acct = mt5.account_info()
    bad = guard_problems(acct)
    if bad:
        raise RuntimeError("ACCOUNT GUARD: refusing to read ticks or place orders -- " + "; ".join(bad))
    return {"server": acct.server, "trade_mode": int(acct.trade_mode), "margin_mode": int(acct.margin_mode), "currency": acct.currency,
            "leverage": int(acct.leverage)}


# --------------------------------------------------------------------------- clock and hour weights --------------------------
def eu_dst(d: dt.date) -> bool:
    def last_sun(y, m):
        x = dt.date(y, m, 31)
        return x - dt.timedelta(days=(x.weekday() + 1) % 7)
    return last_sun(d.year, 3) <= d < last_sun(d.year, 10)


def server_offset_hours(d: dt.date) -> int:
    """MetaQuotes-Demo bar clock minus UTC (Study 22 rule)."""
    if d <= SERVER_SWITCH:
        return 3 if dt.datetime(d.year, d.month, d.day, 12, tzinfo=NY).dst() != dt.timedelta(0) else 2
    return 3 if eu_dst(d) else 2


def server_to_utc(ts: pd.Series) -> pd.Series:
    """Naive server-clock timestamps -> naive UTC (offset looked up on the server date, then re-checked on the resulting UTC date)."""
    ts = pd.Series(pd.to_datetime(ts)).reset_index(drop=True)
    u = ts - pd.to_timedelta(ts.dt.date.map(server_offset_hours), unit="h")
    return ts - pd.to_timedelta(u.dt.date.map(server_offset_hours), unit="h")


def hour_weights(entry_utc: pd.Series, exit_utc: pd.Series) -> np.ndarray:
    """24 weights (UTC hour of day); each trade contributes its entry and its exit with weight 1/2; sums to 1."""
    w = np.zeros(24)
    for s in (entry_utc, exit_utc):
        w += np.bincount(pd.to_datetime(s).dt.hour.values, minlength=24) * 0.5
    return w / w.sum()


def crosses_rollover(entry_utc: pd.Series, exit_utc: pd.Series) -> np.ndarray:
    """True if [entry, exit) contains 17:00 America/New_York (the FX day roll)."""
    def day(s):
        ny = pd.DatetimeIndex(pd.to_datetime(s)).tz_localize("UTC").tz_convert(NY).tz_localize(None)
        return (ny - pd.Timedelta(hours=17)).normalize()
    return np.asarray(day(entry_utc) != day(exit_utc))


# --------------------------------------------------------------------------- spreads ------------------------------------------
def spread_hist(df: pd.DataFrame) -> pd.DataFrame:
    """Counts of ticks per (UTC hour, integer spread in points); ticks with ask <= bid are dropped, as are Sat/Sun UTC ticks."""
    t = pd.to_datetime(df["time_utc"])
    sp = df["spread_points"]
    ok = sp.notna() & (sp > 0) & (t.dt.weekday < 5)
    g = pd.DataFrame({"hour": t[ok].dt.hour.values, "points": np.rint(sp[ok].values).astype(int)})
    if g.empty:
        return pd.DataFrame({"hour": pd.Series(dtype=int), "points": pd.Series(dtype=int), "n": pd.Series(dtype=int)})
    return g.groupby(["hour", "points"]).size().rename("n").reset_index()


def weighted_quantile_points(hist: pd.DataFrame, w: np.ndarray, q: float = 0.5) -> dict:
    """Mixture quantile of the spread (points): every tick in hour h carries weight w_h / n_h.  Hours with no ticks are dropped, the
    remaining weights renormalised, and the uncovered weight reported."""
    n_h = hist.groupby("hour")["n"].sum().reindex(range(24)).fillna(0).values
    cov = n_h > 0
    uncovered = float(w[~cov].sum())
    if not cov.any() or w[cov].sum() <= 0:
        return {"points": None, "uncovered_weight": uncovered}
    wn = np.where(cov, w, 0.0)
    wn = wn / wn.sum()
    h = hist[hist["hour"].map(lambda x: bool(cov[x]))].copy()
    h["mass"] = h["n"] / h["hour"].map(lambda x: n_h[x]) * h["hour"].map(lambda x: wn[x])
    m = h.groupby("points")["mass"].sum().sort_index()
    c = (m.cumsum() / m.sum()).values
    return {"points": float(m.index[int(np.searchsorted(c, q - 1e-12))]), "uncovered_weight": uncovered}


# --------------------------------------------------------------------------- pips and the decision ---------------------------
def pip_value_usd_per_lot(sym: str, rate: float) -> float:
    """USD value of one pip on one lot.  USD-base pairs (USDJPY, USDCAD): CONTRACT_SIZE * PIP_SIZE / rate; EURUSD: 10."""
    if QUOTE_CCY[sym] == "USD":
        return CONTRACT_SIZE * PIP_SIZE[sym]
    return CONTRACT_SIZE * PIP_SIZE[sym] / rate


def commission_pips(comm_per_lot_usd: float, sym: str, rate: float) -> float:
    return comm_per_lot_usd / pip_value_usd_per_lot(sym, rate)


def decide(all_in: dict, edge: dict = None, commission: dict = None) -> dict:
    """C1: PASS if all-in cost < gross edge on at least one gated pair; FAIL if both fail; INCOMPLETE if a gated pair is undecided.
    Logical bound (spread >= 0 so all-in cost >= commission): a pair whose measured commission alone is >= its gross edge FAILS regardless of
    spread, even with no tick history.  A pair with a measured commission below the edge but no spread stays undecided; its maximum possible
    margin is edge - commission."""
    edge = GROSS_EDGE_PIPS if edge is None else edge
    commission = commission or {}
    per = {}
    for p in GATED_PAIRS:
        c, cp = all_in.get(p), commission.get(p)
        if c is not None:
            per[p] = {"all_in": c, "edge": edge[p], "margin": edge[p] - c, "pass": bool(c < edge[p]), "decided_by": "all-in cost", "commission_pips": cp}
        elif cp is not None and cp >= edge[p]:
            per[p] = {"all_in": None, "edge": edge[p], "margin": None, "pass": False, "decided_by": "commission bound", "commission_pips": cp}
        else:
            per[p] = None
    if any(v is None for v in per.values()):
        return {"c1": "INCOMPLETE", "per_pair": per}
    return {"c1": "PASS" if any(v["pass"] for v in per.values()) else "FAIL", "per_pair": per}


# --------------------------------------------------------------------------- Study 18 XGBoost trade list --------------------------
def _s18():
    local = os.path.join(REPO, "data", "study17_demo")
    main_repo = os.path.join(os.path.dirname(REPO), "ai_forex_bot", "data", "study17_demo")
    os.environ.setdefault("AI_FOREX_DATA_DIR", local if os.path.isdir(local) else main_repo)
    return importlib.import_module("study18_cnn_raw")


def regenerate_xgb_trades(pairs=GATED_PAIRS, n_jobs: int = 4) -> dict:
    """Study 18's XGBoost features baseline regenerated with Study 18's own windows, seeds, parameters and trade rule for the given pairs.
    Returns {pair: [one priced trade DataFrame per seed]}."""
    s18 = _s18()
    from joblib import Parallel, delayed
    os.chdir(REPO)
    carry_sig, mk, _ = s18.load_financing()
    out = {}
    for t in pairs:
        h1 = s18.load_bars(t, "H1", s18.DATA_DIR)
        S = s18.build_samples(t, h1, s18.load_h4(t, s18.DATA_DIR), s18.load_bars(t, "D1", s18.DATA_DIR))
        adir = os.path.join(CACHE, "xgb", t)
        os.makedirs(adir, exist_ok=True)
        np.save(os.path.join(adir, "y.npy"), S.y)
        bf = s18.baseline_features(t, h1).reindex(S.times).values
        np.save(os.path.join(adir, "bf.npy"), bf)
        okb = np.isfinite(bf).all(axis=1)
        jobs, plan = [], []
        for (k, ts, te, xe) in s18.make_windows(S.times[-1] + pd.Timedelta(seconds=s18.BAR_SECONDS)):
            fit, val, test = s18.split_window(S.times, ts, te, xe)
            if len(fit) < s18.MIN_TRAIN_SAMPLES or len(test) == 0 or len(np.unique(S.y[fit])) < 2 or len(val) == 0:
                continue
            tr = np.concatenate([fit, val])
            tr, te_ = tr[okb[tr]], test[okb[test]]
            if len(tr) >= s18.MIN_TRAIN_SAMPLES and len(te_) and len(np.unique(S.y[tr])) == 2:
                plan.append((k, te_))
                for s in s18.SEEDS:
                    jobs.append(delayed(s18._xgb_job)(adir, s, tr, te_, os.path.join(adir, f"{k:03d}_{s}.npz")))
        Parallel(n_jobs=n_jobs, backend="threading")(jobs)
        idx = np.concatenate([te_ for _, te_ in plan])
        P = np.concatenate([np.stack([np.load(os.path.join(adir, f"{k:03d}_{s}.npz"))["p"] for s in s18.SEEDS]) for k, _ in plan], axis=1)
        out[t] = [s18.price_trades(s18.trades_for(S, idx, P[s], "xgb"), carry_sig, mk) for s in range(len(s18.SEEDS))]
    return out


def reproduction(trades: dict) -> dict:
    res = {}
    for t, seeds in trades.items():
        n = float(np.median([len(x) for x in seeds]))
        e = float(np.median([x["gross_pips"].mean() for x in seeds]))
        ok = (abs(n - STUDY18_TRADES[t]) / STUDY18_TRADES[t] <= STUDY18_REPRO_TOL["trades_rel"]
              and abs(e - GROSS_EDGE_PIPS[t]) <= STUDY18_REPRO_TOL["edge_pips_abs"])
        res[t] = {"trades_median": n, "trades_study18": STUDY18_TRADES[t], "gross_pips_median": e, "gross_pips_study18": GROSS_EDGE_PIPS[t],
                  "reproduced": bool(ok)}
    return res


def trade_hour_stats(trades: dict) -> dict:
    out = {}
    for t, seeds in trades.items():
        eus = [server_to_utc(s["entry_time"]) for s in seeds]
        xus = [server_to_utc(s["exit_ts"]) for s in seeds]
        crs = [crosses_rollover(e, x) for e, x in zip(eus, xus)]
        e_all, x_all = pd.concat(eus, ignore_index=True), pd.concat(xus, ignore_index=True)
        out[t] = {"hour_weights": hour_weights(e_all, x_all).tolist(), "n_trades_all_seeds": int(len(e_all)),
                  "rollover_crossings_share": float(np.concatenate(crs).mean()), "rollover_crossings_median_seed": float(np.median([c.sum() for c in crs]))}
    return out


def recost_net_sharpe(trades: dict, all_in: dict) -> dict:
    """Study 18 sizing and financing unchanged; the cost term becomes size * all_in_pips * pip / entry_open.  Per pair, median over seeds."""
    s18 = _s18()
    out = {}
    for t, seeds in trades.items():
        if all_in.get(t) is None:
            continue
        sh = []
        for tr in seeds:
            tr = tr.copy()
            tr["cost"] = tr["size"] * all_in[t] * PIP_SIZE[t] / tr["entry_open"]
            tr["net2"] = tr["gross"] - tr["cost"] + tr["fin"]
            d = s18.daily(tr, "net2", pd.bdate_range(tr["day"].min(), tr["day"].max()))
            sd = d.std(ddof=1)
            sh.append(float(d.mean() / sd * np.sqrt(ANN_DAYS)) if sd > 0 else float("nan"))
        out[t] = {"net_sharpe_median_seed": float(np.median(sh)), "per_seed": sh}
    return out


# --------------------------------------------------------------------------- MT5 stages ---------------------------------------
def _mt5():
    import MetaTrader5 as mt5
    if not mt5.initialize():
        raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}")
    return mt5


def measure_ticks(mt5, guard: dict, symbols=ALL_SYMBOLS) -> dict:
    bca = importlib.import_module("broker_cost_audit")
    bca.CACHE_DIR = os.path.join(CACHE, "ticks")                    # keep the raw ticks out of the tracked data/ folder
    off = bca._detect_broker_offset()
    offset = int(off["offset_hours"])
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    res = {"offset": {k: off[k] for k in ("offset_hours", "offset_bar_cross_check", "agreement")}, "symbols": {}}
    for sym in symbols:
        info = mt5.symbol_info(sym)
        mt5.symbol_select(sym, True)
        # One request for the whole window: this server answers an empty window only after ~98 s, so there are no fallback windows.
        # The D1 bar count over the same window is recorded as independent evidence of how much history the server holds.
        srv_to = (now + dt.timedelta(hours=offset)).replace(tzinfo=dt.timezone.utc)
        d1 = mt5.copy_rates_range(sym, mt5.TIMEFRAME_D1, srv_to - dt.timedelta(days=REQUEST_DAYS), srv_to)
        _t0 = time.time()
        df = bca._fetch_ticks(sym, now - dt.timedelta(days=REQUEST_DAYS), now, offset)
        print(f'[ticks] {sym}: {len(df)} ticks in {time.time() - _t0:.0f}s', flush=True)
        if df.empty:
            df = pd.DataFrame({"time_utc": pd.to_datetime([]), "bid": [], "ask": []})
        df = bca._add_spread_column(df, info.point)
        df = df[pd.to_datetime(df["time_utc"]).dt.weekday < 5].reset_index(drop=True)
        spread_hist(df).to_csv(os.path.join(OUT_DIR, f"spread_hist_{sym}.csv"), index=False)
        st = bca._compute_spread_stats(df, offset)
        sp = df.loc[df["spread_points"].notna(), "spread_points"]
        tk = mt5.symbol_info_tick(sym)
        res["symbols"][sym] = {
            "n_ticks": int(len(df)), "first_utc": str(df["time_utc"].min()), "last_utc": str(df["time_utc"].max()),
            "d1_bars_in_window": 0 if d1 is None else int(len(d1)),
            "trading_days": int(pd.to_datetime(df["time_utc"]).dt.date.nunique()),
            "session_weighted_median_points": st.get("session_weighted_median"),
            "p90_points": float(np.percentile(sp, 90)) if len(sp) else None,
            "overall_median_points": float(sp.median()) if len(sp) else None,
            "by_session": {k: {"median": v.get("median"), "n_ticks": v.get("n_ticks"), "n_days": v.get("n_days")}
                           for k, v in st.get("by_session", {}).items()},
            "digits": int(info.digits), "swap_long": float(info.swap_long), "swap_short": float(info.swap_short),
            "swap_mode": int(info.swap_mode), "rate_mid": float((tk.bid + tk.ask) / 2)}
    return res


RECONCILE_WINDOW_S = 60.0


def _recent_deals(mt5):
    """Deals of the last day, with server-clock bounds (Bug #22)."""
    now = dt.datetime.now(dt.timezone.utc)
    off = dt.timedelta(hours=server_offset_hours(now.date()))
    return mt5.history_deals_get(now - dt.timedelta(days=1) + off, now + dt.timedelta(days=1) + off) or []


def order_state_close(mt5, sym, ticket, vol) -> bool:
    """Close one of OUR probe positions by ticket (demo guard re-checked)."""
    require_guard(mt5)
    pos = [p for p in (mt5.positions_get(ticket=ticket) or []) if p.magic == MAGIC]
    if not pos:
        return False
    tk = mt5.symbol_info_tick(sym)
    side_sell = pos[0].type == mt5.POSITION_TYPE_BUY
    r = mt5.order_send({"action": mt5.TRADE_ACTION_DEAL, "symbol": sym, "volume": vol, "position": ticket,
                        "type": mt5.ORDER_TYPE_SELL if side_sell else mt5.ORDER_TYPE_BUY, "price": tk.bid if side_sell else tk.ask,
                        "deviation": 50, "magic": MAGIC, "comment": "study23_cost_probe_close", "type_time": mt5.ORDER_TIME_GTC,
                        "type_filling": mt5.ORDER_FILLING_IOC})
    return r is not None and r.retcode == mt5.TRADE_RETCODE_DONE


def commission_probe(mt5, symbols=ALL_SYMBOLS) -> dict:
    """N_ROUND_TRIPS minimum-lot market round trips per symbol.  Demo only: the guard is re-checked immediately before every order."""
    if not mt5.terminal_info().trade_allowed:
        raise RuntimeError("TERMINAL: algorithmic trading is disabled (switch on the 'Algo Trading' button in MT5); no order was placed")
    out = {}
    for sym in symbols:
        info = mt5.symbol_info(sym)
        mt5.symbol_select(sym, True)
        vol = float(info.volume_min)
        trips = []
        for _ in range(N_ROUND_TRIPS):
            require_guard(mt5)
            tk = mt5.symbol_info_tick(sym)
            known = {p.ticket for p in (mt5.positions_get(symbol=sym) or []) if p.magic == MAGIC}
            r = mt5.order_send({"action": mt5.TRADE_ACTION_DEAL, "symbol": sym, "volume": vol, "type": mt5.ORDER_TYPE_BUY, "price": tk.ask,
                                "deviation": 50, "magic": MAGIC, "comment": "study23_cost_probe", "type_time": mt5.ORDER_TIME_GTC,
                                "type_filling": mt5.ORDER_FILLING_IOC})
            if r is None or r.retcode != mt5.TRADE_RETCODE_DONE:
                # Bug #28: a timeout is not a failure; the order may fill late.  Reconcile, close anything that appeared, then stop (no retry).
                rec = order_state.reconcile_order(mt5, sym, MAGIC, known, deals_fn=lambda: _recent_deals(mt5), window_s=RECONCILE_WINDOW_S)
                closed = [order_state_close(mt5, sym, t, vol) for t in rec["tickets"]]
                trips.append({"ok": False, "stage": "open", "retcode": getattr(r, "retcode", None), "comment": getattr(r, "comment", None),
                              "reconcile": rec["state"], "late_fills_closed": closed})
                out[sym] = {"trips": trips, "n_ok": sum(1 for t in trips if t.get("ok")), "commission_per_lot_median": None, "stopped": True}
                print(f"[probe] {sym}: open not DONE (retcode {getattr(r, 'retcode', None)}), reconcile={rec['state']}; STOPPING, no retry", flush=True)
                return out                                  # an order that fails or times out ends the probe: never retried
            time.sleep(HOLD_SECONDS)
            ticket = order_state.position_ticket_of(mt5, r, sym, MAGIC, known)
            if ticket is None:
                trips.append({"ok": False, "stage": "no_position_found"})
                out[sym] = {"trips": trips, "n_ok": 0, "commission_per_lot_median": None, "stopped": True}
                return out
            cr = None
            for _attempt in range(3):
                tk2 = mt5.symbol_info_tick(sym)
                cr = mt5.order_send({"action": mt5.TRADE_ACTION_DEAL, "symbol": sym, "volume": vol, "type": mt5.ORDER_TYPE_SELL, "position": ticket,
                                     "price": tk2.bid, "deviation": 50, "magic": MAGIC, "comment": "study23_cost_probe_close",
                                     "type_time": mt5.ORDER_TIME_GTC, "type_filling": mt5.ORDER_FILLING_IOC})
                if cr is not None and cr.retcode == mt5.TRADE_RETCODE_DONE:
                    break
                time.sleep(1)
            else:
                raise RuntimeError(f"closing the {sym} probe position failed three times; close it by hand in MT5 (magic {MAGIC})")
            time.sleep(2)
            deals = [d for d in (mt5.history_deals_get(position=ticket) or []) if d.position_id == ticket and d.symbol == sym and d.volume > 0]
            comm = sum(abs(d.commission) for d in deals)         # Bug #23: only the deals of OUR position id
            print(f'[probe] {sym}: round trip done, {len(deals)} deals', flush=True)
            trips.append({"ok": len(deals) >= 2, "deals": len(deals), "volume": vol, "commission_account_ccy": float(comm),
                          "fee_account_ccy": float(sum(abs(d.fee) for d in deals)), "per_lot": float(comm / vol),
                          "entries": sorted(int(d.entry) for d in deals), "spread_paid_points": float((tk.ask - tk.bid) / info.point)})
        good = [t for t in trips if t.get("ok")]
        out[sym] = {"trips": trips, "n_ok": len(good),
                    "commission_per_lot_median": float(np.median([t["per_lot"] for t in good])) if good else None}
    return out


# --------------------------------------------------------------------------- report -----------------------------------------
def load_json(name: str) -> dict:
    p = os.path.join(REPO, OUT_DIR, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}


def evaluate(meas: dict, comm: dict, tr_stats: dict, repro: dict) -> dict:
    """Pure function of the committed measurement files."""
    notes, all_in, parts, cpips = [], {}, {}, {}
    syms = meas.get("symbols", {})
    short = [s for s in ALL_SYMBOLS if s not in syms or syms[s]["trading_days"] < MIN_TRADING_DAYS]
    if short:
        notes.append(f"fewer than {MIN_TRADING_DAYS} trading days (or no ticks) for: {', '.join(short)}")
    for p in GATED_PAIRS:
        c = comm.get(p, {})
        all_in[p] = None
        measured = c.get("n_ok", 0) >= MIN_SUCCESSFUL_ROUND_TRIPS and p in syms
        if not measured:
            notes.append(f"{p}: commission unmeasured ({c.get('n_ok', 0)} of {MIN_SUCCESSFUL_ROUND_TRIPS} round trips)")
        else:
            cp = commission_pips(c["commission_per_lot_median"], p, syms[p]["rate_mid"])
            cpips[p] = cp
            parts[p] = {"commission_pips": cp, "spread_pips": None, "max_margin_pips": GROSS_EDGE_PIPS[p] - cp,
                        "edge_over_commission": (GROSS_EDGE_PIPS[p] / cp) if cp > 0 else None}
        if p in short or p not in tr_stats:
            continue
        hist = pd.read_csv(os.path.join(REPO, OUT_DIR, f"spread_hist_{p}.csv"))
        wq = weighted_quantile_points(hist, np.array(tr_stats[p]["hour_weights"]))
        spread = None if wq["points"] is None else wq["points"] / PIP_POINTS
        if not repro.get(p, {}).get("reproduced"):
            notes.append(f"{p}: the regenerated Study 18 trade list does not reproduce the published trade count / gross edge")
        elif measured and spread is not None:
            all_in[p] = spread + cpips[p]
            parts[p].update({"spread_pips": spread, "uncovered_weight": wq["uncovered_weight"]})
    return {"decision": decide(all_in, commission=cpips), "parts": parts, "notes": notes}


def _pips(points) -> str:
    return "n/a" if points is None else f"{points / PIP_POINTS:.2f}"


def render(meas: dict, comm: dict, tr_stats: dict, repro: dict, ev: dict, recost: dict = None) -> str:
    syms = meas.get("symbols", {})
    d = ev["decision"]
    g = meas.get("guard", {})
    L = ["# Study 23 -- retail broker cost re-check (Fusion Markets Zero, demo)", "",
         "Auto-generated by `src/study23_retail_cost.py`; no hand-entered numbers. The decision rule (gate C1) was committed in `af6d515` before any "
         "Fusion tick was read, any order was placed, or Study 18's XGBoost trades were regenerated.", "", "## Verdict", ""]
    if d["c1"] == "FAIL":
        L += ["**C1 FAIL -- forward test CLOSED: no retail broker found is cheap enough.** The all-in cost is at or above the gross edge on both USDJPY and USDCAD. Stop."]
    elif d["c1"] == "PASS":
        L += ["**C1 PASS -- the all-in cost is below the gross edge on at least one pair.** No forward test has been started; the margin and the implied net Sharpe are below for the owner to review first."]
    else:
        L += ["**C1 INCOMPLETE -- neither a pass nor a fail.** " + "; ".join(ev["notes"])]
    L += ["", "| Pair | gross edge (Study 18 XGBoost, pips/trade) | spread at signal hours (pips) | commission (pips) | all-in cost (pips) | margin (pips) | below edge? | Study 13a assumed cost (pips) |",
          "|---|---|---|---|---|---|---|---|"]
    fmt = lambda x, f="{:.3f}": "n/a" if x is None else f.format(x)  # noqa: E731
    for p in GATED_PAIRS:
        v, pt = d["per_pair"][p], ev["parts"].get(p) or {}
        status = "n/a (undecided)" if v is None else ("YES" if v["pass"] else "NO" + (" (commission bound)" if v["decided_by"] == "commission bound" else ""))
        L.append(f"| {p} | {GROSS_EDGE_PIPS[p]:+.3f} | {fmt(pt.get('spread_pips'))} | {fmt(pt.get('commission_pips'))} | {fmt(None if v is None else v['all_in'])} | "
                 f"{fmt(None if v is None else v['margin'], '{:+.3f}')} | {status} | {STUDY13A_COST_PIPS[p]:.3f} |")
    L += ["", "## Logical bound from the commission alone", "",
          "Spread >= 0, so all-in cost >= commission. A pair whose measured commission alone is at or above its gross edge FAILS regardless of spread (a logical bound, not an "
          "amendment of the 10-day requirement). A pair with a measured commission below the edge stays undecided without a spread; its maximum possible margin is gross edge - commission, "
          f"reached only at zero spread. Standard used for the last column: gross edge >= {EDGE_COST_MULTIPLE_MIN:g}x cost.", "",
          "| Pair | gross edge | commission (pips) | max possible margin = edge - commission | edge / commission | meets 2x even at zero spread? | decided by |", "|---|---|---|---|---|---|---|"]
    for p in GATED_PAIRS:
        pt, v = ev["parts"].get(p), d["per_pair"][p]
        if pt:
            ratio = pt["edge_over_commission"]
            L.append(f"| {p} | {GROSS_EDGE_PIPS[p]:+.3f} | {pt['commission_pips']:.3f} | {pt['max_margin_pips']:+.3f} | {fmt(ratio, '{:.2f}x')} | "
                     f"{'YES' if ratio is not None and ratio >= EDGE_COST_MULTIPLE_MIN else 'NO'} | {'commission bound' if v and v['decided_by'] == 'commission bound' else ('all-in cost' if v else 'undecided: no spread measured')} |")
        else:
            L.append(f"| {p} | {GROSS_EDGE_PIPS[p]:+.3f} | n/a (commission not measured) | n/a | n/a | n/a | undecided |")
    if recost:
        L += ["", "## Implied net Sharpe (C1 passed; Study 18 sizing and financing, cost replaced by the measured all-in cost)", "",
              "| Pair | net Sharpe (median of 5 seeds) | per seed |", "|---|---|---|"]
        for p, v in recost.items():
            L.append(f"| {p} | {v['net_sharpe_median_seed']:+.3f} | {', '.join(f'{x:+.2f}' for x in v['per_seed'])} |")
    L += ["", "## Measurement 1: tick history and spreads on the Fusion demo server", "",
          "| Symbol | ticks | trading days with ticks | D1 bars held by the server | first (UTC) | last (UTC) | session-weighted median (pips) | overall median (pips) | p90 (pips) |", "|---|---|---|---|---|---|---|---|---|"]
    for s in ALL_SYMBOLS:
        v = syms.get(s)
        if v:
            L.append(f"| {s}{' (reference)' if s == REFERENCE_PAIR else ''} | {v['n_ticks']:,} | {v['trading_days']} | {v.get('d1_bars_in_window', 'n/a')} | {v['first_utc'][:16]} | {v['last_utc'][:16]} | "
                     f"{_pips(v['session_weighted_median_points'])} | {_pips(v['overall_median_points'])} | {_pips(v['p90_points'])} |")
    L += ["", "## Measurements 2 and 4: spread at the hours the Study 18 baseline traded, and conversion to pips", "",
          "Hour weights come from the regenerated Study 18 XGBoost trade list (5 seeds pooled; each trade's entry and exit weigh 1/2). Pip value per lot in USD at the measured mid: "
          + ", ".join(f"{s} {pip_value_usd_per_lot(s, syms[s]['rate_mid']):.3f} (mid {syms[s]['rate_mid']:.5g})" for s in ALL_SYMBOLS if s in syms) + ".", "",
          "| Pair | regenerated trades (median seed) | Study 18 trades | regenerated gross pips | Study 18 gross pips | reproduced | weight on hours with no Fusion ticks |", "|---|---|---|---|---|---|---|"]
    for p in GATED_PAIRS:
        r = repro.get(p)
        if r:
            unc = ev["parts"].get(p, {}).get("uncovered_weight")
            L.append(f"| {p} | {r['trades_median']:.0f} | {r['trades_study18']} | {r['gross_pips_median']:+.3f} | {r['gross_pips_study18']:+.3f} | "
                     f"{'YES' if r['reproduced'] else 'NO'} | {'n/a' if unc is None else f'{unc:.3f}'} |")
    L += ["", "UTC hour-of-day weights of entries and exits (percent of the mass):", "", "| Pair | " + " | ".join(f"{h:02d}" for h in range(24)) + " |", "|---|" + "---|" * 24]
    for p in GATED_PAIRS:
        if p in tr_stats:
            L.append(f"| {p} | " + " | ".join(f"{100 * x:.0f}" for x in tr_stats[p]["hour_weights"]) + " |")
    L += ["", "## Measurement 3: commission from deal history (grouped by position id)", "",
          "| Symbol | round trips ok | median commission, USD per lot per round trip | per-trip values (USD per lot) | spread at the open (points) |", "|---|---|---|---|---|"]
    for s in ALL_SYMBOLS:
        c = comm.get(s)
        if c:
            ok = [t for t in c["trips"] if t.get("ok")]
            med = c["commission_per_lot_median"]
            per_trip = ", ".join("{:.2f}".format(t["per_lot"]) for t in ok)
            spr = ", ".join("{:.0f}".format(t["spread_paid_points"]) for t in ok)
            L.append(f"| {s} | {c['n_ok']}/{len(c['trips'])} | {'n/a' if med is None else '{:.2f}'.format(med)} | {per_trip} | {spr} |")
    for s_, c_ in comm.items():
        bad = [f"{t.get('stage')} retcode {t.get('retcode')} ({t.get('comment')})" for t in c_["trips"] if not t.get("ok")]
        if bad:
            L.append(f"\nFailed round trips for {s_}: " + "; ".join(bad) + ".")
    L += ["", "## Measurement 5: swap (reference) and rollover crossings in the Study 18 baseline", "",
          "| Symbol | swap long | swap short | swap mode | Study 18 trades crossing 17:00 New York |", "|---|---|---|---|---|"]
    for s in ALL_SYMBOLS:
        v = syms.get(s)
        if v:
            x = tr_stats.get(s)
            cr = "n/a (not a Study 18 baseline pair here)" if not x else f"{100 * x['rollover_crossings_share']:.1f}% of trades (median seed {x['rollover_crossings_median_seed']:.0f})"
            L.append(f"| {s} | {v['swap_long']:+.2f} | {v['swap_short']:+.2f} | {v['swap_mode']} | {cr} |")
    L += ["", "## Account guard and clock", "",
          f"Guard passed: server `{g.get('server')}`, trade_mode {g.get('trade_mode')} (demo), margin_mode {g.get('margin_mode')} (hedging), account currency {g.get('currency')}; "
          f"the login number is not recorded. Server UTC offset by the Bug #4 method: {meas.get('offset', {}).get('offset_hours')} h (bar cross-check agrees: {meas.get('offset', {}).get('agreement')}).",
          "", "## Limits and provenance", ""] + [f"- {n}" for n in DATA_NOTES] + [
          f"- {BROKER_NOTE}.",
          f"- Only the days the server provides are measured (up to {REQUEST_DAYS} requested; shown above). Fewer than {MIN_TRADING_DAYS} trading days makes C1 INCOMPLETE.",
          "- The spread part is the hour-weighted median of the ticks' (ask - bid); a round trip is charged one full spread. Slippage and requotes are not modelled; the probe table shows the spread at the open of each round trip.",
          "- The Study 18 XGBoost trade list was regenerated with Study 18's own code and seeds and is checked against the published trade counts and gross edges (tolerances in the constants); a failed reproduction makes C1 INCOMPLETE.",
          "", "## Amendments", ""] + ([f"- {a}: {b}" for a, b in AMENDMENTS] or ["- none"])
    return "\n".join(L) + "\n"


def readme_status(repo: str) -> str:
    p = os.path.join(repo, OUT_DIR, "results.json")
    if not os.path.exists(p):
        return "Study 23 (retail broker cost re-check, `results/study23/FINDINGS.md`): not run yet"
    r = json.load(open(p, encoding="utf-8"))
    cells = [(f"{k} all-in {v['all_in']:.2f} vs edge {v['edge']:.2f} pips" if v["all_in"] is not None else f"{k} commission {v['commission_pips']:.2f} >= edge {v['edge']:.2f} pips")
             for k, v in r["decision"]["per_pair"].items() if v]
    return f"Study 23 (retail broker cost re-check, `results/study23/FINDINGS.md`): C1 {r['decision']['c1']}" + (f" ({'; '.join(cells)})" if cells else "")


def main() -> None:
    os.chdir(REPO)
    os.makedirs(CACHE, exist_ok=True)
    stage = sys.argv[1] if len(sys.argv) > 1 else "report"

    def save(name, obj):
        json.dump(obj, open(os.path.join(OUT_DIR, name), "w", encoding="utf-8"), indent=1, default=float)

    if stage == "trades":
        tr = regenerate_xgb_trades()
        pickle.dump(tr, open(os.path.join(CACHE, "trades.pkl"), "wb"))
        rep = reproduction(tr)
        save("study18_repro.json", {"repro": rep, "hours": trade_hour_stats(tr)})
        print(json.dumps(rep, indent=1))
    elif stage == "ticks":
        mt5 = _mt5()
        try:
            g = require_guard(mt5)
            syms = tuple(a for a in sys.argv[2:] if a in ALL_SYMBOLS) or ALL_SYMBOLS      # one symbol per call keeps each call short
            m = measure_ticks(mt5, g, syms)
            old = load_json("measurements.json")
            m["symbols"] = {**old.get("symbols", {}), **m["symbols"]}
            m["guard"] = g
            save("measurements.json", m)
            print({s: (v["trading_days"], v["n_ticks"]) for s, v in m["symbols"].items()})
        finally:
            mt5.shutdown()
    elif stage == "rates":
        mt5 = _mt5()
        try:
            require_guard(mt5)
            m = load_json("measurements.json")
            for sym in ALL_SYMBOLS:
                tk = mt5.symbol_info_tick(sym)
                m["symbols"][sym]["rate_mid"] = float((tk.bid + tk.ask) / 2)
                m["symbols"][sym]["rate_bid_ask"] = [float(tk.bid), float(tk.ask)]
                m["symbols"][sym]["rate_refreshed_utc"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
            save("measurements.json", m)
            print({s_: v["rate_mid"] for s_, v in m["symbols"].items()})
        finally:
            mt5.shutdown()
    elif stage == "probe":
        if not live_guard.consume_flag():
            live_guard.refuse(__file__, f"the probe places market orders; start it with {live_guard.FLAG}")
        mt5 = _mt5()
        try:
            require_guard(mt5)
            live_guard.startup_guard(mt5, __file__)
            syms = tuple(a for a in sys.argv[2:] if a in ALL_SYMBOLS) or ALL_SYMBOLS
            c = {**load_json("commission.json"), **commission_probe(mt5, syms)}
            save("commission.json", c)
            print({s: (v["n_ok"], v["commission_per_lot_median"]) for s, v in c.items()})
        finally:
            mt5.shutdown()
    else:
        meas, comm, st = load_json("measurements.json"), load_json("commission.json"), load_json("study18_repro.json")
        ev = evaluate(meas, comm, st.get("hours", {}), st.get("repro", {}))
        recost = None
        if ev["decision"]["c1"] == "PASS":
            pk = os.path.join(CACHE, "trades.pkl")
            tr = pickle.load(open(pk, "rb")) if os.path.exists(pk) else regenerate_xgb_trades()
            recost = recost_net_sharpe(tr, {p: (v["all_in"] if v else None) for p, v in ev["decision"]["per_pair"].items()})
        save("results.json", {"decision": ev["decision"], "parts": ev["parts"], "notes": ev["notes"], "recost": recost})
        open(os.path.join(OUT_DIR, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(
            render(meas, comm, st.get("hours", {}), st.get("repro", {}), ev, recost))
        print(readme_status(REPO))


if __name__ == "__main__":
    main()
