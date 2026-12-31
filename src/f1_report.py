"""Trade table, exit-rule status, final evaluation and the monthly report for forward test F1.  Everything is derived from the two logs (no hand-entered numbers)."""
import csv
import json
import os

import numpy as np
import pandas as pd

import f1_rules as R
import f1_signals as SG

UNIT = {"S1": "R", "S2": "bp", "S3": "bp"}


def closed_trades(priv_records: list, sig_records: list | None = None) -> list:
    """Join FILL and CLOSED records of the private log by position ticket.  One dict per closed trade, in closing order."""
    fills = {r["payload"].get("position_id"): r["payload"] for r in priv_records if r["kind"] == "FILL"}
    out = []
    for r in priv_records:
        if r["kind"] != "CLOSED":
            continue
        c = r["payload"]
        f = fills.get(c["ticket"], {})
        st, pair = c["strategy"], c["symbol"]
        vol = c["volume"]
        ep = c["entry_price"] or f.get("price")
        rec = {"strategy": st, "pair": pair, "key": c["key"], "net_usd": c["net_usd"], "commission": c["commission"], "swap": c["swap"], "entry_price": ep, "exit_price": c["exit_price"],
               "volume": vol, "spread_at_entry": f.get("spread"), "sd": f.get("sd"), "late": c.get("late", False), "closed_ts": r["ts_utc"], "month": f.get("entry_month") or r["ts_utc"][:7],
               "block": f.get("block") or r["ts_utc"][:7]}
        rec["net_bp"] = SG.net_bp(pair, vol, ep, c["net_usd"]) if ep else None
        rec["net_r"] = SG.net_r(pair, c["net_usd"], vol, c["exit_price"], f["sd"]) if (st == "S1" and f.get("sd") and c["exit_price"]) else None
        rec["value"] = rec["net_r"] if st == "S1" else rec["net_bp"]
        out.append(rec)
    return out


def drawdown(vals: list) -> float:
    cum, peak, dd = 0.0, 0.0, 0.0
    for v in vals:
        cum += v
        peak = max(peak, cum)
        dd = max(dd, peak - cum)
    return dd


def dd_limit(strategy: str) -> float:
    return R.DD_STOP_FRAC / R.RISK_FRAC if strategy == "S1" else R.DD_STOP_FRAC * R.VIRTUAL_NOTIONAL_FRAC * 1e4


def exit_status(strategy: str, vals: list, start=None, now=None) -> dict:
    """First applicable stop among (a) drawdown, (b) net negative when the 50th trade closed, (c) time.  Returns {"active", "reason"}."""
    cum = 0.0
    for i, v in enumerate(vals, 1):
        cum += v
        if drawdown(vals[:i]) >= dd_limit(strategy):
            return {"active": False, "reason": f"drawdown {drawdown(vals[:i]):.2f} {UNIT[strategy]} >= {dd_limit(strategy):.0f}"}
        if i == R.NET_NEG_AFTER_TRADES and cum < 0:
            return {"active": False, "reason": f"net {cum:.2f} {UNIT[strategy]} < 0 after {i} trades"}
    if start is not None and now is not None and pd.Timestamp(now) >= pd.Timestamp(start) + pd.DateOffset(months=R.MAX_TEST_MONTHS):
        return {"active": False, "reason": f"{R.MAX_TEST_MONTHS} months elapsed"}
    return {"active": True, "reason": ""}


def boot(values, blocks, draws=R.BOOT_DRAWS, seed=R.BOOT_SEED) -> dict:
    """One-sided recentred block bootstrap p (share with mean* - mean >= mean) and SE, MDE = MDE_Z x SE."""
    v = np.asarray(values, float)
    if len(v) == 0:
        return {"n": 0, "mean": None, "p": None, "se": None, "mde": None}
    lab = pd.Series(blocks).astype(str).to_numpy()
    groups = [v[lab == b] for b in dict.fromkeys(lab)]
    k = len(groups)
    rng = np.random.default_rng(seed)
    means = np.empty(draws)
    for i in range(draws):
        pick = rng.integers(0, k, k)
        means[i] = np.concatenate([groups[j] for j in pick]).mean()
    m = float(v.mean())
    return {"n": int(len(v)), "mean": m, "p": float((means - m >= m).mean()), "se": float(means.std(ddof=1)) if draws > 1 else None, "mde": float(R.MDE_Z * means.std(ddof=1))}


