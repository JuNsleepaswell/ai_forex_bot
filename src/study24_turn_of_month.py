#!/usr/bin/env python3
"""
study24_turn_of_month.py -- Study 24: the turn-of-the-month (ToM) effect in US500.  ONE SCREEN.

Hypothesis ("who loses"), stated before any result: scheduled month-end flows (payroll contributions into retirement accounts, pension
payments) push US equities up around the turn of the month regardless of price; sellers into that demand lose to anyone positioned before it.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No return has been computed and no price file has been pulled.  The only
things read before this commit (neither is a return): the US500 swap fields from the MT5 terminal (symbol_info), and the per-year measured cost
already committed by Study 22 (results/study22/results.json, by_year[].cost_bp).  The implementation is added in a LATER commit;
tests/test_study24_turn_of_month.py fails if the constants block changes after the gates commit.  Decisions made after results are recorded
ONLY as dated AMENDMENTS outside the constants block.  If T1, T4 or T5 fails the idea is KILLED.

Three points in the brief were ambiguous; they are resolved here, BEFORE any return, and listed so they can be challenged:
  1. "5-day windows": the ToM window (days -1 to +3, there is no day 0) is FOUR daily returns (-1, +1, +2, +3) between FIVE closes (day -2
     close to day +3 close).  Every comparison window below therefore has the SAME length: four daily returns.
  2. "sub-periods" and "the most recent sub-period (2017-2026)": equal thirds of 1990-2026 would end in 2014, not 2017, so the three
     sub-periods are FIXED calendar blocks (SUBPERIODS below); the last is 2017-2026.
  3. The swap was read from the terminal as connected (FusionMarkets-Demo), not from MetaQuotes-Demo as the brief assumed: the terminal is no
     longer logged into MetaQuotes-Demo.  The server is recorded in the constants and in FINDINGS; a report-only sensitivity shows the result at
     zero financing and at twice the swap.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-16; committed BEFORE any return is computed)
# =============================================================================================

# ---- instruments and data -------------------------------------------------------------------------------------
SIGNAL_TICKER = "^GSPC"                 # S&P 500 daily closes from yfinance (price index; dividends not included)
SAMPLE_START = "1990-01-01"             # first ^GSPC date requested
SAMPLE_END = "2026-12-14"               # last complete ^GSPC day when the data are pulled (as in Study 22)
# Trading days = the dates of ^GSPC daily bars with a non-NaN Close (NYSE sessions); the file is committed with the implementation commit.
TRADED_INSTRUMENT = "US500"             # the CFD the cost data describe; returns are computed on ^GSPC closes (the CFD tracks it, Study 22 validation r = 0.975)

# ---- the ToM window (fixed; no window search) ------------------------------------------------------------------
# Month m: day -1 = the LAST trading day of m; days +1, +2, +3 = the first three trading days of m+1 (no day 0).  Position: LONG one unit of
# notional, entered at the CLOSE of day -2 (the trading day before the last one), exited at the CLOSE of day +3.  Window return =
# ln(close day +3 / close day -2) = the sum of four daily log returns (days -1, +1, +2, +3).  One trade per month; the last month is
# used only if its day +3 is on or before SAMPLE_END.
WINDOW_ENTRY_DAY = -2
WINDOW_EXIT_DAY = 3
WINDOW_RETURNS = 4                      # daily returns in the window (days -1, +1, +2, +3); every comparison window has this length
VARIANT_ENTRY_DAY = -5                  # REPORT-ONLY earlier-shifted window: days -4 .. +1 (five returns), entry close day -5, exit close day +1
VARIANT_EXIT_DAY = 1

# ---- costs (net returns) ---------------------------------------------------------------------------------------
# Spread: the US500 round-trip cost in bp of the mid for the calendar year of the ENTRY date, taken from Study 22's measurement
# (results/study22/results.json -> instruments.US500.by_year[].cost_bp, the median over days of the mean of the entry and exit spreads at
# 15:30 / 16:00 ET, MetaQuotes-Demo).  Years before 2017 (no tick history): the MAXIMUM by-year cost over 2017-2026 (conservative, stated).
# The cost is split half at the entry day and half at the exit day.  No commission (index CFD, as in Study 22).
COST_BEFORE_FIRST_MEASURED_YEAR = "max_by_year"
COST_SOURCE = "results/study22/results.json instruments.US500.by_year[].cost_bp"
# Financing: swap LONG read from MT5 symbol_info("US500") before this commit (read-only, no price or return looked at):
SWAP_SERVER = "FusionMarkets-Demo"      # the terminal's connected server at the read; NOT MetaQuotes-Demo (see point 3 above)
SWAP_LONG = -6.44                       # symbol_info.swap_long
SWAP_SHORT = 2.02                       # symbol_info.swap_short (not used: the strategy is long only)
SWAP_MODE = 5                           # SYMBOL_SWAP_MODE_INTEREST_CURRENT: swap_long is an ANNUAL PERCENT of the position's current value
SWAP_ROLLOVER3DAYS = 5                  # weekday (0 = Sunday) on which three nights are charged: Friday
# Charge = SWAP_LONG / 100 * nights / 365 of notional, where nights = the number of CALENDAR days from the entry date to the exit date (a weekend
# is therefore three nights, as the Friday triple rolls it).  The same flat rate is applied to EVERY year, including years in which rates
# were different (a stated simplification; the zero-financing and double-swap sensitivities below are report-only).  Each night's charge is
# booked on the day the night ends.
SWAP_DAYS_IN_YEAR = 365

# ---- sharpe -----------------------------------------------------------------------------------------------------
# Daily series over EVERY ^GSPC trading day in the sample: the daily log return on days the position is held (each of the four window
# returns, less that day's share of spread and swap), 0.0 on the days it is flat.  Sharpe = mean / std * sqrt(ANN_DAYS) of that series.
ANN_DAYS = 252

# ---- sub-periods (fixed calendar blocks by the window's ENTRY month) ---------------------------------------------
SUBPERIODS = (("1990-2003", "1990-01", "2003-12"), ("2004-2016", "2004-01", "2016-12"), ("2017-2026", "2017-01", "2026-12"))
N_SUBPERIODS = len(SUBPERIODS)

# ---- GATES (all on the ToM window, full sample unless stated) -----------------------------------------------------
# T1: mean ToM-window log return minus the mean log return of the BASELINE windows; Welch t-statistic >= 2 and the difference > 0.
#     BASELINE = for each month, the trading days from day +4 to day -2 are tiled, starting right after the ToM window, into consecutive
#     blocks of WINDOW_RETURNS daily returns (a block is the ln of its last close over the close before its first day); leftover days that do
#     not fill a block are dropped.  Blocks never overlap each other or any ToM window, so the observations are not overlapping.
GATE_T1_MIN_T = 2.0
# T2: net Sharpe of the ToM-only strategy > 0.5 after spread and financing.
GATE_T2_NET_SHARPE = 0.5
# T3: net window return > 0 (mean over the windows entered in the sub-period) in >= 2 of the 3 SUBPERIODS.
GATE_T3_MIN_POSITIVE_SUBPERIODS = 2
# T4: net Sharpe > 0 in the LAST sub-period (2017-2026, the CFD era).
GATE_T4_RECENT_NET_SHARPE = 0.0
# T5: the strategy's NET Sharpe must exceed the 95th percentile of NULL_DRAWS random-window strategies.  One null draw: for EVERY month, a
#     random start is drawn uniformly among the month's trading days such that a window of WINDOW_RETURNS returns (same entry-to-exit holding
#     length, same costs: that year's spread, swap for the actual calendar nights) fits inside the sample; each month holds one such window; the
#     draw's net Sharpe is computed on the same daily-series definition as above.
GATE_T5_PERCENTILE = 95
NULL_DRAWS = 1000
NULL_SEED = 24
GATES = ("T1", "T2", "T3", "T4", "T5")
GATES_THAT_KILL = ("T1", "T4", "T5")    # CLOSING RULE: if T1, T4 or T5 fails the idea is KILLED; record and stop
GATES_COUNTED_IN_TALLY = len(GATES)     # five gates registered in results/gate_registry.csv, counted even if the idea is killed
NEAR_MISS_FRAC = 0.10

# ---- REPORT-ONLY (never gates) ----------------------------------------------------------------------------------
# * the earlier-shifted variant window (days -4 .. +1), same statistics (mean gross / net window return, net Sharpe, T1-style t);
# * the strategy's net Sharpe versus buy-and-hold ^GSPC (log price return, no financing, no costs) over the same days, and the share of days held;
# * per-year gross and net returns of the strategy (sum of the window log returns entered in the year);
# * the end-of-month reversal reference: r_last = the log return over the last five trading days of the month, r_next = the log return of the
#   next calendar month; the Pearson correlation and the OLS slope (HAC-free t) of r_next on r_last, and the share of months with opposite signs;
# * sensitivities of the net result: zero financing, twice the swap;
# * the gross (cost-free) numbers beside every net one.
SENSITIVITY_SWAP_MULTIPLES = (0.0, 2.0)

OUT_DIR = "results/study24"

# =============================================================================================

# =============================================================================================
# IMPLEMENTATION (added after the constants were committed in e749fac; the constants block above is frozen)
import json  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

SQRT_D = np.sqrt(ANN_DAYS)
DATA_DIR = os.path.join(REPO, OUT_DIR)
AMENDMENTS: list = [       # dated, post-constants decisions ONLY (outside the frozen block)
    ("2026-12-16", "Implementation clarification made BEFORE any result (not a rule change): in the T5 null, windows are drawn month by month in "
                   "date order and a drawn entry may not precede the previous drawn window's exit close, so no two null windows overlap (the ToM windows "
                   "never overlap each other); the draw is uniform over the entries that satisfy this and fit inside the sample."),
]


# --------------------------------------------------------------------------- data ---------------------------------
def load_prices(path: str | None = None) -> pd.Series:
    df = pd.read_csv(path or os.path.join(DATA_DIR, "gspc_daily.csv"), parse_dates=["Date"])
    s = df.set_index("Date")["Close"].astype(float).dropna().sort_index()
    return s[(s.index >= pd.Timestamp(SAMPLE_START)) & (s.index <= pd.Timestamp(SAMPLE_END))]


def load_costs_bp(path: str | None = None) -> dict:
    """{year: round-trip spread cost in bp} from Study 22 (2017-2026); every earlier year gets the maximum measured year."""
    r = json.load(open(path or os.path.join(REPO, COST_SOURCE.split(" ")[0]), encoding="utf-8"))
    by = {int(y["year"]): float(y["cost_bp"]) for y in r["instruments"][TRADED_INSTRUMENT]["by_year"]}
    return by


def cost_for_year(costs: dict, year: int) -> float:
    return costs[year] if year in costs else max(costs.values())


# --------------------------------------------------------------------------- windows -----------------------------
def month_last_idx(dates: pd.DatetimeIndex) -> list:
    """Position of the last trading day of every month that is FOLLOWED by a later month in the data (so that its last day is known)."""
    ym = dates.year * 12 + dates.month
    out = []
    for i in range(len(dates) - 1):
        if ym[i + 1] != ym[i]:
            out.append(i)
    return out


def tom_windows(dates: pd.DatetimeIndex, entry_day: int = WINDOW_ENTRY_DAY, exit_day: int = WINDOW_EXIT_DAY) -> list:
    """[(entry_idx, exit_idx, month_label)] with day -1 = the last trading day L of the month: entry close = L + entry_day + 1, exit close = L + exit_day
    (days after the turn count +1, +2, +3 as L+1, L+2, L+3; days before count -1 as L, -2 as L-1, ...)."""
    out, n = [], len(dates)
    for L in month_last_idx(dates):
        e = L + entry_day + 1
        x = L + exit_day
        if e >= 0 and x < n:
            out.append((e, x, dates[L].strftime("%Y-%m")))
    return out


def baseline_blocks(windows: list, n_returns: int = WINDOW_RETURNS) -> list:
    """Non-overlapping blocks of n_returns daily returns tiled right after each ToM window, up to the next window's entry close.
    Returns [(start_idx, end_idx)] with end = start + n_returns (close to close)."""
    blocks = []
    for k in range(len(windows) - 1):
        x, e_next = windows[k][1], windows[k + 1][0]
        s = x
        while s + n_returns <= e_next:
            blocks.append((s, s + n_returns))
            s += n_returns
    return blocks


# --------------------------------------------------------------------------- returns -----------------------------
def daily_parts(prices: pd.Series, swap_long: float = SWAP_LONG) -> tuple:
    """(log return r[k], swap charge sw[k]) for k = 1..N-1 (index 0 is padded with 0).  sw is the long's financing booked on the day the night(s) end."""
    p = prices.values
    r = np.zeros(len(p))
    r[1:] = np.log(p[1:] / p[:-1])
    nights = np.zeros(len(p))
    nights[1:] = np.diff(prices.index.values).astype("timedelta64[D]").astype(int)
    sw = swap_long / 100.0 * nights / SWAP_DAYS_IN_YEAR
    return r, sw


