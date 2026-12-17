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
import json  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, SRC)
import study30_data as sd  # noqa: E402

DEV_BARS_END = "2022-01-01"        # the last bar a DEV run may read: the return of 2021-12-31 ends at this open.  DEV code never sees later bars.


# ---- signals and positions ------------------------------------------------------------------------------------------------------------------------------
def rule_signals(close: pd.Series, rules=RULES) -> pd.DataFrame:
    """0/1 per rule from information through close_t only (row t = decided at close t).  A rule is flat until its lookback exists."""
    out = {}
    for kind, L in rules:
        if kind == "SMA":
            m = close.rolling(L).mean()
            s = (close > m) & m.notna()
        elif kind == "TSMOM":
            prev = close.shift(L)
            s = (close / prev - 1.0 > 0) & prev.notna()
        else:
            raise ValueError(kind)
        out[f"{kind}{L}"] = s.astype(float)
    return pd.DataFrame(out)


def ensemble_signal(sig: pd.DataFrame) -> pd.Series:
    return sig.mean(axis=1)                                   # fraction of the rules that are long: 0, 1/6, ..., 1


def to_return_day(sig_t: pd.Series) -> pd.Series:
    """pos_d = the position decided at close[d-1]."""
    return sig_t.shift(1)


def open_to_open(open_: pd.Series) -> pd.Series:
    """r_d = open[d+1] / open[d] - 1, indexed by d; the last bar has no return."""
    return (open_.shift(-1) / open_ - 1.0)


# ---- simulation -------------------------------------------------------------------------------------------------------------------------------------------
def simulate(pos: pd.Series, r: pd.Series, cost: float) -> pd.DataFrame:
    """net_d = pos_d * r_d - cost * |pos_d - pos_{d-1}|; the position before the first day is 0 (cash), so the first position pays its entry cost."""
    pos = pos.astype(float)
    prev = pos.shift(1).fillna(0.0)
    traded = (pos - prev).abs()
    cost_d = cost * traded
    net = pos * r - cost_d
    return pd.DataFrame({"pos": pos, "r": r, "traded": traded, "cost": cost_d, "net": net, "equity": (1.0 + net).cumprod()})