def label(mean, holm_p) -> str:
    if mean is None:
        return "NO_TRADES"
    if mean <= 0:
        return "NEGATIVE"
    return "POSITIVE_SIGNIFICANT" if holm_p is not None and holm_p < R.ALPHA else "POSITIVE_NOT_DISTINGUISHABLE"


def evaluate(trades: list, stopped: dict | None = None) -> dict:
    """Per strategy results + Holm labels.  Block = calendar month of entry (S1, S2) or the FOMC event (S3)."""
    stopped = stopped or {}
    res = {}
    for st in ("S1", "S2", "S3"):
        t = [x for x in trades if x["strategy"] == st and x["value"] is not None]
        b = boot([x["value"] for x in t], [x["block"] for x in t])
        res[st] = {**b, "unit": UNIT[st], "stopped": stopped.get(st, ""), "wins": sum(1 for x in t if x["value"] > 0)}
    ps = sorted([(res[s]["p"] if res[s]["p"] is not None else 1.0, s) for s in res])
    holm, running = {}, 0.0
    for i, (p, s) in enumerate(ps):
        running = max(running, min(1.0, p * (len(ps) - i)))
        holm[s] = running
    for s in res:
        res[s]["holm_p"] = holm[s]
        res[s]["label"] = label(res[s]["mean"], holm[s])
    return res


def backtest_expectations(root: str = R.REPO) -> dict:
    out = {"S1": R.BACKTEST_S1, "S2": R.BACKTEST_S2, "S3": R.BACKTEST_S3}
    try:
        rows = list(csv.DictReader(open(os.path.join(root, "results", "study33", "holdout_tables.csv"), encoding="utf-8")))
        c3 = [r for r in rows if "C3" in (r.get("candidate") or "")][0]
        out["S1"] = f"Study 33 C3 holdout: mean net R {float(c3['mean_net_R']):+.4f} per trade, {c3['trades']} trades, win rate {c3['win_rate']}"
    except Exception:
        pass
    try:
        g = json.load(open(os.path.join(root, "results", "study37", "gates.json"), encoding="utf-8"))["sets"]["primary"]["G3"]
        out["S2"] = f"Study 37 primary: mean net {g['mean']:+.2f} bp per pair-trade, {g['n_trades']} observations"
    except Exception:
        pass
    return out


# ---------------------------------------------------------------------------------------------------------------------------- spread samples (dry run)
HOLIDAY_DATES = frozenset({"2026-12-24", "2026-12-25", "2026-12-31", "2027-01-01"})       # server dates of thin-liquidity samples (user decision 2026-12-24); excluded from the medians
SPREAD_HOURS = ("S1_EXIT_CHECK", "SPREAD_H00", "SPREAD_H01", "SPREAD_H02", "SPREAD_H03", "SPREAD_H04")      # the 6 hours that define a clean weekday
CANDIDATE_HOURS = ("SPREAD_H00M10", "SPREAD_H00M30")           # candidate entry times 00:10:20 and 00:30:20 (logging only, from 2026-12-31): tabled, but not part of the clean-weekday definition
TABLE_ROWS = ("S1_EXIT_CHECK", "SPREAD_H00", "SPREAD_H00M10", "SPREAD_H00M30", "SPREAD_H01", "SPREAD_H02", "SPREAD_H03", "SPREAD_H04")
SPREAD_LABEL_ALIAS = {"ENTRY_01_00": "SPREAD_H01"}          # the entry job's 01:00:20 sample is the same instant as SPREAD_H01
HOUR_LABEL = {"S1_EXIT_CHECK": "23:55", "SPREAD_H00": "00:00:20", "SPREAD_H00M10": "00:10:20 (candidate)", "SPREAD_H00M30": "00:30:20 (candidate)", "SPREAD_H01": "01:00:20 (current)", "SPREAD_H02": "02:00:20 (candidate)", "SPREAD_H03": "03:00:20", "SPREAD_H04": "04:00:20"}
DISAGREE_TOL = 0.5                                             # points: two spread sources disagree if both are present and differ by more than this


