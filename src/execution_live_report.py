#!/usr/bin/env python3
"""
execution_live_report.py -- auto-generate results/execution_live/FINDINGS.md.

Every number in the output is computed from the append-only CSVs written by
execution_live_study.py (and the Exp 2b break-even CSV).  Nothing is hand-entered
(Bug #17).  Gates, minimum sample and verdict rules are imported from
execution_live_study.py, where they were fixed before any data existed.

Usage:
  python src/execution_live_report.py                       # results/execution_live
  python src/execution_live_report.py --dir results/execution_live_dryrun
"""

from __future__ import annotations

import argparse
import os
import sys

import numpy as np
import pandas as pd

_SRC = os.path.dirname(os.path.abspath(__file__))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

import execution_live_study as els                                 # noqa: E402
from execution_study import COST_SWEEP_FINE, GATE_E2B_SHARPE_HI, _marginal_str         # noqa: E402
import broker_cost_audit as bca                                    # noqa: E402

BOOTSTRAP_N = 2000
BOOTSTRAP_SEED = 20261213


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def load_tables(out_dir: str) -> dict:
    out = {}
    for name, (fn, fields) in els.Store.FILES.items():
        p = os.path.join(out_dir, fn)
        try:
            out[name] = pd.read_csv(p)
        except (FileNotFoundError, pd.errors.EmptyDataError):
            out[name] = pd.DataFrame(columns=fields)
    return out


def load_breakevens(path: str = els.EXP2B_PAIR_CSV) -> dict:
    """{ticker: crossing dict} for the Sharpe-0.4 break-even, from Exp 2b output.

    Grid bounds come from COST_SWEEP_FINE; the CSV only stores status + value.
    An instrument not in the CSV (NDX100/DJI30 are not Exp 2b instruments) has no entry.
    """
    try:
        df = pd.read_csv(path)
    except FileNotFoundError:
        return {}
    out = {}
    for _, r in df.iterrows():
        st = r["be_sharpe_hi_status"]
        if st == "interp":
            out[r["ticker"]] = {"status": st, "value": float(r["be_sharpe_hi"])}
        elif st == "above_grid":
            lo = float(r["grid_hi"]) if "grid_hi" in df.columns else float(COST_SWEEP_FINE[-1])
            out[r["ticker"]] = {"status": st, "value": None, "lo": lo}
        elif st == "below_grid":
            hi = float(r["grid_lo"]) if "grid_lo" in df.columns else float(COST_SWEEP_FINE[0])
            out[r["ticker"]] = {"status": st, "value": None, "hi": hi}
    return out


# ---------------------------------------------------------------------------
# Statistics (pure; unit-tested)
# ---------------------------------------------------------------------------

def _q(x, q):
    x = np.asarray([v for v in x if np.isfinite(v)], float)
    return float(np.percentile(x, q)) if len(x) else float("nan")


def _med(x):
    return _q(x, 50)


def arm_stats(inst: str, arm: str, tables: dict, be: dict | None) -> dict:
    """Round-trip level statistics + G1 for one (instrument, arm)."""
    rts = tables["roundtrips"]
    r = rts[(rts["instrument"] == inst) & (rts["arm"] == arm) & (rts["valid_for_gate"] == 1)] \
        if len(rts) else rts
    allin = r["all_in_cost_pips"].astype(float).values if len(r) else np.array([])
    g1 = els.evaluate_g1(allin, be)
    return {
        "inst": inst, "arm": arm, "n_rt": len(r), "g1": g1,
        "entry_spread_med": _med(r["entry_spread_pips"].astype(float)) if len(r) else float("nan"),
        "entry_spread_p90": _q(r["entry_spread_pips"].astype(float), 90) if len(r) else float("nan"),
        "entry_slip_med": _med(r["entry_slip_mid_pips"].astype(float)) if len(r) else float("nan"),
        "entry_slip_p90": _q(r["entry_slip_mid_pips"].astype(float), 90) if len(r) else float("nan"),
        "exit_slip_med": _med(r["exit_slip_mid_pips"].astype(float)) if len(r) else float("nan"),
        "exit_slip_p90": _q(r["exit_slip_mid_pips"].astype(float), 90) if len(r) else float("nan"),
        "comm_med": _med(r["commission_pips"].astype(float)) if len(r) else float("nan"),
        "gross_edge_mean": float(np.nanmean(r["gross_edge_pips"].astype(float))) if len(r) else float("nan"),
        "net_mean": float(np.nanmean(r["net_pips_realised"].astype(float))) if len(r) else float("nan"),
    }


