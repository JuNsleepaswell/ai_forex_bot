#!/usr/bin/env python3
"""
study38_run.py -- run Study 38 exactly as frozen in src/study38_flow.py (constants block pinned by tests/test_study38_flow.py) and write results/study38/{FINDINGS.md, gates.json, f1_spread_samples.csv}.
Per-trade prices go to results/inspection/study38_trades.csv (git-ignored).  Read-only on every input.   python src/study38_run.py [--registry]
"""
import argparse
import datetime as dt
import json
import math
import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study38_calendar as CAL  # noqa: E402
import study38_flow as F  # noqa: E402

OUT = os.path.join(REPO, "results", "study38")
RAW_M1 = os.path.join(REPO, "data", "study38_raw")
HYP_TITLE = {"A1": "A1 gotobi pre-fix long USDJPY", "A2": "A2 post-fix fade short USDJPY", "B_short": "B-short EURUSD 07:00-13:00 London", "B_long": "B-long EURUSD 13:00-20:45 (21:00) London",
             "C": "C 4pm-fix reversal, EURUSD+GBPUSD, both legs"}


def fr(x, nd=2):
    return "n/a" if x is None or x != x else f"{x:+.{nd}f}"


def yearly_groups(e: pd.DataFrame, first: int, last: int) -> dict:
    """Calendar-year groups of ECB dates; a year with fewer than F.ECB_MIN_DAYS dates is pooled with the previous one (the last year too)."""
    groups, cur = [], None
    for y in range(first, last + 1):
        ds = [d for d in e["date"] if d.year == y]
        if cur is not None and (len(ds) < F.ECB_MIN_DAYS):
            cur["years"].append(y)
            cur["dates"] += ds
        else:
            cur = {"years": [y], "dates": ds}
            groups.append(cur)
    return groups


def clock_section(bars, e) -> dict:
    res = {}
    grp = yearly_groups(e, 2014, 2025)
    b = {}
    for g in grp:
        sub = e[e["date"].isin(g["dates"])]
        b[tuple(g["years"])] = F.clock_check(bars["EURUSD_H1"], sub, "h", sub["usd"], F.ECB_TOL, F.ECB_MIN_HIT)
    res["B_years"] = b
    ok_from = None
    for g in reversed(grp):
        if b[tuple(g["years"])]["pass"]:
            ok_from = g["years"][0]
        else:
            break
    res["B_start_year"] = ok_from
    grp = yearly_groups(e[[d.year >= 2022 for d in e["date"]]], 2022, 2026)
    c = {}
    for g in grp:
        sub = e[e["date"].isin(g["dates"])]
        c[tuple(g["years"])] = F.clock_check(bars["EURUSD_M15"], sub, "15min", sub["usd"], F.ECB_TOL, F.ECB_MIN_HIT)
    res["C_years"] = c
    res["C_ok_years"] = sorted(y for ys, r in c.items() if r["pass"] for y in ys)
    sub = e[[dt.date(2018, 1, 1) <= d <= dt.date(2026, 1, 5) for d in e["date"]]].copy()
    res["JPY"] = F.clock_check(bars["USDJPY_M15"], sub, "15min", sub["jpy"] / sub["usd"], F.ECB_TOL_JPY, F.ECB_MIN_HIT_JPY)
    res["EURUSD_M15_all"] = F.clock_check(bars["EURUSD_M15"], e[[d >= dt.date(2022, 1, 13) for d in e["date"]]], "15min", e[[d >= dt.date(2022, 1, 13) for d in e["date"]]]["usd"], F.ECB_TOL, F.ECB_MIN_HIT)
    p = os.path.join(RAW_M1, "EURUSD_M1.csv")
    if os.path.exists(p):
        m1 = F.bars_from(pd.read_csv(p, parse_dates=["time"]).set_index("time"))
        sub = e[[d >= dt.date(2026, 9, 24) for d in e["date"]]]
        res["M1"] = F.clock_check(m1, sub, "1min", sub["usd"], F.ECB_TOL, F.ECB_MIN_HIT)
    return res


