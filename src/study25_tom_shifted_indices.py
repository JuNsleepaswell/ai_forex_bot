#!/usr/bin/env python3
"""
study25_tom_shifted_indices.py -- Study 25: confirmation of the SHIFTED turn-of-the-month window on DAX, FTSE 100 and Nikkei 225.  ONE SCREEN.

Why this study exists, stated before any result: Study 24 (US500) was KILLED (T1 t = 1.84, T2, T5 fail).  Its report-only variant, the shifted window
(days -4 to +1: entry at the close of day -5, exit at the close of day +1), looked better on US500 (net Sharpe +0.450, Welch t +2.86) -- but that variant
was chosen AFTER seeing the US500 results, so the US500 number is in-sample and is not evidence.  This study tests the SAME shifted window, fixed
now, on indices that were not used in Study 24, as a confirmation.  It is not a rescue of Study 24 and does not change Study 24's verdict.

Hypothesis ("who loses"): scheduled month-end flows (payroll contributions into retirement accounts, pension payments) lift equities around the turn of the
month regardless of price; sellers into that demand lose to anyone positioned before it.  The flows are not US-specific.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  No index price has been pulled and no return computed.  The only things read before this commit
(neither is a return): the swap fields and the live quote of GER40 / UK100 / JPN225 from the MT5 terminal's symbol_info (connected server FusionMarkets-Demo; the
quotes read bid = ask = 0, spread 0, i.e. the feed was not live, so NO spread could be measured), and the Study 24 cost constants.  The implementation is added in a
LATER commit; tests/test_study25_tom_shifted_indices.py fails if the constants block changes after the gates commit.  Decisions made after results are recorded ONLY as
dated AMENDMENTS outside the constants block.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-16; committed BEFORE any index price is pulled)
# =============================================================================================

# ---- indices: (label, yfinance ticker, CFD symbol on the connected server, swap_long read from symbol_info) -----------
INDICES = (("DAX", "^GDAXI", "GER40", -4.67),
           ("FTSE100", "^FTSE", "UK100", -6.29),
           ("NIKKEI225", "^N225", "JPN225", -3.39))
SWAP_SERVER = "FusionMarkets-Demo"      # the terminal's connected server at the read (not MetaQuotes-Demo)
SWAP_MODE = 5                           # all three: SYMBOL_SWAP_MODE_INTEREST_CURRENT, swap_long = ANNUAL PERCENT of the position's value
SWAP_ROLLOVER3DAYS = 5                  # all three: three nights charged on Friday
SWAP_DAYS_IN_YEAR = 365
SAMPLE_START = "1990-01-01"             # first date requested; an index whose data start later is used from its first date (stated in FINDINGS)
SAMPLE_END = "2026-12-14"
# Trading days = the dates of each index's own yfinance daily bars with a non-NaN Close.  Returns are log returns of the local-currency index level (no FX).
# DAX (^GDAXI) is a PERFORMANCE (total-return) index; FTSE 100 and Nikkei 225 are price indices.  No dividend adjustment is attempted.
MIN_WINDOWS_EVALUABLE = 200             # an index with fewer monthly windows is NOT EVALUABLE: its gates are not evaluated and it does not count as passed

# ---- the shifted ToM window (fixed; no window search; same construction as Study 24, shifted) -------------------------
# Month m (the index's own calendar): day -1 = the LAST trading day L of m; days +1, +2, ... = the first trading days of m+1 (no day 0).  LONG one unit,
# entry at the CLOSE of day -5 (index L-4), exit at the CLOSE of day +1 (index L+1): window return = ln(close day +1 / close day -5) = the sum of FIVE daily
# log returns (days -4, -3, -2, -1, +1).  One trade per month; a month is used only if its day +1 is on or before SAMPLE_END.
WINDOW_ENTRY_DAY = -5
WINDOW_EXIT_DAY = 1
WINDOW_RETURNS = 5

# ---- costs (net returns): the Study 24 treatment where it can be applied, an ASSUMED flat spread where it cannot ---------
# Study 24 charged Study 22's MEASURED US500 spread by year.  No spread can be measured for these CFDs (no tick history on the demo, and the quotes read as
# bid = ask = 0).  The spread is therefore an ASSUMPTION, not a measurement: SPREAD_BP_ROUND_TRIP basis points of the mid per round trip, in EVERY year and for
# EVERY index (a little above the highest year Study 22 measured for US500, 1.84 bp), split half at the entry day and half at the exit day.  No commission is
# charged (the commission on index CFDs at this broker was not measured; Study 23 measured $4.00 per lot round trip on three FX pairs only).  Report-only
# sensitivities below show the result at 0 and at twice the assumed spread.  Gates T1 (gross) and, to a lesser degree, T4 / T5 are what the pass rule uses.
SPREAD_BP_ROUND_TRIP = 2.0
# Financing: SWAP_LONG (per index, above) as an annual percent of notional, charged per CALENDAR night from the entry date to the exit date (a weekend is three
# nights, as the Friday triple rolls it), booked on the day the night ends; the same flat rate in every year (a stated simplification).

# ---- sharpe -----------------------------------------------------------------------------------------------------
# Daily series over EVERY trading day of the index in the sample: the daily log return on days the position is held (each of the five window returns, less
# that day's share of spread and swap), 0.0 on the days it is flat.  Sharpe = mean / std * sqrt(ANN_DAYS).
ANN_DAYS = 252

# ---- sub-periods (fixed calendar blocks by the window's ENTRY month; identical to Study 24) --------------------------
SUBPERIODS = (("1990-2003", "1990-01", "2003-12"), ("2004-2016", "2004-01", "2016-12"), ("2017-2026", "2017-01", "2026-12"))
N_SUBPERIODS = len(SUBPERIODS)

# ---- GATES, applied PER INDEX (same definitions as Study 24, with five-return windows) ---------------------------------
# T1: mean window log return minus the mean log return of the BASELINE blocks; Welch t >= 2 and the difference > 0.  BASELINE = after each window, the following
#     trading days are tiled into consecutive blocks of WINDOW_RETURNS daily returns, each block ending at or before the next window's entry close; leftover days
#     are dropped; blocks never overlap each other or any window.  Gross returns.
GATE_T1_MIN_T = 2.0
# T2: net Sharpe of the window-only strategy > 0.5 after spread and financing.
GATE_T2_NET_SHARPE = 0.5
# T3: mean NET window return > 0 in >= 2 of the 3 SUBPERIODS.
GATE_T3_MIN_POSITIVE_SUBPERIODS = 2
# T4: net Sharpe > 0 over the days of the LAST sub-period (2017-2026).
GATE_T4_RECENT_NET_SHARPE = 0.0
# T5: net Sharpe must exceed the 95th percentile of NULL_DRAWS random-window strategies: for every month one random window of WINDOW_RETURNS returns, drawn
#     uniformly among that calendar month's entry closes subject to not preceding the previous drawn window's exit close and fitting inside the sample, with the
#     same costs; the draw's net Sharpe uses the same daily-series definition.
GATE_T5_PERCENTILE = 95
NULL_DRAWS = 1000
NULL_SEED = 25
GATES = ("T1", "T2", "T3", "T4", "T5")
# ---- PASS RULE (the study's decision) ---------------------------------------------------------------------------
# An index PASSES when T1, T4 and T5 all pass (T2 and T3 are reported per index and registered, but are not part of the pass rule).  The CONFIRMATION SUCCEEDS
# when at least MIN_INDICES_PASS of the 3 indices pass; otherwise it FAILS and the shifted window is closed as an unconfirmed in-sample artefact.
PASS_RULE_GATES = ("T1", "T4", "T5")
MIN_INDICES_PASS = 2
GATES_COUNTED_IN_TALLY = len(GATES) * len(INDICES)   # 15: each gate is a separate test on a separate index; counted in results/gate_registry.csv
NEAR_MISS_FRAC = 0.10

# ---- REPORT-ONLY (never gates) ----------------------------------------------------------------------------------
# * the Pearson correlation of each index's monthly window GROSS return with the US500 window return of the SAME calendar month (US500 = Study 24's committed ^GSPC
#   closes, same shifted window), and of the three indices with each other: overlap with the US effect weakens the independence of the check;
# * per index: mean gross / net window return, the baseline mean, net Sharpe vs buy-and-hold of that index (log level return, no costs), share of days held;
# * per sub-period: mean gross and net window return per index; per-year returns per index;
# * the sensitivity of each index's net result to the assumed spread (0 and twice) and to financing (0 and twice the swap);
# * a pooled equal-weight view is NOT computed (it would hide the per-index rule).
SENSITIVITY_SPREAD_MULTIPLES = (0.0, 2.0)
SENSITIVITY_SWAP_MULTIPLES = (0.0, 2.0)
CORR_REFERENCE = "US500"

OUT_DIR = "results/study25"

# =============================================================================================

# IMPLEMENTATION (added after the constants were committed in b36251e; the constants block above is frozen)
import json  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

if SRC not in sys.path:
    sys.path.insert(0, SRC)
import study24_turn_of_month as s24  # noqa: E402  (shared window / cost / Sharpe / null mechanics; its constants are frozen and unchanged)

DATA_DIR = os.path.join(REPO, OUT_DIR)
AMENDMENTS: list = [       # dated, post-constants decisions ONLY (outside the frozen block)
    ("2026-12-16", "After the results, at the owner's request: a generated report-only caveat was added (the size of each T4 margin and the 2017-2026 decay of the window "
                   "return against the earlier sub-periods). It is not a gate and changes no verdict; the 15-gate count is kept."),
]


def load_index(label: str) -> pd.Series:
    df = pd.read_csv(os.path.join(DATA_DIR, f"{label}_daily.csv"), parse_dates=["Date"])
    s = df.set_index("Date")["Close"].astype(float).dropna().sort_index()
    return s[(s.index >= pd.Timestamp(SAMPLE_START)) & (s.index <= pd.Timestamp(SAMPLE_END))]


def swap_series(prices, swap_long):
    return s24.daily_parts(prices, swap_long)


def analyse_index(prices: pd.Series, swap_long: float, spread_mult: float = 1.0, swap_mult: float = 1.0, with_null: bool = True) -> dict:
    """Gates T1-T5 for one index."""
    dates, n = prices.index, len(prices)
    p = prices.values
    r, sw = s24.daily_parts(prices, swap_long * swap_mult)
    cost_arr = np.full(n, SPREAD_BP_ROUND_TRIP * spread_mult)
    cost_of = lambda e: cost_arr[e]  # noqa: E731
    win = s24.tom_windows(dates, WINDOW_ENTRY_DAY, WINDOW_EXIT_DAY)
    out = {"n_days": n, "first_day": str(dates[0].date()), "last_day": str(dates[-1].date()), "n_windows": len(win)}
    if len(win) < MIN_WINDOWS_EVALUABLE:
        out["evaluable"] = False
        return out
    out["evaluable"] = True
    out["first_window"], out["last_window"] = win[0][2], win[-1][2]
    gross = s24.window_returns(r, sw, win, cost_of, False)
    net = s24.window_returns(r, sw, win, cost_of, True)
    blocks = s24.baseline_blocks(win, WINDOW_RETURNS)
    base = np.array([np.log(p[b] / p[a]) for a, b in blocks])
    t1 = s24.welch_t(gross, base)
    out["T1"] = {"n_window": len(gross), "n_baseline": len(base), "mean_window_bp": float(gross.mean() * 1e4), "mean_base_bp": float(base.mean() * 1e4),
                 "diff_bp": float((gross.mean() - base.mean()) * 1e4), "t": t1, "pass": bool(t1 >= GATE_T1_MIN_T and gross.mean() > base.mean())}
    s_net = s24.series_from_windows(n, r, sw, win, cost_of, True)[1:]
    s_gross = s24.series_from_windows(n, r, sw, win, cost_of, False)[1:]
    sh_net, sh_gross = s24.sharpe(s_net), s24.sharpe(s_gross)
    out["T2"] = {"net_sharpe": sh_net, "gross_sharpe": sh_gross, "mean_net_window_bp": float(net.mean() * 1e4), "pass": bool(sh_net > GATE_T2_NET_SHARPE)}
    lab = [w[2] for w in win]
    subs = {}
    for name, a, b in SUBPERIODS:
        idx = [i for i, l in enumerate(lab) if a <= l <= b]
        subs[name] = {"n_windows": len(idx), "mean_gross_window_bp": float(gross[idx].mean() * 1e4) if idx else None,
                      "mean_net_window_bp": float(net[idx].mean() * 1e4) if idx else None}
    npos = sum(1 for v in subs.values() if v["mean_net_window_bp"] is not None and v["mean_net_window_bp"] > 0)
    out["T3"] = {"subperiods": subs, "n_positive": npos, "pass": bool(npos >= GATE_T3_MIN_POSITIVE_SUBPERIODS)}
    _, a4, b4 = SUBPERIODS[-1]
    ym = np.array([f"{d.year}-{d.month:02d}" for d in dates[1:]])
    msk = (ym >= a4) & (ym <= b4)
    sh_last = s24.sharpe(s_net[msk])
    out["T4"] = {"period": SUBPERIODS[-1][0], "net_sharpe": sh_last, "gross_sharpe": s24.sharpe(s_gross[msk]), "n_days": int(msk.sum()),
                 "pass": bool(sh_last > GATE_T4_RECENT_NET_SHARPE)}
    if with_null:
        ns = s24.null_sharpes(n, r, sw, s24.month_ranges(dates, win), cost_arr, WINDOW_RETURNS, NULL_DRAWS, NULL_SEED)
        pct = float(np.percentile(ns, GATE_T5_PERCENTILE))
        out["T5"] = {"strategy_net_sharpe": sh_net, "null_p95": pct, "null_median": float(np.median(ns)), "share_below": float((ns < sh_net).mean()),
                     "draws": len(ns), "pass": bool(sh_net > pct)}
    out["gates"] = {g: bool(out[g]["pass"]) for g in GATES if g in out}
    out["passes_rule"] = bool(all(out[g]["pass"] for g in PASS_RULE_GATES)) if with_null else None
    bh = np.log(p[1:] / p[:-1])
    peryear = {}
    for (e, x, l), g, nn in zip(win, gross, net):
        d = peryear.setdefault(int(dates[e].year), [0, 0.0, 0.0])
        d[0] += 1
        d[1] += g
        d[2] += nn
    out["report"] = {"time_in_market": float((s_net != 0).mean()), "buy_hold_sharpe": s24.sharpe(bh), "net_sharpe": sh_net,
                     "per_year": [{"year": y, "n": v[0], "gross_pct": v[1] * 100, "net_pct": v[2] * 100} for y, v in sorted(peryear.items())]}
    out["_labels"] = lab
    out["_gross"] = [float(x) for x in gross]
    return out


def run_all(index_prices: dict, us500: pd.Series | None = None) -> dict:
    """index_prices: {label: price series}.  Returns the whole result including the pass rule, sensitivities and correlations."""
    res = {"indices": {}}
    for label, _, _, swap in INDICES:
        pr = index_prices[label]
        a = analyse_index(pr, swap)
        if a.get("evaluable"):
            sens = {}
            for m in SENSITIVITY_SPREAD_MULTIPLES:
                sens[f"spread x{m:g}"] = s24.sharpe(_net_series(pr, swap, m, 1.0))
            for m in SENSITIVITY_SWAP_MULTIPLES:
                sens[f"swap x{m:g}"] = s24.sharpe(_net_series(pr, swap, 1.0, m))
            a["report"]["sensitivity_net_sharpe"] = sens
        res["indices"][label] = a
    ev = [k for k, v in res["indices"].items() if v.get("evaluable")]
    passed = [k for k in ev if res["indices"][k]["passes_rule"]]
    res["n_evaluable"], res["passed"] = len(ev), passed
    res["confirmed"] = bool(len(passed) >= MIN_INDICES_PASS)
    # report-only correlations of monthly gross window returns
    ser = {k: pd.Series(v["_gross"], index=v["_labels"]) for k, v in res["indices"].items() if v.get("evaluable")}
    if us500 is not None:
        w = s24.tom_windows(us500.index, WINDOW_ENTRY_DAY, WINDOW_EXIT_DAY)
        rr = np.log(us500.values[[x for _, x, _ in w]] / us500.values[[e for e, _, _ in w]])
        ser[CORR_REFERENCE] = pd.Series(rr, index=[l for _, _, l in w])
    names = list(ser)
    corr = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            j = pd.concat([ser[a], ser[b]], axis=1, join="inner").dropna()
            corr[f"{a} vs {b}"] = {"n_months": len(j), "corr": float(np.corrcoef(j.iloc[:, 0], j.iloc[:, 1])[0, 1]) if len(j) > 10 else None}
    res["correlations"] = corr
    for v in res["indices"].values():
        v.pop("_labels", None)
        v.pop("_gross", None)
    return res


def _net_series(prices, swap_long, spread_mult, swap_mult):
    n = len(prices)
    r, sw = s24.daily_parts(prices, swap_long * swap_mult)
    cost_arr = np.full(n, SPREAD_BP_ROUND_TRIP * spread_mult)
    win = s24.tom_windows(prices.index, WINDOW_ENTRY_DAY, WINDOW_EXIT_DAY)
    return s24.series_from_windows(n, r, sw, win, lambda e: cost_arr[e], True)[1:]


def render(res: dict) -> str:
    f = lambda x, d=3: "n/a" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:+.{d}f}"  # noqa: E731
    L = ["# Study 25 -- shifted turn-of-the-month window (days -4..+1) on DAX, FTSE 100 and Nikkei 225", "",
         f"**{'CONFIRMED' if res['confirmed'] else 'NOT CONFIRMED'}**: {len(res['passed'])} of {res['n_evaluable']} evaluable indices pass T1, T4 and T5 "
         f"(rule: at least {MIN_INDICES_PASS} of {len(INDICES)}; passing: {', '.join(res['passed']) or 'none'}). Generated by `src/study25_tom_shifted_indices.py`; no number below was typed by hand.", "",
         "This is a confirmation of a window that was chosen AFTER seeing Study 24's US500 results (its report-only variant); the US500 numbers for that window are in-sample and are not evidence. "
         "It does not change Study 24's verdict.", "",
         f"Window: entry = close of day {WINDOW_ENTRY_DAY}, exit = close of day +{WINDOW_EXIT_DAY} ({WINDOW_RETURNS} daily returns), long only; each index uses its own trading calendar.", "",
         "## Gates per index", "", "| index | window mean (bp) | baseline (bp) | T1 t | T2 net Sharpe | T3 sub-periods > 0 | T4 net Sharpe 2017-26 | T5 net Sharpe vs null p95 | passes rule |", "|---|---|---|---|---|---|---|---|---|"]
    ok = lambda b: "PASS" if b else "FAIL"  # noqa: E731
    for k, v in res["indices"].items():
        if not v.get("evaluable"):
            L.append(f"| {k} | NOT EVALUABLE ({v['n_windows']} windows < {MIN_WINDOWS_EVALUABLE}) | | | | | | | **no** |")
            continue
        t1, t2, t3, t4, t5 = (v[g] for g in GATES)
        L.append(f"| {k} | {t1['mean_window_bp']:+.1f} | {t1['mean_base_bp']:+.1f} | {f(t1['t'], 2)} **{ok(t1['pass'])}** | {f(t2['net_sharpe'])} {ok(t2['pass'])} | {t3['n_positive']} of {N_SUBPERIODS} {ok(t3['pass'])} | "
                 f"{f(t4['net_sharpe'])} **{ok(t4['pass'])}** | {f(t5['strategy_net_sharpe'])} vs {f(t5['null_p95'])} (above {t5['share_below'] * 100:.1f}%) **{ok(t5['pass'])}** | **{'yes' if v['passes_rule'] else 'no'}** |")
    L += ["", "T2 and T3 are reported and registered but are not part of the pass rule (T1, T4, T5).", "", "## Sub-periods (windows by entry month; mean window return in bp, gross / net)", "",
          "| index | " + " | ".join(s[0] for s in SUBPERIODS) + " |", "|---|" + "---|" * len(SUBPERIODS)]
    for k, v in res["indices"].items():
        if v.get("evaluable"):
            L.append(f"| {k} | " + " | ".join(f"{s['mean_gross_window_bp']:+.1f} / {s['mean_net_window_bp']:+.1f} (n={s['n_windows']})" for s in v["T3"]["subperiods"].values()) + " |")
    L += ["", "## Report-only: independence from the US effect (correlation of monthly window gross returns, same calendar month)", "", "| pair | months | correlation |", "|---|---|---|"]
    for k, v in res["correlations"].items():
        L.append(f"| {k} | {v['n_months']} | {f(v['corr'])} |")
    L += ["", "A correlation well above zero means the non-US indices partly share the US month-end returns, so the three confirmations are not independent of each other or of the US500 numbers.", "",
          "## Report-only: costs, exposure and sensitivities", ""]
    for k, v in res["indices"].items():
        if v.get("evaluable"):
            rp = v["report"]
            L.append(f"- {k}: data {v['first_day']} .. {v['last_day']} ({v['n_days']} days, {v['n_windows']} windows); time in market {rp['time_in_market'] * 100:.1f}%; net Sharpe {f(rp['net_sharpe'])} vs buy-and-hold {f(rp['buy_hold_sharpe'])}; "
                     "net Sharpe at " + ", ".join(f"{a} {f(b)}" for a, b in rp["sensitivity_net_sharpe"].items()) + ".")
    caveat = []
    for k, v in res["indices"].items():
        if v.get("evaluable"):
            sp = list(v["T3"]["subperiods"].values())
            early = [x for x in sp[:-1] if x["n_windows"]]
            e_mean = sum(x["mean_gross_window_bp"] * x["n_windows"] for x in early) / sum(x["n_windows"] for x in early)
            caveat.append((k, v["T4"]["net_sharpe"], v["T4"]["pass"], sp[-1]["mean_gross_window_bp"], e_mean))
    L += ["", "## Report-only caveats (generated)", ""]
    for k, t4, ok4, last, early in caveat:
        L.append(f"- {k}: T4 net Sharpe {t4:+.3f} ({'a PASS' if ok4 else 'a FAIL'} against the > {GATE_T4_RECENT_NET_SHARPE:g} threshold"
                 f"{'; the margin is under 0.05 Sharpe, economically zero' if ok4 and abs(t4) < 0.05 else ''}); mean gross window {last:+.1f} bp in {SUBPERIODS[-1][0]} vs {early:+.1f} bp in the earlier sub-periods.")
    L.append(f"- Decay: the 2017-2026 gross window return is {'LOWER than the earlier-period mean in every evaluable index' if all(c[3] < c[4] for c in caveat) else 'not lower in every evaluable index'} "
             f"({sum(1 for c in caveat if c[3] < c[4])} of {len(caveat)}).")
    L += ["", "## Data and cost notes", "",
          f"- Returns are log returns of each index's local-currency level from yfinance (^GDAXI is a performance index with dividends reinvested; ^FTSE and ^N225 are price indices).",
          f"- Spread: **assumed**, {SPREAD_BP_ROUND_TRIP:g} bp of mid per round trip in every year (half at entry, half at exit). It could NOT be measured: the connected server's quotes read bid = ask = 0 and the demo has no tick history. This is not the Study 24 treatment (measured by year); it is a flat assumption, stated before the run, with sensitivities above. No commission is charged (not measured for index CFDs).",
          "- Financing: swap long as an annual percent of notional, read from " + SWAP_SERVER + " (" + ", ".join(f"{c} {s:+.2f}" for _, _, c, s in INDICES) + "), mode 5, per calendar night, flat in every year.",
          "- The pass rule uses T1 (gross), and T4 / T5 (net, so they depend on the assumed costs).", "", "## Amendments", ""] + ([f"- {a}: {b}" for a, b in AMENDMENTS] or ["- none"])
    return "\n".join(L) + "\n"


def readme_status(repo: str) -> str:
    p = os.path.join(repo, OUT_DIR, "results.json")
    if not os.path.exists(p):
        return "Study 25 (shifted turn-of-the-month window on DAX, FTSE 100, Nikkei 225): not yet run."
    r = json.load(open(p, encoding="utf-8"))
    cells = []
    for k, v in r["indices"].items():
        cells.append(f"{k} t {v['T1']['t']:+.2f}, T1 {'PASS' if v['T1']['pass'] else 'FAIL'}/T4 {'PASS' if v['T4']['pass'] else 'FAIL'}/T5 {'PASS' if v['T5']['pass'] else 'FAIL'}" if v.get("evaluable") else f"{k} not evaluable")
    return (f"Study 25 (shifted turn-of-the-month window on DAX, FTSE 100, Nikkei 225, `{OUT_DIR}/FINDINGS.md`): {'CONFIRMED' if r['confirmed'] else 'NOT CONFIRMED'} "
            f"({len(r['passed'])} of {r['n_evaluable']} indices pass T1, T4, T5; {'; '.join(cells)})")


def main() -> None:
    idx = {lab: load_index(lab) for lab, _, _, _ in INDICES}
    res = run_all(idx, s24.load_prices())
    os.makedirs(DATA_DIR, exist_ok=True)
    json.dump(res, open(os.path.join(DATA_DIR, "results.json"), "w", encoding="utf-8"), indent=1)
    open(os.path.join(DATA_DIR, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(render(res))
    print(readme_status(REPO))


if __name__ == "__main__":
    main()
