#!/usr/bin/env python3
"""study37_halfslopes.py -- report-only, computed AFTER the single run from results/study37/trades.csv with the same slope function (the run itself produced per-pair but not per-half slopes)."""
import csv
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))
import study37_run as R  # noqa: E402

if __name__ == "__main__":
    rows = [r for r in csv.DictReader(open(os.path.join(R.RES, "trades.csv"), encoding="utf-8")) if r["set"] == "primary"]
    out = {}
    for h in ("0", "1"):
        obs = [{"pair": r["pair"], "month": r["month"], "x": float(r["x"]), "y_bp": float(r["y_bp"])} for r in rows if r["half"] == h]
        out["half_" + h] = R.slope_stats(obs)
    json.dump(out, open(os.path.join(R.RES, "per_half_slopes.json"), "w"), indent=1)
    print(json.dumps(out, indent=1))
