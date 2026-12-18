"""Generate the test count and the gate tally quoted in README.md / AUDIT_SUMMARY.md.

No count in prose is hand-entered (Bug #17): each is wrapped in a marker
    <!--gen:KEY-->value<!--/gen-->
and rewritten from code by this script.

  * tests  : number of test items from `pytest --collect-only` (collected, not "passing";
             skipped tests are still collected).
  * gates  : sum of results/gate_registry.csv.
  * fp     : gates / 20 (the 1-in-20 heuristic quoted in the README), 1 decimal.
  * study14: one-line Study 14 status from results/study14/results.json.
  * h1     : H1 verdict sentence generated from the Exp 2b CSV and the robustness results.
  * study17: one-line Study 17 status from results/study17/results.json.
  * study18: one-line Study 18 status from results/study18/results.json.
  * hurdle : one-line hurdle-table summary from results/hurdle_table/hurdle_table.csv (descriptive only).
  * study19: one-line Study 19 feasibility verdict from results/study19/feasibility.json (no gates).
  * study20: one-line Study 20 status from results/study20/results.json (execution audit; gate G1).
  * study21: one-line Study 21 status from results/study21/results.json (engine cross-check; gates X1-X3).
  * study22: one-line Study 22 status from results/study22/results.json (intraday momentum; gates S1-S5).
  * study23: one-line Study 23 status from results/study23/results.json (retail broker cost re-check; gate C1).
  * study24: one-line Study 24 status from results/study24/results.json (turn-of-the-month effect in US500; gates T1-T5).
  * study25: one-line Study 25 status from results/study25/results.json (shifted ToM window on DAX, FTSE 100, Nikkei 225; gates T1-T5 per index).
  * study26: one-line Study 26 status (NOT RUN; closed 2026-12-17, gates N/A).  Study 26's code and tests are kept.
  * study27: one-line Study 27 status from results/study27/results.json (Asian-range sweep at the London open and daily CRT; gates G1-G5 per test).
  * study28: one-line Study 28 status from results/study28/results.json (smart carry: elastic net and gradient-boosted predictors of G10 currency excess returns; gates M1-M5 per model).
  * study29: one-line Study 29 status from results/study29/results.json (does recency help: XGBoost baseline at 3/6/12/24-month training windows retrained monthly; gates W3-W24; Part 1 staleness diagnostic).
  * dji30  : one-line DJI30 status from exp2b_pair_breakeven.csv + results/dji30_robustness/results.json.

Usage:  python src/readme_counts.py --write   # rewrite markers
        python src/readme_counts.py --check   # exit 1 if any marker is stale (used by tests)
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGETS = ["README.md", os.path.join("results", "AUDIT_SUMMARY.md")]
MARK = re.compile(r"<!--gen:(\w+)-->(.*?)<!--/gen-->")


def count_tests() -> int:
    out = subprocess.run([sys.executable, "-m", "pytest", "tests", "--collect-only", "-q",
                          "-p", "no:cacheprovider"], cwd=REPO, capture_output=True, text=True).stdout
    return sum(1 for ln in out.splitlines() if "::" in ln)


def count_gates() -> int:
    with open(os.path.join(REPO, "results", "gate_registry.csv"), newline="", encoding="utf-8") as f:
        return sum(int(r["gates"]) for r in csv.DictReader(f) if r["gates"].strip() != "N/A")   # N/A = registered but never evaluated


def _carry_demean(repo: str) -> dict:
    """Demeaned-Sharpe numbers (Bug #25 definition) parsed from the generated FINDINGS files."""
    lf = open(os.path.join(repo, "results", "lowfreq", "FINDINGS.md"), encoding="utf-8").read()
    prim = re.search(r"Demeaned Sharpe ([+-]\d\.\d+) [<>]=? ", lf).group(1)
    spot = re.search(r"keeping the income gives ([+-]\d\.\d+)", lf).group(1)
    cf = open(os.path.join(repo, "results", "carry_filter", "FINDINGS.md"), encoding="utf-8").read()
    rows = {k: re.search(rf"\| {k} \|.*?\| ([+-]\d\.\d+) \| [\d.]+ \| \*\*", cf).group(1)
            for k in ("Vol filter \\(a\\)", "Mom filter \\(b\\)", "Risk-off filter \\(c\\)")}
    v = list(rows.values())
    return {"dm_carry": prim, "dm_spot": spot,
            "dm_filters": f"vol {v[0]}, momentum {v[1]}, risk-off {v[2]}"}


def study19_status(repo: str) -> str:
    p = os.path.join(repo, "results", "study19", "feasibility.json")
    if not os.path.exists(p):
        return "Study 19 (`results/study19/NOTE.md`): not yet run"
    import json
    f = json.load(open(p, encoding="utf-8"))
    return (f"Study 19 (`results/study19/NOTE.md`): {f['verdict']} as a trading study -- at most {f['max_clean_generous']:.0f} clean (post-cutoff) central-bank "
            f"release events across all eight banks vs {f['n_needed_min_pooled']:.0f}-{f['n_needed_max_pooled']:.0f} needed (pooled, 1h/4h/24h); "
            f"{f['cells_testable']} of {f['cells']} cells testable")


def _values_raw() -> dict:
    g = count_gates()
    sys.path.insert(0, os.path.join(REPO, "src"))
    from dji30_robustness import dji30_status, h1_verdict
    from study14_combined import readme_status as study14_status
    from study15_cot import readme_status as study15_status
    from study17_candlestick import readme_status as study17_status
    from study18_cnn_raw import readme_status as study18_status
    from hurdle_table import readme_status as hurdle_status
    from study21_engine_xcheck import readme_status as study21_status
    from study22_intraday_mom import readme_status as study22_status
    from study23_retail_cost import readme_status as study23_status
    from study24_turn_of_month import readme_status as study24_status
    from study25_tom_shifted_indices import readme_status as study25_status
    from study26_futures_imbalance import readme_status as study26_status
    from study27_asian_sweep import readme_status as study27_status
    from study28_smart_carry import readme_status as study28_status
    from study29_recency import readme_status as study29_status
    from study20_exec_audit import readme_status as study20_status, dependence_summary as dep13a_summary
    return {"tests": str(count_tests()), "gates": str(g), "fp": f"{g / 20:.1f}",
            "dji30": dji30_status(REPO), "h1": h1_verdict(REPO), "study14": study14_status(REPO), "study15": study15_status(REPO),
            "study17": study17_status(REPO),
            "study18": study18_status(REPO), "hurdle": hurdle_status(REPO), "study19": study19_status(REPO), "study20": study20_status(REPO), "study21": study21_status(REPO), "study22": study22_status(REPO), "study23": study23_status(REPO), "study24": study24_status(REPO), "study25": study25_status(REPO), "study26": study26_status(REPO), "study27": study27_status(REPO), "study28": study28_status(REPO), "study29": study29_status(REPO), "dep13a": dep13a_summary(REPO), **_carry_demean(REPO)}


BUG30_MARK = " (Bug #30 corrected; originals in results/bug30/BEFORE_AFTER.md)"
BUG30_KEYS = ("study17", "study18", "study27", "study29", "hurdle")


def values() -> dict:
    """Generated values; the studies recomputed after Bug #30 carry a correction marker."""
    v = _values_raw()
    for k in BUG30_KEYS:
        v[k] = v[k] + BUG30_MARK
    return v


def render(text: str, vals: dict) -> str:
    return MARK.sub(lambda m: f"<!--gen:{m.group(1)}-->{vals[m.group(1)]}<!--/gen-->", text)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    vals = values()
    stale = []
    for rel in TARGETS:
        p = os.path.join(REPO, rel)
        s = open(p, encoding="utf-8").read()
        new = render(s, vals)
        if new != s:
            stale.append(rel)
            if a.write:
                open(p, "w", encoding="utf-8", newline="").write(new)
    print(vals, "stale:" if stale else "up to date", stale or "")
    return 1 if (stale and a.check) else 0


if __name__ == "__main__":
    sys.exit(main())
