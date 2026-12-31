#!/usr/bin/env python3
"""
s1_bias_audit.py -- REPORT-ONLY audit of two possible biases in the Study 33 C3 (F1 S1) backtest.  Study 33's results, F1 and forward-f1 are NOT changed; the frozen Study 33 code is called unchanged.

A. SAME-BAR SL + TP AMBIGUITY.  Study 27's `sim` (used by Study 33) checks the stop first when one D1 bar touches both the stop and the target, so such a trade is booked as a loss.  The H1 bars of that exit day
   (Bug #31 clock correction applied through bug31_clock.correct_clock) show which level was really reached first.  Only stop exits can be affected (a target exit means the stop was not touched).  Exit day,
   days held and every later entry stay the same, so a flip changes only the exit price: a target fill (the better of the target and the H1 bar's open), net = gross - cost + financing, R = net / stop distance.
B. BUG #31 D1 BOUNDARIES.  Before 2014-11-24 the H1 / D1 labels sit one hour early; the corrected D1 bars are rebuilt from the corrected H1 (bug31_clock.rebuild_d1).

DATA LIMIT (found 2026-12-31): the local H1 files (data/study17_demo/*_H1.csv) start on 2018-01-02, so on this machine
  * part A can be MEASURED only for exit days from 2018-01-02 (all HOLDOUT trades, the 2018-2019 part of DEV); earlier trades are reported as unresolved, with a lower bound (nothing flips), an upper bound (every
    ambiguous trade flips to a full target) and an ESTIMATE that applies the measured flip rate to them;
  * part B cannot be recomputed (no pre-2018 H1 to rebuild the corrected D1 from).  As a PROXY for its size, the same S1 rules are run on 2018+ D1 bars rebuilt from H1 with the correct day boundary against D1 bars
    whose boundary is moved by one hour (the size of the Bug #31 offset).  This measures sensitivity to a one-hour boundary shift, it is NOT the Bug #31 correction.
  With pre-2018 H1 files in a directory, `--h1-dir DIR` redoes A and B for real on the whole sample.

  python src/s1_bias_audit.py                 # A (2018+ measured, earlier bounded) + B proxy
  python src/s1_bias_audit.py --h1-dir DIR    # A and B on H1 files that start in 2010 (corrected clock, rebuilt D1)
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")
sys.path.insert(0, SRC)
import bug31_clock as bc  # noqa: E402
import study33_data as sd  # noqa: E402
import study33_swing_search as s33  # noqa: E402

OUT = os.path.join(REPO, "results", "s1_bias_audit")
PRIVATE = os.path.join(REPO, "results", "inspection")            # per-trade files carry prices: local only (git-ignored)
PAIRS = sd.FX_PAIRS
PROXY_WINDOW = ("2018-06-01", "2026-12-14")                      # 2018+ H1 exist; 5 months of warm-up for 12 weekly returns and ATR14


# ------------------------------------------------------------------------------------------------------------------------------ data
def load_h1(pair: str, directory: str | None = None, correct: bool = True) -> pd.DataFrame:
    p = os.path.join(directory or sd.data_dir(), f"{pair}_H1.csv")
    df = pd.read_csv(p, parse_dates=["time"]).drop_duplicates("time").sort_values("time").set_index("time")[["Open", "High", "Low", "Close"]].astype(float).iloc[:-1]
    return bc.correct_clock(df, pair, "H1") if correct else df


def d1_from_h1(h1: pd.DataFrame, shift_hours: int = 0) -> pd.DataFrame:
    """D1 bars from H1 labels.  shift_hours = 1 moves the day boundary one hour (label - 1 h decides the day), the size of the Bug #31 offset; weekend groups and the partial first / last day are dropped."""
    key = (h1.index - pd.Timedelta(hours=shift_hours)).normalize()
    g = h1.groupby(key)
    d = pd.DataFrame({"Open": g["Open"].first(), "High": g["High"].max(), "Low": g["Low"].min(), "Close": g["Close"].last()})
    d = d[d.index.dayofweek < 5].iloc[1:-1]
    d.index.name = "time"
    return d


