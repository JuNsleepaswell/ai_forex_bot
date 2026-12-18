#!/usr/bin/env python3
"""Study 35 FINDINGS and registry results, rendered ONLY from results/study35/gates.json (no hand-entered numbers).  Idempotent: may be re-run; it does not touch prices."""
import csv
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study35_cb_llm as C  # noqa: E402
import study35_report1 as R1  # noqa: E402

RES = os.path.join(REPO, "results", "study35")
f = lambda x, n=3: "n/a" if x is None or x != x else ("%+.*f" % (n, x))      # noqa: E731
u = lambda x, n=3: "n/a" if x is None or x != x else ("%.*f" % (n, x))        # noqa: E731


def gate_cells(r):
    """(value, threshold, pass) strings per gate for one horizon result"""
    if not r["evaluable"]:
        return {g: ("NOT EVALUABLE: %d trades" % r["n_trades"], ">= %d" % C.MIN_TRADES, False) for g in C.GATES}
    g1, g2, g3, g4 = r["G1"], r["G2"], r["G3"], r["G4"]
    return {
        "G1": ("accuracy %s (n=%d); recentred p = %s" % (u(g1["acc"]), g1["n"], u(g1["p"], 4)), "Holm threshold %s (rank %d)" % (u(g1["holm"]["threshold"], 4), g1["holm"]["rank"]), g1["pass"]),
        "G2": ("LLM %s minus baseline %s = %s on %d common events; p = %s" % (u(g2["llm_acc"]), u(g2["base_acc"]), f(g2["diff"]), g2["n"], u(g2["p"], 4)) if g2["evaluable"] else "NOT EVALUABLE: %d common events" % g2["n"],
               "p < %s and >= %d common events" % (C.ALPHA, C.MIN_COMMON_EVENTS), g2["pass"]),
        "G3": ("mean net return %s bp (n=%d)" % (f(g3["mean"], 2), g3["n"]), "> 0", g3["pass"]),
        "G4": ("mean net return %s bp" % f(g4["mean"], 2), "> null p95 %s bp (null mean %s)" % (f(g4["null_p95"], 2), f(g4["null_mean"], 2)), g4["pass"]),
    }


def gate_table(s):
    L = ["| Horizon | Gate | Value | Threshold | Result |", "|---|---|---|---|---|"]
    for h in C.HORIZONS:
        for g, (v, t, ok) in gate_cells(s["per_horizon"][str(h)]).items():
            L.append("| %dd | %s | %s | %s | %s |" % (h, g, v, t, "PASS" if ok else "FAIL"))
    return L


def mde_table(s):
    L = ["| Horizon | G1 accuracy MDE | G2 paired-difference MDE | G3/G4 net-return MDE (bp) |", "|---|---|---|---|"]
    for h in C.HORIZONS:
        r = s["per_horizon"][str(h)]
        if r["evaluable"]:
            L.append("| %dd | %s | %s | %s |" % (h, u(r["G1"]["mde"]), u(r["G2"]["mde"]), u(r["G3"]["mde"], 2)))
    return L


def brk(s, key):
    L = []
    for h in C.HORIZONS:
        L += ["", "%dd hold:" % h, "", "| %s | n | accuracy | mean net bp | mean gross pips | mean net pips |" % key, "|---|---|---|---|---|---|"]
        for r in s["by_" + key][str(h)]:
            L.append("| %s | %d | %s | %s | %s | %s |" % (r[key], r["n"], u(r["acc"], 2), f(r["mean_net_bp"], 1), f(r["mean_gross_pips"], 1), f(r["mean_net_pips"], 1)))
    return L


def labdist():
    lab = list(csv.DictReader(open(os.path.join(RES, "labels.csv"), encoding="utf-8")))
    L = ["| Group | Bank | binary H / D | three-way H / N / D |", "|---|---|---|---|"]
    for g in ("scored", "buffer", "contaminated"):
        for b in C.BANKS + ("All",):
            rr = [r for r in lab if r["group"] == g and (b == "All" or r["bank"] == b)]
            if not rr:
                continue
            c = lambda k, v: sum(r[k] == v for r in rr)      # noqa: E731
            L.append("| %s | %s | %d / %d | %d / %d / %d |" % (g, b, c("binary", "hawkish"), c("binary", "dovish"), c("three", "hawkish"), c("three", "neutral"), c("three", "dovish")))
    return L


