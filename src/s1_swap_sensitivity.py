#!/usr/bin/env python3
"""
s1_swap_sensitivity.py -- PREPARED, NOT RUN (2026-12-31).  REPORT-ONLY swap sensitivity of the Study 33 C3 (F1 S1) backtest.

Study 33 books financing from a rate-differential model (carry - markup, days/365).  F1's entry job logs the broker's ACTUAL swap long / short of all five pairs every server day (SWAP_SAMPLE records in the PRIVATE
log: forward_f1/private/dryrun_fills.jsonl in the dry run, fills.jsonl live).  This script re-books every S1 trade's financing with those real swaps and reports mean net R per window next to the published figure.
It changes no Study 33 result, no F1 file and no F1 rule; it only READS the sample logs.

It refuses to run until the samples span at least MIN_DAYS (90 days, "3+ months") and every pair has at least MIN_SAMPLES (40) samples, and it only accepts swap_mode 1 (SYMBOL_SWAP_MODE_POINTS: the swap is in points per lot-night).
Method: per pair the MEDIAN swap long and swap short over the samples (points, + = credit) is the broker swap; a trade pays / earns swap on each rollover night it is held: calendar days entry..exit-1, Saturday and Sunday
count 0, Wednesday counts 3 (the usual triple-swap convention; each sample's own swap_rollover3days is checked to be 3).  financing price = swap_points x point size x nights.  The model's own financing is dropped
(the broker's swap already contains its markup).  Costs, stops, targets and exits are the published ones.  CAVEATS printed in the report: the swaps are those of the sample months, the history before is not known;
DEMO swaps may differ from live; a swap that changes sign over time makes a median a poor summary (the spread of the samples is printed).

  python src/s1_swap_sensitivity.py --log D:/ai_forex_bot_f1/forward_f1/private/dryrun_fills.jsonl [--log ...]      # refuses until 3+ months exist
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))

MIN_DAYS = 90
MIN_SAMPLES = 40
OUT = os.path.join(REPO, "results", "s1_bias_audit")


def read_swap_samples(paths: list) -> pd.DataFrame:
    rows = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                if r.get("kind") == "SWAP_SAMPLE":
                    rows.append(r["payload"])
    df = pd.DataFrame(rows)
    if len(df):
        df["date"] = pd.to_datetime(df["server_time"].str[:10])
        df = df.drop_duplicates(["symbol", "date"])
    return df


def check_enough(df: pd.DataFrame, pairs) -> list:
    """Reasons the samples are NOT enough (empty list = enough)."""
    if len(df) == 0:
        return ["no SWAP_SAMPLE records"]
    why = []
    span = (df["date"].max() - df["date"].min()).days
    if span < MIN_DAYS:
        why.append(f"samples span {span} days, need {MIN_DAYS}")
    for p in pairs:
        n = int((df["symbol"] == p).sum())
        if n < MIN_SAMPLES:
            why.append(f"{p}: {n} samples, need {MIN_SAMPLES}")
    if (df["swap_mode"].dropna() != 1).any():
        why.append("swap_mode is not 1 (points) in some samples: the units are not handled")
    if (df["swap_rollover3days"].dropna() != 3).any():
        why.append("triple-swap day is not Wednesday (3) in some samples")
    if df[["swap_long", "swap_short"]].isna().any().any():
        why.append("some samples have no swap fields")
    return why


def nights(entry_date, exit_date) -> int:
    """Rollover nights charged for a position held from the entry day's open to the exit day: calendar days entry..exit-1, Sat / Sun 0, Wednesday 3."""
    n = 0
    for day in pd.date_range(pd.Timestamp(entry_date).normalize(), pd.Timestamp(exit_date).normalize() - pd.Timedelta(days=1)):
        n += {5: 0, 6: 0, 2: 3}.get(day.dayofweek, 1)
    return n


def broker_swap(df: pd.DataFrame) -> dict:
    out = {}
    for p, g in df.groupby("symbol"):
        out[p] = {"long": float(g["swap_long"].median()), "short": float(g["swap_short"].median()), "n": int(len(g)),
                  "long_range": (float(g["swap_long"].min()), float(g["swap_long"].max())), "short_range": (float(g["swap_short"].min()), float(g["swap_short"].max()))}
    return out


def rebook(tr: pd.DataFrame, swaps: dict, point_size: dict) -> pd.Series:
    """Net R with the broker's real swap instead of the model financing."""
    fin = []
    for r in tr.itertuples():
        pts = swaps[r.ticker]["long" if r.d > 0 else "short"]
        fin.append(pts * point_size[r.ticker] * nights(r.entry_date, r.exit_date))
    fin = np.array(fin)
    return (tr["gross"].to_numpy() - tr["sc"].to_numpy() + fin) / tr["sd"].to_numpy()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", action="append", required=True, help="private F1 log with SWAP_SAMPLE records (repeatable)")
    a = ap.parse_args(argv)
    import study33_data as sd
    import study33_swing_search as s33
    df = read_swap_samples(a.log)
    why = check_enough(df, sd.FX_PAIRS)
    if why:
        print("REFUSED: not enough swap samples yet:\n  " + "\n  ".join(why))
        return 2
    sw = broker_swap(df)
    d1, ctx = sd.load_all(), s33.load_ctx()
    P = {t: s33.prep(d1[t]) for t in sd.FX_PAIRS}
    L = ["# S1 swap sensitivity -- REPORT ONLY (real Fusion swaps from F1 SWAP_SAMPLE records)", "",
         f"Samples: {len(df)} pair-days, {df['date'].min().date()} .. {df['date'].max().date()}.  Median broker swap (points per lot-night, + = credit; min .. max over the samples):", "",
         "| pair | n | swap long | range | swap short | range |", "|---|---|---|---|---|---|"]
    L += [f"| {p} | {v['n']} | {v['long']:+.2f} | {v['long_range'][0]:+.2f} .. {v['long_range'][1]:+.2f} | {v['short']:+.2f} | {v['short_range'][0]:+.2f} .. {v['short_range'][1]:+.2f} |" for p, v in sw.items()]
    L += ["", "| window | trades | mean net R published (model financing) | mean net R real swap | difference | win rate published / real swap |", "|---|---|---|---|---|---|"]
    for w in ("DEV", "HOLDOUT"):
        tr, _ = s33.pooled_trades("C3", sd.FX_PAIRS, P, w, ctx)
        r2 = rebook(tr, sw, s33.POINT_SIZE)
        L.append(f"| {w} | {len(tr)} | {tr['R'].mean():+.4f} | {r2.mean():+.4f} | {r2.mean() - tr['R'].mean():+.4f} | {100 * (tr['R'] > 0).mean():.1f}% / {100 * (r2 > 0).mean():.1f}% |")
    L += ["", "Caveats: swaps are those of the sample months applied to 2010-2026; demo swaps may differ from live; the model financing it replaces includes a rate-differential history that the broker swap does not."]
    os.makedirs(OUT, exist_ok=True)
    open(os.path.join(OUT, "SWAP_SENSITIVITY.md"), "w", encoding="utf-8", newline="\n").write("\n".join(L))
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