# ------------------------------------------------------------------------------------------------------------------------------ part A
def classify_day(h1_day: pd.DataFrame, d: int, stop: float, target: float):
    """Which level did the H1 bars of the exit day reach first?  Returns (class, index of the bar, bar open): 'tp_first' | 'sl_first' | 'same_h1_bar' (both inside the first bar that touches either: stays a loss, as
    the frozen rule books it) | 'no_touch' (the H1 bars do not show either level: incomplete data) | 'no_h1' (no H1 bars that day)."""
    if len(h1_day) == 0:
        return "no_h1", None, None
    H, L, O = h1_day["High"].to_numpy(), h1_day["Low"].to_numpy(), h1_day["Open"].to_numpy()
    hs = (L <= stop) if d > 0 else (H >= stop)
    ht = (H >= target) if d > 0 else (L <= target)
    hit = np.flatnonzero(hs | ht)
    if len(hit) == 0:
        return "no_touch", None, None
    i = int(hit[0])
    if hs[i] and ht[i]:
        return "same_h1_bar", i, float(O[i])
    return ("sl_first" if hs[i] else "tp_first"), i, float(O[i])


def flip_fill(d: int, target: float, bar_open: float) -> float:
    """Target fill as in the frozen sim: the better of the target and the bar's open."""
    return max(target, bar_open) if d > 0 else min(target, bar_open)


def both_touched(P, tr) -> np.ndarray:
    """Stop exits whose exit D1 bar also reached the target (the only trades the stop-first rule can have misbooked)."""
    out = np.zeros(len(tr), bool)
    for n, r in enumerate(tr.itertuples()):
        if r.reason != "stop":
            continue
        tp = r.entry + r.d * s33.TP_R_MULT * r.sd
        out[n] = (P[r.ticker].H[r.xb] >= tp) if r.d > 0 else (P[r.ticker].L[r.xb] <= tp)
    return out


def audit_a(window: str, frames: dict, h1: dict, ctx) -> tuple:
    preps = {t: s33.prep(frames[t]) for t in PAIRS}
    tr, _ = s33.pooled_trades("C3", PAIRS, preps, window, ctx)
    tr = tr.sort_values(["entry_date", "ticker"]).reset_index(drop=True)
    tr["both"] = both_touched(preps, tr)
    tr["fav_sd"] = [((preps[r.ticker].H[r.xb] - r.entry) if r.d > 0 else (r.entry - preps[r.ticker].L[r.xb])) / r.sd if r.reason == "stop" else np.nan for r in tr.itertuples()]
    cls, newR = [], tr["R"].to_numpy().copy()
    for n, r in enumerate(tr.itertuples()):
        if not r.both:
            cls.append("")
            continue
        day = pd.Timestamp(r.exit_date)
        hd = h1[r.ticker].loc[day: day + pd.Timedelta(hours=23, minutes=59)]
        tp = r.entry + r.d * s33.TP_R_MULT * r.sd
        stop = r.entry - r.d * r.sd
        c, i, o = classify_day(hd, r.d, stop, tp)
        cls.append(c)
        if c == "tp_first":
            newR[n] = (r.d * (flip_fill(r.d, tp, o) - r.entry) - r.sc + r.fin) / r.sd
    tr["h1_class"], tr["R_corrected"] = cls, newR
    return tr, preps


def summarise_a(tr: pd.DataFrame) -> dict:
    n, b = len(tr), tr[tr["both"]]
    c = b["h1_class"].value_counts().to_dict()
    flips = int(c.get("tp_first", 0))
    resolved = int(sum(c.get(k, 0) for k in ("tp_first", "sl_first", "same_h1_bar", "no_touch")))
    unres = int(len(b) - resolved)
    # R of a trade that flips to a full target (used for the unresolved bounds / estimate): (2 sd - cost + financing) / sd
    full = ((s33.TP_R_MULT * b["sd"] - b["sc"] + b["fin"]) / b["sd"]).to_numpy()
    unres_mask = (b["h1_class"] == "no_h1").to_numpy()
    same_mask = (b["h1_class"] == "same_h1_bar").to_numpy()
    delta_full = full - b["R"].to_numpy()
    rate = flips / resolved if resolved else float("nan")
    mean_pub, mean_meas = float(tr["R"].mean()), float(tr["R_corrected"].mean())
    upper = mean_meas + (delta_full[unres_mask].sum() + delta_full[same_mask].sum()) / n
    est = mean_meas + (rate * delta_full[unres_mask].sum() / n if resolved else 0.0)
    pub_win = float((tr["R"] > 0).mean())
    cor_win = float((tr["R_corrected"] > 0).mean())
    fav = tr["fav_sd"].dropna()
    return {"stop_exits": int(len(fav)), "max_fav_sd": float(fav.max()) if len(fav) else float("nan"), "n_fav_ge_1_5": int((fav >= 1.5).sum()), "trades": n, "both_touched": int(len(b)), "resolved": resolved, "tp_first": flips, "sl_first": int(c.get("sl_first", 0)), "same_h1_bar": int(c.get("same_h1_bar", 0)),
            "no_touch": int(c.get("no_touch", 0)), "unresolved_no_h1": unres, "flip_rate_resolved": rate, "mean_R_published": mean_pub, "mean_R_measured": mean_meas, "mean_R_lower": mean_meas,
            "mean_R_estimate": est, "mean_R_upper": upper, "win_published": pub_win, "win_measured": cor_win}