def render(o):
    P, B, K = o["sets"]["primary"], o["sets"]["buffer_sensitivity"], o["sets"]["contaminated_2022_23"]
    L = ["# Study 35 -- point-in-time LLM on central-bank statements: FINDINGS", "",
         "Auto-generated from `results/study35/gates.json` by `src/study35_report.py` (run commit `%s`; labels SHA-256 `%s`; baseline SHA-256 `%s`). No number in this file is hand-entered." % (o["commit"], o["labels_sha256"][:16], o["baseline_sha256"][:16]), "",
         "Hypothesis (frozen): %s." % C.HYPOTHESIS, "", "## Verdict (primary: 126 scored events, 2024-04-01 .. 2026-11-30)", "", "**%s**  (CONFIRMED needs G1-G4 at one horizon; NOT CONFIRMED = G1 passes somewhere but no horizon passes all four; KILLED = G1 fails at both horizons)" % P["verdict"], ""]
    L += gate_table(P)
    L += ["", "Trades with a missing carry month (counted as zero carry): 1d %d, 5d %d." % (P["carry_missing"]["1"], P["carry_missing"]["5"]), "", "### Minimum detectable effects (80%% power, one-sided %s; report-only)" % C.ALPHA, ""] + mde_table(P)
    L += ["", "## Report-only (no gate)", "", "### Label distribution", ""] + labdist()
    L += ["", "### LLM binary label vs the actual policy decision (scored events; decision read from each statement, cited in `results/study35/baseline.csv`)", "", R1.table("scored")[0],
          "", "### Per bank (primary labels)"] + brk(P, "bank") + ["", "### Per pair"] + brk(P, "pair")
    L += ["", "### Accuracy and net return by confidence tercile (first-token probability of the chosen label)", ""]
    for h in C.HORIZONS:
        L += ["%dd: " % h + "; ".join("%s n=%d acc %s net %s bp" % (t["tercile"], t["n"], u(t["acc"], 2), f(t["mean_net_bp"], 1)) for t in P["terciles"][str(h)])]
    L += ["", "### Three-way run (neutral = no trade; report-only)", ""]
    for h in C.HORIZONS:
        t = o["three_way_report_only"][str(h)]
        L.append("- %dd: %d trades (%d neutral, no trade), accuracy %s, mean net return %s bp" % (h, t["n_trades"], t["n_neutral"], u(t["acc"]), f(t["mean_net_bp"], 2)))
    L += ["", "### Leak-buffer sensitivity: events from 2024-01-01 (%d events; report-only, no verdict)" % B["n_events"], ""] + gate_table(B)
    L += ["", "### In-cutoff 2022-2023 events (%d events; the model was TRAINED on this period, so this is contaminated and NOT a result; report-only)" % K["n_events"], ""] + gate_table(K)
    L += ["", "Stats-run notes: trades overlap and are not netted; a decision's two horizons share a cluster; the report-only sections contain many cells (banks, pairs, terciles, sensitivity sets), so a single cell, for example one bank at one horizon, is not evidence.",
          "Carry rates were fetched through the Study 14/17 loader at run time (FRED), as in Studies 27 and 33.", "", "## Amendments", ""] + ["- %s: %s" % a for a in C.AMENDMENTS]
    return "\n".join(L) + "\n"


def update_registry(o):
    p = os.path.join(REPO, "results", "gate_registry.csv")
    lines = open(p, "rb").read().decode("utf-8").split("\r\n")
    P = o["sets"]["primary"]
    for i, ln in enumerate(lines):
        if not ln.startswith('"Study 35'):
            continue
        for h in C.HORIZONS:
            for g in C.GATES:
                if ("src/study35_cb_llm.py %s x %dd;" % (g, h)) in ln and "HOLDOUT" not in ln:
                    v, t, ok = gate_cells(P["per_horizon"][str(h)])[g]
                    lines[i] = ln[:-1] + "; HOLDOUT %s: %s vs %s" % ("PASS" if ok else "FAIL", v.replace('"', ""), t.replace('"', "")) + '"'
    open(p, "wb").write("\r\n".join(lines).encode("utf-8"))


if __name__ == "__main__":
    o = json.load(open(os.path.join(RES, "gates.json"), encoding="utf-8"))
    open(os.path.join(RES, "FINDINGS.md"), "w", encoding="utf-8").write(render(o))
    if "--registry" in sys.argv:
        update_registry(o)
