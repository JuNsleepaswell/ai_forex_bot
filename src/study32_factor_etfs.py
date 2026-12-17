#!/usr/bin/env python3
"""
study32_factor_etfs.py -- Study 32: do rule-based stock-selection ETFs (iShares MSCI factor ETFs) beat holding SPY, measured only on data after each ETF launched?

If professional rule-based stock picking cannot beat the index, a homemade retail bot is very unlikely to.  Pre-launch (backfilled) index history is ignored: it is in-sample by definition.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No return, Sharpe or comparison has been computed on any price data for this study.  What WAS done before this
commit: the data loader (src/study32_data.py, tests), the Tiingo metadata call for each ETF's first bar, and the raw download.  The implementation is added in a LATER commit;
tests/test_study32_factor_etfs.py fails if the constants block changes after the gates commit.  Decisions made after any result are recorded ONLY as dated AMENDMENTS
outside the constants block.  There is NO development window: the holdout is opened ONCE (a second run is refused) and the producing commit hash is recorded.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-18; reviewed and amended by the owner the same day; committed BEFORE any result)
# =============================================================================================

# ---- data and universe ----------------------------------------------------------------------------------------------------------------------
DATA_SOURCE = "Tiingo end-of-day API, adjOpen / adjClose (adjusted for splits and cash dividends); key only from TIINGO_API_KEY; raw prices git-ignored"
TICKERS = ("MTUM", "QUAL", "VLUE", "USMV", "SPY", "BIL")
CASH = "BIL"                                          # used ONLY for monthly excess returns (rf = BIL return of the same holding month); never held
BENCH = "SPY"
RULE_IDS = ("R1", "R2", "R3", "R4", "R5")
RULE_ETF = {"R1": "MTUM", "R2": "QUAL", "R3": "VLUE", "R4": "USMV"}
RULE_NAMES = {"R1": "MTUM", "R2": "QUAL", "R3": "VLUE", "R4": "USMV", "R5": "MULTI"}
MULTI_MEMBERS = ("MTUM", "QUAL", "VLUE", "USMV")      # R5 = equal-weight blend, rebalanced monthly to 25% each
# Step 0 facts (issuer pages, checked 2026-12-17; Tiingo metadata for first bars):
#   MTUM  inception 2013-04-16, first Tiingo bar 2013-04-18, MSCI USA Momentum SR Variant Index; index CHANGED 2020-11-23 from the MSCI USA Momentum Index (confirmed, iShares)
#   QUAL  inception 2013-07-16, first Tiingo bar 2013-07-18, MSCI USA Sector Neutral Quality Index; a 2015-09-01 index change is reported by ONE secondary source (UNVERIFIED)
#   VLUE  inception 2013-04-16, first Tiingo bar 2013-04-18, MSCI USA Enhanced Value Index; a 2015-09-01 index change is reported by ONE secondary source (UNVERIFIED)
#   USMV  inception 2011-10-18, first Tiingo bar 2011-10-20, MSCI USA Minimum Volatility Index; no change found
# No fund is dropped or swapped because of performance or because of an index change.

# ---- holdout ------------------------------------------------------------------------------------------------------------------------------------
# Holding month h executes at the adjOpen of the FIRST trading day of month h and ends at the adjOpen of the first trading day of month h+1:
#   r_i(h) = adjOpen_i(first trading day of h+1) / adjOpen_i(first trading day of h) - 1        (the same series for rule and benchmark)
# Holdout of an ETF = from the first full calendar month AFTER the month of its first Tiingo bar, to HOLDOUT_END.  R5 starts at the first holding month for which all four ETFs
# exist (the latest of the four starts).  The benchmark is SPY buy-and-hold over the SAME months.  The last holding month needs the open of the first trading day of 2026-12.
HOLDOUT_END = "2026-11"
EXPECTED_START = {"R1": "2013-05", "R2": "2013-08", "R3": "2013-05", "R4": "2011-11", "R5": "2013-08"}      # from the first bars above; the code derives them from the data and a test asserts equality
EXPECTED_N = {"R1": 163, "R2": 160, "R3": 163, "R4": 181, "R5": 160}

# ---- weights, trades and costs (Study 31 mechanics) -------------------------------------------------------------------------------------------------
# Each holding month has a target weight vector over the six tickers summing to 1; weights drift with the gross returns: w_drift_i = w_i (1 + r_i) / sum_j w_j (1 + r_j).
# Trades at the execution open: cost = COST_PER_SIDE * sum_i |w_target_i - w_drift_prev_i|, charged as a fraction of capital; the portfolio starts EMPTY (entry costs
# COST * sum(w_target) once); no exit cost.  Buy-and-hold ETF and SPY: ONE entry side each, then nothing.  R5 and nothing else also pays the monthly drift-rebalancing trades.
#   net_h = sum_i w_i r_i - cost_h ;  equity compounds multiplicatively from 1.0.
COST_PER_SIDE = {"BASE": 0.00436, "REALISTIC": 0.00218, "STRESS": 0.00872}
ANN = 12
# Sharpe = mean(e) / sd(e, ddof=1) * sqrt(12), e = monthly net return - BIL monthly return of the same holding month.  CAGR = equity_end^(12/N) - 1.
# Max drawdown on the compounded monthly net equity curve with start 1.0 (monthly sampling).

# ---- gates (HOLDOUT only; per rule; BASE cost; 5 rules x 4 gates = 20 tests, each registered as its own row) ---------------------------------------------
# G1 (primary) Sharpe(rule) > Sharpe(SPY).  PAIRED stationary block bootstrap (Politis-Romano, circular, mean block BOOT_MEAN_BLOCK months) of the pair of monthly net
#    returns (rule, SPY) with the SAME resampled indices, BOOT_DRAWS resamples, seed BOOT_SEED, statistic = Sharpe difference on excess-over-BIL returns.  Recentred one-sided
#    p = share of resamples with (diff* - diff_obs) >= diff_obs; the observed difference must also be > 0.  Holm step-down across the 5 rules: sort the five p-values ascending;
#    the thresholds in that order are HOLM_THRESHOLDS = (0.01, 0.0125, 0.0167, 0.025, 0.05) (= 0.05/5, 0.05/4, 0.05/3, 0.05/2, 0.05; the third is 0.05/3 = 0.016666...);
#    the k-th passes only if every earlier one passed (step-down: stop at the first failure; all later ones fail) and p_k < threshold_k and its observed difference is > 0.
# G2 CAGR(rule) >= CAGR(SPY).
# G3 The holdout is split at the date midpoint (first half = the first floor(N/2) holding months); Sharpe(rule) - Sharpe(SPY) > 0 in BOTH halves, point estimates; each half
#    starts empty and pays its own entry costs.
# G4 MaxDD(rule) <= MaxDD(SPY).
# VERDICT per rule: CONFIRMED = G1..G4 all pass;  NOT CONFIRMED = G1 passes (after Holm) and at least one of G2..G4 fails;  KILLED = G1 fails.
GATES = ("G1", "G2", "G3", "G4")
BOOT_MEAN_BLOCK = 6
BOOT_DRAWS = 10_000
BOOT_SEED = 32
HOLM_ALPHA = 0.05
HOLM_THRESHOLDS = (0.01, 0.0125, 0.05 / 3, 0.025, 0.05)
GATES_COUNTED_IN_TALLY = len(GATES) * len(RULE_IDS)    # 20, registered as 20 separate rows (rule x gate)

# ---- report-only (never gates) ------------------------------------------------------------------------------------------------------------------------
# REALISTIC and STRESS tables for rule and SPY; flag LOWER-RISK-ONLY per rule when G1 FAILS and G4 PASSES and the annualised volatility of the rule (sd of monthly net returns
# x sqrt(12), BASE) is lower than SPY's; annualised volatility; beta and alpha vs SPY from the monthly regression of the rule's excess return (over BIL) on SPY's excess return:
# t-statistics with Newey-West (HAC) standard errors (Bartlett weights, NW_LAGS = 6 lags, no small-sample correction) AND with plain OLS standard errors for comparison;
# alpha reported monthly and annualised (x 12); tracking error = annualised sd (x sqrt(12)) of the monthly (rule - SPY) net returns; information ratio = annualised mean
# (x 12) of (rule - SPY) / tracking error; worst rolling 12-month compounded net return; the share of rolling 36-month windows (overlapping, 36 consecutive holding months,
# compounded net return, windows ending at every month from the 36th) in which the rule's return exceeds SPY's; minimum detectable Sharpe difference at 80% power
# = (MDE_Z_ALPHA + MDE_Z_POWER) * SE with SE = the standard deviation of the bootstrap Sharpe differences.  Charts: equity curves vs SPY (log scale), drawdown curves.
NW_LAGS = 6
ROLLING_WINDOW = 36
MDE_Z_ALPHA = 1.6449
MDE_Z_POWER = 0.8416
OUT_DIR = "results/study32"

# ---- statements required in results/study32/NOTE.md ------------------------------------------------------------------------------------------------------
# Costs cancel for R1-R4 (one entry each, the same as SPY), so R1-R4 are PURE SELECTION TESTS; only R5 pays rebalancing costs.  Holm is valid under dependence and is conservative
# here (the five rules are highly correlated with SPY and with each other).  MTUM's index change on 2020-11-23 (confirmed, iShares).  QUAL's and VLUE's index change on 2015-09-01
# (reported by one secondary source, unverified).  USMV: none found.  No fund was dropped or swapped.  Limitations: US-domiciled ETFs (30% dividend withholding for Malaysians,
# the same for SPY); USD returns; about 11-15 years of monthly data = low power; one fund family (iShares MSCI factors) only; the four funds are survivors by construction;
# fund expense ratios are already inside the prices.


# =============================================================================================
# IMPLEMENTATION (added after the gates commit; the constants block above is frozen by tests/test_study32_factor_etfs.py)
# =============================================================================================
import json  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, SRC)
import study31_published_rules as s31  # noqa: E402   (generic simulator, statistics and paired bootstrap)
import study32_data as sd32  # noqa: E402

ALL = list(TICKERS)
sim_arrays, sharpe_e, max_dd, cagr_m, worst_12m = s31.sim_arrays, s31.sharpe_e, s31.max_dd, s31.cagr_m, s31.worst_12m


# ---- monthly tables ---------------------------------------------------------------------------------------------------------------------------------------
def build_monthly(frames: dict) -> pd.DataFrame:
    """adjOpen on the first trading day of each calendar month, gap-free monthly PeriodIndex."""
    fo = pd.DataFrame({t: sd32.month_first_open(frames[t]) for t in TICKERS})
    return fo.reindex(pd.period_range(fo.index.min(), fo.index.max(), freq="M"))


def holding_returns(fo: pd.DataFrame) -> pd.DataFrame:
    return fo.shift(-1) / fo - 1.0


def start_month(rule: str, frames: dict) -> pd.Period:
    """First full calendar month AFTER the month of the ETF's first Tiingo bar (R5: the latest of the four)."""
    members = MULTI_MEMBERS if rule == "R5" else (RULE_ETF[rule],)
    return max(frames[t].index.min().to_period("M") + 1 for t in members)