def evaluate(hyp: str, tr: pd.DataFrame, plc: pd.DataFrame | None, null_means, n_shifts: int | None, evaluable: bool, why: str) -> dict:
    r = {"hyp": hyp, "evaluable": evaluable, "why": why, "n": int(len(tr)), "n_shifts": n_shifts}
    if not evaluable or len(tr) < F.MIN_TRADES:
        r["evaluable"] = False
        r["why"] = why or f"{len(tr)} trades < {F.MIN_TRADES}"
        r["verdict"] = "NOT EVALUABLE"
        r["p"] = 1.0
        return r
    x = tr["net"].to_numpy()
    bs = F.boot_mean(x, F.week_keys(tr["date"]))
    h1, h2 = F.halves(tr)
    r.update({"mean_net": bs["mean"], "mean_gross": float(tr["gross"].mean()), "mean_cost": float(tr["cost"].mean()), "p": bs["p"], "mde": bs["mde"], "se": bs["se"], "weeks": bs["weeks"],
              "mean_net_2x": float((tr["gross"] - F.STRESS_MULT * tr["cost"]).mean()), "half1": float(h1["net"].mean()), "half2": float(h2["net"].mean()), "n_half": (len(h1), len(h2)),
              "null_p95": F.p95(null_means), "null_median": float(np.median(null_means)), "stops": int((tr["reason"] == "stop").sum()), "win": float((tr["net"] > 0).mean())})
    r["G2"] = bool(r["mean_net"] > r["null_p95"])
    r["G3"] = bool(r["half1"] > 0 and r["half2"] > 0 and min(r["n_half"]) >= F.MIN_HALF_TRADES)
    r["G4"] = bool(r["mean_net_2x"] > 0)
    return r


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry", action="store_true", help="append the RESULT of every gate to results/gate_registry.csv")
    a = ap.parse_args(argv)
    os.makedirs(OUT, exist_ok=True)
    bars = {n[:-4]: F.load_bars(n) for n in F.DATA_PINS}
    e = F.load_ecb()
    clk = clock_section(bars, e)
    f1 = F.f1_usdjpy_spread()
    pd.DataFrame(f1["rows"]).to_csv(os.path.join(OUT, "f1_spread_samples.csv"), index=False)
    spread_a = max(F.SPREAD_POINTS["USDJPY"], f1["mean"] if f1["n"] else 0.0)
    sp_a, sp_b, sp_c = {"USDJPY": spread_a}, {"EURUSD": F.SPREAD_POINTS["EURUSD"]}, {"EURUSD": F.SPREAD_POINTS["EURUSD"], "GBPUSD": F.SPREAD_POINTS["GBPUSD"]}
    res, trades, report, amend_null = {}, {}, {}, {}
    # ---------------------------------------------------------------- A1 / A2
    a0, a1 = (dt.date.fromisoformat(x) for x in F.SAMPLES["A"])
    gdays, pdays = CAL.gotobi_and_placebo(a0, a1)
    jpy_ok = clk["JPY"]["pass"]
    for rule in ("A1", "A2"):
        tr, dr = F.run_events(F.events_a(rule, gdays), {"USDJPY": bars["USDJPY_M15"]}, sp_a, F.STOP[rule])
        pl, drp = F.run_events(F.events_a(rule, pdays), {"USDJPY": bars["USDJPY_M15"]}, sp_a, F.STOP[rule])
        trades[rule] = tr
        rng = np.random.default_rng(F.NULL_SEED)
        px = pl["net"].to_numpy() if len(pl) else np.array([0.0])
        nm = [rng.choice(px, size=min(len(tr), len(px)), replace=False).mean() for _ in range(F.NULL_DRAWS)] if len(tr) else [0.0]
        res[rule] = evaluate(rule, tr, pl, nm, None, jpy_ok, "" if jpy_ok else "USDJPY implied-ECB clock check failed")
        res[rule].update({"drops": dr, "placebo_n": int(len(pl)), "placebo_mean_net": float(pl["net"].mean()) if len(pl) else None, "placebo_mean_gross": float(pl["gross"].mean()) if len(pl) else None, "placebo_drops": drp})
    # ---------------------------------------------------------------- B
    by = clk["B_start_year"]
    b_ok = by is not None
    bdays = F.london_days(f"{by}-01-01" if b_ok else "2014-01-01", F.SAMPLES["B"][1], skip_year_end=True)
    for rule in ("B_short", "B_long"):
        ev = F.events_b(rule, bdays)
        tr, dr = F.run_events(ev, {"EURUSD": bars["EURUSD_H1"]}, sp_b, F.STOP[rule])
        trades[rule] = tr
        shifts = F.shift_grid(ev, 60)
        sh = [F.run_events(ev, {"EURUSD": bars["EURUSD_H1"]}, sp_b, F.STOP[rule], shift=pd.Timedelta(minutes=s))[0] for s in shifts]
        nm = [x["net"].mean() for x in sh] if b_ok else [0.0]
        res[rule] = evaluate(rule, tr, None, nm, len(shifts), b_ok, "" if b_ok else "no start year passes the EURUSD H1 clock rule through 2025 (2024 and 2025 miss the +-1 h gap)")
        res[rule].update({"drops": dr, "sample_start": f"{by}-01-01" if b_ok else None})
        amend_null[rule] = {"events": ev, "trades": tr, "shifts": shifts, "net": np.array([x["net"].mean() for x in sh]), "gross": np.array([x["gross"].mean() for x in sh])}
    # ---------------------------------------------------------------- C
    okyears = set(clk["C_ok_years"])
    cdays = [d for d in F.london_days(*F.SAMPLES["C"], skip_month_end=True) if d.year in okyears]
    ev = F.events_c(cdays)
    bp = {"EURUSD": bars["EURUSD_M15"], "GBPUSD": bars["GBPUSD_M15"]}
    tr, dr = F.run_events(ev, bp, sp_c, None)
    trades["C"] = tr
    shifts = F.shift_grid(ev, 15)
    nm = [F.run_events(ev, bp, sp_c, None, shift=pd.Timedelta(minutes=s))[0]["net"].mean() for s in shifts] if okyears else [0.0]
    res["C"] = evaluate("C", tr, None, nm, len(shifts), bool(okyears), "" if okyears else "EURUSD M15 clock check failed in every year")
    res["C"].update({"drops": dr, "years_used": sorted(okyears)})
    # ---------------------------------------------------------------- Holm, verdicts
    adj = F.holm({h: res[h]["p"] for h in F.HYPOTHESES})
    for h in F.HYPOTHESES:
        r = res[h]
        r["p_holm"] = adj[h]
        if r["verdict"] == "NOT EVALUABLE" if "verdict" in r else False:
            continue
        r["G1"] = bool(r["mean_net"] > 0 and adj[h] < F.ALPHA)
        r["verdict"] = "KILLED" if r["mean_net"] <= 0 else ("CONFIRMED" if (r["G1"] and r["G2"] and r["G3"] and r["G4"]) else "NOT CONFIRMED")
    amended = amendment_1(res, clk, amend_null, bars, e)
    # ---------------------------------------------------------------- report-only: exact-time / H1 versions
    cd1 = [d for d in F.london_days(*F.SAMPLES["C_H1"], skip_month_end=True)]
    c_h1, _ = F.run_events(F.events_c(cd1, True), {"EURUSD": bars["EURUSD_H1"], "GBPUSD": bars["GBPUSD_H1"]}, sp_c, None)
    bl_days = F.london_days("2022-01-13", F.SAMPLES["B"][1], skip_year_end=True)
    bl_ev = [{**x, "t1": F.london_to_server(F.ts(x["date"], 20, 45))} for x in F.events_b("B_long", bl_days)]
    bl_m15, _ = F.run_events(bl_ev, {"EURUSD": bars["EURUSD_M15"]}, sp_b, F.STOP["B_long"])
    bl_h1, _ = F.run_events(F.events_b("B_long", bl_days), {"EURUSD": bars["EURUSD_H1"]}, sp_b, F.STOP["B_long"])
    report["c_h1"], report["b_long_m15"], report["b_long_h1_same_days"] = c_h1, bl_m15, bl_h1
    # M1 exact-time checks, last ~3 months (report only)
    m1r = {}
    pm = {s: os.path.join(RAW_M1, f"{s}_M1.csv") for s in ("USDJPY", "EURUSD", "GBPUSD")}
    if all(os.path.exists(p) for p in pm.values()):
        mb = {s: F.bars_from(pd.read_csv(p, parse_dates=["time"]).set_index("time")) for s, p in pm.items()}
        d0, d1 = dt.date(2026, 9, 24), dt.date(2026, 12, 30)
        g, pl_ = CAL.gotobi_and_placebo(d0, d1)
        ev1 = [{**x, "t1": F.utc_to_server(F.ts(x["date"], 0, 55))} for x in F.events_a("A1", g)]
        ev2 = [{**x, "t0": F.utc_to_server(F.ts(x["date"], 0, 56))} for x in F.events_a("A2", g)]
        m1r["A1"] = F.run_events(ev1, {"USDJPY": mb["USDJPY"]}, sp_a, F.STOP["A1"])[0]
        m1r["A2 (entry 00:56 open)"] = F.run_events(ev2, {"USDJPY": mb["USDJPY"]}, sp_a, F.STOP["A2"])[0]
        ld = F.london_days(d0.isoformat(), d1.isoformat(), skip_year_end=True)
        m1r["B_short"] = F.run_events(F.events_b("B_short", ld), {"EURUSD": mb["EURUSD"]}, sp_b, F.STOP["B_short"])[0]
        m1r["B_long (exit 20:45)"] = F.run_events([{**x, "t1": F.london_to_server(F.ts(x["date"], 20, 45))} for x in F.events_b("B_long", ld)], {"EURUSD": mb["EURUSD"]}, sp_b, F.STOP["B_long"])[0]
        cd = F.london_days(d0.isoformat(), d1.isoformat(), skip_month_end=True)
        evc = [{**x, "t1": F.london_to_server(F.ts(x["date"], 15, 59))} if x["leg"] == "C1" else {**x, "t0": F.london_to_server(F.ts(x["date"], 16, 1))} for x in F.events_c(cd)]
        m1r["C (15:59 / 16:01)"] = F.run_events(evc, {"EURUSD": mb["EURUSD"], "GBPUSD": mb["GBPUSD"]}, sp_c, None)[0]
    report["m1"] = m1r
    # ---------------------------------------------------------------- outputs
    allt = pd.concat([t.assign(hyp=h) for h, t in trades.items() if len(t)])
    os.makedirs(os.path.join(REPO, "results", "inspection"), exist_ok=True)
    allt.to_csv(os.path.join(REPO, "results", "inspection", "study38_trades.csv"), index=False)
    gates = {h: {k: v for k, v in res[h].items() if k not in ("drops", "placebo_drops")} for h in F.HYPOTHESES}
    json.dump({"gates": gates, "clock": {"B_start_year": clk["B_start_year"], "C_ok_years": clk["C_ok_years"], "JPY": clk["JPY"], "spread_a": spread_a, "f1_mean": f1["mean"], "f1_n": f1["n"]}}, open(os.path.join(OUT, "gates.json"), "w"), indent=1, default=str)
    txt = render(res, trades, clk, f1, spread_a, report, amended) + render_amendment(amended)
    open(os.path.join(OUT, "FINDINGS.md"), "w", encoding="utf-8", newline="\n").write(txt)
    if a.registry:
        update_registry(res)
    print(txt)
    return 0