def arm_l_stats(inst: str, tables: dict, m_stats: dict, l_stats: dict) -> dict:
    """Fill rate, adverse selection and G2 for Arm L of one instrument.

    UNFILLED limit orders are counted: the fill-rate denominator is every Arm L
    entry order, and each resolved unfilled order contributes its phantom gross
    edge to E_all.  Nothing about a missed trade is dropped.
    """
    o = tables["orders"]
    ol = o[(o["instrument"] == inst) & (o["arm"] == "L") & (o["role"] == "entry")] if len(o) else o
    counts = ol["status"].value_counts().to_dict() if len(ol) else {}
    n_sig = len(ol)
    n_filled = int(counts.get("FILLED", 0))
    ph = tables["phantoms"]
    closed = ph[(ph["instrument"] == inst) & (ph["event"] == "CLOSE")] if len(ph) else ph
    unfilled_uids = set(ol[ol["status"] == "UNFILLED_CANCELLED"]["order_uid"].astype(str))
    edges_ph = closed[closed["order_uid"].astype(str).isin(unfilled_uids)]["gross_edge_pips"].astype(float).values \
        if len(closed) else np.array([])
    rts = tables["roundtrips"]
    rl = rts[(rts["instrument"] == inst) & (rts["arm"] == "L") & (rts["valid_for_gate"] == 1)] if len(rts) else rts
    rm = rts[(rts["instrument"] == inst) & (rts["arm"] == "M") & (rts["valid_for_gate"] == 1)] if len(rts) else rts
    g2 = els.evaluate_g2(
        n_l_filled=n_filled, n_l_rt=len(rl), n_l_signals=n_sig,
        edge_filled=rl["gross_edge_pips"].astype(float).values if len(rl) else [],
        edge_phantom=edges_ph,
        slip_entry_m=rm["entry_slip_mid_pips"].astype(float).values if len(rm) else [],
        slip_entry_l=rl["entry_slip_mid_pips"].astype(float).values if len(rl) else [],
        n_m_rt=len(rm))
    n_unfilled = int(counts.get("UNFILLED_CANCELLED", 0))
    open_ph = n_unfilled - len(edges_ph)
    return {"inst": inst, "n_signals": n_sig, "n_filled_orders": n_filled,
            "n_unfilled": n_unfilled, "n_rejected": int(counts.get("REJECTED", 0) + counts.get("SEND_FAILED", 0)),
            "n_other": int(n_sig - n_filled - n_unfilled - counts.get("REJECTED", 0)
                           - counts.get("SEND_FAILED", 0)),
            "n_phantoms_open": open_ph, "g2": g2,
            "lat_fill_med": _med(ol[ol["status"] == "FILLED"]["latency_send_to_fill_s"].astype(float)) if len(ol) else float("nan")}