def rule_weights(rule: str, index: pd.PeriodIndex) -> pd.DataFrame:
    W = pd.DataFrame(0.0, index=index, columns=ALL)
    if rule == "R5":
        for t in MULTI_MEMBERS:
            W[t] = 0.25
    else:
        W[RULE_ETF[rule]] = 1.0
    return W


def bench_weights(index: pd.PeriodIndex) -> pd.DataFrame:
    W = pd.DataFrame(0.0, index=index, columns=ALL)
    W[BENCH] = 1.0
    return W


def holdout_months(rule: str, frames: dict, ret: pd.DataFrame) -> pd.PeriodIndex:
    months = pd.period_range(start_month(rule, frames), HOLDOUT_END, freq="M")
    members = MULTI_MEMBERS if rule == "R5" else (RULE_ETF[rule],)
    need = list(members) + [BENCH, CASH]
    bad = [str(h) for h in months if h not in ret.index or ret.loc[h, need].isna().any()]
    if bad:
        raise RuntimeError(f"{rule}: holdout months without data: {bad[:5]}")
    return months


# ---- statistics -------------------------------------------------------------------------------------------------------------------------------------------
def regress(y: np.ndarray, x: np.ndarray, lags: int = NW_LAGS) -> dict:
    """y = alpha + beta x + e.  Plain OLS standard errors and Newey-West (Bartlett weights, `lags` lags, no small-sample correction)."""
    n = len(y)
    X = np.column_stack([np.ones(n), x])
    XtXi = np.linalg.inv(X.T @ X)
    b = XtXi @ X.T @ y
    e = y - X @ b
    cov_ols = (e @ e / (n - 2)) * XtXi
    u = X * e[:, None]
    S = u.T @ u
    for l in range(1, lags + 1):
        G = u[l:].T @ u[:-l]
        S = S + (1.0 - l / (lags + 1.0)) * (G + G.T)
    cov_hac = XtXi @ S @ XtXi
    se_o, se_h = np.sqrt(np.diag(cov_ols)), np.sqrt(np.diag(cov_hac))
    return {"alpha": float(b[0]), "beta": float(b[1]), "t_alpha_ols": float(b[0] / se_o[0]), "t_beta_ols": float(b[1] / se_o[1]),
            "t_alpha_hac": float(b[0] / se_h[0]), "t_beta_hac": float(b[1] / se_h[1])}


