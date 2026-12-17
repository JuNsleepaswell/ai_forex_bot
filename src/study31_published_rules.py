#!/usr/bin/env python3
"""
study31_published_rules.py -- Study 31: two famous published monthly timing rules (Faber 10-month SMA; Antonacci GEM) on data their authors never saw, as long-only US ETFs
or cash, monthly decisions, after the costs a Malaysian retail investor pays.  No leverage, no shorting.

Question: do R1 FABER-SPY, R2 FABER-5 and R3 GEM beat their benchmarks on post-publication data after costs?

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No signal, return or Sharpe has been computed on any data for this study.  What WAS done before this commit:
the data loader (src/study31_data.py, tests) and the raw Tiingo download to report each ticker's first date.  The implementation is added in a LATER commit;
tests/test_study31_published_rules.py fails if the constants block changes after the gates commit.  Decisions made after any result are recorded ONLY as dated
AMENDMENTS outside the constants block.  There is NO development window: the holdout is opened ONCE per rule (a second run is refused) and the producing commit hash is recorded.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-17; reviewed and resolved by the owner the same day; committed BEFORE any result)
# =============================================================================================

# ---- data -------------------------------------------------------------------------------------------------------------------------------------
DATA_SOURCE = "Tiingo end-of-day API, adjOpen / adjClose (adjusted for splits and cash dividends = total-return style; dividends gross of any withholding); key only from TIINGO_API_KEY"
TICKERS = ("SPY", "EFA", "IEF", "VNQ", "GSG", "ACWX", "AGG", "BIL")
CASH = "BIL"                                          # cash = a REAL purchase of BIL (iShares 1-3 month Treasury bills); its adjOpen return is the cash return
R2_ASSETS = ("SPY", "EFA", "IEF", "VNQ", "GSG")       # Faber's five: S&P 500, MSCI EAFE, 10-year Treasuries, NAREIT real estate, GSCI commodities
R3_US, R3_FOREIGN, R3_BOND = "SPY", "ACWX", "AGG"     # Antonacci: S&P 500, MSCI ACWI ex-US (ACWX, inception 2008-03-26), US Aggregate bonds
COMMODITY_CHOICE = "GSG (the paper's commodity index is the GSCI; DBC tracks a different index).  Limitation: GSG's index label changed over time (S&P GSCI Total Return in filings of 2017, Excess Return in 2023) and its structure changed in 2014; not tested."

# ---- rule definitions (verified against secondary sources only; primary PDFs were not reachable; NOT tuned) -----------------------------------------------
# Month-end = last trading day of a calendar month; the signal uses that day's adjClose.  An unfinished final month is never used for a signal.
# R1 FABER-SPY : hold SPY if adjClose_t(SPY) > mean(adjClose at the last 10 month-ends, INCLUDING month t) [SMA_MONTHS = 10]; else hold cash (BIL).  Tie -> cash.
#                A rule is cash until 10 month-end closes exist.
# R2 FABER-5   : R1's rule applied independently to each of the five ETFs in R2_ASSETS; target weight 20% each; a sleeve below its SMA is held in BIL.
# R3 GEM       : at each month-end compute the 12-month total return adjClose_t / adjClose_{t-12} - 1 for SPY, ACWX and BIL [GEM_LOOKBACK = 12].
#                If SPY's 12m return <= BIL's 12m return: hold AGG.  Otherwise hold whichever of SPY or ACWX has the higher 12m return (tie -> SPY).  Cash is never held.
SMA_MONTHS = 10
GEM_LOOKBACK = 12
RULE_IDS = ("R1", "R2", "R3")
RULE_NAMES = {"R1": "FABER-SPY", "R2": "FABER-5", "R3": "GEM"}

# ---- timing -------------------------------------------------------------------------------------------------------------------------------------
# Signal from the month-end close of month t; trades execute at the adjOpen of the FIRST trading day of month t+1; the holding-month return of asset i is
#   r_i = adjOpen_i(first trading day of month t+2) / adjOpen_i(first trading day of month t+1) - 1
# (open-to-open between execution days, the same series for strategy and benchmark).  A holding month is labelled by month t+1.
# Holding months: R1 and R2 from 2007-07 to 2026-11 (233 months); R3 from 2015-01 to 2026-11 (143 months).  The last holding month needs the open of the first
# trading day of 2026-12; no later bar is used.  Warm-up (first SMA / 12-month lookback) comes from data BEFORE the holdout start.  If a needed ETF (or BIL) lacks the
# warm-up or the data at the start, the rule's holdout starts at the first holding month for which every needed series exists (SMA: 10 prior month-end closes for each
# R2 ETF; GEM: 12 prior month-end closes for SPY, ACWX, BIL; BIL must have the holding month's opens); the end is unchanged.  There is NO development window.
HOLDOUT_START = {"R1": "2007-07", "R2": "2007-07", "R3": "2015-01"}
HOLDOUT_END = "2026-11"

# ---- weights, trades and costs ------------------------------------------------------------------------------------------------------------------------
# Each holding month has a target weight vector over {the ETFs, BIL} summing to 1.  Weights drift during the month with the gross asset returns:
#   w_drift_i = w_i (1 + r_i) / sum_j w_j (1 + r_j).
# Trades at the execution open: cost = COST_PER_SIDE * sum_i |w_target_i - w_drift_prev_i|, over ALL assets INCLUDING BIL, charged as a fraction of capital; the portfolio
# starts EMPTY at the holdout start, so entry costs COST * sum(w_target) once (BIL counts when the first signal is cash).  Hence SPY -> BIL = 2 sides, SPY -> AGG = 2 sides,
# an unchanged position = 0.  R2 and its benchmark rebalance back to 20% each month and pay for the drift trades.  The benchmark pays no exit cost.
#   net_m = sum_i w_i r_i - cost_m ;  equity compounds multiplicatively from 1.0.
COST_PER_SIDE = {"BASE": 0.00436, "REALISTIC": 0.00218, "STRESS": 0.00872}
#   BASE = half of the stock-hurdle 0.872% round trip (includes the FX conversion on every trade: pessimistic for USD-to-USD switches);
#   REALISTIC = half of BASE (convert once and hold USD); STRESS = 2x BASE.
BENCHMARKS = {"R1": "SPY buy-and-hold", "R2": "equal-weight SPY/EFA/IEF/VNQ/GSG rebalanced monthly to 20% each (same cost rules)", "R3": "SPY buy-and-hold"}
REPORT_ONLY_BENCHMARK = "60/40 SPY/AGG rebalanced monthly to 60/40 (same cost rules)"

# ---- statistics -----------------------------------------------------------------------------------------------------------------------------------
# ANN = 12.  Sharpe = mean(e) / sd(e, ddof=1) * sqrt(12), e = monthly net return - BIL monthly return of the same holding month (rf = BIL).  CAGR = equity_end^(12/N) - 1.
# Max drawdown on the compounded monthly net equity curve with start 1.0 (monthly sampling: intra-month drawdowns are not seen).
ANN = 12

# ---- gates (HOLDOUT only; per rule; BASE cost unless stated; 3 rules x 6 gates = 18 tests, each registered as its own row) ---------------------------------
# G1 (primary) Sharpe(rule) > Sharpe(benchmark).  PAIRED stationary block bootstrap (Politis-Romano, circular, mean block BOOT_MEAN_BLOCK months) of the pair of monthly
#    net returns (rule, benchmark) with the SAME resampled indices, BOOT_DRAWS resamples, seed BOOT_SEED, statistic = Sharpe difference on excess-over-BIL returns.
#    Recentred one-sided p = share of resamples with (diff* - diff_obs) >= diff_obs; the observed difference must also be > 0.  Holm step-down across the 3 rules at HOLM_ALPHA:
#    sort the p-values ascending; the k-th (k = 0, 1, 2) passes only if every earlier one passed and p < HOLM_ALPHA / (3 - k).
# G2 MaxDD(rule) <= G2_DD_RATIO * MaxDD(benchmark).
# G3 CAGR(rule) >= G3_CAGR_RATIO * CAGR(benchmark); if CAGR(benchmark) <= 0, require CAGR(rule) >= CAGR(benchmark).
# G4 At STRESS cost (rule and benchmark both at STRESS), Sharpe(rule) > Sharpe(benchmark), point estimate.
# G5 EXACT circular-shift null of the rule's own target-weight matrix over the N holdout months: every offset k in {NULL_MIN_OFFSET, ..., N - NULL_MIN_OFFSET}
#    (all admissible offsets, no random draws, no seed; R1/R2: 186 offsets, R3: 96), each shifted series simulated as a linear series (own drift, own entry and trade costs,
#    BASE) against the REAL returns.  Gate: Sharpe(rule) strictly above the NULL_PERCENTILE-th percentile of the null Sharpes (numpy percentile, linear interpolation).
# G6 The holdout is split at the date midpoint (first half = the first floor(N/2) holding months); Sharpe(rule) - Sharpe(benchmark) > 0 in BOTH halves, point estimates;
#    each half starts empty and pays its own entry costs.
# VERDICT per rule: CONFIRMED = G1..G6 all pass;  NOT CONFIRMED = G1 passes (after Holm) and at least one of G2..G6 fails;  KILLED = G1 fails.
GATES = ("G1", "G2", "G3", "G4", "G5", "G6")
BOOT_MEAN_BLOCK = 6
BOOT_DRAWS = 10_000
BOOT_SEED = 31
HOLM_ALPHA = 0.05
G2_DD_RATIO = 0.60
G3_CAGR_RATIO = 0.75                                   # the published claim is equity-like returns with lower risk
NULL_MIN_OFFSET = 24
NULL_PERCENTILE = 95
GATES_COUNTED_IN_TALLY = len(GATES) * len(RULE_IDS)    # 18, registered as 18 separate rows (rule x gate)

# ---- report-only (never gates) --------------------------------------------------------------------------------------------------------------------
# REALISTIC and STRESS tables for rule and benchmark; the 60/40 comparison; number of position changes (months with any trade); time in cash (share of months with BIL weight > 0);
# cost paid as % of starting capital (sum of the cost terms); worst rolling 12-month compounded net return; minimum detectable Sharpe difference at 80% power
# = (MDE_Z_ALPHA + MDE_Z_POWER) * SE with SE = the standard deviation of the bootstrap Sharpe differences; per-rule flag DRAWDOWN-REDUCTION-ONLY when G1 FAILS and G2 PASSES.
# Charts: equity curves vs benchmark (log scale), drawdown curves, G5 null histogram.
MDE_Z_ALPHA = 1.6449
MDE_Z_POWER = 0.8416
OUT_DIR = "results/study31"

# ---- limitations to state in results/study31/NOTE.md -------------------------------------------------------------------------------------------------
# (a) Rule definitions were verified against SECONDARY copies of the Faber paper (May 2006 working paper, JWM spring 2007; 10-month SMA at month-end, cash = 90-day T-bills,
#     no costs) and secondary sources for Antonacci's GEM; the primary PDFs were not reachable.  (b) Deliberate difference: next-open execution versus the paper's
#     signal-close execution.  (c) BASE charges FX conversion on every trade (pessimistic for USD-to-USD switches); REALISTIC is closer for an investor holding USD.
# (d) Dividends are gross of the 30% US withholding tax for Malaysians (affects strategy and benchmark similarly, not identically).  (e) USD returns, not MYR.
# (f) Small monthly sample: low power (the MDE is reported).  (g) GSG's index-label and structure changes.  (h) BIL's open prints are noisy at the 0.01% level.


# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study31_published_rules.py)
# =============================================================================================
import json  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, SRC)
import study30_crypto_trend as s30  # noqa: E402   (stationary_indices only)
import study31_data as sd31  # noqa: E402

ALL = list(TICKERS)


# ---- monthly tables ---------------------------------------------------------------------------------------------------------------------------------------
def build_monthly(frames: dict) -> tuple:
    """(first-trading-day adjOpen by month, month-end adjClose by month), both on a gap-free monthly PeriodIndex."""
    fo = pd.DataFrame({t: sd31.month_first_open(frames[t]) for t in TICKERS})
    lc = pd.DataFrame({t: sd31.month_last_close(frames[t]) for t in TICKERS})
    allm = pd.period_range(min(fo.index.min(), lc.index.min()), max(fo.index.max(), lc.index.max()), freq="M")
    return fo.reindex(allm), lc.reindex(allm)


def holding_returns(fo: pd.DataFrame) -> pd.DataFrame:
    """r_i for holding month h = adjOpen(first trading day of h+1) / adjOpen(first trading day of h) - 1, indexed by h."""
    return fo.shift(-1) / fo - 1.0


# ---- signals -> target weights (indexed by HOLDING month = signal month + 1) ----------------------------------------------------------------------------
def faber_invested(lc: pd.DataFrame, assets) -> pd.DataFrame:
    """close_t > mean of the last SMA_MONTHS month-end closes INCLUDING month t (strict >; tie -> cash); NaN-safe (no signal until SMA_MONTHS closes exist)."""
    x = lc[list(assets)]
    sma = x.rolling(SMA_MONTHS, min_periods=SMA_MONTHS).mean()
    return (x > sma) & sma.notna(), sma.notna()


def _shift_to_holding(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.index = out.index + 1
    return out


def weights_r1(lc: pd.DataFrame) -> tuple:
    inv, ok = faber_invested(lc, ["SPY"])
    W = pd.DataFrame(0.0, index=lc.index, columns=ALL)
    W["SPY"] = inv["SPY"].astype(float)
    W[CASH] = 1.0 - W["SPY"]
    return _shift_to_holding(W), _shift_to_holding(ok["SPY"].to_frame())["SPY"]


def weights_r2(lc: pd.DataFrame) -> tuple:
    inv, ok = faber_invested(lc, R2_ASSETS)
    W = pd.DataFrame(0.0, index=lc.index, columns=ALL)
    for a in R2_ASSETS:
        W[a] = 0.2 * inv[a].astype(float)
    W[CASH] = 0.2 * (~inv).sum(axis=1)
    return _shift_to_holding(W), _shift_to_holding(ok.all(axis=1).to_frame("ok"))["ok"]


def weights_r3(lc: pd.DataFrame) -> tuple:
    r12 = lc[[R3_US, R3_FOREIGN, CASH]] / lc[[R3_US, R3_FOREIGN, CASH]].shift(GEM_LOOKBACK) - 1.0
    ok = r12.notna().all(axis=1)
    W = pd.DataFrame(0.0, index=lc.index, columns=ALL)
    bond = r12[R3_US] <= r12[CASH]                                          # absolute momentum: SPY <= cash -> bonds
    pick_foreign = (~bond) & (r12[R3_FOREIGN] > r12[R3_US])                  # relative strength; tie -> SPY
    W[R3_BOND] = (bond & ok).astype(float)
    W[R3_FOREIGN] = (pick_foreign & ok).astype(float)
    W[R3_US] = ((~bond) & (~pick_foreign) & ok).astype(float)
    return _shift_to_holding(W), _shift_to_holding(ok.to_frame("ok"))["ok"]


WEIGHTS = {"R1": weights_r1, "R2": weights_r2, "R3": weights_r3}


def benchmark_weights(rule: str, index: pd.PeriodIndex) -> pd.DataFrame:
    W = pd.DataFrame(0.0, index=index, columns=ALL)
    if rule == "R2":
        for a in R2_ASSETS:
            W[a] = 0.2
    else:
        W["SPY"] = 1.0
    return W


def sixty_forty_weights(index: pd.PeriodIndex) -> pd.DataFrame:
    W = pd.DataFrame(0.0, index=index, columns=ALL)
    W["SPY"], W["AGG"] = 0.6, 0.4
    return W


def holdout_months(rule: str, avail: pd.Series, ret: pd.DataFrame, W: pd.DataFrame) -> pd.PeriodIndex:
    """From HOLDOUT_START[rule] (or the first month with every needed series) to HOLDOUT_END; all months must be available (fails loudly otherwise)."""
    months = pd.period_range(HOLDOUT_START[rule], HOLDOUT_END, freq="M")
    needed = lambda h: bool(avail.get(h, False)) and not ret.loc[h, [c for c in ALL if W.loc[h, c] > 0] + [CASH]].isna().any()  # noqa: E731
    first = next((h for h in months if needed(h)), None)
    if first is None:
        raise RuntimeError(f"{rule}: no holding month with all needed data")
    months = months[months >= first]
    bad = [str(h) for h in months if not needed(h)]
    if bad:
        raise RuntimeError(f"{rule}: holdout months without data: {bad[:5]}")
    return months


# ---- simulator -----------------------------------------------------------------------------------------------------------------------------------------
def sim_arrays(W: np.ndarray, R: np.ndarray, cost: float) -> dict:
    """net_m = w_m . r_m - cost * sum_i |w_m,i - drifted_prev_i| over ALL assets (BIL included); the portfolio starts empty (entry costs once); weights drift with gross returns."""
    n, k = W.shape
    dw = np.zeros(k)
    net, gross, cst, traded = (np.empty(n) for _ in range(4))
    for i in range(n):
        if abs(W[i].sum() - 1.0) > 1e-9:
            raise ValueError("target weights must sum to 1")
        tr = np.abs(W[i] - dw).sum()
        g = float(W[i] @ R[i])
        traded[i], cst[i], gross[i] = tr, cost * tr, g
        net[i] = g - cost * tr
        dw = W[i] * (1.0 + R[i]) / (1.0 + g)
    return {"net": net, "gross": gross, "cost": cst, "traded": traded, "equity": np.cumprod(1.0 + net)}


def sharpe_e(e) -> float:
    e = np.asarray(e, dtype=float)
    return float(e.mean() / e.std(ddof=1) * np.sqrt(ANN)) if len(e) > 2 and e.std(ddof=1) > 0 else float("nan")


def max_dd(net) -> float:
    eq = np.concatenate([[1.0], np.cumprod(1.0 + np.asarray(net, dtype=float))])
    return float(np.max(1.0 - eq / np.maximum.accumulate(eq)))


def cagr_m(net) -> float:
    x = np.asarray(net, dtype=float)
    return float(np.prod(1.0 + x) ** (ANN / len(x)) - 1.0)


def worst_12m(net) -> float:
    x = np.asarray(net, dtype=float)
    if len(x) < 12:
        return float("nan")
    c = np.cumprod(1.0 + x)
    c = np.concatenate([[1.0], c])
    return float(np.min(c[12:] / c[:-12] - 1.0))


def stats_row(sim: dict, bil: np.ndarray, W: np.ndarray) -> dict:
    net = sim["net"]
    cash_idx = ALL.index(CASH)
    return {"N": int(len(net)), "cagr": cagr_m(net), "sharpe": sharpe_e(net - bil), "max_dd": max_dd(net), "worst_12m": worst_12m(net),
            "switches": int((sim["traded"] > 1e-12).sum()), "time_in_cash": float((W[:, cash_idx] > 0).mean()), "cost_paid_pct": float(sim["cost"].sum() * 100.0),
            "final_equity": float(sim["equity"][-1])}


# ---- gates -----------------------------------------------------------------------------------------------------------------------------------------------
def paired_bootstrap(ex_a: np.ndarray, ex_b: np.ndarray, draws: int = BOOT_DRAWS, mean_block: int = BOOT_MEAN_BLOCK, seed: int = BOOT_SEED, chunk: int = 1000) -> dict:
    rng = np.random.default_rng(seed)
    n = len(ex_a)
    obs = sharpe_e(ex_a) - sharpe_e(ex_b)
    rows = lambda x: x.mean(axis=1) / x.std(axis=1, ddof=1) * np.sqrt(ANN)  # noqa: E731
    diffs = []
    for _ in range(draws // chunk):
        idx = s30.stationary_indices(n, chunk, mean_block, rng)
        diffs.append(rows(ex_a[idx]) - rows(ex_b[idx]))
    d = np.concatenate(diffs)
    return {"diff_obs": float(obs), "p": float(np.mean((d - obs) >= obs)), "se": float(d.std(ddof=1)), "draws": int(len(d))}


def holm(p_by: dict, diff_by: dict, alpha: float = HOLM_ALPHA) -> dict:
    order = sorted(p_by, key=lambda r: p_by[r])
    m_ = len(order)
    res, failed = {}, False
    for k, r in enumerate(order):
        thr = alpha / (m_ - k)
        ok = (not failed) and p_by[r] < thr and diff_by[r] > 0
        failed = failed or not ok
        res[r] = {"p": p_by[r], "threshold": thr, "pass": bool(ok)}
    return res


def null_offsets(n: int, min_offset: int = NULL_MIN_OFFSET) -> np.ndarray:
    return np.arange(min_offset, n - min_offset + 1)


def circular_null(W: np.ndarray, R: np.ndarray, bil: np.ndarray, cost: float) -> np.ndarray:
    return np.array([sharpe_e(sim_arrays(np.roll(W, int(k), axis=0), R, cost)["net"] - bil) for k in null_offsets(len(W))])


def evaluate_rule(rule: str, frames: dict = None, monthly: tuple = None) -> dict:
    fo, lc = monthly if monthly is not None else build_monthly(frames)
    ret = holding_returns(fo)
    W, avail = WEIGHTS[rule](lc)
    W = W.reindex(ret.index)
    months = holdout_months(rule, avail.reindex(ret.index), ret, W)
    Wm, Bm, Sm = W.loc[months].values, benchmark_weights(rule, months).values, sixty_forty_weights(months).values
    R = ret.loc[months].fillna(0.0).values                                   # assets not needed this month have weight 0; NaN only where weight is 0
    bil = ret.loc[months, CASH].values
    out = {"months": months, "tables": {}, "N": len(months), "W": Wm, "bil": bil}
    for cname, c in COST_PER_SIDE.items():
        s_r, s_b, s_s = sim_arrays(Wm, R, c), sim_arrays(Bm, R, c), sim_arrays(Sm, R, c)
        out["tables"][cname] = {RULE_NAMES[rule]: stats_row(s_r, bil, Wm), "BENCHMARK": stats_row(s_b, bil, Bm), "60/40 (report-only)": stats_row(s_s, bil, Sm)}
        if cname == "BASE":
            out["net_r"], out["net_b"] = s_r["net"], s_b["net"]
        if cname == "STRESS":
            out["stress_r"], out["stress_b"] = s_r["net"], s_b["net"]
    ex_r, ex_b = out["net_r"] - bil, out["net_b"] - bil
    boot = paired_bootstrap(ex_r, ex_b)
    null = circular_null(Wm, R, bil, COST_PER_SIDE["BASE"])
    half = len(months) // 2
    halves = {}
    for nm, sl in (("first", slice(0, half)), ("second", slice(half, None))):
        a = sim_arrays(Wm[sl], R[sl], COST_PER_SIDE["BASE"])["net"] - bil[sl]
        b = sim_arrays(Bm[sl], R[sl], COST_PER_SIDE["BASE"])["net"] - bil[sl]
        halves[nm] = {"start": str(months[sl][0]), "end": str(months[sl][-1]), "N": int(len(a)), "sharpe_rule": sharpe_e(a), "sharpe_bench": sharpe_e(b), "diff": sharpe_e(a) - sharpe_e(b)}
    v = {"N": len(months), "start": str(months[0]), "end": str(months[-1]), "sharpe_rule": sharpe_e(ex_r), "sharpe_bench": sharpe_e(ex_b), "dd_rule": max_dd(out["net_r"]), "dd_bench": max_dd(out["net_b"]),
         "cagr_rule": cagr_m(out["net_r"]), "cagr_bench": cagr_m(out["net_b"]),
         "sharpe_rule_stress": sharpe_e(out["stress_r"] - bil), "sharpe_bench_stress": sharpe_e(out["stress_b"] - bil),
         "null_p95": float(np.percentile(null, NULL_PERCENTILE)), "null_n": int(len(null)), "boot": boot, "halves": halves, "mde": float((MDE_Z_ALPHA + MDE_Z_POWER) * boot["se"])}
    out.update(v=v, null=null)
    return out


def gate_rows(v: dict, g1_pass: bool, g1_threshold: float = float("nan")) -> dict:
    g3_thr = G3_CAGR_RATIO * v["cagr_bench"] if v["cagr_bench"] > 0 else v["cagr_bench"]
    h = v["halves"]
    return {
        "G1": (g1_pass, f"Sharpe diff {v['boot']['diff_obs']:+.3f} (rule {v['sharpe_rule']:.3f} vs benchmark {v['sharpe_bench']:.3f}); recentred p = {v['boot']['p']:.4f}", f"Holm threshold {g1_threshold:.4f}"),
        "G2": (v["dd_rule"] <= G2_DD_RATIO * v["dd_bench"], f"rule maxDD {v['dd_rule'] * 100:.1f}%", f"<= {G2_DD_RATIO * v['dd_bench'] * 100:.1f}% (0.60 x benchmark {v['dd_bench'] * 100:.1f}%)"),
        "G3": (v["cagr_rule"] >= g3_thr, f"rule CAGR {v['cagr_rule'] * 100:+.2f}%", f">= {g3_thr * 100:+.2f}% (benchmark {v['cagr_bench'] * 100:+.2f}%)"),
        "G4": (v["sharpe_rule_stress"] > v["sharpe_bench_stress"], f"rule Sharpe {v['sharpe_rule_stress']:.3f} at STRESS", f"> benchmark {v['sharpe_bench_stress']:.3f}"),
        "G5": (v["sharpe_rule"] > v["null_p95"], f"rule Sharpe {v['sharpe_rule']:.3f}", f"> null p95 {v['null_p95']:.3f} ({v['null_n']} offsets)"),
        "G6": (h["first"]["diff"] > 0 and h["second"]["diff"] > 0, f"diff first {h['first']['diff']:+.3f}, second {h['second']['diff']:+.3f}", "both > 0"),
    }


def verdict(gates: dict) -> str:
    if not gates["G1"][0]:
        return "KILLED"
    return "CONFIRMED" if all(g[0] for g in gates.values()) else "NOT CONFIRMED"


def drawdown_reduction_only(gates: dict) -> bool:
    return (not gates["G1"][0]) and gates["G2"][0]


# ---- run, outputs ----------------------------------------------------------------------------------------------------------------------------------------
def git_head() -> str:
    import subprocess
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "src", "tests"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    if dirty:
        raise SystemExit("refusing to open the HOLDOUT with uncommitted src/tests changes:\n" + dirty)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()


def fmt_table(rows: dict) -> list:
    L = ["| Strategy | CAGR | Sharpe (excess over BIL) | max DD | worst 12m | switches (incl. entry) | time in cash | cost paid % | final equity |", "|---|---|---|---|---|---|---|---|---|"]
    for k, s in rows.items():
        L.append(f"| {k} | {s['cagr'] * 100:+.2f}% | {s['sharpe']:+.3f} | {s['max_dd'] * 100:.1f}% | {s['worst_12m'] * 100:+.1f}% | {s['switches']} | {s['time_in_cash'] * 100:.0f}% | {s['cost_paid_pct']:.2f} | {s['final_equity']:.3f} |")
    return L


def render_findings(res: dict, gates: dict, verd: dict, commit: str) -> str:
    L = ["# Study 31 -- published monthly rules on post-publication data: FINDINGS", "",
         f"Auto-generated by `src/study31_published_rules.py --holdout` from the single HOLDOUT run; no hand-entered numbers.  Gates are as frozen in commit `89c6a63`.  Producing commit: `{commit}`.", "",
         "## Verdicts", "", "| Rule | Holding months | Verdict | Gates passed | drawdown-reduction-only (report-only) | min detectable Sharpe difference at 80% power (report-only) |", "|---|---|---|---|---|---|"]
    for r in RULE_IDS:
        v = res[r]["v"]
        L.append(f"| {r} {RULE_NAMES[r]} | {v['start']} .. {v['end']} ({v['N']}) | **{verd[r]}** | {sum(x[0] for x in gates[r].values())}/6 | {'YES' if drawdown_reduction_only(gates[r]) else 'no'} | {v['mde']:.3f} |")
    for r in RULE_IDS:
        L += ["", f"## {r} {RULE_NAMES[r]} vs {BENCHMARKS[r]} (BASE {COST_PER_SIDE['BASE'] * 100:.3f}% per side unless stated)", "", "| Gate | Result | Value | Threshold |", "|---|---|---|---|"]
        for k, (ok, val, thr) in gates[r].items():
            L.append(f"| {k} | {'PASS' if ok else 'FAIL'} | {val} | {thr} |")
        h = res[r]["v"]["halves"]
        L += ["", "G6 half-split (BASE; each half starts empty and pays its own entry costs):", "", "| Half | first month | last month | months | Sharpe rule | Sharpe benchmark | difference |", "|---|---|---|---|---|---|---|"]
        for nm in ("first", "second"):
            x = h[nm]
            L.append(f"| {nm} | {x['start']} | {x['end']} | {x['N']} | {x['sharpe_rule']:+.3f} | {x['sharpe_bench']:+.3f} | {x['diff']:+.3f} |")
        for cname in COST_PER_SIDE:
            L += ["", f"### {r} HOLDOUT, {cname} = {COST_PER_SIDE[cname] * 100:.3f}% per side", ""] + fmt_table(res[r]["tables"][cname])
    return "\n".join(L) + "\n"


def render_note(res: dict, gates: dict, verd: dict, commit: str, dsum: pd.DataFrame, dl: str) -> str:
    vs = "; ".join(f"{r} {RULE_NAMES[r]}: {verd[r]}" for r in RULE_IDS)
    first = ", ".join(f"{x.ticker} {x.first_bar}" for x in dsum.itertuples())
    return f"""# Study 31 NOTE