def window_daily(r, sw, e: int, x: int, cost_bp: float, net: bool = True) -> np.ndarray:
    """The daily returns of one held window (days e+1 .. x): log returns, plus swap and half the spread at each end when net."""
    v = r[e + 1:x + 1].copy()
    if net:
        v = v + sw[e + 1:x + 1]
        v[0] -= cost_bp / 2e4
        v[-1] -= cost_bp / 2e4
    return v


def series_from_windows(n: int, r, sw, windows: list, cost_of, net: bool = True) -> np.ndarray:
    """The full-length daily strategy series (0 when flat).  cost_of(entry_idx) -> bp."""
    s = np.zeros(n)
    for e, x, _ in windows:
        s[e + 1:x + 1] += window_daily(r, sw, e, x, cost_of(e), net)
    return s


def sharpe(x) -> float:
    x = np.asarray(x, float)
    if len(x) < 20 or np.std(x, ddof=1) == 0:
        return float("nan")
    return float(np.mean(x) / np.std(x, ddof=1) * SQRT_D)


def welch_t(a, b) -> float:
    a, b = np.asarray(a, float), np.asarray(b, float)
    se = np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    return float((a.mean() - b.mean()) / se) if se > 0 else float("nan")


def window_returns(r, sw, windows: list, cost_of, net: bool) -> np.ndarray:
    return np.array([window_daily(r, sw, e, x, cost_of(e), net).sum() for e, x, _ in windows])