def sample_stats(p: dict):
    """The spread statistics (points) of one sample, or (None, why).  CORRECTION 2026-12-31: ask == bid is a REAL zero spread (raw-spread account, the cost is the commission) and counts as 0.
    INVALID is only: no ticks in the window / no spread at all, ask < bid, and (checked by the caller) MARKET_CLOSED.
    New samples (win_* fields): the 60 s window ending at the sample time: mean (the expected cost of a market order), median, 90th percentile, share of ticks with spread > 0, tick count, and the REPORT-ONLY median over
    the positive ticks.  Older samples only have the last tick's spread: it is treated as a window of ONE tick (mean = median = p90 = that spread), flagged legacy."""
    if "win_n" in p:
        if not p.get("win_n"):
            return None, "no_ticks"
        return {"mean": p["win_mean_all"], "median": p["win_median_all"], "p90": p["win_p90_all"], "share_pos": p["win_share_pos"], "ticks": p["win_n"], "pos_median": p.get("win_median_pos"), "legacy": False}, None
    v = p.get("spread_points")
    if v is None:
        return None, "no_spread"
    if v < 0:
        return None, "invalid"
    return {"mean": float(v), "median": float(v), "p90": float(v), "share_pos": 1.0 if v > 0 else 0.0, "ticks": 1, "pos_median": float(v) if v > 0 else None, "legacy": True}, None


def spread_medians(priv_records: list, one_r_points: dict | None = None, holidays=HOLIDAY_DATES) -> dict:
    """Per hour and pair, across the clean sample days: the average of the daily window mean, median and 90th percentile (points and % of 1R), the average share of ticks with spread > 0 and the tick count, and (report-only)
    the median over the positive ticks.  EXCLUDED automatically: HOLIDAY server dates, samples flagged market_closed, samples with no spread or no ticks, ask < bid.  One value per (date, hour, pair): the first valid of the
    duplicates (the entry job's ENTRY_01_00 is the same instant as SPREAD_H01), else the first.  clean_weekdays = non-holiday server weekdays with ALL 6 hours x 5 pairs present (an excluded sample counts as present but never
    enters a table); candidate_clean_weekdays = the same for the two candidate times (00:10:20, 00:30:20)."""
    seen, cells, excl = {}, {}, {"holiday": 0, "market_closed": 0, "no_spread": 0, "no_ticks": 0, "invalid": 0}
    for r in priv_records:
        if r["kind"] != "SPREAD_SAMPLE":
            continue
        p = r["payload"]
        label = SPREAD_LABEL_ALIAS.get(p["label"], p["label"])
        if label not in TABLE_ROWS:
            continue
        key = (p["server_time"][:10], label, p["symbol"])
        cur = seen.get(key)
        if cur is None or (sample_stats(cur)[0] is None and sample_stats(p)[0] is not None and not p.get("market_closed")):
            seen[key] = p
    for (date, label, sym), p in seen.items():
        st, why = sample_stats(p)
        if date in holidays:
            excl["holiday"] += 1
        elif p.get("market_closed"):
            excl["market_closed"] += 1
        elif st is None:
            excl[why] += 1
        else:
            cells.setdefault((label, sym), []).append(st)
    table = {}
    for (label, sym), v in cells.items():
        c = {k: float(np.mean([x[k] for x in v])) for k in ("mean", "median", "p90", "share_pos", "ticks")}
        pos = [x["pos_median"] for x in v if x["pos_median"] is not None]
        c.update({"pos_median": float(np.median(pos)) if pos else None, "n": len(v), "n_legacy": sum(1 for x in v if x["legacy"])})
        for k in ("mean", "median", "p90"):
            c["pct_" + k] = (100.0 * c[k] / one_r_points[sym]) if one_r_points and sym in one_r_points else None
        table[(label, sym)] = c
    days, cdays = {}, {}
    for (date, label, sym) in seen:
        if label in SPREAD_HOURS:
            days.setdefault(date, set()).add((label, sym))
        elif label in CANDIDATE_HOURS:
            cdays.setdefault(date, set()).add((label, sym))
    ok = lambda d: d not in holidays and pd.Timestamp(d).weekday() < 5
    clean = sorted(d for d, got in days.items() if ok(d) and len(got) == len(SPREAD_HOURS) * 5 and len({s for (_, s) in got}) == 5)
    cclean = sorted(d for d, got in cdays.items() if ok(d) and len(got) == len(CANDIDATE_HOURS) * 5 and len({s for (_, s) in got}) == 5)
    return {"table": table, "clean_weekdays": clean, "candidate_clean_weekdays": cclean, "excluded": excl}


