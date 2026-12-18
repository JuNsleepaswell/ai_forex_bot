#!/usr/bin/env python3
"""Study 36 FINDINGS and registry results rendered ONLY from results/study36/gates.json (no hand-entered numbers).  Idempotent: it never touches prices.
Credit: Federal Reserve Bank of San Francisco (Monetary Policy Surprises / USMPD); Acosta, Ajello, Bauer, Loria and Miranda-Agrippino (2025), SF Fed Working Paper 2025-30."""
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study36_fomc_drift as C  # noqa: E402

RES = os.path.join(REPO, "results", "study36")
f = lambda x, n=3: "n/a" if x is None or x != x else ("%+.*f" % (n, x))      # noqa: E731
u = lambda x, n=3: "n/a" if x is None or x != x else ("%.*f" % (n, x))        # noqa: E731


def gate_cells(r):
    if not r["evaluable"]:
        return {g: ("NOT EVALUABLE: %d trades" % r["n_trades"], ">= %d" % C.MIN_TRADES, False) for g in C.GATES}
    g1, g2, g3, g4, g5 = (r[g] for g in C.GATES)
    return {
        "G1": ("accuracy %s (%d trades, %d events); recentred p = %s" % (u(g1["acc"]), g1["n_trades"], g1["n_events"], u(g1["p"], 4)), "Holm threshold %s (rank %d)" % (u(g1["holm"]["threshold"], 4), g1["holm"]["rank"]), g1["pass"]),
        "G2": ("strategy %s bp minus placebo %s bp = %s bp on %d events; p = %s" % (f(g2["strategy_mean"], 2), f(g2["placebo_mean"], 2), f(g2["diff"], 2), g2["n_events"], u(g2["p"], 4)), "> 0 and p < %s" % C.ALPHA, g2["pass"]),
        "G3": ("mean net return %s bp (%d trades)" % (f(g3["mean"], 2), g3["n_trades"]), "> 0", g3["pass"]),
        "G4": ("mean net return %s bp" % f(g4["mean"], 2), "> null p95 %s bp (null mean %s)" % (f(g4["null_p95"], 2), f(g4["null_mean"], 2)), g4["pass"]),
        "G5": ("first half %s bp (%d trades), second half %s bp (%d trades)" % (f(g5["halves"][0]["mean"], 2), g5["halves"][0]["n_trades"], f(g5["halves"][1]["mean"], 2), g5["halves"][1]["n_trades"]), "both > 0, each >= %d trades" % C.MIN_HALF_TRADES, g5["pass"]),
    }


def gate_table(s):
    L = ["| Horizon | Gate | Value | Threshold | Result |", "|---|---|---|---|---|"]
    for h in C.HORIZONS:
        for g, (v, t, ok) in gate_cells(s["per_horizon"][str(h)]).items():
            L.append("| %dd | %s | %s | %s | %s |" % (h, g, v, t, "PASS" if ok else "FAIL"))
    return L


def mde_table(s):
    L = ["| Horizon | G1 accuracy MDE | G2 paired-difference MDE (bp) | G3/G4 net-return MDE (bp) |", "|---|---|---|---|"]
    for h in C.HORIZONS:
        r = s["per_horizon"][str(h)]
        if r["evaluable"]:
            L.append("| %dd | %s | %s | %s |" % (h, u(r["G1"]["mde"]), u(r["G2"]["mde"], 2), u(r["G3"]["mde"], 2)))
    return L


def brk(s, key):
    L = []
    for h in C.HORIZONS:
        L += ["", "%dd hold:" % h, "", "| %s | n trades | accuracy | mean net bp | mean gross pips | mean net pips |" % key, "|---|---|---|---|---|---|"]
        for r in s["by_" + key][str(h)]:
            L.append("| %s | %d | %s | %s | %s | %s |" % (r[key.replace("by_", "")] if key.replace("by_", "") in r else r[key], r["n"], u(r["acc"], 2), f(r["mean_net_bp"], 1), f(r["mean_gross_pips"], 1), f(r["mean_net_pips"], 1)))
    return L