def rolling_window_share(net_a, net_b, window: int = ROLLING_WINDOW) -> float:
    a, b = np.concatenate([[1.0], np.cumprod(1 + np.asarray(net_a))]), np.concatenate([[1.0], np.cumprod(1 + np.asarray(net_b))])
    if len(net_a) < window:
        return float("nan")
    ra, rb = a[window:] / a[:-window], b[window:] / b[:-window]
    return float(np.mean(ra > rb))


def stats_row(sim: dict, bil: np.ndarray, W: np.ndarray) -> dict:
    net = sim["net"]
    return {"N": int(len(net)), "cagr": cagr_m(net), "sharpe": sharpe_e(net - bil), "max_dd": max_dd(net), "ann_vol": float(net.std(ddof=1) * np.sqrt(ANN)), "worst_12m": worst_12m(net),
            "trade_months": int((sim["traded"] > 1e-12).sum()), "cost_paid_pct": float(sim["cost"].sum() * 100.0), "final_equity": float(sim["equity"][-1])}


def holm5(p_by: dict, diff_by: dict) -> dict:
    """Step-down across the five rules with the explicit thresholds HOLM_THRESHOLDS (ascending p); stop at the first failure."""
    order = sorted(p_by, key=lambda r: p_by[r])
    res, failed = {}, False
    for k, r in enumerate(order):
        thr = HOLM_THRESHOLDS[k]
        ok = (not failed) and p_by[r] < thr and diff_by[r] > 0
        failed = failed or not ok
        res[r] = {"p": p_by[r], "threshold": thr, "rank": k + 1, "pass": bool(ok)}
    return res