# --------------------------------------------------------------------------- null (T5) ----------------------------
def month_ranges(dates: pd.DatetimeIndex, windows: list) -> list:
    """(lo, hi) range of entry closes available to the null window of each ToM month: the trading days of that calendar month (positions)."""
    out = []
    for _, _, lab in windows:
        m = (dates.year * 100 + dates.month) == int(lab[:4]) * 100 + int(lab[5:])
        pos = np.flatnonzero(m)
        out.append((int(pos[0]), int(pos[-1])))
    return out


def null_sharpes(n, r, sw, ranges: list, cost_arr, n_returns: int = WINDOW_RETURNS, draws: int = NULL_DRAWS, seed: int = NULL_SEED) -> np.ndarray:
    """NET Sharpe of `draws` random-window strategies: one window of n_returns returns per month, uniform among the month's entry closes that do
    not precede the previous window's exit close and that fit inside the sample.  cost_arr[i] = spread cost bp for an entry at index i."""
    rng = np.random.default_rng(seed)
    prev_exit = np.full(draws, -1)
    s1 = np.zeros(draws)
    s2 = np.zeros(draws)
    rr = r
    for lo, hi in ranges:
        hi = min(hi, n - 1 - n_returns)
        lo_eff = np.maximum(lo, prev_exit)
        span = np.maximum(hi - lo_eff + 1, 1)
        e = lo_eff + np.floor(rng.random(draws) * span).astype(int)
        e = np.minimum(e, hi)
        idx = e[:, None] + 1 + np.arange(n_returns)[None, :]
        v = rr[idx] + sw[idx]
        c = cost_arr[e] / 2e4
        v[:, 0] -= c
        v[:, -1] -= c
        s1 += v.sum(axis=1)
        s2 += (v ** 2).sum(axis=1)
        prev_exit = e + n_returns
    m = n - 1                                               # daily returns 1..N-1
    mean = s1 / m
    var = (s2 - m * mean ** 2) / (m - 1)
    return mean / np.sqrt(var) * SQRT_D