def window(df: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    return df.loc[pd.Timestamp(start):pd.Timestamp(end)]


# ---- statistics (as frozen: Sharpe = mean/sd(ddof=1)*sqrt(365), rf = 0; CAGR = equity_end^(365/N) - 1) -------------------------------------------------
def sharpe(net) -> float:
    x = np.asarray(net, dtype=float)
    if len(x) < 3 or x.std(ddof=1) == 0:
        return float("nan")
    return float(x.mean() / x.std(ddof=1) * np.sqrt(ANN_DAYS))


def sortino(net) -> float:
    x = np.asarray(net, dtype=float)
    dd = np.sqrt(np.mean(np.minimum(x, 0.0) ** 2))
    return float(x.mean() / dd * np.sqrt(ANN_DAYS)) if dd > 0 else float("nan")


def max_drawdown(net) -> float:
    eq = np.concatenate([[1.0], np.cumprod(1.0 + np.asarray(net, dtype=float))])
    return float(np.max(1.0 - eq / np.maximum.accumulate(eq)))


def cagr(net) -> float:
    x = np.asarray(net, dtype=float)
    return float(np.prod(1.0 + x) ** (ANN_DAYS / len(x)) - 1.0)


def stats(sim: pd.DataFrame) -> dict:
    net = sim["net"].values
    return {"N": int(len(net)), "cagr": cagr(net), "sharpe": sharpe(net), "sortino": sortino(net), "max_dd": max_drawdown(net),
            "time_in_market": float((sim["pos"] > 0).mean()), "avg_exposure": float(sim["pos"].mean()), "position_changes": int((sim["traded"] > 1e-12).sum()),
            "total_cost_pct": float(sim["cost"].sum() * 100.0), "final_equity": float(sim["equity"].iloc[-1])}


# ---- one asset, one window --------------------------------------------------------------------------------------------------------------------------------
def strategy_positions(bars: pd.DataFrame) -> tuple:
    """(per-rule return-day positions, ensemble return-day position, return series r) from the bars given."""
    sig = rule_signals(bars["close"])
    pos_rules = sig.apply(to_return_day)
    pos_ens = to_return_day(ensemble_signal(sig))
    return pos_rules, pos_ens, open_to_open(bars["open"])


def evaluate_window(bars: pd.DataFrame, start: str, end: str) -> dict:
    """Stats for the ensemble, each rule and buy-and-hold on the return days [start, end], at every cost level.  `bars` must not extend past what the window needs."""
    pos_rules, pos_ens, r = strategy_positions(bars)
    days = r.dropna().loc[pd.Timestamp(start):pd.Timestamp(end)].index
    out = {}
    for cname, c in COST_PER_SIDE.items():
        rows = {"ENSEMBLE": stats(simulate(pos_ens.loc[days].fillna(0.0), r.loc[days], c))}
        for col in pos_rules.columns:
            rows[col] = stats(simulate(pos_rules[col].loc[days].fillna(0.0), r.loc[days], c))
        rows["BUY_AND_HOLD"] = stats(simulate(pd.Series(1.0, index=days), r.loc[days], c))
        out[cname] = rows
    return {"days": days, "tables": out}


def dev_bars(bars: pd.DataFrame) -> pd.DataFrame:
    return bars.loc[:pd.Timestamp(DEV_BARS_END)]


def buy_hold_check(bars: pd.DataFrame, days: pd.DatetimeIndex) -> dict:
    r = open_to_open(bars["open"]).loc[days]
    first, last = days[0], days[-1]
    p0, p1 = float(bars["open"].loc[first]), float(bars["open"].shift(-1).loc[last])
    return {"first_return_day": first.strftime("%Y-%m-%d"), "last_return_day": last.strftime("%Y-%m-%d"), "start_open": p0, "end_open": p1,
            "price_ratio": p1 / p0, "cagr_no_cost": cagr(r.values), "cagr_from_prices": float((p1 / p0) ** (ANN_DAYS / len(days)) - 1.0)}


# ---- report ---------------------------------------------------------------------------------------------------------------------------------------------------
def fmt_table(rows: dict) -> list:
    L = ["| Strategy | CAGR | Sharpe | Sortino | max DD | time in market (any position) | average exposure | changes (incl. entry) | cost paid % | final equity |", "|---|---|---|---|---|---|---|---|---|---|"]
    for k, s in rows.items():
        L.append(f"| {k} | {s['cagr'] * 100:+.1f}% | {s['sharpe']:+.2f} | {s['sortino']:+.2f} | {s['max_dd'] * 100:.1f}% | {s['time_in_market'] * 100:.0f}% | {s['avg_exposure'] * 100:.0f}% | {s['position_changes']} | "
                 f"{s['total_cost_pct']:.2f} | {s['final_equity']:.2f} |")
    return L


def render_dev(summary: dict, checks: dict, dev: dict) -> str:
    L = ["# Study 30 -- DEV run (pipeline check only; NOT a result)", "",
         "Auto-generated by `src/study30_crypto_trend.py`.  The DEV window is " + f"{DEV[0]} .. {DEV[1]}" + " (return days start on each asset's first bar; the ensemble is in cash until a rule has its lookback, the benchmark is long from the first open).  Nothing on the HOLDOUT has been run.  Rules, lookbacks, costs and gates are as frozen.", "",
         "## Data summary (all downloaded bars; checks passed: checksums, timestamp units, ordering, OHLC sanity, holdout gaps)", "",
         "| Asset | first bar | last bar | bars | missing-day runs |", "|---|---|---|---|---|"]
    for a, s in summary.items():
        L.append(f"| {a} | {s['first']} | {s['last']} | {s['bars']} | {s['gaps_text']} |")
    L += ["", "## Buy-and-hold DEV sanity check", "",
          "| Asset | first return day | last return day | open at start | open at end | price ratio | CAGR from prices | CAGR from daily returns (no cost) |", "|---|---|---|---|---|---|---|---|"]
    for a, c in checks.items():
        L.append(f"| {a} | {c['first_return_day']} | {c['last_return_day']} | {c['start_open']:,.2f} | {c['end_open']:,.2f} | {c['price_ratio']:.3f}x | {c['cagr_from_prices'] * 100:+.1f}% | {c['cagr_no_cost'] * 100:+.1f}% |")
    for a, d in dev.items():
        for cname in COST_PER_SIDE:
            L += ["", f"## {a} DEV, cost {cname} = {COST_PER_SIDE[cname] * 100:.2f}% per side ({len(d['days'])} return days)", ""]
            L += fmt_table(d["tables"][cname])
            L += ["", "The six single rules are descriptive only and NOT a selection; the ensemble is the primary strategy."]
    return "\n".join(L) + "\n"


def run_dev(raw_dir: str = sd.RAW_DIR) -> None:
    summary, checks, dev, rows = {}, {}, {}, []
    for a in ASSETS:
        bars, gaps = sd.load_asset(a, raw_dir=raw_dir, data_end=DATA_END, holdout=HOLDOUT)
        gt = "none" if gaps.empty else "; ".join(f"{g.start:%Y-%m-%d}..{g.end:%Y-%m-%d} ({g.n_missing})" for g in gaps.itertuples())
        summary[a] = {"first": f"{bars.index.min():%Y-%m-%d}", "last": f"{bars.index.max():%Y-%m-%d}", "bars": int(len(bars)), "gaps_text": gt}
        d = dev_bars(bars)                                        # the DEV run reads bars only up to DEV_BARS_END
        res = evaluate_window(d, DEV[0], DEV[1])
        dev[a] = res
        checks[a] = buy_hold_check(d, res["days"])
        for cname, tab in res["tables"].items():
            for strat, s in tab.items():
                rows.append({"asset": a, "cost": cname, "strategy": strat, **s})
    out = os.path.join(REPO, OUT_DIR)
    os.makedirs(out, exist_ok=True)
    pd.DataFrame(rows).to_csv(os.path.join(out, "dev_tables.csv"), index=False)
    pd.DataFrame.from_dict(summary, orient="index").to_csv(os.path.join(out, "data_summary.csv"))
    pd.DataFrame.from_dict(checks, orient="index").to_csv(os.path.join(out, "dev_buyhold_check.csv"))
    open(os.path.join(out, "DEV.md"), "w", encoding="utf-8", newline="\n").write(render_dev(summary, checks, dev))
    print(open(os.path.join(out, "DEV.md"), encoding="utf-8").read())


# ---- HOLDOUT: gates -------------------------------------------------------------------------------------------------------------------------------------
def fast_net(pos: np.ndarray, r: np.ndarray, cost: float) -> np.ndarray:
    prev = np.concatenate([[0.0], pos[:-1]])
    return pos * r - cost * np.abs(pos - prev)


def stationary_indices(n: int, draws: int, mean_block: int, rng) -> np.ndarray:
    """Politis-Romano stationary bootstrap indices (circular), shape (draws, n)."""
    p = 1.0 / mean_block
    starts = rng.integers(0, n, size=(draws, n))
    new = rng.random((draws, n)) < p
    new[:, 0] = True
    idx = np.empty((draws, n), dtype=np.int64)
    idx[:, 0] = starts[:, 0]
    for t in range(1, n):
        idx[:, t] = np.where(new[:, t], starts[:, t], (idx[:, t - 1] + 1) % n)
    return idx


def _sharpe_rows(x: np.ndarray) -> np.ndarray:
    return x.mean(axis=1) / x.std(axis=1, ddof=1) * np.sqrt(ANN_DAYS)


def paired_bootstrap(net_a: np.ndarray, net_b: np.ndarray, draws: int = BOOT_DRAWS, mean_block: int = BOOT_MEAN_BLOCK, seed: int = BOOT_SEED, chunk: int = 1000) -> dict:
    """Sharpe(a) - Sharpe(b) with the SAME resampled indices; recentred one-sided p = share of (diff* - diff_obs) >= diff_obs."""
    rng = np.random.default_rng(seed)
    n = len(net_a)
    obs = sharpe(net_a) - sharpe(net_b)
    diffs = []
    for _ in range(draws // chunk):
        idx = stationary_indices(n, chunk, mean_block, rng)
        diffs.append(_sharpe_rows(net_a[idx]) - _sharpe_rows(net_b[idx]))
    d = np.concatenate(diffs)
    return {"diff_obs": float(obs), "p": float(np.mean((d - obs) >= obs)), "se": float(d.std(ddof=1)), "draws": int(len(d))}


def holm_g1(p_by_asset: dict, diff_by_asset: dict, alpha: float = HOLM_ALPHA) -> dict:
    """Step-down Holm across the assets; an asset also needs diff_obs > 0."""
    order = sorted(p_by_asset, key=lambda a: p_by_asset[a])
    m_ = len(order)
    res, failed = {}, False
    for k, a in enumerate(order):
        thr = alpha / (m_ - k)
        ok = (not failed) and p_by_asset[a] < thr and diff_by_asset[a] > 0
        if not ok:
            failed = True
        res[a] = {"p": p_by_asset[a], "threshold": thr, "pass": bool(ok)}
    return res


def null_offsets(n: int, min_offset: int = NULL_MIN_OFFSET) -> np.ndarray:
    return np.arange(min_offset, n - min_offset + 1)


def circular_null(pos: np.ndarray, r: np.ndarray, cost: float) -> np.ndarray:
    return np.array([sharpe(fast_net(np.roll(pos, int(k)), r, cost)) for k in null_offsets(len(pos))])


def holdout_asset(bars: pd.DataFrame) -> dict:
    pos_rules, pos_ens, r = strategy_positions(bars)
    days = r.dropna().loc[pd.Timestamp(HOLDOUT[0]):pd.Timestamp(HOLDOUT[1])].index
    ev = evaluate_window(bars, HOLDOUT[0], HOLDOUT[1])
    pe, rr = pos_ens.loc[days].values.astype(float), r.loc[days].values.astype(float)
    assert not np.isnan(pe).any() and not np.isnan(rr).any()
    one = np.ones(len(days))
    ens_b, bh_b = fast_net(pe, rr, COST_PER_SIDE["BASE"]), fast_net(one, rr, COST_PER_SIDE["BASE"])
    ens_s, bh_s = fast_net(pe, rr, COST_PER_SIDE["STRESS"]), fast_net(one, rr, COST_PER_SIDE["STRESS"])
    boot = paired_bootstrap(ens_b, bh_b)
    null = circular_null(pe, rr, COST_PER_SIDE["BASE"])
    half = len(days) // 2
    halves = {}
    for nm, sl in (("first", slice(0, half)), ("second", slice(half, None))):
        e, b = fast_net(pe[sl], rr[sl], COST_PER_SIDE["BASE"]), fast_net(one[sl], rr[sl], COST_PER_SIDE["BASE"])
        halves[nm] = {"start": f"{days[sl][0]:%Y-%m-%d}", "end": f"{days[sl][-1]:%Y-%m-%d}", "N": int(len(e)), "sharpe_ens": sharpe(e), "sharpe_bh": sharpe(b), "diff": sharpe(e) - sharpe(b)}
    v = {"N": int(len(days)), "sharpe_ens": sharpe(ens_b), "sharpe_bh": sharpe(bh_b), "dd_ens": max_drawdown(ens_b), "dd_bh": max_drawdown(bh_b),
         "cagr_ens": cagr(ens_b), "cagr_bh": cagr(bh_b), "sharpe_ens_stress": sharpe(ens_s), "sharpe_bh_stress": sharpe(bh_s),
         "null_p95": float(np.percentile(null, NULL_PERCENTILE)), "null_n": int(len(null)), "boot": boot, "halves": halves,
         "mde": float((MDE_Z_ALPHA + MDE_Z_POWER) * boot["se"])}
    return {"days": days, "tables": ev["tables"], "v": v, "null": null, "ens_b": ens_b, "bh_b": bh_b}


def gate_rows(v: dict, g1_pass: bool) -> dict:
    g3_thr = G3_CAGR_RATIO * v["cagr_bh"] if v["cagr_bh"] > 0 else v["cagr_bh"]
    h = v["halves"]
    return {
        "G1": (g1_pass, f"Sharpe diff {v['boot']['diff_obs']:+.3f} (ens {v['sharpe_ens']:.3f} vs B&H {v['sharpe_bh']:.3f}); recentred p = {v['boot']['p']:.4f}", "Holm-adjusted threshold"),
        "G2": (v["dd_ens"] <= G2_DD_RATIO * v["dd_bh"], f"ens maxDD {v['dd_ens'] * 100:.1f}%", f"<= {G2_DD_RATIO * v['dd_bh'] * 100:.1f}% (0.60 x B&H {v['dd_bh'] * 100:.1f}%)"),
        "G3": (v["cagr_ens"] >= g3_thr, f"ens CAGR {v['cagr_ens'] * 100:+.1f}%", f">= {g3_thr * 100:+.1f}% (B&H {v['cagr_bh'] * 100:+.1f}%)"),
        "G4": (v["sharpe_ens_stress"] > v["sharpe_bh_stress"], f"ens Sharpe {v['sharpe_ens_stress']:.3f} at STRESS", f"> B&H {v['sharpe_bh_stress']:.3f}"),
        "G5": (v["sharpe_ens"] > v["null_p95"], f"ens Sharpe {v['sharpe_ens']:.3f}", f"> null p95 {v['null_p95']:.3f} ({v['null_n']} offsets)"),
        "G6": (h["first"]["diff"] > 0 and h["second"]["diff"] > 0, f"diff first {h['first']['diff']:+.3f}, second {h['second']['diff']:+.3f}", "both > 0"),
    }


def verdict(gates: dict) -> str:
    if not gates["G1"][0]:
        return "KILLED"
    return "CONFIRMED" if all(g[0] for g in gates.values()) else "NOT CONFIRMED"


def drawdown_reduction_only(gates: dict) -> bool:
    return (not gates["G1"][0]) and gates["G2"][0]


# ---- HOLDOUT: run and outputs ------------------------------------------------------------------------------------------------------------------------
def git_head() -> str:
    import subprocess
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "src", "tests"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    if dirty:
        raise SystemExit("refusing to open the HOLDOUT with uncommitted src/tests changes:\n" + dirty)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()


def render_findings(res: dict, gates: dict, verd: dict, commit: str) -> str:
    L = ["# Study 30 -- crypto trend following (long-or-flat, spot, Malaysian-exchange costs): FINDINGS", "",
         "Auto-generated by `src/study30_crypto_trend.py --holdout` from the single HOLDOUT run; no hand-entered numbers.  Gates are as frozen in commit `5938191`.", "",
         f"Holdout return days {HOLDOUT[0]} .. {res[ASSETS[0]]['days'][-1]:%Y-%m-%d} ({res[ASSETS[0]]['v']['N']} days).  Producing commit: `{commit}`.", "",
         "## Verdicts", "", "| Asset | Verdict | Gates passed | drawdown-reduction-only (report-only flag) | min detectable Sharpe difference at 80% power (report-only) |", "|---|---|---|---|---|"]
    for a in ASSETS:
        g = gates[a]
        L.append(f"| {a} | **{verd[a]}** | {sum(x[0] for x in g.values())}/6 | {'YES' if drawdown_reduction_only(g) else 'no'} | {res[a]['v']['mde']:.3f} |")
    for a in ASSETS:
        L += ["", f"## {a} gates (holdout, ensemble at BASE 0.50% per side unless stated)", "", "| Gate | Result | Value | Threshold |", "|---|---|---|---|"]
        for k, (ok, val, thr) in gates[a].items():
            L.append(f"| {k} | {'PASS' if ok else 'FAIL'} | {val} | {thr} |")
        h = res[a]["v"]["halves"]
        L += ["", "G6 half-split (BASE; each half starts in cash and pays its own entry cost):", "", "| Half | start | end | days | Sharpe ens | Sharpe B&H | difference |", "|---|---|---|---|---|---|---|"]
        for nm in ("first", "second"):
            x = h[nm]
            L.append(f"| {nm} | {x['start']} | {x['end']} | {x['N']} | {x['sharpe_ens']:+.3f} | {x['sharpe_bh']:+.3f} | {x['diff']:+.3f} |")
        for cname in COST_PER_SIDE:
            L += ["", f"### {a} HOLDOUT, {cname} = {COST_PER_SIDE[cname] * 100:.2f}% per side", ""] + fmt_table(res[a]["tables"][cname])
            L += ["", "The six single rules are descriptive only and NOT a selection."]
    return "\n".join(L) + "\n"


def render_note(res: dict, gates: dict, verd: dict, commit: str) -> str:
    vs = "; ".join(f"{a}: {verd[a]}" for a in ASSETS)
    return f"""# Study 30 NOTE

**Question.** Does a long-or-flat trend filter (equal-weight ensemble of SMA 20/50/100 and TSMOM 20/50/100) on BTC and ETH spot beat buy-and-hold after the costs a Malaysian retail trader pays on an SC-licensed spot exchange, on data the rules never saw?

**Verdict (HOLDOUT, opened once):** {vs}.

**Producing commit (code that generated the holdout output):** `{commit}`.  Gates and constants frozen in `5938191`; the holdout was run exactly once and not rerun.  Any bug found afterwards goes in the bug log and is reported, not silently re-run.

**Data.** Binance official public data, https://data.binance.vision spot daily klines (1d), BTCUSDT and ETHUSDT, monthly zips with sha256 `.CHECKSUM` verified, 2017-08-17 .. {DATA_END}.  Timestamps were normalised per file (milliseconds or microseconds; mixed units = hard fail).  No other site was used.  Raw files are git-ignored (`data/crypto/raw/`).  No missing days (see `data_summary.csv`).

**Limitations.**
- Prices are USDT.  Malaysian exchanges quote MYR.  Strategy and benchmark share the same currency, so the comparison is like for like, but the MYR/USD exposure is a stated, untested limitation.
- Costs are a single all-in per-side rate (BASE 0.50%, CHEAP 0.20%, STRESS 1.00%); no separate spread, slippage model, tax, or withdrawal fees.  Execution at the next open is assumed fillable at that price.
- Long-or-flat spot only; no shorting, leverage or perpetuals.  Cash earns 0%.
- Two assets, one holdout period (2022-2026); crypto-regime dependence cannot be excluded.  Power: the minimum detectable Sharpe difference at 80% power is reported per asset in FINDINGS.
- Six rules form one ensemble chosen before any result; the single-rule tables are descriptive, not a selection.
"""


def charts(res: dict, out: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    for a in ASSETS:
        d = res[a]
        eq_e, eq_b = np.cumprod(1 + d["ens_b"]), np.cumprod(1 + d["bh_b"])
        fig, ax = plt.subplots(figsize=(9, 4.5))
        ax.plot(d["days"], eq_e, label="ensemble (BASE)", color="#2a6fbb", lw=1.6)
        ax.plot(d["days"], eq_b, label="buy-and-hold", color="#d9822b", lw=1.6)
        ax.set_yscale("log"); ax.set_title(f"{a} holdout equity (log scale, start 1.0)"); ax.legend(); ax.grid(alpha=.25)
        fig.tight_layout(); fig.savefig(os.path.join(out, f"equity_{a}.png"), dpi=130); plt.close(fig)
        fig, ax = plt.subplots(figsize=(9, 3.8))
        for eq, lab, c in ((eq_e, "ensemble (BASE)", "#2a6fbb"), (eq_b, "buy-and-hold", "#d9822b")):
            ef = np.concatenate([[1.0], eq])
            ax.plot(d["days"], (ef / np.maximum.accumulate(ef) - 1.0)[1:] * 100, label=lab, color=c, lw=1.4)
        ax.set_title(f"{a} holdout drawdown (%)"); ax.legend(); ax.grid(alpha=.25)
        fig.tight_layout(); fig.savefig(os.path.join(out, f"drawdown_{a}.png"), dpi=130); plt.close(fig)
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.hist(d["null"], bins=40, color="#9aa7b4")
        ax.axvline(d["v"]["null_p95"], color="k", ls="--", label="null 95th pct")
        ax.axvline(d["v"]["sharpe_ens"], color="#2a6fbb", lw=2, label="ensemble Sharpe")
        ax.set_title(f"{a} G5 circular-shift null ({d['v']['null_n']} offsets)"); ax.set_xlabel("Sharpe"); ax.legend()
        fig.tight_layout(); fig.savefig(os.path.join(out, f"g5_null_{a}.png"), dpi=130); plt.close(fig)


def update_registry(gates: dict) -> None:
    p = os.path.join(REPO, "results", "gate_registry.csv")
    lines = open(p, "rb").read().decode("utf-8").split("\r\n")
    for i, ln in enumerate(lines):
        for a in ASSETS:
            for g in GATES:
                if ln.startswith('"Study 30') and f" {a} {g} " in ln:
                    ok, val, thr = gates[a][g]
                    lines[i] = ln[:-1] + f"; HOLDOUT {'PASS' if ok else 'FAIL'}: {val.replace(chr(34), '')} vs {thr}" + '"'
    open(p, "wb").write("\r\n".join(lines).encode("utf-8"))


def run_holdout(raw_dir: str = sd.RAW_DIR) -> None:
    commit = git_head()
    out = os.path.join(REPO, OUT_DIR)
    if os.path.exists(os.path.join(out, "holdout_gates.csv")):
        raise SystemExit("the HOLDOUT has already been run once; it is not rerun")
    res = {}
    for a in ASSETS:
        bars, _ = sd.load_asset(a, raw_dir=raw_dir, data_end=DATA_END, holdout=HOLDOUT)
        res[a] = holdout_asset(bars)
    g1 = holm_g1({a: res[a]["v"]["boot"]["p"] for a in ASSETS}, {a: res[a]["v"]["boot"]["diff_obs"] for a in ASSETS})
    gates = {a: gate_rows(res[a]["v"], g1[a]["pass"]) for a in ASSETS}
    verd = {a: verdict(gates[a]) for a in ASSETS}
    os.makedirs(out, exist_ok=True)
    rows = [{"asset": a, "cost": c, "strategy": s, **st} for a in ASSETS for c, tab in res[a]["tables"].items() for s, st in tab.items()]
    pd.DataFrame(rows).to_csv(os.path.join(out, "holdout_tables.csv"), index=False)
    pd.DataFrame([{"asset": a, "gate": k, "pass": ok, "value": val, "threshold": thr, "holm_p": g1[a]["p"] if k == "G1" else "", "holm_threshold": g1[a]["threshold"] if k == "G1" else ""}
                  for a in ASSETS for k, (ok, val, thr) in gates[a].items()]).to_csv(os.path.join(out, "holdout_gates.csv"), index=False)
    pd.DataFrame([{"asset": a, "half": nm, **x} for a in ASSETS for nm, x in res[a]["v"]["halves"].items()]).to_csv(os.path.join(out, "holdout_halves.csv"), index=False)
    pd.DataFrame([{"asset": a, "verdict": verd[a], "drawdown_reduction_only": drawdown_reduction_only(gates[a]), "mde_sharpe_diff_80pct_power": res[a]["v"]["mde"], "boot_se": res[a]["v"]["boot"]["se"]} for a in ASSETS]).to_csv(os.path.join(out, "holdout_verdicts.csv"), index=False)
    for a in ASSETS:
        pd.DataFrame({"offset_index": range(len(res[a]["null"])), "sharpe": res[a]["null"]}).to_csv(os.path.join(out, f"g5_null_{a}.csv"), index=False)
    open(os.path.join(out, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render_findings(res, gates, verd, commit))
    open(os.path.join(out, "NOTE.md"), "w", encoding="utf-8", newline="\n").write(render_note(res, gates, verd, commit))
    charts(res, out)
    update_registry(gates)
    print(open(os.path.join(out, "FINDINGS.md"), encoding="utf-8").read())


if __name__ == "__main__":
    if "--holdout" in sys.argv:
        run_holdout()
    else:
        run_dev()