def evaluate_rule(rule: str, frames: dict = None, fo: pd.DataFrame = None) -> dict:
    fo = fo if fo is not None else build_monthly(frames)
    ret = holding_returns(fo)
    months = holdout_months(rule, frames, ret)
    Wr, Wb = rule_weights(rule, months).values, bench_weights(months).values
    R = ret.loc[months].fillna(0.0).values
    bil = ret.loc[months, CASH].values
    out = {"months": months, "tables": {}, "N": len(months), "bil": bil}
    for cname, c in COST_PER_SIDE.items():
        s_r, s_b = sim_arrays(Wr, R, c), sim_arrays(Wb, R, c)
        out["tables"][cname] = {RULE_NAMES[rule]: stats_row(s_r, bil, Wr), "SPY": stats_row(s_b, bil, Wb)}
        if cname == "BASE":
            out["net_r"], out["net_b"] = s_r["net"], s_b["net"]
    ex_r, ex_b = out["net_r"] - bil, out["net_b"] - bil
    boot = s31.paired_bootstrap(ex_r, ex_b, draws=BOOT_DRAWS, mean_block=BOOT_MEAN_BLOCK, seed=BOOT_SEED)
    half = len(months) // 2
    halves = {}
    for nm, sl in (("first", slice(0, half)), ("second", slice(half, None))):
        a = sim_arrays(Wr[sl], R[sl], COST_PER_SIDE["BASE"])["net"] - bil[sl]
        b = sim_arrays(Wb[sl], R[sl], COST_PER_SIDE["BASE"])["net"] - bil[sl]
        halves[nm] = {"start": str(months[sl][0]), "end": str(months[sl][-1]), "N": int(len(a)), "sharpe_rule": sharpe_e(a), "sharpe_bench": sharpe_e(b), "diff": sharpe_e(a) - sharpe_e(b)}
    reg = regress(ex_r, ex_b)
    active = out["net_r"] - out["net_b"]
    te = float(active.std(ddof=1) * np.sqrt(ANN))
    v = {"N": len(months), "start": str(months[0]), "end": str(months[-1]), "sharpe_rule": sharpe_e(ex_r), "sharpe_bench": sharpe_e(ex_b), "cagr_rule": cagr_m(out["net_r"]), "cagr_bench": cagr_m(out["net_b"]),
         "dd_rule": max_dd(out["net_r"]), "dd_bench": max_dd(out["net_b"]), "vol_rule": float(out["net_r"].std(ddof=1) * np.sqrt(ANN)), "vol_bench": float(out["net_b"].std(ddof=1) * np.sqrt(ANN)),
         "boot": boot, "halves": halves, "mde": float((MDE_Z_ALPHA + MDE_Z_POWER) * boot["se"]), "reg": reg, "alpha_ann": reg["alpha"] * ANN,
         "tracking_error": te, "info_ratio": float(active.mean() * ANN / te) if te > 0 else float("nan"), "roll36_share": rolling_window_share(out["net_r"], out["net_b"])}
    out["v"] = v
    return out