# --------------------------------------------------------------------------- the study ---------------------------
def sub_of(label: str) -> str | None:
    for name, a, b in SUBPERIODS:
        if a <= label <= b:
            return name
    return None


def regress(x, y) -> dict:
    x, y = np.asarray(x, float), np.asarray(y, float)
    n = len(x)
    if n < 10:
        return {"n": n, "corr": None, "slope": None, "t": None}
    b = np.cov(x, y, ddof=1)[0, 1] / x.var(ddof=1)
    a = y.mean() - b * x.mean()
    res = y - a - b * x
    se = np.sqrt(res.var(ddof=2) / (x.var(ddof=1) * (n - 1)))
    return {"n": n, "corr": float(np.corrcoef(x, y)[0, 1]), "slope": float(b), "t": float(b / se)}


def run(prices: pd.Series, costs: dict) -> dict:
    dates, n = prices.index, len(prices)
    p = prices.values
    r, sw = daily_parts(prices)
    years = dates.year.values
    cost_arr = np.array([cost_for_year(costs, int(y)) for y in years])
    cost_of = lambda e: cost_arr[e]  # noqa: E731
    win = tom_windows(dates)
    out = {"n_days": n, "first_day": str(dates[0].date()), "last_day": str(dates[-1].date()), "n_windows": len(win),
           "first_window": win[0][2], "last_window": win[-1][2], "cost_bp_by_year_used": {int(y): float(cost_for_year(costs, int(y))) for y in sorted(set(years))}}

    # ---- T1
    blocks = baseline_blocks(win)
    tom_gross = window_returns(r, sw, win, cost_of, False)
    base = np.array([np.log(p[b] / p[a]) for a, b in blocks])
    t1 = welch_t(tom_gross, base)
    out["T1"] = {"n_tom": len(tom_gross), "n_baseline": len(base), "mean_tom_bp": float(tom_gross.mean() * 1e4), "mean_base_bp": float(base.mean() * 1e4),
                 "diff_bp": float((tom_gross.mean() - base.mean()) * 1e4), "t": t1, "pass": bool(t1 >= GATE_T1_MIN_T and tom_gross.mean() > base.mean())}

    # ---- T2 / T3 / T4
    s_net = series_from_windows(n, r, sw, win, cost_of, True)[1:]
    s_gross = series_from_windows(n, r, sw, win, cost_of, False)[1:]
    net_win = window_returns(r, sw, win, cost_of, True)
    sh_net, sh_gross = sharpe(s_net), sharpe(s_gross)
    out["T2"] = {"net_sharpe": sh_net, "gross_sharpe": sh_gross, "mean_net_window_bp": float(net_win.mean() * 1e4),
                 "mean_gross_window_bp": float(tom_gross.mean() * 1e4), "pass": bool(sh_net > GATE_T2_NET_SHARPE)}
    lab = [w[2] for w in win]
    subs = {}
    for name, a, b in SUBPERIODS:
        idx = [i for i, l in enumerate(lab) if a <= l <= b]
        subs[name] = {"n_windows": len(idx), "mean_net_window_bp": float(net_win[idx].mean() * 1e4) if idx else None,
                      "mean_gross_window_bp": float(tom_gross[idx].mean() * 1e4) if idx else None}
    npos = sum(1 for v in subs.values() if v["mean_net_window_bp"] is not None and v["mean_net_window_bp"] > 0)
    out["T3"] = {"subperiods": subs, "n_positive": npos, "pass": bool(npos >= GATE_T3_MIN_POSITIVE_SUBPERIODS)}
    last_name, last_a, last_b = SUBPERIODS[-1]
    in_last = np.array([f"{d.year}-{d.month:02d}" for d in dates[1:]])
    msk = (in_last >= last_a) & (in_last <= last_b)
    sh_last = sharpe(s_net[msk])
    out["T4"] = {"period": last_name, "net_sharpe": sh_last, "gross_sharpe": sharpe(s_gross[msk]), "n_days": int(msk.sum()),
                 "pass": bool(sh_last > GATE_T4_RECENT_NET_SHARPE)}

    # ---- T5
    ns = null_sharpes(n, r, sw, month_ranges(dates, win), cost_arr)
    pct = float(np.percentile(ns, GATE_T5_PERCENTILE))
    out["T5"] = {"strategy_net_sharpe": sh_net, "null_p95": pct, "null_median": float(np.median(ns)), "null_mean": float(ns.mean()),
                 "share_below": float((ns < sh_net).mean()), "draws": len(ns), "pass": bool(sh_net > pct)}

    killed = any(not out[g]["pass"] for g in GATES_THAT_KILL)
    out["gates"] = {g: bool(out[g]["pass"]) for g in GATES}
    out["killed"] = bool(killed)

    # ---- report-only
    held = int((s_net != 0).sum())
    bh = np.log(p[1:] / p[:-1])
    out["report"] = {"time_in_market": held / (n - 1), "buy_hold_sharpe": sharpe(bh), "buy_hold_mean_ann_pct": float(bh.mean() * ANN_DAYS * 100),
                     "strategy_mean_ann_pct": float(s_net.mean() * ANN_DAYS * 100)}
    vw = tom_windows(dates, VARIANT_ENTRY_DAY, VARIANT_EXIT_DAY)
    vg = window_returns(r, sw, vw, cost_of, False)
    vn = window_returns(r, sw, vw, cost_of, True)
    vs = series_from_windows(n, r, sw, vw, cost_of, True)[1:]
    vb = np.array([np.log(p[b] / p[a]) for a, b in baseline_blocks(vw, 5)])
    out["report"]["variant"] = {"n_windows": len(vw), "mean_gross_bp": float(vg.mean() * 1e4), "mean_net_bp": float(vn.mean() * 1e4),
                                "net_sharpe": sharpe(vs), "t_vs_baseline": welch_t(vg, vb) if len(vb) > 10 else None}
    peryear = {}
    for (e, x, l), g, nn in zip(win, tom_gross, net_win):
        d = peryear.setdefault(int(dates[e].year), [0, 0.0, 0.0])
        d[0] += 1
        d[1] += g
        d[2] += nn
    out["report"]["per_year"] = [{"year": y, "n": v[0], "gross_pct": v[1] * 100, "net_pct": v[2] * 100} for y, v in sorted(peryear.items())]
    sens = {}
    for m in SENSITIVITY_SWAP_MULTIPLES:
        r2, sw2 = daily_parts(prices, SWAP_LONG * m)
        s2 = series_from_windows(n, r2, sw2, win, cost_of, True)[1:]
        sens[str(m)] = {"net_sharpe": sharpe(s2), "mean_net_window_bp": float(window_returns(r2, sw2, win, cost_of, True).mean() * 1e4)}
    out["report"]["swap_sensitivity"] = sens
    # end-of-month reversal reference
    L = month_last_idx(dates)
    xs, ys = [], []
    for a, b in zip(L[:-1], L[1:]):
        if a - 5 >= 0:
            xs.append(np.log(p[a] / p[a - 5]))
            ys.append(np.log(p[b] / p[a]))
    reg = regress(xs, ys)
    reg["opposite_sign_share"] = float((np.sign(xs) != np.sign(ys)).mean()) if xs else None
    out["report"]["reversal"] = reg
    out["subperiod_names"] = [s[0] for s in SUBPERIODS]
    return out