def spread_at_signal(inst: str, signals: pd.DataFrame, rng_seed: int = BOOTSTRAP_SEED) -> dict:
    """Does the session-median spread understate the spread when the signal fires?

    signal rows   = decisions that are entry signals (is_entry_signal == 1)
    baseline rows = all OK decisions of the instrument (every bar, signal or not)
    matched       = for each signal row, the median baseline spread of the SAME
                    session bucket -- what a session-median model would charge.
    Also the 13a-style session-weighted median of bucket medians (Rollover excluded,
    bca.SESSION_WEIGHTS) and the Study 13a published median spread.
    """
    s = signals[(signals["instrument"] == inst) & (signals["status"] == "OK")] if len(signals) else signals
    if len(s) == 0:
        return {"inst": inst, "n_all": 0, "n_signal": 0}
    s = s.copy()
    s["spread_pips"] = s["spread_pips"].astype(float)
    sig = s[s["is_entry_signal"] == 1]
    bucket_med = s.groupby("session")["spread_pips"].median()
    out = {"inst": inst, "n_all": len(s), "n_signal": len(sig),
           "med_all": float(s["spread_pips"].median())}
    w = {b: bca.SESSION_WEIGHTS[b] for b in bucket_med.index if b in bca.SESSION_WEIGHTS and b != "Rollover"}
    out["session_weighted_med"] = (float(sum(bucket_med[b] * wt for b, wt in w.items()) / sum(w.values()))
                                   if w else float("nan"))
    pts = els.STUDY13A_SPREAD_MED_PTS.get(inst)
    pip = float(s["pip_size"].astype(float).iloc[0])
    out["study13a_med"] = (pts * els.STUDY13A_POINT[inst] / pip) if pts is not None else float("nan")
    if len(sig):
        matched = sig["session"].map(bucket_med).astype(float)
        out["med_signal"] = float(sig["spread_pips"].median())
        out["p90_signal"] = float(np.percentile(sig["spread_pips"], 90))
        out["med_matched"] = float(matched.median())
        out["ratio_signal_over_matched"] = (out["med_signal"] / out["med_matched"]
                                            if out["med_matched"] > 0 else float("nan"))
        # bootstrap 95% CI of the median difference (signal - matched, paired by row)
        d = (sig["spread_pips"].values - matched.values)
        rng = np.random.default_rng(rng_seed)
        boots = [np.median(rng.choice(d, size=len(d), replace=True)) for _ in range(BOOTSTRAP_N)]
        out["diff_med"] = float(np.median(d))
        out["diff_ci"] = (float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5)))
        out["ratio_signal_over_13a"] = (out["med_signal"] / out["study13a_med"]
                                        if np.isfinite(out["study13a_med"]) and out["study13a_med"] > 0
                                        else float("nan"))
    return out


def timing_stats(inst: str, tables: dict) -> dict:
    s, o = tables["signals"], tables["orders"]
    ss = s[(s["instrument"] == inst) & (s["status"] == "OK")] if len(s) else s
    om = o[(o["instrument"] == inst) & (o["order_type"] == "market") & (o["status"] == "FILLED")] if len(o) else o
    return {"lat_decision_med": _med(ss["latency_bar_close_to_decision_s"].astype(float)) if len(ss) else float("nan"),
            "lat_decision_p90": _q(ss["latency_bar_close_to_decision_s"].astype(float), 90) if len(ss) else float("nan"),
            "lat_fill_med": _med(om["latency_send_to_fill_s"].astype(float)) if len(om) else float("nan"),
            "lat_fill_p90": _q(om["latency_send_to_fill_s"].astype(float), 90) if len(om) else float("nan"),
            "slip_quote_med": _med(om["slip_vs_quote_pips"].astype(float)) if len(om) else float("nan"),
            "slip_quote_p90": _q(om["slip_vs_quote_pips"].astype(float), 90) if len(om) else float("nan")}


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _f(x, nd=3):
    return "n/a" if x is None or not np.isfinite(x) else f"{x:.{nd}f}"


def _be_str(be):
    if be is None:
        return "none (instrument not in Exp 2b)"
    if be["status"] == "interp":
        return f"{be['value']:.3f}"
    if be["status"] == "above_grid":
        return f">= {be['lo']:.2f} (grid bound)"
    return f"< {be['hi']:.2f} (grid bound)"