def gate_rows(v: dict, g1_pass: bool, g1_threshold: float = float("nan")) -> dict:
    h = v["halves"]
    return {
        "G1": (g1_pass, f"Sharpe diff {v['boot']['diff_obs']:+.3f} (rule {v['sharpe_rule']:.3f} vs SPY {v['sharpe_bench']:.3f}); recentred p = {v['boot']['p']:.4f}", f"Holm threshold {g1_threshold:.4f}"),
        "G2": (v["cagr_rule"] >= v["cagr_bench"], f"rule CAGR {v['cagr_rule'] * 100:+.2f}%", f">= SPY {v['cagr_bench'] * 100:+.2f}%"),
        "G3": (h["first"]["diff"] > 0 and h["second"]["diff"] > 0, f"diff first {h['first']['diff']:+.3f}, second {h['second']['diff']:+.3f}", "both > 0"),
        "G4": (v["dd_rule"] <= v["dd_bench"], f"rule maxDD {v['dd_rule'] * 100:.1f}%", f"<= SPY {v['dd_bench'] * 100:.1f}%"),
    }


def verdict(gates: dict) -> str:
    if not gates["G1"][0]:
        return "KILLED"
    return "CONFIRMED" if all(g[0] for g in gates.values()) else "NOT CONFIRMED"


def lower_risk_only(gates: dict, v: dict) -> bool:
    return (not gates["G1"][0]) and gates["G4"][0] and v["vol_rule"] < v["vol_bench"]