# ------------------------------------------------------------------------------------------------------------------------------ part B (proxy)
def proxy_b(h1: dict, ctx) -> list:
    """Same S1 rules on D1 rebuilt from 2018+ H1 with the right boundary vs the boundary moved by one hour."""
    s33.WINDOWS["PROXY"] = PROXY_WINDOW                         # in this process only: the Study 33 module on disk is not changed
    rows = {}
    for name, sh in (("true boundary", 0), ("boundary +1 h", 1)):
        frames = {t: d1_from_h1(h1[t], sh) for t in PAIRS}
        preps = {t: s33.prep(frames[t]) for t in PAIRS}
        tr, _ = s33.pooled_trades("C3", PAIRS, preps, "PROXY", ctx)
        rows[name] = tr
    out = []
    for lab, a, b in (("2018-06 .. 2019-12 (DEV-like)", "2018-06-01", "2019-12-31"), ("2020-01 .. 2026-12 (HOLDOUT-like)", "2020-01-01", "2026-12-31"), ("whole proxy window", "2018-06-01", "2026-12-31")):
        v = {}
        for name, tr in rows.items():
            s = tr[(tr["entry_date"] >= a) & (tr["entry_date"] <= b)]
            v[name] = {"n": len(s), "mean_R": float(s["R"].mean()) if len(s) else float("nan"), "win": float((s["R"] > 0).mean()) if len(s) else float("nan")}
        t0, t1 = rows["true boundary"], rows["boundary +1 h"]
        k0 = set(zip(t0[(t0["entry_date"] >= a) & (t0["entry_date"] <= b)]["ticker"], t0[(t0["entry_date"] >= a) & (t0["entry_date"] <= b)]["entry_date"], t0[(t0["entry_date"] >= a) & (t0["entry_date"] <= b)]["d"]))
        k1 = set(zip(t1[(t1["entry_date"] >= a) & (t1["entry_date"] <= b)]["ticker"], t1[(t1["entry_date"] >= a) & (t1["entry_date"] <= b)]["entry_date"], t1[(t1["entry_date"] >= a) & (t1["entry_date"] <= b)]["d"]))
        out.append({"label": lab, **{f"{k}": x for k, x in v.items()}, "same_entries": len(k0 & k1), "entries_true": len(k0), "entries_shifted": len(k1)})
    return out


# ------------------------------------------------------------------------------------------------------------------------------ report
def pct(x):
    return "n/a" if x != x else f"{100 * x:.1f}%"


def fr(x, nd=4):
    return "n/a" if x != x else f"{x:+.{nd}f}"