def pooled_check(b, e, freq: str, first: dt.date, last: dt.date, tol: float, min_hit: float) -> dict:
    sub = e[[first <= d <= last for d in e["date"]]]
    return F.clock_check(b, sub, freq, sub["usd"], tol, min_hit)


def amendment_1(res: dict, clk: dict, an: dict, bars: dict, e: pd.DataFrame) -> dict:
    """AMENDMENT 1 (2026-12-31, POST-RESULT, non-confirmatory): clock gating for B and C = POOLED hit rate and +-1 h gap over the whole span (Study 27 style) AND each year's hit rate >= ECB_MIN_HIT; the per-year gap rule is dropped.
    Everything else (rules, costs, stops, gates, Holm family of 5) is the frozen one; A1, A2 are unchanged."""
    out = {"B": {}, "C": {}, "verdicts": {}}
    pb = pooled_check(bars["EURUSD_H1"], e, "h", dt.date(2014, 1, 1), dt.date(2025, 12, 31), F.ECB_TOL, F.ECB_MIN_HIT)
    yb = {ys[0]: r["hit"] for ys, r in clk["B_years"].items()}
    out["B"] = {"pooled": pb, "years_min_hit": min(yb.values()), "pass": bool(pb["pass"] and min(yb.values()) >= F.ECB_MIN_HIT)}
    pc = pooled_check(bars["EURUSD_M15"], e, "15min", dt.date(2022, 1, 13), dt.date(2026, 1, 21), F.ECB_TOL, F.ECB_MIN_HIT)
    yc = {ys[0]: r["hit"] for ys, r in clk["C_years"].items()}
    out["C"] = {"pooled": pc, "years_min_hit": min(yc.values()), "pass": bool(pc["pass"] and min(yc.values()) >= F.ECB_MIN_HIT)}
    ps = {"A1": res["A1"]["p"], "A2": res["A2"]["p"]}
    rows = {}
    for h in ("B_short", "B_long"):
        a = an[h]
        tr = a["trades"]
        if not out["B"]["pass"]:
            rows[h] = {"verdict": "NOT EVALUABLE", "p": 1.0}
            ps[h] = 1.0
            continue
        r = evaluate(h, tr, None, a["net"], len(a["shifts"]), True, "")
        r["gross_obs"], r["gross_null_mean"], r["gross_null_p95"] = r["mean_gross"], float(a["gross"].mean()), F.p95(a["gross"])
        r["net_null_mean"] = float(a["net"].mean())
        rows[h] = r
        ps[h] = r["p"]
    ps["C"] = res["C"]["p"] if out["C"]["pass"] else 1.0
    adj = F.holm(ps)
    for h in ("B_short", "B_long"):
        r = rows[h]
        if r.get("verdict") == "NOT EVALUABLE":
            continue
        r["p_holm"] = adj[h]
        r["G1"] = bool(r["mean_net"] > 0 and adj[h] < F.ALPHA)
        r["verdict"] = "KILLED" if r["mean_net"] <= 0 else ("CONFIRMED" if (r["G1"] and r["G2"] and r["G3"] and r["G4"]) else "NOT CONFIRMED")
    out["verdicts"] = rows
    out["C_status"] = "NOT EVALUABLE (pooled M15 clock check or a per-year hit rate fails)" if not out["C"]["pass"] else res["C"]["verdict"]
    out["holm"] = adj
    return out


