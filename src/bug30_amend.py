#!/usr/bin/env python3
"""bug30_amend.py -- appends the dated Bug #30 amendment to each affected study's NOTE/FINDINGS (idempotent; numbers read from results/bug30/raw_*.json)."""
import json
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = lambda s: json.load(open(os.path.join(REPO, "results", "bug30", f"raw_{s}.json")))  # noqa: E731
MARK = "Amendment 2026-12-18 (Bug #30)"
HEAD = f"\n\n---\n\n**{MARK}: cost correction (the published FINDINGS in this folder are the ORIGINALS and are left unchanged, except the hurdle table which is regenerated).**  "
TAIL = "  Frozen rules, gates and thresholds are unchanged.  Full original-vs-corrected tables: `results/bug30/BEFORE_AFTER.md`; bug-log entry: `results/AUDIT.md` (Bug #30).\n"


def add(rel: str, body: str) -> None:
    p = os.path.join(REPO, rel)
    t = open(p, encoding="utf-8", newline="").read() if os.path.exists(p) else "# Bug #30 amendment"
    if MARK in t:
        return
    open(p, "w", encoding="utf-8", newline="").write(t.rstrip("\n") + HEAD + body + TAIL)


def main() -> None:
    s17, s18, s27, s33, s29 = R("s17"), R("s18"), R("s27"), R("s33"), R("s29")
    add("results/broker_costs/BUG30_AMENDMENT.md", "The XAUUSD round-trip cost of 519.28 points was 19.28 points of spread plus a 500-point commission term that came from converting the $5/lot commission with the server-reported tick value (0.01; a 100-oz lot with a 0.01 tick is $1/tick). "
        "Converted through the contract size the commission is 5 points and the round trip is 24.28 points ($0.24); XAUUSDmicro 513.96 -> 63.96; XAGUSD 110 -> 101.  The XAUUSD cost/ATR ratio is 0.021 (was 0.458), label viable@median (was unviable).  FX round-trip figures already contain the $5/lot commission "
        "(EURUSD 6.00 = 1.00 + 5.00) and are unchanged.  Corrected table: `results/broker_costs` is not regenerable (the account expired), so the corrected figures are derived arithmetically from this file and stored in `results/bug30/cost_table_corrected.csv`.")
    g = s17["fixed"]["gates"]
    add("results/study17/BUG30_AMENDMENT.md", f"Gold's cost input was 519.28 points; corrected 24.28.  S2 net Sharpe {s17['orig']['gates']['S2']['value']:+.3f} -> {g['S2']['value']:+.3f} (still FAIL); S1, S3, S4 (gross) are unchanged "
        f"(S1 {g['S1']['value']:+.3f}).  Verdict KILLED before and after.")
    c, x = s18["fixed"]["cnn"], s18["fixed"]["xgb"]
    add("results/study18/BUG30_AMENDMENT.md", f"Gold's cost input was 519.28 points (51.93 pips); corrected 24.28 (2.43 pips).  CNN fleet net Sharpe (S2) {s18['orig']['cnn']['S2']['value']:+.3f} -> {c['S2']['value']:+.3f}; XGBoost {s18['orig']['xgb']['S2']['value']:+.3f} -> {x['S2']['value']:+.3f} (both still FAIL); "
        f"S1 stays {c['S1']['n_pass']}/7 instruments with edge above cost, S3 and S4 unchanged (S4 is cost-free).  Verdict KILLED before and after.  The 'XAUUSD cost is ~52 pips per trade' note above refers to the wrong figure.")
    a0, a1, b0, b1 = s27["orig"]["A"], s27["fixed"]["A"], s27["orig"]["B"], s27["fixed"]["B"]
    add("results/study27/BUG30_AMENDMENT.md", f"Two cost inputs corrected: gold (519.28 -> 24.28 points; its stop buffer is defined on the 13a round-trip cost, so Test B's trade count {b0['n']} -> {b1['n']}) and the FX commission that the 13a figures already contained and that this study added again "
        f"($4/lot on top).  Test A mean net {a0['mean_net']:+.4f} -> {a1['mean_net']:+.4f} (G1 t {a0['gates']['G1']['t']:+.2f} -> {a1['gates']['G1']['t']:+.2f}); Test B mean net {b0['mean_net']:+.4f} -> {b1['mean_net']:+.4f}.  "
        f"Gate change: Test A G5 PASS -> FAIL (net Sharpe {a0['net_sharpe']:+.2f} vs null p95 {a0['gates']['G5']['null_p95']:+.2f} -> {a1['net_sharpe']:+.2f} vs {a1['gates']['G5']['null_p95']:+.2f}; the old pass came from a null dominated by the same oversized costs).  "
        f"Verdicts: Test A KILLED -> KILLED (killed by {', '.join(a0['killed_by'])} -> {', '.join(a1['killed_by'])}); Test B KILLED -> KILLED.  No verdict flips.")
    add("results/study29/BUG30_AMENDMENT.md", f"R1 compares each instrument's gross edge per trade with its round-trip cost; gold's cost was 51.93 pips and is 2.43 pips.  Re-evaluated from the saved per-instrument edges: R1 is 0/7 in every window before and after (gold's gross edge is negative in all four windows).  R2 and every accuracy figure are cost-free.  No verdict flips.")
    ho_o, ho_f = s33["orig"]["HOLDOUT"], s33["fixed"]["HOLDOUT"]
    rows = "; ".join(f"{k} {ho_o['stats'][k]['mean_net_R']:+.4f} -> {ho_f['stats'][k]['mean_net_R']:+.4f}" for k in ("C1", "C2", "C3", "C4", "C5"))
    add("results/study33/NOTE.md", f"Costs corrected: the FX 13a figures contained the $5/lot commission and Study 33 added $4/lot on top (double count, removed: spread-only 13a figure + $4/lot); gold corrected 519.28 -> 24.28 points.  Holdout mean net R, original -> corrected: {rows}.  "
        f"G1-G4 re-evaluated for all five candidates: every gate FAILS before and after (G1 p-values 0.809/0.851/0.520/0.959 -> 0.793/0.837/0.487/0.953 for C1/C2/C3/C5); verdicts unchanged (C1, C2, C3, C5 KILLED; C4 NOT EVALUABLE, 22 trades).  "
        "Gold (report-only): the 5% cost budget no longer rejects gold (cost about 0.3% of the stop), so the with-budget and no-budget runs coincide; the gold results remain report-only and coincide with gold's 2020-2026 rally.")
    add("results/study34/NOTE.md", "Study 34 is unaffected: its gates use GBPUSD only, whose cost (6.87 points, spread plus the $5/lot commission) is correct and unchanged; the GBPUSD rows of the selective-prediction check are identical before and after.  The check's gold rows used the wrong gold cost (break-even 0.90-0.99 and net about -50 pips); corrected, gold's break-even is about 0.52 and its 100%-coverage net is -1.25 (XGBoost) and -4.45 (CNN) pips per trade.  Verdict KILLED unchanged.")
    add("results/hurdle_table/BUG30_AMENDMENT.md", "This file was REGENERATED with the corrected gold cost (the published original is in git history before the Bug #30 commit).  Only the three XAUUSD rows changed: cost 51.93 -> 2.43 pips; break-even accuracy H4 0.851 -> 0.518, D1 0.680 -> 0.511, W1 0.583 -> 0.511; "
        "detectable cells 9 -> 7 of 21.  All FX rows are identical.")


if __name__ == "__main__":
    main()