**Question.** Do two famous published timing rules (Faber's 10-month SMA on SPY and on five asset classes; Antonacci's Global Equities Momentum) beat buy-and-hold on data their authors never saw, after the costs a Malaysian retail investor pays?  Long-only US ETFs or cash, monthly decisions, no leverage, no shorting.

**Verdict (HOLDOUT, opened once per rule):** {vs}.

**Producing commit (code that generated the holdout output):** `{commit}`.  Gates and constants frozen in `89c6a63`.  There is no development window; any bug found afterwards goes in the bug log and is reported, not silently re-run.

**Data.** Tiingo end-of-day API (free account; key from the environment variable `TIINGO_API_KEY` only, never printed, logged or committed), adjOpen/adjClose (adjusted for splits and cash dividends).  Download date(s): {dl}.  First bars: {first}.  Raw prices are git-ignored (Tiingo personal-use terms) and a test fails if any is tracked; only derived statistics are committed.

**Rule verification and deliberate differences.**
- (a) Rule definitions were verified against secondary copies of the Faber paper (May 2006 working paper, Journal of Wealth Management spring 2007; 10-month SMA at month-end, cash = 90-day T-bills, no costs) and secondary sources for Antonacci's GEM (Dual Momentum Investing, 2014); the primary PDFs were not reachable.
- (b) Deliberate difference: trades execute at the next month's first-day open, versus the paper's signal-close execution.
- (c) BASE charges FX conversion on every trade, which is pessimistic for USD-to-USD switches; REALISTIC (half of BASE) is closer for an investor who converts once and holds USD.
- R3 uses ACWX (MSCI ACWI ex-US) as the foreign leg to match the published rule; R2 uses GSG for the paper's GSCI.  GSG's index label changed over time (S&P GSCI Total Return in 2017 filings, Excess Return in 2023) and its structure changed in 2014; not tested.
- Cash is a real purchase of BIL: SPY to cash is 2 sides.  Sharpe is on monthly returns in excess of BIL.