def render(tables: dict, bes: dict, meta_note: str = "") -> str:
    sig = tables["signals"]
    insts = [i for i in els.INSTRUMENTS]
    L = ["# Live Execution Study -- Findings (auto-generated)", "",
         "Generated by `src/execution_live_report.py` from the append-only CSVs in this directory. "
         "No number below is hand-entered. Demo account, minimum lot. Pre-committed gates and "
         "the minimum sample are constants at the top of `src/execution_live_study.py`.", "",
         meta_note, "",
         f"Minimum sample: **{els.MIN_ROUND_TRIPS} completed round trips per arm per instrument**. "
         f"Below it the verdict is **{els.INSUFFICIENT_SAMPLE}** -- never a pass or a fail. "
         f"G1 passes iff median AND p{els.G1_P90} all-in round-trip cost are strictly below the "
         f"Exp 2b Sharpe-{GATE_E2B_SHARPE_HI} break-even. G2 (Arm L) passes iff fill rate >= "
         f"{els.GATE_G2_MIN_FILL_RATE} AND (E_all - E_filled) <= S. Limit timeout "
         f"{els.LIMIT_TIMEOUT_S} s, limit price mode `{els.LIMIT_PRICE_MODE}`.", "",
         "Gate comparisons are **not yet counted** in the pipeline's formal gate tally "
         "(README / AUDIT_SUMMARY); they will be once at least one (instrument, arm) clears "
         "the minimum sample.", "", "---", ""]

    # --- run overview
    L += ["## Run overview", "", "| Instrument | Decisions OK | Skipped (stale / late / mismatch / no tick / NaN) "
          "| Entry signals | Arm M entries | Arm L entries |", "|---|---|---|---|---|---|"]
    for inst in insts:
        s = sig[sig["instrument"] == inst] if len(sig) else sig
        ok = int((s["status"] == "OK").sum()) if len(s) else 0
        sk = int((s["status"] != "OK").sum()) if len(s) else 0
        es = s[(s["status"] == "OK") & (s["is_entry_signal"] == 1)] if len(s) else s
        L.append(f"| {inst}{' (control)' if inst in els.CONTROL_INSTRUMENTS else ''} | {ok} | {sk} | "
                 f"{len(es)} | {int((es['arm_assigned'] == 'M').sum()) if len(es) else 0} | "
                 f"{int((es['arm_assigned'] == 'L').sum()) if len(es) else 0} |")
    L += ["", "---", ""]

    # --- G1
    L += ["## G1 -- all-in round-trip cost vs the Exp 2b break-even", "",
          "all-in = entry slippage vs decision mid + exit slippage vs decision mid + commission "
          "(summed over every deal of the position_id; Bug #23). Pips use the repo convention "
          "(0.0001, or 0.01 when price > 10).", "",
          f"| Instrument | Arm | Round trips | Median all-in | p90 all-in | Exp 2b break-even (Sharpe {GATE_E2B_SHARPE_HI}) | Verdict |",
          "|---|---|---|---|---|---|---|"]
    stats = {}
    for inst in insts:
        for arm in els.ARMS:
            st = arm_stats(inst, arm, tables, bes.get(inst))
            stats[(inst, arm)] = st
            g = st["g1"]
            L.append(f"| {inst} | {arm} | {st['n_rt']} | {_f(g['median'])} | {_f(g['p90'])} | "
                     f"{_be_str(bes.get(inst))} | **{g['verdict']}**{g['annotation']} |")
    L += ["", "Cost decomposition (medians; p90 in brackets), pips:", "",
          "| Instrument | Arm | Entry spread | Entry slip vs mid | Exit slip vs mid | Commission | "
          "Mean gross edge (mid-to-mid) | Mean realised net |", "|---|---|---|---|---|---|---|---|"]
    for inst in insts:
        for arm in els.ARMS:
            st = stats[(inst, arm)]
            L.append(f"| {inst} | {arm} | {_f(st['entry_spread_med'])} ({_f(st['entry_spread_p90'])}) | "
                     f"{_f(st['entry_slip_med'])} ({_f(st['entry_slip_p90'])}) | "
                     f"{_f(st['exit_slip_med'])} ({_f(st['exit_slip_p90'])}) | {_f(st['comm_med'])} | "
                     f"{_f(st['gross_edge_mean'])} | {_f(st['net_mean'])} |")
    L += ["", "Instruments with no Exp 2b break-even (NDX100, DJI30 are not Exp 2b tickers) get "
          "no G1 verdict; their cost distributions above are still reported.", "", "---", ""]

    # --- G2
    L += ["## G2 -- Arm L: fill rate and adverse selection", "",
          "Fill rate counts EVERY Arm L entry order in the denominator (unfilled and rejected "
          "included). E_all averages gross edge over all Arm L signals -- filled trades plus the "
          "phantom trades of unfilled signals (decision mid to the mid at the bar where the "
          "position would have closed). S = mean Arm M entry slip - mean Arm L entry slip.", "",
          "| Instrument | L signals | Filled | Unfilled | Rejected / failed | Fill rate | Phantoms resolved | "
          "Phantoms still open | E_filled | E_all | E_all - E_filled | S (saved) | Verdict |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for inst in insts:
        al = arm_l_stats(inst, tables, stats[(inst, "M")], stats[(inst, "L")])
        g = al["g2"]
        L.append(f"| {inst} | {al['n_signals']} | {al['n_filled_orders']} | {al['n_unfilled']} | "
                 f"{al['n_rejected']} | {_f(g['fill_rate'])} | {g['n_phantoms_resolved']} | "
                 f"{al['n_phantoms_open']} | {_f(g['e_filled'])} | {_f(g['e_all'])} | "
                 f"{_f(g['adverse_cost'])} | {_f(g['saved'])} | **{g['verdict']}**{g['annotation']} |")
    L += ["", "---", ""]

    # --- spread at signal
    L += ["## Spread at signal time vs the session median", "",
          "Question: does a session-median spread (the Study 13a method) understate the spread when "
          "the signal actually fires? `signal` = decisions that are entry signals; `all` = every OK "
          "bar-close decision; `matched` = median spread of the same session bucket for each signal "
          "(what a session-median model would charge those signals). Ratio > 1 means the median "
          "understates cost at signal time. Bootstrap 95% CI is of the paired median difference "
          "(signal - matched).", "",
          "| Instrument | n signal | n all | Median signal | p90 signal | Median all | Matched median | "
          "Signal / matched | Diff median [95% CI] | Study 13a median | Signal / 13a |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for inst in insts:
        sp = spread_at_signal(inst, sig)
        if sp["n_all"] == 0:
            L.append(f"| {inst} | 0 | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | n/a |")
            continue
        ci = sp.get("diff_ci", (float("nan"), float("nan")))
        L.append(f"| {inst} | {sp['n_signal']} | {sp['n_all']} | {_f(sp.get('med_signal'))} | "
                 f"{_f(sp.get('p90_signal'))} | {_f(sp['med_all'])} | {_f(sp.get('med_matched'))} | "
                 f"{_f(sp.get('ratio_signal_over_matched'))} | {_f(sp.get('diff_med'))} "
                 f"[{_f(ci[0])}, {_f(ci[1])}] | {_f(sp['study13a_med'])} | "
                 f"{_f(sp.get('ratio_signal_over_13a'))} |")
    L += ["", "---", "", "## Execution timing and market-order slippage", "",
          "| Instrument | Bar close -> decision, median s (p90) | Send -> fill, median s (p90) "
          "| Market slip vs quote, median pips (p90) |", "|---|---|---|---|"]
    for inst in insts:
        t = timing_stats(inst, tables)
        L.append(f"| {inst} | {_f(t['lat_decision_med'], 2)} ({_f(t['lat_decision_p90'], 2)}) | "
                 f"{_f(t['lat_fill_med'], 2)} ({_f(t['lat_fill_p90'], 2)}) | "
                 f"{_f(t['slip_quote_med'])} ({_f(t['slip_quote_p90'])}) |")
    rts = tables["roundtrips"]
    n_excl = int((rts["valid_for_gate"] == 0).sum()) if len(rts) else 0
    L += ["", f"Round trips excluded from all gates (orphans, closed while offline): {n_excl}.", "",
          "Caveats: demo-account fills are a lower bound on live costs (no real queue, no "
          "requotes); the broker is a single ECN; send->fill uses the local clock against the broker "
          "deal timestamp and includes clock skew; Arm L exits are market orders by design.", ""]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=els.OUT_DIR_DEFAULT)
    ap.add_argument("--exp2b", default=els.EXP2B_PAIR_CSV)
    a = ap.parse_args()
    tables = load_tables(a.dir)
    bes = load_breakevens(a.exp2b)
    note = ("Exp 2b break-even source: " + (a.exp2b if bes else f"MISSING ({a.exp2b}) -- every G1 is NOT EVALUABLE"))
    text = render(tables, bes, note)
    os.makedirs(a.dir, exist_ok=True)
    out = os.path.join(a.dir, "FINDINGS.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(f"Written: {out}")


if __name__ == "__main__":
    main()