def spread_sources(priv_records: list) -> dict:
    """How often the spread sources disagree (all non-market-closed samples).  A = last tick (ask - bid), B = broker symbol spread, C = window median over all ticks, D = window mean over all ticks.  A zero is a VALID value;
    a source is MISSING if None (or negative).  Two sources disagree if both are present and differ by more than DISAGREE_TOL points.  Samples taken before 2026-12-31 only have source A."""
    def val(x):
        return float(x) if x is not None and x >= 0 else None

    out = {"n_old": 0, "n_new": 0, "missing": {"A": 0, "B": 0, "C": 0, "D": 0}, "disagree": {"A-B": 0, "A-C": 0, "B-C": 0, "D-C": 0}, "no_ticks_in_window": 0}
    for r in priv_records:
        if r["kind"] != "SPREAD_SAMPLE" or r["payload"].get("market_closed"):
            continue
        p = r["payload"]
        if "win_n" not in p:
            out["n_old"] += 1
            continue
        out["n_new"] += 1
        s = {"A": val(p.get("spread_points")), "B": val(p.get("symbol_spread_points")), "C": val(p.get("win_median_all")), "D": val(p.get("win_mean_all"))}
        for k, v in s.items():
            out["missing"][k] += v is None
        out["no_ticks_in_window"] += not p.get("win_n")
        for pair in out["disagree"]:
            x, y = pair.split("-")
            out["disagree"][pair] += s[x] is not None and s[y] is not None and abs(s[x] - s[y]) > DISAGREE_TOL
    return out


def render_spread_sources(res: dict) -> str:
    n, d = res["n_new"], res["disagree"]
    lines = [f"Spread sources (non-closed samples): before 2026-12-31 {res['n_old']} samples with the last-tick spread only (treated as a one-tick window; 0 counts as 0); since then {n} samples with all sources."]
    if n:
        lines.append(f"  Missing of {n}: " + ", ".join(f"{k} {v}" for k, v in res["missing"].items()) + f"; samples with no tick in the window: {res['no_ticks_in_window']}.  (A last tick, B broker symbol spread, C window median, D window mean.)")
        lines.append(f"  Disagree (both present, differ by more than {DISAGREE_TOL} points) of {n}: " + ", ".join(f"{k} {v}" for k, v in d.items()) + ".")
    return "\n".join(lines)


def _stat_table(res: dict, title: str, cell, pairs, first_row: str = "") -> list:
    lines = ["", f"**{title}**", "", "| Hour (server) | " + " | ".join(pairs) + " |", "|---|" + "---|" * len(pairs)]
    if first_row:
        lines.append(first_row)
    for lab in TABLE_ROWS:
        cells = []
        for p in pairs:
            c = res["table"].get((lab, p))
            cells.append("n/a" if not c else cell(c))
        lines.append(f"| {HOUR_LABEL[lab]} | " + " | ".join(cells) + " |")
    return lines


def render_spread_table(res: dict, medians13a: dict, pairs=("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD"), sources: dict | None = None) -> str:
    def stat(k):
        return lambda c: f"{c[k]:.2f}" + (f" ({c['pct_' + k]:.3f}% 1R)" if c["pct_" + k] is not None else "") + f" n={c['n']}" + (f" (legacy {c['n_legacy']})" if c["n_legacy"] else "")
    row13a = "| Study 13a median | " + " | ".join(f"{medians13a.get(p, float('nan')):.2f}" for p in pairs) + " |"
    lines = ["Spread in points over the 60 s of ticks ending at each sample time, averaged over the clean days (n); a spread of 0 (ask == bid) is a real 0 on a raw-spread account; % of 1R in brackets."]
    lines += _stat_table(res, "MEAN spread (expected cost of a market order)", stat("mean"), pairs)
    lines += _stat_table(res, "MEDIAN spread", stat("median"), pairs, row13a)
    lines += _stat_table(res, "90th PERCENTILE spread", stat("p90"), pairs)
    lines += _stat_table(res, "Share of ticks with spread > 0 (and ticks per window)", lambda c: f"{100 * c['share_pos']:.0f}% of {c['ticks']:.0f} ticks", pairs)
    lines += _stat_table(res, "REPORT-ONLY: median over the ticks with spread > 0", lambda c: "none > 0" if c["pos_median"] is None else f"{c['pos_median']:.1f}", pairs)
    ex = res["excluded"]
    lines += ["", f"Clean weekdays (all 6 hours x 5 pairs, non-holiday): {len(res['clean_weekdays'])} ({', '.join(res['clean_weekdays']) or 'none'}).  "
                  f"Clean weekdays for the candidate times 00:10:20 / 00:30:20: {len(res['candidate_clean_weekdays'])} ({', '.join(res['candidate_clean_weekdays']) or 'none'}).  "
                  f"Excluded samples: holiday {ex['holiday']}, market closed {ex['market_closed']}, no spread {ex['no_spread']}, no ticks in the window {ex['no_ticks']}, ask < bid {ex['invalid']}."]
    if sources is not None:
        lines += ["", render_spread_sources(sources)]
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------------------------------- the frozen entry-time decision (NOTES, 2026-12-31)
DECISION_CANDIDATES = (("SPREAD_H00M10", "00:10:20"), ("SPREAD_H00M30", "00:30:20"), ("SPREAD_H01", "01:00:20"), ("SPREAD_H02", "02:00:20"))
DECISION_WINDOW = ("2027-01-04", "2027-01-08")
DECISION_MEDIAN_MULT, DECISION_P90_MULT, DECISION_MIN_CLEAN_DAYS, DECISION_TARGET_CLEAN_DAYS = 2.0, 4.0, 3, 5
DECISION_EPS = 1e-9                  # float tolerance only: "<= 2 x" and "<= 4 x" are inclusive