def render(res: dict, proxy: list | None, h1_first: str, real: bool) -> str:
    L = ["# S1 (Study 33 C3) backtest bias audit -- REPORT ONLY", "",
         "Generated by `src/s1_bias_audit.py`; no hand-entered numbers.  Study 33's published results, F1 and forward-f1 are unchanged: the frozen Study 33 code is called as it is (the published numbers are reproduced first) and the corrections are applied on top, separately and combined.", "",
         f"H1 data used: first H1 bar {h1_first}" + ("" if real else " -- **the local H1 files start in 2018, so part A is measured only from then and part B cannot be recomputed (see the limits below)**") + ".", ""]
    for w in ("DEV", "HOLDOUT"):
        s = res[w]
        L += [f"## {w}: part A, same-bar SL + TP ambiguity", "", "| item | value |", "|---|---|",
              f"| S1 trades | {s['trades']} |", f"| stop exits | {s['stop_exits']} |",
              f"| best move toward the target on a stop-exit bar (in stop distances; the target is {s33.TP_R_MULT:g}) | max {s['max_fav_sd']:.2f}; {s['n_fav_ge_1_5']} bars reach 1.5 or more |", f"| exit-day D1 bar touched BOTH the stop and the target (booked as stop losses) | {s['both_touched']} |",
              f"| of them resolvable with H1 bars | {s['resolved']} |", f"| &nbsp;&nbsp;target reached first -> flips loss to win | {s['tp_first']} |",
              f"| &nbsp;&nbsp;stop reached first (loss confirmed) | {s['sl_first']} |", f"| &nbsp;&nbsp;both inside the same H1 bar (stays a loss) | {s['same_h1_bar']} |",
              f"| &nbsp;&nbsp;H1 shows neither level (incomplete data) | {s['no_touch']} |", f"| NOT resolvable (no H1 data for the exit day) | {s['unresolved_no_h1']} |",
              f"| measured flip rate among the resolved | {pct(s['flip_rate_resolved'])} |", "",
              "| mean net R | Published | A measured (flips applied where H1 exists) | A estimate (+ measured flip rate on the unresolved) | A upper bound (every unresolved / same-H1-bar trade flips) |", "|---|---|---|---|---|",
              f"| {w} | {fr(s['mean_R_published'])} | {fr(s['mean_R_measured'])} | {fr(s['mean_R_estimate'])} | {fr(s['mean_R_upper'])} |",
              f"| win rate | {pct(s['win_published'])} | {pct(s['win_measured'])} | | |", ""]
    if proxy:
        L += ["## Part B proxy: sensitivity of S1 to a ONE-HOUR D1 boundary shift (NOT the Bug #31 correction)", "",
              "D1 bars rebuilt from the 2018+ H1 with the true boundary vs the boundary moved by one hour, the same frozen S1 rules and costs, entries from 2018-06-01.  This measures how much S1 moves when the day boundary is "
              "one hour out; it says nothing about the pre-2015 prices themselves.", "",
              "| sub-window | trades true / shifted | same entries | mean net R true | mean net R shifted | difference | win rate true / shifted |", "|---|---|---|---|---|---|---|"]
        for p in proxy:
            a, b = p["true boundary"], p["boundary +1 h"]
            L.append(f"| {p['label']} | {a['n']} / {b['n']} | {p['same_entries']} | {fr(a['mean_R'])} | {fr(b['mean_R'])} | {fr(b['mean_R'] - a['mean_R'])} | {pct(a['win'])} / {pct(b['win'])} |")
        L.append("")
    if real:
        L += ["## Part B: Bug #31 clock-corrected D1 (before 2014-11-24 rebuilt from the corrected H1 with bug31_clock.rebuild_d1; the published D1 after, which the control shows is identical there), the same frozen S1 rules and costs", "",
              "Control, published D1 file vs H1 aggregation of the RAW H1 (close / high / low within 1e-6):", "", "| pair | days compared | match, all | match, before 2014-11-24 | match, after |", "|---|---|---|---|---|"]
        L += [f"| {t} | {c['days']} | {pct(c['match'])} | {pct(c['match_pre'])} | {pct(c['match_post'])} |" for t, c in res["control"].items()]
        L += ["", "| window | trades published / corrected | same (pair, entry day, direction) | mean net R published | mean net R corrected D1 | win rate published / corrected |", "|---|---|---|---|---|---|"]
        for w in ("DEV", "HOLDOUT"):
            b, s = res["B_" + w], res[w]
            L.append(f"| {w} | {b['n_pub']} / {b['n']} | {b['same_entries']} | {fr(s['mean_R_published'])} | {fr(b['mean_R_B'])} | {pct(s['win_published'])} / {pct(b['win_B'])} |")
        L.append("")
    L += ["## Bug #30 style summary (mean net R per window; published vs each correction)", "", "| Window | Published | Same-bar fix (A) | D1 boundary / Bug #31 (B) | Combined (A + B) |", "|---|---|---|---|---|"]
    for w in ("DEV", "HOLDOUT"):
        s = res[w]
        a = f"{fr(s['mean_R_measured'])} measured; est. {fr(s['mean_R_estimate'])}; bounds {fr(s['mean_R_lower'])} .. {fr(s['mean_R_upper'])}"
        if real:
            b = res["B_" + w]
            L.append(f"| {w} | {fr(s['mean_R_published'])} | {a} | {fr(b['mean_R_B'])} ({b['n']} trades) | {fr(b['mean_R_AB'])} ({b['flips']} flips of {b['both']} ambiguous) |")
        else:
            bb = "none: all HOLDOUT bars are post-2015 (labels correct)" if w == "HOLDOUT" else "NOT computable here (no pre-2018 H1); see the proxy above"
            cc = a if w == "HOLDOUT" else "NOT computable here (needs B)"
            L.append(f"| {w} | {fr(s['mean_R_published'])} | {a} | {bb} | {cc} |")
    L += ["", "Notes: a flipped trade keeps its exit day, days held, cost and financing; only the exit price changes (a target fill).  Stop-exit trades whose exit bar did NOT touch the target, and every target and time exit, are unchanged.  "
          "The same-H1-bar case stays a loss, as the frozen rule books it (conservative).  Holdout trades are post-2015, so Bug #31 does not touch them.", ""]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--h1-dir", default=None, help="directory with {PAIR}_H1.csv that start in 2010 (e.g. D:/ai_forex_bot_sharing/data); redoes A and B on the whole sample")
    a = ap.parse_args(argv)
    os.chdir(REPO)
    d1 = sd.load_all()
    ctx = s33.load_ctx()
    h1 = {t: load_h1(t, a.h1_dir) for t in PAIRS}
    h1_raw = {t: load_h1(t, a.h1_dir, correct=False) for t in PAIRS} if a.h1_dir else None
    first = min(x.index[0] for x in h1.values())
    real = bool(a.h1_dir) and first < pd.Timestamp("2011-01-01")
    res = {}
    for w in ("DEV", "HOLDOUT"):
        tr, _ = audit_a(w, d1, h1, ctx)
        res[w] = summarise_a(tr)
        os.makedirs(PRIVATE, exist_ok=True)
        tr.drop(columns=["xb", "k"], errors="ignore").to_csv(os.path.join(PRIVATE, f"s1_bias_audit_A_{w}.csv"), index=False)
    proxy = None
    if real:                                                     # part B for real: corrected D1 rebuilt from the corrected H1, the same S1 rules, then A on top
        cd1 = {t: d1_from_h1_corrected(h1[t], d1[t]) for t in PAIRS}
        for w in ("DEV", "HOLDOUT"):
            trb, _ = audit_a(w, cd1, h1, ctx)
            res["B_" + w] = {"n": len(trb), "mean_R_B": float(trb["R"].mean()), "mean_R_AB": float(trb["R_corrected"].mean()), "win_B": float((trb["R"] > 0).mean()), "win_AB": float((trb["R_corrected"] > 0).mean()),
                             "both": int(trb["both"].sum()), "flips": int((trb["h1_class"] == "tp_first").sum())}
            pub = s33.pooled_trades("C3", PAIRS, {t: s33.prep(d1[t]) for t in PAIRS}, w, ctx)[0]
            kp, kb = set(zip(pub["ticker"], pub["entry_date"], pub["d"])), set(zip(trb["ticker"], trb["entry_date"], trb["d"]))
            res["B_" + w].update({"same_entries": len(kp & kb), "n_pub": len(pub)})
        res["control"] = control_d1(h1_raw, d1)
    else:
        proxy = proxy_b({t: h1[t] for t in PAIRS}, ctx)
    txt = render(res, proxy, str(first), real)
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "REPORT.md"), "w", encoding="utf-8", newline="\n").write(txt)
    print(txt)