def render(o):
    P = o["sets"]["primary_ME"]
    L = ["# Study 36 -- FOMC surprise drift of the USD: FINDINGS", "",
         "Auto-generated from `results/study36/gates.json` by `src/study36_report.py` (run commit `%s`; events SHA-256 `%s`; source index SHA-256 `%s`). No number in this file is hand-entered." % (o["commit"], o["events_sha256"][:16], o["source_index_sha256"][:16]), "",
         "Data credit: Federal Reserve Bank of San Francisco, Monetary Policy Surprises / U.S. Monetary Policy Event-Study Database; Acosta, Ajello, Bauer, Loria and Miranda-Agrippino (2025), SF Fed Working Paper 2025-30.", "",
         "Hypothesis (frozen): %s." % C.HYPOTHESIS, "", "## Verdict (primary: ME sign, %d events used of %d scored, %s .. %s)" % (P["events_used"], P["events_in_set"], C.SCORE_FROM, C.SCORE_TO), "",
         "**%s**  (CONFIRMED needs G1-G5 at one horizon; NOT CONFIRMED = G1 passes somewhere but no horizon passes all five; KILLED = G1 fails at both horizons)" % P["verdict"], ""]
    L += gate_table(P)
    L += ["", "Events excluded for lacking a full 5-day hold: %d. Trades with a missing carry month (counted as zero carry): 1d %d, 5d %d." % (P["events_excluded_no_5d_hold"], P["carry_missing"]["1"], P["carry_missing"]["5"]),
          "", "### Minimum detectable effects (80%% power, one-sided %s; report-only)" % C.ALPHA, ""] + mde_table(P)
    L += ["", "## Report-only (no gate)", "", "### Per pair"] + brk(P, "pair") + ["", "### Per half (0 = 2010-2019, 1 = 2020-2026)"] + brk(P, "half") + ["", "### Unscheduled (1) vs scheduled (0) meetings"] + brk(P, "unscheduled")
    L += ["", "### Same-day USD reaction (USMPD monetary-event window) vs the sign of ME, and whether the 1- and 5-day drift continues that reaction", ""]
    for h in C.HORIZONS:
        t = P["reaction"][str(h)]
        L.append("- %dd: ME sign agrees with the USD reaction in %d of %d events; the drift continues the reaction in %d of %d events" % (h, t["me_sign_agrees_with_usd_reaction"], t["events_with_reaction"], t["drift_continues_reaction"], t["events_scored_for_continuation"]))
    S, B = o["sets"]["stmt_report_only"], o["sets"]["abs_me_ge_1bp_report_only"]
    L += ["", "### STMT (statement window only) as the surprise: %d events used (report-only, no verdict)" % S["events_used"], ""] + gate_table(S)
    L += ["", "### Subset |ME| >= 0.01 percentage points (1 bp): %d events used (report-only, no verdict)" % B["events_used"], ""] + gate_table(B)
    L += ["", "The report-only sections contain many cells (pairs, halves, subsets), so a single cell is not evidence.", "Carry rates were fetched through the Study 14/17 loader at run time (FRED), as in Studies 27, 33 and 35.", "", "## Amendments", ""] + (["- %s: %s" % a for a in C.AMENDMENTS] or ["- none"]) + ["", "## Notes", ""] + ["- %s: %s" % a for a in C.NOTES]
    return "\n".join(L) + "\n"


def update_registry(o):
    p = os.path.join(REPO, "results", "gate_registry.csv")
    lines = open(p, "rb").read().decode("utf-8").split("\r\n")
    P = o["sets"]["primary_ME"]
    for i, ln in enumerate(lines):
        if not ln.startswith('"Study 36'):
            continue
        for h in C.HORIZONS:
            for g in C.GATES:
                if ("src/study36_fomc_drift.py %s x %dd;" % (g, h)) in ln and "HOLDOUT" not in ln:
                    v, t, ok = gate_cells(P["per_horizon"][str(h)])[g]
                    lines[i] = ln[:-1] + "; RESULT %s: %s vs %s" % ("PASS" if ok else "FAIL", v.replace('"', ""), t.replace('"', "")) + '"'
    open(p, "wb").write("\r\n".join(lines).encode("utf-8"))


if __name__ == "__main__":
    o = json.load(open(os.path.join(RES, "gates.json"), encoding="utf-8"))
    open(os.path.join(RES, "FINDINGS.md"), "w", encoding="utf-8").write(render(o))
    if "--registry" in sys.argv:
        update_registry(o)