def decide_entry_time(priv_records: list, medians13a: dict, one_r_points: dict, window=DECISION_WINDOW, holidays=HOLIDAY_DATES, pairs=R.S1_PAIRS) -> dict:
    """The decision rule frozen in the NOTES of 2026-12-31 (report-only; it never edits a rule).  Data: 60 s window samples (win_n present) of the four candidates on the weekdays window[0]..window[1]; a clean day has all
    4 candidates x 5 pairs valid (not holiday, not market closed, win_n > 0).  Cell = the mean over the clean days of the daily window mean / median / p90 (points).  A candidate qualifies iff for every pair cell median <=
    2 x and cell p90 <= 4 x the pair's 13a median.  Decision = the earliest qualifying candidate; if none qualifies, the lowest sum over the pairs of cell mean / 1R (1R in points); ties go to the earlier candidate.
    Fewer than 3 clean days = NO_DECISION."""
    labels = [lab for lab, _ in DECISION_CANDIDATES]
    seen = {}
    for r in priv_records:
        if r["kind"] != "SPREAD_SAMPLE":
            continue
        p = r["payload"]
        lab = SPREAD_LABEL_ALIAS.get(p["label"], p["label"])
        d = p["server_time"][:10]
        if lab not in labels or not (window[0] <= d <= window[1]) or "win_n" not in p:
            continue
        st = None if (d in holidays or p.get("market_closed")) else sample_stats(p)[0]
        cur = seen.get((d, lab, p["symbol"]), "absent")
        if cur == "absent" or (cur is None and st is not None):
            seen[(d, lab, p["symbol"])] = st
    days = sorted({d for (d, _, _) in seen})
    clean = [d for d in days if pd.Timestamp(d).weekday() < 5 and all(seen.get((d, lab, s)) is not None for lab in labels for s in pairs)]
    out = {"window": window, "clean_days": clean, "n_clean": len(clean), "cells": {}, "qualifies": {}, "cost_r": {}, "decision": None, "status": "NO_DECISION", "reason": ""}
    if len(clean) < DECISION_MIN_CLEAN_DAYS:
        out["reason"] = f"{len(clean)} clean day(s) of the {DECISION_MIN_CLEAN_DAYS} needed (target {DECISION_TARGET_CLEAN_DAYS})"
        return out
    for lab in labels:
        ok, cost = True, 0.0
        for s in pairs:
            c = {k: float(np.mean([seen[(d, lab, s)][k] for d in clean])) for k in ("mean", "median", "p90")}
            c["pass"] = bool(c["median"] <= DECISION_MEDIAN_MULT * medians13a[s] + DECISION_EPS and c["p90"] <= DECISION_P90_MULT * medians13a[s] + DECISION_EPS)
            out["cells"][(lab, s)] = c
            ok &= c["pass"]
            cost += c["mean"] / one_r_points[s]
        out["qualifies"][lab], out["cost_r"][lab] = ok, cost
    q = [lab for lab in labels if out["qualifies"][lab]]
    if q:
        out["decision"], out["status"] = q[0], "EARLIEST_QUALIFYING"
    else:
        out["decision"], out["status"] = min(labels, key=lambda lab: (out["cost_r"][lab], labels.index(lab))), "LOWEST_COST_IN_R"
    out["reason"] = f"{len(clean)} clean day(s)" + ("" if len(clean) >= DECISION_TARGET_CLEAN_DAYS else f" (target {DECISION_TARGET_CLEAN_DAYS}: stated with the result)")
    return out