def control_d1(h1_raw: dict, d1: dict) -> dict:
    """Does the published D1 file equal the H1 aggregation of the RAW (uncorrected) H1, label for label?  (If yes, correcting the H1 clock and rebuilding D1 is the right Bug #31 treatment of D1.)"""
    out = {}
    for t in PAIRS:
        r = bc.rebuild_d1(h1_raw[t])
        r = r[r.index.dayofweek < 5]
        j = r.join(d1[t][["Open", "High", "Low", "Close"]], how="inner", rsuffix="_pub")
        ok = (np.isclose(j["Close"], j["Close_pub"], rtol=0, atol=1e-6) & np.isclose(j["High"], j["High_pub"], rtol=0, atol=1e-6) & np.isclose(j["Low"], j["Low_pub"], rtol=0, atol=1e-6))
        pre = j.index < bc.SWITCH
        out[t] = {"days": int(len(j)), "match": float(ok.mean()), "match_pre": float(ok[pre].mean()) if pre.any() else float("nan"), "match_post": float(ok[~pre].mean()) if (~pre).any() else float("nan")}
    return out


def d1_from_h1_corrected(h1c: pd.DataFrame, published: pd.DataFrame) -> pd.DataFrame:
    """Corrected D1 = D1 rebuilt from the clock-corrected H1 for labels before the Bug #31 switch; the published D1 from the switch on (the control shows the published D1 equals the H1 aggregation there, 100%,
    and the raw H1 ends in January 2026, so a pure rebuild would drop the last year of trades for a reason that has nothing to do with the clock)."""
    d = bc.rebuild_d1(h1c)
    d = d[(d.index.dayofweek < 5) & (d.index < bc.SWITCH)]
    out = pd.concat([d, published[["Open", "High", "Low", "Close"]][published.index >= bc.SWITCH]])
    out.index.name = "time"
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
