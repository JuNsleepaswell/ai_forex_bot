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