def render_decision(res: dict, medians13a: dict, pairs=R.S1_PAIRS) -> str:
    name = dict(DECISION_CANDIDATES)
    lines = ["", "**ENTRY-TIME DECISION (rule frozen in the NOTES of 2026-12-31; report-only, a change is Amendment 3 with the user's approval; window " + f"{res['window'][0]} .. {res['window'][1]})**", "",
             f"Clean days: {res['n_clean']} ({', '.join(res['clean_days']) or 'none'}); {res['reason']}."]
    if res["status"] == "NO_DECISION":
        return "\n".join(lines + ["Result: NO DECISION (fewer clean days than the rule needs); nothing changes."])
    lines += ["", "| Candidate (server) | " + " | ".join(f"{p} median / p90 (limit {DECISION_MEDIAN_MULT:g}x / {DECISION_P90_MULT:g}x of {medians13a[p]:.2f})" for p in pairs) + " | qualifies | sum of mean spread in R |", "|---|" + "---|" * (len(pairs) + 2)]
    for lab, hh in DECISION_CANDIDATES:
        cells = [f"{res['cells'][(lab, p)]['median']:.2f} / {res['cells'][(lab, p)]['p90']:.2f}" + ("" if res["cells"][(lab, p)]["pass"] else " X") for p in pairs]
        lines.append(f"| {hh} | " + " | ".join(cells) + f" | {'yes' if res['qualifies'][lab] else 'no'} | {res['cost_r'][lab]:.5f} |")
    lines += ["", f"Result: {name[res['decision']]} ({res['status']})" + ("; this is the current entry time, nothing changes." if res["decision"] == "SPREAD_H01" else "; this is NOT the current entry time 01:00:20: it would be Amendment 3, before START, on the user's approval.")]
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------------------------------- X shadow spread samples and dry-run / shadow trades
X_SAMPLE_LABELS = (("SPREAD_X_UTC2300", "USDJPY", "23:00 UTC"), ("SPREAD_X_UTC0055", "USDJPY", "00:55 UTC"), ("SPREAD_X_UTC0130", "USDJPY", "01:30 UTC"),
                   ("SPREAD_X_LON0700", "EURUSD", "07:00 London"), ("SPREAD_X_LON1300", "EURUSD", "13:00 London"), ("SPREAD_X_LON2045", "EURUSD", "20:45 London"))


def render_x_spreads(priv_records: list, medians13a: dict, holidays=HOLIDAY_DATES) -> str:
    """60 s window spreads at the X2 / X3 rule times (points; mean of the daily window mean / median / p90 over the valid days; market closed and holiday samples excluded)."""
    cells = {}
    for r in priv_records:
        if r["kind"] != "SPREAD_SAMPLE" or not r["payload"]["label"].startswith("SPREAD_X_"):
            continue
        p = r["payload"]
        st = None if (p["server_time"][:10] in holidays or p.get("market_closed")) else sample_stats(p)[0]
        if st is not None:
            cells.setdefault(p["label"], {})[p["server_time"][:10]] = st
    lines = ["", "**X2 / X3 rule times: 60 s window spread (points; mean over the days of the daily mean / median / p90; n days)**", "", "| Time | Pair | mean | median | p90 | n | Study 13a median |", "|---|---|---|---|---|---|---|"]
    for lab, pair, hh in X_SAMPLE_LABELS:
        v = list(cells.get(lab, {}).values())
        lines.append(f"| {hh} | {pair} | " + (" | ".join(f"{np.mean([x[k] for x in v]):.2f}" for k in ("mean", "median", "p90")) + f" | {len(v)} |" if v else "n/a | n/a | n/a | 0 |") + f" {medians13a.get(pair, float('nan')):.2f} |")
    return "\n".join(lines)


GROUP_UNIT = {"S1": ("net_r", "R"), "S1C": ("net_r", "R"), "S2": ("net_bp", "bp"), "S3": ("net_bp", "bp"), "X2": ("net_pips", "pips"), "X3": ("net_pips", "pips")}