def render_amendment(am: dict) -> str:
    L = ["", "## AMENDMENT 1 -- clock gating for B and C (dated 2026-12-31, POST-RESULT, non-confirmatory; the frozen verdicts above stay the official ones)", "",
         "Rule: pooled hit rate and +-1 h gap over the whole span (Study 27 style, thresholds unchanged: hit >= 0.95, gap >= 0.20 each side) AND each year's hit rate >= 0.95; the per-year gap rule is dropped.  Decided AFTER the frozen run showed B NOT EVALUABLE; "
         "B's descriptive trade statistics had already been printed.  Every number below is labelled AMENDED, post-result, non-confirmatory.", "",
         "| Span | days | pooled hit | at -1 h | at +1 h | lowest yearly hit | passes |", "|---|---|---|---|---|---|---|"]
    for k, nm in (("B", "EURUSD H1 2014-2025"), ("C", "EURUSD M15 2022-2026")):
        r, p = am[k], am[k]["pooled"]
        L.append(f"| {nm} | {p['n']} | {p['hit']:.3f} | {p['hit_m1h']:.3f} | {p['hit_p1h']:.3f} | {r['years_min_hit']:.3f} | {'pass' if r['pass'] else 'FAIL'} |")
    L += ["", "| AMENDED, post-result, non-confirmatory | Trades | Gross | Net | p (raw) | p (Holm of 5) | G1 | G2 | G3 | G4 | AMENDED verdict |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    yn = lambda v: "pass" if v else "FAIL"  # noqa: E731
    for h, r in am["verdicts"].items():
        if r.get("verdict") == "NOT EVALUABLE":
            L.append(f"| {HYP_TITLE[h]} | | | | | | | | | | NOT EVALUABLE |")
            continue
        L.append(f"| {HYP_TITLE[h]} | {r['n']} | {fr(r['mean_gross'])} | {fr(r['mean_net'])} | {r['p']:.4f} | {r['p_holm']:.4f} | {yn(r['G1'])} | {yn(r['G2'])} | {yn(r['G3'])} | {yn(r['G4'])} | **{r['verdict']}** (AMENDED, post-result, non-confirmatory) |")
    L += [f"| {HYP_TITLE['C']} | | | | | | | | | | {am['C_status']} (AMENDED, post-result, non-confirmatory; the frozen run used 2022 only and was KILLED) |", "",
          "A1 and A2 are unchanged (their clock check is not part of the amendment).", "",
          "### B: gross and net mean against the circular time-shift null (the drift contribution)", "",
          "| AMENDED, post-result, non-confirmatory | shifts | observed gross | null gross: mean / 95th pct | observed net | null net: mean / 95th pct | halves net | net at 2x costs |", "|---|---|---|---|---|---|---|---|"]
    for h, r in am["verdicts"].items():
        if r.get("verdict") == "NOT EVALUABLE":
            continue
        L.append(f"| {h} | {r['n_shifts']} | {fr(r['gross_obs'])} | {fr(r['gross_null_mean'])} / {fr(r['gross_null_p95'])} | {fr(r['mean_net'])} | {fr(r['net_null_mean'])} / {fr(r['null_p95'])} | {fr(r['half1'])} / {fr(r['half2'])} | {fr(r['mean_net_2x'])} |")
    L += ["", "A null mean far from zero is the EURUSD drift over the sample (the same-length window at other hours earns it too); the rule's own excess is the observed value minus the null mean.", ""]
    return "\n".join(L)


def update_registry(res: dict) -> None:
    p = os.path.join(REPO, "results", "gate_registry.csv")
    raw = open(p, "rb").read().decode("utf-8")
    out = []
    for ln in raw.split("\r\n"):
        if ln.startswith('"Study 38') and "RESULT" not in ln:
            for h in F.HYPOTHESES:
                for g in F.GATES:
                    if f" {h} {g} (" in ln:
                        r = res[h]
                        if r["verdict"] == "NOT EVALUABLE":
                            msg = f"RESULT NOT EVALUABLE: {r['why']}"
                        else:
                            ok = {"G1": r["G1"], "G2": r["G2"], "G3": r["G3"], "G4": r["G4"]}[g]
                            det = {"G1": f"mean net {r['mean_net']:+.2f} pips, p {r['p']:.4f}, Holm {r['p_holm']:.4f}", "G2": f"mean net {r['mean_net']:+.2f} vs null p95 {r['null_p95']:+.2f}",
                                   "G3": f"halves {r['half1']:+.2f} / {r['half2']:+.2f}", "G4": f"mean net at 2x costs {r['mean_net_2x']:+.2f}"}[g]
                            msg = f"RESULT {'PASS' if ok else 'FAIL'}: {det}"
                        ln = ln[:-1] + f"; {msg}\""
                        break
        out.append(ln)
    open(p, "wb").write("\r\n".join(out).encode("utf-8"))


def render_summary(res: dict, am: dict) -> list:
    """STUDY CLOSED summary: every value is read from this run, the amendment run or results/study38/holdout_gates.json."""
    L = ["## Study closed -- summary", ""]
    L.append("**Official (frozen) verdicts:** " + "; ".join(f"{h} {res[h]['verdict']}" + (f" (net {fr(res[h]['mean_net'])} pips)" if res[h]['verdict'] != 'NOT EVALUABLE' else "") for h in F.HYPOTHESES) + ".")
    v = am["verdicts"]
    L.append("**Amendment 1 (post-result, non-confirmatory, NOT official):** " + "; ".join(f"{h} AMENDED {v[h]['verdict']}" + (f" (net {fr(v[h]['mean_net'])} pips)" if v[h].get('verdict') != 'NOT EVALUABLE' else "") for h in v) + f"; C {am['C_status'].split(' (')[0]}.")
    hp = os.path.join(OUT, "holdout_gates.json")
    if os.path.exists(hp):
        g = json.load(open(hp))["gates"]
        L.append("**Holdout (pre-registered after Amendment 1, EURUSD H1 2026-01-23 to 2026-09-23, `HOLDOUT_FINDINGS.md`):** " + "; ".join(f"{h} {g[h]['verdict']}" + (f" (net {fr(g[h]['mean_net'])} pips, {g[h]['n']} trades)" if g[h]['verdict'] != 'NOT EVALUABLE' else "") for h in g) + ".")
        if all(g[h]["verdict"] == "KILLED" for h in g) and v.get("B_short", {}).get("verdict") == "CONFIRMED":
            L.append("The amended B-short CONFIRMED is therefore SUPERSEDED by the holdout: it did not replicate out of sample.")
    else:
        L.append("Holdout: not yet run.")
    L += ["", "The frozen verdicts above are the study's official result.  No per-year or sub-period analysis of B is part of this study.", ""]
    return L


def render(res, trades, clk, f1, spread_a, report, am=None) -> str:
    L = ["# Study 38 -- published intraday flow effects (A1, A2, B-short, B-long, C): FINDINGS", "",
         "Generated by `src/study38_run.py` from the frozen block in `src/study38_flow.py` (gates commit pinned in `tests/test_study38_flow.py`).  No hand-entered numbers.  Units: PIPS per trade (0.0001; USDJPY 0.01).", ""]
    if am is not None:
        L += render_summary(res, am)
    L += ["## Verdicts", "", "| Hypothesis | Trades | Gross pips | Cost pips | **Net pips** | p (raw) | p (Holm) | G1 | G2 | G3 | G4 | Verdict |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for h in F.HYPOTHESES:
        r = res[h]
        if r["verdict"] == "NOT EVALUABLE":
            L.append(f"| {HYP_TITLE[h]} | {r['n']} | | | | | | | | | | **NOT EVALUABLE** ({r['why']}) |")
            continue
        yn = lambda v: "pass" if v else "FAIL"  # noqa: E731
        L.append(f"| {HYP_TITLE[h]} | {r['n']} | {fr(r['mean_gross'])} | {r['mean_cost']:.2f} | **{fr(r['mean_net'])}** | {r['p']:.4f} | {r['p_holm']:.4f} | {yn(r['G1'])} | {yn(r['G2'])} | {yn(r['G3'])} | {yn(r['G4'])} | **{r['verdict']}** |")
    L += ["", "## Gate details", "", "| Hypothesis | MDE (80% power, pips) | G2 null: median / p95 | shifts used | halves net (n) | net at 2x costs | win rate | stop exits | weeks |", "|---|---|---|---|---|---|---|---|---|"]
    for h in F.HYPOTHESES:
        r = res[h]
        if r["verdict"] == "NOT EVALUABLE":
            continue
        L.append(f"| {h} | {r['mde']:.2f} | {fr(r['null_median'])} / {fr(r['null_p95'])} | {r['n_shifts'] if r['n_shifts'] is not None else 'placebo ' + str(r['placebo_n']) + ' days'} | {fr(r['half1'])} ({r['n_half'][0]}) / {fr(r['half2'])} ({r['n_half'][1]}) | {fr(r['mean_net_2x'])} | {100 * r['win']:.1f}% | {r['stops']} | {r['weeks']} |")
    for h in ("A1", "A2"):
        r = res[h]
        if r.get("placebo_mean_net") is not None:
            L.append(f"\n{h} placebo (every other Tokyo business day, {r['placebo_n']} trades): gross {fr(r['placebo_mean_gross'])}, net {fr(r['placebo_mean_net'])} pips.")
    L += ["", "## Spread used for A1 / A2", "",
          f"- Study 13a USDJPY median (Bug #30 corrected): **{F.SPREAD_POINTS['USDJPY']:.2f} points**.  F1 dry-run SPREAD_SAMPLE mean over the samples inside 23:00-01:30 UTC: **{f1['mean']:.2f} points (n = {f1['n']})**.",
          f"- Primary cost spread = max of the two = **{spread_a:.2f} points**; STRESS = 2x of that spread and of the commission.  The samples used are in `results/study38/f1_spread_samples.csv`.",
          "- Commission: $4 per lot round trip converted to pips at each trade's entry price (USDJPY 0.6 pip at 150, EURUSD / GBPUSD 0.4 pip).", ""]
    L += ["## Clock checks (frozen thresholds)", "", "| Check | days | hit | hit at -1 h | hit at +1 h | result |", "|---|---|---|---|---|---|"]
    for ys, r in clk["B_years"].items():
        L.append(f"| EURUSD H1 {ys[0]}-{ys[-1]} | {r['n']} | {r['hit']:.3f} | {r['hit_m1h']:.3f} | {r['hit_p1h']:.3f} | {'pass' if r['pass'] else 'FAIL'} |")
    for ys, r in clk["C_years"].items():
        L.append(f"| EURUSD M15 {ys[0]}-{ys[-1]} | {r['n']} | {r['hit']:.3f} | {r['hit_m1h']:.3f} | {r['hit_p1h']:.3f} | {'pass' if r['pass'] else 'FAIL'} |")
    for k, name in (("JPY", "USDJPY M15 implied ECB, 2018-2026 pooled (need >= 0.90)"), ("M1", "EURUSD M1 (report only)")):
        if k in clk:
            r = clk[k]
            L.append(f"| {name} | {r['n']} | {r['hit']:.3f} | {r['hit_m1h']:.3f} | {r['hit_p1h']:.3f} | {'pass' if r['pass'] else 'FAIL'} |")
    L += ["", (f"B sample start by the clock rule: **none**: the years that fail are {[ys[0] for ys, r in clk['B_years'].items() if not r['pass']]} (see the table: the failure is the +-1 h gap rule, not the hit rate), so B-short and B-long are NOT EVALUABLE." if clk["B_start_year"] is None else f"B sample start by the clock rule: **{clk['B_start_year']}-01-01**.") + f"  C years used on M15: {clk['C_ok_years']}.", ""]
    L += ["## Report-only: exact-time and alternative-grid versions", "", "| Version | trades | gross pips | net pips |", "|---|---|---|---|"]
    for name, df in (("C on H1, 2019-2026 (leg 2 exit 17:00)", report["c_h1"]), ("B-long exact 20:45 (M15), 2022-2026", report["b_long_m15"]), ("B-long 21:00 (H1), the same days", report["b_long_h1_same_days"])):
        L.append(f"| {name} | {len(df)} | {fr(df['gross'].mean()) if len(df) else 'n/a'} | {fr(df['net'].mean()) if len(df) else 'n/a'} |")
    for name, df in report["m1"].items():
        L.append(f"| M1 {name}, 2026-09-24 to 2026-12-30 | {len(df)} | {fr(df['gross'].mean()) if len(df) else 'n/a'} | {fr(df['net'].mean()) if len(df) else 'n/a'} |")
    L += ["", "## Per leg, pair and year (DESCRIPTIVE ONLY, no gate; a NOT EVALUABLE hypothesis is listed here only because its trades were simulated; gross / net pips, n)", ""]
    for h in F.HYPOTHESES:
        t = trades[h]
        if not len(t) or h in ("B_short", "B_long"):          # no per-year or sub-period analysis of B (owner decision 2026-12-31)
            continue
        L += [f"**{h}**", "", "| group | n | gross | net |", "|---|---|---|---|"]
        for lab, g in list(t.groupby("leg")) + (list(t.groupby("pair")) if h == "C" else []) + [(str(y), x) for y, x in t.groupby(pd.to_datetime(t["date"]).dt.year)]:
            L.append(f"| {lab} | {len(g)} | {fr(g['gross'].mean())} | {fr(g['net'].mean())} |")
        L.append("")
    L += ["## Dropped trades and the rollover assertion", ""]
    for h in F.HYPOTHESES:
        L.append(f"- {h}: drops {res[h].get('drops', {})}; trades crossing server 00:00: {res[h].get('drops', {}).get('crosses_server_midnight', 0)} (asserted zero)")
    L += ["", "NOTES: " + " | ".join(f"{d}: {t}" for d, t in F.NOTES), ""]
    return "\n".join(L)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