# ---- run, outputs ------------------------------------------------------------------------------------------------------------------------------------------
def git_head() -> str:
    import subprocess
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "src", "tests"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    if dirty:
        raise SystemExit("refusing to open the HOLDOUT with uncommitted src/tests changes:\n" + dirty)
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()


def fmt_table(rows: dict) -> list:
    L = ["| Strategy | CAGR | Sharpe (excess over BIL) | max DD | ann. vol | worst 12m | months with a trade | cost paid % | final equity |", "|---|---|---|---|---|---|---|---|---|"]
    for k, s in rows.items():
        L.append(f"| {k} | {s['cagr'] * 100:+.2f}% | {s['sharpe']:+.3f} | {s['max_dd'] * 100:.1f}% | {s['ann_vol'] * 100:.1f}% | {s['worst_12m'] * 100:+.1f}% | {s['trade_months']} | {s['cost_paid_pct']:.2f} | {s['final_equity']:.3f} |")
    return L


def render_findings(res: dict, gates: dict, verd: dict, commit: str) -> str:
    L = ["# Study 32 -- factor ETFs (rule-based stock picking) vs SPY, post-launch only: FINDINGS", "",
         f"Auto-generated by `src/study32_factor_etfs.py --holdout` from the single HOLDOUT run; no hand-entered numbers.  Gates are as frozen in commit `b26b55f`.  Producing commit: `{commit}`.", "",
         "## Verdicts", "", "| Rule | Holding months | Verdict | Gates passed | lower-risk-only (report-only) | min detectable Sharpe difference at 80% power (report-only) |", "|---|---|---|---|---|---|"]
    for r in RULE_IDS:
        v = res[r]["v"]
        L.append(f"| {r} {RULE_NAMES[r]} | {v['start']} .. {v['end']} ({v['N']}) | **{verd[r]}** | {sum(x[0] for x in gates[r].values())}/4 | {'YES' if lower_risk_only(gates[r], v) else 'no'} | {v['mde']:.3f} |")
    L += ["", "## Report-only: risk and regression vs SPY (BASE cost; regression of monthly excess returns over BIL; t-stats with Newey-West HAC, 6 lags, and plain OLS)", "",
          "| Rule | beta | t(beta) HAC | t(beta) OLS | alpha (monthly) | alpha (annualised) | t(alpha) HAC | t(alpha) OLS | tracking error | information ratio | vol rule / SPY | share of rolling 36m windows beating SPY |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in RULE_IDS:
        v = res[r]["v"]
        g = v["reg"]
        L.append(f"| {r} {RULE_NAMES[r]} | {g['beta']:.3f} | {g['t_beta_hac']:.1f} | {g['t_beta_ols']:.1f} | {g['alpha'] * 100:+.3f}% | {v['alpha_ann'] * 100:+.2f}% | {g['t_alpha_hac']:+.2f} | {g['t_alpha_ols']:+.2f} | "
                 f"{v['tracking_error'] * 100:.2f}% | {v['info_ratio']:+.2f} | {v['vol_rule'] * 100:.1f}% / {v['vol_bench'] * 100:.1f}% | {v['roll36_share'] * 100:.0f}% |")
    for r in RULE_IDS:
        L += ["", f"## {r} {RULE_NAMES[r]} vs SPY buy-and-hold (BASE {COST_PER_SIDE['BASE'] * 100:.3f}% per side unless stated)", "", "| Gate | Result | Value | Threshold |", "|---|---|---|---|"]
        for k, (ok, val, thr) in gates[r].items():
            L.append(f"| {k} | {'PASS' if ok else 'FAIL'} | {val} | {thr} |")
        h = res[r]["v"]["halves"]
        L += ["", "G3 half-split (BASE; each half starts empty and pays its own entry cost):", "", "| Half | first month | last month | months | Sharpe rule | Sharpe SPY | difference |", "|---|---|---|---|---|---|---|"]
        for nm in ("first", "second"):
            x = h[nm]
            L.append(f"| {nm} | {x['start']} | {x['end']} | {x['N']} | {x['sharpe_rule']:+.3f} | {x['sharpe_bench']:+.3f} | {x['diff']:+.3f} |")
        for cname in COST_PER_SIDE:
            L += ["", f"### {r} HOLDOUT, {cname} = {COST_PER_SIDE[cname] * 100:.3f}% per side", ""] + fmt_table(res[r]["tables"][cname])
    return "\n".join(L) + "\n"


def render_note(res: dict, gates: dict, verd: dict, commit: str, dsum: pd.DataFrame, dl: str) -> str:
    vs = "; ".join(f"{r} {RULE_NAMES[r]}: {verd[r]}" for r in RULE_IDS)
    first = ", ".join(f"{x.ticker} {x.first_bar}" for x in dsum.itertuples())
    return f"""# Study 32 NOTE

**Question.** Do rule-based stock-selection ETFs (iShares MSCI factor ETFs: MTUM momentum, QUAL quality, VLUE value, USMV min vol, and an equal-weight blend) beat holding SPY, measured only on data after each ETF launched?  If professional rule-based stock picking cannot beat the index, a homemade retail bot is very unlikely to.

**Verdict (HOLDOUT, opened once):** {vs}.

**Producing commit (code that generated the holdout output):** `{commit}`.  Gates and constants frozen in `b26b55f`.  There is no development window; any bug found afterwards goes in the bug log and is reported, not silently re-run.

**Data.** Tiingo end-of-day API (free account; key from the environment variable `TIINGO_API_KEY` only, never printed, logged or committed), adjOpen/adjClose (adjusted for splits and cash dividends).  Download date(s): {dl}.  First bars: {first}.  Raw prices are git-ignored (Tiingo personal-use terms) and a test fails if any is tracked; only derived statistics are committed.  Pre-launch index history is ignored.

**Reading the design.**
- Costs cancel for R1-R4 (one entry each, the same as SPY), so R1-R4 are pure selection tests; only R5 pays monthly rebalancing costs.
- Holm is valid under dependence and is conservative here: the five rules are highly correlated with SPY and with each other.  The step-down thresholds in ascending-p order are 0.01, 0.0125, 0.0167, 0.025, 0.05.
- Sharpe is on monthly returns in excess of BIL; the regression t-statistics are reported with Newey-West (6 lags) and with plain OLS standard errors.

**Index and methodology changes (limitations; no fund was dropped or swapped).**
- MTUM: the index changed on 2020-11-23 from the MSCI USA Momentum Index to the MSCI USA Momentum SR Variant Index (confirmed, iShares).
- QUAL and VLUE: an index change on 2015-09-01 is reported by one secondary source (unverified).
- USMV: none found.

**Limitations.** US-domiciled ETFs (30% dividend withholding for Malaysians, the same for SPY); USD returns, not MYR; about 11-15 years of monthly data means low power (minimum detectable Sharpe differences are in FINDINGS); one fund family (iShares MSCI factors) only; the four funds are survivors by construction (all still exist in 2026); fund expense ratios are already inside the prices.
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
        ax.plot(x, eq_b, label="SPY buy-and-hold", color="#d9822b", lw=1.6)
        ax.set_yscale("log"); ax.set_title(f"{r} holdout equity (log scale, start 1.0)"); ax.legend(fontsize=8); ax.grid(alpha=.25)
        fig.tight_layout(); fig.savefig(os.path.join(out, f"equity_{r}.png"), dpi=130); plt.close(fig)
        fig, ax = plt.subplots(figsize=(9, 3.8))
        for eq, lab, c in ((eq_r, f"{r} {RULE_NAMES[r]}", "#2a6fbb"), (eq_b, "SPY", "#d9822b")):
            ef = np.concatenate([[1.0], eq])
            ax.plot(x, (ef / np.maximum.accumulate(ef) - 1.0)[1:] * 100, label=lab, color=c, lw=1.4)
        ax.set_title(f"{r} holdout drawdown (%)"); ax.legend(); ax.grid(alpha=.25)
        fig.tight_layout(); fig.savefig(os.path.join(out, f"drawdown_{r}.png"), dpi=130); plt.close(fig)


def update_registry(gates: dict) -> None:
    p = os.path.join(REPO, "results", "gate_registry.csv")
    lines = open(p, "rb").read().decode("utf-8").split("\r\n")
    for i, ln in enumerate(lines):
        for r in RULE_IDS:
            for g in GATES:
                if ln.startswith('"Study 32') and f" {r} " in ln and f" {g} (" in ln:
                    ok, val, thr = gates[r][g]
                    lines[i] = ln[:-1] + f"; HOLDOUT {'PASS' if ok else 'FAIL'}: {val.replace(chr(34), '')} vs {thr}" + '"'
    open(p, "wb").write("\r\n".join(lines).encode("utf-8"))


def run_holdout(raw_dir: str = sd32.RAW_DIR) -> None:
    commit = git_head()
    out = os.path.join(REPO, OUT_DIR)
    if os.path.exists(os.path.join(out, "holdout_gates.csv")):
        raise SystemExit("the HOLDOUT has already been run once; it is not rerun")
    frames = sd32.load_all(raw_dir)
    dsum = sd32.summary(frames)
    fo = build_monthly(frames)
    res = {r: evaluate_rule(r, frames, fo) for r in RULE_IDS}
    g1 = holm5({r: res[r]["v"]["boot"]["p"] for r in RULE_IDS}, {r: res[r]["v"]["boot"]["diff_obs"] for r in RULE_IDS})
    gates = {r: gate_rows(res[r]["v"], g1[r]["pass"], g1[r]["threshold"]) for r in RULE_IDS}
    verd = {r: verdict(gates[r]) for r in RULE_IDS}
    os.makedirs(out, exist_ok=True)
    pd.DataFrame([{"rule": r, "cost": c, "strategy": s, **st} for r in RULE_IDS for c, tab in res[r]["tables"].items() for s, st in tab.items()]).to_csv(os.path.join(out, "holdout_tables.csv"), index=False)
    pd.DataFrame([{"rule": r, "gate": k, "pass": ok, "value": val, "threshold": thr, "holm_rank": g1[r]["rank"] if k == "G1" else "", "holm_p": g1[r]["p"] if k == "G1" else "", "holm_threshold": g1[r]["threshold"] if k == "G1" else ""}
                  for r in RULE_IDS for k, (ok, val, thr) in gates[r].items()]).to_csv(os.path.join(out, "holdout_gates.csv"), index=False)
    pd.DataFrame([{"rule": r, "half": nm, **x} for r in RULE_IDS for nm, x in res[r]["v"]["halves"].items()]).to_csv(os.path.join(out, "holdout_halves.csv"), index=False)
    pd.DataFrame([{"rule": r, "verdict": verd[r], "lower_risk_only": lower_risk_only(gates[r], res[r]["v"]), "mde_sharpe_diff_80pct_power": res[r]["v"]["mde"], "boot_se": res[r]["v"]["boot"]["se"], **res[r]["v"]["reg"],
                   "alpha_annualised": res[r]["v"]["alpha_ann"], "tracking_error": res[r]["v"]["tracking_error"], "information_ratio": res[r]["v"]["info_ratio"], "roll36_share": res[r]["v"]["roll36_share"],
                   "vol_rule": res[r]["v"]["vol_rule"], "vol_spy": res[r]["v"]["vol_bench"]} for r in RULE_IDS]).to_csv(os.path.join(out, "holdout_verdicts.csv"), index=False)
    dsum.to_csv(os.path.join(out, "data_summary.csv"), index=False)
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
        raise SystemExit("Study 32 has no development window.  The HOLDOUT is opened once, with --holdout, only after the owner's review.")