# --------------------------------------------------------------------------- report -------------------------------
def near_miss(value: float, threshold: float, higher_is_better: bool = True) -> bool:
    if value is None or threshold == 0:
        return False
    return abs(value - threshold) <= NEAR_MISS_FRAC * abs(threshold)


def render(res: dict) -> str:
    g, rp = res["gates"], res["report"]
    f = lambda x, d=3: "n/a" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:+.{d}f}"  # noqa: E731
    T1, T2, T3, T4, T5 = (res[k] for k in ("T1", "T2", "T3", "T4", "T5"))
    L = ["# Study 24 -- turn-of-the-month effect in US500 (one screen)", "",
         f"**{'IDEA KILLED' if res['killed'] else 'NOT KILLED'}** (closing rule: T1, T4 or T5 fails). Generated by `src/study24_turn_of_month.py`; no number below was typed by hand.", "",
         f"Sample: ^GSPC daily closes {res['first_day']} .. {res['last_day']} ({res['n_days']} days); {res['n_windows']} monthly windows ({res['first_window']} .. {res['last_window']}); "
         f"entry = close of day {WINDOW_ENTRY_DAY}, exit = close of day +{WINDOW_EXIT_DAY} ({WINDOW_RETURNS} daily returns).", "",
         "## Gates", "", "| gate | statistic | threshold | verdict |", "|---|---|---|---|",
         f"| T1 | ToM mean {T1['mean_tom_bp']:+.1f} bp vs baseline {T1['mean_base_bp']:+.1f} bp ({T1['n_tom']} vs {T1['n_baseline']} windows), Welch t = {f(T1['t'], 2)} | t >= {GATE_T1_MIN_T:g} and difference > 0 | **{'PASS' if g['T1'] else 'FAIL'}**{' (near miss)' if not g['T1'] and near_miss(T1['t'], GATE_T1_MIN_T) else ''} |",
         f"| T2 | net Sharpe {f(T2['net_sharpe'])} (gross {f(T2['gross_sharpe'])}) | > {GATE_T2_NET_SHARPE} | **{'PASS' if g['T2'] else 'FAIL'}**{' (near miss)' if not g['T2'] and near_miss(T2['net_sharpe'], GATE_T2_NET_SHARPE) else ''} |",
         f"| T3 | net window return > 0 in {T3['n_positive']} of {N_SUBPERIODS} sub-periods | >= {GATE_T3_MIN_POSITIVE_SUBPERIODS} | **{'PASS' if g['T3'] else 'FAIL'}** |",
         f"| T4 | net Sharpe {f(T4['net_sharpe'])} in {T4['period']} ({T4['n_days']} days; gross {f(T4['gross_sharpe'])}) | > {GATE_T4_RECENT_NET_SHARPE} | **{'PASS' if g['T4'] else 'FAIL'}** |",
         f"| T5 | net Sharpe {f(T5['strategy_net_sharpe'])} vs null p{GATE_T5_PERCENTILE} {f(T5['null_p95'])} (null median {f(T5['null_median'])}; strategy above {T5['share_below'] * 100:.1f}% of {T5['draws']} draws) | > p{GATE_T5_PERCENTILE} | **{'PASS' if g['T5'] else 'FAIL'}** |", "",
         "## Sub-periods (windows by entry month)", "", "| sub-period | windows | mean gross window (bp) | mean net window (bp) |", "|---|---|---|---|"]
    for name, v in T3["subperiods"].items():
        L.append(f"| {name} | {v['n_windows']} | {f(v['mean_gross_window_bp'], 1)} | {f(v['mean_net_window_bp'], 1)} |")
    sv = rp["variant"]
    L += ["", "## Report-only (never gates)", "",
          f"- Time in market {rp['time_in_market'] * 100:.1f}% of days. Strategy net Sharpe {f(T2['net_sharpe'])} vs buy-and-hold ^GSPC (log price return, no financing, no costs) {f(rp['buy_hold_sharpe'])}; "
          f"annualised mean return {rp['strategy_mean_ann_pct']:+.2f}% (strategy, net) vs {rp['buy_hold_mean_ann_pct']:+.2f}% (buy-and-hold).",
          f"- Earlier-shifted variant (days -4..+1, {sv['n_windows']} windows): mean gross {sv['mean_gross_bp']:+.1f} bp, net {sv['mean_net_bp']:+.1f} bp, net Sharpe {f(sv['net_sharpe'])}, Welch t vs baseline {f(sv['t_vs_baseline'], 2)}.",
          "- Financing sensitivity of the net result: " + "; ".join(f"swap x{k}: net Sharpe {f(v['net_sharpe'])}, mean net window {v['mean_net_window_bp']:+.1f} bp" for k, v in rp["swap_sensitivity"].items()) + ".",
          f"- End-of-month reversal reference (not gated): last five trading days of the month vs the next month's return: n = {rp['reversal']['n']}, correlation {f(rp['reversal']['corr'])}, "
          f"slope {f(rp['reversal']['slope'])} (t = {f(rp['reversal']['t'], 2)}), opposite signs in {rp['reversal']['opposite_sign_share'] * 100:.1f}% of months.", "",
          "### Per year (sum of the window log returns entered in the year)", "", "| year | windows | gross % | net % |", "|---|---|---|---|"]
    for y in rp["per_year"]:
        L.append(f"| {y['year']} | {y['n']} | {y['gross_pct']:+.2f} | {y['net_pct']:+.2f} |")
    L += ["", "## Data and cost notes", "",
          f"- Returns are on ^GSPC closes (yfinance, price index, no dividends); the CFD tracks it (Study 22 validation r = 0.975). The cost data describe US500 on MetaQuotes-Demo.",
          f"- Spread: Study 22's measured round-trip cost by year (bp of mid; {min(res['cost_bp_by_year_used'].values()):.2f}-{max(res['cost_bp_by_year_used'].values()):.2f} bp used), taken at 15:30-16:00 ET as a proxy for the close; years before 2017 are charged the maximum measured year. Half at entry, half at exit.",
          f"- Financing: swap long {SWAP_LONG} (annual percent of position value, mode {SWAP_MODE}), read from **{SWAP_SERVER}** -- NOT MetaQuotes-Demo as the brief assumed; charged per calendar night (Friday triple), the same rate in every year including years of different interest rates.",
          "- The brief's \"5-day windows\" are four daily returns between five closes; every comparison window has the same four returns. Sub-periods are fixed calendar blocks so that the last one is 2017-2026.",
          "", "## Amendments", ""] + ([f"- {a}: {b}" for a, b in AMENDMENTS] or ["- none"])
    return "\n".join(L) + "\n"


def readme_status(repo: str) -> str:
    p = os.path.join(repo, OUT_DIR, "results.json")
    if not os.path.exists(p):
        return "Study 24 (turn-of-the-month effect in US500, one screen): not yet run."
    r = json.load(open(p, encoding="utf-8"))
    gs = ", ".join(f"{k} {'PASS' if r['gates'][k] else 'FAIL'}" for k in GATES)
    return (f"Study 24 (turn-of-the-month effect in US500, one screen, `{OUT_DIR}/FINDINGS.md`): ToM window {r['T1']['mean_tom_bp']:+.1f} bp vs baseline {r['T1']['mean_base_bp']:+.1f} bp "
            f"(t {r['T1']['t']:+.2f}), net Sharpe {r['T2']['net_sharpe']:+.3f}; {gs} -- {'idea KILLED' if r['killed'] else 'not killed'}")


def main() -> None:
    prices = load_prices()
    res = run(prices, load_costs_bp())
    os.makedirs(DATA_DIR, exist_ok=True)
    json.dump(res, open(os.path.join(DATA_DIR, "results.json"), "w", encoding="utf-8"), indent=1)
    open(os.path.join(DATA_DIR, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render(res))
    print(readme_status(REPO))


if __name__ == "__main__":
    main()
