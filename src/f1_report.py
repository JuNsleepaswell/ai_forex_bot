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
HOUR_LABEL = {"S1_EXIT_CHECK": "23:55", "SPREAD_H00": "00:00:20", "SPREAD_H00M10": "00:10:20 (candidate)", "SPREAD_H00M30": "00:30:20 (candidate)", "SPREAD_H01": "01:00:20", "SPREAD_H02": "02:00:20", "SPREAD_H03": "03:00:20", "SPREAD_H04": "04:00:20"}
DISAGREE_TOL = 0.5                                             # points: two spread sources disagree if one is INVALID (0 / missing) and the other not, or both are valid and differ by more than this


def sample_value(p: dict):
    """The spread (points) of one sample and why it has none.  From 2026-12-31 the measure is win_median_valid: the median over the VALID ticks (ask > bid) of the 60 seconds ending at the sample time.
    Older samples only have the last-tick spread_points.  A spread of 0 (ask == bid) is INVALID in both formats."""
    if "win_median_valid" in p:
        v = p.get("win_median_valid")
    else:
        v = p.get("spread_points")
        if v is None:
            return None, "no_spread"
    return (float(v), None) if v is not None and v > 0 else (None, "invalid")


def spread_medians(priv_records: list, one_r_points: dict | None = None, holidays=HOLIDAY_DATES) -> dict:
    """Median spread (points) per hour and pair from SPREAD_SAMPLE records.  EXCLUDED automatically: HOLIDAY server dates, samples flagged market_closed, samples with no spread, INVALID samples (spread 0 / ask == bid,
    or no valid tick in the 60-second window).  One value per (date, hour, pair): the first VALID of the duplicates (the entry job's ENTRY_01_00 is the same instant as SPREAD_H01), else the first.
    clean_weekdays = non-holiday server weekdays with ALL 6 hours x 5 pairs present (a closed-market or invalid sample counts as present but never enters a median)."""
    seen, cells, excl = {}, {}, {"holiday": 0, "market_closed": 0, "no_spread": 0, "invalid": 0}
    for r in priv_records:
        if r["kind"] != "SPREAD_SAMPLE":
            continue
        p = r["payload"]
        label = SPREAD_LABEL_ALIAS.get(p["label"], p["label"])
        if label not in TABLE_ROWS:
            continue
        key = (p["server_time"][:10], label, p["symbol"])
        cur = seen.get(key)
        if cur is None or (sample_value(cur)[0] is None and sample_value(p)[0] is not None and not p.get("market_closed")):
            seen[key] = p
    for (date, label, sym), p in seen.items():
        v, why = sample_value(p)
        if date in holidays:
            excl["holiday"] += 1
        elif p.get("market_closed"):
            excl["market_closed"] += 1
        elif v is None:
            excl[why] += 1
        else:
            cells.setdefault((label, sym), []).append(v)
    table = {}
    for (label, sym), v in cells.items():
        m = float(np.median(v))
        table[(label, sym)] = {"median": m, "n": len(v), "pct_1r": (100.0 * m / one_r_points[sym]) if one_r_points and sym in one_r_points else None}
    days = {}
    for (date, label, sym) in seen:
        if label in SPREAD_HOURS:
            days.setdefault(date, set()).add((label, sym))
    clean = sorted(d for d, got in days.items() if d not in holidays and pd.Timestamp(d).weekday() < 5 and len(got) == len(SPREAD_HOURS) * 5 and len({s for (_, s) in got}) == 5)
    return {"table": table, "clean_weekdays": clean, "excluded": excl}


def spread_sources(priv_records: list) -> dict:
    """How often the spread sources disagree (all non-market-closed samples).  Sources: A = last tick (ask - bid), B = broker symbol spread, C = median of the VALID ticks in the 60 s window, D = median of ALL ticks in
    the window (zeros included).  A value of 0 or None is INVALID.  Samples taken before 2026-12-31 only have source A."""
    def val(x):
        return float(x) if x is not None and x > 0 else None

    def differ(a, b):
        return (a is None) != (b is None) or (a is not None and b is not None and abs(a - b) > DISAGREE_TOL)
    out = {"n_old": 0, "old_invalid": 0, "n_new": 0, "invalid": {"A": 0, "B": 0, "C": 0, "D": 0}, "disagree": {"A-B": 0, "A-C": 0, "B-C": 0, "D-C": 0}, "no_ticks_in_window": 0}
    for r in priv_records:
        if r["kind"] != "SPREAD_SAMPLE" or r["payload"].get("market_closed"):
            continue
        p = r["payload"]
        a = val(p.get("spread_points"))
        if "win_median_valid" not in p:
            out["n_old"] += 1
            out["old_invalid"] += a is None
            continue
        out["n_new"] += 1
        s = {"A": a, "B": val(p.get("symbol_spread_points")), "C": val(p.get("win_median_valid")), "D": val(p.get("win_median_all"))}
        for k, v in s.items():
            out["invalid"][k] += v is None
        out["no_ticks_in_window"] += not p.get("win_n")
        for pair in out["disagree"]:
            x, y = pair.split("-")
            out["disagree"][pair] += differ(s[x], s[y])
    return out


def render_spread_sources(res: dict) -> str:
    n, d = res["n_new"], res["disagree"]
    lines = [f"Spread sources (non-closed samples): before 2026-12-31 {res['n_old']} samples with the last-tick spread only ({res['old_invalid']} of them 0 = INVALID); since then {n} samples with all sources."]
    if n:
        iv = res["invalid"]
        lines.append(f"  INVALID (0 or none) of {n}: A last tick {iv['A']}, B broker symbol spread {iv['B']}, C valid-tick median of the 60 s window {iv['C']}, D all-tick median of the window {iv['D']}; samples with no tick in the window: {res['no_ticks_in_window']}.")
        lines.append(f"  Disagree (one invalid and the other not, or differ by more than {DISAGREE_TOL} points) of {n}: " + ", ".join(f"{k} {v}" for k, v in d.items()) + ".")
    return "\n".join(lines)


def render_spread_table(res: dict, medians13a: dict, pairs=("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD"), sources: dict | None = None) -> str:
    lines = ["| Hour (server) | " + " | ".join(pairs) + " |", "|---|" + "---|" * len(pairs), "| Study 13a median | " + " | ".join(f"{medians13a.get(p, float('nan')):.2f}" for p in pairs) + " |"]
    for lab in TABLE_ROWS:
        cells = []
        for p in pairs:
            c = res["table"].get((lab, p))
            cells.append("n/a" if not c else f"{c['median']:.1f}" + (f" ({c['pct_1r']:.2f}% 1R)" if c["pct_1r"] is not None else "") + f" n={c['n']}")
        lines.append(f"| {HOUR_LABEL[lab]} | " + " | ".join(cells) + " |")
    ex = res["excluded"]
    lines += ["", f"Clean weekdays (all 6 hours x 5 pairs, non-holiday): {len(res['clean_weekdays'])} ({', '.join(res['clean_weekdays']) or 'none'}).  Excluded samples: holiday {ex['holiday']}, market closed {ex['market_closed']}, no spread {ex['no_spread']}, invalid (spread 0) {ex['invalid']}."]
    if sources is not None:
        lines += ["", render_spread_sources(sources)]
    return "\n".join(lines)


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
    return "\n".join(lines)