def dry_section(priv_records: list, month: str) -> list:
    """REPORT-ONLY, MODELLED: the scored dry-run (order_check) and shadow trades of the month, from the DRYRUN_EXIT records (entry and exit at the logged bid/ask quotes, $4/lot commission, swap if held over a rollover).
    Not gated, not real fills, no verdict."""
    ex = [r["payload"] for r in priv_records if r["kind"] == "DRYRUN_EXIT" and str(r["payload"].get("exit_server", r["payload"].get("recorded_server", "")))[:7] == month]
    opened = {}
    import f1_dry as DRY
    for e in DRY.open_entries(priv_records):
        opened[e.get("group", e["strategy"])] = opened.get(e.get("group", e["strategy"]), 0) + 1
    lines = ["## Dry-run and shadow trades (MODELLED, report-only: order_check or shadow entries, exits at their rule time; not real fills)", ""]
    groups = sorted({x.get("group", x["strategy"]) for x in ex} | set(opened))
    if not groups:
        return lines + ["- none yet", ""]
    lines += ["| Group | unit | exits | void | late | wins | mean net | sum net | mean gross pts | mean commission pts | mean swap pts | mean spread at entry (pts) | mean spread at exit (pts) | still open |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for g in groups:
        t = [x for x in ex if x.get("group", x["strategy"]) == g]
        sc = [x for x in t if not x.get("void")]
        key, unit = GROUP_UNIT.get(g.split("-")[0], ("net_pips", "pips"))
        vals = [x[key] for x in sc if x.get(key) is not None]
        f = lambda k: (f"{np.mean([x[k] for x in sc if x.get(k) is not None]):.2f}" if any(x.get(k) is not None for x in sc) else "n/a")
        lines.append(f"| {g} | {unit} | {len(sc)} | {len(t) - len(sc)} | {sum(1 for x in sc if x.get('late'))} | {sum(1 for v in vals if v > 0)} | " + (f"{np.mean(vals):+.3f} | {sum(vals):+.3f}" if vals else "n/a | n/a") +
                     f" | {f('gross_points')} | {f('commission_points')} | {f('swap_points')} | {f('entry_win_mean_all')} | {f('exit_win_mean_all')} | {opened.get(g, 0)} |")
    return lines + [""]


def s1c_section(priv_records: list, sig_records: list, month: str) -> list:
    """REPORT-ONLY shadow variant S1C = the S1 signals whose direction has a POSITIVE broker swap at the entry check (SHADOW_SIGNAL, strategy S1C, tag SHADOW_S1C).  Never traded, not gated, no outcome scoring.
    It came from a post-hoc look at the backtest trades, so the backtest cannot judge it; only these forward records can, and only descriptively."""
    s1 = {r["payload"]["key"] for r in sig_records if r["payload"].get("strategy") == "S1" and r["kind"] in ("SIGNAL", "SHADOW_SIGNAL", "MISSED", "IGNORED_OPEN", "REJECTED_COST", "REJECTED_NO_TICK")
          and str(r["payload"].get("block", "")) == month}
    c = [r["payload"] for r in sig_records if r["kind"] == "SHADOW_SIGNAL" and r["payload"].get("tag") == "SHADOW_S1C" and str(r["payload"].get("block", "")) == month]
    lines = ["## S1C shadow variant (REPORT-ONLY: S1 signals with a positive broker swap in their direction; never traded)", "",
             f"- S1 signals this month: {len(s1)}; of them S1C (direction swap > 0 at the entry check): {len(c)}",
             "- it came from a post-hoc analysis of the backtest trades and cannot be judged on that data; no outcome scoring is implemented, so this is a count and a list, not a result"]
    lines += [f"- {p['pair']} {'long' if p['direction'] > 0 else 'short'} (signal bar {str(p['signal_bar'])[:10]}): swap long {p.get('swap_long')}, swap short {p.get('swap_short')}, mode {p.get('swap_mode')}" for p in c]
    sw = {}
    for r in priv_records:
        if r["kind"] == "SWAP_SAMPLE" and r["payload"]["server_time"].startswith(month):
            sw.setdefault(r["payload"]["symbol"], []).append(r["payload"])
    lines += ["", f"Broker swap at the S1 entry checks this month (median over {max((len(v) for v in sw.values()), default=0)} checks; units of the broker's swap mode):"] if sw else ["", "Broker swap at the S1 entry checks: no samples this month."]
    for sym, v in sorted(sw.items()):
        lo, sh = [x["swap_long"] for x in v if x.get("swap_long") is not None], [x["swap_short"] for x in v if x.get("swap_short") is not None]
        lines.append(f"- {sym}: swap long {np.median(lo):+.2f}, swap short {np.median(sh):+.2f}" if lo and sh else f"- {sym}: no swap fields reported")
    return lines + [""]


def monthly_report(priv_records: list, sig_records: list, month: str, now=None, faults=None) -> str:
    trades = closed_trades(priv_records, sig_records)
    bt = backtest_expectations()
    stops = {r["payload"]["strategy"]: r["payload"]["reason"] for r in sig_records if r["kind"] == "STOP"}
    ev = evaluate(trades, stops)
    lines = [f"# Forward test F1 monthly report: {month}", "", f"Generated from the logs only. Signal log lines: {len(sig_records)}; private log lines: {len(priv_records)}.", ""]
    miss = {st: sum(1 for r in sig_records if r["kind"] == "MISSED" and r["payload"].get("strategy") == st) for st in UNIT}
    runs = [x["payload"]["result"] for x in sig_records if x["kind"] == "RUN"]
    lines += [f"Job runs: {len(runs)} (" + ", ".join(f"{k} {runs.count(k)}" for k in ("ACTED", "NOT_YET", "MISSED", "STALLED", "STOPPED")) + ")", ""]
    stalled = [r for r in sig_records if r["kind"] == "STALLED"]
    lines += [f"Stalled runs (MT5 connect timeout; each counts as a missed run): {len(stalled)}" + ("".join(f"; {r['payload'].get('job')} at {r['payload'].get('time_utc')}" for r in stalled)), ""]
    deferred = [r for r in priv_records if r["kind"] == "CLOSE_DEFERRED"]
    lines += [f"Deferred closes (market closed or no fresh tick; closed at the next run with a fresh tick, flagged LATE_EXIT): {len(deferred)}" + "".join(f"; {r['payload'].get('symbol')} {r['payload'].get('reason')}" for r in deferred), ""]
    faults = faults or []
    lines += [f"Log faults (hash-chain check at job start; a faulted job sends no orders and does nothing else): {len(faults)}"]
    lines += [f"- {f.get('time_utc')}: job {f.get('job')}, log {f.get('log')}, first bad line {f.get('first_bad_line')} ({f.get('problem')})" for f in faults] + [""]
    for st in ("S1", "S2", "S3"):
        t = [x for x in trades if x["strategy"] == st]
        tm = [x for x in t if x["closed_ts"].startswith(month)]
        vals = [x["value"] for x in t if x["value"] is not None]
        wins = [v for v in vals if v > 0]
        loss = [v for v in vals if v <= 0]
        status = exit_status(st, vals)
        e = ev[st]
        lines += [f"## {st} ({UNIT[st]})", "",
                  f"- trades closed (all / this month): {len(t)} / {len(tm)}; missed jobs: {miss[st]}",
                  f"- win rate: {len(wins) / len(vals):.1%}" if vals else "- win rate: n/a",
                  f"- avg win / avg loss: {np.mean(wins):+.3f} / {np.mean(loss):+.3f} {UNIT[st]}" if wins and loss else "- avg win / avg loss: n/a",
                  f"- net {UNIT[st]} (sum / mean): {sum(vals):+.3f} / {np.mean(vals):+.3f}" if vals else "- net: n/a",
                  f"- costs paid (USD): commission {sum(x['commission'] or 0 for x in t):+.2f}, swap {sum(x['swap'] or 0 for x in t):+.2f}",
                  f"- max drawdown: {drawdown(vals):.2f} {UNIT[st]} (stop at {dd_limit(st):.0f})",
                  f"- exit-rule status: {'ACTIVE' if status['active'] and not e['stopped'] else 'STOPPED: ' + (e['stopped'] or status['reason'])}",
                  f"- bootstrap p {e['p']:.4f}, Holm p {e['holm_p']:.4f}, MDE {e['mde']:.3f}, label {e['label']}" if e["p"] is not None else "- bootstrap: no trades",
                  f"- backtest expectation: {bt[st]}", ""]
    lines += s1c_section(priv_records, sig_records, month)
    lines += dry_section(priv_records, month)
    return "\n".join(lines)