**Limitations.** Dividends are gross of the 30% US withholding tax for Malaysians (affects strategy and benchmark similarly, not identically).  Returns are in USD, not MYR.  The monthly sample is small, so power is low (minimum detectable Sharpe differences are in FINDINGS).  BIL's open prints are noisy at the 0.01% level.  Max drawdown is measured on monthly returns, so intra-month drawdowns are not seen.  The three rules share data (SPY), so their results are correlated; Holm is conservative for that.
"""


def charts(res: dict, out: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    for r in RULE_IDS:
        d = res[r]
        x = d["months"].to_timestamp()
        eq_r, eq_b = np.cumprod(1 + d["net_r"]), np.cumprod(1 + d["net_b"])
        fig, ax = plt.subplots(figsize=(9, 4.5))
        ax.plot(x, eq_r, label=f"{r} {RULE_NAMES[r]} (BASE)", color="#2a6fbb", lw=1.6)
        ax.plot(x, eq_b, label=BENCHMARKS[r], color="#d9822b", lw=1.6)
        ax.set_yscale("log"); ax.set_title(f"{r} holdout equity (log scale, start 1.0)"); ax.legend(fontsize=8); ax.grid(alpha=.25)
        fig.tight_layout(); fig.savefig(os.path.join(out, f"equity_{r}.png"), dpi=130); plt.close(fig)
        fig, ax = plt.subplots(figsize=(9, 3.8))
        for eq, lab, c in ((eq_r, f"{r} {RULE_NAMES[r]}", "#2a6fbb"), (eq_b, "benchmark", "#d9822b")):
            ef = np.concatenate([[1.0], eq])
            ax.plot(x, (ef / np.maximum.accumulate(ef) - 1.0)[1:] * 100, label=lab, color=c, lw=1.4)
        ax.set_title(f"{r} holdout drawdown (%)"); ax.legend(); ax.grid(alpha=.25)
        fig.tight_layout(); fig.savefig(os.path.join(out, f"drawdown_{r}.png"), dpi=130); plt.close(fig)
        fig, ax = plt.subplots(figsize=(7, 4))
        ax.hist(d["null"], bins=30, color="#9aa7b4")
        ax.axvline(d["v"]["null_p95"], color="k", ls="--", label="null 95th pct")
        ax.axvline(d["v"]["sharpe_rule"], color="#2a6fbb", lw=2, label="rule Sharpe")
        ax.set_title(f"{r} G5 circular-shift null ({d['v']['null_n']} offsets)"); ax.set_xlabel("Sharpe (excess over BIL)"); ax.legend()
        fig.tight_layout(); fig.savefig(os.path.join(out, f"g5_null_{r}.png"), dpi=130); plt.close(fig)


def update_registry(gates: dict) -> None:
    p = os.path.join(REPO, "results", "gate_registry.csv")
    lines = open(p, "rb").read().decode("utf-8").split("\r\n")
    for i, ln in enumerate(lines):
        for r in RULE_IDS:
            for g in GATES:
                if ln.startswith('"Study 31') and f" {r} " in ln and f" {g} (" in ln:
                    ok, val, thr = gates[r][g]
                    lines[i] = ln[:-1] + f"; HOLDOUT {'PASS' if ok else 'FAIL'}: {val.replace(chr(34), '')} vs {thr}" + '"'
    open(p, "wb").write("\r\n".join(lines).encode("utf-8"))


def run_holdout(raw_dir: str = sd31.RAW_DIR) -> None:
    commit = git_head()
    out = os.path.join(REPO, OUT_DIR)
    if os.path.exists(os.path.join(out, "holdout_gates.csv")):
        raise SystemExit("the HOLDOUT has already been run once; it is not rerun")
    frames = sd31.load_all(raw_dir)
    dsum = sd31.summary(frames)
    monthly = build_monthly(frames)
    res = {r: evaluate_rule(r, monthly=monthly) for r in RULE_IDS}
    g1 = holm({r: res[r]["v"]["boot"]["p"] for r in RULE_IDS}, {r: res[r]["v"]["boot"]["diff_obs"] for r in RULE_IDS})
    gates = {r: gate_rows(res[r]["v"], g1[r]["pass"], g1[r]["threshold"]) for r in RULE_IDS}
    verd = {r: verdict(gates[r]) for r in RULE_IDS}
    os.makedirs(out, exist_ok=True)
    pd.DataFrame([{"rule": r, "cost": c, "strategy": s, **st} for r in RULE_IDS for c, tab in res[r]["tables"].items() for s, st in tab.items()]).to_csv(os.path.join(out, "holdout_tables.csv"), index=False)
    pd.DataFrame([{"rule": r, "gate": k, "pass": ok, "value": val, "threshold": thr, "holm_p": g1[r]["p"] if k == "G1" else "", "holm_threshold": g1[r]["threshold"] if k == "G1" else ""}
                  for r in RULE_IDS for k, (ok, val, thr) in gates[r].items()]).to_csv(os.path.join(out, "holdout_gates.csv"), index=False)
    pd.DataFrame([{"rule": r, "half": nm, **x} for r in RULE_IDS for nm, x in res[r]["v"]["halves"].items()]).to_csv(os.path.join(out, "holdout_halves.csv"), index=False)
    pd.DataFrame([{"rule": r, "verdict": verd[r], "drawdown_reduction_only": drawdown_reduction_only(gates[r]), "mde_sharpe_diff_80pct_power": res[r]["v"]["mde"], "boot_se": res[r]["v"]["boot"]["se"]} for r in RULE_IDS]).to_csv(os.path.join(out, "holdout_verdicts.csv"), index=False)
    dsum.to_csv(os.path.join(out, "data_summary.csv"), index=False)
    for r in RULE_IDS:
        pd.DataFrame({"offset_index": range(len(res[r]["null"])), "sharpe": res[r]["null"]}).to_csv(os.path.join(out, f"g5_null_{r}.csv"), index=False)
    log_p = os.path.join(raw_dir, "_download_log.json")
    dl = ", ".join(sorted(set(json.load(open(log_p)).values()))) if os.path.exists(log_p) else "unknown"
    open(os.path.join(out, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render_findings(res, gates, verd, commit))
    open(os.path.join(out, "NOTE.md"), "w", encoding="utf-8", newline="\n").write(render_note(res, gates, verd, commit, dsum, dl))
    charts(res, out)
    update_registry(gates)
    print(open(os.path.join(out, "FINDINGS.md"), encoding="utf-8").read())


if __name__ == "__main__":
    if "--holdout" in sys.argv:
        run_holdout()
    else:
        raise SystemExit("Study 31 has no development window.  The HOLDOUT is opened once, with --holdout, only after the owner's review.")
